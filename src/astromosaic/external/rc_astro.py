"""Adapter for the user's own licensed RC Astro CLI.

AstroMosaic only invokes a user-installed ``rc-astro`` executable as an external
subprocess and never ships, embeds, or loads RC Astro binaries or models.
"""

from __future__ import annotations

import importlib.metadata
import json
import math
import os
import queue
import shutil
import subprocess
import sys
import threading
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext

PINNED_SCHEMA_VERSION = 6
MIN_SCHEMA_VERSION = 3
EXIT_UNLICENSED = 77
SUPPORTED_PRODUCTS = ("bxt", "nxt")

_PRODUCT_DISPLAY_NAMES: dict[str, str] = {
    "bxt": "BlurXTerminator",
    "nxt": "NoiseXTerminator",
    "sxt": "StarXTerminator",
}


class RcAstroError(RuntimeError):
    """Base error raised when probing or running the RC Astro CLI fails."""


class RcAstroUnavailable(RcAstroError):
    """The RC Astro CLI is missing, unreadable, or below the minimum schema."""


class RcAstroUnlicensed(RcAstroError):
    """The requested RC Astro product is not licensed on this computer."""

    def __init__(self, product: str, activation_url: str | None) -> None:
        self.product = product
        self.activation_url = activation_url
        display = _PRODUCT_DISPLAY_NAMES.get(product, product)
        suffix = f" ({activation_url})." if activation_url else "."
        super().__init__(
            f"{display} is not licensed on this computer. Activate it in RC Astro{suffix}"
        )


@dataclass(frozen=True, slots=True)
class ProductInfo:
    key: str
    display_name: str
    ml_versions: tuple[float, ...]
    licensed: bool
    license_status: str


@dataclass(frozen=True, slots=True)
class ComputeDevice:
    id: str
    kind: str
    name: str | None


@dataclass(frozen=True, slots=True)
class RcAstroSetup:
    executable: Path
    schema_version: int
    cli_version: str
    activation_url: str | None
    products: Mapping[str, ProductInfo]
    devices: tuple[ComputeDevice, ...]
    warnings: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class RunResult:
    output: Path
    warnings: tuple[str, ...]
    seconds: float


def _command(executable: Path) -> list[str]:
    """Build the command prefix; ``.py`` scripts run under Python for test fixtures."""
    if executable.suffix.lower() == ".py":
        return [sys.executable, str(executable)]
    return [str(executable)]


def _creation_flags() -> int:
    return subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0


def find_executable(
    configured: Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> Path | None:
    """Locate an existing ``rc-astro`` executable from config, PATH, or Program Files."""
    if configured is not None and configured.is_file():
        return configured

    resolved = which("rc-astro")
    if resolved is not None:
        candidate = Path(resolved)
        if candidate.is_file():
            return candidate

    env = os.environ if environ is None else environ
    program_files = env.get("ProgramFiles")
    if program_files:
        candidate = Path(program_files) / "RC-Astro" / "CLI" / "rc-astro.exe"
        if candidate.is_file():
            return candidate

    return None


def _parse_products(raw_products: object) -> dict[str, ProductInfo]:
    products: dict[str, ProductInfo] = {}
    if not isinstance(raw_products, list):
        return products

    for entry in raw_products:
        if not isinstance(entry, dict):
            continue
        key = entry.get("key")
        if not isinstance(key, str) or not key:
            continue

        raw_display = entry.get("displayName")
        raw_name = entry.get("name")
        if isinstance(raw_display, str) and raw_display:
            display_name = raw_display
        elif isinstance(raw_name, str) and raw_name:
            display_name = raw_name
        else:
            display_name = key

        ml_versions: list[float] = []
        raw_ml = entry.get("mlVersions")
        if isinstance(raw_ml, list):
            for version in raw_ml:
                if isinstance(version, int | float) and not isinstance(version, bool):
                    ml_versions.append(float(version))

        licensed = False
        license_status = ""
        raw_license = entry.get("license")
        if isinstance(raw_license, dict):
            licensed = bool(raw_license.get("valid", False))
            raw_status = raw_license.get("status")
            if isinstance(raw_status, str):
                license_status = raw_status

        products[key] = ProductInfo(
            key=key,
            display_name=display_name,
            ml_versions=tuple(ml_versions),
            licensed=licensed,
            license_status=license_status,
        )
    return products


def _parse_devices(raw_devices: object) -> tuple[ComputeDevice, ...]:
    devices: list[ComputeDevice] = []
    if not isinstance(raw_devices, list):
        return ()

    for entry in raw_devices:
        if not isinstance(entry, dict):
            continue
        device_id = entry.get("id")
        if not isinstance(device_id, str) or not device_id:
            continue
        raw_kind = entry.get("kind")
        kind = raw_kind if isinstance(raw_kind, str) else ""
        raw_name = entry.get("name")
        name = raw_name if isinstance(raw_name, str) else None
        devices.append(ComputeDevice(id=device_id, kind=kind, name=name))
    return tuple(devices)


def probe(executable: Path, *, timeout_seconds: float = 60.0) -> RcAstroSetup:
    """Inspect the RC Astro CLI capabilities, products, licenses, and devices."""
    command = [*_command(executable), "--json"]
    try:
        completed = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_creation_flags(),
            timeout=timeout_seconds,
        )
    except OSError as exc:
        raise RcAstroUnavailable(f"Could not start RC Astro CLI ({executable}): {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RcAstroUnavailable(
            f"RC Astro CLI probe timed out after {timeout_seconds:g} s."
        ) from exc

    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "no details"
        raise RcAstroUnavailable(
            f"RC Astro CLI probe failed with exit code {completed.returncode}: {detail}"
        )

    try:
        doc = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RcAstroUnavailable("RC Astro CLI probe did not return valid JSON.") from exc

    if not isinstance(doc, dict):
        raise RcAstroUnavailable("RC Astro CLI probe did not return a JSON object.")

    schema_version = doc.get("schemaVersion")
    if not isinstance(schema_version, int) or isinstance(schema_version, bool):
        raise RcAstroUnavailable(
            f"RC Astro CLI reported invalid schemaVersion {schema_version!r}; "
            f"schema {MIN_SCHEMA_VERSION} or newer is required. "
            "Update the CLI with `rc-astro update`."
        )
    if schema_version < MIN_SCHEMA_VERSION:
        raise RcAstroUnavailable(
            f"RC Astro CLI schema version {schema_version} is below the required "
            f"version {MIN_SCHEMA_VERSION}. Update the CLI with `rc-astro update`."
        )

    warnings: list[str] = []
    if schema_version > PINNED_SCHEMA_VERSION:
        warnings.append(
            f"RC Astro CLI schema {schema_version} is newer than {PINNED_SCHEMA_VERSION}; "
            "some options may be missing."
        )

    raw_cli_version = doc.get("cliVersion")
    cli_version = raw_cli_version if isinstance(raw_cli_version, str) else ""
    raw_url = doc.get("activationUrl")
    activation_url = raw_url if isinstance(raw_url, str) and raw_url else None

    return RcAstroSetup(
        executable=executable,
        schema_version=schema_version,
        cli_version=cli_version,
        activation_url=activation_url,
        products=_parse_products(doc.get("products")),
        devices=_parse_devices(doc.get("devices")),
        warnings=tuple(warnings),
    )


def host_arguments(setup: RcAstroSetup) -> list[str]:
    """Return the ``--host`` CLI arguments supported by ``setup``."""
    if setup.schema_version >= 6:
        return ["--host", f"AstroMosaic-{importlib.metadata.version('astromosaic')}"]
    return []


def product_ml_version(
    setup: RcAstroSetup,
    product: str,
    *,
    timeout_seconds: float = 60.0,
) -> float:
    """Query the active ML model version for ``product``."""
    command = [*_command(setup.executable), product, "--json", *host_arguments(setup)]
    try:
        completed = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_creation_flags(),
            timeout=timeout_seconds,
        )
    except OSError as exc:
        raise RcAstroError(f"Could not start RC Astro {product}: {exc}") from exc
    except subprocess.TimeoutExpired as exc:
        raise RcAstroError(
            f"RC Astro {product} info timed out after {timeout_seconds:g} s."
        ) from exc

    if completed.returncode == EXIT_UNLICENSED:
        raise RcAstroUnlicensed(product, setup.activation_url)
    if completed.returncode != 0:
        detail = completed.stderr.strip() or completed.stdout.strip() or "no details"
        raise RcAstroError(
            f"RC Astro {product} info failed with exit code {completed.returncode}: {detail}"
        )

    try:
        doc = json.loads(completed.stdout)
    except json.JSONDecodeError as exc:
        raise RcAstroError(f"RC Astro {product} info did not return valid JSON.") from exc

    if not isinstance(doc, dict):
        raise RcAstroError(f"RC Astro {product} info did not return a JSON object.")

    ml_version = doc.get("mlVersion")
    if not isinstance(ml_version, int | float) or isinstance(ml_version, bool):
        raise RcAstroError(f"RC Astro {product} info omitted a numeric mlVersion.")
    return float(ml_version)


def option_arguments(options: Mapping[str, float | int | bool]) -> list[str]:
    """Format product options as sorted CLI arguments."""
    args: list[str] = []
    for key in sorted(options):
        if not key or key.startswith("-") or any(ch.isspace() for ch in key):
            raise ValueError(f"Invalid RC Astro option key: {key!r}")
        value = options[key]
        if isinstance(value, bool):
            args.append(f"--{key}" if value else f"--no-{key}")
        elif isinstance(value, int):
            args.extend((f"--{key}", str(value)))
        elif isinstance(value, float):
            if not math.isfinite(value):
                raise ValueError(f"Non-finite value for RC Astro option {key!r}: {value!r}")
            args.extend((f"--{key}", format(value, ".6g")))
        else:
            raise TypeError(f"Unsupported option value type for {key!r}: {type(value).__name__}")
    return args


def _drain_stream(stream: IO[str] | None, sink: Callable[[str], None]) -> None:
    if stream is None:
        return
    for line in stream:
        sink(line)


def _handle_ndjson_event(
    obj: Mapping[str, object],
    product: str,
    context: JobContext,
    warnings: list[str],
) -> str | None:
    event = obj.get("event")
    if event == "progress":
        done = obj.get("done")
        if (
            context.on_progress is not None
            and isinstance(done, int | float)
            and not isinstance(done, bool)
            and math.isfinite(done)
        ):
            clamped = max(0.0, min(100.0, float(done)))
            context.on_progress(round(clamped * 10), 1000)
    elif event == "status":
        phase = obj.get("phase")
        if context.on_stage is not None and isinstance(phase, str) and phase:
            context.on_stage(f"{product.upper()}: {phase}")
    elif event == "warning":
        message = obj.get("message")
        if isinstance(message, str) and message:
            warnings.append(message)
    elif event == "error":
        message = obj.get("message")
        if isinstance(message, str) and message:
            return message
    return None


def _select_failure_detail(
    last_error: str | None,
    stderr_lines: list[str],
    diagnostic_lines: list[str],
) -> str:
    if last_error:
        return last_error
    for line in reversed(stderr_lines):
        stripped = line.strip()
        if stripped:
            return stripped
    if diagnostic_lines:
        return diagnostic_lines[-1]
    return "no details"


def run_product(
    setup: RcAstroSetup,
    product: str,
    input_path: Path,
    output_path: Path,
    *,
    options: Mapping[str, float | int | bool] | None = None,
    device: str | None = None,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    on_event: Callable[[Mapping[str, object]], None] | None = None,
    timeout_seconds: float = 3600.0,
) -> RunResult:
    """Run one RC Astro product on ``input_path`` and write the result to ``output_path``."""
    if product not in SUPPORTED_PRODUCTS:
        raise ValueError(
            f"Unsupported RC Astro product {product!r}; expected one of {SUPPORTED_PRODUCTS}."
        )

    product_info = setup.products.get(product)
    if product_info is not None and not product_info.licensed:
        raise RcAstroUnlicensed(product, setup.activation_url)

    if input_path.resolve() == output_path.resolve():
        raise ValueError("RC Astro output must not overwrite its input file.")

    context.check_cancelled()

    command = [
        *_command(setup.executable),
        product,
        str(input_path),
        "-o",
        str(output_path),
        "--json",
        "--no-banner",
        "--overwrite",
        *host_arguments(setup),
    ]
    if device is not None:
        command.extend(["--device", device])
    if options:
        command.extend(option_arguments(options))

    started = time.monotonic()
    deadline = started + timeout_seconds

    try:
        process = subprocess.Popen(
            command,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_creation_flags(),
        )
    except OSError as exc:
        raise RcAstroError(f"Could not start RC Astro {product}: {exc}") from exc

    stdout_queue: queue.Queue[str | None] = queue.Queue()
    stderr_lines: list[str] = []

    def _read_stdout() -> None:
        try:
            _drain_stream(process.stdout, stdout_queue.put)
        finally:
            stdout_queue.put(None)

    stdout_thread = threading.Thread(target=_read_stdout, daemon=True)
    stderr_thread = threading.Thread(
        target=_drain_stream, args=(process.stderr, stderr_lines.append), daemon=True
    )
    stdout_thread.start()
    stderr_thread.start()

    warnings: list[str] = []
    diagnostic_lines: list[str] = []
    last_error: str | None = None

    try:
        while True:
            context.check_cancelled()
            if time.monotonic() >= deadline:
                raise RcAstroError(f"RC Astro {product} timed out after {timeout_seconds:g} s.")
            try:
                line = stdout_queue.get(timeout=0.1)
            except queue.Empty:
                continue

            if line is None:
                break

            stripped = line.strip()
            if not stripped:
                continue

            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError:
                diagnostic_lines.append(stripped)
                continue

            if not isinstance(obj, dict):
                diagnostic_lines.append(stripped)
                continue

            if on_event is not None:
                on_event(obj)

            error_message = _handle_ndjson_event(obj, product, context, warnings)
            if error_message is not None:
                last_error = error_message

        while True:
            context.check_cancelled()
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise RcAstroError(f"RC Astro {product} timed out after {timeout_seconds:g} s.")
            try:
                returncode = process.wait(timeout=min(remaining, 0.1))
                break
            except subprocess.TimeoutExpired:
                continue
    except BaseException:
        if process.poll() is None:
            process.kill()
        process.wait()
        output_path.unlink(missing_ok=True)
        raise
    finally:
        stdout_thread.join(timeout=2.0)
        stderr_thread.join(timeout=2.0)
        # A reader still blocked on an inherited pipe keeps its stream; closing it
        # from here could raise and hide the original error.
        if process.stdout is not None and not stdout_thread.is_alive():
            process.stdout.close()
        if process.stderr is not None and not stderr_thread.is_alive():
            process.stderr.close()

    if returncode == EXIT_UNLICENSED:
        output_path.unlink(missing_ok=True)
        raise RcAstroUnlicensed(product, setup.activation_url)

    if returncode != 0:
        output_path.unlink(missing_ok=True)
        detail = _select_failure_detail(last_error, stderr_lines, diagnostic_lines)
        raise RcAstroError(f"RC Astro {product} failed with exit code {returncode}: {detail}")

    if not output_path.is_file():
        raise RcAstroError(
            f"RC Astro {product} exited 0 but no output was written to {output_path}."
        )

    return RunResult(
        output=output_path,
        warnings=tuple(warnings),
        seconds=time.monotonic() - started,
    )

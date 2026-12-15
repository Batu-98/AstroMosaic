"""Unit tests for the RC Astro CLI adapter using the fake CLI fixture."""

from __future__ import annotations

import json
import math
import time
from collections.abc import Mapping
from pathlib import Path

import pytest

from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.external.rc_astro import (
    ComputeDevice,
    ProductInfo,
    RcAstroError,
    RcAstroSetup,
    RcAstroUnavailable,
    RcAstroUnlicensed,
    find_executable,
    host_arguments,
    option_arguments,
    probe,
    product_ml_version,
    run_product,
)

FAKE = Path(__file__).parents[1] / "fixtures" / "fake_rc_astro.py"


def test_find_executable_precedence(tmp_path: Path) -> None:
    configured = tmp_path / "configured.exe"
    configured.write_bytes(b"")
    on_path = tmp_path / "on_path.exe"
    on_path.write_bytes(b"")
    prog_files = tmp_path / "ProgramFiles"
    prog_exe = prog_files / "RC-Astro" / "CLI" / "rc-astro.exe"
    prog_exe.parent.mkdir(parents=True)
    prog_exe.write_bytes(b"")

    env = {"ProgramFiles": str(prog_files)}

    assert find_executable(configured, environ=env, which=lambda _: str(on_path)) == configured

    missing = tmp_path / "missing.exe"
    assert find_executable(missing, environ=env, which=lambda _: str(on_path)) == on_path
    assert find_executable(missing, environ=env, which=lambda _: None) == prog_exe
    assert find_executable(missing, environ={}, which=lambda _: None) is None


def test_probe_fake_cli() -> None:
    setup = probe(FAKE)

    assert setup.schema_version == 6
    assert setup.cli_version == "2.7.0"
    assert setup.activation_url == "https://www.rc-astro.com/account"
    assert setup.products["bxt"].licensed is True
    assert setup.products["nxt"].licensed is True
    assert setup.products["sxt"].licensed is False
    assert setup.products["nxt"].ml_versions == (3.1, 2.0)
    assert len(setup.devices) == 3
    assert setup.warnings == ()
    rendered = repr(setup)
    assert not hasattr(setup, "account")
    assert "account=" not in rendered
    assert "someone@example.invalid" not in rendered


@pytest.mark.parametrize(
    ("mode", "schema"),
    [
        ("ok", "2"),
        ("garbage", "6"),
        ("fail-probe", "6"),
    ],
)
def test_probe_errors(monkeypatch: pytest.MonkeyPatch, mode: str, schema: str) -> None:
    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", mode)
    monkeypatch.setenv("FAKE_RC_ASTRO_SCHEMA", schema)

    with pytest.raises(RcAstroUnavailable):
        probe(FAKE)


def test_probe_missing_executable(tmp_path: Path) -> None:
    with pytest.raises(RcAstroUnavailable):
        probe(tmp_path / "does-not-exist.exe")


def test_probe_newer_schema_warns(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FAKE_RC_ASTRO_SCHEMA", "7")

    setup = probe(FAKE)

    assert setup.schema_version == 7
    assert len(setup.warnings) == 1
    assert "newer than 6" in setup.warnings[0]


def test_host_arguments() -> None:
    setup6 = probe(FAKE)
    host_args = host_arguments(setup6)
    assert len(host_args) == 2
    assert host_args[0] == "--host"
    assert host_args[1].startswith("AstroMosaic-")

    setup5 = RcAstroSetup(
        executable=FAKE,
        schema_version=5,
        cli_version="2.0.0",
        activation_url=None,
        products={},
        devices=(ComputeDevice(id="cpu", kind="cpu", name=None),),
        warnings=(),
    )
    assert host_arguments(setup5) == []


def test_option_arguments() -> None:
    args = option_arguments(
        {
            "sharpen-stars": 0.25,
            "auto-psf": True,
            "legacy": False,
            "threads": 3,
        }
    )
    assert args == [
        "--auto-psf",
        "--no-legacy",
        "--sharpen-stars",
        "0.25",
        "--threads",
        "3",
    ]

    for bad_key in ("", "-flag", "bad key"):
        with pytest.raises(ValueError):
            option_arguments({bad_key: True})

    with pytest.raises(ValueError):
        option_arguments({"denoise": math.nan})


def test_product_ml_version(monkeypatch: pytest.MonkeyPatch) -> None:
    setup = probe(FAKE)
    assert product_ml_version(setup, "nxt") == 3.1

    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "unlicensed")
    with pytest.raises(RcAstroUnlicensed) as exc_info:
        product_ml_version(setup, "nxt")
    assert exc_info.value.activation_url == "https://www.rc-astro.com/account"


def test_run_product_ok(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    log_path = tmp_path / "argv.log"
    monkeypatch.setenv("FAKE_RC_ASTRO_LOG", str(log_path))
    setup = probe(FAKE)

    input_path = tmp_path / "in.tif"
    output_path = tmp_path / "out.tif"
    payload = b"fake-tiff-bytes"
    input_path.write_bytes(payload)

    progress_updates: list[tuple[int, int]] = []
    stages: list[str] = []
    events: list[Mapping[str, object]] = []
    context = JobContext(
        on_progress=lambda done, total: progress_updates.append((done, total)),
        on_stage=stages.append,
    )

    result = run_product(
        setup,
        "nxt",
        input_path,
        output_path,
        options={"denoise": 0.5},
        device="gpu0",
        context=context,
        on_event=events.append,
    )

    assert result.output == output_path
    assert result.warnings == ()
    assert output_path.read_bytes() == payload
    assert progress_updates[-1] == (1000, 1000)
    assert "nxt: complete" in stages
    assert len(events) >= 6

    logged_lines = log_path.read_text(encoding="utf-8").splitlines()
    run_argv = json.loads(logged_lines[-1])
    assert "--json" in run_argv
    assert "--overwrite" in run_argv
    assert "--host" in run_argv
    assert "--device" in run_argv
    assert "gpu0" in run_argv
    assert "--denoise" in run_argv
    assert "0.5" in run_argv


def test_run_product_unlicensed(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    setup = probe(FAKE)
    input_path = tmp_path / "in.tif"
    output_path = tmp_path / "out.tif"
    input_path.write_bytes(b"data")

    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "unlicensed")
    with pytest.raises(RcAstroUnlicensed) as exc_info:
        run_product(setup, "nxt", input_path, output_path)
    assert exc_info.value.activation_url == "https://www.rc-astro.com/account"

    log_path = tmp_path / "argv.log"
    monkeypatch.setenv("FAKE_RC_ASTRO_LOG", str(log_path))
    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "ok")
    unlicensed_setup = RcAstroSetup(
        executable=FAKE,
        schema_version=6,
        cli_version="2.7.0",
        activation_url=setup.activation_url,
        products={
            "nxt": ProductInfo(
                key="nxt",
                display_name="NoiseXTerminator",
                ml_versions=(3.1,),
                licensed=False,
                license_status="unlicensed",
            )
        },
        devices=setup.devices,
        warnings=(),
    )
    with pytest.raises(RcAstroUnlicensed):
        run_product(unlicensed_setup, "nxt", input_path, output_path)
    assert not log_path.exists()


def test_run_product_error_and_warning_modes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    setup = probe(FAKE)
    input_path = tmp_path / "in.tif"
    output_path = tmp_path / "out.tif"
    input_path.write_bytes(b"data")

    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "error")
    with pytest.raises(RcAstroError, match="fake failure"):
        run_product(setup, "nxt", input_path, output_path)

    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "partial-error")
    with pytest.raises(RcAstroError):
        run_product(setup, "nxt", input_path, output_path)
    assert not output_path.exists()

    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "stderr")
    with pytest.raises(RcAstroError, match="bad thing"):
        run_product(setup, "nxt", input_path, output_path)

    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "no-output")
    with pytest.raises(RcAstroError):
        run_product(setup, "nxt", input_path, output_path)

    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "warn")
    result = run_product(setup, "nxt", input_path, output_path)
    assert result.warnings == ("fake warning",)


def test_run_product_cancellation_and_timeout(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    setup = probe(FAKE)
    input_path = tmp_path / "in.tif"
    output_path = tmp_path / "out.tif"
    input_path.write_bytes(b"data")
    monkeypatch.setenv("FAKE_RC_ASTRO_MODE", "hang")

    cancel_at = time.monotonic() + 0.5
    context = JobContext(is_cancelled=lambda: time.monotonic() >= cancel_at)
    started = time.monotonic()
    with pytest.raises(MosaicCancelled):
        run_product(setup, "nxt", input_path, output_path, context=context)
    assert time.monotonic() - started < 10.0
    assert not output_path.exists()

    with pytest.raises(RcAstroError, match="timed out"):
        run_product(setup, "nxt", input_path, output_path, timeout_seconds=1.0)
    assert not output_path.exists()


def test_run_product_unsupported_product(tmp_path: Path) -> None:
    setup = probe(FAKE)
    with pytest.raises(ValueError):
        run_product(setup, "sxt", tmp_path / "in.tif", tmp_path / "out.tif")


def test_run_product_schema5_omits_host(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("FAKE_RC_ASTRO_SCHEMA", "5")
    setup = probe(FAKE)
    input_path = tmp_path / "in.tif"
    output_path = tmp_path / "out.tif"
    input_path.write_bytes(b"schema5")

    result = run_product(setup, "nxt", input_path, output_path)
    assert result.output.read_bytes() == b"schema5"


def test_run_product_refuses_to_overwrite_input(tmp_path: Path) -> None:
    setup = probe(FAKE)
    image = tmp_path / "in.tif"
    image.write_bytes(b"original")
    with pytest.raises(ValueError, match="overwrite its input"):
        run_product(setup, "nxt", image, tmp_path / "." / "in.tif")
    assert image.read_bytes() == b"original"

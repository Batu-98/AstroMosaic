"""Fake RC Astro CLI script for adapter unit tests."""

from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path


def _emit(payload: dict[str, object]) -> None:
    print(json.dumps(payload), flush=True)


def _log_argv() -> None:
    log_path = os.environ.get("FAKE_RC_ASTRO_LOG")
    if log_path:
        with open(log_path, "a", encoding="utf-8") as handle:
            handle.write(json.dumps(sys.argv) + "\n")


def _probe_document(schema: int) -> dict[str, object]:
    return {
        "schemaVersion": schema,
        "cliVersion": "2.7.0",
        "activationUrl": "https://www.rc-astro.com/account",
        "devices": [
            {"id": "auto", "kind": "auto", "device": "gpu0", "name": "Auto"},
            {"id": "gpu0", "kind": "gpu", "name": "Fake GPU"},
            {"id": "cpu", "kind": "cpu"},
        ],
        "products": [
            {
                "key": "bxt",
                "name": "RC-Astro BlurXTerminator",
                "displayName": "BlurXTerminator",
                "mlVersions": [5, 4, 2],
                "license": {"status": "permanent", "valid": True, "message": "Licensed"},
            },
            {
                "key": "nxt",
                "name": "RC-Astro NoiseXTerminator",
                "displayName": "NoiseXTerminator",
                "mlVersions": [3.1, 2],
                "license": {"status": "permanent", "valid": True, "message": "Licensed"},
            },
            {
                "key": "sxt",
                "name": "RC-Astro StarXTerminator",
                "displayName": "StarXTerminator",
                "mlVersions": [11],
                "license": {"status": "unlicensed", "valid": False, "message": "Not licensed"},
            },
        ],
        "account": {"email": "someone@example.invalid"},
    }


def _find_output_path(args: list[str]) -> Path | None:
    for index, token in enumerate(args):
        if token == "-o" and index + 1 < len(args):
            return Path(args[index + 1])
    return None


def _emit_ok_events(
    schema: int, output_path: Path, *, write_output: bool, input_path: Path
) -> None:
    _emit({"event": "info", "topic": "version", "cliVersion": "2.7.0", "schemaVersion": schema})
    _emit({"event": "status", "phase": "initializing", "message": "Initializing"})
    _emit({"event": "info", "topic": "device", "device": "gpu0"})
    for done in (0, 50, 100):
        _emit(
            {
                "event": "progress",
                "file": 1,
                "files": 1,
                "done": done,
                "mpPerSec": 3.4,
                "eta": 0.0,
            }
        )
    _emit({"event": "status", "phase": "saving", "message": "Saving", "output": str(output_path)})
    if write_output:
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(input_path.read_bytes())
    _emit(
        {"event": "status", "phase": "complete", "message": "Complete", "output": str(output_path)}
    )


def main() -> int:
    _log_argv()
    args = sys.argv[1:]
    mode = os.environ.get("FAKE_RC_ASTRO_MODE", "ok")
    schema = int(os.environ.get("FAKE_RC_ASTRO_SCHEMA", "6"))

    if args == ["--json"]:
        if mode == "garbage":
            print("not json", flush=True)
            return 0
        if mode == "fail-probe":
            return 1
        _emit(_probe_document(schema))
        return 0

    output_path = _find_output_path(args)
    if output_path is None and "--json" in args and args:
        product = args[0]
        if mode == "unlicensed":
            _emit({"event": "error", "message": "not licensed"})
            return 77
        ml_version: int | float = 5 if product == "bxt" else 3.1
        _emit(
            {
                "schemaVersion": schema,
                "cliVersion": "9.9.9",
                "key": product,
                "mlVersion": ml_version,
                "license": {"status": "permanent", "valid": True, "message": "Licensed"},
                "parameters": [],
            }
        )
        return 0

    if len(args) < 2 or output_path is None:
        print("Error: invalid arguments", file=sys.stderr, flush=True)
        return 100

    if "--host" in args and schema < 6:
        print("Error: unknown option --host", file=sys.stderr, flush=True)
        return 105

    input_path = Path(args[1])

    if mode == "ok":
        _emit_ok_events(schema, output_path, write_output=True, input_path=input_path)
        return 0
    if mode == "warn":
        _emit({"event": "warning", "message": "fake warning"})
        _emit_ok_events(schema, output_path, write_output=True, input_path=input_path)
        return 0
    if mode == "unlicensed":
        _emit({"event": "error", "message": "not licensed"})
        return 77
    if mode == "error":
        _emit({"event": "progress", "file": 1, "files": 1, "done": 10, "mpPerSec": 1.0, "eta": 1.0})
        _emit({"event": "error", "message": "fake failure"})
        return 1
    if mode == "partial-error":
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"partial")
        _emit({"event": "error", "message": "partial failure"})
        return 1
    if mode == "stderr":
        print("Error: bad thing", file=sys.stderr, flush=True)
        return 1
    if mode == "no-output":
        _emit_ok_events(schema, output_path, write_output=False, input_path=input_path)
        return 0
    if mode == "hang":
        _emit({"event": "status", "phase": "initializing", "message": "Initializing"})
        output_path.parent.mkdir(parents=True, exist_ok=True)
        output_path.write_bytes(b"partial")
        time.sleep(60.0)
        return 0

    print(f"Error: unknown fake mode {mode!r}", file=sys.stderr, flush=True)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

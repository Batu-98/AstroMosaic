"""Check the regression set manifest tool on a synthetic folder layout."""

from __future__ import annotations

from pathlib import Path

import pytest

from tools import regression_manifest as rm


@pytest.fixture
def layout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(
        rm,
        "SETS",
        {
            "present": ("A recorded set.", "data/present", ("*.nef", "*.NEF")),
            "absent": ("A missing set.", "data/absent", ("*.tiff",)),
        },
    )
    folder = tmp_path / "data/present"
    folder.mkdir(parents=True)
    (folder / "B.NEF").write_bytes(b"bb")
    (folder / "a.nef").write_bytes(b"a")
    return tmp_path


def test_record_lists_hashes_and_missing_sets(layout: Path) -> None:
    data = rm.record(layout, layout / "manifest.json")

    present, absent = data["sets"]
    assert [item["name"] for item in present["files"]] == ["a.nef", "B.NEF"]
    assert present["status"] == "recorded" and absent["status"] == "missing"
    assert rm.check(layout, layout / "manifest.json") == []


def test_check_reports_changed_and_missing_files(layout: Path) -> None:
    rm.record(layout, layout / "manifest.json")
    (layout / "data/present/a.nef").write_bytes(b"changed")
    (layout / "data/present/B.NEF").unlink()

    assert rm.check(layout, layout / "manifest.json") == [
        "present: SHA-256 mismatch for a.nef",
        "present: missing B.NEF",
    ]

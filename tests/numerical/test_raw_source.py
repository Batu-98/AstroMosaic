"""Check camera RAW panels: opening, developed entries, tiles and trimming."""

from __future__ import annotations

import errno
import os
import shutil
import tempfile
import threading
import tracemalloc
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path

import numpy as np
import pytest
import tifffile
from astropy.io import fits
from raw_dng import write_dng

from astromosaic.core import Region
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.io import PanelSource, clipped_samples, open_panel, raw_source
from astromosaic.io import raw as raw_io
from astromosaic.io.decode_cache import CACHE_ENV, DecodeCache
from astromosaic.io.decode_cache import evict as delete_entry
from astromosaic.io.raw_source import develop_files

WIDTH, HEIGHT = 384, 256
WHOLE = Region(0, 0, WIDTH, HEIGHT)
Counter = Callable[[], int]


@pytest.fixture(autouse=True)
def cache_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "cache"
    monkeypatch.setenv(CACHE_ENV, str(root))
    raw_io._read_info.cache_clear()
    return root


@pytest.fixture
def developed(monkeypatch: pytest.MonkeyPatch) -> Counter:
    """How many files were developed."""
    calls: list[Path] = []
    original = raw_io.develop

    def count(path: Path):  # type: ignore[no-untyped-def]
        calls.append(path)
        return original(path)

    monkeypatch.setattr(raw_io, "develop", count)
    return lambda: len(calls)


def _panel(path: Path, *, seed: int = 1, model: str = "NIKON D5300") -> Path:
    values = np.random.default_rng(seed).normal(900, 60, (HEIGHT, WIDTH))
    values[100:120, 200:230] = 16383
    write_dng(path, np.rint(values).astype(np.uint16), model=model)
    return path


def _entries(root: Path) -> list[str]:
    return sorted(folder.name for folder in root.iterdir()) if root.is_dir() else []


def _pixels(source: PanelSource) -> np.ndarray:
    return source.read_tile(WHOLE).pixels


def test_opening_develops_nothing(tmp_path: Path, developed: Counter) -> None:
    with open_panel(_panel(tmp_path / "a.dng")) as source:
        panel = source.descriptor
        assert (panel.width, panel.height, panel.channel_layout) == (WIDTH, HEIGHT, "rgb")
        assert panel.bitpix == -32 and panel.unit is None and panel.wcs_provenance is None
        assert source.header["FOCALLEN"] == 24 and source.header["INSTRUME"] == "NIKON D5300"
        assert source.header["XPIXSZ"] > 0
        photo = source.photo_metadata
        assert photo is not None and photo.uint16_rgb and photo.raw is not None
        assert photo.exposure.camera == "nikon d5300" and photo.exposure.seconds == 10
        assert photo.raw.tested and photo.raw.entry.startswith("raw-")
    assert developed() == 0


def test_tiles_match_the_whole_frame(tmp_path: Path) -> None:
    with open_panel(_panel(tmp_path / "a.dng")) as source:
        whole = source.read_tile(WHOLE)
        region = Region(31, 17, 100, 60)
        tile = source.read_tile(region, halo=2)
        corner = source.read_tile(Region(0, 0, 8, 8), halo=2)
        clipped, part = clipped_samples(source, WHOLE), clipped_samples(source, region)
    assert whole.pixels.dtype == np.float32 and whole.valid.all()
    assert tile.region == Region(29, 15, 104, 64)
    np.testing.assert_array_equal(tile.pixels, whole.pixels[tile.region.slices])
    assert corner.region == Region(0, 0, 10, 10)
    assert clipped is not None and part is not None
    assert clipped[102:118, 202:228].all() and not clipped[:90].any()
    np.testing.assert_array_equal(part, clipped[region.slices])
    np.testing.assert_allclose(whole.pixels[105:115, 205:225], 65535, rtol=1e-3)


def test_tile_memory_stays_within_its_estimate(tmp_path: Path) -> None:
    with open_panel(_panel(tmp_path / "a.dng")) as source:
        _pixels(source)
        tracemalloc.start()
        try:
            source.read_tile(WHOLE)
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        assert peak <= source.tile_bytes(WHOLE) + 64 * 1024
        budget = source.tile_bytes(Region(0, 0, 100, 100))
    with open_panel(tmp_path / "a.dng", max_tile_bytes=budget) as source:
        source.read_tile(Region(0, 0, 100, 100))
        with pytest.raises(ValueError, match="byte budget"):
            source.read_tile(Region(0, 0, 101, 100))


def test_second_open_reuses_the_entry(
    tmp_path: Path, developed: Counter, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        first, header, photo = _pixels(source), source.header, source.photo_metadata

    def refuse(_: Path) -> None:
        raise AssertionError("The stored entry already holds the metadata.")

    monkeypatch.setattr(raw_io, "read_raw_info", refuse)
    with open_panel(path) as source:
        np.testing.assert_array_equal(_pixels(source), first)
        assert source.header == header and source.photo_metadata == photo
    assert developed() == 1


def test_changed_file_develops_again(tmp_path: Path, developed: Counter) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        first = _pixels(source)
    _panel(path, seed=2)
    os.utime(path, ns=(1, path.stat().st_mtime_ns + 10**9))
    with open_panel(path) as source:
        assert not np.array_equal(_pixels(source), first)
    assert developed() == 2


def test_file_changed_while_open_is_refused(tmp_path: Path, cache_root: Path) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        _panel(path, seed=2)
        os.utime(path, ns=(1, path.stat().st_mtime_ns + 10**9))
        with pytest.raises(ValueError, match=r"a\.dng changed"):
            _pixels(source)
    assert _entries(cache_root) == []


def test_white_balance_changes_settings_not_entry(tmp_path: Path, developed: Counter) -> None:
    path = _panel(tmp_path / "a.dng")
    balance = RawWhiteBalance((2.0, 1.0, 1.43), "NIKON D5300", "a.dng")
    with open_panel(path) as source:
        daylight, first = _pixels(source), source.photo_metadata
    with open_panel(path, raw_white_balance=balance) as source:
        as_shot, second = _pixels(source), source.photo_metadata
    assert first is not None and second is not None and first.raw and second.raw
    assert first.raw.entry == second.raw.entry and first.raw.settings != second.raw.settings
    assert not np.array_equal(daylight, as_shot)
    assert developed() == 1


def test_other_camera_keeps_daylight(tmp_path: Path) -> None:
    path = _panel(tmp_path / "a.dng")
    balance = RawWhiteBalance((2.0, 1.0, 1.43), "ILCE-7R", "b.arw")
    with open_panel(path) as plain, open_panel(path, raw_white_balance=balance) as other:
        np.testing.assert_array_equal(_pixels(plain), _pixels(other))
        assert plain.photo_metadata == other.photo_metadata


def test_cache_off_uses_a_temporary_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        expected = _pixels(source)
    monkeypatch.setenv(CACHE_ENV, "off")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    with open_panel(path) as source:
        assert _entries(tmp_path / "temp") == []
        np.testing.assert_array_equal(_pixels(source), expected)
        assert [name[:16] for name in _entries(tmp_path / "temp")] == ["astromosaic-raw-"]
    assert _entries(tmp_path / "temp") == []


def test_trim_keeps_raw_entries_within_the_limit(tmp_path: Path, cache_root: Path) -> None:
    with open_panel(_panel(tmp_path / "a.dng")) as source:
        _pixels(source)
    before = _entries(cache_root)
    DecodeCache(cache_root).trim()
    assert _entries(cache_root) == before and len(before) == 1


@pytest.mark.skipif(os.name != "nt", reason="Only Windows refuses to move mapped files.")
def test_trim_leaves_an_open_entry_whole(tmp_path: Path, cache_root: Path) -> None:
    cache = DecodeCache(cache_root, limit_bytes=0)
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        with cache.open(source, path, "test") as cached:
            assert cached.photo_metadata is not None and cached.photo_metadata.raw is not None
            names = (cached.key, cached.photo_metadata.raw.entry)
            files = {name: _entries(cache_root / name) for name in names}
            assert cache.trim() > 0
            assert {name: _entries(cache_root / name) for name in names} == files
            _pixels(cached)
            del cached  # the maps are released with the last reference
    assert cache.trim() == 0
    assert _entries(cache_root) == []


def test_trimmed_entry_is_developed_again(tmp_path: Path, cache_root: Path) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        expected = _pixels(source)
    with open_panel(path) as source:  # opened from the entry, not mapped yet
        DecodeCache(cache_root, limit_bytes=0).trim()
        assert _entries(cache_root) == []
        np.testing.assert_array_equal(_pixels(source), expected)


def test_damaged_entry_is_replaced(tmp_path: Path, cache_root: Path, developed: Counter) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        expected = _pixels(source)
    (name,) = _entries(cache_root)
    (cache_root / name / "pixels.npy").write_bytes(b"damaged")
    with open_panel(path) as source:
        np.testing.assert_array_equal(_pixels(source), expected)
    assert developed() == 2


def test_develop_files_reports_cancels_and_checks_memory(
    tmp_path: Path, cache_root: Path, developed: Counter, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [_panel(tmp_path / f"{name}.dng", seed=seed) for seed, name in enumerate("ab")]
    budget = 1024**3
    stages: list[str] = []
    with pytest.raises(MosaicCancelled):
        develop_files(
            paths,
            budget,
            JobContext(is_cancelled=lambda: len(stages) >= 1, on_stage=stages.append),
        )
    assert len(_entries(cache_root)) == 1 and developed() == 1
    DecodeCache(cache_root, limit_bytes=0).trim()
    stages.clear()
    develop_files([*paths, paths[0]], budget, JobContext(on_stage=stages.append))
    assert stages == ["Developing camera RAW 1 of 2", "Developing camera RAW 2 of 2"]
    assert len(_entries(cache_root)) == 2 and developed() == 3
    stages.clear()
    develop_files(paths, 1000, JobContext(on_stage=stages.append))  # nothing left to do
    assert stages == [] and developed() == 3
    DecodeCache(cache_root, limit_bytes=0).trim()
    for setting in (str(cache_root), "off"):
        monkeypatch.setenv(CACHE_ENV, setting)
        with pytest.raises(ValueError, match=r"a\.dng needs 2 MiB"):
            develop_files(paths, 1000, JobContext())
    develop_files(paths, budget, JobContext())  # cache off: checked, not developed
    assert developed() == 3


def test_develop_files_stays_within_the_memory_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    paths = [_panel(tmp_path / f"{seed}.dng", seed=seed) for seed in range(6)]
    lock, active, peak = threading.Lock(), 0, 0
    original = raw_io.develop

    def watch(path: Path):  # type: ignore[no-untyped-def]
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
        try:
            return original(path)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(raw_io, "develop", watch)
    develop_files(paths, int(2.5 * 20 * WIDTH * HEIGHT), JobContext())
    assert 1 <= peak <= 2


def test_upper_case_suffix_opens_and_tiff_is_unchanged(tmp_path: Path) -> None:
    with open_panel(_panel(tmp_path / "A.DNG")) as source:
        assert source.photo_metadata is not None and source.photo_metadata.raw is not None
    pixels = np.arange(48, dtype=np.uint16).reshape(4, 4, 3)
    tifffile.imwrite(tmp_path / "a.tif", pixels, photometric="rgb")
    with open_panel(tmp_path / "a.tif") as source:
        tile = source.read_tile(Region(0, 0, 4, 4))
        assert source.photo_metadata is not None and source.photo_metadata.raw is None
        assert clipped_samples(source, tile.region) is None
    np.testing.assert_array_equal(tile.pixels, pixels)


def test_truncated_file_names_the_file_and_leaves_no_entry(
    tmp_path: Path, cache_root: Path
) -> None:
    path = _panel(tmp_path / "a.dng")
    path.write_bytes(path.read_bytes()[:50_000])
    with pytest.raises(ValueError, match=r"a\.dng"), open_panel(path):
        pass
    with pytest.raises(ValueError, match=r"a\.dng"):
        develop_files([path], 1024**3, JobContext())
    assert _entries(cache_root) == []


def test_non_ascii_path_opens(tmp_path: Path) -> None:
    with open_panel(_panel(tmp_path / "dsç_ışık.dng")) as source:
        assert np.isfinite(_pixels(source)).all()


def test_parallel_reads_develop_once(tmp_path: Path, developed: Counter) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as first, open_panel(path) as second, ThreadPoolExecutor(8) as pool:
        results = list(pool.map(_pixels, [first, second] * 4))
    assert developed() == 1
    for result in results[1:]:
        np.testing.assert_array_equal(result, results[0])


def test_failed_write_reports_folder_and_leaves_no_entry(
    tmp_path: Path, cache_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(*_: object) -> None:
        raise OSError(errno.ENOSPC, "No space left on device")

    path = _panel(tmp_path / "a.dng")
    monkeypatch.setattr(np, "save", full)
    with open_panel(path) as source, pytest.raises(OSError) as caught:
        _pixels(source)
    assert caught.value.errno == errno.ENOSPC
    assert str(cache_root) in str(caught.value.strerror) and "a.dng" in str(caught.value)
    assert f"({-(-WIDTH * HEIGHT * 6 // 1024**2)} MiB)" in str(caught.value)
    assert _entries(cache_root) == []


def test_selected_content_forwards_clipped_samples(tmp_path: Path) -> None:
    from astromosaic.core.masks import SKY
    from astromosaic.io import select_content

    class Everything:
        source_size = (WIDTH, HEIGHT)
        sky_fingerprint = "sky"
        foreground_fingerprint = "ground"

    with open_panel(_panel(tmp_path / "a.dng")) as source:
        view = select_content(source, Everything(), SKY, 2**25)  # type: ignore[arg-type]
        clipped = clipped_samples(view, WHOLE)
        assert clipped is not None and clipped.sum() >= 20 * 30
        assert replace(view.descriptor, mask_provenance=()) == replace(
            source.descriptor, mask_provenance=()
        )


@pytest.mark.parametrize("damage", ["schema", "pixels", "zero bytes", "zip", "empty"])
def test_unusable_entry_is_replaced(tmp_path: Path, cache_root: Path, damage: str) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        expected = _pixels(source)
    folder = next(cache_root.glob("raw-*"))
    if damage == "schema":
        entry = folder / "entry.json"
        entry.write_text(entry.read_text("utf-8").replace('"schema": ', '"schema": 9'), "utf-8")
    elif damage == "pixels":
        (folder / "pixels.npy").write_bytes(b"broken")
    elif damage in ("zero bytes", "zip"):
        (folder / "pixels.npy").write_bytes(b"" if damage == "zero bytes" else b"PK\x03\x04")
        develop_files([path], 1024**3, JobContext())
    else:
        for file in folder.iterdir():
            file.unlink()
    with open_panel(path) as source:
        np.testing.assert_array_equal(_pixels(source), expected)
    assert [item.name for item in cache_root.iterdir()] == [folder.name]


def test_temporary_development_is_deleted_after_a_failed_tile(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv(CACHE_ENV, "off")
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    mask = np.ones((HEIGHT, WIDTH), np.uint8)
    mask[-1, -1] = 7
    fits.writeto(tmp_path / "mask.fits", mask)
    with (
        pytest.raises(ValueError, match="mask"),
        open_panel(_panel(tmp_path / "a.dng"), sky_mask=tmp_path / "mask.fits") as source,
    ):
        source.read_tile(Region(0, 0, 8, 8))
        assert list((tmp_path / "temp").iterdir())
        _pixels(source)
    assert list((tmp_path / "temp").iterdir()) == []


def test_develop_files_can_leave_unusable_files_to_their_reader(
    tmp_path: Path, cache_root: Path
) -> None:
    good, bad = _panel(tmp_path / "good.dng"), tmp_path / "bad.dng"
    bad.write_bytes(b"not a camera file")
    with pytest.raises(ValueError, match=r"bad\.dng"):
        develop_files([bad, good], 1024**3, JobContext())
    develop_files([bad, good], 1024**3, JobContext(), skip_unusable=True)
    assert len(_entries(cache_root)) == 1
    with pytest.raises(ValueError, match="working memory"):
        develop_files([_panel(tmp_path / "c.dng")], 1000, JobContext(), skip_unusable=True)


def test_repair_accepts_an_entry_published_meanwhile(
    tmp_path: Path, cache_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        expected = _pixels(source)
    folder = next(cache_root.glob("raw-*"))
    saved = shutil.copytree(folder, tmp_path / "saved")
    (folder / "pixels.npy").write_bytes(b"broken")

    def evict_and_publish(doomed: Path) -> bool:
        shutil.rmtree(doomed)
        shutil.copytree(saved, doomed)  # the other writer
        return True

    monkeypatch.setattr(raw_source, "evict", evict_and_publish)
    with open_panel(path) as source:
        np.testing.assert_array_equal(_pixels(source), expected)


def _damage_while_busy(
    cache_root: Path, monkeypatch: pytest.MonkeyPatch, failures: int
) -> list[Path]:
    """Damage the only entry; deleting it fails ``failures`` times, as on Windows while mapped."""
    (next(cache_root.glob("raw-*")) / "pixels.npy").write_bytes(b"broken")
    refused: list[Path] = []

    def evict(folder: Path) -> bool:
        if len(refused) < failures:
            refused.append(folder)
            return False
        return delete_entry(folder)

    monkeypatch.setattr(raw_source, "evict", evict)
    monkeypatch.setattr(raw_source, "_PUBLISH_WAIT_SECONDS", 0.001)
    return refused


def test_repair_waits_for_a_short_reader(
    tmp_path: Path, cache_root: Path, monkeypatch: pytest.MonkeyPatch, developed: Counter
) -> None:
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        expected = _pixels(source)
    refused = _damage_while_busy(cache_root, monkeypatch, 3)
    with open_panel(path) as source:
        np.testing.assert_array_equal(_pixels(source), expected)
    assert len(refused) == 3 and developed() == 2
    assert len(_entries(cache_root)) == 1
    assert not list(cache_root.glob(".*"))


def test_entry_is_flushed_before_it_is_published(
    tmp_path: Path, cache_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    steps: list[str] = []
    fsync, publish = os.fsync, raw_source._publish

    def flush(descriptor: int) -> None:
        steps.append("flush")
        fsync(descriptor)

    def rename(partial: Path, final: Path) -> None:
        steps.append("publish")
        publish(partial, final)

    monkeypatch.setattr(os, "fsync", flush)
    monkeypatch.setattr(raw_source, "_publish", rename)
    develop_files([_panel(tmp_path / "a.dng")], 1024**3, JobContext())
    assert steps == ["flush", "flush", "publish"]
    assert len(_entries(cache_root)) == 1


def test_damaged_entry_in_use_is_developed_into_a_temporary_folder(
    tmp_path: Path, cache_root: Path, monkeypatch: pytest.MonkeyPatch, developed: Counter
) -> None:
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path / "temp"))
    (tmp_path / "temp").mkdir()
    path = _panel(tmp_path / "a.dng")
    with open_panel(path) as source:
        expected = _pixels(source)
    _damage_while_busy(cache_root, monkeypatch, 10**6)
    develop_files([path], 1024**3, JobContext())
    with open_panel(path) as source:
        np.testing.assert_array_equal(_pixels(source), expected)
        assert list((tmp_path / "temp").iterdir())
    assert developed() == 2  # once for the first entry, once for the temporary folder
    assert not list((tmp_path / "temp").iterdir())
    assert not list(cache_root.glob(".*"))

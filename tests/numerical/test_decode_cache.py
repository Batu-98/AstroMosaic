"""Check the decode cache and its pyramid on synthetic panels."""

from __future__ import annotations

import threading
from collections import Counter
from dataclasses import replace
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from astropy.io.fits import Header

from astromosaic.core import PanelDescriptor, Region, SourceFingerprint, Tile
from astromosaic.core.job import JobContext, MosaicCancelled
from astromosaic.io.decode_cache import DecodeCache, _average_blocks, cache_key
from astromosaic.pipeline import mosaic
from astromosaic.pipeline.mosaic import RenderSpec, _Panel


class FakeSource:
    def __init__(self, pixels: np.ndarray, valid: np.ndarray, modified_ns: int = 1) -> None:
        self.pixels = pixels.astype(np.float32)
        self.valid = valid
        self.reads = 0
        height, width = valid.shape
        self.descriptor = PanelDescriptor(
            fingerprint=SourceFingerprint(123, modified_ns),
            width=width,
            height=height,
            channel_layout="rgb" if pixels.ndim == 3 else "mono",
            filter_name=None,
            unit=None,
            bitpix=-32,
            bscale=1.0,
            bzero=0.0,
            wcs_provenance=None,
            blank=None,
            mask_provenance=(),
        )
        self.header = Header()
        self.sky_mask_fingerprint = None
        self.photo_metadata = None

    def tile_bytes(self, region: Region) -> int:
        return 16 * region.width * region.height

    def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
        self.reads += 1
        rows, columns = region.slices
        pixels = self.pixels[rows, columns].copy()
        valid = self.valid[rows, columns].copy()
        pixels[~valid] = np.nan
        return Tile(region, pixels, valid)


def _rgb_source(
    width: int = 37, height: int = 23, *, seed: int = 4, modified_ns: int = 1
) -> FakeSource:
    rng = np.random.default_rng(seed)
    pixels = rng.normal(0.2, 0.5, (height, width, 3))  # includes negative and above-one values
    valid = rng.random((height, width)) > 0.1
    return FakeSource(pixels, valid, modified_ns=modified_ns)


def test_full_resolution_reads_the_source_and_levels_decode_once(tmp_path: Path) -> None:
    source = _rgb_source()
    cache = DecodeCache(tmp_path / "cache")

    with cache.open(source, tmp_path / "a.tif", "srgb", build_bytes=16 * 37 * 5) as cached:
        reads = source.reads
        region = Region(3, 4, 20, 11)
        tile = cached.read_tile(region)
        expected = source.read_tile(region)
    assert reads == 6  # 23 rows in strips of 4 rows: whole 2 x 2 blocks within the budget
    np.testing.assert_array_equal(tile.valid, expected.valid)
    np.testing.assert_array_equal(tile.pixels, expected.pixels)  # NaN positions match too
    assert tile.pixels.dtype == np.float32
    assert not list((tmp_path / "cache").glob("*/level1.*"))  # no full-resolution copy

    source.reads = 0
    with cache.open(source, tmp_path / "a.tif", "srgb") as cached:
        assert source.reads == 0
        cached.read_tile(Region(0, 0, 37, 23), halo=2)
    assert source.reads == 1


def test_levels_do_not_depend_on_the_strip_size(tmp_path: Path) -> None:
    source = _rgb_source(41, 29)
    source.pixels[5, 7] = np.inf  # a non-finite valid sample counts as zero, as before
    with DecodeCache(tmp_path / "a").open(
        source, tmp_path / "a.tif", "x", build_bytes=16 * 41 * 3
    ) as small:
        with DecodeCache(tmp_path / "b").open(source, tmp_path / "a.tif", "x") as whole:
            assert [lvl.factor for lvl in small.levels] == [2, 4, 8, 16]
            for a, b in zip(small.levels, whole.levels, strict=True):
                np.testing.assert_array_equal(a.valid, b.valid)
                np.testing.assert_array_equal(a.pixels, b.pixels)


def test_block_average_matches_a_direct_mean(tmp_path: Path) -> None:
    rng = np.random.default_rng(9)
    pixels = rng.normal(0.0, 2.0, (9, 7, 3)).astype(np.float32)
    valid = rng.random((9, 7)) > 0.3
    valid[0:2, 0:2] = False  # one block without data
    mean, has_data = _average_blocks(np.where(valid[..., None], pixels, np.nan), valid)
    for row in range(5):
        for column in range(4):
            block = valid[2 * row : 2 * row + 2, 2 * column : 2 * column + 2]
            values = pixels[2 * row : 2 * row + 2, 2 * column : 2 * column + 2][block]
            assert has_data[row, column] == bool(block.any())
            if block.any():
                np.testing.assert_allclose(mean[row, column], values.mean(axis=0), rtol=1e-6)
            else:
                assert np.isnan(mean[row, column]).all()


def test_trim_removes_entries_of_another_schema(tmp_path: Path) -> None:
    cache = DecodeCache(tmp_path)
    with cache.open(_rgb_source(), tmp_path / "a.tif", "srgb") as cached:
        current = cached.key
    old = tmp_path / ("0123" * 8)
    old.mkdir()
    (old / "entry.json").write_text('{"schema": 1, "levels": []}', "utf-8")
    (old / "level1.pixels.npy").write_bytes(b"x" * 64)
    tonal = tmp_path / "tonal"  # stored tonal solutions live beside the entries
    tonal.mkdir()
    (tonal / "solution.npz").write_bytes(b"x" * 64)

    cache.trim()

    assert not old.exists()
    assert cache.is_complete(current)
    assert (tonal / "solution.npz").exists()


def test_pyramid_averages_only_valid_samples(tmp_path: Path) -> None:
    pixels = np.arange(20, dtype=np.float32).reshape(4, 5)
    valid = np.ones((4, 5), dtype=bool)
    valid[0, 0] = False
    valid[2:4, 2:4] = False
    source = FakeSource(pixels, valid)

    with DecodeCache(tmp_path).open(source, tmp_path / "m.fits", "linear") as cached:
        level = cached.levels[0]
        assert level.factor == 2 and (level.height, level.width) == (2, 3)
        reduced = level.read(Region(0, 0, 3, 2))
        assert [lvl.factor for lvl in cached.levels] == [2, 4]
        chosen = cached.level_for(3.0)
        assert chosen is not None and chosen.factor == 2
        assert cached.level_for(1.5) is None  # full resolution comes from the source

    assert reduced.pixels[0, 0] == pytest.approx((1 + 5 + 6) / 3)
    assert reduced.pixels[0, 2] == pytest.approx((4 + 9) / 2)  # odd right column
    assert not reduced.valid[1, 1] and np.isnan(reduced.pixels[1, 1])
    assert reduced.valid.sum() == 5


def test_key_changes_with_fingerprint_and_settings(tmp_path: Path) -> None:
    source = _rgb_source()
    path = tmp_path / "a.tif"
    key = cache_key(path, source.descriptor, "srgb")
    changed = replace(source.descriptor, fingerprint=SourceFingerprint(123, 2))

    assert cache_key(path, changed, "srgb") != key
    assert cache_key(path, source.descriptor, "assume-srgb") != key
    assert cache_key(tmp_path / "b.tif", source.descriptor, "srgb") != key


def test_cancelled_build_leaves_no_entry(tmp_path: Path) -> None:
    source = _rgb_source()
    cache = DecodeCache(tmp_path / "cache")
    calls = iter(range(100))
    context = JobContext(is_cancelled=lambda: next(calls) >= 2)

    with pytest.raises(MosaicCancelled):
        with cache.open(
            source, tmp_path / "a.tif", "srgb", build_bytes=16 * 37 * 5, context=context
        ):
            pass

    assert list((tmp_path / "cache").iterdir()) == []
    assert not cache.is_complete(cache_key(tmp_path / "a.tif", source.descriptor, "srgb"))


def test_ensure_builds_once_and_returns_the_key(tmp_path: Path) -> None:
    source = _rgb_source()
    cache = DecodeCache(tmp_path / "cache")
    path = tmp_path / "a.tif"
    expected = cache_key(path, source.descriptor, "srgb")

    key = cache.ensure(source, path, "srgb")
    reads = source.reads

    assert key == expected
    assert reads > 0
    assert cache.ensure(source, path, "srgb") == expected
    assert source.reads == reads


def test_parallel_builds_match_sequential_builds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1 = _rgb_source(37, 23, seed=1)
    s1_plain = _rgb_source(37, 23, seed=2, modified_ns=2)
    s2 = _rgb_source(41, 29, seed=3)
    s3 = _rgb_source(33, 25, seed=5)
    panels = [
        _Panel("p1", s1, None, 1.0, plain=s1_plain),  # type: ignore[arg-type]
        _Panel("p2", s2, None, 1.0),  # type: ignore[arg-type]
        _Panel("p3", s3, None, 1.0),  # type: ignore[arg-type]
    ]
    paths = [tmp_path / "p1.tif", tmp_path / "p2.tif", tmp_path / "p3.tif"]
    cache_a = DecodeCache(tmp_path / "a")
    cache_b = DecodeCache(tmp_path / "b")
    spec = RenderSpec((0.0, 0.0), (64, 64), 1.0, max_working_bytes=1024 * 1024)
    monkeypatch.setattr(mosaic, "cpu_workers", lambda: 4)

    mosaic._build_entries(cache_a, panels, paths, lambda _: "srgb", spec, JobContext())

    for path, panel in zip(paths, panels, strict=True):
        sources = (panel.source,) if panel.plain is None else (panel.source, panel.plain)
        for source in sources:
            assert isinstance(source, FakeSource)
            assert source.reads > 0
            source.reads = 0
            with cache_a.open(source, path, "srgb") as a:
                assert source.reads == 0
                with cache_b.open(source, path, "srgb") as b:
                    assert [lvl.factor for lvl in a.levels] == [lvl.factor for lvl in b.levels]
                    for lvl_a, lvl_b in zip(a.levels, b.levels, strict=True):
                        np.testing.assert_array_equal(lvl_a.valid, lvl_b.valid)
                        np.testing.assert_array_equal(lvl_a.pixels, lvl_b.pixels)


def test_failed_parallel_build_is_left_to_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FailingSource(FakeSource):
        def read_tile(self, region: Region, *, halo: int = 0) -> Tile:
            raise ValueError("corrupt tile")

    base = _rgb_source(37, 23, seed=1)
    bad = FailingSource(base.pixels, base.valid)
    good1 = _rgb_source(41, 29, seed=2)
    good2 = _rgb_source(33, 25, seed=3)
    panels = [
        _Panel("bad", bad, None, 1.0),  # type: ignore[arg-type]
        _Panel("good1", good1, None, 1.0),  # type: ignore[arg-type]
        _Panel("good2", good2, None, 1.0),  # type: ignore[arg-type]
    ]
    paths = [tmp_path / "bad.tif", tmp_path / "good1.tif", tmp_path / "good2.tif"]
    cache = DecodeCache(tmp_path / "cache")
    spec = RenderSpec((0.0, 0.0), (64, 64), 1.0, max_working_bytes=1024 * 1024)
    monkeypatch.setattr(mosaic, "cpu_workers", lambda: 4)

    mosaic._build_entries(cache, panels, paths, lambda _: "srgb", spec, JobContext())

    assert not cache.is_complete(cache_key(paths[0], bad.descriptor, "srgb"))
    assert cache.is_complete(cache_key(paths[1], good1.descriptor, "srgb"))
    assert cache.is_complete(cache_key(paths[2], good2.descriptor, "srgb"))
    assert len(list(cache.root.glob("*/entry.json"))) == 2


def test_single_panel_is_not_built_in_the_pool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = _rgb_source()
    panel = _Panel("p1", source, None, 1.0)  # type: ignore[arg-type]
    path = tmp_path / "p1.tif"
    cache = DecodeCache(tmp_path / "cache")
    spec = RenderSpec((0.0, 0.0), (64, 64), 1.0, max_working_bytes=1024 * 1024)
    monkeypatch.setattr(mosaic, "cpu_workers", lambda: 4)

    mosaic._build_entries(cache, [panel], [path], lambda _: "srgb", spec, JobContext())

    assert source.reads == 0
    assert not cache.is_complete(cache_key(path, source.descriptor, "srgb"))


def test_parallel_build_leaves_an_oversized_strip_to_the_caller(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class OversizedSource(FakeSource):
        def tile_bytes(self, region: Region) -> int:
            return 10**12

    base = _rgb_source(37, 23, seed=1)
    big = OversizedSource(base.pixels, base.valid)
    good1 = _rgb_source(41, 29, seed=2)
    good2 = _rgb_source(33, 25, seed=3)
    panels = [
        _Panel("big", big, None, 1.0),  # type: ignore[arg-type]
        _Panel("good1", good1, None, 1.0),  # type: ignore[arg-type]
        _Panel("good2", good2, None, 1.0),  # type: ignore[arg-type]
    ]
    paths = [tmp_path / "big.tif", tmp_path / "good1.tif", tmp_path / "good2.tif"]
    cache = DecodeCache(tmp_path / "cache")
    spec = RenderSpec((0.0, 0.0), (64, 64), 1.0, max_working_bytes=1024 * 1024)
    monkeypatch.setattr(mosaic, "cpu_workers", lambda: 4)

    mosaic._build_entries(cache, panels, paths, lambda _: "srgb", spec, JobContext())

    assert big.reads == 0
    assert not cache.is_complete(cache_key(paths[0], big.descriptor, "srgb"))
    assert cache.is_complete(cache_key(paths[1], good1.descriptor, "srgb"))
    assert cache.is_complete(cache_key(paths[2], good2.descriptor, "srgb"))


def test_parallel_build_skips_complete_entries(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    s1 = _rgb_source(37, 23, seed=1)
    s2 = _rgb_source(41, 29, seed=2)
    s3 = _rgb_source(33, 25, seed=3)
    panels = [
        _Panel("p1", s1, None, 1.0),  # type: ignore[arg-type]
        _Panel("p2", s2, None, 1.0),  # type: ignore[arg-type]
        _Panel("p3", s3, None, 1.0),  # type: ignore[arg-type]
    ]
    paths = [tmp_path / "p1.tif", tmp_path / "p2.tif", tmp_path / "p3.tif"]
    cache = DecodeCache(tmp_path / "cache")
    cache.ensure(s1, paths[0], "srgb")
    cache.ensure(s2, paths[1], "srgb")
    s1.reads = 0
    s2.reads = 0
    spec = RenderSpec((0.0, 0.0), (64, 64), 1.0, max_working_bytes=1024 * 1024)
    monkeypatch.setattr(mosaic, "cpu_workers", lambda: 4)

    mosaic._build_entries(cache, panels, paths, lambda _: "srgb", spec, JobContext())

    assert s1.reads == 0
    assert s2.reads == 0
    assert s3.reads == 0
    assert not cache.is_complete(cache_key(paths[2], s3.descriptor, "srgb"))


def test_duplicate_panels_build_one_entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    shared = _rgb_source(37, 23, seed=1)
    other = _rgb_source(41, 29, seed=2)
    panels = [
        _Panel("p1", shared, None, 1.0),  # type: ignore[arg-type]
        _Panel("p1_dup", shared, None, 1.0),  # type: ignore[arg-type]
        _Panel("p2", other, None, 1.0),  # type: ignore[arg-type]
    ]
    shared_path = tmp_path / "p1.tif"
    other_path = tmp_path / "p2.tif"
    paths = [shared_path, shared_path, other_path]
    cache = DecodeCache(tmp_path / "cache")
    original_ensure = cache.ensure_group
    ensure_calls: Counter[str] = Counter()
    lock = threading.Lock()

    def counting(*args: Any, **kwargs: Any) -> list[str]:
        keys = original_ensure(*args, **kwargs)
        with lock:
            ensure_calls.update(keys)
        return keys

    monkeypatch.setattr(cache, "ensure_group", counting)
    spec = RenderSpec((0.0, 0.0), (64, 64), 1.0, max_working_bytes=1024 * 1024)
    monkeypatch.setattr(mosaic, "cpu_workers", lambda: 4)

    mosaic._build_entries(cache, panels, paths, lambda _: "srgb", spec, JobContext())

    shared_key = cache_key(shared_path, shared.descriptor, "srgb")
    other_key = cache_key(other_path, other.descriptor, "srgb")
    assert ensure_calls[shared_key] == 1
    assert ensure_calls[other_key] == 1
    assert cache.is_complete(shared_key)
    assert cache.is_complete(other_key)
    assert (cache.entry(shared_key) / "entry.json").is_file()
    assert len(list(cache.root.glob("*/entry.json"))) == 2


def test_build_returns_when_the_entry_is_complete(tmp_path: Path) -> None:
    source = _rgb_source()
    cache = DecodeCache(tmp_path / "cache")
    path = tmp_path / "a.tif"
    key = cache.ensure(source, path, "srgb")
    entry_dir = cache.entry(key)
    entry_file = entry_dir / "entry.json"
    entry_text = entry_file.read_text("utf-8")
    level_files = sorted(p.name for p in entry_dir.iterdir())
    source.reads = 0

    cache._build(source, key, 10**6, JobContext())

    assert source.reads == 0
    assert entry_file.read_text("utf-8") == entry_text
    assert sorted(p.name for p in entry_dir.iterdir()) == level_files


def _entry(root: Path, name: str, size: int) -> Path:
    folder = root / name
    folder.mkdir(parents=True)
    (folder / "entry.json").write_text("{}", "utf-8")
    (folder / "data.npy").write_bytes(bytes(size))
    return folder


def test_an_unchanged_cache_is_not_measured_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "cache"
    _entry(root, "labels-a", 1000)
    trims: list[int] = []
    trim = DecodeCache.trim

    def counted(self: DecodeCache, keep: frozenset[str] = frozenset()) -> int:
        trims.append(self.limit_bytes)
        return trim(self, keep)

    monkeypatch.setattr(DecodeCache, "trim", counted)
    DecodeCache(root, 5000).trim_changed()
    DecodeCache(root, 5000).trim_changed()
    assert trims == [5000]
    _entry(root, "labels-b", 9000)  # by any process
    DecodeCache(root, 5000).trim_changed(frozenset({"labels-a"}))
    assert trims == [5000, 5000] and not (root / "labels-b").exists()
    DecodeCache(root, 5000).trim_changed()
    assert len(trims) == 2
    DecodeCache(root, 500).trim_changed()  # another limit
    assert len(trims) == 3 and not (root / "labels-a").exists()


def test_a_cache_over_its_limit_is_measured_until_it_fits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "cache"
    kept = _entry(root, "labels-a", 9000)
    cache = DecodeCache(root, 5000)
    cache.trim_changed(frozenset({"labels-a"}))  # in use now, so it stays
    assert kept.exists()
    cache.trim_changed()
    assert not kept.exists()

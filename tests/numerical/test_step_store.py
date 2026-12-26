import os
from multiprocessing import get_context
from pathlib import Path

import numpy as np
import pytest
from numpy.typing import NDArray

from astromosaic.core.job import MosaicCancelled
from astromosaic.core.step_counts import step_counts
from astromosaic.io.decode_cache import CACHE_ENV, user_cache_folder
from astromosaic.pipeline import step_store
from astromosaic.pipeline.step_store import (
    STORE_ENV,
    Inputs,
    Step,
    StepStore,
    default_step_store,
)

type Array = NDArray[np.float64]

ARRAY: Step[Array] = Step(
    "test-array", 1, lambda value: {"value": value}, lambda data: np.asarray(data["value"])
)
VALUE = np.array([1.0, np.nan, -0.0, 1e-300])


class _Compute:
    def __init__(self, value: Array = VALUE) -> None:
        self.calls = 0
        self.value = value

    def __call__(self) -> Array:
        self.calls += 1
        return self.value


def _files(root: Path) -> list[Path]:
    return sorted(root.iterdir()) if root.is_dir() else []


def test_a_result_is_computed_once(tmp_path: Path) -> None:
    store, compute, before = StepStore(tmp_path), _Compute(), step_counts()

    first = store.get(ARRAY, ("a", 1), compute)
    second = store.get(ARRAY, ("a", 1), compute)

    assert compute.calls == 1
    np.testing.assert_array_equal(first, second)
    # The step functions count what they compute; the store counts only what it reuses.
    assert step_counts().since(before).counts == (("test-array", "memory", 1),)


def test_a_new_store_reads_the_file(tmp_path: Path) -> None:
    StepStore(tmp_path).get(ARRAY, ("a",), _Compute())
    compute, before = _Compute(), step_counts()

    value = StepStore(tmp_path).get(ARRAY, ("a",), compute)

    assert compute.calls == 0
    assert value.tobytes() == VALUE.tobytes()
    assert step_counts().since(before).of("test-array", "disk") == 1


def test_a_result_that_is_none_is_found_again(tmp_path: Path) -> None:
    nothing: Step[None] = Step("test-none", 1, lambda value: {}, lambda data: None)
    calls: list[int] = []

    for store in (StepStore(tmp_path), StepStore(tmp_path)):
        assert store.get(nothing, (), lambda: calls.append(1)) is None

    assert calls == [1]


def test_each_part_of_the_key_counts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store, compute = StepStore(tmp_path), _Compute()
    base: Inputs = ("path", 1, 2.0, True, None, b"x", ("inner", 3))
    store.get(ARRAY, base, compute)

    others: Inputs = ("path2", 2, 2.5, 1, 0, b"y", ("inner", 4))
    for index, other in enumerate(others):
        store.get(ARRAY, (*base[:index], other, *base[index + 1 :]), compute)
        assert compute.calls == index + 2
    renamed = Step("other", 1, ARRAY.encode, ARRAY.decode)
    raised = Step("test-array", 2, ARRAY.encode, ARRAY.decode)
    store.get(renamed, base, compute)
    store.get(raised, base, compute)
    assert compute.calls == 10
    monkeypatch.setattr(step_store, "version", lambda _: "99.0")
    store.get(ARRAY, base, compute)
    assert compute.calls == 11


@pytest.mark.parametrize("value", [object(), np.float64(1.0), [1], Path("a"), (1, {2: 3})])
def test_other_input_types_are_refused(tmp_path: Path, value: object) -> None:
    with pytest.raises(TypeError, match="step input"):
        StepStore(tmp_path).get(ARRAY, (value,), _Compute())  # type: ignore[arg-type]


@pytest.mark.parametrize("error", [MosaicCancelled("stop"), ValueError("no")])
def test_a_failed_or_cancelled_step_stores_nothing(tmp_path: Path, error: Exception) -> None:
    store, compute = StepStore(tmp_path), _Compute()

    def fail() -> Array:
        raise error

    with pytest.raises(type(error)):
        store.get(ARRAY, ("a",), fail)

    assert _files(tmp_path) == []
    store.get(ARRAY, ("a",), compute)
    assert compute.calls == 1


def _with_zip_byte(data: bytes, offset: int, value: int) -> bytes:
    """``data`` with one byte of the first entry in the zip directory replaced."""
    at = data.index(b"PK\x01\x02") + offset
    return data[:at] + bytes([value]) + data[at + 1 :]


@pytest.mark.parametrize(
    "damage", ["broken", "short", "empty", "changed", "encrypted", "method"]
)
def test_a_damaged_file_is_computed_again(tmp_path: Path, damage: str) -> None:
    StepStore(tmp_path).get(ARRAY, ("a",), _Compute())
    (path,) = _files(tmp_path)
    data = path.read_bytes()
    changed = data.replace(VALUE.tobytes(), bytes(VALUE.nbytes))
    assert changed != data
    path.write_bytes(
        {
            "broken": b"broken",
            "short": data[:-40],
            "empty": b"",
            "changed": changed,
            "encrypted": _with_zip_byte(data, 8, 1),
            "method": _with_zip_byte(data, 10, 99),
        }[damage]
    )
    compute = _Compute()

    value = StepStore(tmp_path).get(ARRAY, ("a",), compute)

    assert compute.calls == 1
    np.testing.assert_array_equal(value, VALUE)
    again = _Compute()
    StepStore(tmp_path).get(ARRAY, ("a",), again)
    assert again.calls == 0  # the damaged file was replaced


def test_a_folder_that_cannot_be_written_is_ignored(tmp_path: Path) -> None:
    blocked = tmp_path / "file"
    blocked.write_bytes(b"")
    store, compute = StepStore(blocked), _Compute()

    np.testing.assert_array_equal(store.get(ARRAY, ("a",), compute), VALUE)
    store.get(ARRAY, ("a",), compute)

    assert compute.calls == 1  # the memory still serves this process
    store.trim()


def test_trim_removes_the_oldest_use_first(tmp_path: Path) -> None:
    store = StepStore(tmp_path)
    for index in range(4):
        store.get(ARRAY, (index,), _Compute())
        for path in _files(tmp_path):
            os.utime(path, (path.stat().st_mtime - 100,) * 2)
    size = _files(tmp_path)[0].stat().st_size
    StepStore(tmp_path).get(ARRAY, (0,), _Compute())  # the oldest file is used again
    stale = tmp_path / f".{'0' * 64}.1-ab.npz"
    stale.write_bytes(b"x")
    os.utime(stale, (0, 0))
    fresh = tmp_path / f".{'0' * 64}.2-ab.npz"
    fresh.write_bytes(b"x")

    StepStore(tmp_path, limit_bytes=2 * size + size // 2).trim()

    assert not stale.exists() and fresh.exists()
    kept = []
    for index in range(4):
        compute = _Compute()
        StepStore(tmp_path, limit_bytes=0).get(ARRAY, (index,), compute)
        kept.append(compute.calls == 0)
    assert kept == [True, False, False, True]


def _share(root: str, seed: int) -> None:
    for turn in range(200):
        store = StepStore(Path(root))
        expected = np.full(2000, float(turn % 10))
        value = store.get(ARRAY, ("shared", turn % 10), lambda e=expected: e)  # type: ignore[misc]
        assert np.array_equal(value, expected), (seed, turn)


def test_two_processes_share_the_store(tmp_path: Path) -> None:
    spawn = get_context("spawn")
    workers = [spawn.Process(target=_share, args=(str(tmp_path), seed)) for seed in range(2)]
    for worker in workers:
        worker.start()
    for worker in workers:
        worker.join(60)

    assert [worker.exitcode for worker in workers] == [0, 0]
    assert len(_files(tmp_path)) == 10


def test_off_keeps_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv(STORE_ENV, "off")
    compute = _Compute()

    default_step_store().get(ARRAY, ("a",), compute)
    default_step_store().get(ARRAY, ("a",), compute)

    assert compute.calls == 2


def test_default_folder(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.delenv(STORE_ENV)

    monkeypatch.setenv(CACHE_ENV, str(tmp_path / "x"))
    assert default_step_store().root == tmp_path / "x-steps"
    assert default_step_store() is default_step_store()

    monkeypatch.setenv(CACHE_ENV, "off")
    standard = default_step_store().root
    assert standard is not None and standard.name == "steps"
    monkeypatch.delenv(CACHE_ENV)
    assert default_step_store().root == standard

    monkeypatch.setenv(STORE_ENV, str(tmp_path / "own"))
    assert default_step_store().root == tmp_path / "own"
    assert not (tmp_path / "own").exists()  # asking for the store creates no folder


def test_a_decode_cache_at_a_drive_root_uses_the_user_cache(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv(STORE_ENV, raising=False)
    monkeypatch.setenv(CACHE_ENV, Path(Path.cwd().anchor).as_posix())
    assert default_step_store().root == user_cache_folder("steps")

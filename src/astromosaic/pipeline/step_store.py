"""Results of the panel steps that do not depend on the view, kept in memory and on disk.

Each result is a small ``.npz`` file named after the hash of everything it depends on: the
step's name and version, the application version and the caller's inputs. A changed input
gives another name, so an outdated result is never read. The files only save time: one that
cannot be read or written is computed again.
"""

from __future__ import annotations

import logging
import os
import time
import zlib
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from hashlib import sha256
from importlib.metadata import version
from io import BytesIO
from pathlib import Path
from threading import Lock
from typing import Any, cast
from zipfile import BadZipFile

import numpy as np
from numpy.typing import NDArray

from astromosaic.core.step_counts import record_step
from astromosaic.io.decode_cache import CACHE_ENV, user_cache_folder
from astromosaic.io.partials import partial_path

type Inputs = tuple[str | int | float | bool | bytes | None | Inputs, ...]

STORE_ENV = "ASTROMOSAIC_STEP_STORE"
DEFAULT_LIMIT_BYTES = 1024**3
_MEMORY_RESULTS = 256
_WRITES_PER_TRIM = 32
_STALE_PART_SECONDS = 24 * 3600
_OFF = {"off", "0", "false", "no"}
# A damaged zip directory can also ask for a password or an unknown method (RuntimeError).
_UNREADABLE = (
    OSError,
    ValueError,
    KeyError,
    TypeError,
    EOFError,
    RuntimeError,
    BadZipFile,
    zlib.error,
)
_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Step[T]:
    """One kind of result. Raise ``version`` whenever the code behind it changes."""

    name: str
    version: int
    encode: Callable[[T], dict[str, NDArray[Any]]]
    decode: Callable[[Mapping[str, NDArray[Any]]], T]


@dataclass(frozen=True, slots=True)
class Found[T]:
    """A stored result, which may itself be None."""

    value: T


def _check_inputs(inputs: object) -> None:
    """Refuse inputs whose text could name an address or lose digits."""
    if type(inputs) is tuple:
        for item in inputs:
            _check_inputs(item)
    elif type(inputs) not in (str, int, float, bool, bytes, type(None)):
        raise TypeError(f"A step input must be a plain value, not {type(inputs).__name__}.")


class StepStore:
    """A folder of step results; ``root`` None keeps nothing, not even in memory."""

    def __init__(self, root: Path | None, limit_bytes: int = DEFAULT_LIMIT_BYTES) -> None:
        self.root = root
        self.limit_bytes = limit_bytes
        self._lock = Lock()
        self._memory: OrderedDict[str, Found[Any]] = OrderedDict()
        self._writes = 0

    def get[T](self, step: Step[T], inputs: Inputs, compute: Callable[[], T]) -> T:
        """The stored result, or that of ``compute``, which is then stored."""
        found = self.load(step, inputs)
        if found is not None:
            return found.value
        value = compute()
        self.save(step, inputs, value)
        return value

    def load[T](self, step: Step[T], inputs: Inputs) -> Found[T] | None:
        key = _key(step, inputs)
        if self.root is None:
            return None
        with self._lock:
            known = self._memory.get(key)
            if known is not None:
                self._memory.move_to_end(key)
        if known is not None:
            record_step(step.name, "memory")
            return cast(Found[T], known)
        path = self.root / f"{key}.npz"
        try:
            with np.load(BytesIO(path.read_bytes()), allow_pickle=False) as data:
                found = Found(step.decode({name: data[name] for name in data.files}))
        except FileNotFoundError:
            return None
        except _UNREADABLE as error:
            _log.info("A saved %s result is not readable (%s).", step.name, type(error).__name__)
            return None
        try:
            os.utime(path)  # recently used, for trimming
        except OSError:
            pass
        self._remember(key, found)
        record_step(step.name, "disk")
        return found

    def save[T](self, step: Step[T], inputs: Inputs, value: T) -> None:
        key = _key(step, inputs)
        if self.root is None:
            return
        self._remember(key, Found(value))
        partial = partial_path(self.root, key, ".npz")
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            try:
                np.savez(partial, **cast(dict[str, Any], step.encode(value)))
                os.replace(partial, self.root / f"{key}.npz")
            finally:
                partial.unlink(missing_ok=True)
        except OSError as error:
            _log.info("A %s result was not saved (%s).", step.name, type(error).__name__)
            return
        with self._lock:
            self._writes += 1
            due = self._writes % _WRITES_PER_TRIM == 0
        if due:
            self.trim()

    def trim(self) -> None:
        """Delete the least recently used results until the store fits its limit."""
        if self.root is None:
            return
        files = []
        try:
            for path in self.root.glob("*.npz"):
                try:
                    status = path.stat()
                    if not path.name.startswith("."):
                        files.append((status.st_mtime, status.st_size, path))
                    elif time.time() - status.st_mtime > _STALE_PART_SECONDS:
                        path.unlink()
                except OSError:
                    continue  # another process removed or replaced it
        except OSError:
            return
        total = sum(size for _, size, _ in files)
        for _, size, path in sorted(files, key=lambda item: item[0]):
            if total <= self.limit_bytes:
                break
            try:
                path.unlink()
            except OSError:
                continue
            total -= size

    def _remember(self, key: str, found: Found[Any]) -> None:
        with self._lock:
            self._memory[key] = found
            self._memory.move_to_end(key)
            while len(self._memory) > _MEMORY_RESULTS:
                self._memory.popitem(last=False)


def _key(step: Step[Any], inputs: Inputs) -> str:
    _check_inputs(inputs)
    text = repr((step.name, step.version, version("astromosaic"), inputs))
    return sha256(text.encode("utf-8")).hexdigest()


_stores_lock = Lock()
_stores: dict[Path | None, StepStore] = {}


def default_step_store() -> StepStore:
    """The store of this process for the current settings.

    ``ASTROMOSAIC_STEP_STORE`` selects a folder, or ``off``. Otherwise the store is the
    ``steps`` folder of the user's cache, or ``<folder>-steps`` beside a decode cache that
    ``ASTROMOSAIC_DECODE_CACHE`` puts elsewhere. Nothing is beside a drive's root folder.
    """
    setting = os.environ.get(STORE_ENV, "").strip()
    cache = os.environ.get(CACHE_ENV, "").strip()
    root: Path | None
    if setting.lower() in _OFF:
        root = None
    elif setting:
        root = Path(setting)
    elif cache and cache.lower() not in _OFF and Path(cache).name:
        root = Path(cache).with_name(f"{Path(cache).name}-steps")
    else:
        root = user_cache_folder("steps")
    with _stores_lock:
        return _stores.setdefault(root, StepStore(root))

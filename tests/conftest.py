"""Session-wide test settings."""

import gc
import os
from collections.abc import Iterator

import pytest

from astromosaic.io.decode_cache import CACHE_ENV
from astromosaic.pipeline.step_store import STORE_ENV


@pytest.fixture(autouse=True, scope="session")
def _session_decode_cache(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Keep the decode cache out of the user's profile while still exercising it."""
    previous = os.environ.get(CACHE_ENV)
    if previous is None or previous.strip().lower() != "off":
        os.environ[CACHE_ENV] = str(tmp_path_factory.mktemp("decode-cache"))
    yield
    if previous is None:
        os.environ.pop(CACHE_ENV, None)
    else:
        os.environ[CACHE_ENV] = previous


@pytest.fixture(autouse=True, scope="session")
def _session_step_store(tmp_path_factory: pytest.TempPathFactory) -> Iterator[None]:
    """Keep saved panel steps out of the user's profile while still exercising them."""
    previous = os.environ.get(STORE_ENV)
    if previous is None or previous.strip().lower() != "off":
        os.environ[STORE_ENV] = str(tmp_path_factory.mktemp("step-store"))
    yield
    if previous is None:
        os.environ.pop(STORE_ENV, None)
    else:
        os.environ[STORE_ENV] = previous


@pytest.fixture(autouse=True, scope="session")
def _no_preview_process() -> Iterator[None]:
    """Windows of tests prepare previews themselves; the tests of the process turn it on."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("ASTROMOSAIC_PREVIEW_WORKER", "off")
        yield


@pytest.fixture(autouse=True, scope="session")
def _main_thread_garbage_collection() -> Iterator[None]:
    """Collect cycles on the test thread only, as the desktop does.

    A worker thread that runs the collector can destroy Qt objects created on
    the GUI thread and crash the process.
    """
    gc.disable()
    yield
    gc.enable()


@pytest.fixture(autouse=True)
def _collect_after_each_test() -> Iterator[None]:
    yield
    gc.collect()


@pytest.fixture(autouse=True)
def _hide_installed_star_catalog(monkeypatch: pytest.MonkeyPatch) -> None:
    """Keep tests independent of any star catalog installed on the machine."""
    from astromosaic.astrometry import star_catalog

    monkeypatch.setattr(star_catalog, "default_catalog_dirs", list)
    monkeypatch.delenv(star_catalog.CATALOG_ENV, raising=False)

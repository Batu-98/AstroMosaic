"""Session-wide test settings."""

import os
from collections.abc import Iterator

import pytest

from astromosaic.io.decode_cache import CACHE_ENV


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

"""Names of unfinished cache files and folders, which carry the process that writes them."""

from __future__ import annotations

import os
import re
import shutil
from pathlib import Path
from uuid import uuid4


def partial_path(root: Path, name: str, suffix: str = ".part") -> Path:
    """A new path in ``root`` for the unfinished ``name``: ``.<name>.<pid>-<uuid><suffix>``."""
    return root / f".{name}.{os.getpid()}-{uuid4().hex}{suffix}"


def remove_partials(root: Path, pid: int) -> None:
    """Delete what the ended process ``pid`` left unfinished in ``root``."""
    name = re.compile(rf"\..+\.{pid}-[0-9a-f]{{32}}\.\w+")
    try:
        left = [path for path in root.iterdir() if name.fullmatch(path.name)]
    except OSError:
        return
    for path in left:
        try:
            if path.is_dir():
                shutil.rmtree(path, ignore_errors=True)
            else:
                path.unlink(missing_ok=True)
        except OSError:
            continue  # trimmed later, as before

"""What the saved panel steps depend on, written as inputs of the step store.

A step's own ``Step`` stands beside the code that computes it, so that its version is raised
together with that code.
"""

from __future__ import annotations

import os
from hashlib import sha256
from pathlib import Path

from astromosaic.core.masks import SourceMask
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.io import PanelSource
from astromosaic.pipeline.enhancement import EnhancedRaster
from astromosaic.pipeline.photo_color import raw_settings
from astromosaic.pipeline.step_store import Inputs


def pixels_inputs(
    path: Path,
    source: PanelSource,
    enhanced: EnhancedRaster | None,
    raw_white_balance: RawWhiteBalance | None,
    keep_icc: bool,
) -> Inputs:
    """Everything that decides the pixels ``source`` returns when it reads ``path``."""
    descriptor = source.descriptor
    full = str(path.resolve())
    balance = raw_white_balance
    return (
        full.lower() if os.name == "nt" else full,
        descriptor.fingerprint.size_bytes,
        descriptor.fingerprint.modified_ns,
        descriptor.width,
        descriptor.height,
        None if enhanced is None else enhanced.record.key,
        None if balance is None else (*(float(x) for x in balance.multipliers), balance.camera),
        keep_icc,
        raw_settings(source),
    )


def mask_inputs(mask: SourceMask) -> Inputs:
    """The mask's cells and the size of the source they cover."""
    width, height = mask.source_size
    return (int(width), int(height), sha256(mask.labels).hexdigest())

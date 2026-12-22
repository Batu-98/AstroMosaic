"""Integration test for the real RC Astro CLI when installed locally."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import tifffile

from astromosaic.external.rc_astro import (
    MIN_SCHEMA_VERSION,
    find_executable,
    probe,
    run_product,
)


def test_real_rc_astro_cli(tmp_path: Path) -> None:
    executable = find_executable()
    if executable is None:
        pytest.skip("RC Astro CLI not installed")

    setup = probe(executable)
    assert setup.schema_version >= MIN_SCHEMA_VERSION

    nxt = setup.products.get("nxt")
    if nxt is None or not nxt.licensed:
        pytest.skip("NoiseXTerminator is not licensed")

    rng = np.random.default_rng(42)
    image = rng.uniform(0.01, 0.2, size=(64, 64, 3)).astype(np.float32)
    input_path = tmp_path / "input.tif"
    output_path = tmp_path / "output.tif"
    tifffile.imwrite(input_path, image, photometric="rgb")

    result = run_product(setup, "nxt", input_path, output_path, options={"denoise": 0.5})
    assert result.output.is_file()

    denoised = tifffile.imread(result.output)
    assert denoised.shape == image.shape
    assert np.all(np.isfinite(denoised))

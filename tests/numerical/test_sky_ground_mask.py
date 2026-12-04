import numpy as np
from scipy.ndimage import gaussian_filter

from astromosaic.core import Region, Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import FOREGROUND, SKY, SourceMask
from astromosaic.pipeline.masking import horizon_labels, propose_mask
from astromosaic.pipeline.sky_ground_mask import (
    REVIEW_DISAGREEMENT,
    estimate_mask,
)

_SIZE = (7680, 5000)  # its mask grid is the 384 x 250 thumbnail


def _starry_sky(rng: np.random.Generator, height: int = 250, width: int = 384) -> np.ndarray:
    y, x = np.mgrid[0:height, 0:width]
    radius = np.hypot(x - width / 2, y - height / 2) / np.hypot(width, height) * 2
    sky = 1000 * (1 - 0.4 * radius**2) + rng.normal(0, 25, (height, width))
    stars = rng.random((height, width)) < 0.01
    sky[stars] += rng.uniform(200, 3000, int(stars.sum()))
    return np.asarray(sky, dtype=np.float64)


def _tile(luma: np.ndarray) -> Tile:
    height, width = luma.shape
    return Tile(
        Region(0, 0, width, height),
        luma.astype(np.float32),
        np.ones((height, width), dtype=np.bool_),
    )


def _horizon_scene(*, tree: bool) -> tuple[Tile, np.ndarray, np.ndarray]:
    rng = np.random.default_rng(5501)
    sky = _starry_sky(rng)
    height, width = sky.shape
    y, x = np.mgrid[0:height, 0:width]
    ground = y > 190 + 10 * np.sin(x / 25)
    sky[ground] = 150 + rng.normal(0, 8, int(ground.sum()))
    crown = np.zeros_like(ground)
    if tree:
        crown = (x - 90) ** 2 / 40**2 + (y - 150) ** 2 / 70**2 < 1
        foliage = gaussian_filter(rng.normal(0, 1, (height, width)), 1.5) * 1500 + 1800
        sky[crown] = foliage[crown]
    return _tile(sky), ground, crown


def test_clean_horizon_gives_an_auto_mask_without_crossings() -> None:
    thumb, ground, _ = _horizon_scene(tree=False)
    estimate = estimate_mask(thumb, _SIZE, JobContext())
    assert estimate.suggestion == "mixed" and estimate.state == "auto"
    assert estimate.mask is not None
    labels = estimate.mask.grid()
    assert labels.shape == ground.shape
    assert not np.any((labels == SKY) & ground)
    assert not np.any((labels == FOREGROUND) & ~ground)
    assert np.mean(labels[~ground] == SKY) > 0.8
    assert np.mean(labels[ground] == FOREGROUND) > 0.8


def test_lit_tree_above_the_horizon_is_flagged_for_review() -> None:
    thumb, ground, crown = _horizon_scene(tree=True)
    estimate = estimate_mask(thumb, _SIZE, JobContext())
    assert estimate.state == "review"
    assert estimate.disagreement > REVIEW_DISAGREEMENT
    assert estimate.mask is not None
    assert not np.any(estimate.mask.grid()[crown] == SKY)


def test_sky_only_frame_gives_no_mask() -> None:
    thumb = _tile(_starry_sky(np.random.default_rng(77)))
    estimate = estimate_mask(thumb, _SIZE, JobContext())
    assert (estimate.suggestion, estimate.mask, estimate.state) == ("sky-only", None, "auto")


def test_propose_mask_uses_the_horizon_labels() -> None:
    thumb, _, _ = _horizon_scene(tree=False)
    suggestion, labels = horizon_labels(thumb)
    assert suggestion == "mixed"
    assert propose_mask(thumb, _SIZE, JobContext()) == SourceMask(_SIZE, labels.tobytes())

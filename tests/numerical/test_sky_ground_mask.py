import numpy as np
import pytest
from scipy.ndimage import distance_transform_edt, gaussian_filter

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
        # Needle-scale texture: real lit foliage keeps its contrast at the thumbnail scale.
        foliage = gaussian_filter(rng.normal(0, 1, (height, width)), 0.8) * 1500 + 1800
        sky[crown] = foliage[crown]
    return _tile(sky), ground, crown


def _labels(thumb: Tile) -> np.ndarray:
    estimate = estimate_mask(thumb, _SIZE, JobContext())
    assert estimate.suggestion == "mixed" and estimate.mask is not None
    labels = estimate.mask.grid()
    assert set(np.unique(labels)) <= {SKY, FOREGROUND}  # sky, and the rest is ground
    return labels


def test_clean_horizon_gives_an_auto_sky_and_ground_mask() -> None:
    thumb, ground, _ = _horizon_scene(tree=False)
    estimate = estimate_mask(thumb, _SIZE, JobContext())
    assert estimate.state == "auto"
    labels = _labels(thumb)
    assert labels.shape == ground.shape
    assert np.mean(labels[~ground] == SKY) > 0.95
    assert np.all(labels[ground] == FOREGROUND)


def test_lit_tree_above_the_horizon_is_ground() -> None:
    thumb, _, crown = _horizon_scene(tree=True)
    assert np.all(_labels(thumb)[crown] == FOREGROUND)


def test_lit_foreground_the_horizon_misses_is_ground() -> None:
    rng = np.random.default_rng(808)
    sky = _starry_sky(rng)
    height, width = sky.shape
    y, x = np.mgrid[0:height, 0:width]
    trees = y > 120 + 40 * np.sin(x / 13) * np.cos(x / 31)
    foliage = gaussian_filter(rng.normal(0, 1, (height, width)), 1.2) * 4000 + 3000
    sky[trees] = foliage[trees]
    labels = _labels(_tile(sky))
    assert np.mean(labels[trees] == FOREGROUND) > 0.98
    assert np.mean(labels[y < 60] == SKY) > 0.95


def test_dark_tree_with_noise_peaks_is_ground() -> None:
    rng = np.random.default_rng(909)
    sky = _starry_sky(rng)
    height, width = sky.shape
    y, x = np.mgrid[0:height, 0:width]
    crown = (x - 200) ** 2 / 70**2 + (y - 250) ** 2 / 130**2 < 1
    dark = 200 + rng.normal(0, 25, (height, width))
    peaks = rng.random((height, width)) < 0.01
    dark[peaks] += rng.uniform(200, 800, int(peaks.sum()))  # glints that look like stars
    sky[crown] = dark[crown]
    labels = _labels(_tile(sky))
    assert np.mean(labels[crown] == FOREGROUND) > 0.98


def test_milky_way_patches_stay_sky() -> None:
    rng = np.random.default_rng(1010)
    sky = _starry_sky(rng)
    height, width = sky.shape
    y, x = np.mgrid[0:height, 0:width]
    ground = y > 200
    sky[ground] = 150 + rng.normal(0, 8, int(ground.sum()))
    band = (np.abs(y - 40 - 0.3 * x) < 18) & (x > 40) & (x < 340)
    clouds = gaussian_filter(rng.normal(0, 1, (height, width)), 3) * 2500 + 900
    sky[band] += clouds[band]
    labels = _labels(_tile(sky))
    assert np.mean(labels[band] == SKY) > 0.98
    assert np.all(labels[ground] == FOREGROUND)


def test_faint_milky_way_touching_a_tree_stays_sky_in_a_denoised_frame() -> None:
    rng = np.random.default_rng(1111)
    height, width = 250, 384
    y, x = np.mgrid[0:height, 0:width]
    luma = 1000 + rng.normal(0, 4, (height, width))  # denoised: little noise
    stars = rng.random((height, width)) < 0.01
    luma[stars] += rng.uniform(200, 3000, int(stars.sum()))
    ground = y > 210
    trunk = (np.abs(x - 300) < 20) & (y > 120)
    crown = (x - 300) ** 2 / 45**2 + (y - 115) ** 2 / 25**2 < 1
    tree = ground | trunk | crown
    band = (np.abs(y - 40 - 0.35 * x) < 22) & (x > 60) & (x < 300) & ~crown
    mottle = gaussian_filter(rng.normal(0, 1, (height, width)), 2.5)
    # A soft-edged glow with texture of a few percent of the sky level.
    glow = gaussian_filter(band.astype(np.float64), 6)
    luma += glow * (150 + 350 * mottle)
    luma[tree] = 120 + rng.normal(0, 4, int(tree.sum()))
    labels = _labels(_tile(luma))
    apart = band & (distance_transform_edt(~tree) > 2)  # past the one-cell ground margin
    assert np.mean(labels[apart] == SKY) > 0.99
    assert np.mean(labels[crown] == FOREGROUND) > 0.98


def test_thin_dark_branches_of_a_tree_are_ground() -> None:
    rng = np.random.default_rng(1212)
    height, width = 250, 384
    y, x = np.mgrid[0:height, 0:width]
    luma = 1000 + rng.normal(0, 4, (height, width))
    stars = rng.random((height, width)) < 0.01
    luma[stars] += rng.uniform(200, 3000, int(stars.sum()))
    trunk = (np.abs(x - 300) < 4) & (y > 100)
    # Two-cell branches reaching out from the trunk, the width of a real limb at 384 cells.
    branches = np.zeros((height, width), dtype=np.bool_)
    for row, length in ((120, 50), (140, 40), (160, 30)):
        branches |= (np.abs(y - (row - 0.3 * (300 - x))) < 1) & (x > 300 - length) & (x <= 300)
    tree = (y > 215) | trunk | branches
    luma[tree] = 120 + rng.normal(0, 4, int(tree.sum()))
    labels = _labels(_tile(luma))
    assert np.mean(labels[branches] == FOREGROUND) > 0.95


def test_glints_do_not_count_as_stars() -> None:
    rng = np.random.default_rng(1313)
    sky = _starry_sky(rng)
    height, width = sky.shape
    y, x = np.mgrid[0:height, 0:width]
    # Lit foliage at the sky's level whose glints look like stars on the thumbnail.
    tree = (x - 60) ** 2 / 150**2 + (y - 250) ** 2 / 170**2 < 1
    glints = tree & (rng.random((height, width)) < 0.01)
    sky[tree] = 1000 + rng.normal(0, 25, int(tree.sum()))
    sky[glints] += rng.uniform(200, 3000, int(glints.sum()))
    thumb = _tile(sky)
    assert estimate_mask(thumb, _SIZE, JobContext()).suggestion != "mixed"  # starry everywhere
    estimate = estimate_mask(thumb, _SIZE, JobContext(), glints=glints)
    assert estimate.mask is not None
    labels = estimate.mask.grid()
    # A textureless crown is told from sky only by its missing stars, so its edge is
    # placed to within half the star-free window.
    inside = distance_transform_edt(tree) > 16
    assert np.mean(labels[inside] == FOREGROUND) > 0.98
    assert np.mean(labels[~tree & (y < 150)] == SKY) > 0.95


def test_estimates_that_disagree_with_the_horizon_are_flagged_for_review(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from astromosaic.pipeline import sky_ground_mask

    thumb, ground, _ = _horizon_scene(tree=False)
    _, horizon = horizon_labels(thumb)
    shifted = np.where(np.arange(horizon.shape[0])[:, None] < 100, SKY, FOREGROUND)
    monkeypatch.setattr(
        sky_ground_mask,
        "horizon_labels",
        lambda _: ("mixed", np.where(horizon > 0, shifted, 0).astype(np.uint8)),
    )
    estimate = estimate_mask(thumb, _SIZE, JobContext())
    assert estimate.disagreement > REVIEW_DISAGREEMENT and estimate.state == "review"


def test_frame_without_stars_falls_back_to_the_horizon_for_review() -> None:
    height, width = 250, 384
    y, x = np.mgrid[0:height, 0:width]
    luma = 2.0 + 0.002 * (x + y) + 250 * (y >= 150 + 10 * np.sin(x / 19))
    estimate = estimate_mask(_tile(luma), _SIZE, JobContext())
    assert estimate.state == "review" and estimate.mask is not None
    labels = estimate.mask.grid()
    assert set(np.unique(labels)) == {SKY, FOREGROUND}
    assert labels[20, 100] == SKY and labels[230, 100] == FOREGROUND


def test_sky_only_frame_gives_no_mask() -> None:
    thumb = _tile(_starry_sky(np.random.default_rng(77)))
    estimate = estimate_mask(thumb, _SIZE, JobContext())
    assert (estimate.suggestion, estimate.mask, estimate.state) == ("sky-only", None, "auto")


def test_propose_mask_uses_the_horizon_labels() -> None:
    thumb, _, _ = _horizon_scene(tree=False)
    suggestion, labels = horizon_labels(thumb)
    assert suggestion == "mixed"
    assert propose_mask(thumb, _SIZE, JobContext()) == SourceMask(_SIZE, labels.tobytes())


def test_a_vignetted_corner_beside_a_tree_stays_sky() -> None:
    rng = np.random.default_rng(77)
    height, width = 250, 384
    y, x = np.mgrid[0:height, 0:width]
    radius = np.hypot(x - width / 2, y - height / 2) / np.hypot(width, height) * 2
    sky = 1000 * (1 - 0.72 * radius**2)
    luma = sky + rng.normal(0, 25, (height, width))
    stars = rng.random((height, width)) < 0.01
    luma[stars] += rng.uniform(200, 3000, int(stars.sum()))
    ground = (y > 200) | ((x > 300) & (y > 60))  # a dark tree that ends below the corner
    luma[ground] = 150 + rng.normal(0, 8, int(ground.sum()))
    labels = _labels(_tile(luma))
    corner = (x > 330) & (y < 40)
    assert float(np.median(luma[corner])) < 0.6 * float(np.median(luma[~ground]))
    assert np.mean(labels[corner] == SKY) > 0.99
    assert np.all(labels[ground] == FOREGROUND)


def test_a_dark_bough_on_a_thin_branch_stays_ground() -> None:
    rng = np.random.default_rng(78)
    luma = _starry_sky(rng)
    y, x = np.mgrid[0:250, 0:384]
    ground = (y > 200) | ((x > 200) & (x < 212) & (y > 90))
    twig = (y == 120) & (x > 150) & (x <= 200)  # one cell wide
    bough = (np.abs(y - 120) < 5) & (x > 110) & (x <= 150)
    tree = ground | twig | bough
    luma[tree] = 150 + rng.normal(0, 8, int(tree.sum()))
    labels = _labels(_tile(luma))
    assert np.all(labels[bough | twig] == FOREGROUND)

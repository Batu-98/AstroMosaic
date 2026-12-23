"""Check camera RAW metadata, development and conversion to linear sRGB."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
import rawpy
from numpy.typing import NDArray
from raw_dng import write_dng

from astromosaic.core.raw import RawWhiteBalance
from astromosaic.io import raw as raw_io
from astromosaic.io.raw import RawLevels, develop, read_raw_info, to_linear_srgb

DATA = Path(__file__).parents[2] / "data"
WHITE = 16383


def noisy(
    mean: float, black: tuple[int, int, int, int] = (600, 600, 600, 600), sigma: float = 60
) -> NDArray[np.uint16]:
    """Gaussian signal around ``mean`` on top of the black level of each pattern cell."""
    values = np.random.default_rng(1).normal(mean, sigma, (256, 384))
    values += np.tile(np.array(black, float).reshape(2, 2), (128, 192))
    return np.clip(np.rint(values), 0, WHITE).astype(np.uint16)


def raw_counts(stored: NDArray[np.uint16], levels: RawLevels) -> NDArray[np.float64]:
    """Undo the storage scale: camera counts above black."""
    counts = stored * (levels.white / (65535 * np.array(levels.multipliers)))
    return np.asarray(counts - np.array(levels.black), dtype=np.float64)


def test_info_gives_size_after_rotation_and_exposure(tmp_path: Path) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, np.full((64, 96), 700, np.uint16), orientation=6)
    info = read_raw_info(path)
    assert (info.width, info.height) == (64, 96)
    assert (info.make, info.camera) == ("NIKON CORPORATION", "NIKON D5300")
    assert (info.seconds, info.f_number, info.focal_length_mm) == (10, 4, 24)
    assert info.iso is None  # LibRaw reports 0 when it finds no ISO value
    np.testing.assert_allclose(info.daylight, (2.393, 1, 1.224), atol=1e-3)
    assert info.as_shot is not None
    np.testing.assert_allclose(info.as_shot, (2, 1, 1.43), rtol=1e-3)
    np.testing.assert_allclose(np.sum(info.camera_to_srgb, axis=1), 1, atol=1e-6)


def test_values_below_black_survive(tmp_path: Path) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, noisy(40))
    stored, levels = develop(path)
    counts = raw_counts(stored, levels)
    assert stored.dtype == np.uint16 and stored.shape == (256, 384, 3)
    assert max(levels.multipliers) == 1
    np.testing.assert_allclose(counts.mean((0, 1)), 40, atol=1.5)
    assert (counts < 0).mean() > 0.1
    assert (stored == 0).mean() < 1e-4


def test_black_level_per_channel(tmp_path: Path) -> None:
    black = (600, 610, 620, 640)
    path = tmp_path / "panel.dng"
    write_dng(path, noisy(40, black), black=black)
    stored, levels = develop(path)
    assert levels.black == (600, 615, 640)  # the two greens are averaged
    np.testing.assert_allclose(raw_counts(stored, levels).mean((0, 1)), 40, atol=1.5)


@pytest.mark.parametrize(
    ("orientation", "shape", "corner"),
    [
        (1, (64, 96), (slice(0, 16), slice(0, 16))),
        (3, (64, 96), (slice(48, 64), slice(80, 96))),
        (6, (96, 64), (slice(0, 16), slice(48, 64))),
        (8, (96, 64), (slice(80, 96), slice(0, 16))),
    ],
)
def test_rotation_moves_the_bright_corner(
    tmp_path: Path, orientation: int, shape: tuple[int, int], corner: tuple[slice, slice]
) -> None:
    mosaic = np.full((64, 96), 700, np.uint16)
    mosaic[:16, :16] = 5000
    path = tmp_path / "panel.dng"
    write_dng(path, mosaic, orientation=orientation)
    stored, levels = develop(path)
    assert stored.shape[:2] == shape
    green = raw_counts(stored, levels)[..., 1]
    assert np.median(green[corner]) == pytest.approx(4400, abs=2)
    assert np.median(green) == pytest.approx(100, abs=2)


def _store(counts: NDArray[np.float64], levels: RawLevels) -> NDArray[np.uint16]:
    scaled = (counts + np.array(levels.black)) * 65535 * np.array(levels.multipliers) / levels.white
    return np.asarray(np.rint(np.clip(scaled, 0, 65535)), dtype=np.uint16)


def test_neutral_stays_neutral_and_clipped_is_white(tmp_path: Path) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, noisy(40))
    info = read_raw_info(path)
    levels = RawLevels((600.0, 600.0, 600.0), WHITE, (1.0, 1 / 2.393, 1.224 / 2.393))
    assert info.as_shot is not None
    for balance in (info.daylight, info.as_shot):
        gray = (1000 / np.array(balance)).reshape(1, 1, 3)
        pixels, clipped = to_linear_srgb(_store(gray, levels), levels, balance, info.camera_to_srgb)
        assert pixels.dtype == np.float32 and not clipped.any()
        np.testing.assert_allclose(pixels, 1000 * 65535 / (WHITE - 600), rtol=2e-3)
        saturated = np.full((1, 1, 3), WHITE - 600.0)
        pixels, clipped = to_linear_srgb(
            _store(saturated, levels), levels, balance, info.camera_to_srgb
        )
        assert clipped.all()
        np.testing.assert_allclose(pixels, 65535, rtol=1e-3)


def test_negative_values_reach_the_output(tmp_path: Path) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, noisy(0))
    info = read_raw_info(path)
    stored, levels = develop(path)
    pixels, _ = to_linear_srgb(stored, levels, info.daylight, info.camera_to_srgb)
    assert (pixels < 0).mean() > 0.3
    assert abs(float(pixels.mean())) < 10


def test_only_green_saturated_is_clipped(tmp_path: Path) -> None:
    mosaic = np.full((128, 192), 700, np.uint16)
    patch = mosaic[40:80, 60:120]
    patch[:] = 3000
    patch[0::2, 1::2] = patch[1::2, 0::2] = WHITE
    path = tmp_path / "panel.dng"
    write_dng(path, mosaic)
    info = read_raw_info(path)
    stored, levels = develop(path)
    _, clipped = to_linear_srgb(stored, levels, info.daylight, info.camera_to_srgb)
    assert clipped[44:76, 64:116].all()
    clipped[34:86, 54:126] = False
    assert not clipped.any()


@pytest.mark.parametrize("black", [600, 128, 0])
@pytest.mark.parametrize(("mean", "sigma"), [(10, 60), (40, 150), (40, 300), (3000, 2500)])
def test_dark_and_noisy_panels_pass_the_self_check(
    tmp_path: Path, black: int, mean: float, sigma: float
) -> None:
    levels = (black,) * 4
    path = tmp_path / "panel.dng"
    write_dng(path, noisy(mean, levels, sigma), black=levels)
    develop(path)


@pytest.mark.parametrize("sigma", [60, 300])
def test_lost_black_level_is_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, sigma: float
) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, noisy(10, sigma=sigma), orientation=6)
    monkeypatch.setattr(raw_io, "_USER_BLACK", 600)
    with pytest.raises(ValueError, match=r"panel\.dng.*black level"):
        develop(path)


@pytest.mark.parametrize("case", ["unknown camera", "garbage", "empty", "truncated"])
def test_unusable_files_are_refused_by_name(tmp_path: Path, case: str) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, noisy(40), model="Synthetic" if case == "unknown camera" else "NIKON D5300")
    if case != "unknown camera":
        data = path.read_bytes()
        path.write_bytes({"garbage": b"x" * 5000, "empty": b""}.get(case, data[: len(data) // 2]))
    with pytest.raises(ValueError, match=r"panel\.dng"):
        read_raw_info(path)


def test_replaced_file_is_read_again(tmp_path: Path) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, np.full((64, 96), 700, np.uint16))
    assert read_raw_info(path).width == 96
    write_dng(path, np.full((64, 128), 700, np.uint16))
    assert read_raw_info(path).width == 128


@pytest.mark.parametrize("values", [(0.0, 1.0, 1.0), (2.0, 2.0, 2.0), (1.0, float("nan"), 1.0)])
def test_white_balance_values_are_checked(values: tuple[float, float, float]) -> None:
    with pytest.raises(ValueError, match="white balance"):
        RawWhiteBalance(values, "NIKON D5300", "a.dng")


@pytest.mark.parametrize("name", ["panaroma1/nef-raw-files/DSC_4043.NEF", "pano16/DSC07211.ARW"])
def test_camera_files_match_their_mosaic(name: str) -> None:
    path = DATA / name
    if not path.is_file():
        pytest.skip("The owner's camera files are not on this machine.")
    info = read_raw_info(path)
    stored, levels = develop(path)
    assert (stored == 0).mean() <= 1e-4
    with rawpy.imread(str(path)) as raw:
        mosaic, colors = raw.raw_image_visible.copy(), raw.raw_colors_visible.copy()
    height, width = mosaic.shape
    centre = (slice(height // 4, height // 2), slice(width // 4, width // 2))
    for block in (centre, (slice(0, height // 8), slice(0, width // 8))):
        counts = raw_counts(stored[block], levels).mean((0, 1))
        for channel in range(3):
            own = np.isin(colors[block], (1, 3) if channel == 1 else (channel,))
            expected = mosaic[block][own].mean() - levels.black[channel]
            assert counts[channel] == pytest.approx(expected, rel=0.015)
    _, clipped = to_linear_srgb(stored, levels, info.daylight, info.camera_to_srgb)
    assert clipped[mosaic >= levels.white].all()


@pytest.mark.parametrize("orientation", [1, 3, 6, 8])
def test_self_check_leaves_out_clipped_samples_in_every_orientation(
    tmp_path: Path, orientation: int
) -> None:
    mosaic = noisy(40)
    mosaic[70:110, 100:170] = WHITE  # off center in both axes of the central half
    path = tmp_path / "panel.dng"
    write_dng(path, mosaic, orientation=orientation)
    develop(path)


def test_self_check_measures_noise_outside_clipped_areas(tmp_path: Path) -> None:
    mosaic = noisy(40, sigma=300)
    mosaic[64:142] = WHITE  # about 40% of the central half
    path = tmp_path / "panel.dng"
    write_dng(path, mosaic)
    develop(path)


def test_a_window_equals_the_same_part_of_the_frame(tmp_path: Path) -> None:
    mosaic = noisy(3000, sigma=2500)
    path = tmp_path / "panel.dng"
    write_dng(path, mosaic)
    info = read_raw_info(path)
    stored, levels = develop(path)
    pixels, clipped = to_linear_srgb(stored, levels, info.daylight, info.camera_to_srgb)
    window = (slice(31, 98), slice(17, 150))
    part, mask = to_linear_srgb(stored[window], levels, info.daylight, info.camera_to_srgb)
    np.testing.assert_array_equal(part, pixels[window])
    np.testing.assert_array_equal(mask, clipped[window])


def test_white_level_must_be_above_black(tmp_path: Path) -> None:
    path = tmp_path / "panel.dng"
    write_dng(path, np.full((64, 96), 700, np.uint16), white=500)
    with pytest.raises(ValueError, match=r"panel\.dng.*white level"):
        read_raw_info(path)


@pytest.mark.parametrize(
    "matrix", [np.zeros((4, 3)), np.ones((4, 3)), np.diag([1.0, 1.0, -1.0, 0])[:, :3]]
)
def test_unusable_color_matrix_is_refused(matrix: NDArray[np.float64]) -> None:
    with pytest.raises(ValueError, match=r"panel\.dng.*color matrix"):
        raw_io._camera_to_srgb(matrix.astype(np.float32), Path("panel.dng"))


def test_development_version_names_the_libraries() -> None:
    assert raw_io.development_version().startswith("raw-v1|rawpy 0.28.")


def test_import_does_not_load_rawpy() -> None:
    code = "import sys, astromosaic.io.raw; sys.exit('rawpy' in sys.modules)"
    assert subprocess.run([sys.executable, "-c", code], check=False).returncode == 0

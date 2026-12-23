"""Read camera RAW metadata and develop RAW files with LibRaw.

LibRaw clips at zero when it subtracts the black level, which tints dark corners. The
development therefore leaves the black level in the data through demosaicing; it is
subtracted in float32 when the stored values are converted to linear sRGB (ADR-0045).

GPS position, capture time and lens name are not read. ``rawpy`` is imported only when a
file is opened, and the original file is never changed.
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from math import isfinite
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np
import tifffile
from numpy.typing import NDArray
from scipy.ndimage import maximum_filter

from astromosaic.core.raw import RawWhiteBalance

if TYPE_CHECKING:
    import rawpy

type Triple = tuple[float, float, float]

TESTED_CAMERAS = frozenset({"NIKON D5300", "ILCE-7R"})
DEVELOPMENT_BYTES_PER_PIXEL = 20  # peak of LibRaw's own buffers and the 16-bit result
FULL_SCALE = 65535

_VERSION = "raw-v1"
_USER_BLACK = 0  # LibRaw subtracts nothing; the black level stays as a pedestal
# Rounding stores a saturated green sample just below the ceiling.
_CLIPPED = np.float32(0.999 * FULL_SCALE)
# Limits of the self-check: share of the mean, camera counts, and share of the pixel noise.
_CHECK_SHARE, _CHECK_COUNTS, _CHECK_NOISE = 0.01, 4.0, 0.15
_PATTERN_STEP = 6  # rows after which Bayer and X-Trans patterns both repeat
# Quarter turns (``np.rot90``) from the sensor to the developed frame, by LibRaw flip.
_TURNS = {0: 0, 3: 2, 5: 1, 6: 3}
_XYZ_FROM_SRGB = np.array(  # D65
    [
        [0.4124564, 0.3575761, 0.1804375],
        [0.2126729, 0.7151522, 0.0721750],
        [0.0193339, 0.1191920, 0.9503041],
    ]
)


@dataclass(frozen=True, slots=True)
class RawInfo:
    """What a panel needs from the file besides its pixels."""

    width: int  # after the camera's rotation
    height: int
    make: str | None
    camera: str | None
    seconds: float | None
    f_number: float | None
    iso: float | None
    focal_length_mm: float | None
    daylight: Triple  # white balance multipliers, the smallest is 1
    as_shot: Triple | None
    camera_to_srgb: tuple[Triple, Triple, Triple]


@dataclass(frozen=True, slots=True)
class RawLevels:
    """How the stored 16-bit values relate to camera counts.

    ``counts[c] = stored[c] * white / (65535 * multipliers[c])``, black level included.
    """

    black: Triple
    white: int
    multipliers: Triple  # the largest is 1


def development_version() -> str:
    """Identify everything that changes developed pixels, for cache keys."""
    from rawpy import libraw_version
    from rawpy._version import __version__

    libraw = ".".join(map(str, libraw_version))
    return f"{_VERSION}|rawpy {__version__}|libraw {libraw}"


def read_raw_info(path: Path) -> RawInfo:
    """Read and check the metadata of a camera RAW file.

    LibRaw decodes the sensor data before it gives these values (about 0.3 s for 24 MP),
    so the result is kept until the file changes.
    """
    path = path.resolve()
    stat = path.stat()
    return _read_info(path, stat.st_size, stat.st_mtime_ns)


@lru_cache(maxsize=512)
def _read_info(path: Path, _size: int, _modified_ns: int) -> RawInfo:
    with _open(path) as raw:
        _check_sensor(raw, path)
        sizes, other = raw.sizes, raw.other
        width, height = sizes.width, sizes.height
        if _TURNS[sizes.flip] % 2:
            width, height = height, width
        daylight = _balance(raw.daylight_whitebalance)
        if daylight is None:
            raise _refusal(path, "it has no daylight white balance")
        make, camera = _camera_name(path)
        return RawInfo(
            width,
            height,
            make,
            camera,
            _positive(other.shutter_speed),
            _positive(other.aperture),
            _positive(other.iso_speed),
            _positive(other.focal_length),
            daylight,
            _balance(raw.camera_whitebalance),
            _camera_to_srgb(raw.rgb_xyz_matrix, path),
        )


def develop(path: Path) -> tuple[NDArray[np.uint16], RawLevels]:
    """Demosaic one file into 16-bit camera RGB that still contains the black level."""
    import rawpy

    info = read_raw_info(path)
    with _open(path) as raw:
        levels = RawLevels(
            _black_levels(raw),
            int(raw.white_level),
            _triple(np.array(info.daylight) / max(info.daylight)),
        )
        flip = raw.sizes.flip
        mosaic = _central_half(raw.raw_image_visible).copy()
        colors = _central_half(raw.raw_colors_visible).copy()
        red, middle, blue = info.daylight
        developed: NDArray[np.generic] = raw.postprocess(
            demosaic_algorithm=rawpy.DemosaicAlgorithm.AHD,
            user_wb=[red, middle, blue, middle],
            # The largest multiplier becomes 1, so only the sensor's saturation clips.
            highlight_mode=rawpy.HighlightMode.Ignore,
            output_color=rawpy.ColorSpace.raw,
            output_bps=16,
            gamma=(1, 1),
            no_auto_bright=True,
            adjust_maximum_thr=0,
            user_black=_USER_BLACK,
            user_sat=levels.white,
        )
    if developed.shape != (info.height, info.width, 3) or developed.dtype != np.uint16:
        raise _refusal(path, "LibRaw returned an unexpected image size")
    stored = developed.astype(np.uint16, copy=False)
    if not _levels_agree(_central_half(stored), mosaic, colors, levels, _TURNS[flip]):
        raise _refusal(path, "its developed values do not match the sensor's black level")
    return stored, levels


def to_linear_srgb(
    stored: NDArray[np.uint16],
    levels: RawLevels,
    white_balance: Triple,
    camera_to_srgb: tuple[Triple, Triple, Triple],
) -> tuple[NDArray[np.float32], NDArray[np.bool_]]:
    """Convert developed samples to linear sRGB on the 0-65535 scale.

    Returns float32 pixels, which may be negative or above 65535, and the mask of pixels
    with a clipped channel. Clipped highlights come out white. Every channel is computed on
    its own, so a tile equals the same window of a larger read.
    """
    clipped = np.zeros(stored.shape[:2], dtype=np.bool_)
    pixels = np.zeros((*stored.shape[:2], 3), dtype=np.float32)
    for index, values in enumerate(_balanced_channels(stored, levels, white_balance)):
        clipped |= values >= _CLIPPED
        np.minimum(values, np.float32(FULL_SCALE), out=values)
        for output, weights in enumerate(camera_to_srgb):
            pixels[..., output] += values * np.float32(weights[index])
    return pixels, clipped


def clipped_pixels(
    stored: NDArray[np.uint16], levels: RawLevels, white_balance: Triple
) -> NDArray[np.bool_]:
    """The clipped mask of ``to_linear_srgb`` alone."""
    clipped = np.zeros(stored.shape[:2], dtype=np.bool_)
    for values in _balanced_channels(stored, levels, white_balance):
        clipped |= values >= _CLIPPED
    return clipped


def _balanced_channels(
    stored: NDArray[np.uint16], levels: RawLevels, white_balance: Triple
) -> Iterator[NDArray[np.float32]]:
    """White-balanced camera red, green and blue above black, in turn.

    65535 is the lowest saturation among the channels, so every clipped channel reaches it.
    """
    balance = np.array(white_balance) / min(white_balance)
    ceiling = float(((levels.white - np.array(levels.black)) * balance).min())
    for index in range(3):
        values = stored[..., index].astype(np.float32)
        values *= np.float32(levels.white / (FULL_SCALE * levels.multipliers[index]))
        values -= np.float32(levels.black[index])
        values *= np.float32(balance[index] * FULL_SCALE / ceiling)
        yield values


def _refusal(path: Path, reason: str) -> ValueError:
    return ValueError(f"Cannot use camera RAW file {path.name}: {reason}.")


@contextmanager
def _open(path: Path) -> Iterator[rawpy.RawPy]:
    """Open a RAW file; LibRaw's own errors become a ``ValueError`` that names the file."""
    import rawpy

    try:
        with rawpy.imread(str(path)) as raw:
            yield raw
    except rawpy.LibRawError as error:
        detail = error.args[0] if error.args else "unknown error"
        text = detail.decode("utf-8", "replace") if isinstance(detail, bytes) else str(detail)
        raise _refusal(path, f"LibRaw reports: {text}") from error


def _check_sensor(raw: rawpy.RawPy, path: Path) -> None:
    import rawpy

    if (
        raw.raw_type is not rawpy.RawType.Flat
        or raw.num_colors != 3
        or raw.color_desc != b"RGBG"
        or raw.raw_pattern is None
    ):
        raise _refusal(path, "only sensors with a red, green and blue mosaic are supported")
    if raw.sizes.flip not in _TURNS:
        raise _refusal(path, "its orientation is not supported")
    if raw.white_level <= max(_black_levels(raw)):
        raise _refusal(path, "its white level is not above its black level")
    if not np.any(raw.rgb_xyz_matrix[:3]):
        raise _refusal(path, "LibRaw has no color matrix for this camera")


def _black_levels(raw: rawpy.RawPy) -> Triple:
    red, green, blue, second = map(float, raw.black_level_per_channel)
    return red, (green + second) / 2 if np.any(raw.raw_pattern == 3) else green, blue


def _camera_name(path: Path) -> tuple[str | None, str | None]:
    """Make and model from the TIFF structure; CR3 and RAF files have none."""
    try:
        with tifffile.TiffFile(path) as file:
            tags = file.pages.first.tags
            values = (tags.valueof("Make"), tags.valueof("Model"))
    except (tifffile.TiffFileError, OSError, ValueError, IndexError, KeyError):
        return None, None
    make, model = (
        text
        if isinstance(value, str)
        and (text := value.strip(" \0"))
        and text.isascii()
        and text.isprintable()
        else None
        for value in values
    )
    return make, model


def _positive(value: float) -> float | None:
    """A LibRaw number, or ``None`` for the zero it gives when a value is missing."""
    number = float(f"{value:.6g}")  # LibRaw stores float32: 2.2 arrives as 2.2000000477
    return number if isfinite(number) and number > 0 else None


def _triple(values: NDArray[np.float64]) -> Triple:
    red, green, blue = (float(value) for value in values)
    return red, green, blue


def _balance(values: list[float]) -> Triple | None:
    """Red, green and blue multipliers with the smallest at 1."""
    numbers = np.array(values[:3], dtype=np.float64)
    if numbers.shape != (3,) or not np.all(np.isfinite(numbers) & (numbers > 0)):
        return None
    return _triple(numbers / numbers.min())


def _camera_to_srgb(
    xyz_to_camera: NDArray[np.float32], path: Path
) -> tuple[Triple, Triple, Triple]:
    """Invert LibRaw's camera matrix; the normalized rows keep neutral colors neutral."""
    camera = xyz_to_camera[:3].astype(np.float64) @ _XYZ_FROM_SRGB
    neutral = camera.sum(axis=1, keepdims=True)
    if not np.isfinite(camera).all() or np.any(neutral <= 0):
        raise _refusal(path, "its color matrix is not usable")
    try:
        red, green, blue = np.linalg.inv(camera / neutral)
    except np.linalg.LinAlgError as error:
        raise _refusal(path, "its color matrix is not usable") from error
    return _triple(red), _triple(green), _triple(blue)


def _central_half[T: np.generic](image: NDArray[T]) -> NDArray[T]:
    """The middle half of each axis, which a quarter turn maps onto itself."""
    height, width = image.shape[:2]
    return image[height // 4 : height - height // 4, width // 4 : width - width // 4]


def _levels_agree(
    stored: NDArray[np.uint16],
    mosaic: NDArray[np.uint16],
    colors: NDArray[np.uint8],
    levels: RawLevels,
    turns: int,
) -> bool:
    """Compare the mean of each developed channel with the sensor samples it came from.

    A development that lost or changed the black level is off by hundreds of counts. AHD
    itself moves the mean by up to about a tenth of the pixel noise, so the limit grows with
    the noise. The surroundings of saturated samples are left out, because the storage clips
    them.
    """
    keep = mosaic < levels.white
    if not keep.all():
        keep = ~maximum_filter(~keep, size=7)
        if keep.mean() < 0.5:
            return True  # mostly clipped: nothing left to compare
    turned = np.rot90(keep, turns)
    pairs = keep[_PATTERN_STEP:] & keep[:-_PATTERN_STEP]
    steps = np.abs(np.subtract(mosaic[_PATTERN_STEP:], mosaic[:-_PATTERN_STEP], dtype=np.int32))
    for channel in range(3):
        own = colors == channel
        if channel == 1:
            own |= colors == 3
        expected = float(mosaic[own & keep].mean())
        scale = levels.white / (FULL_SCALE * levels.multipliers[channel])
        actual = float(stored[..., channel][turned].mean()) * scale
        # Median step between equal colors; robust against scene structure.
        sample = steps[own[_PATTERN_STEP:] & pairs]
        noise = 1.4826 / np.sqrt(2) * float(np.median(sample)) if sample.size else 0.0
        limit = max(_CHECK_SHARE * expected, _CHECK_COUNTS, _CHECK_NOISE * noise)
        if abs(actual - expected) > limit:
            return False
    return True


def as_shot_white_balance(path: Path) -> RawWhiteBalance:
    """The camera's own white balance in ``path``, for every panel of the same model."""
    info = read_raw_info(path)
    if info.camera is None:
        raise ValueError(f"The camera model of {path.name} is unknown, so it cannot supply colors.")
    if info.as_shot is None:
        raise ValueError(f"{path.name} has no as-shot white balance.")
    smallest = min(info.as_shot)
    red, green, blue = (value / smallest for value in info.as_shot)
    return RawWhiteBalance((red, green, blue), info.camera, path.name)

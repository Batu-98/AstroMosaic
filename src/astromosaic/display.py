"""Bounded display buffers and a linked mono/RGB stretch for sky previews."""

from dataclasses import dataclass, replace

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Tile
from astromosaic.photometry.photo import (
    DEFAULT_MIDTONES as DEFAULT_MIDTONES,
)
from astromosaic.photometry.photo import (
    MAX_MIDTONES as MAX_MIDTONES,
)
from astromosaic.photometry.photo import (
    MIN_MIDTONES as MIN_MIDTONES,
)
from astromosaic.photometry.photo import (
    NEUTRAL_COLOR,
    PhotoColor,
    color_curve,
    encode_srgb,
    neutralize_shadows,
    normalize_levels,
    preview_levels,
    shadow_level,
    stretch_midtones,
    validate_midtones,
)
from astromosaic.photometry.star_color import Gains, StarColor
from astromosaic.pipeline.gpu_scene import GpuScene
from astromosaic.pipeline.mosaic import PreviewFrame

_OVERLAP_RGB = (0.0, 0.7, 0.85)


@dataclass(frozen=True, slots=True, eq=False)
class DisplayFrame:
    output_size: tuple[int, int]
    rgba: NDArray[np.float32]
    has_coverage: bool
    common_coverage: NDArray[np.bool_] | None = None
    seam_width: float | None = None
    photo_levels: tuple[float, float] | None = None
    preserved_rgba: NDArray[np.float32] | None = None
    tone_levels: tuple[float, float] | None = None
    shadow_level: float | None = None  # of a color photo, measured with ``tone_levels``
    star_color: StarColor | None = None  # its gains are in the pixels, not in the GPU scene
    neutral_shadows: bool = False  # the pixels hold neutral shadows; the GPU scene follows
    gpu_scene: GpuScene | None = None  # panels the GPU viewer can draw this frame from

    @property
    def gains(self) -> Gains | None:
        return self.star_color.gains if self.star_color is not None else None

    @property
    def size(self) -> tuple[int, int]:
        return self.rgba.shape[1], self.rgba.shape[0]


def normalize_preview(
    frame: PreviewFrame, *, levels: tuple[float, float] | None = None,
    shadows: float | None = None,
) -> DisplayFrame:
    """The frame for display; a detail window takes both levels from its overview."""
    return replace(
        normalize_tile(
            frame.tile, frame.output_size, photo=frame.visual_only,
            levels=levels if levels is not None else frame.tone_levels,
            shadows=shadows if levels is not None else frame.shadow_level,
        ),
        common_coverage=frame.common_coverage,
        seam_width=frame.seam_width,
        star_color=frame.star_color,
        gpu_scene=frame.gpu_scene,
    )


def neutral_frame(frame: DisplayFrame) -> DisplayFrame:
    """The photo frame with `neutralize_shadows`, as an export with the same tone writes it."""
    linear, levels, level = frame.preserved_rgba, frame.photo_levels, frame.shadow_level
    if linear is None or levels is None or level is None:
        return frame
    preserved, rgba = linear.copy(), frame.rgba.copy()
    pixels = linear[..., :3]
    # Only the changed pixels are normalized again; the sky keeps its values.
    neutral = pixels.copy()
    neutralize_shadows(neutral, level)
    changed = (neutral != pixels).any(axis=-1) & (linear[..., 3] > 0)
    preserved[changed, :3] = neutral[changed]
    samples = neutral[changed].astype(np.float64)
    normalize_levels(samples, levels)
    rgba[changed, :3] = samples
    for array in (preserved, rgba):
        array.setflags(write=False)
    return replace(frame, rgba=rgba, preserved_rgba=preserved, neutral_shadows=True)


def highlight_overlap(frame: DisplayFrame, color: PhotoColor = NEUTRAL_COLOR) -> DisplayFrame:
    """Paint the overlap into the pixels, so that the picture's ``color`` does not change it."""
    if frame.common_coverage is None:
        return frame
    paint = color_curve(np.array(_OVERLAP_RGB, dtype=np.float32), None, color.opposite)
    colored = []
    for pixels in (frame.rgba, frame.preserved_rgba):
        if pixels is not None:
            pixels = pixels.copy()
            pixels[frame.common_coverage, :3] = paint
            pixels.setflags(write=False)
        colored.append(pixels)
    assert colored[0] is not None
    return replace(frame, rgba=colored[0], preserved_rgba=colored[1])


def overlap_layer(
    frame: DisplayFrame, midtones: float, *, preserve_tone: bool = False
) -> NDArray[np.uint8] | None:
    """The overlap highlight alone, clear elsewhere, to lay over a picture drawn by the GPU."""
    if frame.common_coverage is None:
        return None
    pixels = stretch_rgba(highlight_overlap(frame), midtones, preserve_tone=preserve_tone)
    pixels[~frame.common_coverage] = 0
    return pixels


def normalize_tile(
    tile: Tile, output_size: tuple[int, int], *, photo: bool = False,
    levels: tuple[float, float] | None = None, shadows: float | None = None,
) -> DisplayFrame:
    """Set linked black and white points from valid samples only."""
    valid = tile.valid
    rgba = np.zeros((*valid.shape, 4), dtype=np.float32)
    samples = tile.pixels[valid].astype(np.float64)
    preserved = None
    photo_levels = levels if photo else None
    if samples.size:
        if levels is None:
            levels = preview_levels(samples)
            shadows = shadow_level(samples) if photo else None
        if photo:
            photo_levels = levels
            preserved = rgba.copy()
            preserved[valid, :3] = samples
            preserved[..., 3] = valid
            preserved.setflags(write=False)
        normalize_levels(samples, levels)
        rgba[valid, :3] = samples.reshape(-1, 1) if samples.ndim == 1 else samples
        rgba[..., 3] = valid
    rgba.setflags(write=False)
    return DisplayFrame(
        output_size, rgba, bool(samples.size), photo_levels=photo_levels, preserved_rgba=preserved,
        tone_levels=levels, shadow_level=shadows if photo else None,
    )


def stretch_rgba(
    frame: DisplayFrame,
    midtones: float,
    *,
    preserve_tone: bool = False,
    highlight_common: bool = False,
    color: PhotoColor = NEUTRAL_COLOR,
) -> NDArray[np.uint8]:
    """Apply display tone and optional overlap coloring while retaining coverage.

    ``color`` changes photos only.
    """
    validate_midtones(midtones)
    if frame.photo_levels is None:
        color = NEUTRAL_COLOR
    if preserve_tone and frame.preserved_rgba is not None:
        stretched = frame.preserved_rgba[..., :3].copy()
        if not color.is_neutral:
            stretched = color_curve(np.clip(stretched, 0.0, 1.0), None, color)
        if highlight_common and frame.common_coverage is not None:
            stretched[frame.common_coverage] = _OVERLAP_RGB
    else:
        stretched = color_curve(frame.rgba[..., :3], midtones, color)
        if highlight_common and (common := frame.common_coverage) is not None:
            paint = np.asarray(_OVERLAP_RGB, dtype=np.float32)
            stretched[common] = stretch_midtones(paint, midtones)
    if frame.photo_levels is not None:
        encode_srgb(stretched)
    rgba = np.empty(frame.rgba.shape, dtype=np.uint8)
    rgba[..., :3] = np.rint(255.0 * stretched)
    rgba[..., 3] = 255 * frame.rgba[..., 3]
    return rgba


_CODES = 65535


def _codes(rgba: NDArray[np.float32]) -> NDArray[np.uint16]:
    """Unit-range color as 16-bit square roots, which keep the dark steps finest."""
    return np.rint(np.sqrt(np.clip(rgba[..., :3], 0.0, 1.0)) * np.float32(_CODES)).astype(np.uint16)


class TonedPicture:
    """A frame's color as codes, so that a new stretch is one table lookup per sample.

    ``stretch_rgba`` computes powers for every sample, about 95 ms per megapixel; this takes
    about 12 ms and differs by at most one display code.
    """

    def __init__(self, frame: DisplayFrame) -> None:
        self._color = _codes(frame.rgba)
        preserved = frame.preserved_rgba
        self._preserved = _codes(preserved) if preserved is not None else None
        self._alpha = np.rint(255 * frame.rgba[..., 3]).astype(np.uint8)
        self._common = frame.common_coverage
        self._photo = frame.photo_levels is not None

    def rgba(
        self, midtones: float, *, preserve_tone: bool = False, highlight_common: bool = False,
        color: PhotoColor = NEUTRAL_COLOR,
    ) -> NDArray[np.uint8]:
        validate_midtones(midtones)
        preserve = preserve_tone and self._preserved is not None
        codes = self._preserved if preserve and self._preserved is not None else self._color
        steps = (np.arange(_CODES + 1, dtype=np.float32) / np.float32(_CODES)) ** 2
        result = np.empty((*self._alpha.shape, 4), dtype=np.uint8)
        if color.is_neutral or not self._photo:
            result[..., :3] = self._encoded(steps, midtones, preserve)[codes]
        else:
            samples = np.repeat(steps[:, None], 3, axis=1)
            tables = self._encoded(samples, midtones, preserve, color)
            for channel in range(3):
                result[..., channel] = tables[:, channel][codes[..., channel]]
        if highlight_common and self._common is not None:
            paint = np.asarray(_OVERLAP_RGB, dtype=np.float32)
            result[self._common, :3] = self._encoded(paint, midtones, preserve)
        result[..., 3] = self._alpha
        return result

    def _encoded(
        self, samples: NDArray[np.float32], midtones: float, preserve: bool,
        color: PhotoColor = NEUTRAL_COLOR,
    ) -> NDArray[np.uint8]:
        toned = color_curve(samples.copy(), None if preserve else midtones, color)
        if self._photo:
            encode_srgb(toned)
        return np.rint(255.0 * toned).astype(np.uint8)


# Median displayed luminance below which Preserve Tone reads as black (about 13 of 255).
DARK_PHOTO_MEDIAN = 0.05


def photo_needs_stretch(frame: DisplayFrame) -> bool:
    """Whether the unstretched photo would look nearly black, as linear data does.

    Linear exports often carry an sRGB tag, so the Auto profile decodes them twice; the
    median sky then sits a few codes above black. ``Use Preview Tone`` shows such a frame.
    """
    preserved = frame.preserved_rgba
    if preserved is None:
        return False
    step = max(1, max(preserved.shape[:2]) // 256)
    sample = preserved[::step, ::step]
    rgb = sample[sample[..., 3] > 0.5, :3]
    if not rgb.size:
        return False
    luma = np.array(
        [np.median(0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2])],
        dtype=np.float32,
    )
    encode_srgb(luma)
    return bool(luma[0] < DARK_PHOTO_MEDIAN)


def luma_histogram_bins(rgba: np.ndarray, bins: int = 64) -> np.ndarray | None:
    """Compute log-compressed Rec.709 luminance histogram bins normalized to peak 1.0."""
    if rgba.size == 0:
        return None
    step_y = max(1, rgba.shape[0] // 96)
    step_x = max(1, rgba.shape[1] // 96)
    sample = rgba[::step_y, ::step_x]
    valid = sample[..., 3] > 0.5
    if not np.any(valid):
        return None
    rgb = sample[valid, :3]
    luma = np.clip(0.2126 * rgb[:, 0] + 0.7152 * rgb[:, 1] + 0.0722 * rgb[:, 2], 0.0, 1.0)
    counts, _ = np.histogram(luma, bins=bins, range=(0.0, 1.0))
    # Log-compress peaks so faint nebulosity tails stay readable beside dark sky spikes
    logged = np.log1p(counts.astype(np.float32))
    peak = float(logged.max())
    return logged / np.float32(peak) if peak > 0 else np.zeros(bins, dtype=np.float32)

"""Render an ICRS sky mosaic with bounded, parallel tile workers and an ordered writer."""

import logging
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from contextlib import AbstractContextManager, ExitStack, contextmanager
from contextvars import copy_context
from dataclasses import dataclass, field, replace
from functools import partial
from importlib.metadata import version
from math import ceil, isfinite, isqrt
from pathlib import Path
from threading import Event, Lock
from time import perf_counter
from typing import TYPE_CHECKING, Literal, Protocol, TypeIs

import numpy as np
from astropy import units as u
from astropy.io import fits
from astropy.wcs import WCS
from numpy.typing import NDArray

from astromosaic.core import Region, SourceFingerprint, Tile
from astromosaic.core.job import DEFAULT_JOB_CONTEXT
from astromosaic.core.job import JobContext as JobContext
from astromosaic.core.job import MosaicCancelled as MosaicCancelled
from astromosaic.core.masks import FOREGROUND, SKY, ContentReach, SourceMask
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.core.resources import (
    cpu_workers,
    default_working_bytes,
    on_performance_cores,
    performance_workers,
    prefer_performance_cores_here,
)
from astromosaic.core.step_counts import StepCounts, record_step
from astromosaic.geometry import (
    PanelGeometry,
    SkyProjection,
    TileSky,
    raster_pixels,
    read_panel_geometry,
    sky_output_geometry,
    sky_output_wcs,
)
from astromosaic.geometry.camera_sky import CameraGeometry, SkyGeometry
from astromosaic.geometry.footprint import (
    PixelBounds,
    raster_bounds,
    tan_footprint,
    wide_footprint,
    zea_footprint,
)
from astromosaic.geometry.node_grid import MISSING_LIMIT, PanelNodeGrid
from astromosaic.geometry.outline import DetectorOutline, OutlineBudget
from astromosaic.geometry.warp import TileWarp
from astromosaic.io import (
    PanelSource,
    SharedReads,
    SkyMask,
    develop_raw_panels,
    open_panel,
    select_content,
)
from astromosaic.io.decode_cache import (
    CachedPanelSource,
    CacheLevel,
    DecodeCache,
    cache_key,
    default_decode_cache,
)
from astromosaic.io.fits_export import FitsPhotoWriter, open_fits_mosaic, open_fits_photo
from astromosaic.io.output_format import (
    DEFAULT_PHOTO,
    OutputFormatName,
    PhotoEncoding,
    PhotoOptions,
    photo_format,
    reduced_side,
    scientific_format,
)
from astromosaic.io.output_size import (
    check_photo_sides,
    minimum_output_bytes,
    photo_output_limit,
)
from astromosaic.io.raster import RasterMosaicWriter
from astromosaic.photometry import PanelCorrection
from astromosaic.photometry.photo import (
    NEUTRAL_COLOR,
    PhotoTone,
    apply_gains,
    encode_photo_tile,
    preview_levels,
    shadow_level,
)
from astromosaic.photometry.star_color import Gains, StarColor
from astromosaic.photometry.tonal import TonalSolution
from astromosaic.pipeline.auto_color import (
    NO_LEVELS,
    NOT_ALIGNED,
    NOT_STANDARD,
    measure_star_color,
)
from astromosaic.pipeline.edge_refine import EdgeRefiner, cell_corrected_mask
from astromosaic.pipeline.enhancement import EnhancedRaster, EnhancementRecord
from astromosaic.pipeline.feather import feather_weight, feather_width
from astromosaic.pipeline.framing import (
    DEFAULT_STRETCH_LIMIT,
    FRAME_LOCKS,
    MAX_STRETCH_LIMIT,
    MIN_STRETCH_LIMIT,
    FrameLock,
    SkyField,
    SkyPose,
    fit_preview_grid,
    level_pose,
    measure_field,
    relative_frame_locks,
)
from astromosaic.pipeline.gpu_scene import (
    DEFAULT_SCENE_BYTES,
    GpuLevel,
    GpuPanel,
    GpuScene,
    PanelWarp,
)
from astromosaic.pipeline.horizon_gap import (
    GAP_MODEL,
    GapFilledSource,
    GapModel,
    fit_gap_model,
)
from astromosaic.pipeline.native_pixels import MaskedView, NativePixels
from astromosaic.pipeline.panel_content import PanelContent, panel_content
from astromosaic.pipeline.panel_steps import mask_inputs, pixels_inputs
from astromosaic.pipeline.photo_color import PhotoTileSource, raw_settings
from astromosaic.pipeline.photo_fit import PhotoPanel, PhotoReport
from astromosaic.pipeline.photo_preparation import PhotoInputs as PhotoInputs
from astromosaic.pipeline.photo_preparation import PhotoPreparation, SkyRenderIntent
from astromosaic.pipeline.refinement import (
    RefinementReport,
    RefinementSpec,
    refine_panels,
    validate_refinement_inputs,
)
from astromosaic.pipeline.step_store import Inputs, default_step_store
from astromosaic.pipeline.tonal_fit import (
    DEFAULT_LEVEL,
    TonalPanel,
    TonalReport,
    TonalSettings,
    fit_tonal,
    solution_lines,
    tonal_report,
)
from astromosaic.resampling import (
    SamplingWindow,
    sample_parts,
    source_window,
    supported,
)

if TYPE_CHECKING:
    from astromosaic.pipeline.halpha import FadeMap, HalphaInputs, HalphaLayer, HalphaReport

MIB = 1024**2
DEFAULT_OUTPUT_BYTES = 2048 * MIB
DEFAULT_TILE_SIZE = 512
EXPORT_TILE_SIZE = 1024
# Saved before R1 as explicit values; manifests carrying them migrate to automatic.
LEGACY_TILE_SIZE = 128
LEGACY_WORKING_BYTES = 64 * MIB
DEFAULT_SKY_BAND = "Unspecified"
# Include live WCS/frame and inverse-iteration arrays, blend buffers, and endian conversion.
_log = logging.getLogger(__name__)
_OUTPUT_BYTES_PER_PIXEL = 1024
_TILE_FIXED_BYTES = 64 * 1024
_FOOTPRINT_BYTES_PER_PANEL = 256
_PROXY_EDGE = 160
_PREVIEW_EDGE = 512
MAX_OVERVIEW_EDGE = 1536
_OVERVIEW_SAMPLES = 1024**2
MAX_DETAIL_PIXELS = 1024**2


type SkyCalibrationRequirement = Literal["filter", "brightness"]


class SkyCalibrationError(ValueError):
    """Identify a sky metadata problem that can be addressed in project settings."""

    def __init__(self, requirement: SkyCalibrationRequirement, message: str) -> None:
        super().__init__(message)
        self.requirement = requirement

    def __reduce__(self) -> tuple[type["SkyCalibrationError"], tuple[SkyCalibrationRequirement, str]]:
        return type(self), (self.requirement, str(self))


MAX_SHIFT_PX = 1_000_000


@dataclass(frozen=True, slots=True)
class RenderSpec:
    center: tuple[float, float]
    size: tuple[int, int]
    scale_arcsec: float
    rotation_deg: float = 0.0
    crop: Region | None = None
    # ``None`` selects the automatic values; a number is an explicit cap.
    tile_size: int | None = None
    max_working_bytes: int | None = None
    max_output_bytes: int = DEFAULT_OUTPUT_BYTES
    projection: SkyProjection = "TAN"
    # Panini eye distance: 0 is rectilinear, 1 the classic Panini; other values are the
    # variable-distance (vedutismo) family.
    panini_distance: float = 1.0
    # Auto Frame crops Mercator and Panini grids where they are stretched more than this.
    stretch_limit: float = DEFAULT_STRETCH_LIMIT
    # Moves the picture right and down in the frame by output pixels, without tilting the view.
    shift: tuple[float, float] = (0.0, 0.0)

    @property
    def working_bytes(self) -> int:
        """The working memory budget: the explicit cap, or 40% of RAM up to 8 GiB."""
        if self.max_working_bytes is None:
            return default_working_bytes()
        return self.max_working_bytes

    def output_region(self) -> Region:
        width, height = self.size
        crop = self.crop or Region(0, 0, width, height)
        if not (
            0 <= crop.x < crop.x + crop.width <= width
            and 0 <= crop.y < crop.y + crop.height <= height
        ):
            raise ValueError("Expected a positive output size and a nonempty in-bounds crop.")
        if min(self.tile_size or 1, self.working_bytes, self.max_output_bytes) < 1:
            raise ValueError("Tile size and resource budgets must be positive.")
        if not all(abs(value) <= MAX_SHIFT_PX for value in self.shift):
            raise ValueError(f"The shift must be finite and at most {MAX_SHIFT_PX:,} px.")
        if not MIN_STRETCH_LIMIT <= self.stretch_limit <= MAX_STRETCH_LIMIT:
            raise ValueError(
                f"The stretch limit must be between {MIN_STRETCH_LIMIT:g} and "
                f"{MAX_STRETCH_LIMIT:g}."
            )
        return crop

    def resized(self, percent: int) -> "RenderSpec":
        """The same view with sides of ``percent`` of these; parts of a pixel are left out."""
        if percent == 100:
            return self
        width, height = (reduced_side(side, percent) for side in self.size)
        crop = self.crop
        if crop is not None:
            wide, high = reduced_side(crop.width, percent), reduced_side(crop.height, percent)
            crop = Region(
                min(crop.x * percent // 100, width - wide),
                min(crop.y * percent // 100, height - high),
                wide,
                high,
            )
        return replace(
            self,
            size=(width, height),
            scale_arcsec=self.scale_arcsec * 100 / percent,
            crop=crop,
            shift=(self.shift[0] * percent / 100, self.shift[1] * percent / 100),
        )

    def output_geometry(self) -> PanelGeometry:
        return sky_output_geometry(
            self.center,
            self.size,
            self.scale_arcsec,
            self.rotation_deg,
            self.output_region(),
            projection=self.projection,
            panini_distance=self.panini_distance,
            shift=self.shift,
        )

    def output_wcs(self) -> WCS:
        return sky_output_wcs(
            self.center,
            self.size,
            self.scale_arcsec,
            self.rotation_deg,
            self.output_region(),
            projection=self.projection,
            shift=self.shift,
        )


@dataclass(frozen=True, slots=True)
class SkyPreflight:
    panels: int
    width: int
    height: int
    channels: int


@dataclass(frozen=True, slots=True)
class RenderProfile:
    """Wall time of one raster pass and the summed worker time of each stage."""

    workers: int
    tile_size: int
    tiles: int
    wall_seconds: float
    map_seconds: float
    read_seconds: float
    sample_seconds: float
    blend_seconds: float
    write_seconds: float = 0.0


@dataclass(frozen=True, slots=True)
class LayerReport:
    """What a layered (sky + ground) render used: panels, left-out panels and the horizon gap."""

    ground_panels: int
    left_out: tuple[int, ...] = ()  # project panel indices of other sky frames
    fallback_groups: tuple[int, ...] = ()
    # Tallest contiguous gap fill run in one raster column, and the output pixels that the
    # sky layer's gap fill supplies (previews scale); None when a renderer cannot tell.
    max_gap_px: int | None = 0
    filled_px: int | None = 0
    gap_fit_fallback: int = 0  # sky panels whose gap fill copies the nearest row (too few samples)


@dataclass(frozen=True, slots=True)
class MosaicResult:
    width: int
    height: int
    covered_pixels: int
    panels: int
    tiles: int
    peak_reserved_bytes: int
    rejected_coordinates: int
    backend: str = "cpu"
    refinement: RefinementReport | None = None
    common_pixels: int | None = None
    photo: PhotoReport | None = None
    profile: RenderProfile | None = None
    tonal: TonalReport | None = None
    layers: LayerReport | None = None
    star_color: StarColor | None = None
    samples: int = 1  # averaged per output pixel and direction, with smooth downsizing
    halpha: "HalphaReport | None" = None
    cpu_reason: str | None = None  # why an offered renderer did not draw the picture


@dataclass(frozen=True, slots=True)
class PhotoExport:
    tone: PhotoTone | None
    auto_frame: bool = False
    frame_locks: frozenset[FrameLock] = frozenset()
    options: PhotoOptions = DEFAULT_PHOTO


@dataclass(frozen=True, slots=True, eq=False)
class PreviewFrame:
    """Read-only linear raster over the preview grid, with the gains of ``star_color``."""

    tile: Tile
    output_size: tuple[int, int]
    output_wcs: WCS | None
    peak_reserved_bytes: int
    common_coverage: NDArray[np.bool_] | None = None
    seam_width: float | None = None
    fitted_grid: RenderSpec | None = None
    visual_only: bool = False
    suggested_crop: Region | None = None
    suggested_rotation: float | None = None
    level: SkyPose | None = None  # the panorama's level pose, for yaw, pitch and roll
    field: SkyField | None = None  # how much sky the panels cover, for the projection choice
    tone_levels: tuple[float, float] | None = None
    shadow_level: float | None = None  # measured with ``tone_levels``
    photo: PhotoReport | None = None
    outlines: tuple[DetectorOutline, ...] = ()
    profile: RenderProfile | None = None
    gpu_scene: GpuScene | None = None
    tonal: TonalReport | None = None
    layers: LayerReport | None = None
    steps: StepCounts = StepCounts()  # panel steps computed and reused for this preview
    star_color: StarColor | None = None
    halpha: NDArray[np.float32] | None = None  # light and weight, which the pixels lack
    halpha_report: "HalphaReport | None" = None


class _RasterPanel(Protocol):
    @property
    def name(self) -> str: ...
    @property
    def source(self) -> PanelSource: ...
    @property
    def weight(self) -> float: ...
    @property
    def correction(self) -> PanelCorrection | None: ...
    @property
    def feather(self) -> float: ...


type _Coordinates = tuple[NDArray[np.float64], NDArray[np.float64], NDArray[np.bool_]]
type _Scale = tuple[float, float]


@dataclass(frozen=True, slots=True)
class _Panel:
    name: str
    source: PanelSource
    geometry: SkyGeometry
    weight: float
    wcs_origin: str = "primary WCS"
    correction: PanelCorrection | None = None
    footprint: PixelBounds | None = None
    rms_arcsec: float | None = None
    feather: float = 0.0  # source pixels over which the weight fades at the frame edge
    # The sky pixels without the horizon gap fill, read through the same wrappers as
    # ``source`` (photo decode, decode cache), so a render can tell the fill apart.
    plain: PanelSource | None = None
    enhancement: EnhancementRecord | None = None  # the RC Astro entry the pixels come from
    # The ground view of a Sky + Ground sky panel, read through the same wrappers; the decode
    # cache writes its entry in the same pass as the sky's, for the ground set to open.
    ground: PanelSource | None = None
    reader: object | None = None  # the file reader ``source`` and ``plain`` share; one lock
    # Where the masked source can return valid pixels; a tile out of its reach is not read.
    reach: ContentReach | None = None
    # The pixels of ``source`` before the photo decode, for the viewer to read by itself.
    native: NativePixels | None = None
    fade: "FadeMap | None" = None  # weight of an H-alpha frame, in place of ``feather``


def reprojected_grid(
    spec: RenderSpec, projection: SkyProjection, panini_distance: float | None = None
) -> RenderSpec:
    """A fixed grid under another projection: same center, scale, size and roll.

    The crop is dropped, since its pixel box does not carry over to the new projection.
    """
    return replace(
        spec,
        projection=projection,
        panini_distance=spec.panini_distance if panini_distance is None else panini_distance,
        crop=None,
    )


def _footprint_reservation(panels: int, working_bytes: int) -> int:
    reserved = panels * _FOOTPRINT_BYTES_PER_PANEL
    # Preserve the sampling budget on small jobs. Footprint selection is optional.
    return reserved if panels > 1 and reserved <= working_bytes // 32 else 0


def sky_band_label(panel_filter: str | None, common_filter: str | None) -> str:
    """Resolve the grouping label for a sky panel."""
    return panel_filter or (common_filter or "").strip() or DEFAULT_SKY_BAND


def _common_band(
    sources: Sequence[PanelSource],
    declared_filter: str | None,
    filter_overrides: Mapping[int, str] | None = None,
) -> tuple[str, bool]:
    declared_filter = (declared_filter or "").strip() or None
    overrides = filter_overrides or {}
    filters = [
        overrides.get(index, source.descriptor.filter_name) for index, source in enumerate(sources)
    ]
    bands = [sky_band_label(label, declared_filter) for label in filters]
    band = declared_filter or bands[0]
    if any(label != band for label in bands):
        raise SkyCalibrationError("filter", "Expected a common FILTER across the selected panels.")
    return band, not all(filters)


def _set_calibration(
    header: fits.Header,
    sources: Sequence[PanelSource],
    declared_filter: str | None,
    assume_brightness: bool,
    filter_overrides: Mapping[int, str] | None = None,
    *,
    paths: Sequence[Path] | None = None,
) -> None:
    descriptors = [source.descriptor for source in sources]
    band, missing_filters = _common_band(sources, declared_filter, filter_overrides)
    for index, panel in enumerate(descriptors):
        name = paths[index].name if paths is not None else f"Input panel {index + 1}"
        metadata = sources[index].photo_metadata
        if panel.icc_encoding == "srgb" or (
            panel.icc_encoding is None and metadata is not None
            and metadata.uint16_rgb and metadata.exif_srgb
        ):
            raise ValueError(
                f"{name} uses sRGB-encoded samples. Scientific rendering requires linear "
                "panels with a common brightness scale."
            )
        if panel.icc_encoding == "unsupported":
            raise ValueError(
                f"{name} has an unsupported TIFF ICC profile. Supply a linear, "
                "color-managed copy with compatible brightness units."
            )
    labels = [panel.unit for panel in descriptors if panel.unit is not None]
    units = [u.Unit(label, format="fits", parse_strict="silent") for label in labels]
    if units and any(unit != units[0] for unit in units):
        raise ValueError("Input BUNIT values must use the same brightness scale.")
    if any(u.pix in unit.bases for unit in units):
        raise ValueError("Per-pixel units require an area-aware conversion before mosaicking.")
    brightness_units = (u.Jy / u.sr, u.W / (u.m**2 * u.sr), u.W / (u.m**2 * u.nm * u.sr))
    if not assume_brightness and (
        len(units) != len(sources)
        or not any(units[0].is_equivalent(candidate) for candidate in brightness_units)
    ):
        raise SkyCalibrationError(
            "brightness", "Expected a surface-brightness BUNIT or --assume-surface-brightness."
        )

    header["FILTER"] = band
    if labels:
        header["BUNIT"] = labels[0]
    if assume_brightness:
        header.add_history("User declared a common surface-brightness scale for all panels.")
    if missing_filters:
        header.add_history(f"Used {band} for panels with missing filter metadata.")


def _remove_sky_wcs(
    header: fits.Header, target: PanelGeometry, *, reason: str = "unanchored"
) -> None:
    """Drop a celestial WCS that does not describe the export grid.

    An unanchored export has relative axes. A Panini export has sky axes, but FITS has no
    Panini projection.
    """
    for key in target.wcs.to_header():
        header.remove(key, ignore_missing=True, remove_all=True)
    if reason == "unanchored":
        header["AMFRAME"] = ("UNANCHORED", "Relative star-aligned frame; no sky WCS")
        header.add_history("Unanchored alignment: positions are relative, not celestial.")
    else:
        header["AMPROJ"] = ("PANINI", "Panini sky projection; no FITS WCS")
        header.add_history("Panini projection: FITS cannot describe the grid, so no WCS.")


def _export_header(
    target: WCS,
    panels: Sequence[_Panel],
    declared_filter: str | None,
    assume_brightness: bool,
    filter_overrides: Mapping[int, str],
    paths: Sequence[Path],
    *,
    photo: PhotoReport | None = None,
) -> fits.Header:
    header = target.to_header()
    sources = [panel.source for panel in panels]
    if photo:
        header["FILTER"], _ = _common_band(sources, declared_filter, filter_overrides)
        header["AMINTENT"] = ("PHOTO", "sRGB photo export")
    else:
        _set_calibration(
            header, sources, declared_filter, assume_brightness, filter_overrides, paths=paths
        )
    projection = target.wcs.ctype[0][5:]
    header.add_history(f"AstroMosaic {version('astromosaic')}: CPU ICRS {projection} reprojection.")
    if photo:
        header.add_history("Linear sRGB working space; bilinear valid support; normalized weights.")
        header.add_history(_DEFAULT_PHOTO_HISTORY)
        header.add_history(
            f"Photo exposure {photo.requested_exposure}; brightness {photo.requested_brightness}."
        )
        if photo.reference_panel is not None:
            header.add_history(f"Photo reference: input {photo.reference_panel}.")
    else:
        header.add_history("Bilinear valid support; normalized panel weights; linear float32.")
    for index, panel in enumerate(panels, start=1):
        fingerprint = panel.source.descriptor.fingerprint
        header.add_history(
            f"Input {index}: {fingerprint.size_bytes} bytes; weight {panel.weight:g}"
        )
        header.add_history(f"Input {index}: mtime_ns {fingerprint.modified_ns}; {panel.wcs_origin}")
        if photo is not None:
            effective = photo.panels[index - 1]
            header.add_history(f"Input {index}: {effective.color_method}; {effective.color_origin}")
            if effective.profile_preset is not None:
                header.add_history(f"Input {index}: {effective.profile_preset} preset.")
            if (profile := effective.profile_sha256) is not None:
                header.add_history(f"Input {index}: effective ICC SHA-256")
                header.add_history(profile)
            header.add_history(
                f"Input {index}: exposure {effective.exposure_method}; gain {effective.exposure_gain:.9g}"
            )
            if effective.exposure_detail:
                header.add_history(effective.exposure_detail)
            if photo.requested_brightness != "off":
                fit = effective.brightness
                header.add_history(f"Input {index}: brightness {fit.method}; peer {effective.overlap_reference}")
                header.add_history(f"Gain {fit.gain:.9g}; affine offset {fit.offset:.9g}.")
                header.add_history(f"Fit samples {fit.training_samples}; held out {fit.held_out_samples}.")
                if fit.before_p95 is not None and fit.after_p95 is not None:
                    header.add_history(f"Held-out RGB P95 {fit.before_p95:.8g} to {fit.after_p95:.8g}.")
                if fit.detail:
                    header.add_history(fit.detail)
        if index - 1 in filter_overrides:
            original = panel.source.descriptor.filter_name or "(missing)"
            header.add_history(
                f"Input {index}: FILTER {original} assigned as {filter_overrides[index - 1]}."
            )
        mask = panel.source.sky_mask_fingerprint
        if isinstance(mask, SourceFingerprint):
            header.add_history(
                f"Input {index}: sky mask {mask.size_bytes} bytes; mtime_ns {mask.modified_ns}"
            )
        elif mask is not None:
            header.add_history(f"Input {index}: project sky mask SHA-256")
            header.add_history(mask)
        record = panel.enhancement
        if record is not None:
            names = "+".join(product.upper() for product in record.products)
            models = ", ".join(f"{p.upper()} ML {v:g}" for p, v in sorted(record.ml_versions.items()))
            header.add_history(f"Input {index}: RC Astro {names} enhanced; CLI {record.cli_version}.")
            header.add_history(f"Input {index}: {models}.")
            header.add_history(f"Input {index}: enhancement settings {record.settings}")
        correction = panel.correction
        if correction is not None:
            dx, dy = correction.shift
            offset, gradient_x, gradient_y = correction.background
            header.add_history(f"Input {index}: {projection} shift ({dx:.8g}, {dy:.8g}) px")
            header.add_history(f"Input {index}: relative gain {correction.gain:.8g}")
            header.add_history(
                f"Input {index}: background {offset:.8g}, {gradient_x:.8g}, {gradient_y:.8g}"
            )
    return header


_DEFAULT_PHOTO_HISTORY = "Encoded sRGB2014 RGB UInt16 with binary associated alpha."

# Contribution code bit of a sky pixel supplied by the horizon gap fill (the codes 1 sky,
# 2 ground and 3 both are the existing layer codes).
GAP_FILL_CODE = 4

type _StageSeconds = tuple[float, float, float, float]  # map, read, sample, blend
_NO_SECONDS: _StageSeconds = (0.0, 0.0, 0.0, 0.0)


@dataclass(frozen=True, slots=True)
class _RenderedTile:
    tile: Tile
    rejected_coordinates: int
    contributions: NDArray[np.uint8] | None = None
    common_coverage: NDArray[np.bool_] | None = None
    seconds: _StageSeconds = _NO_SECONDS
    ground_weight: NDArray[np.float32] | None = None  # of a composition
    fade: NDArray[np.float32] | None = None  # of frames with a ``FadeMap``: their joined weight
    halpha: NDArray[np.float32] | None = None  # light and weight per pixel of the H-alpha layer


def _add_seconds(first: _StageSeconds, second: _StageSeconds) -> _StageSeconds:
    return (
        first[0] + second[0], first[1] + second[1], first[2] + second[2], first[3] + second[3]
    )


class _SourceLocks:
    """One lock per panel source: file-backed sources share a seekable stream."""

    def __init__(self) -> None:
        self._guard = Lock()
        self._locks: dict[int, Lock] = {}

    def __call__(self, source: object) -> Lock:
        with self._guard:
            return self._locks.setdefault(id(source), Lock())


_SOURCE_LOCKS = _SourceLocks()


def _read_lock(source: PanelSource, reader: object | None = None) -> AbstractContextManager[object]:
    # A cached source reads full resolution from its original file, so it locks too.
    # A wrapper that shares a file with another reader names the file's reader to lock.
    return _SOURCE_LOCKS(reader if reader is not None else getattr(source, "lock_key", source))


@dataclass(slots=True)
class _WorkingBudget:
    limit: int
    peak: int = 0

    def reserve(self, size: int) -> bool:
        if size > self.limit:
            return False
        self.peak = max(self.peak, size)
        return True


_GAP_FIT_WORKERS = 4  # horizon gap models fitted at once; each gets a share of the budget


def _has_both(mask: object) -> TypeIs[SourceMask]:
    return isinstance(mask, SourceMask) and SKY in mask.labels and FOREGROUND in mask.labels


def _gap_masks(
    count: int, sky_masks: Mapping[int, SkyMask], gap_band_px: int
) -> dict[int, SourceMask]:
    """The panels whose sky layer gets a horizon gap fill: a sky mask with sky and ground."""
    if gap_band_px <= 0:
        return {}
    return {index: mask for index in range(count) if _has_both(mask := sky_masks.get(index))}


def _edge_masks(
    count: int, sky_masks: Mapping[int, SkyMask], ground_masks: Mapping[int, SourceMask]
) -> dict[int, SourceMask]:
    """The panels whose boundary is refined: the sky mask, else the ground mask, with both."""
    found = {}
    for index in range(count):
        sky_mask = sky_masks.get(index)
        content = sky_mask if isinstance(sky_mask, SourceMask) else ground_masks.get(index)
        if _has_both(content):
            found[index] = content
    return found


def _fit_gap_models(
    raws: Mapping[int, PanelSource],
    masks: Mapping[int, SourceMask],
    pixels: Mapping[int, Inputs],
    gap_band_px: int,
    working_bytes: int,
    context: JobContext,
) -> dict[int, GapModel | None]:
    """The gap models of the panels in ``masks``, several panels at a time.

    Each fit reads only its own file; the working budget is shared out between the fits
    that run together. A fit whose samples exceed its share is fitted again afterwards with
    the whole budget, so neither the models nor a budget failure depend on the workers.
    """
    indices = list(masks)
    if not indices:
        return {}
    workers = max(1, min(_GAP_FIT_WORKERS, len(indices)))
    budget = working_bytes // workers
    store = default_step_store()

    def fit(index: int, share: int) -> GapModel | None:
        mask = masks[index]
        depends = (pixels[index], mask_inputs(mask), int(gap_band_px))

        def compute() -> GapModel | None:
            model = fit_gap_model(raws[index], mask, gap_band_px, share, context)
            record_step("gap-model", "computed")
            return model

        try:
            return store.get(GAP_MODEL, depends, compute)
        except ValueError as error:
            raise ValueError(f"Input panel {index + 1}: {error}") from error

    def shared(index: int) -> GapModel | None | ValueError:
        try:
            return fit(index, budget)
        except ValueError as error:
            return error  # fitted again below with the whole budget

    if workers == 1:
        models = [fit(index, working_bytes) for index in indices]
    else:
        with ThreadPoolExecutor(workers, thread_name_prefix="astromosaic-gap-fit") as pool:
            tried = list(pool.map(shared, indices))
        models = [
            fit(index, working_bytes) if isinstance(model, ValueError) else model
            for index, model in zip(indices, tried, strict=True)
        ]
    return dict(zip(indices, models, strict=True))


def _refine_panels(
    raws: Mapping[int, PanelSource],
    masks: Mapping[int, SourceMask],
    pixels: Mapping[int, Inputs],
    working_bytes: int,
    context: JobContext,
) -> dict[int, tuple[SourceMask, EdgeRefiner | None]]:
    """The corrected mask and the edge settings of the panels in ``masks``, several at a time.

    Cells that plainly carry the wrong label are changed first; the edge settings then belong
    to the corrected boundary. A panel's result depends only on that panel.
    """
    if not masks:
        return {}

    def refine(index: int) -> tuple[SourceMask, EdgeRefiner | None]:
        source = raws[index]
        corrected = cell_corrected_mask(source, masks[index], context, pixels=pixels[index])
        return corrected, EdgeRefiner.for_panel(source, corrected, context, pixels=pixels[index])

    # A correction reads one row of mask cells at a time and sorts copies of it.
    row_bytes = max(
        raws[index].tile_bytes(
            Region(0, 0, mask.source_size[0], ceil(mask.source_size[1] / mask.size[1]))
        )
        for index, mask in masks.items()
    )
    workers = max(1, min(cpu_workers(), len(masks), working_bytes // (16 * row_bytes)))
    with ThreadPoolExecutor(workers, thread_name_prefix="astromosaic-edge-mask") as pool:
        # Each thread sees the caller's ``shared_refiners`` scope through a copied context.
        waiting = {index: pool.submit(copy_context().run, refine, index) for index in masks}
        refined = {}
        for index, future in waiting.items():
            try:
                refined[index] = future.result()
            except BaseException as error:
                pool.shutdown(wait=False, cancel_futures=True)
                if isinstance(error, ValueError):
                    raise ValueError(f"Input panel {index + 1}: {error}") from error
                raise
    return refined


def _finished_contents(
    raws: Mapping[int, PanelSource],
    masks: Mapping[int, tuple[SourceMask, EdgeRefiner | None]],
    models: Mapping[int, GapModel | None],
    pixels: Mapping[int, Inputs],
    gap_band_px: int,
    working_bytes: int,
    context: JobContext,
) -> dict[int, PanelContent]:
    """The finished labels and gap fill of the masked panels, several panels at a time.

    A panel that does not fit its share of the budget keeps computing its tiles.
    """
    cache = default_decode_cache()
    if cache is None or not masks or not _KEEP_PANEL_CONTENT:
        return {}

    def finish(index: int) -> PanelContent:
        mask, refiner = masks[index]
        try:
            return panel_content(
                cache, raws[index], mask, refiner, models.get(index), gap_band_px, pixels[index],
                share, context,
            )
        except ValueError:
            return PanelContent()

    # A strip of a build: a few hundred rows and the margin around them, for every worker.
    strip_bytes = max(
        select_content(raws[index], mask, SKY, working_bytes, refiner).tile_bytes(
            Region(0, 0, raws[index].descriptor.width, min(256, raws[index].descriptor.height))
        )
        for index, (mask, refiner) in masks.items()
    )
    workers = max(1, min(cpu_workers(), len(masks), working_bytes // max(1, 2 * strip_bytes)))
    share = working_bytes // workers
    with ThreadPoolExecutor(workers, thread_name_prefix="astromosaic-panel-content") as pool:
        return dict(zip(masks, pool.map(finish, masks), strict=True))


# Output pixels blended at a time; their arrays fit the CPU cache. The processes of a large
# export set `export_processes.CHUNK_PIXELS`.
_CHUNK_PIXELS = 1 << 15
_KEEP_PANEL_CONTENT = True  # tests switch it off to compare against computing every tile
_SKIP_UNREACHED_PANELS = True  # tests switch it off to compare against reading every panel


def _try_tile[P: _RasterPanel](
    region: Region,
    panels: Iterable[P],
    make_mapper: Callable[[], Callable[[P], _Coordinates]],
    budget: _WorkingBudget,
    context: JobContext,
    channels: int,
    *,
    visual: bool = False,
    coverage_only: bool = False,
) -> _RenderedTile | None:
    """Blend the panels' samples over ``region``; None when the budget is exhausted.

    ``coverage_only`` finds only which pixels are valid: the same reads and weights, without
    sampling, correcting or blending the pixel values, which stay NaN.
    """
    count = region.width * region.height
    output_bytes = _TILE_FIXED_BYTES + count * (_OUTPUT_BYTES_PER_PIXEL + 64 * (channels - 1))
    if not budget.reserve(output_bytes):
        return None

    rejected = 0
    map_panel = None
    map_s = read_s = sample_s = blend_s = 0.0
    # Visual output accumulates in float32; the scientific path keeps the float64 reference.
    numerator = np.zeros((count, channels), dtype=np.float32 if visual else np.float64)
    denominator = np.zeros(count, dtype=np.float64)
    weight_scale = np.zeros(count, dtype=np.float64)
    joined: NDArray[np.float32] | None = None
    for panel in panels:
        context.check_cancelled()
        fade: FadeMap | None = getattr(panel, "fade", None)
        started = perf_counter()
        if map_panel is None:
            map_panel = make_mapper()
        correction = panel.correction
        px, py, usable = map_panel(panel)
        rejected += count - int(np.count_nonzero(usable))
        descriptor = panel.source.descriptor
        window = source_window(px, py, usable, descriptor.width, descriptor.height)
        mark = perf_counter()
        map_s += mark - started
        if window is None:
            continue
        reach: ContentReach | None = getattr(panel, "reach", None)
        if getattr(panel.source, "fixed_level", None) is not None:
            reach = None  # an averaged pixel reaches a little farther than its source pixels
        if _SKIP_UNREACHED_PANELS and reach is not None and not reach.touches(window.region):
            continue  # its mask gives no valid pixel in this window
        try:
            section, points = None, window
            level = _pyramid_level(panel.source, window, px, py)
            if level is not None:
                reduced = _reduced_window(level, px, py, usable)
                if reduced is None:
                    continue
                if not budget.reserve(output_bytes + level.tile_bytes(reduced.region)):
                    return None
                section, points = level.read(reduced.region), reduced
            if section is None:
                reserved_bytes = output_bytes + panel.source.tile_bytes(window.region)
                if not budget.reserve(reserved_bytes):
                    return None
                with _read_lock(panel.source, getattr(panel, "reader", None)):
                    section = panel.source.read_tile(window.region)
            read_s, mark = read_s + perf_counter() - mark, perf_counter()
            parts: Iterable[tuple[NDArray[np.intp], NDArray[np.floating] | None]] = (
                [(supported(section, points, visual=visual), None)]
                if coverage_only
                else sample_parts(section, points, visual=visual, size=_CHUNK_PIXELS)
            )
        except (OSError, ValueError) as error:
            raise ValueError(f"{panel.name}: {error}") from error
        del section
        for indices, values in parts:
            sample_s, mark = sample_s + perf_counter() - mark, perf_counter()
            x, y = px[indices], py[indices]
            if values is not None and correction is not None:
                correction.apply(values, x, y, descriptor.width, descriptor.height)

            weight: float | NDArray[np.float64] = panel.weight
            if panel.feather > 0:
                weight = panel.weight * feather_weight(
                    x, y, descriptor.width, descriptor.height, panel.feather
                )
            if fade is not None:
                share = fade(x, y)
                weight = weight * share
                if joined is None:
                    joined = np.zeros(count, dtype=np.float32)
                joined[indices] += share
            # Scale at each pixel so both very large and very small finite weights stay usable.
            before = weight_scale[indices]
            scale = np.maximum(before, weight)
            previous = (before / scale).astype(numerator.dtype)
            current = (weight / scale).astype(numerator.dtype)
            if values is not None:
                numerator[indices] = (
                    numerator[indices] * previous[:, None]
                    + values.reshape(indices.size, channels) * current[:, None]
                )
            denominator[indices] = denominator[indices] * previous + current
            weight_scale[indices] = scale
            blend_s, mark = blend_s + perf_counter() - mark, perf_counter()

    started = perf_counter()
    valid = denominator > 0
    pixels = np.full(numerator.shape, np.nan, dtype=np.float32)
    channel_valid = valid[:, None]
    if not coverage_only:
        with np.errstate(over="ignore", invalid="ignore"):
            np.divide(numerator, denominator[:, None], out=pixels, where=channel_valid)
        if np.any(channel_valid & ~np.isfinite(pixels)):
            raise ValueError("A corrected mosaic sample exceeds the supported float32 range.")
    shape = (region.height, region.width)
    pixel_shape = shape if channels == 1 else (*shape, channels)
    blend_s += perf_counter() - started
    return _RenderedTile(
        Tile(region, pixels.reshape(pixel_shape), valid.reshape(shape)),
        rejected,
        seconds=(map_s, read_s, sample_s, blend_s),
        # Where frames overlap, the edge of one leaves the full weight of the others.
        fade=None if joined is None else np.minimum(joined, 1).reshape(shape),
    )


def _decode_settings(source: PanelSource) -> str | None:
    """Cache settings: the photo decode, or the linear samples with their sky mask."""
    settings = getattr(source, "decode_settings", None)
    if isinstance(settings, str):
        return settings
    if isinstance(source, CachedPanelSource):
        return None
    descriptor = source.descriptor
    content_key = getattr(source, "content_key", None)
    return "|".join(
        (
            "linear-v1",
            str(source.sky_mask_fingerprint),
            ",".join(descriptor.mask_provenance),
            *((content_key,) if content_key is not None else ()),
            *raw_settings(source),
        )
    )


def _cacheable(source: PanelSource) -> bool:
    """False for legacy foreground sources, whose cache key would not name their mask."""
    return (
        "project-foreground-mask" not in source.descriptor.mask_provenance
        or getattr(source, "content_key", None) is not None
    )


def _decoded_panels(
    panels: list[_Panel],
    paths: Sequence[Path],
    inputs: ExitStack,
    spec: RenderSpec,
    context: JobContext,
    *,
    pyramid: bool,
) -> list[_Panel]:
    """Read decoded panels through the per-user decode cache when it is enabled.

    A panel's plain sky twin gets its own entry (its mask provenance has no gap fill), so
    both read the same levels; a panel whose twin cannot be cached keeps direct decoding.
    A Sky + Ground panel's ground view is written in the same pass, for the ground set.
    """
    cache = default_decode_cache()
    if cache is None:
        return panels

    def settings_of(source: PanelSource) -> str | None:
        settings = _decode_settings(source)
        return settings if settings is not None and _cacheable(source) else None

    _build_entries(cache, panels, paths, settings_of, spec, context)
    result = []
    # The developed RAW files stay too: full-resolution reads go to them.
    keys = {
        metadata.raw.entry
        for panel in panels
        if (metadata := panel.source.photo_metadata) is not None and metadata.raw is not None
    }
    for path, panel in zip(paths, panels, strict=True):
        sources = (panel.source,) if panel.plain is None else (panel.source, panel.plain)
        settings = [(source, settings_of(source)) for source in sources]
        openable = [(source, text) for source, text in settings if text is not None]
        if len(openable) < len(sources):
            result.append(panel)
            continue
        context.check_cancelled()
        group = list(openable)
        if panel.ground is not None and (ground := settings_of(panel.ground)) is not None:
            group.append((panel.ground, ground))
        try:
            keys.update(
                cache.ensure_group(
                    group, path, build_bytes=max(1, spec.working_bytes // 2), context=context
                )
            )
            cached = [
                inputs.enter_context(
                    cache.open(
                        source,
                        path,
                        text,
                        build_bytes=max(1, spec.working_bytes // 2),
                        context=context,
                        pyramid=pyramid,
                    )
                )
                for source, text in openable
            ]
        except ValueError as error:
            raise ValueError(f"{panel.name}: {error}") from error
        except OSError:
            result.append(panel)  # a full or unwritable cache falls back to direct decoding
            continue
        keys.update(entry.key for entry in cached)
        plain = cached[1] if len(cached) > 1 else None
        result.append(replace(panel, source=cached[0], plain=plain))
    try:
        cache.trim_changed(frozenset(keys))
    except OSError:
        pass  # trimming is best effort; the next job retries it
    return result


_CACHE_BUILD_WORKERS = 5  # panels decoded into the cache at once; each gets a budget share


def _build_entries(
    cache: DecodeCache,
    panels: Sequence[_Panel],
    paths: Sequence[Path],
    settings_of: Callable[[PanelSource], str | None],
    spec: RenderSpec,
    context: JobContext,
) -> None:
    """Decode the panels' missing cache entries, several panels at a time.

    A panel's views (its sky, plain sky twin and ground view) share one file reader; they
    are written in one pass over the file. A build that fails here, for example on its share of the budget,
    is left to the caller, which opens every entry again with the whole budget and reports
    the error.
    """
    jobs: list[tuple[Path, list[tuple[PanelSource, str]]]] = []
    keys: set[str] = set()
    for path, panel in zip(paths, panels, strict=True):
        sources = (panel.source,) if panel.plain is None else (panel.source, panel.plain)
        texts = [(source, settings_of(source)) for source in sources]
        if any(text is None for _, text in texts):
            continue
        if panel.ground is not None:
            texts.append((panel.ground, settings_of(panel.ground)))
        missing = []
        for source, text in texts:
            if text is None:
                continue
            key = cache_key(path, source.descriptor, text)
            if key not in keys and not cache.is_complete(key):
                keys.add(key)
                missing.append((source, text))
        if missing:
            jobs.append((path, missing))
    workers = min(_CACHE_BUILD_WORKERS, cpu_workers(), len(jobs))
    if workers < 2:
        return  # the caller builds them in turn
    share = max(1, spec.working_bytes // 2 // workers)

    def fits(source: PanelSource) -> bool:
        """Whether the smallest build strip (two rows and the halo) fits the share."""
        descriptor = source.descriptor
        rows = min(2, descriptor.height)
        return source.tile_bytes(Region(0, 0, descriptor.width, rows)) <= share

    def build(job: tuple[Path, list[tuple[PanelSource, str]]]) -> None:
        path, texts = job
        if not all(fits(source) for source, _ in texts):
            return  # the caller builds it with the whole budget
        try:
            context.check_cancelled()
            cache.ensure_group(texts, path, build_bytes=share, context=context)
        except (OSError, ValueError, MosaicCancelled):
            return

    with ThreadPoolExecutor(workers, thread_name_prefix="astromosaic-decode-cache") as pool:
        list(pool.map(build, jobs))
    context.check_cancelled()


def _apply_tonal(
    panels: list[_Panel],
    paths: Sequence[Path],
    inputs: ExitStack,
    spec: RenderSpec,
    settings: TonalSettings,
    context: JobContext,
    *,
    auto_color: bool = False,
) -> tuple[list[_Panel], TonalSolution | None, StarColor | None]:
    """Fit the R5a joint tonal model on reduced cache levels and attach its terms.

    Exports keep sampling the original files; only the overlap samples come from the
    decode cache. Without the cache the panels stay uncorrected. With ``auto_color``, the
    same levels give the color of the catalog stars.
    """
    missing = StarColor(reason=NO_LEVELS) if auto_color else None
    cache = default_decode_cache()
    if cache is None:
        return panels, None, missing
    tonal_panels = []
    for path, panel in zip(paths, panels, strict=True):
        context.check_cancelled()
        source = panel.source
        if not isinstance(source, CachedPanelSource):
            settings_text = _decode_settings(source)
            if settings_text is None or not _cacheable(source):
                return panels, None, missing
            try:
                source = inputs.enter_context(
                    cache.open(
                        source, path, settings_text,
                        build_bytes=max(1, spec.working_bytes // 2), context=context,
                    )
                )
            except (OSError, ValueError):
                return panels, None, missing
        level = source.level_for(DEFAULT_LEVEL)
        if level is None:
            return panels, None, missing  # too small for a reduced level
        descriptor = source.descriptor
        # An exposure gain (photo metadata or manual EV) is the panel's gain prior; the
        # tonal gain then replaces it.
        exposure = panel.correction.gain if panel.correction is not None else 1.0
        tonal_panels.append(
            TonalPanel(
                source.key, level, panel.geometry,
                descriptor.width, descriptor.height,
                0 if isinstance(panel.geometry, CameraGeometry) else -1,
                log_gain_prior=float(np.log(exposure)) if exposure > 0 else 0.0,
                full=_LockedFrame(source),
                find_sky=source.sky_mask_fingerprint is None,
            )
        )
    store = default_step_store()
    terms, solution = fit_tonal(tonal_panels, settings, context, store=store)
    result = []
    for panel, term in zip(panels, terms, strict=True):
        if term is not None:
            base = panel.correction if panel.correction is not None else PanelCorrection()
            panel = replace(panel, correction=replace(base, gain=1.0, tonal=term))
        result.append(panel)
    color = None
    if auto_color:
        corrections = [panel.correction for panel in result]
        color = measure_star_color(tonal_panels, corrections, context, store=store)
    return result, solution, color


def _pyramid_level(
    source: PanelSource,
    window: SamplingWindow,
    px: NDArray[np.float64],
    py: NDArray[np.float64],
) -> CacheLevel | None:
    """Return the coarsest reduced level no wider than the output sample spacing."""
    if not isinstance(source, CachedPanelSource) or not source.pyramid:
        return None
    if source.fixed_level is not None:
        return source.fixed_level
    indices = window.indices
    if indices.size < 2:
        return None
    adjacent = np.flatnonzero(np.diff(indices) == 1)
    if not adjacent.size:
        return None
    first, second = indices[adjacent], indices[adjacent + 1]
    spacing = float(np.median(np.hypot(px[second] - px[first], py[second] - py[first])))
    return source.level_for(spacing)


class _LockedFrame:
    """Full-resolution reads of a cached panel's original file, for star cutouts.

    Cutouts read the ``coarse`` view: the saved mask cells without edge refinement or
    horizon gap fill, whose halo would make every small cutout a read of hundreds of rows.
    """

    def __init__(self, source: CachedPanelSource) -> None:
        self._source = source
        self._frame = source.coarse
        self.width = source.descriptor.width
        self.height = source.descriptor.height

    def read(self, region: Region) -> Tile:
        with _read_lock(self._source):
            return self._frame.read_tile(region)


def _reduced_window(
    level: CacheLevel,
    px: NDArray[np.float64],
    py: NDArray[np.float64],
    usable: NDArray[np.bool_],
) -> SamplingWindow | None:
    # A reduced pixel i averages source pixels [i f, (i + 1) f); its center is i f + (f - 1) / 2.
    factor = level.factor
    offset = (factor - 1) / 2
    return source_window(
        (px - offset) / factor, (py - offset) / factor, usable, level.width, level.height
    )


def _split(region: Region) -> tuple[Region, Region]:
    if region.width == region.height == 1:
        raise ValueError(
            "The working byte budget cannot fit one output pixel and its source window."
        )
    if region.width >= region.height:
        left = region.width // 2
        return (
            Region(region.x, region.y, left, region.height),
            Region(region.x + left, region.y, region.width - left, region.height),
        )
    top = region.height // 2
    return (
        Region(region.x, region.y, region.width, top),
        Region(region.x, region.y + top, region.width, region.height - top),
    )


type _TileRenderer = Callable[[Region, _Scale, _WorkingBudget, JobContext], _RenderedTile | None]
_MIN_PARALLEL_TILE = 128
_MIN_AVERAGED_TILE = 32


@dataclass(slots=True)
class _ProfileTotals:
    """Collects per-tile stage times on the consuming (writer) thread."""

    workers: int = 1
    tile_size: int = 0
    tiles: int = 0
    stages: list[float] = field(default_factory=lambda: [0.0, 0.0, 0.0, 0.0])
    write_seconds: float = 0.0
    started: float = field(default_factory=perf_counter)

    def add(self, rendered: _RenderedTile) -> None:
        self.tiles += 1
        for index, seconds in enumerate(rendered.seconds):
            self.stages[index] += seconds

    def result(self) -> RenderProfile:
        map_s, read_s, sample_s, blend_s = self.stages
        return RenderProfile(
            self.workers,
            self.tile_size,
            self.tiles,
            perf_counter() - self.started,
            map_s,
            read_s,
            sample_s,
            blend_s,
            self.write_seconds,
        )


def _tile_reservation(edge: int, channels: int) -> int:
    return _TILE_FIXED_BYTES + edge * edge * (_OUTPUT_BYTES_PER_PIXEL + 64 * (channels - 1))


def _tiling(
    tile_size: int | None,
    bounds: Region,
    limit: int,
    channels: int,
    *,
    export: bool,
) -> tuple[int, int]:
    """Return the tile side and worker count for one raster pass."""
    cpus = cpu_workers()

    def workers_for(edge: int) -> int:
        # Leave each worker room for its source windows as well as its output tile.
        return max(1, min(cpus, limit // (2 * _tile_reservation(edge, channels))))

    if tile_size is not None:
        return tile_size, workers_for(tile_size)
    edge = DEFAULT_TILE_SIZE
    if export and workers_for(EXPORT_TILE_SIZE) >= workers_for(DEFAULT_TILE_SIZE):
        edge = EXPORT_TILE_SIZE
    # Small rasters use smaller tiles so that every worker has one.
    while edge > _MIN_PARALLEL_TILE and (
        ceil(bounds.width / edge) * ceil(bounds.height / edge) < workers_for(edge)
    ):
        edge //= 2
    return edge, workers_for(edge)


def _ordered_tiles(
    regions: Iterable[Region],
    render_tile: _TileRenderer,
    job_limit: int,
    workers: int,
    context: JobContext,
    scale: _Scale,
    peaks: list[int],
    *,
    export: bool = False,
) -> Iterator[_RenderedTile]:
    """Render tiles on a thread pool and yield them in submission order.

    At most ``workers`` tiles are queued or rendering, each within ``job_limit`` bytes.
    Closing the iterator stops the remaining jobs before it returns. The threads of an
    ``export`` prefer the performance cores.
    """
    stop = Event()
    is_cancelled = context.is_cancelled

    def cancelled() -> bool:
        return stop.is_set() or (is_cancelled is not None and is_cancelled())

    worker_context = replace(context, is_cancelled=cancelled, on_progress=None)

    def job(region: Region) -> list[_RenderedTile]:
        local = _WorkingBudget(job_limit)
        try:
            return list(_fit_tile(region, render_tile, local, worker_context, scale))
        finally:
            peaks.append(local.peak)

    def finished(future: Future[list[_RenderedTile]]) -> Iterator[_RenderedTile]:
        for rendered in future.result():
            context.check_cancelled()  # as the serial loop does before each tile
            yield rendered

    pending: deque[Future[list[_RenderedTile]]] = deque()
    with ThreadPoolExecutor(
        workers, "astromosaic-tile", prefer_performance_cores_here, (export,)
    ) as pool:
        try:
            for region in regions:
                pending.append(pool.submit(job, region))
                if len(pending) >= workers:
                    yield from finished(pending.popleft())
            while pending:
                yield from finished(pending.popleft())
        finally:
            stop.set()
            for future in pending:
                future.cancel()


def _fit_tile(
    region: Region,
    render_tile: _TileRenderer,
    budget: _WorkingBudget,
    context: JobContext,
    scale: _Scale,
) -> Iterator[_RenderedTile]:
    context.check_cancelled()
    rendered = render_tile(region, scale, budget, context)
    if rendered is not None:
        yield rendered
        return
    for smaller in _split(region):
        yield from _fit_tile(smaller, render_tile, budget, context, scale)


@dataclass(frozen=True, slots=True)
class _RasterPlan:
    render_tile: _TileRenderer
    panel_count: int
    channels: int
    header: fits.Header
    size: tuple[int, int]
    spec: RenderSpec
    output_wcs: WCS | None = None
    refinement: RefinementReport | None = None
    seam_width: float | None = None
    footprint_bytes: int = 0
    profile_bytes: int = 0
    photo: PhotoReport | None = None
    tonal: TonalReport | None = None
    layers: LayerReport | None = None
    star_color: StarColor | None = None  # its gains apply to photo colors, not to these tiles
    samples: int = 1  # per output pixel and direction; ``downsizing.averaged`` sets it
    halpha_report: "HalphaReport | None" = None

    @property
    def color_gains(self) -> Gains | None:
        return self.star_color.gains if self.star_color is not None else None

    def peak_reserved_bytes(self, raster_peak: int) -> int:
        if self.photo is not None:
            return max(raster_peak, self.profile_bytes + self.photo.peak_fit_bytes)
        return raster_peak

    def tiles(
        self, width: int, height: int, budget: _WorkingBudget, context: JobContext,
        *, window: Region | None = None, export: bool = False,
        profile: _ProfileTotals | None = None,
    ) -> Iterator[_RenderedTile]:
        fixed_bytes = self.footprint_bytes + self.profile_bytes
        if not budget.reserve(fixed_bytes):
            raise ValueError("The working byte budget cannot fit the panel footprints and profiles.")
        limit = budget.limit - fixed_bytes
        bounds = Region(0, 0, width, height) if window is None else window
        scale = (self.size[0] / width, self.size[1] / height) if window is None else (1.0, 1.0)
        step, workers = _tiling(
            self.spec.tile_size, bounds, limit, self.channels, export=export
        )
        if profile is not None:
            profile.workers, profile.tile_size = workers, step
        if self.samples > 1:  # a tile holds samples ** 2 values for each of its pixels
            step = max(_MIN_AVERAGED_TILE, step // self.samples)
        right, bottom = bounds.x + bounds.width, bounds.y + bounds.height
        shares: tuple[int, ...] = ()
        if export and context.split_export:
            small, shares = self._process_shares(bounds, limit)
            step = small if shares else step
        regions = [
            Region(x, y, min(step, right - x), min(step, bottom - y))
            for y in range(bounds.y, bottom, step)
            for x in range(bounds.x, right, step)
        ]
        if shares:
            if profile is not None:
                profile.tile_size = step
            yield from self._shared_out(regions, shares, budget, fixed_bytes, context, profile)
            return
        if workers == 1:
            tile_budget = _WorkingBudget(limit)
            try:
                for region in regions:
                    yield from _fit_tile(region, self.render_tile, tile_budget, context, scale)
            finally:
                budget.reserve(fixed_bytes + tile_budget.peak)
            return
        peaks: list[int] = []
        try:
            yield from _ordered_tiles(
                regions, self.render_tile, limit // workers, workers, context, scale, peaks,
                export=export,
            )
        finally:
            # At most ``workers`` jobs hold reservations at once.
            budget.reserve(fixed_bytes + sum(sorted(peaks)[-workers:]))

    def _process_shares(self, bounds: Region, limit: int) -> tuple[int, tuple[int, ...]]:
        """The tile side and each process's threads for a large export; none to stay in this."""
        from astromosaic.pipeline import export_processes

        if bounds.width * bounds.height * self.samples**2 < export_processes.MIN_PIXELS:
            return 0, ()
        step = self.spec.tile_size or export_processes.TILE
        room = limit // (2 * _tile_reservation(step, self.channels))
        if self.samples > 1:
            step = max(_MIN_AVERAGED_TILE, step // self.samples)
        return step, export_processes.thread_shares(min(performance_workers(), room))

    def _shared_out(
        self, regions: Sequence[Region], shares: tuple[int, ...], budget: _WorkingBudget,
        fixed_bytes: int, context: JobContext, profile: _ProfileTotals | None,
    ) -> Iterator[_RenderedTile]:
        """The tiles of ``regions`` from several processes; threads finish after a failure."""
        from astromosaic.pipeline.export_processes import ProcessesLost, process_tiles

        limit = budget.limit - fixed_bytes
        workers = sum(shares)
        peaks: list[int] = []
        if profile is not None:
            profile.workers = workers
        try:
            yield from process_tiles(
                regions, self.render_tile, limit // workers, shares, context, peaks
            )
            return
        except ProcessesLost as error:
            _log.warning("One process renders the export or its rest: %s.", error)
        finally:
            budget.reserve(fixed_bytes + sum(sorted(peaks)[-workers:]))
        workers = min(cpu_workers(), workers)
        if profile is not None:
            profile.workers = workers
        rest, late = regions[len(peaks) :], list[int]()
        try:
            yield from _ordered_tiles(
                rest, self.render_tile, limit // workers, workers, context, (1.0, 1.0), late,
                export=True,
            )
        finally:
            budget.reserve(fixed_bytes + sum(sorted(late)[-workers:]))


@dataclass(frozen=True, slots=True)
class _PreparedMosaic:
    target: PanelGeometry
    panels: Sequence[_Panel]
    channels: int
    header: fits.Header
    size: tuple[int, int]
    spec: RenderSpec
    refinement: RefinementReport | None
    footprint_bytes: int
    visual_only: bool = False
    suggested_crop: Region | None = None
    suggested_rotation: float | None = None
    profile_bytes: int = 0
    photo: PhotoReport | None = None
    preview: bool = False
    tonal: TonalSolution | None = None
    level: SkyPose | None = None
    field: SkyField | None = None  # measured for previews
    gap_band_px: int = 0  # rows the sky pixels reach below a Sky + Ground panel's boundary
    gap_fit_fallback: int = 0  # panels whose gap fill could not fit a surface
    star_color: StarColor | None = None  # None with Auto color off
    halpha: "HalphaLayer | None" = None
    halpha_report: "HalphaReport | None" = None  # present as soon as a panel is marked

    def try_tile(
        self,
        region: Region,
        scale: _Scale,
        budget: _WorkingBudget,
        context: JobContext,
        *,
        origin: tuple[int, int] = (0, 0),
        sky_height: int | None = None,
        plain: bool = False,
        coverage_only: bool = False,
    ) -> _RenderedTile | None:
        """The color tile, which the H-alpha layer beside it never changes."""
        rendered = self._color_tile(
            region, scale, budget, context, origin=origin, sky_height=sky_height, plain=plain,
            coverage_only=coverage_only,
        )
        if rendered is None or self.halpha is None or plain or coverage_only:
            return rendered
        held = (4 * self.channels + 2) * region.width * region.height
        local = _WorkingBudget(budget.limit - held)
        layer = self.halpha.tile(self, region, scale, local, context) if local.limit > 0 else None
        budget.reserve(local.peak + held)
        return None if layer is None else replace(rendered, halpha=layer)

    def _color_tile(
        self,
        region: Region,
        scale: _Scale,
        budget: _WorkingBudget,
        context: JobContext,
        *,
        origin: tuple[int, int],
        sky_height: int | None,
        plain: bool,
        coverage_only: bool,
    ) -> _RenderedTile | None:
        candidates: Iterable[_Panel] = self.panels
        if plain:  # the sky pixels without the horizon gap fill
            candidates = tuple(
                panel if panel.plain is None else replace(panel, source=panel.plain)
                for panel in self.panels
            )
        base = candidates
        if self.footprint_bytes or sky_height is not None:
            tile_bounds = raster_bounds(region, scale, origin)
            if sky_height is not None and not tile_bounds.intersects(
                raster_bounds(Region(0, 0, self.size[0], sky_height))
            ):
                candidates = ()
            elif self.footprint_bytes:
                candidates = (
                    panel
                    for panel in base
                    if panel.footprint is None or panel.footprint.intersects(tile_bounds)
                )

        def make_mapper() -> Callable[[_Panel], _Coordinates]:
            # A sparse verified node grid, or exact evaluation for tiles too small for one.
            mapping: TileWarp | TileSky | None = TileWarp.from_region(
                self.target, region, scale, origin
            )
            if mapping is None:
                mapping = TileSky.from_pixels(self.target, *raster_pixels(region, scale, origin))
            inside = None
            if sky_height is not None:
                # Separable in columns and rows, so the full pixel grid is not needed.
                x = raster_pixels(Region(region.x, 0, region.width, 1), scale, origin)[0]
                y = raster_pixels(Region(0, region.y, 1, region.height), scale, origin)[1]
                inside = (
                    ((y >= -0.5) & (y < sky_height - 0.5))[:, None]
                    & ((x >= -0.5) & (x < self.size[0] - 0.5))[None, :]
                ).ravel()

            def locate(panel: _Panel) -> _Coordinates:
                shift = panel.correction.shift if panel.correction else (0.0, 0.0)
                px, py, usable = mapping.in_panel(panel.geometry, shift)
                if inside is not None:
                    usable &= inside
                return px, py, usable

            return locate

        return _try_tile(
            region,
            candidates,
            make_mapper,
            budget,
            context,
            self.channels,
            # OpenCV rounds positions to 1/32 px, so only photo previews use it.
            visual=self.visual_only and self.preview,
            coverage_only=coverage_only,
        )

    def raster(self) -> _RasterPlan:
        return _RasterPlan(
            self.try_tile,
            len(self.panels),
            self.channels,
            self.header,
            self.size,
            self.spec,
            self.target.wcs if self.target.has_fits_wcs else None,
            self.refinement,
            footprint_bytes=self.footprint_bytes,
            profile_bytes=self.profile_bytes,
            photo=self.photo,
            tonal=tonal_report(self.tonal) if self.tonal is not None else None,
            star_color=self.star_color,
            halpha_report=self.halpha_report,
        )


@dataclass(frozen=True, slots=True)
class _OpenedSky:
    panels: list[_Panel]
    crop: Region
    channels: int
    photo_preparation: PhotoPreparation
    photo_panels: list[PhotoPanel]
    inputs: ExitStack


@contextmanager
def _open_sky_mosaic(
    paths: Sequence[Path],
    spec: RenderSpec,
    destination: Path | None,
    *,
    weights: Sequence[float] | None,
    filter_name: str | None,
    assume_surface_brightness: bool,
    sky_masks: Mapping[int, SkyMask] | None,
    wcs_sidecars: Mapping[int, Path] | None,
    refinement: RefinementSpec | None,
    context: JobContext,
    filter_overrides: Mapping[int, str] | None = None,
    auto_frame: bool = False,
    intent: SkyRenderIntent = "scientific",
    photo_inputs: PhotoInputs | None = None,
    cameras: Mapping[int, CameraGeometry] | None = None,
    ground_masks: Mapping[int, SourceMask] | None = None,
    gap_band_px: int = 0,
    refine_edges: bool = False,
    ground_views: bool = False,
    enhanced: Mapping[int, EnhancedRaster] | None = None,
    raw_white_balance: RawWhiteBalance | None = None,
    read_pixels: bool = True,
) -> Iterator[_OpenedSky]:
    if not paths:
        raise ValueError("Supply at least one FITS, TIFF, or XISF panel.")
    weights = [1.0] * len(paths) if weights is None else weights
    if len(weights) != len(paths) or any(not isfinite(w) or w <= 0 for w in weights):
        raise ValueError("Supply one positive finite weight per input panel.")
    sky_masks = {} if sky_masks is None else sky_masks
    ground_masks = {} if ground_masks is None else ground_masks
    wcs_sidecars = {} if wcs_sidecars is None else wcs_sidecars
    cameras = {} if cameras is None else cameras
    enhanced = {} if enhanced is None else enhanced
    filter_overrides = {} if filter_overrides is None else filter_overrides
    if any(
        index not in range(len(paths))
        for index in (*sky_masks, *ground_masks, *wcs_sidecars, *cameras, *enhanced)
    ):
        raise ValueError(
            "Sky mask, ground mask, WCS sidecar and camera indices must refer to input panels."
        )
    if any(index not in range(len(paths)) for index in filter_overrides):
        raise ValueError("Filter override indices must refer to input panels.")

    crop = spec.output_region()
    photo = intent == "photo"
    photo_preparation = PhotoPreparation(
        photo_inputs, panel_count=len(paths), intent=intent, max_working_bytes=spec.working_bytes
    )
    visual_allowed = photo_preparation.visual_allowed
    format_name: OutputFormatName | None = None
    if destination is not None:
        format_name = photo_format(destination) if photo else scientific_format(destination)
        if not photo and crop.width * crop.height * 5 > spec.max_output_bytes:
            raise ValueError(f"The {format_name} mosaic exceeds the configured output byte limit.")
        if destination.exists() or destination.is_symlink():
            raise FileExistsError(f"The output file already exists: {destination}")
    if read_pixels:
        develop_raw_panels(
            [path for index, path in enumerate(paths) if index not in enhanced],
            spec.working_bytes,
            context,
        )
    with ExitStack() as inputs:
        # A Sky + Ground panel reads through its mask: refined edges for both layers, and for
        # the sky layer the gap fill below its boundary.
        gap_masks = _gap_masks(len(paths), sky_masks, gap_band_px)
        edge_masks = _edge_masks(len(paths), sky_masks, ground_masks) if refine_edges else {}
        raws: dict[int, PanelSource] = {}
        pixels: dict[int, Inputs] = {}
        for index in sorted({*gap_masks, *edge_masks}):
            context.check_cancelled()
            raster = enhanced.get(index)
            try:
                raws[index] = inputs.enter_context(
                    open_panel(
                        paths[index],
                        max_tile_bytes=spec.working_bytes,
                        keep_icc=visual_allowed,
                        enhancement=raster.wrap if raster is not None else None,
                        raw_white_balance=raw_white_balance,
                    )
                )
            except ValueError as error:
                raise ValueError(f"Input panel {index + 1}: {error}") from error
            pixels[index] = pixels_inputs(
                paths[index], raws[index], raster, raw_white_balance, visual_allowed
            )
        fitted = _fit_gap_models(
            raws, gap_masks, pixels, gap_band_px, spec.working_bytes, context
        )
        refined = _refine_panels(raws, edge_masks, pixels, spec.working_bytes, context)
        contents: Mapping[int, PanelContent] = {}
        if read_pixels:
            contents = _finished_contents(
                raws,
                {index: refined.get(index) or (gap_masks[index], None) for index in raws},
                fitted,
                pixels,
                gap_band_px,
                spec.working_bytes,
                context,
            )
        panels = []
        for index, (path, weight) in enumerate(zip(paths, weights, strict=True)):
            context.check_cancelled()
            detail = ""
            rms_arcsec = None
            masked = None
            try:
                sky_mask = sky_masks.get(index)
                source: PanelSource
                if index in raws:
                    raw = raws[index]
                    content, refiner = refined.get(index) or (gap_masks[index], None)
                    finished = contents.get(index, PanelContent())
                    reads = SharedReads(raw, content, refiner, finished.labels)
                    if index in gap_masks:
                        source = GapFilledSource(
                            raw, content, fitted[index], gap_band_px, spec.working_bytes, refiner,
                            reads, fill=finished.fill,
                        )
                        masked = MaskedView.of(
                            content, SKY, refiner, finished, fitted[index], gap_band_px
                        )
                    else:
                        label = SKY if isinstance(sky_mask, SourceMask) else FOREGROUND
                        source = select_content(
                            raw, content, label, spec.working_bytes, refiner, reads
                        )
                        masked = MaskedView.of(content, label, refiner, finished)
                else:
                    raster = enhanced.get(index)
                    source = inputs.enter_context(
                        open_panel(
                            path,
                            max_tile_bytes=spec.working_bytes,
                            sky_mask=sky_mask,
                            foreground_mask=ground_masks.get(index),
                            keep_icc=visual_allowed,
                            enhancement=raster.wrap if raster is not None else None,
                            raw_white_balance=raw_white_balance,
                        )
                    )
                descriptor = source.descriptor
                photo_preparation.reserve_embedded_profile(source)
                provenance = {
                    "tiff-description": "TIFF description WCS",
                    "xisf-fits-keywords": "XISF FITS keywords",
                    None: "primary WCS",
                    "primary-header": "primary WCS",
                }[descriptor.wcs_provenance]
                if visual_allowed:
                    detail = " Run Align for the sky panels, or Plate Solve for this panel."
                geometry: SkyGeometry
                if index in cameras:
                    geometry, provenance = cameras[index], "aligned camera model"
                elif index in wcs_sidecars:
                    from astromosaic.astrometry.solve import load_solution, read_solution_quality

                    sidecar = wcs_sidecars[index]
                    geometry, provenance = load_solution(sidecar, source)
                    if refinement is not None and refinement.max_shift_px is None:
                        quality = read_solution_quality(sidecar)
                        rms = quality.get("rms_arcsec")
                        if (
                            quality.get("grade") == "catalog-validated"
                            and isinstance(rms, int | float) and not isinstance(rms, bool)
                            and isfinite(rms) and rms >= 0
                        ):
                            rms_arcsec = float(rms)
                else:
                    geometry = read_panel_geometry(
                        source.header, descriptor.width, descriptor.height
                    )
            except ValueError as error:
                name = f" ({path.name})" if visual_allowed or auto_frame else ""
                raise ValueError(f"Input panel {index + 1}{name}: {error}{detail}") from error
            panel = _Panel(
                path.name, source, geometry, weight, provenance, rms_arcsec=rms_arcsec,
                reach=getattr(source, "content_reach", None),
                enhancement=enhanced[index].record if index in enhanced else None,
            )
            if index not in raws or masked is not None:
                panel = replace(
                    panel,
                    native=NativePixels(
                        path,
                        descriptor.fingerprint,
                        (descriptor.width, descriptor.height),
                        3 if descriptor.channel_layout == "rgb" else 1,
                        visual_allowed,
                        enhanced.get(index),
                        raw_white_balance,
                        sky_mask if masked is None else None,
                        ground_masks.get(index) if masked is None else None,
                        masked,
                    ),
                )
            if isinstance(source, GapFilledSource):
                panel = replace(
                    panel,
                    plain=source.plain,
                    ground=source.ground if ground_views else None,
                    reader=source.lock_key,
                )
            panels.append(panel)

        photo_panels = photo_preparation.prepare_panels(
            ((path, panel.source, panel.geometry) for path, panel in zip(paths, panels, strict=True)),
            context,
            refinement_requested=refinement is not None,
        )
        layout = panels[0].source.descriptor.channel_layout
        if any(panel.source.descriptor.channel_layout != layout for panel in panels):
            raise ValueError("Supply either all mono or all RGB panels.")
        channels = 3 if layout == "rgb" else 1
        if format_name is not None and not photo:
            if (
                minimum_output_bytes(format_name, crop.width, crop.height, channels)
                > spec.max_output_bytes
            ):
                raise ValueError(
                    f"The {format_name} mosaic exceeds the configured output byte limit."
                )
        yield _OpenedSky(panels, crop, channels, photo_preparation, photo_panels, inputs)


def preflight_sky_mosaic(
    paths: Sequence[Path],
    spec: RenderSpec,
    destination: Path | None = None,
    *,
    weights: Sequence[float] | None = None,
    filter_name: str | None = None,
    assume_surface_brightness: bool = False,
    sky_masks: Mapping[int, SkyMask] | None = None,
    wcs_sidecars: Mapping[int, Path] | None = None,
    refinement: RefinementSpec | None = None,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    filter_overrides: Mapping[int, str] | None = None,
    photo_inputs: PhotoInputs | None = None,
    intent: SkyRenderIntent = "scientific",
    cameras: Mapping[int, CameraGeometry] | None = None,
    tonal: TonalSettings | None = None,
    enhanced: Mapping[int, EnhancedRaster] | None = None,
    raw_white_balance: RawWhiteBalance | None = None,
) -> SkyPreflight:
    """Check scientific sky metadata and refinement eligibility without preparing tiles."""
    with _open_sky_mosaic(
        paths,
        spec,
        destination,
        weights=weights,
        filter_name=filter_name,
        assume_surface_brightness=assume_surface_brightness,
        sky_masks=sky_masks,
        wcs_sidecars=wcs_sidecars,
        refinement=refinement if intent == "photo" else None,
        context=context,
        filter_overrides=filter_overrides,
        photo_inputs=photo_inputs,
        intent=intent,
        cameras=cameras,
        enhanced=enhanced,
        raw_white_balance=raw_white_balance,
        read_pixels=False,
    ) as sky:
        # Check that the calibrated metadata can be represented in the export header.
        output_wcs = spec.output_wcs()
        if intent == "scientific":
            _export_header(
                output_wcs, sky.panels, filter_name, assume_surface_brightness,
                filter_overrides or {}, paths,
            )
            if refinement is not None:
                validate_refinement_inputs([panel.source for panel in sky.panels])
        context.check_cancelled()
        return SkyPreflight(len(sky.panels), sky.crop.width, sky.crop.height, sky.channels)


def _resized_shift(correction: PanelCorrection, percent: int) -> PanelCorrection:
    """``correction`` with its shift in the output pixels of the resized grid."""
    x, y = correction.shift
    return replace(correction, shift=(x * percent / 100, y * percent / 100))


@contextmanager
def _prepare_mosaic(
    paths: Sequence[Path],
    spec: RenderSpec,
    destination: Path | None,
    *,
    weights: Sequence[float] | None,
    filter_name: str | None,
    assume_surface_brightness: bool,
    sky_masks: Mapping[int, SkyMask] | None,
    wcs_sidecars: Mapping[int, Path] | None,
    refinement: RefinementSpec | None,
    context: JobContext,
    filter_overrides: Mapping[int, str] | None = None,
    auto_frame: bool = False,
    intent: SkyRenderIntent = "scientific",
    frame_locks: frozenset[FrameLock] = frozenset(),
    inspect_crop: bool = False,
    photo_inputs: PhotoInputs | None = None,
    cameras: Mapping[int, CameraGeometry] | None = None,
    tonal: TonalSettings | None = None,
    ground_masks: Mapping[int, SourceMask] | None = None,
    fixed_grid: bool = False,
    gap_band_px: int = 0,
    refine_edges: bool = False,
    ground_views: bool = False,
    enhanced: Mapping[int, EnhancedRaster] | None = None,
    raw_white_balance: RawWhiteBalance | None = None,
    encoding: PhotoEncoding | None = None,
    size_percent: int = 100,
    halpha: "HalphaInputs | None" = None,
) -> Iterator[_PreparedMosaic]:
    """Open and prepare the panels; ``encoding`` refuses a photo too large for its file.

    ``size_percent`` reduces the grid after Auto Frame has fitted it. The panels are matched
    on the full grid, so a smaller picture has the same corrections.
    """
    photo = intent == "photo"
    filter_overrides = filter_overrides if filter_overrides is not None else {}
    sky_masks = sky_masks if sky_masks is not None else {}
    with _open_sky_mosaic(
        paths,
        spec,
        destination,
        weights=weights,
        filter_name=filter_name,
        assume_surface_brightness=assume_surface_brightness,
        sky_masks=sky_masks,
        wcs_sidecars=wcs_sidecars,
        refinement=refinement,
        context=context,
        filter_overrides=filter_overrides,
        auto_frame=auto_frame,
        intent=intent,
        photo_inputs=photo_inputs,
        cameras=cameras,
        ground_masks=ground_masks,
        gap_band_px=gap_band_px,
        refine_edges=refine_edges,
        ground_views=ground_views,
        enhanced=enhanced,
        raw_white_balance=raw_white_balance,
    ) as sky:
        panels = sky.panels
        # Counted before the photo decode and the decode cache wrap the gap-filled sources.
        gap_fit_fallback = sum(
            isinstance(panel.source, GapFilledSource) and panel.source.fit_fallback
            for panel in panels
        )
        crop = sky.crop
        channels = sky.channels
        photo_preparation = sky.photo_preparation
        photo_panels = sky.photo_panels
        report = None
        photo_report = None
        framing = None
        unanchored = any(not camera.anchored for camera in (cameras or {}).values())
        if unanchored and not fixed_grid:
            frame_locks = relative_frame_locks(spec, frame_locks, auto_frame=auto_frame)
            # The crop editor passes the grid of the preview, fitted in this frame.
            auto_frame = not inspect_crop
        if auto_frame or inspect_crop:
            regions = []
            for index, (path, panel) in enumerate(zip(paths, panels, strict=True)):
                context.check_cancelled()
                mask = sky_masks.get(index)
                descriptor = panel.source.descriptor
                region = (
                    mask.bounds(SKY)
                    if isinstance(mask, SourceMask)
                    else Region(0, 0, descriptor.width, descriptor.height)
                )
                if region is None:
                    raise ValueError(
                        f"{path.name} has no sky in its saved mask. Edit the sky mask."
                    )
                regions.append((path, panel.geometry, region))
            locks = FRAME_LOCKS - {"crop"} if inspect_crop else frame_locks
            framing = fit_preview_grid(spec, regions, context, locks=locks)
            if auto_frame:
                spec = framing.grid
            crop = spec.output_region()
        full, full_target = spec, spec.output_geometry()
        target = full_target
        if size_percent != 100:
            spec = spec.resized(size_percent)
            crop = spec.output_region()
            target = spec.output_geometry()
        level = field = None
        if cameras or intent == "preview":
            # The reference for typed yaw, pitch and roll; panels without sky do not count.
            sky_panels = []
            for index, (path, panel) in enumerate(zip(paths, panels, strict=True)):
                mask = sky_masks.get(index)
                descriptor = panel.source.descriptor
                bounds = (
                    mask.bounds(SKY) if isinstance(mask, SourceMask)
                    else Region(0, 0, descriptor.width, descriptor.height)
                )
                if bounds is not None:
                    sky_panels.append((path, panel.geometry, bounds))
            if cameras and sky_panels:
                level = level_pose(sky_panels, context)
            if intent == "preview":
                field = measure_field(sky_panels, context)

        if encoding is not None:
            name = encoding.format_name
            check_photo_sides(encoding, crop.width, crop.height)
            least = minimum_output_bytes(name, crop.width, crop.height, 3, photo=encoding)
            if least > photo_output_limit(spec.max_output_bytes, encoding):
                raise ValueError(f"The photo {name} exceeds the configured output byte limit.")
        # On aligned projects the joint tonal solve replaces the photo brightness fit; the
        # photo fit keeps color and exposure, which become the tonal gain priors.
        joint_tonal = tonal is not None and bool(cameras) and len(panels) > 1
        if photo_panels:
            corrections, photo_report = photo_preparation.fit(
                photo_panels, full, full_target, context,
                brightness="off" if joint_tonal else None,
            )
            panels = [
                replace(
                    panel,
                    source=item.source,
                    correction=correction,
                    plain=None
                    if panel.plain is None
                    else PhotoTileSource(panel.plain, item.color, spec.working_bytes),
                    ground=None
                    if panel.ground is None
                    else PhotoTileSource(panel.ground, item.color, spec.working_bytes),
                )
                for panel, item, correction in zip(panels, photo_panels, corrections, strict=True)
            ]
        if photo_panels and not photo:
            band, _ = _common_band(
                [panel.source for panel in panels], filter_name, filter_overrides
            )
            header = target.wcs.to_header()
            header["FILTER"] = band
        else:
            header = _export_header(
                target.wcs,
                panels,
                filter_name,
                assume_surface_brightness,
                filter_overrides,
                paths,
                photo=photo_report,
            )
        if refinement is not None:
            radius = refinement.resolve_radius(
                [panel.rms_arcsec for panel in panels], full.scale_arcsec
            )
            report = refine_panels(
                [(panel.source, panel.geometry) for panel in panels],
                full_target,
                replace(refinement, max_shift_px=radius),
                spec.working_bytes,
                context,
            )
            panels = [
                replace(panel, correction=_resized_shift(correction, size_percent))
                for panel, correction in zip(panels, report.corrections, strict=True)
            ]
            header = _export_header(
                target.wcs, panels, filter_name, assume_surface_brightness, filter_overrides, paths
            )
            if report.background is not None:
                header.add_history(
                    f"Anchored relative refinement: {report.background.model} background."
                )
            if refinement.max_shift_px is None:
                header.add_history(f"Automatic stellar match radius {radius:.6g} output pixels.")
        if unanchored:
            _remove_sky_wcs(header, target)
        elif not target.has_fits_wcs:
            _remove_sky_wcs(header, target, reason="projection")
        if photo_panels or intent == "preview":
            # Previews read linear panels through the cache too, so overview levels come from
            # the pyramid as for photos; exports keep sampling the original files.
            panels = _decoded_panels(
                panels, paths, sky.inputs, spec, context, pyramid=intent == "preview"
            )
        tonal_solution = None
        color = None
        auto_color = photo_inputs is not None and photo_inputs.settings.auto_color
        auto_color = auto_color and bool(photo_panels) and channels == 3
        if auto_color and (unanchored or not cameras):
            auto_color, color = False, StarColor(reason=NOT_ALIGNED)
        elif auto_color and not (tonal is not None and joint_tonal):
            reason = NOT_STANDARD if tonal is None else "Needs at least two aligned panels"
            auto_color, color = False, StarColor(reason=reason)
        if cameras:
            # Nightscape panels fade toward their frame edges (R5b Feather); scientific
            # WCS mosaics keep the linear weighted blend.
            panels = [
                replace(
                    panel,
                    feather=feather_width(
                        panel.source.descriptor.width, panel.source.descriptor.height
                    ),
                )
                for panel in panels
            ]
        if tonal is not None and joint_tonal:
            panels, tonal_solution, measured = _apply_tonal(
                panels, paths, sky.inputs, spec, tonal, context, auto_color=auto_color
            )
            color = measured if measured is not None else color
            if tonal_solution is not None:
                names = [path.name for path in paths]
                for line in solution_lines(tonal_solution, names)[:2]:
                    header.add_history(line)
        size = crop.width, crop.height
        footprint_bytes = 0
        if _footprint_reservation(len(panels), spec.working_bytes):
            panel_footprint = {"TAN": tan_footprint, "ZEA": zea_footprint}.get(
                spec.projection, wide_footprint
            )
            for index, panel in enumerate(panels):
                context.check_cancelled()
                descriptor = panel.source.descriptor
                shift = panel.correction.shift if panel.correction else (0.0, 0.0)
                footprint = panel_footprint(
                    panel.geometry, target, (descriptor.width, descriptor.height), size, shift
                )
                if footprint is not None:
                    footprint_bytes += _FOOTPRINT_BYTES_PER_PANEL
                    panels[index] = replace(panel, footprint=footprint)
        mosaic = _PreparedMosaic(
            target, panels, channels, header, size, spec, report, footprint_bytes, bool(photo_panels),
            framing.suggested_crop if framing is not None else None,
            framing.suggested_rotation if framing is not None else None,
            photo_preparation.profile_bytes, photo_report, preview=intent == "preview",
            tonal=tonal_solution, level=level, field=field, gap_band_px=gap_band_px,
            gap_fit_fallback=gap_fit_fallback, star_color=color,
        )
        if halpha is not None:
            from astromosaic.pipeline.halpha import attach_halpha

            mosaic = attach_halpha(mosaic, paths, halpha, sky.inputs, context)
        yield mosaic


def render_mosaic(
    paths: Sequence[Path],
    destination: Path,
    spec: RenderSpec,
    *,
    weights: Sequence[float] | None = None,
    filter_name: str | None = None,
    assume_surface_brightness: bool = False,
    sky_masks: Mapping[int, SkyMask] | None = None,
    wcs_sidecars: Mapping[int, Path] | None = None,
    refinement: RefinementSpec | None = None,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    filter_overrides: Mapping[int, str] | None = None,
    photo: PhotoExport | None = None,
    photo_inputs: PhotoInputs | None = None,
    cameras: Mapping[int, CameraGeometry] | None = None,
    tonal: TonalSettings | None = None,
    enhanced: Mapping[int, EnhancedRaster] | None = None,
    raw_white_balance: RawWhiteBalance | None = None,
    halpha: "HalphaInputs | None" = None,
) -> MosaicResult:
    """Reproject original samples and publish the finished mosaic on success."""
    with _prepare_mosaic(
        paths,
        spec,
        destination,
        weights=weights,
        filter_name=filter_name,
        assume_surface_brightness=assume_surface_brightness,
        sky_masks=sky_masks,
        wcs_sidecars=wcs_sidecars,
        refinement=refinement,
        context=context,
        filter_overrides=filter_overrides,
        auto_frame=photo.auto_frame if photo is not None else False,
        intent="photo" if photo is not None else "scientific",
        frame_locks=photo.frame_locks if photo is not None else frozenset(),
        encoding=photo.options.resolve(photo_format(destination)) if photo is not None else None,
        size_percent=photo.options.size_percent if photo is not None else 100,
        photo_inputs=photo_inputs,
        cameras=cameras,
        tonal=tonal,
        enhanced=enhanced,
        raw_white_balance=raw_white_balance,
        halpha=halpha,
    ) as mosaic:
        raster = mosaic.raster()
        if photo is not None:
            photo = _resolve_photo(raster, photo, context)
            if photo.options.smooth:
                from astromosaic.pipeline.downsizing import averaged, plan_averaging

                (mosaic,), samples = plan_averaging((mosaic,))
                raster = averaged(replace(raster, render_tile=mosaic.try_tile), samples)
        return _write_raster(raster, destination, context, photo=photo)


def _resolve_photo(raster: _RasterPlan, photo: PhotoExport, context: JobContext) -> PhotoExport:
    tone = photo.tone
    header = raster.header
    measured = tone is not None and (tone.levels is not None or tone.shadow_level is not None)
    if raster.color_gains is not None and not measured:
        # Levels from a preview belong to the gains of that preview, which come with them.
        tone = replace(tone or PhotoTone(None), gains=raster.color_gains)
    if tone is not None and tone.gains is not None:
        for name, gain in zip(("PHOTOGR", "PHOTOGG", "PHOTOGB"), tone.gains, strict=True):
            header[name] = (gain, "Auto color gain, not in linear pixels")
    if tone is not None and raster.channels != 3:
        tone = replace(tone, color=NEUTRAL_COLOR)
    report = raster.halpha_report
    if report is not None and report.tone is not None:
        tone = replace(tone or PhotoTone(None), halpha=report.tone)
        header["HASTREN"] = (report.tone.strength, "H-alpha strength in percent")
        header["HATHRESH"] = (report.tone.threshold, "H-alpha noise threshold, sigma")
        header["HAPANELS"] = (",".join(map(str, report.panels)), "H-alpha panels")
    if tone is not None and not tone.color.is_neutral:
        header["PHOTOTMP"] = (tone.color.temperature, "photo temperature, -100 to 100")
        header["PHOTOTNT"] = (tone.color.tint, "photo tint, -100 to 100")
    if tone is None:
        header["PHOTOTON"] = "preserve"
        return photo
    stretched = tone.midtones is not None
    neutral = tone.neutral_shadows and raster.channels == 3
    if (stretched and tone.levels is None) or (neutral and tone.shadow_level is None):
        quiet = replace(context, on_progress=None)
        preview = _preview_raster(raster, quiet, None).tile
        if not preview.valid.any():
            raise ValueError(
                "The preview grid has no covered samples for the photo tone. "
                "Adjust the sky grid or use Preserve Tone."
            )
        samples = preview.pixels[preview.valid].astype(np.float64)
        tone = replace(
            tone,
            levels=preview_levels(samples) if tone.levels is None else tone.levels,
            shadow_level=tone.shadow_level or (shadow_level(samples) if neutral else None),
        )
    if stretched:
        assert tone.levels is not None
        header["PHOTOTON"] = "preview"
        header["PHOTOBLK"], header["PHOTOWHT"] = tone.levels
        header["PHOTOMID"] = tone.midtones
    else:
        header["PHOTOTON"] = "preserve"
    if neutral and tone.shadow_level is not None:
        header["PHOTOSHD"] = (tone.shadow_level, "level of the neutral shadows")
    return replace(photo, tone=tone)


class _GapRuns:
    """The gap fill pixels (contribution bit 4) of a layered raster and their tallest run.

    A run is a contiguous stretch of fill pixels in one raster column. Each column keeps
    its open run, which continues into the next tile only when that tile starts on the
    row below; ``_RasterPlan.tiles`` yields each column's tiles from top to bottom.
    """

    def __init__(self, bounds: Region) -> None:
        self._x = bounds.x
        self._run = np.zeros(bounds.width, dtype=np.int64)  # open run per column
        self._end = np.full(bounds.width, -1, dtype=np.int64)  # the row below the open run
        self.filled = 0
        self.tallest = 0

    def add(self, region: Region, contributions: NDArray[np.uint8]) -> None:
        columns = slice(region.x - self._x, region.x - self._x + region.width)
        gap = (contributions & GAP_FILL_CODE) != 0
        active = gap.any(axis=0)
        run = np.zeros(region.width, dtype=np.int64)
        if active.any():
            self.filled += int(np.count_nonzero(gap))
            carried = self._end[columns] == region.y
            current = np.where(carried, self._run[columns], 0)[active]
            tallest = np.zeros_like(current)
            for row in gap[:, active]:
                current = np.where(row, current + 1, 0)
                np.maximum(tallest, current, out=tallest)
            self.tallest = max(self.tallest, int(tallest.max()))
            run[active] = current
        self._run[columns] = run
        self._end[columns] = region.y + region.height


class _TileSupply(Protocol):
    """Another source for the tiles of a raster (``scene_render.SceneTiles``)."""

    backend: str

    def tiles(
        self, width: int, height: int, budget: _WorkingBudget, context: JobContext,
        *, profile: _ProfileTotals,
    ) -> Iterator[_RenderedTile]: ...


def _open_writer(
    mosaic: _RasterPlan,
    destination: Path,
    encoding: PhotoEncoding | None,
    layers: bool,
    check: Callable[[], None],
) -> AbstractContextManager[RasterMosaicWriter | FitsPhotoWriter]:
    """The writer of the format that the suffix and ``encoding`` select."""
    width, height = mosaic.size
    max_bytes = mosaic.spec.max_output_bytes
    if encoding is not None:
        halpha = mosaic.halpha_report is not None and bool(mosaic.halpha_report.panels)
        max_bytes = photo_output_limit(max_bytes, encoding, layers=layers, halpha=halpha)
    if encoding is not None and encoding.format_name in ("PNG", "JPEG"):
        from astromosaic.io.picture_export import open_picture

        return open_picture(destination, width, height, encoding, max_bytes, publish_check=check)
    if encoding is not None and encoding.format_name == "FITS":
        return open_fits_photo(
            destination, width, height, _photo_header(mosaic.header, encoding), max_bytes,
            encoding, layers=layers, halpha=halpha, publish_check=check,
        )
    format_name = "TIFF" if encoding is not None else scientific_format(destination)
    if format_name == "TIFF":
        from astromosaic.io.tiff_export import open_tiff_mosaic

        header = mosaic.header if encoding is None else _photo_header(mosaic.header, encoding)
        return open_tiff_mosaic(
            destination, width, height, mosaic.channels, header, max_bytes,
            layers=layers, photo=encoding, publish_check=check,
        )
    if format_name == "FITS":
        return open_fits_mosaic(
            destination, width, height, mosaic.header, max_bytes,
            channels=mosaic.channels, layers=layers, publish_check=check,
        )
    from astromosaic.io.xisf_export import open_xisf_mosaic

    return open_xisf_mosaic(
        destination, width, height, mosaic.channels, mosaic.header, max_bytes,
        layers=layers, publish_check=check,
    )


def _photo_header(header: fits.Header, encoding: PhotoEncoding) -> fits.Header:
    """``header`` with the samples of the file in place of the default photo TIFF's."""
    if encoding == PhotoEncoding("TIFF", 16, True):
        return header
    samples = {8: "UInt8", 16: "UInt16", 32: "float32"}[encoding.bit_depth]
    changed = header.copy()
    if encoding.format_name == "FITS":
        changed["AMINTENT"] = ("PHOTO", "Linear sRGB photo export")
        line = f"Linear RGB {samples} before the photo tone; DISPLAY holds sRGB2014 UInt16."
    elif encoding.alpha:
        line = _DEFAULT_PHOTO_HISTORY.replace("UInt16", samples)
    else:
        line = f"Encoded sRGB2014 RGB {samples} with a binary coverage raster."
    lines = [str(old) for old in changed.get("HISTORY", ())]
    changed.remove("HISTORY", ignore_missing=True, remove_all=True)
    for old in lines:
        changed.add_history(line if old == _DEFAULT_PHOTO_HISTORY else old)
    return changed


@contextmanager
def _closed_after(tiles: Iterator[_RenderedTile]) -> Iterator[Iterator[_RenderedTile]]:
    """Close ``tiles`` at the end, so that its threads and processes stop before an error leaves."""
    try:
        yield tiles
    finally:
        close = getattr(tiles, "close", None)
        if close is not None:
            close()


def _write_raster(
    mosaic: _RasterPlan,
    destination: Path,
    context: JobContext,
    *,
    photo: PhotoExport | None = None,
    supply: _TileSupply | None = None,
) -> MosaicResult:
    """Write every tile of ``mosaic``; ``supply`` delivers them in the renderer's place."""
    width, height = mosaic.size
    total = width * height
    layers = mosaic.seam_width is not None
    budget = _WorkingBudget(mosaic.spec.working_bytes)
    covered = completed = tiles = rejected = common = 0
    counts_gaps = mosaic.layers is not None and supply is None
    gaps = _GapRuns(Region(0, 0, width, height)) if counts_gaps else None
    context.check_cancelled()
    encoding = photo.options.resolve(photo_format(destination)) if photo is not None else None
    writer_context = _open_writer(mosaic, destination, encoding, layers, context.check_cancelled)
    profile = _ProfileTotals()
    source = (
        mosaic.tiles(width, height, budget, context, export=True, profile=profile)
        if supply is None
        else supply.tiles(width, height, budget, context, profile=profile)
    )
    with (
        on_performance_cores(supply is None),
        writer_context as writer,
        _closed_after(source) as rendered_tiles,
    ):
        for rendered in rendered_tiles:
            profile.add(rendered)
            started = perf_counter()
            light = rendered.halpha
            if isinstance(writer, FitsPhotoWriter):
                writer.write_linear(
                    rendered.tile, rendered.contributions if layers else None,
                    rendered.ground_weight if layers else None,
                    light[..., 0] * light[..., 1] if light is not None else None,
                )
            if photo is not None and encoding is not None:
                depth = 16 if encoding.format_name == "FITS" else encoding.bit_depth
                encode_photo_tile(rendered.tile, photo.tone, depth, light)
            writer.write(rendered.tile, rendered.contributions if layers else None)
            profile.write_seconds += perf_counter() - started
            covered += int(np.count_nonzero(rendered.tile.valid))
            if rendered.common_coverage is not None:
                common += int(np.count_nonzero(rendered.common_coverage))
            if gaps is not None and rendered.contributions is not None:
                gaps.add(rendered.tile.region, rendered.contributions)
            completed += rendered.tile.region.width * rendered.tile.region.height
            rejected += rendered.rejected_coordinates
            tiles += 1
            del rendered
            if context.on_progress is not None:
                context.on_progress(completed, total)
        context.check_cancelled()
        if not covered:
            raise ValueError("The requested output grid has no valid input coverage.")

    return MosaicResult(
        width,
        height,
        covered,
        mosaic.panel_count,
        tiles,
        mosaic.peak_reserved_bytes(budget.peak),
        rejected,
        backend="cpu" if supply is None else supply.backend,
        refinement=mosaic.refinement,
        common_pixels=common if layers else None,
        photo=mosaic.photo,
        profile=profile.result(),
        tonal=mosaic.tonal,
        star_color=mosaic.star_color,
        samples=mosaic.samples,
        halpha=mosaic.halpha_report,
        layers=(
            replace(
                mosaic.layers,
                max_gap_px=gaps.tallest if gaps is not None else None,
                filled_px=gaps.filled if gaps is not None else None,
            )
            if mosaic.layers is not None
            else None
        ),
    )


def _bounded_size(size: tuple[int, int], edge: int) -> tuple[int, int]:
    width, height = size
    longest = max(width, height, edge)
    return max(1, width * edge // longest), max(1, height * edge // longest)


def _preview_frame(
    mosaic: _RasterPlan, size: tuple[int, int], context: JobContext, completed: int, total: int,
    *, samples: int = 1, window: Region | None = None,
) -> PreviewFrame:
    width, height = size
    has_layers = mosaic.seam_width is not None
    has_light = mosaic.halpha_report is not None and mosaic.halpha_report.tone is not None
    frame_bytes = width * height * (
        4 * mosaic.channels + 1 + int(has_layers) + int(samples > 1) + 8 * int(has_light)
    )
    budget = _WorkingBudget(mosaic.spec.working_bytes - frame_bytes)
    if budget.limit < _TILE_FIXED_BYTES:
        raise ValueError("The working byte budget cannot fit the preview and its render tiles.")
    context.check_cancelled()
    shape = (height, width)
    pixel_shape = shape if mosaic.channels == 1 else (*shape, mosaic.channels)
    pixels = np.zeros(pixel_shape, np.float32) if samples > 1 else np.empty(pixel_shape, np.float32)
    counts = np.zeros(shape, np.uint8) if samples > 1 else None
    valid = np.empty(shape, np.bool_)
    common = np.zeros(shape, np.bool_) if has_layers else None
    light = np.zeros((*shape, 2), np.float32) if has_light else None
    origin = window or Region(0, 0, width, height)
    profile = _ProfileTotals()
    # Gap statistics count raster samples; the report converts them to output pixels.
    sampled = window or Region(0, 0, width * samples, height * samples)
    gaps = _GapRuns(sampled) if mosaic.layers is not None else None
    for rendered in mosaic.tiles(
        width * samples, height * samples, budget, context, window=window, profile=profile
    ):
        profile.add(rendered)
        if gaps is not None and rendered.contributions is not None:
            gaps.add(rendered.tile.region, rendered.contributions)
        tile = rendered.tile
        region = tile.region
        if counts is None:
            where = Region(region.x - origin.x, region.y - origin.y, region.width, region.height)
            pixels[where.slices] = tile.pixels
            valid[where.slices] = tile.valid
            if common is not None and rendered.common_coverage is not None:
                common[where.slices] = rendered.common_coverage
            if light is not None and rendered.halpha is not None:
                light[where.slices] = rendered.halpha
        else:
            y, x = np.nonzero(tile.valid)
            bins = ((y + region.y) // samples, (x + region.x) // samples)
            np.add.at(counts, bins, 1)
            np.add.at(pixels, bins, tile.pixels[y, x])
            if common is not None and rendered.common_coverage is not None:
                np.logical_or.at(common, bins, rendered.common_coverage[y, x])
            if light is not None and rendered.halpha is not None:
                found = rendered.halpha[y, x]
                found[:, 0] *= found[:, 1]
                np.add.at(light, bins, found)
            del y, x, bins
        completed += tile.region.width * tile.region.height
        del rendered, tile
        if context.on_progress is not None:
            context.on_progress(completed, total)
    context.check_cancelled()
    if counts is not None:
        np.greater(counts, 0, out=valid)
        divisor = counts if mosaic.channels == 1 else counts[..., None]
        where_valid = valid if mosaic.channels == 1 else valid[..., None]
        np.divide(pixels, divisor, out=pixels, where=where_valid)
        pixels[~valid] = np.nan
        if light is not None:  # the mean light by weight, and the mean weight
            np.divide(light[..., 0], light[..., 1], out=light[..., 0], where=light[..., 1] > 0)
            np.divide(light[..., 1], counts, out=light[..., 1], where=valid)
    if light is not None:
        light.setflags(write=False)
    if mosaic.color_gains is not None:
        apply_gains(pixels, mosaic.color_gains)
    pixels.setflags(write=False)
    valid.setflags(write=False)
    if common is not None:
        common.setflags(write=False)
    layers = mosaic.layers
    if layers is not None and gaps is not None:
        # A window renders output pixels; the whole grid renders scaled raster samples.
        sx = 1.0 if window is not None else mosaic.size[0] / sampled.width
        sy = 1.0 if window is not None else mosaic.size[1] / sampled.height
        layers = replace(
            layers, max_gap_px=round(gaps.tallest * sy), filled_px=round(gaps.filled * sx * sy)
        )
    return PreviewFrame(
        Tile(origin, pixels, valid),
        mosaic.size,
        mosaic.output_wcs.deepcopy() if mosaic.output_wcs is not None else None,
        mosaic.peak_reserved_bytes(frame_bytes + budget.peak),
        common,
        mosaic.seam_width,
        photo=mosaic.photo,
        profile=profile.result(),
        tonal=mosaic.tonal,
        layers=layers,
        star_color=mosaic.star_color,
        halpha=light,
        halpha_report=mosaic.halpha_report,
    )


def _preview_raster(
    mosaic: _RasterPlan,
    context: JobContext,
    on_proxy: Callable[[PreviewFrame], None] | None,
    *,
    fitted_grid: RenderSpec | None = None,
    visual_only: bool = False,
    adaptive_edge: int | None = None,
    resolution_scale: int = 100,
    make_scene: Callable[[], GpuScene | None] | None = None,
) -> PreviewFrame:
    if not 1 <= resolution_scale <= 100:
        raise ValueError("The preview resolution scale must be between 1 and 100 percent.")
    reference = _bounded_size(mosaic.size, _PREVIEW_EDGE)
    size, samples = (
        (reference, 1) if adaptive_edge is None
        else _overview_sampling(mosaic.size, adaptive_edge, mosaic.spec.working_bytes)
    )
    proxy_edge = _PROXY_EDGE
    if resolution_scale != 100:
        edge = max(1, round(max(size) * resolution_scale / 100))
        size = _bounded_size(mosaic.size, edge)
        proxy_edge = min(proxy_edge, max(1, edge // 2))
        if size != mosaic.size and adaptive_edge is not None:
            samples = max(2, samples)
    coarse = _bounded_size(mosaic.size, proxy_edge)
    separate_reference = size != reference or samples != 1
    completed = coarse[0] * coarse[1] if on_proxy is not None and coarse != size else 0
    total = completed + size[0] * size[1] * samples**2
    if separate_reference:
        total += reference[0] * reference[1]
    proxy = None
    if on_proxy is not None and completed:
        proxy = _preview_frame(mosaic, coarse, context, 0, total)
        if proxy.tile.valid.any():
            proxy = replace(proxy, fitted_grid=fitted_grid, visual_only=visual_only)
            on_proxy(proxy)
        else:
            proxy = None
    # The scene's node grids take longer than the coarse proxy on large or distorted
    # fields, so the proxy shows first and is sent again with the scene once it is ready.
    scene = make_scene() if make_scene is not None else None
    if on_proxy is not None and proxy is not None and scene is not None:
        on_proxy(replace(proxy, gpu_scene=scene))
    del proxy
    levels = shadows = None
    if separate_reference:
        baseline = _preview_frame(mosaic, reference, context, completed, total)
        tile = baseline.tile
        if tile.valid.any():
            covered = tile.pixels[tile.valid].astype(np.float64)
            levels, shadows = preview_levels(covered), shadow_level(covered)
            del covered
            if on_proxy is not None and reference != coarse and (
                resolution_scale == 100 or max(reference) <= max(size)
            ):
                on_proxy(replace(
                    baseline, fitted_grid=fitted_grid, visual_only=visual_only, tone_levels=levels,
                    shadow_level=shadows, gpu_scene=scene,
                ))
        del baseline, tile
        completed += reference[0] * reference[1]
    return replace(
        _preview_frame(mosaic, size, context, completed, total, samples=samples),
        fitted_grid=fitted_grid,
        visual_only=visual_only,
        tone_levels=levels,
        shadow_level=shadows,
        gpu_scene=scene,
    )


def _overview_sampling(
    size: tuple[int, int], edge: int, working_bytes: int
) -> tuple[tuple[int, int], int]:
    edge = max(_PREVIEW_EDGE, min(edge, MAX_OVERVIEW_EDGE))
    width, height = _bounded_size(size, edge)
    if width * height <= _OVERVIEW_SAMPLES and (width, height) == size:
        return (width, height), 1
    # Reserve at most a quarter of the job's bytes for the overview raster.
    sample_budget = min(4 * _OVERVIEW_SAMPLES, max(_OVERVIEW_SAMPLES, 2 * edge**2))
    capacity = max(1, min(sample_budget // 4, working_bytes // 60))
    if width * height > capacity:
        edge = max(1, int(max(width, height) * (capacity / (width * height)) ** 0.5))
        width, height = _bounded_size(size, edge)
    factor = min(4, isqrt(sample_budget // (width * height)))
    factor = min(factor, max(2, round(max(size[0] / width, size[1] / height))))
    return (width, height), factor


def _preview_detail(raster: _RasterPlan, window: Region, context: JobContext) -> PreviewFrame:
    if not Region(0, 0, *raster.size).contains(window):
        raise ValueError("The detail window must be inside the preview grid.")
    if window.width * window.height > MAX_DETAIL_PIXELS:
        raise ValueError("Zoom closer to render full-resolution detail.")
    return _preview_frame(
        raster, (window.width, window.height), context, 0, window.width * window.height,
        window=window,
    )



# Overview rasters are strongly reduced, so 16 px cells often miss the 0.02 px check and
# fall back to exact per-pixel overrides; 8 px cells pass (panaroma1: 10,672 -> 4,010 exact
# cells, scene 2.4 -> 0.4 s).
SCENE_NODE_SPACING = 8


def _scene_region(
    footprint: PixelBounds | None, scale: _Scale, raster: tuple[int, int]
) -> Region | None:
    """Raster indices that can reach a panel footprint, padded by one node cell."""
    if footprint is None:
        return Region(0, 0, *raster)
    pad = 2 * SCENE_NODE_SPACING
    left = max(0, int(np.floor((footprint.left + 0.5) / scale[0] - 0.5)) - pad)
    top = max(0, int(np.floor((footprint.top + 0.5) / scale[1] - 0.5)) - pad)
    right = min(raster[0], int(np.ceil((footprint.right + 0.5) / scale[0] - 0.5)) + pad + 1)
    bottom = min(raster[1], int(np.ceil((footprint.bottom + 0.5) / scale[1] - 0.5)) + pad + 1)
    if right <= left or bottom <= top:
        return None
    return Region(left, top, right - left, bottom - top)


def _scene_raster(size: tuple[int, int], adaptive_edge: int | None) -> tuple[int, int]:
    """Node-grid raster of a scene: the overview size the viewport asked for."""
    edge = _PREVIEW_EDGE if adaptive_edge is None else min(adaptive_edge, MAX_OVERVIEW_EDGE)
    return _bounded_size(size, max(_PREVIEW_EDGE, edge))


def _source_spacing(grid: PanelNodeGrid) -> float | None:
    """Median level-0 source pixels per raster pixel between neighboring mapped nodes."""
    nodes = grid.nodes.astype(np.float64)
    mapped = nodes[..., 0] > MISSING_LIMIT
    steps = []
    for axis in (0, 1):
        both = np.logical_and(
            np.take(mapped, np.arange(1, mapped.shape[axis]), axis=axis),
            np.take(mapped, np.arange(mapped.shape[axis] - 1), axis=axis),
        )
        delta = np.diff(nodes, axis=axis)[both]
        steps.append(np.hypot(delta[:, 0], delta[:, 1]))
    distances = np.concatenate(steps)
    if distances.size:
        return float(np.median(distances)) / grid.spacing
    # Only exact cells: sample a few neighboring raster pixels.
    region = grid.region
    rows, columns = np.mgrid[
        region.y : region.y + region.height - 1 : 16, region.x : region.x + region.width - 1 : 16
    ]
    rows, columns = rows.ravel().astype(np.int64), columns.ravel().astype(np.int64)
    x0, y0, ok0 = grid.evaluate(columns, rows)
    x1, y1, ok1 = grid.evaluate(columns + 1, rows)
    ok = ok0 & ok1
    if not ok.any():
        return None
    return float(np.median(np.hypot(x1[ok] - x0[ok], y1[ok] - y0[ok])))


def _gpu_scene(
    mosaic: _PreparedMosaic, raster: tuple[int, int], context: JobContext,
    byte_limit: int = DEFAULT_SCENE_BYTES,
    *,
    ground: _PreparedMosaic | None = None,
) -> GpuScene | None:
    """Build the GPU viewer scene for a sky preview, or None to keep the CPU display.

    Every panel needs a decode cache pyramid, so the viewer reads the level that the CPU
    preview of the same raster would read. ``ground`` is the ground layer of a Sky + Ground
    project on the same grid; its panels follow the sky panels with layer id 1.
    """
    if not mosaic.preview or mosaic.channels not in (1, 3):
        return None
    if mosaic.halpha is not None:
        return None  # the viewer does not know the H-alpha layer (ADR-0056)
    if ground is not None and (
        not ground.preview or ground.channels != mosaic.channels or ground.size != mosaic.size
    ):
        return None
    scale = (mosaic.size[0] / raster[0], mosaic.size[1] / raster[1])
    panels: list[GpuPanel] = []
    total = 0
    sets = [(0, mosaic)] if ground is None else [(0, mosaic), (1, ground)]
    members = [(layer, owner, panel) for layer, owner in sets for panel in owner.panels]
    for layer, owner, panel in members:
        context.check_cancelled()
        source = panel.source
        if not isinstance(source, CachedPanelSource) or not source.pyramid:
            return None
        region = _scene_region(panel.footprint, scale, raster)
        if region is None:
            continue
        shift = panel.correction.shift if panel.correction else (0.0, 0.0)
        grid = PanelNodeGrid.build(
            owner.target, panel.geometry, region, scale, shift=shift, spacing=SCENE_NODE_SPACING
        )
        if not (grid.cells >= 0).any():
            continue
        spacing = _source_spacing(grid)
        if spacing is None:
            continue
        # The resident level is a reduced one; close views page in native pixels on top.
        level = source.level_for(spacing) or (source.levels[0] if source.levels else None)
        if level is None:
            return None
        finer = tuple(
            GpuLevel(item.factor, item.pixels, item.valid)
            for item in source.levels
            if item.factor < level.factor
        )
        descriptor = source.descriptor
        total += level.pixels.nbytes + level.valid.nbytes + grid.nodes.nbytes
        total += grid.overrides.nbytes
        if total > byte_limit:
            return None
        panels.append(
            GpuPanel(
                np.array(level.pixels, dtype=np.float32),
                np.array(level.valid, dtype=np.bool_),
                level.factor,
                (descriptor.width, descriptor.height),
                grid,
                panel.weight,
                panel.correction,
                spacing,
                finer,
                PanelWarp(panel.geometry, shift, panel.footprint),
                feather=panel.feather,
                layer=layer,
                cache_key=source.key,
                native=panel.native.with_color(source.original) if panel.native else None,
            )
        )
    return GpuScene(raster, mosaic.size, tuple(panels), mosaic.target) if panels else None


def preview_mosaic(
    paths: Sequence[Path],
    spec: RenderSpec,
    *,
    weights: Sequence[float] | None = None,
    filter_name: str | None = None,
    assume_surface_brightness: bool = False,
    sky_masks: Mapping[int, SkyMask] | None = None,
    wcs_sidecars: Mapping[int, Path] | None = None,
    refinement: RefinementSpec | None = None,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    on_proxy: Callable[[PreviewFrame], None] | None = None,
    filter_overrides: Mapping[int, str] | None = None,
    auto_frame: bool = False,
    allow_visual: bool = False,
    frame_locks: frozenset[FrameLock] = frozenset(),
    adaptive_edge: int | None = None,
    resolution_scale: int = 100,
    window: Region | None = None,
    inspect_crop: bool = False,
    photo_inputs: PhotoInputs | None = None,
    include_outlines: bool = False,
    cameras: Mapping[int, CameraGeometry] | None = None,
    tonal: TonalSettings | None = None,
    gpu_scene: bool = False,
    enhanced: Mapping[int, EnhancedRaster] | None = None,
    raw_white_balance: RawWhiteBalance | None = None,
    halpha: "HalphaInputs | None" = None,
) -> PreviewFrame:
    """Sample the saved or fitted sky grid without opening an output file.

    ``gpu_scene`` also prepares the GPU viewer's panels on the overview raster.
    """
    with _prepare_mosaic(
        paths,
        spec,
        None,
        weights=weights,
        filter_name=filter_name,
        assume_surface_brightness=assume_surface_brightness,
        sky_masks=sky_masks,
        wcs_sidecars=wcs_sidecars,
        refinement=refinement,
        context=context,
        filter_overrides=filter_overrides,
        auto_frame=auto_frame,
        intent="preview" if allow_visual else "scientific",
        frame_locks=frame_locks,
        inspect_crop=inspect_crop,
        photo_inputs=photo_inputs,
        cameras=cameras,
        tonal=tonal,
        enhanced=enhanced,
        raw_white_balance=raw_white_balance,
        halpha=halpha,
    ) as mosaic:
        raster = mosaic.raster()
        if window is not None:
            return replace(_preview_detail(raster, window, context), visual_only=mosaic.visual_only)
        frame = _preview_raster(
            raster,
            context,
            on_proxy,
            # Unanchored projects frame themselves even without `auto_frame`.
            fitted_grid=mosaic.spec if auto_frame or mosaic.spec is not spec else None,
            visual_only=mosaic.visual_only,
            adaptive_edge=adaptive_edge,
            resolution_scale=resolution_scale,
            make_scene=(
                partial(_gpu_scene, mosaic, _scene_raster(mosaic.size, adaptive_edge), context)
                if gpu_scene
                else None
            ),
        )
        frame = replace(
            frame,
            suggested_crop=mosaic.suggested_crop,
            suggested_rotation=mosaic.suggested_rotation,
            level=mosaic.level,
            field=mosaic.field,
        )
        if not include_outlines:
            return frame

        retained_bytes = (
            frame.tile.pixels.nbytes + frame.tile.valid.nbytes
            + raster.footprint_bytes + raster.profile_bytes
        )
        budget = OutlineBudget(mosaic.spec.working_bytes - retained_bytes)
        outlines = tuple(
            budget.prepare(
                path, panel.geometry, mosaic.target,
                (panel.source.descriptor.width, panel.source.descriptor.height),
                panel.correction.shift if panel.correction else (0.0, 0.0), context,
            )
            for path, panel in zip(paths, mosaic.panels, strict=True)
        )
        return replace(
            frame,
            peak_reserved_bytes=max(frame.peak_reserved_bytes, retained_bytes + budget.peak_reserved_bytes),
            outlines=outlines,
        )

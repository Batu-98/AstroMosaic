"""Versioned project manifests and verified local file references."""

import json
import os
from base64 import b64decode, b64encode
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import ExitStack, contextmanager
from dataclasses import asdict, dataclass, field, replace
from functools import partial, wraps
from hashlib import sha256
from importlib.metadata import version
from math import isfinite
from pathlib import Path
from stat import S_ISREG
from typing import Any, Literal, NotRequired, TypedDict, cast
from uuid import uuid4

import numpy as np
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.control_points import ControlPair
from astromosaic.alignment.ground_offset import (
    GroundOffset,
    apply_offset,
    ev_gain,
    level_frame,
    pans_horizon,
)
from astromosaic.alignment.ground_placement import (
    GroundLayerPlacement,
    gap_band_px,
    place_ground_layer,
)
from astromosaic.alignment.ground_solution import GroundSolution
from astromosaic.alignment.solution import AlignmentSolution
from astromosaic.astrometry.hints import (
    PanelOptics,
    pixel_size_from_catalog,
    positive_header_number,
    read_optics,
)
from astromosaic.astrometry.solve import (
    SolveOptions,
    SolverAttempt,
    SolveStep,
    Stage,
    load_solution,
    panel_budget,
    solve_panel,
    write_solution,
)
from astromosaic.astrometry.solve_budget import SolveBudget, SolveBudgetExceeded
from astromosaic.core import PanelDescriptor, Region, SourceFingerprint
from astromosaic.core.job import JobContext
from astromosaic.core.masks import (
    FOREGROUND,
    MASK_EDGE,
    SKY,
    ForegroundSuggestion,
    ForegroundTag,
    MaskState,
    MaskStatus,
    PanelRole,
    SourceMask,
    Workflow,
    bounded_grid,
)
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.core.step_counts import step_counts
from astromosaic.geometry import read_panel_geometry
from astromosaic.geometry.camera import LensIntrinsics, PanelCamera
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.io import PanelSource, SkyMask, open_panel
from astromosaic.io.atomic import atomic_binary_file
from astromosaic.io.fits import optional_header_text
from astromosaic.io.output_format import (
    DEFAULT_PHOTO,
    PhotoEncoding,
    PhotoOptions,
    photo_format,
)
from astromosaic.io.tiff_metadata import RawOrigin
from astromosaic.photometry import PanelCorrection
from astromosaic.photometry.halpha_settings import HalphaSettings
from astromosaic.photometry.photo import NEUTRAL_COLOR, PhotoColor, PhotoTone
from astromosaic.photometry.photo_settings import (
    BrightnessMode,
    ExposureMode,
    PhotoProfile,
    PhotoSettings,
    ProfileMode,
    validate_photo_ev,
)
from astromosaic.pipeline.composition import LayerView, layered_raster
from astromosaic.pipeline.downsizing import averaged, plan_averaging
from astromosaic.pipeline.edge_refine import shared_refiners
from astromosaic.pipeline.enhancement import (
    EnhancedRaster,
    EnhancementTools,
    ProjectEnhancement,
    settings_from_json,
)
from astromosaic.pipeline.framing import DEFAULT_STRETCH_LIMIT, FRAME_LOCKS, FrameLock
from astromosaic.pipeline.gpu_scene import GpuScene
from astromosaic.pipeline.ground_tone import apply_ground_tone, fit_ground_tone
from astromosaic.pipeline.halpha import (
    NEEDS_MASK,
    NO_SKY,
    NOT_ALIGNED,
    HalphaInputs,
    HalphaReport,
)
from astromosaic.pipeline.mosaic import (
    LEGACY_TILE_SIZE,
    LEGACY_WORKING_BYTES,
    MosaicResult,
    PhotoExport,
    PhotoInputs,
    PreviewFrame,
    RenderSpec,
    _gpu_scene,
    _prepare_mosaic,
    _PreparedMosaic,
    _preview_detail,
    _preview_raster,
    _RasterPlan,
    _resolve_photo,
    _scene_raster,
    _write_raster,
    preflight_sky_mosaic,
    preview_mosaic,
    render_mosaic,
    sky_band_label,
)
from astromosaic.pipeline.mosaic import SkyPreflight as SkyPreflight
from astromosaic.pipeline.photo_preparation import SkyRenderIntent
from astromosaic.pipeline.refinement import RefinementSpec
from astromosaic.pipeline.rulers import Guide
from astromosaic.pipeline.scene_render import SceneRenderer, SceneTiles, checked_tiles
from astromosaic.pipeline.straighten import MAX_LINES, StraightenLine
from astromosaic.pipeline.tonal_fit import TonalSettings

_TAN_SCHEMA_VERSION = 4
_PROJECTION_SCHEMA_VERSION = 5
_BAND_SCHEMA_VERSION = 6
_TERRAIN_SCHEMA_VERSION = 7
_POINT_REVIEW_SCHEMA_VERSION = 8
_ADAPTIVE_SCHEMA_VERSION = 9
_PHOTO_SCHEMA_VERSION = 10
_ALIGNMENT_SCHEMA_VERSION = 11
_WIDE_PROJECTION_SCHEMA_VERSION = 12
# Output rows run top-down (north first); earlier crops counted rows from the south edge.
_TOP_DOWN_SCHEMA_VERSION = 13
# The photo record may turn off the tonal solve's vignetting and gradient terms.
_TONAL_SCHEMA_VERSION = 14
# Preview guide lines at full-grid output positions.
_GUIDES_SCHEMA_VERSION = 15
# The Sky + Ground working mode and the automatic mask states.
_WORKFLOW_SCHEMA_VERSION = 16
# The ground stitch solution of the Sky + Ground workflow.
_GROUND_SCHEMA_VERSION = 17
# The user's offset of the ground layer (S4).
_GROUND_OFFSET_SCHEMA_VERSION = 18
# Manual control points and lens group names (R6b).
_CONTROL_SCHEMA_VERSION = 19
# Anchors from star patterns on the bundled catalog (R8).
_PATTERN_ANCHOR_SCHEMA_VERSION = 20
# RC Astro panel enhancement settings and tool versions (R9).
_ENHANCEMENT_SCHEMA_VERSION = 21
# As-shot white balance for camera RAW panels.
_RAW_SCHEMA_VERSION = 22
# Auto color and the photo's temperature and tint.
_COLOR_SCHEMA_VERSION = 23
# A stretch limit of Auto Frame other than the default.
_STRETCH_SCHEMA_VERSION = 24
# A shift of the projection center and the lines of the Straighten tool.
_COMPOSITION_SCHEMA_VERSION = 25
# A panel turned to the orientation of its lens group, and H-alpha panel marks and settings.
_HALPHA_SCHEMA_VERSION = 26
_MAX_LENS_GROUP = 40

FloatArray = NDArray[np.float64]
_WORKFLOWS: tuple[Workflow, ...] = ("simple", "sky-ground")
_MASK_STATES: tuple[MaskState, ...] = ("auto", "review", "edited")
_MAX_GUIDES = 200
_MAX_MANIFEST_BYTES = 4 * 1024**2
type Layer = Literal["sky", "composition", "ground"]


def validate_lens_group(name: str | None) -> None:
    if name is None:
        return
    if (
        not isinstance(name, str)
        or not 1 <= len(name) <= _MAX_LENS_GROUP
        or not name.isprintable()
        or name.strip() != name
    ):
        raise ValueError(
            f"A lens group name has 1 to {_MAX_LENS_GROUP} printable characters "
            "without leading or trailing spaces."
        )
type _GroundInputs = tuple[tuple[int, SourceMask], ...]


@dataclass(frozen=True, slots=True)
class FileReference:
    path: Path
    fingerprint: SourceFingerprint

    @classmethod
    def capture(cls, path: Path) -> "FileReference":
        path = Path(os.path.abspath(path))
        stat = path.stat()
        if not S_ISREG(stat.st_mode):
            raise ValueError(f"Expected a regular file: {path}")
        return cls(path, SourceFingerprint(stat.st_size, stat.st_mtime_ns))

    def status(self) -> str:
        try:
            fingerprint = self.capture(self.path).fingerprint
        except FileNotFoundError:
            return "Missing"
        except (OSError, ValueError):
            return "Unavailable"
        return "Ready" if fingerprint == self.fingerprint else "Changed"

    def relink(self, path: Path) -> "FileReference":
        target = self.capture(path)
        if target.fingerprint != self.fingerprint:
            raise ValueError("The file size or modification time differs from the saved reference.")
        return target


@dataclass(frozen=True, slots=True)
class ProjectPanel:
    source: FileReference
    weight: float = 1.0
    sky_mask: FileReference | None = None
    wcs_sidecar: FileReference | None = None
    foreground_suggestion: ForegroundSuggestion | None = None
    foreground_override: ForegroundTag | None = None
    source_mask: SourceMask | None = None
    include_sky: bool = True
    optics: PanelOptics = PanelOptics()
    band_override: str | None = None
    photo_profile: PhotoProfile | None = None
    photo_ev: float = 0.0
    mask_state: MaskState | None = None  # None: no automatic state (edited or legacy)
    lens_group: str | None = None  # panels with a name link only within that name (R6b)
    enhance: bool = True  # False: left out of the project's RC Astro enhancement (R9)
    halpha: bool = False  # light through an H-alpha filter, kept out of the color picture

    def __post_init__(self) -> None:
        validate_lens_group(self.lens_group)
        if not isinstance(self.halpha, bool):
            raise ValueError("Invalid H-alpha panel mark.")
        if self.halpha and not self.include_sky:
            raise ValueError("An H-alpha panel must be included in the sky layer.")
        if self.mask_state is not None and self.mask_state not in _MASK_STATES:
            raise ValueError("Unknown sky mask state.")
        if self.sky_mask is not None and self.source_mask is not None:
            raise ValueError("Choose either an attached FITS mask or an edited sky mask.")
        validate_photo_ev(self.photo_ev)
        label = self.band_override
        if label is not None and (
            not isinstance(label, str)
            or not label.isascii()
            or not label.isprintable()
            or label.strip() != label
        ):
            raise ValueError("Supply a nonempty band override using printable FITS characters.")

    def sky_band(self, embedded: str | None, fallback: str | None) -> str:
        return sky_band_label(self.band_override or embedded, fallback)

    @property
    def foreground_tag(self) -> ForegroundSuggestion | None:
        if self.foreground_override is not None:
            return self.foreground_override
        return "mixed" if self.source_mask is not None else self.foreground_suggestion

    @property
    def role(self) -> PanelRole:
        """The panel's part in the Sky + Ground workflow, derived from the sky flag and tag."""
        if self.halpha:
            return "sky"
        if not self.include_sky:
            return "ground"
        return "sky" if self.foreground_tag in (None, "sky-only") else "sky-ground"

    def with_halpha(self, marked: bool) -> "ProjectPanel":
        if not isinstance(marked, bool):
            raise ValueError("Invalid H-alpha panel mark.")
        if marked:
            return replace(self, halpha=True, include_sky=True)
        return replace(self, halpha=False)

    def with_sky(self, included: bool) -> "ProjectPanel":
        """The panel in or out of the sky; out of it, it cannot hold H-alpha."""
        return replace(self, include_sky=included, halpha=self.halpha and included)

    @property
    def role_manual(self) -> bool:
        return self.foreground_override is not None or not self.include_sky

    def with_role(self, role: PanelRole) -> "ProjectPanel":
        if role == "sky":
            panel = replace(self, include_sky=True, foreground_override="sky-only")
            if self.mask_state in ("auto", "review"):
                # A Sky panel joins the sky whole; only a mask the user made stays.
                panel = replace(panel, source_mask=None, mask_state=None)
            return panel
        if role == "sky-ground":
            return replace(self, include_sky=True, foreground_override="mixed", halpha=False)
        if role == "ground":
            return replace(self, include_sky=False, foreground_override="mixed", halpha=False)
        raise ValueError(f"Unknown panel role: {role}")

    def with_automatic_role(self) -> "ProjectPanel":
        """Let ground detection choose the role again; masks the panel has stay."""
        return replace(self, include_sky=True, foreground_override=None)

    @property
    def mask_status(self) -> MaskStatus | None:
        """The mask state the panel list shows; None when the role needs no mask."""
        if self.role == "sky":
            return None
        if self.source_mask is None and self.sky_mask is None:
            return "missing"
        if self.sky_mask is not None or self.mask_state is None:
            return "edited"
        return self.mask_state

    def sky_input(self) -> SkyMask | None:
        if self.source_mask is not None:
            return self.source_mask
        if self.sky_mask is not None:
            return self.sky_mask.path
        if self.halpha:
            return None
        if self.foreground_tag in ("mixed", "uncertain"):
            raise ValueError(
                f"{self.source.path.name}: Apply a sky mask or mark the panel Sky only."
            )
        return None

    def files_ready(self) -> bool:
        """Whether the image and its attached mask are still the files the project names."""
        files = (self.source, self.sky_mask)
        return all(file is None or file.status() == "Ready" for file in files)

    def references(self) -> tuple[tuple[str, FileReference], ...]:
        references = [("Source", self.source)]
        if self.wcs_sidecar is not None:
            references.append(("WCS sidecar", self.wcs_sidecar))
        if self.sky_mask is not None:
            references.append(("Sky mask", self.sky_mask))
        return tuple(references)


@dataclass(frozen=True, slots=True)
class MosaicProject:
    panels: tuple[ProjectPanel, ...] = ()
    render: RenderSpec = RenderSpec((0.0, 0.0), (1024, 1024), 2.0)
    filter_name: str | None = None
    assume_surface_brightness: bool = False
    refinement: RefinementSpec | None = None
    auto_frame_preview: bool = False
    frame_locks: frozenset[FrameLock] = frozenset()
    photo_settings: PhotoSettings = PhotoSettings()
    # Applied to the finished photo: it changes neither the panels nor their matching.
    photo_color: PhotoColor = NEUTRAL_COLOR
    alignment: AlignmentSolution | None = None
    guides: tuple[Guide, ...] = ()
    # Marked along features that are vertical or level in the scene, in panel pixels.
    straighten_lines: tuple[StraightenLine, ...] = ()
    workflow: Workflow = "simple"
    ground_solution: GroundSolution | None = None
    ground_offset: GroundOffset = GroundOffset()
    control_pairs: tuple[ControlPair, ...] = ()
    enhancement: ProjectEnhancement = ProjectEnhancement()
    halpha: HalphaSettings = HalphaSettings()
    load_notes: tuple[str, ...] = field(default=(), compare=False)

    def validate(self) -> None:
        if self.workflow not in _WORKFLOWS:
            raise ValueError("Unknown working mode.")
        spec = self.render
        spec.output_region()
        spec.output_geometry()
        if not self.frame_locks <= FRAME_LOCKS:
            raise ValueError("Unknown automatic framing lock.")
        if len(self.guides) > _MAX_GUIDES:
            raise ValueError(f"A project keeps at most {_MAX_GUIDES} guides.")
        if len(self.straighten_lines) > MAX_LINES:
            raise ValueError(f"A project keeps at most {MAX_LINES} straighten lines.")
        for line in self.straighten_lines:
            line.validate(len(self.panels))
        if any(not isfinite(panel.weight) or panel.weight <= 0 for panel in self.panels):
            raise ValueError("Panel weights must be positive and finite.")
        for pair in self.control_pairs:
            pair.validate(len(self.panels))
        if len({pair.key for pair in self.control_pairs}) != len(self.control_pairs):
            raise ValueError("A panel pair has more than one control point set per layer.")

    def foreground_inputs(self) -> _GroundInputs:
        return tuple(
            (i, panel.source_mask)
            for i, panel in enumerate(self.panels)
            if not panel.halpha
            and panel.source_mask is not None
            and panel.foreground_tag != "sky-only"
            and FOREGROUND in panel.source_mask.labels
        )

    def alignment_sources_key(self) -> str:
        """Bind an alignment solution to the ordered panel sources it was computed from.

        The file name is part of the key, so swapping two panels of equal size and
        timestamp still makes the solution stale. The folder is not, so moving the
        project with its images keeps the solution.
        """
        digest = sha256(b"astromosaic-alignment-sources-v2\n")
        enhancement = self.enhancement
        token = enhancement.alignment_token() if enhancement.enabled else None
        for index, panel in enumerate(self.panels):
            fp = panel.source.fingerprint
            name = json.dumps(panel.source.path.name)
            digest.update(f"{index}:{name}:{fp.size_bytes}:{fp.modified_ns}\n".encode())
            if token is not None and panel.enhance:
                # Only enhanced panels add a line, so projects without enhancement keep
                # their saved alignments (R9).
                digest.update(f"{index}:rc-astro:{token}\n".encode())
        return digest.hexdigest()

    def current_alignment(self) -> AlignmentSolution | None:
        """The saved alignment while its panel sources and order are unchanged."""
        solution = self.alignment
        if (
            solution is not None
            and len(solution.panels) == len(self.panels)
            and solution.sources_key == self.alignment_sources_key()
        ):
            return solution
        return None

    def ground_sources_key(self) -> str:
        """Bind a ground solution to the panel sources, roles and masks it was computed from.

        Panels of the sky role contribute only their role. Other panels add their
        mask raster (or the name and size of an attached FITS mask), so editing a
        mask or changing a role makes the solution stale.
        """
        digest = sha256(b"astromosaic-ground-sources-v1\n")
        digest.update(self.alignment_sources_key().encode())
        for index, panel in enumerate(self.panels):
            digest.update(f"\n{index}:{panel.role}".encode())
            if panel.role == "sky":
                continue
            mask = panel.source_mask
            if mask is not None:
                width, height = mask.source_size
                digest.update(f":mask:{width}x{height}:".encode())
                digest.update(mask.labels)
            sky_mask = panel.sky_mask
            if sky_mask is not None:
                name = json.dumps(sky_mask.path.name)
                digest.update(f":fits:{name}:{sky_mask.fingerprint.size_bytes}".encode())
        return digest.hexdigest()

    def current_ground_solution(self) -> GroundSolution | None:
        """The saved ground solution while its sources, roles, masks and sky alignment are unchanged."""
        solution = self.ground_solution
        if solution is None or len(solution.panels) != len(self.panels):
            return None
        if solution.alignment_key is not None and (
            self.alignment is None or self.alignment.geometry_key() != solution.alignment_key
        ):
            return None
        return solution if solution.sources_key == self.ground_sources_key() else None

    def sky_indices(self) -> tuple[int, ...]:
        return tuple(
            i
            for i, panel in enumerate(self.panels)
            if panel.include_sky and (panel.source_mask is None or SKY in panel.source_mask.labels)
        )

    def color_indices(self) -> tuple[int, ...]:
        """The sky panels that make the color picture; Align also uses the H-alpha panels."""
        return tuple(i for i in self.sky_indices() if not self.panels[i].halpha)

    def halpha_indices(self) -> tuple[int, ...]:
        return tuple(i for i in self.sky_indices() if self.panels[i].halpha)

    def relink_panel(self, index: int, path: Path) -> "MosaicProject":
        panel = self.panels[index]
        updated = replace(panel, source=panel.source.relink(path))
        return replace(self, panels=self.panels[:index] + (updated,) + self.panels[index + 1 :])


class _PanelInputs(TypedDict):
    paths: list[Path]
    weights: list[float]
    filter_name: str | None
    assume_surface_brightness: bool
    sky_masks: dict[int, SkyMask]
    wcs_sidecars: dict[int, Path]
    filter_overrides: dict[int, str]
    refinement: RefinementSpec | None
    photo_inputs: NotRequired[PhotoInputs]
    cameras: NotRequired[dict[int, CameraGeometry]]
    tonal: NotRequired[TonalSettings]
    enhanced: NotRequired[dict[int, EnhancedRaster]]  # by input (local) index (R9)
    raw_white_balance: RawWhiteBalance | None


class _GroundPanelInputs(_PanelInputs):
    ground_masks: dict[int, SourceMask]


def _check_reference(role: str, reference: FileReference, context: JobContext) -> None:
    context.check_cancelled()
    status = reference.status()
    if status != "Ready":
        raise ValueError(f"{role} file is {status.lower()}: {reference.path.name}")


@contextmanager
def open_project_sky_panel(
    panel: ProjectPanel,
    max_working_bytes: int,
    context: JobContext,
    enhancement: EnhancedRaster | None = None,
) -> Iterator[PanelSource]:
    """Use the saved sky selection when solving one project panel.

    ``enhancement`` serves the panel's RC Astro entry (Align); plate solving and inspection
    read the plain file.
    """
    _check_reference("Source", panel.source, context)
    if panel.sky_mask is not None:
        _check_reference("Sky mask", panel.sky_mask, context)
    with open_panel(
        panel.source.path,
        max_tile_bytes=max_working_bytes,
        sky_mask=panel.sky_input(),
        enhancement=enhancement.wrap if enhancement is not None else None,
    ) as source:
        yield source


def _local_enhancements(
    project: MosaicProject,
    indices: Sequence[int],
    context: JobContext,
    required: bool,
) -> dict[int, EnhancedRaster]:
    """The RC Astro entries of the input panels ``indices``, keyed by input (local) index."""
    from astromosaic.pipeline.project_enhancement import resolve_enhancements

    found = resolve_enhancements(
        project, indices, context, required=required, max_tile_bytes=project.render.working_bytes
    )
    return {local: found[index] for local, index in enumerate(indices) if index in found}


@dataclass(frozen=True, slots=True)
class PanelInspection:
    wcs_status: Literal["Embedded", "Sidecar", "Missing", "Invalid", "Unavailable"]
    detail: str
    embedded_optics: PanelOptics = PanelOptics()
    camera_model: str | None = None
    filter_name: str | None = None
    descriptor: PanelDescriptor | None = None
    telescope_model: str | None = None
    embedded_scale_arcsec: float | None = None
    photo_color_hint: str = ""
    catalog_pixel_size: bool = False


def _raw_label(raw: RawOrigin, camera: str | None) -> str:
    if raw.tested:
        return "Camera RAW (linear)"
    if camera is None:
        return "Camera RAW (linear), unknown camera, not tested"
    return "Camera RAW (linear), camera not tested"


def inspect_project_panel(panel: ProjectPanel, context: JobContext) -> PanelInspection:
    """Inspect source headers and validate the WCS selected by the project."""
    try:
        _check_reference("Source", panel.source, context)
        with open_panel(panel.source.path) as source:
            header = source.header
            descriptor = source.descriptor
            photo = source.photo_metadata
    except (OSError, ValueError, OverflowError) as error:
        return PanelInspection("Unavailable", str(error))

    info = PanelInspection(
        "Missing",
        "The input has no embedded celestial WCS.",
        read_optics(header),
        optional_header_text(header, "INSTRUME"),
        descriptor.filter_name,
        descriptor,
        optional_header_text(header, "TELESCOP"),
        positive_header_number(header.get("PIXSCALE")),
        (
            _raw_label(photo.raw, optional_header_text(header, "INSTRUME"))
            if photo is not None and photo.raw is not None
            else "Embedded sRGB ICC" if descriptor.icc_encoding == "srgb"
            else "Embedded ICC" if descriptor.icc_encoding is not None
            else "EXIF/XMP sRGB" if photo is not None and photo.exif_srgb
            else "No photo profile declared"
        ),
        pixel_size_from_catalog(header),
    )
    if panel.wcs_sidecar is not None:
        try:
            _check_reference("WCS sidecar", panel.wcs_sidecar, context)
            with open_project_sky_panel(panel, 32 * 1024**2, context) as source:
                _, provenance = load_solution(panel.wcs_sidecar.path, source)
        except (OSError, ValueError, OverflowError) as error:
            return replace(info, wcs_status="Invalid", detail=str(error))
        return replace(info, wcs_status="Sidecar", detail=provenance)

    if not any(key in header for key in ("CTYPE1", "CTYPE2", "CRVAL1", "CRVAL2")):
        return info
    try:
        read_panel_geometry(header, descriptor.width, descriptor.height)
    except (ValueError, OverflowError) as error:
        return replace(info, wcs_status="Invalid", detail=str(error))
    return replace(
        info, wcs_status="Embedded", detail="Validated the image's embedded celestial WCS."
    )


def panels_needing_wcs(
    project: MosaicProject,
    context: JobContext,
    *,
    indices: tuple[int, ...] | None = None,
    on_inspected: Callable[[int, int], None] | None = None,
) -> tuple[int, ...]:
    """Find panels that need a solve in the selected order."""
    selected = project.sky_indices() if indices is None else indices
    if selected and on_inspected is not None:
        on_inspected(0, len(selected))
    pending = []
    for checked, index in enumerate(selected, start=1):
        if inspect_project_panel(project.panels[index], context).wcs_status not in {
            "Embedded",
            "Sidecar",
        }:
            pending.append(index)
        if on_inspected is not None:
            on_inspected(checked, len(selected))
    return tuple(pending)


@dataclass(frozen=True, slots=True)
class PanelSolveOutcome:
    index: int
    stage: Stage | None = None
    sidecar: FileReference | None = None
    attempts: tuple[SolverAttempt, ...] = ()
    error: str | None = None
    status: str = "unsolved"
    budget: dict[str, object] | None = None
    quality: dict[str, object] | None = None


def solve_project_panel(
    index: int,
    panel: ProjectPanel,
    options: SolveOptions,
    directory: Path,
    context: JobContext,
    *,
    job_budget: SolveBudget | None = None,
    on_step: Callable[[SolveStep], None] | None = None,
) -> PanelSolveOutcome:
    """Resolve one candidate and publish a new sidecar with its input identity."""
    budget = panel_budget(options, job_budget)
    context = budget.context(context)
    attempts: tuple[SolverAttempt, ...] = ()
    try:
        with open_project_sky_panel(panel, options.max_working_bytes, context) as source:
            existing = (
                panel.wcs_sidecar.path
                if panel.wcs_sidecar is not None and panel.wcs_sidecar.status() == "Ready"
                else None
            )
            result = solve_panel(
                source,
                replace(options, optics=panel.optics),
                context,
                budget=budget,
                existing_sidecar=existing,
                on_step=on_step,
            )
            attempts = result.attempts
            if result.geometry is None:
                return PanelSolveOutcome(
                    index,
                    attempts=attempts,
                    error=result.reason or "No solver produced a valid WCS.",
                    status=result.outcome,
                    budget=budget.report(),
                )
            if on_step is not None:
                on_step(SolveStep("publish"))
            _check_reference("Source", panel.source, context)
            if panel.sky_mask is not None:
                _check_reference("Sky mask", panel.sky_mask, context)
            directory.mkdir(parents=True, exist_ok=True)
            path = directory / f"panel-{index + 1}-{uuid4().hex}.wcs.json"
            context.check_cancelled()
            write_solution(path, source, result, context)
            return PanelSolveOutcome(
                index,
                result.stage,
                FileReference.capture(path),
                attempts,
                status="solved",
                budget=budget.report(),
                quality=result.quality,
            )
    except SolveBudgetExceeded as error:
        return PanelSolveOutcome(
            index,
            attempts=attempts,
            error=str(error),
            status="budget-exhausted",
            budget=budget.report(),
        )
    except (OSError, ValueError, OverflowError) as error:
        return PanelSolveOutcome(index, attempts=attempts, error=str(error), budget=budget.report())


def solve_project_panels(
    project: MosaicProject,
    indices: Sequence[int],
    options: SolveOptions,
    directory: Path,
    context: JobContext,
    *,
    job_budget: SolveBudget | None,
    on_started: Callable[[int, int], None] | None = None,
    on_step: Callable[[int, int, SolveStep], None] | None = None,
) -> Iterator[PanelSolveOutcome]:
    """Yield ordered outcomes from a batch using the caller's budget-aware context."""
    for ordinal, index in enumerate(indices):
        context.check_cancelled()
        if on_started is not None:
            on_started(ordinal, index)
        outcome = solve_project_panel(
            index,
            project.panels[index],
            options,
            directory,
            context,
            job_budget=job_budget,
            on_step=partial(on_step, ordinal, index) if on_step is not None else None,
        )
        # Let the caller retain the final panel report before a job-level stop.
        yield outcome
        if job_budget is not None and outcome.status == "budget-exhausted":
            job_budget.check()
            if outcome.budget is not None and outcome.budget["limiting_scope"] == "job":
                raise SolveBudgetExceeded(outcome.error or "The job solve budget elapsed.")


ONLY_HALPHA = "Add at least one color panel: every sky panel is marked as H-alpha."


def _no_color_panels_error(project: MosaicProject) -> ValueError:
    if project.halpha_indices():
        return ValueError(ONLY_HALPHA)
    return ValueError("Include at least one panel with sky samples in the sky layer.")


def project_sky_bands(project: MosaicProject, context: JobContext) -> dict[str, list[int]]:
    """Read verified sky membership in saved panel order without opening pixel windows."""
    bands: dict[str, list[int]] = {}
    for index in project.color_indices():
        panel = project.panels[index]
        try:
            _check_reference("Source", panel.source, context)
            with open_panel(
                panel.source.path, max_tile_bytes=project.render.working_bytes
            ) as source:
                if source.descriptor.fingerprint != panel.source.fingerprint:
                    raise ValueError("The source changed during band discovery.")
                label = panel.sky_band(source.descriptor.filter_name, project.filter_name)
        except (OSError, ValueError, OverflowError) as error:
            raise ValueError(f"Panel {index + 1} ({panel.source.path.name}): {error}") from error
        bands.setdefault(label, []).append(index)
    if not bands:
        raise _no_color_panels_error(project)
    return bands


def _verified_inputs(
    project: MosaicProject, context: JobContext, band: str | None = None, *,
    use_photo: bool = False, require_enhancement: bool = False,
) -> _PanelInputs:
    sky_masks = {}
    filter_name = project.filter_name
    if band is None:
        indices = project.color_indices()
        if not indices:
            raise _no_color_panels_error(project)
    else:
        band = band.strip()
        bands = project_sky_bands(project, context)
        if band not in bands:
            choices = ", ".join(bands)
            raise ValueError(f"Unknown sky band {band!r}. Available bands are {choices}.")
        indices = tuple(bands[band])
        filter_name = band
    if require_enhancement:
        for index in project.halpha_indices():
            _check_reference("Source", project.panels[index].source, context)
    cameras: dict[int, CameraGeometry] = {}
    alignment = project.current_alignment()
    frame = alignment.largest_frame(indices) if alignment is not None else None
    if alignment is not None and frame is not None:
        # The aligned frame replaces per-panel WCS; panels outside it cannot share its sky.
        placed = alignment.render_cameras(frame)
        indices = tuple(i for i in indices if i in placed)
        anchored = alignment.frames[frame].status != "unanchored"
        cameras = {
            local: CameraGeometry(placed[index], anchored) for local, index in enumerate(indices)
        }
    panels = [project.panels[i] for i in indices]
    if not panels:
        raise ValueError("Include at least one panel with sky samples in the sky layer.")
    for index, panel in enumerate(panels):
        for role, reference in panel.references():
            try:
                _check_reference(role, reference, context)
            except ValueError as error:
                if role == "Source":
                    raise
                raise ValueError(f"{panel.source.path.name}: {error}") from error
        if (mask := panel.sky_input()) is not None:
            sky_masks[index] = mask
    inputs: _PanelInputs = {
        "paths": [panel.source.path for panel in panels],
        "weights": [panel.weight for panel in panels],
        "filter_name": filter_name,
        "assume_surface_brightness": project.assume_surface_brightness,
        "sky_masks": sky_masks,
        "wcs_sidecars": {i: p.wcs_sidecar.path for i, p in enumerate(panels) if p.wcs_sidecar},
        "filter_overrides": {
            i: p.band_override for i, p in enumerate(panels) if p.band_override is not None
        },
        "refinement": None if cameras else project.refinement,
        "raw_white_balance": project.photo_settings.raw_white_balance,
    }
    if cameras:
        # The bundle adjustment already registered the stars, so refinement is not repeated.
        inputs["cameras"] = cameras
        inputs["wcs_sidecars"] = {}
        if project.photo_settings.brightness == "standard":
            # R5a: the joint tonal solve applies to aligned nightscape projects.
            settings = project.photo_settings
            inputs["tonal"] = TonalSettings(
                vignetting=settings.vignetting, gradient_order=1 if settings.gradient else 0
            )
    if use_photo:
        inputs["photo_inputs"] = PhotoInputs(
            project.photo_settings,
            {index: panel.photo_profile for index, panel in enumerate(panels)
             if panel.photo_profile is not None},
            {index: panel.photo_ev for index, panel in enumerate(panels) if panel.photo_ev},
        )
    enhanced = _local_enhancements(project, indices, context, require_enhancement)
    if enhanced:
        inputs["enhanced"] = enhanced
    return inputs


def halpha_check(project: MosaicProject, context: JobContext) -> HalphaReport | None:
    """The usable H-alpha panels and the left out ones, as known without reading a picture.

    None without a marked panel.
    """
    inputs = _halpha_inputs(project, context, required=False)
    return HalphaReport(inputs.numbers, inputs.left_out) if inputs is not None else None


def _halpha_inputs(
    project: MosaicProject, context: JobContext, band: str | None = None, *, required: bool
) -> HalphaInputs | None:
    """The marked panels for a photo of the color panels; None without any, or for a band.

    With ``required`` a missing or changed file is an error, as for the color panels of an
    export; a preview shows the picture without that panel. A strength of 0 changes no
    pixel, so an export does without the layer, but a preview keeps it ready for the slider.
    """
    marked = [index for index, panel in enumerate(project.panels) if panel.halpha]
    if band is not None or not marked:
        return None
    if required and project.halpha.strength == 0:
        return None
    placed: dict[int, PanelCamera] = {}
    anchored = False
    alignment = project.current_alignment()
    if alignment is not None:
        frame = alignment.largest_frame(project.color_indices())
        if frame is not None:  # as for the color panels
            placed = alignment.render_cameras(frame)
            anchored = alignment.frames[frame].status != "unanchored"
    used: list[int] = []
    left_out = []
    for index in marked:
        panel, number = project.panels[index], index + 1
        if index not in project.sky_indices():
            left_out.append((number, NO_SKY))
            continue
        try:
            for role, reference in panel.references():
                _check_reference(role, reference, context)
        except ValueError as error:
            if required:
                raise ValueError(f"{panel.source.path.name}: {error}") from error
            left_out.append((number, str(error)))
            continue
        if panel.sky_input() is None and panel.foreground_tag in ("mixed", "uncertain"):
            left_out.append((number, NEEDS_MASK))
        elif index not in placed:
            left_out.append((number, NOT_ALIGNED))
        else:
            used.append(index)
    panels = [project.panels[index] for index in used]
    masks = {local: panel.sky_input() for local, panel in enumerate(panels)}
    return HalphaInputs(
        project.halpha,
        tuple(index + 1 for index in used),
        tuple(panel.source.path for panel in panels),
        tuple(panel.weight for panel in panels),
        {i: CameraGeometry(placed[index], anchored) for i, index in enumerate(used)},
        {i: mask for i, mask in masks.items() if mask is not None},
        PhotoInputs(
            project.photo_settings,
            {i: p.photo_profile for i, p in enumerate(panels) if p.photo_profile is not None},
            {i: p.photo_ev for i, p in enumerate(panels) if p.photo_ev},
        ),
        _local_enhancements(project, used, context, required),
        project.photo_settings.raw_white_balance,
        tuple(left_out),
    )


@dataclass(frozen=True, slots=True)
class _GroundRender:
    """Render inputs of the ground contributors and how they were placed."""

    inputs: _GroundPanelInputs
    placement: GroundLayerPlacement
    aligned: GroundLayerPlacement  # the placement before the user's ground offset
    left_out: tuple[int, ...]  # placed panels of other sky frames, as project indices
    focal_px: float
    project_indices: tuple[int, ...]  # project index of each ground panel, in input order


def with_panorama_grid(previous: MosaicProject, aligned: MosaicProject) -> MosaicProject:
    """``aligned`` with a Mercator grid when its first Align finds panned sky panels.

    A TAN grid stays north up, so a row panned at one altitude draws an arc; Mercator puts
    the horizon on its equator. Only the default TAN of an auto-framed project changes, and
    only when ``previous`` had no current alignment, so a TAN chosen afterwards is kept.
    """
    if (
        previous.current_alignment() is not None
        or aligned.render.projection != "TAN"
        or not aligned.auto_frame_preview
        or "projection" in aligned.frame_locks
    ):
        return aligned
    alignment = aligned.current_alignment()
    color_indices = aligned.color_indices()
    frame = alignment.largest_frame(color_indices) if alignment is not None else None
    if alignment is None or frame is None:
        return aligned
    color = set(color_indices)
    cameras = [
        camera.matrix
        for index, camera in alignment.render_cameras(frame).items()
        if index in color
    ]
    if not pans_horizon(cameras):
        return aligned
    return replace(aligned, render=replace(aligned.render, projection="MER"))


def ground_level_frame(project: MosaicProject) -> FloatArray | None:
    """The level frame the ground offset turns in, from the sky cameras of the largest frame.

    The CPU render and the viewer's ground drag both use it, so a drag matches the export.
    """
    alignment = project.current_alignment()
    color_indices = project.color_indices()
    frame = alignment.largest_frame(color_indices) if alignment is not None else None
    if alignment is None or frame is None:
        return None
    color = set(color_indices)
    sky = {
        index: camera
        for index, camera in alignment.render_cameras(frame).items()
        if index in color
    }
    return level_frame([camera.matrix for camera in sky.values()]) if sky else None


def _verified_ground_inputs(
    project: MosaicProject,
    context: JobContext,
    sky_indices: Sequence[int],
    *,
    use_photo: bool = False,
    require_enhancement: bool = False,
) -> _GroundRender | None:
    """Ground contributors in the frame of the sky layer, or None without a current ground solution."""
    solution = project.current_ground_solution()
    alignment = project.current_alignment()
    frame = alignment.largest_frame(sky_indices) if alignment is not None else None
    if solution is None or alignment is None or frame is None:
        return None
    all_cameras = alignment.render_cameras(frame)
    color = set(project.color_indices())
    sky = {index: camera for index, camera in all_cameras.items() if index in color}
    if not sky:
        return None
    roles = {index: panel.role for index, panel in enumerate(project.panels)}
    aligned = place_ground_layer({i: camera.matrix for i, camera in sky.items()}, solution, roles)
    placement = aligned
    if project.ground_offset.turns:
        placement = apply_offset(placement, project.ground_offset, ground_level_frame(project))
    candidates = [
        index
        for index in sorted(placement.rotations)
        if not project.panels[index].halpha
        and (mask := project.panels[index].source_mask) is not None
        and FOREGROUND in mask.labels
    ]
    left_out = tuple(i for i in candidates if alignment.panels[i].frame not in (None, frame))
    indices = [i for i in candidates if i not in left_out]
    if not indices:
        return None
    for index in indices:
        _check_reference("Source", project.panels[index].source, context)
    # Landscape and portrait frames share a lens group but not the lens of their pixels.
    group = alignment.frames[frame].lens
    lenses = {(group.width, group.height): group}
    for camera in all_cameras.values():
        lenses.setdefault((camera.intrinsics.width, camera.intrinsics.height), camera.intrinsics)
    mirrored = next(iter(sky.values())).mirrored
    anchored = alignment.frames[frame].status != "unanchored"
    panels = [project.panels[i] for i in indices]
    ground_masks: dict[int, SourceMask] = {}
    own_lenses: dict[int, LensIntrinsics] = {}
    for local, (index, panel) in enumerate(zip(indices, panels, strict=True)):
        mask = panel.source_mask
        assert mask is not None
        own = sky[index].intrinsics if index in sky else lenses.get(mask.source_size)
        if own is None or mask.source_size != (own.width, own.height):
            raise ValueError(
                f"{panel.source.path.name}: the image size differs from the aligned lens."
            )
        ground_masks[local] = mask
        own_lenses[local] = own
    inputs: _GroundPanelInputs = {
        "paths": [panel.source.path for panel in panels],
        "weights": [panel.weight for panel in panels],
        "filter_name": project.filter_name,
        "assume_surface_brightness": project.assume_surface_brightness,
        "sky_masks": {},
        "wcs_sidecars": {},
        "filter_overrides": {},
        "refinement": None,
        "cameras": {
            local: CameraGeometry(
                PanelCamera(own_lenses[local], placement.rotations[index], mirrored), anchored
            )
            for local, index in enumerate(indices)
        },
        "ground_masks": ground_masks,
        "raw_white_balance": project.photo_settings.raw_white_balance,
    }
    if use_photo:
        inputs["photo_inputs"] = PhotoInputs(
            project.photo_settings,
            {
                local: panel.photo_profile
                for local, panel in enumerate(panels)
                if panel.photo_profile is not None
            },
            {local: panel.photo_ev for local, panel in enumerate(panels) if panel.photo_ev},
        )
    enhanced = _local_enhancements(project, indices, context, require_enhancement)
    if enhanced:
        inputs["enhanced"] = enhanced
    return _GroundRender(inputs, placement, aligned, left_out, group.focal_px, tuple(indices))


def validate_project_sky(
    project: MosaicProject,
    context: JobContext,
    destination: Path | None = None,
    *,
    band: str | None = None,
) -> SkyPreflight:
    """Check the saved sky inputs and render settings without fitting or writing pixels."""
    project.validate()
    if destination is not None and not destination.parent.is_dir():
        raise FileNotFoundError(f"The output directory does not exist: {destination.parent}")
    return preflight_sky_mosaic(
        spec=project.render,
        destination=destination,
        context=context,
        **_verified_inputs(project, context, band, require_enhancement=True),
    )


def render_project(
    project: MosaicProject, destination: Path, context: JobContext, *, band: str | None = None
) -> MosaicResult:
    return render_mosaic(
        destination=destination,
        spec=project.render,
        context=context,
        **_verified_inputs(project, context, band, require_enhancement=True),
    )


def render_project_photo(
    project: MosaicProject,
    destination: Path,
    context: JobContext,
    *,
    tone: PhotoTone | None,
    band: str | None = None,
    grid: RenderSpec | None = None,
    options: PhotoOptions = DEFAULT_PHOTO,
) -> MosaicResult:
    """Render the selected sky band on a resolved or project-derived photo grid."""
    return render_mosaic(
        destination=destination,
        spec=grid if grid is not None else project.render,
        context=context,
        photo=PhotoExport(
            _colored(tone, project), auto_frame=grid is None and project.auto_frame_preview,
            frame_locks=project.frame_locks, options=options,
        ),
        **_verified_inputs(
            project, context, band, use_photo=True, require_enhancement=True
        ),
        halpha=_halpha_inputs(project, context, band, required=True),
    )


def _colored(tone: PhotoTone | None, project: MosaicProject) -> PhotoTone | None:
    """``tone`` with the project's temperature and tint."""
    if project.photo_color.is_neutral:
        return tone
    return replace(tone or PhotoTone(None), color=project.photo_color)


def _with_steps[**P](preview: Callable[P, PreviewFrame]) -> Callable[P, PreviewFrame]:
    """Add the panel steps that ``preview`` computed and reused to its frame."""

    @wraps(preview)
    def counted(*args: P.args, **kwargs: P.kwargs) -> PreviewFrame:
        before = step_counts()
        frame = preview(*args, **kwargs)
        return replace(frame, steps=step_counts().since(before))

    return counted


@_with_steps
def preview_project(
    project: MosaicProject,
    context: JobContext,
    on_proxy: Callable[[PreviewFrame], None] | None = None,
    *,
    band: str | None = None,
    allow_visual: bool = False,
    adaptive_edge: int | None = None,
    resolution_scale: int = 100,
    grid: RenderSpec | None = None,
    window: Region | None = None,
    inspect_crop: bool = False,
    gpu_scene: bool = False,
) -> PreviewFrame:
    return preview_mosaic(
        spec=grid if grid is not None else project.render,
        context=context,
        on_proxy=on_proxy,
        auto_frame=grid is None and project.auto_frame_preview,
        allow_visual=allow_visual,
        frame_locks=project.frame_locks,
        adaptive_edge=adaptive_edge,
        resolution_scale=resolution_scale,
        window=window,
        inspect_crop=inspect_crop,
        include_outlines=allow_visual,
        gpu_scene=gpu_scene,
        **_verified_inputs(project, context, band, use_photo=allow_visual),
        halpha=_halpha_inputs(project, context, band, required=False) if allow_visual else None,
    )


@contextmanager
def open_project_ground_panel(
    panel: ProjectPanel,
    mask: SourceMask,
    max_working_bytes: int,
    context: JobContext,
) -> Iterator[PanelSource]:
    _check_reference("Source", panel.source, context)
    with open_panel(
        panel.source.path, max_tile_bytes=max_working_bytes, foreground_mask=mask
    ) as source:
        if source.descriptor.fingerprint != panel.source.fingerprint:
            raise ValueError(f"Source file changed: {panel.source.path.name}")
        yield source


def ground_corrections(
    sky: Mapping[int, PanelCorrection | None],
    ground_indices: Sequence[int],
    ground_rotations: Mapping[int, tuple[float, float, float]],
    sky_rotations: Mapping[int, NDArray[np.float64]],
) -> list[PanelCorrection | None]:
    """The sky set's correction for each ground panel, so both layers share one tone.

    A Sky + Ground panel takes its own correction. A Ground-only panel takes that of the
    Sky + Ground panel whose camera is nearest to its placed one. Only the gains and the
    lens vignetting carry over (Section 8.5 of the Sky + Ground design): offsets and
    gradients are fitted on the sky, and on the ground they tint and haze it.
    """
    twins = [i for i in ground_indices if i in sky]

    def turn(a: NDArray[np.float64], b: NDArray[np.float64]) -> float:
        return float(np.arccos(np.clip((np.trace(a.T @ b) - 1.0) / 2.0, -1.0, 1.0)))

    def placed(index: int) -> NDArray[np.float64]:
        return np.asarray(Rotation.from_rotvec(ground_rotations[index]).as_matrix())

    result: list[PanelCorrection | None] = []
    for index in ground_indices:
        if index in sky:
            result.append(_ground_tone(sky[index]))
        elif twins:
            nearest = min(twins, key=lambda t: turn(sky_rotations[t], placed(index)))
            result.append(_ground_tone(sky[nearest]))
        else:
            result.append(None)
    return result


def _ground_tone(correction: PanelCorrection | None) -> PanelCorrection | None:
    """``correction`` without its additive sky terms: gains and vignetting only."""
    if correction is None:
        return None
    tonal = correction.tonal
    if tonal is not None:
        tonal = replace(
            tonal,
            offset=(0.0, 0.0, 0.0),
            gradient=tuple((0.0, 0.0, 0.0) for _ in tonal.gradient),
            sky=None,
        )
    return replace(correction, background=(0.0, 0.0, 0.0), tonal=tonal)


GROUND_STALE = "The ground solution is missing or stale; run Align."


@contextmanager
def _layer_sets(
    project: MosaicProject,
    context: JobContext,
    *,
    photo: bool = False,
    preview: bool = False,
    require_enhancement: bool | None = None,
    encoding: PhotoEncoding | None = None,
    size_percent: int = 100,
) -> Iterator[tuple[_PreparedMosaic, _PreparedMosaic, _GroundRender]]:
    """The prepared sky and ground sets of a Sky + Ground project on one output grid.

    ``preview`` prepares them as the desktop sky preview does (decode cache pyramids, visual
    photo panels), which the GPU viewer scene needs. ``encoding`` is that of the photo file.
    """
    # Exports refuse missing RC Astro entries; previews show those panels plain.
    required = not preview if require_enhancement is None else require_enhancement
    color_indices = project.color_indices()
    sky_inputs = _verified_inputs(project, context, use_photo=photo, require_enhancement=required)
    ground = _verified_ground_inputs(
        project, context, color_indices, use_photo=photo, require_enhancement=required
    )
    if ground is None:
        raise ValueError(GROUND_STALE)
    band = _capped_gap_band(ground, sky_inputs["sky_masks"])
    intent: SkyRenderIntent = "preview" if preview else "photo" if photo else "scientific"
    with ExitStack() as stack:
        # Both sets open each Sky + Ground panel; its edge refiner is measured only once.
        hand_masks = [
            panel.source_mask
            for panel in project.panels
            if panel.source_mask is not None and panel.mask_state not in ("auto", "review")
        ]
        with shared_refiners(context, hand_masks):
            sky = stack.enter_context(
                _prepare_mosaic(
                    spec=project.render,
                    destination=None,
                    context=context,
                    gap_band_px=band,
                    refine_edges=True,
                    # The ground entries are written with the sky's, from the same reads.
                    ground_views=True,
                    intent=intent,
                    # The composition frames like the sky preview, so export matches the view.
                    auto_frame=project.auto_frame_preview,
                    frame_locks=project.frame_locks,
                    encoding=encoding,
                    size_percent=size_percent,
                    halpha=_halpha_inputs(project, context, required=required) if photo else None,
                    **sky_inputs,
                )
            )
            ground_set = stack.enter_context(
                _prepare_mosaic(
                    spec=sky.spec,
                    destination=None,
                    context=context,
                    fixed_grid=True,
                    refine_edges=True,
                    intent=intent,
                    encoding=encoding,
                    **_ground_set_inputs(ground),
                )
            )
        toned = _share_tone(project, sky, ground_set, ground)
        # Per-channel ground gains fitted on the ground overlaps (S5); the panels that
        # share a frame with the sky hold the level that Ground exposure sets.
        twins = set(color_indices)
        anchors = [index in twins for index in ground.project_indices]
        if toned.panels:
            tone = fit_ground_tone(_as_aligned(toned, ground), anchors, context)
            toned = apply_ground_tone(toned, tone)
        yield sky, _exposed(toned, project.ground_offset), ground


def _ground_set_inputs(ground: _GroundRender) -> _GroundPanelInputs:
    """The inputs of the ground set, without a brightness fit.

    The ground tone sets the brightness of the ground panels. The brightness fit measures
    stars in the user's view, so it would let the view change the ground, and it takes
    minutes on large sets. *Auto color* is measured on the sky and covers both layers.
    """
    photo = ground.inputs.get("photo_inputs")
    if photo is None:
        return ground.inputs
    settings = replace(photo.settings, brightness="off", auto_color=False)
    return {**ground.inputs, "photo_inputs": replace(photo, settings=settings)}


def _capped_gap_band(ground: _GroundRender, sky_masks: Mapping[int, SkyMask]) -> int:
    """The gap band below the sky boundary, capped at a quarter of the frame height."""
    band = gap_band_px(ground.placement, ground.focal_px)
    heights = [mask.source_size[1] for mask in sky_masks.values() if isinstance(mask, SourceMask)]
    return min(band, min(heights) // 4) if heights else band


def _share_tone(
    project: MosaicProject,
    sky: _PreparedMosaic,
    ground_set: _PreparedMosaic,
    ground: _GroundRender,
) -> _PreparedMosaic:
    """The ground set with the sky set's brightness and colour corrections on its panels."""
    alignment = project.current_alignment()
    color_indices = project.color_indices()
    frame = alignment.largest_frame(color_indices) if alignment is not None else None
    if alignment is None or frame is None:
        return ground_set
    color = set(color_indices)
    cameras = {
        index: camera
        for index, camera in alignment.render_cameras(frame).items()
        if index in color
    }
    sky_indices = [i for i in color_indices if i in cameras]
    # The sky set keeps the input order; a pair whose file name does not match is left out,
    # so a missing sky panel never lends its correction to another one.
    corrections = ground_corrections(
        {
            index: panel.correction
            for index, panel in zip(sky_indices, sky.panels, strict=False)
            if panel.name == project.panels[index].source.path.name
        },
        ground.project_indices,
        ground.aligned.rotations,  # moving the ground does not change its tone
        {i: camera.matrix for i, camera in cameras.items()},
    )
    return replace(
        ground_set,
        panels=[
            replace(panel, correction=correction) if correction is not None else panel
            for panel, correction in zip(ground_set.panels, corrections, strict=True)
        ],
    )


def _as_aligned(ground_set: _PreparedMosaic, ground: _GroundRender) -> _PreparedMosaic:
    """The ground set where Align placed it, without the user's ground offset."""
    if ground.placement is ground.aligned:
        return ground_set
    cameras = ground.inputs["cameras"]
    assert cameras is not None
    panels = []
    for local, (index, panel) in enumerate(
        zip(ground.project_indices, ground_set.panels, strict=True)
    ):
        placed = cameras[local]
        camera = replace(placed.camera, rotation_vector=ground.aligned.rotations[index])
        panels.append(replace(panel, geometry=replace(placed, camera=camera)))
    return replace(ground_set, panels=panels)


def _offset_scene(
    build: Callable[[], GpuScene | None], offset: GroundOffset, level: FloatArray | None
) -> GpuScene | None:
    """The layered scene tagged with the ground offset it was built with."""
    scene = build()
    return None if scene is None else replace(scene, ground_offset=offset, ground_level=level)


def _exposed(ground_set: _PreparedMosaic, offset: GroundOffset) -> _PreparedMosaic:
    """The ground set with the user's exposure change on every panel's correction."""
    if offset.ev == 0.0:
        return ground_set
    gain = ev_gain(offset.ev)
    return replace(
        ground_set,
        panels=[
            replace(panel, correction=(panel.correction or PanelCorrection()).scaled(gain))
            for panel in ground_set.panels
        ],
    )


def _layer_plan(
    sky: _PreparedMosaic, ground_set: _PreparedMosaic, ground: _GroundRender, view: LayerView
) -> _RasterPlan:
    plan = layered_raster(sky, ground_set, view=view)
    if plan.layers is None:
        return plan
    report = replace(
        plan.layers,
        left_out=ground.left_out,
        fallback_groups=tuple(sorted(ground.placement.fallback_groups)),
    )
    return replace(plan, layers=report)


@contextmanager
def _project_layered(
    project: MosaicProject,
    context: JobContext,
    view: LayerView,
    *,
    photo: bool = False,
    require_enhancement: bool = True,
) -> Iterator[_RasterPlan]:
    with _layer_sets(
        project, context, photo=photo, require_enhancement=require_enhancement
    ) as (sky, ground_set, ground):
        yield _layer_plan(sky, ground_set, ground, view)


@contextmanager
def _project_layer(
    project: MosaicProject,
    layer: Layer,
    context: JobContext,
    *,
    view: LayerView = "composite",
    photo: bool = False,
    require_enhancement: bool = True,
) -> Iterator[_RasterPlan]:
    if layer == "ground" and project.workflow != "sky-ground":
        raise ValueError("The ground layer needs a Sky + Ground project.")
    if project.workflow != "sky-ground":
        raise ValueError("The composition and ground layers need a Sky + Ground project.")
    with _project_layered(
        project,
        context,
        "ground" if layer == "ground" else view,
        photo=photo,
        require_enhancement=require_enhancement,
    ) as plan:
        yield plan


@_with_steps
def preview_project_layer(
    project: MosaicProject,
    layer: Layer,
    context: JobContext,
    on_proxy: Callable[[PreviewFrame], None] | None = None,
    *,
    band: str | None = None,
    adaptive_edge: int | None = None,
    resolution_scale: int = 100,
    window: Region | None = None,
    view: LayerView = "composite",
    gpu_scene: bool = False,
) -> PreviewFrame:
    """Preview a project layer; ``gpu_scene`` also prepares the composition's GPU scene.

    The scene holds both layers, so the viewer switches between layer views without a new
    job. Other layers, detail windows and projects whose scene cannot be built keep the CPU
    display.
    """
    if layer == "sky":
        return preview_project(
            project, context, on_proxy, band=band, adaptive_edge=adaptive_edge,
            resolution_scale=resolution_scale, window=window,
        )
    if band is not None:
        raise ValueError("A band selection requires the sky layer.")

    if project.workflow != "sky-ground":
        raise ValueError("The composition and ground layers need a Sky + Ground project.")
    # Every preview prepares the panels as the GPU viewer needs them. An overview then reads
    # the reduced cache levels, with or without a GPU: the full-resolution panels take minutes.
    # A detail window has the output's own scale, so it reads them at full resolution.
    with _layer_sets(project, context, photo=True, preview=True) as (sky, ground_set, ground):
        plan = _layer_plan(sky, ground_set, ground, "ground" if layer == "ground" else view)
        if window is not None:
            return replace(_preview_detail(plan, window, context), visual_only=sky.visual_only)
        make_scene = partial(
            _offset_scene,
            partial(
                _gpu_scene,
                sky,
                _scene_raster(sky.size, adaptive_edge),
                context,
                ground=ground_set,
            ),
            project.ground_offset,
            ground_level_frame(project),
        )
        frame = _preview_raster(
            plan,
            context,
            on_proxy,
            # For the grid and horizon lines and the scene's analytic drags.
            fitted_grid=sky.spec,
            visual_only=sky.visual_only,
            adaptive_edge=adaptive_edge,
            resolution_scale=resolution_scale,
            make_scene=make_scene if gpu_scene and layer == "composition" else None,
        )
        return replace(frame, level=sky.level, field=sky.field)


def render_project_layer(
    project: MosaicProject,
    layer: Layer,
    destination: Path,
    context: JobContext,
    *,
    band: str | None = None,
    alpha_destination: Path | None = None,
) -> MosaicResult:
    if alpha_destination is not None and not (
        layer == "composition" and project.workflow == "sky-ground"
    ):
        raise ValueError("An alpha output needs the composition layer of a Sky + Ground project.")
    if layer == "sky":
        return render_project(project, destination, context, band=band)
    if band is not None:
        raise ValueError("A band selection requires the sky layer.")
    for path in (destination, alpha_destination):
        if path is not None and (path.exists() or path.is_symlink()):
            raise FileExistsError(f"The output file already exists: {path}")
    if alpha_destination is not None:
        with _layer_sets(project, context) as (sky, ground_set, ground):
            return _write_composition_pair(
                _layer_plan(sky, ground_set, ground, "composite"),
                _layer_plan(sky, ground_set, ground, "alpha"),
                destination,
                alpha_destination,
                context,
            )
    with _project_layer(project, layer, context) as raster:
        return _write_raster(raster, destination, context)


def _write_composition_pair(
    composite: _RasterPlan,
    alpha: _RasterPlan,
    destination: Path,
    alpha_destination: Path,
    context: JobContext,
    *,
    photo: PhotoExport | None = None,
    supply: SceneTiles | None = None,
) -> MosaicResult:
    """Write the composition and its alpha mask so that either both appear or neither.

    The composition is rendered under a hidden staging name beside ``destination`` and
    published only after the alpha mask is complete; a failure or cancellation removes it.
    """
    destination = destination.absolute()
    staged = destination.with_name(f".astromosaic-pair-{uuid4().hex}{destination.suffix}")
    try:
        if photo is None:
            result = _write_raster(composite, staged, context)
        else:
            resolved = _resolve_photo(composite, photo, context)
            result = _write_raster(composite, staged, context, photo=resolved, supply=supply)
        _write_raster(alpha, alpha_destination, context)
        written = alpha_destination.stat()
        try:
            context.check_cancelled()
            if os.name == "nt":
                staged.rename(destination)  # Windows rename rejects an existing destination.
            else:
                os.link(staged, destination)
        except BaseException:
            if alpha_destination.exists() and os.path.samestat(written, alpha_destination.stat()):
                alpha_destination.unlink()
            raise
        return result
    finally:
        staged.unlink(missing_ok=True)


def render_project_composition_photo(
    project: MosaicProject,
    destination: Path,
    context: JobContext,
    *,
    tone: PhotoTone | None,
    layer: Layer = "composition",
    alpha_destination: Path | None = None,
    renderer: SceneRenderer | None = None,
    options: PhotoOptions = DEFAULT_PHOTO,
) -> MosaicResult:
    """Render the Sky + Ground composition (or its ground layer) of sRGB photo panels.

    ``alpha_destination`` also writes the linear ground blend weight of the composition;
    both files appear together or neither does. ``renderer`` may draw the picture's tiles
    when it agrees with the CPU on this project; the result's ``backend`` tells. A FITS
    photo is drawn by the CPU, because a renderer has no layer codes and ground weight.
    """
    if project.workflow != "sky-ground" or layer not in ("composition", "ground"):
        raise ValueError("A photo composition needs a Sky + Ground project.")
    if alpha_destination is not None and layer != "composition":
        raise ValueError("An alpha output needs the composition layer of a Sky + Ground project.")
    for path in (destination, alpha_destination):
        if path is not None and (path.exists() or path.is_symlink()):
            raise FileExistsError(f"The output file already exists: {path}")
    encoding = options.resolve(photo_format(destination))
    with _layer_sets(
        project, context, photo=True, encoding=encoding, size_percent=options.size_percent
    ) as (sky, ground_set, ground):
        view: LayerView = "ground" if layer == "ground" else "composite"
        raster = _layer_plan(sky, ground_set, ground, view)
        cpu_reason = None
        if raster.halpha_report is not None and raster.halpha_report.panels:
            if renderer is not None:  # not yet compared with the CPU (ADR-0056)
                cpu_reason = "The CPU drew the picture because it contains H-alpha."
            renderer = None
        if encoding.format_name == "FITS":
            renderer = None
        else:
            # The other formats hold the picture only, without the contribution raster.
            raster = replace(raster, seam_width=None)
        photo = _resolve_photo(raster, PhotoExport(_colored(tone, project), options=options), context)
        samples = 1
        if options.smooth:
            (sky, ground_set), samples = plan_averaging((sky, ground_set))
            render_tile = _layer_plan(sky, ground_set, ground, view).render_tile
            raster = averaged(replace(raster, render_tile=render_tile), samples)
        supply = None
        if renderer is not None and samples == 1:  # a renderer draws one sample per pixel
            supply = checked_tiles(raster, sky, ground_set, renderer, view, photo.tone, context)
        if supply is not None:
            raster = replace(raster, header=supply.header)
        try:
            if alpha_destination is not None:
                result = _write_composition_pair(
                    raster,
                    averaged(_layer_plan(sky, ground_set, ground, "alpha"), samples),
                    destination,
                    alpha_destination,
                    context,
                    photo=photo,
                    supply=supply,
                )
            else:
                result = _write_raster(raster, destination, context, photo=photo, supply=supply)
            return replace(result, cpu_reason=cpu_reason)
        finally:
            if supply is not None:
                supply.close()


def inspect_project_export(
    project: MosaicProject, layer: Layer, band: str | None,
    photo_grid: RenderSpec | None, context: JobContext,
) -> SkyPreflight:
    """Resolve the dimensions and channel layout without opening an output file."""
    if photo_grid is not None and layer in ("composition", "ground") and (
        project.workflow == "sky-ground"
    ):
        with _project_layer(project, layer, context, photo=True) as raster:
            context.check_cancelled()
            return SkyPreflight(raster.panel_count, *raster.size, raster.channels)
    if photo_grid is not None:
        return preflight_sky_mosaic(
            spec=photo_grid, context=context, intent="photo",
            **_verified_inputs(
                project, context, band, use_photo=True, require_enhancement=True
            ),
        )
    if layer == "sky":
        return validate_project_sky(project, context, band=band)
    with _project_layer(project, layer, context) as raster:
        context.check_cancelled()
        return SkyPreflight(raster.panel_count, *raster.size, raster.channels)


def _portable_path(path: Path, directory: Path) -> str:
    try:
        return Path(os.path.relpath(path, directory)).as_posix()
    except ValueError:
        # Windows cannot express a relative path across drives.
        return path.as_posix()


def _encode_reference(reference: FileReference | None, directory: Path) -> dict[str, object] | None:
    if reference is None:
        return None
    return {
        "path": _portable_path(reference.path, directory),
        "fingerprint": asdict(reference.fingerprint),
    }


def _encode_profile(profile: PhotoProfile, directory: Path) -> dict[str, object]:
    data: dict[str, object] = {"mode": profile.mode}
    if profile.path is not None:
        data.update(path=_portable_path(profile.path, directory), sha256=profile.digest)
    return data


def _encode_mask(mask: SourceMask | None) -> dict[str, object] | None:
    if mask is None:
        return None
    return {"source_size": mask.source_size, "labels": b64encode(mask.labels).decode("ascii")}


def save_project(
    path: Path,
    project: MosaicProject,
    *,
    replace_existing: bool = False,
    context: JobContext | None = None,
) -> None:
    if context is not None:
        context.check_cancelled()
    if path.suffix.lower() != ".astromosaic":
        raise ValueError("The project filename must end in .astromosaic.")
    if any(
        path.resolve() == reference.path.resolve()
        for panel in project.panels
        for _, reference in panel.references()
    ):
        raise ValueError("Choose a project filename separate from the panel files and attachments.")
    profiles = (project.photo_settings.profile, *(panel.photo_profile for panel in project.panels))
    if any(
        profile is not None and profile.path is not None and path.resolve() == profile.path.resolve()
        for profile in profiles
    ):
        raise ValueError("Choose a project filename separate from the assigned ICC files.")
    project.validate()
    directory = path.absolute().parent
    render = asdict(project.render)
    # Automatic resources keep the former default values, which every manifest version reads.
    if render["tile_size"] is None:
        render["tile_size"] = LEGACY_TILE_SIZE
    if render["max_working_bytes"] is None:
        render["max_working_bytes"] = LEGACY_WORKING_BYTES
    schema_version = _PROJECTION_SCHEMA_VERSION
    if project.render.projection == "TAN":
        schema_version = _TAN_SCHEMA_VERSION
    if any(panel.band_override is not None for panel in project.panels):
        schema_version = _BAND_SCHEMA_VERSION
    if project.frame_locks or (
        project.refinement is not None
        and (project.refinement.max_shift_px is None or project.refinement.background == "auto")
    ):
        schema_version = _ADAPTIVE_SCHEMA_VERSION
    if (
        project.photo_settings != PhotoSettings()
        or any(panel.photo_profile is not None or panel.photo_ev != 0 for panel in project.panels)
    ):
        schema_version = _PHOTO_SCHEMA_VERSION
    # A solution for other panel sources or another panel order is not saved.
    alignment = project.current_alignment()
    if alignment is not None:
        schema_version = _ALIGNMENT_SCHEMA_VERSION
    if project.render.projection not in ("TAN", "ZEA"):
        schema_version = _WIDE_PROJECTION_SCHEMA_VERSION
    if project.render.crop is not None:
        schema_version = _TOP_DOWN_SCHEMA_VERSION
    tonal_terms = not project.photo_settings.vignetting or not project.photo_settings.gradient
    if tonal_terms:
        schema_version = _TONAL_SCHEMA_VERSION
    if project.guides:
        schema_version = _GUIDES_SCHEMA_VERSION
    if project.workflow != "simple" or any(p.mask_state is not None for p in project.panels):
        schema_version = _WORKFLOW_SCHEMA_VERSION
    ground = project.current_ground_solution()
    if ground is not None:
        schema_version = _GROUND_SCHEMA_VERSION
    offset = project.ground_offset
    if not offset.is_zero:
        schema_version = _GROUND_OFFSET_SCHEMA_VERSION
    if project.control_pairs or any(panel.lens_group is not None for panel in project.panels):
        schema_version = _CONTROL_SCHEMA_VERSION
    if alignment is not None and _has_pattern_anchor(alignment):
        schema_version = _PATTERN_ANCHOR_SCHEMA_VERSION
    enhancement = project.enhancement
    excluded = [i for i, panel in enumerate(project.panels) if not panel.enhance]
    if not enhancement.is_default or excluded:
        schema_version = _ENHANCEMENT_SCHEMA_VERSION
    balance = project.photo_settings.raw_white_balance
    if balance is not None:
        schema_version = _RAW_SCHEMA_VERSION
    auto_color, color = project.photo_settings.auto_color, project.photo_color
    if auto_color or not color.is_neutral:
        schema_version = _COLOR_SCHEMA_VERSION
    if project.render.stretch_limit == DEFAULT_STRETCH_LIMIT:
        del render["stretch_limit"]
    else:
        schema_version = _STRETCH_SCHEMA_VERSION
    if not any(project.render.shift):
        del render["shift"]
    if any(project.render.shift) or project.straighten_lines:
        schema_version = _COMPOSITION_SCHEMA_VERSION
    if alignment is not None and alignment.has_turns:
        schema_version = _HALPHA_SCHEMA_VERSION
    halpha = project.halpha
    has_halpha = halpha != HalphaSettings() or any(panel.halpha for panel in project.panels)
    if has_halpha:
        schema_version = _HALPHA_SCHEMA_VERSION
    if project.render.projection != "PANINI":
        del render["panini_distance"]
    if schema_version == _TAN_SCHEMA_VERSION:
        del render["projection"]
    data = {
        "version": schema_version,
        "application_version": version("astromosaic"),
        **({"auto_frame_preview": True} if project.auto_frame_preview else {}),
        **({"frame_locks": sorted(project.frame_locks)} if project.frame_locks else {}),
        "render": render,
        "filter_name": project.filter_name,
        "assume_surface_brightness": project.assume_surface_brightness,
        "refinement": asdict(project.refinement) if project.refinement else None,
        **({
            "photo": {
                "profile": _encode_profile(project.photo_settings.profile, directory),
                "exposure": project.photo_settings.exposure,
                "brightness": project.photo_settings.brightness,
                **({
                    "vignetting": project.photo_settings.vignetting,
                    "gradient": project.photo_settings.gradient,
                } if tonal_terms else {}),
                **({"raw_white_balance": asdict(balance)} if balance is not None else {}),
                **({"auto_color": True} if auto_color else {}),
                **({"color": asdict(color)} if not color.is_neutral else {}),
            }
        } if schema_version >= _PHOTO_SCHEMA_VERSION else {}),
        **({"alignment": alignment.to_json()} if alignment is not None else {}),
        **({"workflow": project.workflow} if schema_version >= _WORKFLOW_SCHEMA_VERSION else {}),
        **({"ground_solution": ground.to_json()} if ground is not None else {}),
        **({
            "ground_offset": {
                "yaw": offset.yaw, "pitch": offset.pitch, "roll": offset.roll, "ev": offset.ev
            }
        } if not offset.is_zero else {}),
        **({
            "control_pairs": [pair.to_json() for pair in project.control_pairs]
        } if project.control_pairs else {}),
        **({
            "enhancement": _encode_enhancement(enhancement, excluded)
        } if schema_version >= _ENHANCEMENT_SCHEMA_VERSION else {}),
        **({
            "guides": [
                {"axis": guide.axis, "position": guide.position} for guide in project.guides
            ]
        } if project.guides else {}),
        **({
            "straighten_lines": [line.to_json() for line in project.straighten_lines]
        } if project.straighten_lines else {}),
        **({
            "halpha": {
                "strength": halpha.strength,
                "threshold": halpha.threshold,
                "star_light": halpha.star_light,
            }
        } if has_halpha else {}),
        "panels": [
            {
                "source": _encode_reference(panel.source, directory),
                "weight": panel.weight,
                "sky_mask": _encode_reference(panel.sky_mask, directory),
                "wcs_sidecar": _encode_reference(panel.wcs_sidecar, directory),
                "foreground_suggestion": panel.foreground_suggestion,
                "foreground_override": panel.foreground_override,
                "source_mask": _encode_mask(panel.source_mask),
                "include_sky": panel.include_sky,
                "optics": asdict(panel.optics),
                **(
                    {"photo_profile": _encode_profile(panel.photo_profile, directory)}
                    if panel.photo_profile is not None else {}
                ),
                **({"photo_ev": panel.photo_ev} if panel.photo_ev else {}),
                **({"mask_state": panel.mask_state} if panel.mask_state is not None else {}),
                **({"lens_group": panel.lens_group} if panel.lens_group is not None else {}),
                **({"halpha": True} if panel.halpha else {}),
                **(
                    {"band_override": panel.band_override}
                    if schema_version >= _BAND_SCHEMA_VERSION
                    else {}
                ),
            }
            for panel in project.panels
        ],
    }
    payload = (json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode(
        "utf-8"
    )
    if len(payload) > _MAX_MANIFEST_BYTES:
        raise ValueError("The project manifest exceeds its size limit.")
    publish_check = context.check_cancelled if context is not None else None
    with atomic_binary_file(
        path, replace_existing=replace_existing, publish_check=publish_check
    ) as stream:
        stream.write(payload)


def _object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected a project object.")
    return value


def _integer(value: object) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise ValueError("Expected an integer.")
    return value


def _number(value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or not isfinite(value):
        raise ValueError("Expected a finite number.")
    return float(value)


def _decode_ground_offset(value: object) -> GroundOffset:
    if value is None:
        return GroundOffset()
    record = _object(value)
    if set(record) != {"yaw", "pitch", "roll", "ev"}:
        raise ValueError("Invalid ground offset.")
    return GroundOffset(
        _number(record["yaw"]),
        _number(record["pitch"]),
        _number(record["roll"]),
        _number(record["ev"]),
    ).normalized()


def _pair(value: object) -> tuple[object, object]:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Expected a pair.")
    return value[0], value[1]


def _project_path(name: object, directory: Path) -> Path:
    if not isinstance(name, str) or not name.strip() or "\0" in name:
        raise ValueError("Expected a nonempty file path.")
    path = Path(name)
    if path.anchor and not path.is_absolute():
        raise ValueError("Expected a project-relative path or a fully qualified absolute path.")
    return Path(os.path.abspath(directory / path))


def _decode_reference(value: object, directory: Path) -> FileReference:
    record = _object(value)
    path = _project_path(record["path"], directory)
    fingerprint = _object(record["fingerprint"])
    size = _integer(fingerprint["size_bytes"])
    if size < 0:
        raise ValueError("Expected a nonnegative file size.")
    return FileReference(
        path,
        SourceFingerprint(size, _integer(fingerprint["modified_ns"])),
    )


def _decode_profile(value: object, directory: Path) -> PhotoProfile:
    record = _object(value)
    mode, digest = record["mode"], record.get("sha256")
    if not isinstance(mode, str) or (digest is not None and not isinstance(digest, str)):
        raise ValueError("Invalid photo profile assignment.")
    if "path" in record:
        return PhotoProfile(cast(ProfileMode, mode), _project_path(record["path"], directory), digest)
    return PhotoProfile(cast(ProfileMode, mode), digest=digest)


def _decode_white_balance(value: object) -> RawWhiteBalance:
    record = _object(value)
    multipliers, camera, panel = record["multipliers"], record["camera"], record["panel"]
    if not isinstance(multipliers, list) or len(multipliers) != 3:
        raise ValueError("Expected three camera RAW white balance multipliers.")
    if not isinstance(camera, str) or not isinstance(panel, str):
        raise ValueError("Invalid camera RAW white balance source.")
    red, green, blue = (_number(item) for item in multipliers)
    return RawWhiteBalance((red, green, blue), camera, panel)


def _decode_photo(value: object, directory: Path, schema_version: int) -> PhotoSettings:
    record = _object(value)
    if "raw_white_balance" in record and schema_version < _RAW_SCHEMA_VERSION:
        raise ValueError("A camera RAW white balance requires project manifest version 22.")
    if schema_version < _COLOR_SCHEMA_VERSION and ("auto_color" in record or "color" in record):
        raise ValueError("Photo colors require project manifest version 23.")
    auto_color = record.get("auto_color", False)
    if not isinstance(auto_color, bool):
        raise ValueError("Invalid Auto color setting.")
    exposure, brightness = record["exposure"], record["brightness"]
    vignetting, gradient = record.get("vignetting", True), record.get("gradient", True)
    if not isinstance(exposure, str) or not isinstance(brightness, str):
        raise ValueError("Invalid photo exposure or brightness setting.")
    if not isinstance(vignetting, bool) or not isinstance(gradient, bool):
        raise ValueError("Invalid photo vignetting or gradient setting.")
    return PhotoSettings(
        _decode_profile(record["profile"], directory),
        cast(ExposureMode, exposure),
        cast(BrightnessMode, brightness),
        vignetting,
        gradient,
        _decode_white_balance(record["raw_white_balance"])
        if "raw_white_balance" in record
        else None,
        auto_color,
    )


def _decode_photo_color(value: object) -> PhotoColor:
    record = _object(_object(value).get("color", {}))
    return PhotoColor(_integer(record.get("temperature", 0)), _integer(record.get("tint", 0)))


def _decode_render(value: object, schema_version: int) -> RenderSpec:
    render = _object(value)
    projection = render.get("projection", "TAN")
    if schema_version >= _PROJECTION_SCHEMA_VERSION:
        projection = render["projection"]
    elif projection != "TAN":
        raise ValueError("A non-TAN grid requires project manifest version 5.")
    if projection not in ("TAN", "ZEA") and schema_version < _WIDE_PROJECTION_SCHEMA_VERSION:
        raise ValueError(f"A {projection} grid requires project manifest version 12.")
    if "stretch_limit" in render and schema_version < _STRETCH_SCHEMA_VERSION:
        raise ValueError("A stretch limit requires project manifest version 24.")
    if "shift" in render and schema_version < _COMPOSITION_SCHEMA_VERSION:
        raise ValueError("A shifted grid requires project manifest version 25.")
    shift_x, shift_y = _pair(render.get("shift", [0.0, 0.0]))
    ra, dec = _pair(render["center"])
    width, height = _pair(render["size"])
    crop = None
    if render["crop"] is not None:
        crop = _decode_region(render["crop"])
        if schema_version < _TOP_DOWN_SCHEMA_VERSION:
            # Keep the same sky in the crop now that row 0 is the north edge.
            crop = replace(crop, y=_integer(height) - crop.y - crop.height)
    # The former defaults (128 px, 64 MiB) mean automatic tile size and working memory.
    tile_size: int | None = _integer(render["tile_size"])
    working_bytes: int | None = _integer(render["max_working_bytes"])
    tile_size = None if tile_size == LEGACY_TILE_SIZE else tile_size
    working_bytes = None if working_bytes == LEGACY_WORKING_BYTES else working_bytes
    return RenderSpec(
        (_number(ra), _number(dec)),
        (_integer(width), _integer(height)),
        _number(render["scale_arcsec"]),
        _number(render["rotation_deg"]),
        crop,
        tile_size,
        working_bytes,
        _integer(render["max_output_bytes"]),
        projection=projection,
        panini_distance=_number(render.get("panini_distance", 1.0)),
        stretch_limit=_number(render.get("stretch_limit", DEFAULT_STRETCH_LIMIT)),
        shift=(_number(shift_x), _number(shift_y)),
    )


def _decode_region(value: object) -> Region:
    fields = _object(value)
    return Region(*(_integer(fields[key]) for key in ("x", "y", "width", "height")))


def _decode_refinement(value: object, schema_version: int) -> RefinementSpec | None:
    if value is None:
        return None
    record = _object(value)
    background = record["background"]
    if background not in ("none", "offset", "plane", "auto"):
        raise ValueError("Unknown refinement background model.")
    radius = record["max_shift_px"]
    if schema_version < _ADAPTIVE_SCHEMA_VERSION and (radius is None or background == "auto"):
        raise ValueError("Automatic stellar refinement requires a version 9 manifest.")
    return RefinementSpec(None if radius is None else _number(radius), background)


def _decode_guides(value: object, schema_version: int) -> tuple[Guide, ...]:
    if not isinstance(value, list) or len(value) > _MAX_GUIDES:
        raise ValueError("Invalid preview guides.")
    if value and schema_version < _GUIDES_SCHEMA_VERSION:
        raise ValueError("Preview guides require project manifest version 15.")
    guides = []
    for item in value:
        record = _object(item)
        axis = record["axis"]
        if axis not in ("horizontal", "vertical"):
            raise ValueError("Invalid guide axis.")
        guides.append(Guide(axis, _number(record["position"])))
    return tuple(guides)


def _decode_frame_locks(value: object, schema_version: int) -> frozenset[FrameLock]:
    if not isinstance(value, list) or any(
        not isinstance(field, str) or field not in FRAME_LOCKS for field in value
    ):
        raise ValueError("Invalid automatic framing locks.")
    if value and schema_version < _ADAPTIVE_SCHEMA_VERSION:
        raise ValueError("Automatic framing locks require a version 9 manifest.")
    return frozenset(value)


def _decode_mask(value: object) -> SourceMask | None:
    if value is None:
        return None
    record = _object(value)
    width, height = _pair(record["source_size"])
    source_size = (_integer(width), _integer(height))
    columns, rows = bounded_grid(source_size, MASK_EDGE)
    labels = record["labels"]
    if not isinstance(labels, str) or len(labels) != 4 * ((columns * rows + 2) // 3):
        raise ValueError("Unexpected encoded source mask size.")
    return SourceMask(source_size, b64decode(labels, validate=True))


def _decode_panel(value: object, directory: Path, schema_version: int) -> ProjectPanel:
    record = _object(value)
    mask, wcs = record["sky_mask"], record["wcs_sidecar"]
    suggestion, override, source_mask = None, None, None
    if schema_version >= 2:
        suggestion = record["foreground_suggestion"]
        override = record["foreground_override"]
        source_mask = _decode_mask(record["source_mask"])
        if suggestion not in (None, "mixed", "sky-only", "uncertain"):
            raise ValueError("Unknown foreground suggestion.")
        if override not in (None, "mixed", "sky-only"):
            raise ValueError("Unknown foreground override.")
    include_sky = record["include_sky"] if schema_version >= 3 else True
    if not isinstance(include_sky, bool):
        raise ValueError("Invalid sky-layer selection.")
    optics = _object(record["optics"]) if schema_version >= 4 else {}
    band_override = record["band_override"] if schema_version >= _BAND_SCHEMA_VERSION else None
    if schema_version < _BAND_SCHEMA_VERSION and record.get("band_override") is not None:
        raise ValueError("Sky band overrides require project manifest version 6.")
    if schema_version < _PHOTO_SCHEMA_VERSION and ("photo_profile" in record or "photo_ev" in record):
        raise ValueError("Panel photo settings require project manifest version 10.")
    mask_state = record.get("mask_state")
    if mask_state is not None and schema_version < _WORKFLOW_SCHEMA_VERSION:
        raise ValueError("Sky mask states require project manifest version 16.")
    if mask_state is not None and mask_state not in _MASK_STATES:
        raise ValueError("Unknown sky mask state.")
    lens_group = record.get("lens_group")
    if lens_group is not None and schema_version < _CONTROL_SCHEMA_VERSION:
        raise ValueError("Lens group names require project manifest version 19.")
    halpha = record.get("halpha", False)
    if "halpha" in record and schema_version < _HALPHA_SCHEMA_VERSION:
        raise ValueError("H-alpha panel marks require project manifest version 26.")
    if not isinstance(halpha, bool):
        raise ValueError("Invalid H-alpha panel mark.")

    def optical_value(key: str) -> float | None:
        value = optics.get(key)
        return _number(value) if value is not None else None

    return ProjectPanel(
        _decode_reference(record["source"], directory),
        _number(record["weight"]),
        _decode_reference(mask, directory) if mask is not None else None,
        _decode_reference(wcs, directory) if wcs is not None else None,
        suggestion,
        override,
        source_mask,
        include_sky,
        PanelOptics(
            optical_value("focal_length_mm"),
            optical_value("pixel_size_x_um"),
            optical_value("pixel_size_y_um"),
        ),
        band_override,
        _decode_profile(record["photo_profile"], directory) if "photo_profile" in record else None,
        _number(record.get("photo_ev", 0.0)),
        mask_state,
        lens_group,
        halpha=halpha,
    )


def _has_pattern_anchor(alignment: AlignmentSolution) -> bool:
    return any(
        check.source == "wide-pattern" for frame in alignment.frames for check in frame.anchors
    )


def _anchor_sources(alignment: object) -> set[object]:
    """Anchor sources named in a raw alignment record; malformed parts are left to its decoder."""
    if not isinstance(alignment, dict) or not isinstance(alignment.get("frames"), list):
        return set()
    return {
        check.get("source")
        for frame in alignment["frames"]
        if isinstance(frame, dict) and isinstance(frame.get("anchors"), list)
        for check in frame["anchors"]
        if isinstance(check, dict)
    }


def _has_turns(alignment: object) -> bool:
    """Whether a raw alignment record names turned panels; its decoder checks the rest."""
    panels = alignment.get("panels") if isinstance(alignment, dict) else None
    return isinstance(panels, list) and any(
        isinstance(panel, dict) and "turns" in panel for panel in panels
    )


def _encode_enhancement(
    enhancement: ProjectEnhancement, excluded: Sequence[int]
) -> dict[str, object]:
    settings = enhancement.settings
    return {
        "enabled": enhancement.enabled,
        "bxt": asdict(settings.bxt) if settings.bxt is not None else None,
        "nxt": asdict(settings.nxt) if settings.nxt is not None else None,
        "excluded_panels": list(excluded),
        "tools": enhancement.tools.to_json() if enhancement.tools is not None else None,
    }


def _decode_halpha_settings(value: object) -> HalphaSettings:
    if value is None:
        return HalphaSettings()
    record = _object(value)
    if set(record) != {"strength", "threshold", "star_light"}:
        raise ValueError("Invalid H-alpha settings.")
    return HalphaSettings(
        _integer(record["strength"]),
        _number(record["threshold"]),
        _integer(record["star_light"]),
    )


def _decode_enhancement(
    value: object, panel_count: int
) -> tuple[ProjectEnhancement, frozenset[int]]:
    """The enhancement block and the excluded panel indices; off when the block is absent."""
    if value is None:
        return ProjectEnhancement(), frozenset()
    record = _object(value)
    enabled = record["enabled"]
    if not isinstance(enabled, bool):
        raise ValueError("Invalid RC Astro enhancement switch.")
    excluded = record["excluded_panels"]
    if not isinstance(excluded, list) or any(
        isinstance(i, bool) or not isinstance(i, int) or not 0 <= i < panel_count
        for i in excluded
    ):
        raise ValueError("Invalid RC Astro enhancement panel exclusions.")
    tools = record["tools"]
    return ProjectEnhancement(
        enabled,
        settings_from_json({"bxt": record["bxt"], "nxt": record["nxt"]}),
        EnhancementTools.from_json(tools) if tools is not None else None,
    ), frozenset(excluded)


def _bind_ground_to_alignment(project: MosaicProject) -> MosaicProject:
    """Record the sky alignment on a ground solution saved before that key existed.

    Both were always saved together, so the alignment in the file is the one it was made with.
    """
    ground = project.ground_solution
    if ground is None or ground.alignment_key is not None or project.alignment is None:
        return project
    key = project.alignment.geometry_key()
    return replace(project, ground_solution=replace(ground, alignment_key=key))


def load_project(path: Path) -> MosaicProject:
    with path.open("rb") as stream:
        payload = stream.read(_MAX_MANIFEST_BYTES + 1)
    if len(payload) > _MAX_MANIFEST_BYTES:
        raise ValueError("The project manifest exceeds its size limit.")
    try:
        data = _object(json.loads(payload.decode("utf-8")))
        schema_version = _integer(data["version"])
        if not 1 <= schema_version <= _HALPHA_SCHEMA_VERSION:
            raise ValueError("Unsupported project manifest version.")
        if not isinstance(data["panels"], list):
            raise ValueError("Expected an ordered panel list.")
        filter_name, assume = data["filter_name"], data["assume_surface_brightness"]
        auto_frame = data.get("auto_frame_preview", False)
        if not isinstance(auto_frame, bool):
            raise ValueError("Invalid automatic preview framing setting.")
        if (filter_name is not None and not isinstance(filter_name, str)) or not isinstance(
            assume, bool
        ):
            raise ValueError("Invalid filter or surface brightness declaration.")
        directory = path.absolute().parent
        if schema_version < _PHOTO_SCHEMA_VERSION and "photo" in data:
            raise ValueError("Photo settings require project manifest version 10.")
        if schema_version < _ALIGNMENT_SCHEMA_VERSION and "alignment" in data:
            raise ValueError("An alignment solution requires project manifest version 11.")
        workflow = data.get("workflow", "simple")
        if "workflow" in data and schema_version < _WORKFLOW_SCHEMA_VERSION:
            raise ValueError("A working mode requires project manifest version 16.")
        if workflow not in _WORKFLOWS:
            raise ValueError("Unknown working mode.")
        if "ground_solution" in data and schema_version < _GROUND_SCHEMA_VERSION:
            raise ValueError("A ground solution requires project manifest version 17.")
        if "ground_offset" in data and schema_version < _GROUND_OFFSET_SCHEMA_VERSION:
            raise ValueError("A ground offset requires project manifest version 18.")
        if "control_pairs" in data and schema_version < _CONTROL_SCHEMA_VERSION:
            raise ValueError("Control points require project manifest version 19.")
        if schema_version < _PATTERN_ANCHOR_SCHEMA_VERSION and "wide-pattern" in _anchor_sources(
            data.get("alignment")
        ):
            raise ValueError("Star pattern anchors require project manifest version 20.")
        if schema_version < _HALPHA_SCHEMA_VERSION and _has_turns(data.get("alignment")):
            raise ValueError("Turned panels require project manifest version 26.")
        if "halpha" in data and schema_version < _HALPHA_SCHEMA_VERSION:
            raise ValueError("H-alpha settings require project manifest version 26.")
        if "enhancement" in data and schema_version < _ENHANCEMENT_SCHEMA_VERSION:
            raise ValueError("RC Astro enhancement requires project manifest version 21.")
        enhancement, excluded = _decode_enhancement(data.get("enhancement"), len(data["panels"]))
        lines = data.get("straighten_lines", [])
        if not isinstance(lines, list) or len(lines) > MAX_LINES:
            raise ValueError("Invalid straighten lines.")
        if "straighten_lines" in data and schema_version < _COMPOSITION_SCHEMA_VERSION:
            raise ValueError("Straighten lines require project manifest version 25.")
        control = data.get("control_pairs", [])
        if not isinstance(control, list):
            raise ValueError("Expected a control pair list.")
        has_legacy_2d = (
            data.get("foreground") is not None or data.get("composition") is not None
        )
        load_notes: tuple[str, ...] = ()
        if has_legacy_2d:
            if workflow == "simple":
                workflow = "sky-ground"
            load_notes = (
                "This project's 2D foreground alignment and placement are no longer supported "
                "and were dropped; align the ground again with Align in Sky + Ground mode.",
            )
        project = MosaicProject(
            tuple(
                replace(panel, enhance=False) if index in excluded else panel
                for index, panel in enumerate(
                    _decode_panel(record, directory, schema_version)
                    for record in data["panels"]
                )
            ),
            _decode_render(data["render"], schema_version),
            filter_name,
            assume,
            _decode_refinement(data["refinement"], schema_version),
            auto_frame_preview=auto_frame,
            frame_locks=_decode_frame_locks(data.get("frame_locks", []), schema_version),
            photo_settings=(
                _decode_photo(data["photo"], directory, schema_version)
                if schema_version >= _PHOTO_SCHEMA_VERSION else PhotoSettings()
            ),
            photo_color=(
                _decode_photo_color(data["photo"])
                if schema_version >= _COLOR_SCHEMA_VERSION else NEUTRAL_COLOR
            ),
            alignment=(
                AlignmentSolution.from_json(data["alignment"], len(data["panels"]))
                if "alignment" in data else None
            ),
            guides=_decode_guides(data.get("guides", []), schema_version),
            straighten_lines=tuple(StraightenLine.from_json(item) for item in lines),
            workflow=workflow,
            ground_solution=(
                GroundSolution.from_json(data["ground_solution"], len(data["panels"]))
                if "ground_solution" in data else None
            ),
            ground_offset=_decode_ground_offset(data.get("ground_offset")),
            control_pairs=tuple(ControlPair.from_json(item) for item in control),
            enhancement=enhancement,
            halpha=_decode_halpha_settings(data.get("halpha")),
            load_notes=load_notes,
        )
        project.validate()
        return _bind_ground_to_alignment(project)
    except (KeyError, ValueError, OverflowError, RecursionError) as error:
        raise ValueError(f"Invalid project manifest: {error}") from error

"""Project-level RC Astro enhancement: which panels are enhanced, their entries, the build.

Stage R9.3. The project's ``enhancement`` block (manifest version 21) holds the settings and
the CLI and model versions its entries were last built with. From those and each panel's
source, role, photo profile and mask this module derives the panel's entry key, opens the
entries for a render or an Align run, and builds the missing ones with the user's CLI.

Keys never need the CLI: a project opened on a computer without RC Astro still finds its
entries in the cache, and reports the panels whose entries are missing.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable, Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field, replace
from hashlib import sha256
from pathlib import Path
from typing import TYPE_CHECKING, Literal

import numpy as np
from numpy.typing import NDArray

from astromosaic.core import Region, SourceFingerprint
from astromosaic.core.job import DEFAULT_JOB_CONTEXT, JobContext
from astromosaic.core.masks import FOREGROUND, SourceMask
from astromosaic.core.raw import RawWhiteBalance
from astromosaic.external.rc_astro import (
    RcAstroSetup,
    RcAstroUnavailable,
    RcAstroUnlicensed,
    find_executable,
    probe,
    product_ml_version,
    run_product,
)
from astromosaic.io import PanelSource, open_panel
from astromosaic.pipeline.enhancement import (
    PROGRESS_SCALE,
    EnhancedRaster,
    EnhancementCache,
    EnhancementSettings,
    EnhancementTools,
    ProductRunner,
    default_enhancement_cache,
    enhance_panel,
    entry_key,
    sub_context,
)
from astromosaic.pipeline.photo_color import resolve_photo_profile

if TYPE_CHECKING:
    from astromosaic.storage.project import MosaicProject, ProjectPanel

_LOG = logging.getLogger(__name__)


class EnhancementMissing(ValueError):
    """Enhanced panels whose cache entries are missing, so an export cannot run."""

    def __init__(self, panels: Sequence[str]) -> None:
        self.panels = tuple(panels)
        super().__init__(
            "RC Astro enhancement is on, but these panels have no enhanced copy: "
            f"{', '.join(self.panels)}. Run the Enhance tab with the RC Astro CLI installed, "
            "or turn enhancement off."
        )


@dataclass(frozen=True, slots=True)
class PanelEnhancement:
    """How one panel is enhanced: its effective settings, BXT mask and entry key."""

    index: int
    settings: EnhancementSettings  # the project settings without the products it cannot take
    ground: SourceMask | None  # the mask whose ground BXT leaves alone; None: whole frame
    linear: bool
    key: str | None  # None until the project records the tool versions of a build


def samples_linear(source: PanelSource, panel: ProjectPanel, project: MosaicProject) -> bool:
    """Whether the panel's stored samples are linear, which BlurXTerminator needs.

    Photo panels follow their resolved profile (only an assigned ``linear-srgb`` is linear).
    Other panels are linear unless their samples are sRGB-encoded or carry an unsupported ICC
    profile, the samples scientific rendering refuses.
    """
    descriptor, metadata = source.descriptor, source.photo_metadata
    encoded = descriptor.icc_encoding is not None or (
        metadata is not None and metadata.uint16_rgb and metadata.exif_srgb
    )
    if metadata is None or not metadata.uint16_rgb:
        return not encoded
    try:
        color = resolve_photo_profile(source, panel.photo_profile, project.photo_settings.profile)
    except ValueError:
        return not encoded
    return color.method == "linear-srgb"


def _ground_mask(panel: ProjectPanel) -> SourceMask | None:
    mask = panel.source_mask
    if mask is not None and FOREGROUND in mask.labels:
        return mask
    return None


def _ground_fingerprint(
    panel: ProjectPanel, ground: SourceMask | None, source: PanelSource
) -> str | None:
    """What limits BXT and the valid pixels: the edited mask's labels or an attached FITS mask.

    The attached mask is keyed by the file the reader opened, so an edit on disk changes the key.
    """
    parts = []
    if ground is not None:
        width, height = ground.source_size
        parts.append(f"mask:{width}x{height}:{sha256(ground.labels).hexdigest()}")
    if panel.sky_mask is not None:
        live = source.sky_mask_fingerprint
        fingerprint = live if isinstance(live, SourceFingerprint) else panel.sky_mask.fingerprint
        parts.append(
            f"fits:{panel.sky_mask.path.name}:{fingerprint.size_bytes}:{fingerprint.modified_ns}"
        )
    return "|".join(parts) or None


def open_raw(
    panel: ProjectPanel, max_tile_bytes: int, white_balance: RawWhiteBalance | None = None
) -> AbstractContextManager[PanelSource]:
    """The reader an entry is built from and wrapped around: the file with its FITS mask.

    An attached FITS sky mask is applied by the reader itself, so the entry keeps that
    validity; an edited mask is a selection applied afterwards, so the entry is full frame.
    """
    supplied = panel.sky_mask.path if panel.sky_mask is not None else None
    return open_panel(
        panel.source.path,
        max_tile_bytes=max_tile_bytes,
        sky_mask=supplied,
        raw_white_balance=white_balance,
    )


def plan_panel(project: MosaicProject, index: int, source: PanelSource) -> PanelEnhancement | None:
    """The panel's enhancement, or ``None`` when it is off, excluded or no product applies.

    ``source`` is the panel's raw reader (``open_raw``).
    """
    enhancement = project.enhancement
    panel = project.panels[index]
    if not enhancement.enabled or not panel.enhance:
        return None
    settings = enhancement.settings
    linear = samples_linear(source, panel, project)
    if settings.bxt is not None and (not linear or panel.role == "ground"):
        # BXT needs linear samples and is trained on sky; ground-only panels never get it.
        settings = replace(settings, bxt=None)
    if not settings.products:
        return None
    ground = _ground_mask(panel) if settings.bxt is not None and settings.bxt.sky_only else None
    key = None
    tools = enhancement.tools
    metadata = source.photo_metadata
    if tools is not None and all(product in tools.versions() for product in settings.products):
        key = entry_key(
            panel.source.path,
            source.descriptor,
            settings=settings,
            cli_version=tools.cli_version,
            ml_versions=tools.versions(),
            ground_fingerprint=_ground_fingerprint(panel, ground, source),
            raw_settings=metadata.raw.settings if metadata and metadata.raw else None,
        )
    return PanelEnhancement(index, settings, ground, linear, key)


def resolve_enhancements(
    project: MosaicProject,
    indices: Iterable[int],
    context: JobContext = DEFAULT_JOB_CONTEXT,
    *,
    required: bool,
    cache: EnhancementCache | None = None,
    max_tile_bytes: int = 32 * 1024**2,
) -> dict[int, EnhancedRaster]:
    """The open entries of the enhanced panels among ``indices``, by project index.

    A missing entry raises ``EnhancementMissing`` when ``required`` (exports); otherwise the
    panel stays plain and a warning is logged (previews). Panels that are not enhanced are
    left out.
    """
    if not project.enhancement.enabled:
        return {}
    cache = cache if cache is not None else default_enhancement_cache()
    balance = project.photo_settings.raw_white_balance
    found: dict[int, EnhancedRaster] = {}
    missing: list[str] = []
    for index in indices:
        context.check_cancelled()
        panel = project.panels[index]
        with open_raw(panel, max_tile_bytes, balance) as raw:
            plan = plan_panel(project, index, raw)
        if plan is None:
            continue
        raster = cache.open(plan.key) if cache is not None and plan.key is not None else None
        if raster is None:
            missing.append(f"{index + 1} ({panel.source.path.name})")
            continue
        found[index] = raster
    if missing:
        if required:
            raise EnhancementMissing(missing)
        _LOG.warning("Showing plain panels without enhanced copies: %s", ", ".join(missing))
    return found


def missing_enhancements(
    project: MosaicProject,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    *,
    cache: EnhancementCache | None = None,
) -> list[int]:
    """Project indices of enhanced panels without a usable entry (the *Missing* badge)."""
    if not project.enhancement.enabled:
        return []
    cache = cache if cache is not None else default_enhancement_cache()
    balance = project.photo_settings.raw_white_balance
    result = []
    for index, panel in enumerate(project.panels):
        context.check_cancelled()
        with open_raw(panel, 32 * 1024**2, balance) as raw:
            plan = plan_panel(project, index, raw)
        if plan is None:
            continue
        if cache is None or plan.key is None or not cache.is_complete(plan.key):
            result.append(index)
    return result


def current_tools(setup: RcAstroSetup, settings: EnhancementSettings) -> EnhancementTools:
    """The installed CLI and model versions for the enabled products; checks the licenses."""
    licensed = {key: info.licensed for key, info in setup.products.items()}
    for product in settings.products:
        if not licensed.get(product, False):
            raise RcAstroUnlicensed(product, setup.activation_url)
    versions = tuple(
        sorted((product, product_ml_version(setup, product)) for product in settings.products)
    )
    return EnhancementTools(setup.cli_version, versions)


@dataclass(frozen=True, slots=True)
class EnhanceReport:
    built: tuple[int, ...]  # project indices whose entries this run wrote
    reused: tuple[int, ...]  # entries already in the cache
    seconds: Mapping[int, Mapping[str, float]]
    # RC Astro warnings of the entries this run built, by project index.
    warnings: Mapping[int, tuple[str, ...]] = field(default_factory=dict)


def _ground_reader(mask: SourceMask) -> Callable[[Region], NDArray[np.bool_]]:
    def ground(region: Region) -> NDArray[np.bool_]:
        return np.asarray(mask.read_labels(region) == FOREGROUND)

    return ground


def enhance_project(
    project: MosaicProject,
    setup: RcAstroSetup,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    *,
    cache: EnhancementCache | None = None,
    indices: Sequence[int] | None = None,
    device: str | None = None,
    tools: EnhancementTools | None = None,
    runner: ProductRunner = run_product,
    max_tile_bytes: int = 32 * 1024**2,
) -> tuple[MosaicProject, EnhanceReport]:
    """Build the missing entries of the enhanced panels and record the tool versions.

    Returns the project with ``enhancement.tools`` set to the versions used. When they differ
    from the recorded ones every key changes, so all panels are rebuilt and the alignment
    becomes stale. ``tools`` skips the version query (tests).
    """
    enhancement = project.enhancement
    if not enhancement.enabled:
        raise ValueError("Turn RC Astro enhancement on before enhancing panels.")
    cache = cache if cache is not None else default_enhancement_cache()
    if cache is None:
        raise ValueError("The enhancement cache is turned off.")
    tools = tools if tools is not None else current_tools(setup, enhancement.settings)
    updated = replace(project, enhancement=replace(enhancement, tools=tools))
    balance = project.photo_settings.raw_white_balance
    chosen = range(len(project.panels)) if indices is None else indices
    built: list[int] = []
    reused: list[int] = []
    seconds: dict[int, Mapping[str, float]] = {}
    warnings: dict[int, tuple[str, ...]] = {}
    keep: set[str] = set()
    count = len(chosen)
    for done, index in enumerate(chosen):
        context.check_cancelled()
        panel = updated.panels[index]
        label = f"Panel {index + 1} ({panel.source.path.name})"
        with open_raw(panel, max_tile_bytes, balance) as raw:
            plan = plan_panel(updated, index, raw)
            if plan is not None and plan.key is not None:
                keep.add(plan.key)
            if plan is None or plan.key is None or cache.is_complete(plan.key):
                if plan is not None and plan.key is not None:
                    reused.append(index)
                if context.on_progress is not None:
                    context.on_progress(round(PROGRESS_SCALE * (done + 1) / count), PROGRESS_SCALE)
                continue
            if context.on_stage is not None:
                context.on_stage(f"{label} · starting")
            raster = enhance_panel(
                raw,
                key=plan.key,
                cache=cache,
                settings=plan.settings,
                setup=setup,
                ml_versions=tools.versions(),
                linear=plan.linear,
                ground=_ground_reader(plan.ground) if plan.ground is not None else None,
                device=device,
                runner=runner,
                context=sub_context(context, done / count, 1 / count, stage_prefix=label),
            )
            seconds[index] = dict(raster.record.seconds)
            if raster.record.warnings:
                warnings[index] = tuple(raster.record.warnings)
            built.append(index)
            del raster
        if context.on_progress is not None:
            context.on_progress(round(PROGRESS_SCALE * (done + 1) / count), PROGRESS_SCALE)
    # A subset run must not evict the entries of the enhanced panels it did not visit.
    chosen_set = set(chosen)
    for index, panel in enumerate(updated.panels):
        if index in chosen_set or not panel.enhance:
            continue
        context.check_cancelled()
        with open_raw(panel, max_tile_bytes, balance) as raw:
            plan = plan_panel(updated, index, raw)
        if plan is not None and plan.key is not None:
            keep.add(plan.key)
    cache.trim(frozenset(keep))
    return updated, EnhanceReport(tuple(built), tuple(reused), seconds, warnings)


@dataclass(frozen=True, slots=True)
class PanelEnhancementState:
    """What the desktop shows for one panel: its badge, products and cache cost."""

    index: int
    status: Literal["enhanced", "missing", "off"]
    products: tuple[str, ...]  # the products that run on this panel
    bxt_note: str | None  # why requested BlurXTerminator does not run here
    entry_bytes: int  # estimated size of the panel's cache entry


def panel_enhancement_states(
    project: MosaicProject,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    *,
    cache: EnhancementCache | None = None,
) -> list[PanelEnhancementState]:
    """The enhancement state of every panel, for the badges and the Enhance Panels dialog.

    Evaluates the project as given: pass a copy with ``enabled=True`` and new settings to
    preview what a run would do. ``off`` covers disabled projects, excluded panels and
    panels no product applies to.
    """
    cache = cache if cache is not None else default_enhancement_cache()
    balance = project.photo_settings.raw_white_balance
    states: list[PanelEnhancementState] = []
    requested = project.enhancement.settings.bxt is not None
    for index, panel in enumerate(project.panels):
        context.check_cancelled()
        with open_raw(panel, 32 * 1024**2, balance) as raw:
            plan = plan_panel(project, index, raw)
            descriptor = raw.descriptor
            linear = samples_linear(raw, panel, project)
        note = None
        if requested and (plan is None or plan.settings.bxt is None):
            if panel.role == "ground":
                note = "BlurXTerminator skips ground-only panels."
            elif not linear:
                note = "BlurXTerminator needs linear data; this panel's samples are stretched."
        channels = 3 if descriptor.channel_layout == "rgb" else 1
        size = descriptor.width * descriptor.height * (4 * channels + 1)
        if plan is None:
            states.append(PanelEnhancementState(index, "off", (), note, 0))
            continue
        done = cache is not None and plan.key is not None and cache.is_complete(plan.key)
        states.append(
            PanelEnhancementState(
                index, "enhanced" if done else "missing", plan.settings.products, note, size
            )
        )
    return states


def ensure_enhancements(
    project: MosaicProject,
    context: JobContext = DEFAULT_JOB_CONTEXT,
    *,
    executable: Path | None = None,
    device: str | None = None,
    cache: EnhancementCache | None = None,
) -> tuple[MosaicProject, EnhanceReport | None]:
    """Build the missing entries before an export or the guided flow (R9.4).

    Returns the project with the tool versions of the build recorded, and the report; the
    report is ``None`` when enhancement is off, nothing is missing, or no usable CLI exists.
    Without a CLI the project comes back unchanged, so the export refuses and names the
    panels (``EnhancementMissing``). Tool versions that differ from the recorded ones change
    every key and make the saved alignment stale, so they are refused here: the user runs
    ``project enhance`` and Align again.
    """
    if not project.enhancement.enabled:
        return project, None
    if not missing_enhancements(project, context, cache=cache):
        return project, None
    found = find_executable(executable)
    if found is None:
        return project, None
    try:
        setup = probe(found)
    except RcAstroUnavailable:
        return project, None
    tools = current_tools(setup, project.enhancement.settings)
    recorded = project.enhancement.tools
    if recorded is not None:
        known = recorded.versions()
        current = tools.versions()
        if recorded.cli_version != tools.cli_version or any(
            product in known and known[product] != ml for product, ml in current.items()
        ):
            raise ValueError(
                "The RC Astro CLI or model versions changed since the enhanced copies were "
                "built. Run 'astromosaic project enhance' and Align again."
            )
        # A product added since the last build is not a version change: keep the recorded
        # versions of the others and add the new one.
        merged = {**known, **current}
        tools = EnhancementTools(tools.cli_version, tuple(sorted(merged.items())))
    # All panels, not only the missing ones: entries already built are reused, and the
    # cache trim keeps the keys of every enhanced panel.
    return enhance_project(project, setup, context, cache=cache, device=device, tools=tools)


def enhancement_summary(project: MosaicProject) -> dict[str, object]:
    """The export record's enhancement block: products, settings, versions, enhanced panels."""
    enhancement = project.enhancement
    summary: dict[str, object] = {"enabled": enhancement.enabled}
    if not enhancement.enabled:
        return summary
    balance = project.photo_settings.raw_white_balance
    panels: list[int] = []
    products: set[str] = set()
    for index, panel in enumerate(project.panels):
        with open_raw(panel, 32 * 1024**2, balance) as raw:
            plan = plan_panel(project, index, raw)
        if plan is not None:
            panels.append(index + 1)
            products.update(plan.settings.products)
    summary["settings"] = json.loads(enhancement.settings.canonical())
    summary["products"] = [product for product in ("bxt", "nxt") if product in products]
    summary["panels"] = panels
    if enhancement.tools is not None:
        summary["tools"] = enhancement.tools.to_json()
    return summary


def wrap_for(raster: EnhancedRaster | None) -> Callable[[PanelSource], PanelSource] | None:
    """The ``open_panel`` enhancement argument for an optional entry."""
    return raster.wrap if raster is not None else None


__all__ = [
    "EnhanceReport",
    "EnhancementMissing",
    "PanelEnhancement",
    "PanelEnhancementState",
    "current_tools",
    "enhance_project",
    "enhancement_summary",
    "ensure_enhancements",
    "missing_enhancements",
    "open_raw",
    "plan_panel",
    "panel_enhancement_states",
    "resolve_enhancements",
    "samples_linear",
    "wrap_for",
]

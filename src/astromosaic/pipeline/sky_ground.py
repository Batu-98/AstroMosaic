"""The Sky + Ground working mode: mode detection and automatic masks for a project."""

from collections.abc import Callable, Iterable, Mapping
from dataclasses import replace

from astromosaic.core import Tile
from astromosaic.core.job import JobContext
from astromosaic.core.masks import MASK_EDGE, Workflow
from astromosaic.io import open_panel
from astromosaic.pipeline.masking import read_thumbnail
from astromosaic.pipeline.peak_shape import glint_peaks
from astromosaic.pipeline.sky_ground_mask import MaskEstimate, estimate_mask, peak_cells
from astromosaic.storage.project import MosaicProject, ProjectPanel


def panel_thumbnail(
    panel: ProjectPanel, edge: int, budget: int, context: JobContext
) -> tuple[Tile, tuple[int, int]]:
    """A bounded thumbnail of the panel's source and the source size."""
    context.check_cancelled()
    with open_panel(panel.source.path, max_tile_bytes=budget) as source:
        descriptor = source.descriptor
        if descriptor.fingerprint != panel.source.fingerprint:
            raise ValueError(f"Source file changed: {panel.source.path.name}")
        return read_thumbnail(source, edge, budget, context), (descriptor.width, descriptor.height)


def panel_mask_estimate(
    panel: ProjectPanel, budget: int, context: JobContext
) -> tuple[Tile, tuple[int, int], MaskEstimate]:
    """The panel's mask thumbnail, source size and automatic mask estimate.

    Peaks of the thumbnail that are too wide on the source to be stars (glints on lit
    foliage) do not count as stars.
    """
    context.check_cancelled()
    with open_panel(panel.source.path, max_tile_bytes=budget) as source:
        descriptor = source.descriptor
        if descriptor.fingerprint != panel.source.fingerprint:
            raise ValueError(f"Source file changed: {panel.source.path.name}")
        thumb = read_thumbnail(source, MASK_EDGE, budget, context)
        glints, checked = glint_peaks(
            source, peak_cells(thumb.pixels, thumb.valid), budget, context
        )
    size = (descriptor.width, descriptor.height)
    estimate = estimate_mask(thumb, size, context, glints=glints)
    return thumb, size, replace(estimate, glints_unchecked=not checked)


def detect_workflow(project: MosaicProject) -> Workflow:
    return "sky-ground" if any(panel.role != "sky" for panel in project.panels) else "simple"


def is_manual_sky(panel: ProjectPanel) -> bool:
    """True for a panel the user set to Sky by hand; it keeps no automatic mask."""
    return panel.role == "sky" and panel.role_manual


def needs_auto_mask(panel: ProjectPanel) -> bool:
    """True when the panel needs a mask and has none the user made or attached.

    An H-alpha panel has the role Sky, but its trees must not reach the layer either.
    """
    return (
        (panel.role != "sky" or (panel.halpha and panel.foreground_tag in ("mixed", "uncertain")))
        and panel.sky_mask is None
        and (panel.source_mask is None or panel.mask_state in ("auto", "review"))
    )


def needs_estimate(panel: ProjectPanel) -> bool:
    """True when the panel needs an automatic mask or its role was never detected."""
    undetected = (
        panel.include_sky
        and panel.foreground_override is None
        and panel.foreground_suggestion is None
        and panel.source_mask is None
        and panel.sky_mask is None
    )
    return undetected or needs_auto_mask(panel)


def may_hide_ground(panel: ProjectPanel) -> bool:
    """True for a panel that is Sky only because a quick check of a small thumbnail said so.

    That check looks for one dark horizon and misses ground such as lit trees. In Sky + Ground
    mode the mask estimate decides, or the missed ground would follow the stars and double.
    """
    return (
        panel.role == "sky"
        and not panel.role_manual
        and panel.source_mask is None
        and panel.sky_mask is None
    )


def estimate_panel_masks(
    project: MosaicProject,
    indices: Iterable[int],
    context: JobContext,
    on_thumbnail: Callable[[int, Tile], None] | None = None,
) -> tuple[dict[int, MaskEstimate], tuple[str, ...]]:
    """Estimate a mask for each listed panel; unreadable panels become problem lines.

    ``on_thumbnail`` sees each thumbnail the estimate read, so callers can show it.
    """
    selected = list(indices)
    budget = project.render.working_bytes
    estimates: dict[int, MaskEstimate] = {}
    problems: list[str] = []
    quiet = JobContext(context.is_cancelled)
    for done, index in enumerate(selected, start=1):
        panel = project.panels[index]
        try:
            thumb, _, estimates[index] = panel_mask_estimate(panel, budget, quiet)
            if on_thumbnail is not None:
                on_thumbnail(index, thumb)
            if estimates[index].glints_unchecked and estimates[index].mask is not None:
                problems.append(
                    f"{panel.source.path.name}: too few measurable stars to tell glints "
                    "from stars; check the mask."
                )
        except (OSError, ValueError) as error:
            problems.append(f"{panel.source.path.name}: {error}")
        if context.on_progress is not None:
            context.on_progress(done, len(selected))
    context.check_cancelled()
    return estimates, tuple(problems)


def apply_mask_estimates(
    project: MosaicProject, estimates: Mapping[int, MaskEstimate]
) -> MosaicProject:
    """Record the suggestions and fill the masks of panels that need an automatic one."""
    panels = list(project.panels)
    for index, estimate in estimates.items():
        panel = replace(panels[index], foreground_suggestion=estimate.suggestion)
        if needs_auto_mask(panel):
            panel = replace(panel, source_mask=estimate.mask, mask_state=estimate.state)
            if estimate.mask is None:
                panel = replace(panel, mask_state=None)
        panels[index] = panel
    return replace(project, panels=tuple(panels))

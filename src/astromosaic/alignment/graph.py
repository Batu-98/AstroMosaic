"""Build the R2 panel graph of a saved project from star links alone."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from itertools import combinations
from time import perf_counter

from astromosaic.alignment.features import StarList, detect_stars
from astromosaic.alignment.links import PairLink, match_pair
from astromosaic.astrometry.hints import read_optics
from astromosaic.astrometry.registration import components
from astromosaic.core.job import JobContext
from astromosaic.geometry.camera import LensIntrinsics, LensProjection
from astromosaic.storage.project import MosaicProject, open_project_sky_panel

# Panels whose focal lengths in pixels differ by less than this share a lens group.
_FOCAL_GROUP_TOLERANCE = 0.01


@dataclass(frozen=True, slots=True)
class PanelFeatures:
    index: int
    status: str  # "detected" or the reason the panel was skipped
    stars: StarList | None = None
    lens: LensIntrinsics | None = None
    seconds: float = 0.0

    @property
    def sky_fraction(self) -> float:
        if self.stars is None:
            return 0.0
        return self.stars.valid_pixels / (self.stars.width * self.stars.height)


@dataclass(frozen=True, slots=True)
class PanelGraph:
    panels: tuple[PanelFeatures, ...]
    links: tuple[PairLink, ...]
    components: tuple[tuple[int, ...], ...]  # project panel indices, linked panels only
    detect_seconds: float
    match_seconds: float

    @property
    def accepted(self) -> tuple[PairLink, ...]:
        return tuple(link for link in self.links if link.accepted)


def panel_lens(
    width: int,
    height: int,
    focal_mm: float | None,
    pixel_um: float | None,
    projection: LensProjection,
) -> LensIntrinsics | None:
    if focal_mm is None or pixel_um is None:
        return None
    return LensIntrinsics(width, height, focal_mm / pixel_um * 1000, projection)


def _same_group(first: LensIntrinsics, second: LensIntrinsics) -> bool:
    return (first.width, first.height, first.projection) == (
        second.width,
        second.height,
        second.projection,
    ) and abs(first.focal_px / second.focal_px - 1) < _FOCAL_GROUP_TOLERANCE


def build_panel_graph(
    project: MosaicProject,
    max_working_bytes: int,
    context: JobContext,
    *,
    projection: LensProjection = "rectilinear",
    on_stage: Callable[[str], None] | None = None,
) -> PanelGraph:
    """Detect stars on every sky panel and link each pair within a lens group.

    No plate solution or prior placement is used, so every pair is tried; this
    keeps the result an independent check of any existing solves.
    """
    started = perf_counter()
    features: list[PanelFeatures] = []
    sky = set(project.sky_indices())
    for index, panel in enumerate(project.panels):
        context.check_cancelled()
        if index not in sky:
            features.append(PanelFeatures(index, "no sky"))
            continue
        if on_stage is not None:
            on_stage(f"Detecting stars in panel {index + 1}")
        begin = perf_counter()
        try:
            with open_project_sky_panel(panel, max_working_bytes, context) as source:
                optics = read_optics(source.header).with_overrides(panel.optics)
                descriptor = source.descriptor
                lens = panel_lens(
                    descriptor.width,
                    descriptor.height,
                    optics.focal_length_mm,
                    optics.pixel_size_x_um,
                    projection,
                )
                if lens is None:
                    features.append(PanelFeatures(index, "missing focal length or pixel size"))
                    continue
                stars = detect_stars(source, max_working_bytes, context)
        except ValueError as error:
            features.append(PanelFeatures(index, str(error)))
            continue
        features.append(PanelFeatures(index, "detected", stars, lens, perf_counter() - begin))
    detected = perf_counter()

    links: list[PairLink] = []
    usable = [item for item in features if item.stars is not None and item.lens is not None]
    for first, second in combinations(usable, 2):
        context.check_cancelled()
        assert first.lens is not None and second.lens is not None
        assert first.stars is not None and second.stars is not None
        if not _same_group(first.lens, second.lens):
            continue
        if on_stage is not None:
            on_stage(f"Matching panels {first.index + 1} and {second.index + 1}")
        links.append(match_pair(first.index, second.index, first.stars, second.stars, first.lens))

    linked = sorted({i for link in links if link.accepted for i in (link.left, link.right)})
    position = {panel: n for n, panel in enumerate(linked)}
    groups = components(
        len(linked),
        [(position[link.left], position[link.right]) for link in links if link.accepted],
    )
    return PanelGraph(
        tuple(features),
        tuple(links),
        tuple(tuple(linked[n] for n in group) for group in groups),
        detected - started,
        perf_counter() - detected,
    )


def graph_report(graph: PanelGraph) -> dict[str, object]:
    """JSON-ready report with one-based panel numbers."""

    def rounded(value: float | None, digits: int = 3) -> float | None:
        return None if value is None else round(value, digits)

    unlinked = [
        item.index + 1
        for item in graph.panels
        if item.status == "detected" and not any(item.index in group for group in graph.components)
    ]
    return {
        "panels": [
            {
                "panel": item.index + 1,
                "status": item.status,
                "stars": 0 if item.stars is None else len(item.stars),
                "sky_fraction": rounded(item.sky_fraction),
                "focal_px": None if item.lens is None else rounded(item.lens.focal_px, 1),
                "seconds": rounded(item.seconds, 2),
            }
            for item in graph.panels
        ],
        "links": [
            {
                "panels": [link.left + 1, link.right + 1],
                "accepted": link.accepted,
                "reason": link.reason,
                "inliers": link.inliers,
                "expected_chance": rounded(link.expected_chance, 1),
                "triangle_matches": link.triangle_matches,
                "residual_p50_px": rounded(link.residual_p50_px),
                "residual_p95_px": rounded(link.residual_p95_px),
                "overlap_fraction": rounded(link.overlap_fraction),
                "spread": rounded(link.spread),
                "rotation_deg": rounded(link.angle_deg),
                "rotation_vector": None
                if link.rotation_vector is None
                else [round(value, 9) for value in link.rotation_vector],
                "focal_scale": rounded(link.focal_scale, 4),
                "k1": rounded(link.k1, 4),
            }
            for link in graph.links
        ],
        "components": [[index + 1 for index in group] for group in graph.components],
        "unlinked_panels": unlinked,
        "seconds": {
            "detect": rounded(graph.detect_seconds, 2),
            "match": rounded(graph.match_seconds, 2),
        },
    }

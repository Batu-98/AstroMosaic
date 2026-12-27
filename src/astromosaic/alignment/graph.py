"""Build the R2 panel graph of a saved project from star links alone."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations
from time import perf_counter
from typing import cast

import numpy as np
import sep
from numpy.typing import NDArray
from scipy.spatial.transform import Rotation

from astromosaic.alignment.control_points import ControlPair, manual_sky_link, pair_points
from astromosaic.alignment.features import (
    DEFAULT_STAR_LIMIT,
    STAR_LIST,
    StarList,
    detect_stars,
    detection_tile,
)
from astromosaic.alignment.links import PairLink, match_pair
from astromosaic.alignment.turns import turn_points, turned_lens, turned_stars
from astromosaic.astrometry.hints import read_optics
from astromosaic.astrometry.registration import components
from astromosaic.core.job import JobContext
from astromosaic.core.masks import SourceMask
from astromosaic.core.step_counts import record_step
from astromosaic.geometry.camera import LensIntrinsics, LensProjection
from astromosaic.io import develop_raw_panels
from astromosaic.io.raw_source import development_bytes
from astromosaic.pipeline.enhancement import EnhancedRaster
from astromosaic.pipeline.panel_pool import PanelPool, Waiting, panel_pool
from astromosaic.pipeline.panel_steps import mask_inputs, pixels_inputs
from astromosaic.pipeline.step_store import Inputs, default_step_store
from astromosaic.storage.project import MosaicProject, ProjectPanel, open_project_sky_panel

# Panels whose focal lengths in pixels differ by less than this share a lens group.
_FOCAL_GROUP_TOLERANCE = 0.01
# Pairs in one component are tried only when the composed rotations predict this overlap.
_MIN_PREDICTED_OVERLAP = 0.02
_OVERLAP_GRID = 24
# A shared group lens needs this many links that each refined their own lens.
_GROUP_LENS_LINKS = 3
_GROUP_LENS_INLIERS = 100
# Less work than this is done before the first process could take it (about 0.5 s).
MIN_PROCESS_PIXELS = 20_000_000
_MIN_PROCESS_PAIRS = 6

FloatArray = NDArray[np.float64]


@dataclass(frozen=True, slots=True)
class PanelFeatures:
    """A panel's stars and lens, in the pixels of its file after ``turns`` quarter turns."""

    index: int
    status: str  # "detected" or the reason the panel was skipped
    stars: StarList | None = None
    lens: LensIntrinsics | None = None
    seconds: float = 0.0
    focal_mm: float | None = None  # as given in the project or the file
    turns: int = 0  # to the orientation of the lens group (see ``turn_minority``)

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
    skipped_pairs: int = 0  # pairs predicted not to overlap within one component
    # Lens per panel index used for the final links (the shared group lens when fitted).
    lenses: Mapping[int, LensIntrinsics] = field(default_factory=dict)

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


def lens_groups(
    features: Sequence[PanelFeatures], names: Mapping[int, str] | None = None
) -> list[list[PanelFeatures]]:
    """Detected panels by lens group: named groups, else image size and focal length."""
    names = names or {}
    groups: list[list[PanelFeatures]] = []
    for item in features:
        if item.stars is None or item.lens is None:
            continue
        for group in groups:
            first = cast(LensIntrinsics, group[0].lens)
            same_name = names.get(group[0].index) == names.get(item.index)
            named = item.index in names and (first.width, first.height, first.projection) == (
                item.lens.width,
                item.lens.height,
                item.lens.projection,
            )
            if same_name and (named or _same_group(first, item.lens)):
                group.append(item)
                break
        else:
            groups.append([item])
    return groups


def turn_minority(
    features: Sequence[PanelFeatures], names: Mapping[int, str] | None = None
) -> list[PanelFeatures]:
    """Turn portrait and landscape frames of one lens to the orientation most of them have.

    A tie goes to the lowest panel. Which way the camera was turned is not known yet, so
    every turned panel gets one turn here; ``reversed_turns`` gives the other direction.
    """
    wide = [
        item
        if item.lens is None
        else replace(
            item,
            lens=replace(
                item.lens,
                width=max(item.lens.width, item.lens.height),
                height=min(item.lens.width, item.lens.height),
            ),
        )
        for item in features
    ]
    originals = {item.index: item for item in features}
    turned = dict(originals)
    for group in lens_groups(wide, names):
        members = [originals[item.index] for item in group]
        portrait = [
            item.lens is not None and item.lens.height > item.lens.width for item in members
        ]
        tied = 2 * sum(portrait) == len(members)
        leading = portrait[0] if tied else 2 * sum(portrait) > len(members)
        for item, upright in zip(members, portrait, strict=True):
            if upright != leading:
                assert item.stars is not None and item.lens is not None
                turned[item.index] = replace(
                    item,
                    stars=turned_stars(item.stars, 1),
                    lens=turned_lens(item.lens, -1),
                    turns=1,
                )
    return [turned[item.index] for item in features]


def reversed_turns(graph: PanelGraph, panels: Sequence[int]) -> PanelGraph:
    """The graph with these turned panels turned the other way; the matched stars stay."""
    chosen = set(panels)
    half = Rotation.from_rotvec((0.0, 0.0, np.pi))

    def link(item: PairLink) -> PairLink:
        if item.rotation_vector is None or not chosen & {item.left, item.right}:
            return item
        between = Rotation.from_rotvec(item.rotation_vector)  # left -> right
        if item.left in chosen:
            between = between * half
        if item.right in chosen:
            between = half * between
        x, y, z = between.as_rotvec()
        return replace(item, rotation_vector=(float(x), float(y), float(z)))

    return replace(
        graph,
        panels=tuple(
            replace(item, stars=turned_stars(item.stars, 2), turns=(item.turns + 2) % 4)
            if item.index in chosen and item.stars is not None
            else item
            for item in graph.panels
        ),
        links=tuple(link(item) for item in graph.links),
    )


def predicted_overlap(lens: LensIntrinsics, left_to_right: FloatArray) -> float:
    """Fraction of the left frame that a rotation puts inside the right frame."""
    xs = np.linspace(0, lens.width - 1, _OVERLAP_GRID)
    ys = np.linspace(0, lens.height - 1, _OVERLAP_GRID)
    x, y = (axis.ravel() for axis in np.meshgrid(xs, ys))
    rays, valid = lens.pixels_to_rays(x, y)
    rx, ry, mapped = lens.rays_to_pixels(rays @ left_to_right.T)
    inside = valid & mapped & (rx >= 0) & (ry >= 0)
    inside &= (rx <= lens.width - 1) & (ry <= lens.height - 1)
    return float(np.mean(inside))


class _Poses:
    """Rotations from each linked panel's camera frame to its component's frame."""

    def __init__(self) -> None:
        self.root: dict[int, int] = {}
        self.pose: dict[int, FloatArray] = {}

    def component(self, panel: int) -> int | None:
        return self.root.get(panel)

    def relative(self, left: int, right: int) -> FloatArray:
        """Predicted rotation taking left camera rays to right camera rays."""
        return self.pose[right].T @ self.pose[left]

    def join(self, link: PairLink) -> None:
        assert link.rotation_vector is not None
        between = Rotation.from_rotvec(link.rotation_vector).as_matrix()  # left -> right
        left, right = link.left, link.right
        for panel in (left, right):
            if panel not in self.root:
                self.root[panel] = panel
                self.pose[panel] = np.eye(3)
        if self.root[left] == self.root[right]:
            return  # a loop closure; R3 adjusts the whole network
        # Express the right component in the left component's frame.
        transform = self.pose[left] @ between.T @ self.pose[right].T
        old, new = self.root[right], self.root[left]
        for panel, root in list(self.root.items()):
            if root == old:
                self.root[panel] = new
                self.pose[panel] = transform @ self.pose[panel]


def group_lens(lens: LensIntrinsics, links: Sequence[PairLink]) -> LensIntrinsics | None:
    """Shared focal length and k1 from the strong links of one lens group.

    Uses inlier-weighted medians of the per-pair fits; returns ``None`` when fewer
    than three links have enough inliers to have refined their lens.
    """
    strong = [
        link
        for link in links
        if link.accepted and link.inliers >= _GROUP_LENS_INLIERS and link.reason == "linked"
    ]
    if len(strong) < _GROUP_LENS_LINKS:
        return None
    weights = np.array([link.inliers for link in strong], dtype=np.float64)

    def weighted_median(values: list[float]) -> float:
        order = np.argsort(values)
        cumulative = np.cumsum(weights[order])
        return float(np.asarray(values)[order][np.searchsorted(cumulative, cumulative[-1] / 2)])

    focal = weighted_median([link.focal_scale for link in strong])
    k1 = weighted_median([link.k1 for link in strong])
    return replace(lens, focal_px=lens.focal_px * focal, k1=k1)


def match_panels(
    context: JobContext,
    left: int,
    right: int,
    left_stars: StarList,
    right_stars: StarList,
    lens: LensIntrinsics,
    fit_lens: bool,
) -> PairLink:
    """``match_pair`` as work of a ``PanelPool``."""
    return match_pair(left, right, left_stars, right_stars, lens, fit_lens=fit_lens)


def _link_pass(
    pairs: Sequence[tuple[PanelFeatures, PanelFeatures]],
    lenses: Mapping[int, LensIntrinsics],
    context: JobContext,
    *,
    all_pairs: bool,
    fit_lens: bool,
    on_stage: Callable[[str], None] | None,
    manual: Mapping[tuple[int, int], FloatArray],
    pool: PanelPool,
) -> tuple[list[PairLink], int]:
    """Try the pairs in their order; an accepted link can make later pairs unnecessary.

    With several workers the next pairs are matched ahead of their turn. Only their turn
    decides whether a pair counts, so the links are those of a single worker.
    """
    poses = _Poses()
    links: list[PairLink] = []
    skipped = 0

    def unnecessary(first: PanelFeatures, second: PanelFeatures) -> bool:
        shared = poses.component(first.index)
        return (
            not all_pairs
            and (first.index, second.index) not in manual
            and shared is not None
            and shared == poses.component(second.index)
            and predicted_overlap(
                lenses[first.index], poses.relative(first.index, second.index)
            )
            < _MIN_PREDICTED_OVERLAP
        )

    def start(first: PanelFeatures, second: PanelFeatures) -> Waiting[PairLink]:
        return pool.start(
            match_panels,
            first.index,
            second.index,
            cast(StarList, first.stars),
            cast(StarList, second.stars),
            lenses[first.index],
            fit_lens,
        )

    if len(pairs) < _MIN_PROCESS_PAIRS:
        pool = PanelPool(context)
    ahead: dict[int, Waiting[PairLink]] = {}
    upcoming = 0
    for number, (first, second) in enumerate(pairs):
        context.check_cancelled()
        if unnecessary(first, second):
            ahead.pop(number, None)
            skipped += 1
            continue
        upcoming = max(upcoming, number)
        while upcoming < len(pairs) and len(ahead) < 2 * pool.workers and pool.workers > 1:
            if not unnecessary(*pairs[upcoming]):
                ahead[upcoming] = start(*pairs[upcoming])
            upcoming += 1
        lens = lenses[first.index]
        points = manual.get((first.index, second.index))
        if on_stage is not None:
            on_stage(f"Matching panels {first.index + 1} and {second.index + 1}")
        link = (ahead.pop(number, None) or start(first, second)).result()
        if not link.accepted and points is not None:
            link = manual_sky_link(
                first.index,
                second.index,
                cast(StarList, first.stars),
                cast(StarList, second.stars),
                lens,
                points,
            )
        links.append(link)
        if link.accepted:
            poses.join(link)
    return links, skipped


def _group_points(first: PanelFeatures, second: PanelFeatures, points: FloatArray) -> FloatArray:
    """Control points, saved in the pixels of the files, in the orientation of the group."""
    columns: list[FloatArray] = []
    for item, side in ((first, points[:, :2]), (second, points[:, 2:])):
        lens = turned_lens(cast(LensIntrinsics, item.lens), item.turns)
        columns.extend(turn_points(side[:, 0], side[:, 1], lens.width, lens.height, item.turns))
    return np.column_stack(columns)


def link_panels(
    features: Sequence[PanelFeatures],
    context: JobContext,
    *,
    all_pairs: bool = False,
    on_stage: Callable[[str], None] | None = None,
    control_pairs: Sequence[ControlPair] = (),
    lens_groups: Mapping[int, str] | None = None,
    pool: PanelPool | None = None,
) -> tuple[list[PairLink], int, dict[int, LensIntrinsics]]:
    """Match panel pairs in a lens group, nearest in project order first.

    Project order usually follows capture order, so neighbors link first. Once two
    panels share a component, the composed link rotations predict their overlap,
    and pairs predicted not to overlap are skipped unless ``all_pairs`` is set.

    The first pass lets each strong pair fit its own focal scale and k1. When a group
    has enough strong links, a second pass re-matches every pair with the group's
    shared lens held fixed, so that rotations composed along the graph agree.
    Sky ``control_pairs`` recover a pair whose automatic match is rejected, and such a
    pair is never skipped (ADR-0042). Panels named in ``lens_groups`` form groups by name.
    Returns the tried links, the number of skipped pairs and each panel's lens.
    """
    names = dict(lens_groups or {})
    pool = PanelPool(context) if pool is None else pool

    def grouped(first: PanelFeatures, second: PanelFeatures) -> bool:
        left, right = cast(LensIntrinsics, first.lens), cast(LensIntrinsics, second.lens)
        if first.index in names or second.index in names:
            return names.get(first.index) == names.get(second.index) and (
                left.width,
                left.height,
                left.projection,
            ) == (right.width, right.height, right.projection)
        return _same_group(left, right)

    usable = [item for item in features if item.stars is not None and item.lens is not None]
    pairs = [(first, second) for first, second in combinations(usable, 2) if grouped(first, second)]
    manual = {
        (first.index, second.index): _group_points(first, second, points)
        for first, second in pairs
        if (points := pair_points(control_pairs, "sky", first.index, second.index)).size
    }
    pairs.sort(key=lambda pair: (pair[1].index - pair[0].index, pair[0].index))
    lenses = {item.index: cast(LensIntrinsics, item.lens) for item in usable}
    links, skipped = _link_pass(
        pairs,
        lenses,
        context,
        all_pairs=all_pairs,
        fit_lens=True,
        on_stage=on_stage,
        manual=manual,
        pool=pool,
    )
    refined = dict(lenses)
    changed = False
    for item in usable:
        if refined[item.index] is not lenses[item.index]:
            continue  # already set from its group
        members = [other.index for other in usable if other is item or grouped(item, other)]
        group = set(members)
        shared = group_lens(
            lenses[item.index],
            [link for link in links if link.left in group and link.right in group],
        )
        if shared is not None:
            changed = True
            for member in members:
                refined[member] = shared
    if not changed:
        return links, skipped, refined
    second, skipped = _link_pass(
        pairs,
        refined,
        context,
        all_pairs=all_pairs,
        fit_lens=False,
        on_stage=on_stage,
        manual=manual,
        pool=pool,
    )
    return second, skipped, refined


@dataclass(frozen=True, slots=True)
class _Prepared:
    """What is known about a panel before its stars are detected."""

    features: PanelFeatures  # without stars; with the reason when the panel cannot be used
    inputs: Inputs = ()  # what the stars depend on; empty when the panel cannot be used
    pixels: int = 0
    tile_bytes: int = 0


def _prepare_panel(
    index: int,
    panel: ProjectPanel,
    max_working_bytes: int,
    context: JobContext,
    projection: LensProjection,
    enhancement: EnhancedRaster | None = None,
) -> _Prepared:
    try:
        with open_project_sky_panel(panel, max_working_bytes, context, enhancement) as source:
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
                return _Prepared(PanelFeatures(index, "missing focal length or pixel size"))
            step, tile_bytes = detection_tile(source, max_working_bytes)
            inputs = (
                pixels_inputs(panel.source.path, source, enhancement, None, False),
                _sky_inputs(panel),
                step,
                DEFAULT_STAR_LIMIT,
                # Empty in the Windows package, where the application version decides.
                str(getattr(sep, "__version__", "")),
            )
            if enhancement is None:  # otherwise the pixels come from the enhanced file
                tile_bytes += development_bytes(panel.source.path)
    except ValueError as error:
        return _Prepared(PanelFeatures(index, str(error)))
    features = PanelFeatures(index, "detected", lens=lens, focal_mm=optics.focal_length_mm)
    return _Prepared(features, inputs, descriptor.width * descriptor.height, tile_bytes)


def _sky_inputs(panel: ProjectPanel) -> Inputs:
    """What decides which of the panel's pixels are sky."""
    sky = panel.sky_input()
    if isinstance(sky, SourceMask):
        return mask_inputs(sky)
    if sky is None or panel.sky_mask is None:
        return ()
    fingerprint = panel.sky_mask.fingerprint
    return (str(sky.resolve()), fingerprint.size_bytes, fingerprint.modified_ns)


def detect_panel_stars(
    context: JobContext,
    panel: ProjectPanel,
    max_working_bytes: int,
    enhancement: EnhancedRaster | None,
) -> tuple[StarList | str, float]:
    """The stars of a panel, or why it has none, and the seconds this took."""
    # Detection reads the source directly. A decode cache entry of its own was slower on
    # the first run (Test1 11.4 s against 7.1 s) and duplicated about 400 MiB per panel,
    # because the preview entries are keyed by photo color settings.
    begin = perf_counter()
    try:
        with open_project_sky_panel(panel, max_working_bytes, context, enhancement) as source:
            stars = detect_stars(source, max_working_bytes, context)
    except ValueError as error:
        return str(error), perf_counter() - begin
    return stars, perf_counter() - begin


def _detect_all(
    prepared: Sequence[_Prepared],
    project: MosaicProject,
    max_working_bytes: int,
    enhanced: Mapping[int, EnhancedRaster],
    pool: PanelPool,
) -> Iterator[PanelFeatures]:
    """The features of every panel in order; stars saved by an earlier Align are reused."""
    store = default_step_store()
    known = {
        item.features.index: found.value
        for item in prepared
        if item.inputs and (found := store.load(STAR_LIST, item.inputs)) is not None
    }
    missing = [
        item for item in prepared if item.inputs and item.features.index not in known
    ]
    limit = 1
    if missing and sum(item.pixels for item in missing) >= MIN_PROCESS_PIXELS:
        limit = max_working_bytes // max(item.tile_bytes for item in missing)
    detected = pool.map(
        detect_panel_stars,
        [
            (project.panels[index], max_working_bytes, enhanced.get(index))
            for index in (item.features.index for item in missing)
        ],
        limit=limit,
    )
    for item in prepared:
        features = item.features
        if not item.inputs:
            yield features
        elif features.index in known:
            yield replace(features, stars=known[features.index])
        else:
            stars, seconds = next(detected)
            if isinstance(stars, str):
                yield PanelFeatures(features.index, stars)
                continue
            record_step(STAR_LIST.name, "computed")
            if project.panels[features.index].files_ready():
                store.save(STAR_LIST, item.inputs, stars)
            yield replace(features, stars=stars, seconds=seconds)


def build_panel_graph(
    project: MosaicProject,
    max_working_bytes: int,
    context: JobContext,
    *,
    projection: LensProjection = "rectilinear",
    all_pairs: bool = False,
    on_stage: Callable[[str], None] | None = None,
    enhanced: Mapping[int, EnhancedRaster] | None = None,
    pool: PanelPool | None = None,
) -> PanelGraph:
    """Detect stars on every sky panel and link the panels of each lens group.

    No plate solution or prior placement is used, so the graph is an independent
    check of any existing solves.
    """
    if pool is None:
        with panel_pool(context) as pool:
            return build_panel_graph(
                project,
                max_working_bytes,
                context,
                projection=projection,
                all_pairs=all_pairs,
                on_stage=on_stage,
                enhanced=enhanced,
                pool=pool,
            )
    started = perf_counter()
    sky = set(project.sky_indices())
    enhanced_map = {} if enhanced is None else enhanced
    # A missing, changed or unusable file fails its own panel below, not the job.
    sources = [project.panels[i].source for i in sorted(sky) if i not in enhanced_map]
    develop_raw_panels(
        [source.path for source in sources if source.status() == "Ready"],
        max_working_bytes,
        replace(context, on_stage=on_stage),
        skip_unusable=True,
    )
    # Per-tile progress would restart for every panel; the graph reports panels.
    quiet = JobContext(context.is_cancelled, None, context.checkpoint)
    prepared = []
    for index, panel in enumerate(project.panels):
        context.check_cancelled()
        prepared.append(
            _prepare_panel(
                index, panel, max_working_bytes, quiet, projection, enhanced_map.get(index)
            )
            if index in sky
            else _Prepared(PanelFeatures(index, "no sky"))
        )
    features: list[PanelFeatures] = []
    found = _detect_all(prepared, project, max_working_bytes, enhanced_map, pool)
    for index in range(len(project.panels)):
        context.check_cancelled()
        if on_stage is not None and index in sky:
            on_stage(f"Detecting stars in panel {index + 1}")
        features.append(next(found))
        if context.on_progress is not None and index in sky:
            context.on_progress(index + 1, len(project.panels))
    detected = perf_counter()

    names = {
        index: panel.lens_group
        for index, panel in enumerate(project.panels)
        if panel.lens_group is not None
    }
    features = turn_minority(features, names)
    links, skipped, lenses = link_panels(
        features,
        context,
        all_pairs=all_pairs,
        on_stage=on_stage,
        control_pairs=project.control_pairs,
        lens_groups=names,
        pool=pool,
    )
    return PanelGraph(
        tuple(features),
        tuple(links),
        graph_components(links),
        detected - started,
        perf_counter() - detected,
        skipped,
        lenses,
    )


def relink_group(
    graph: PanelGraph,
    lenses: Mapping[int, LensIntrinsics],
    context: JobContext,
    *,
    all_pairs: bool = False,
    control_pairs: Sequence[ControlPair] = (),
    lens_groups: Mapping[int, str] | None = None,
    pool: PanelPool | None = None,
) -> PanelGraph:
    """Link the panels in ``lenses`` again, starting from these lenses.

    ``lenses`` holds every panel of one lens group, so the links of other groups stay.
    """
    started = perf_counter()
    panels = tuple(
        replace(item, lens=lenses[item.index]) if item.index in lenses else item
        for item in graph.panels
    )
    links, skipped, fitted = link_panels(
        [item for item in panels if item.index in lenses],
        context,
        all_pairs=all_pairs,
        on_stage=context.on_stage,
        control_pairs=control_pairs,
        lens_groups=lens_groups,
        pool=pool,
    )
    kept = [link for link in graph.links if link.left not in lenses and link.right not in lenses]
    merged = (*kept, *links)
    return replace(
        graph,
        panels=panels,
        links=merged,
        components=graph_components(merged),
        match_seconds=graph.match_seconds + perf_counter() - started,
        skipped_pairs=graph.skipped_pairs + skipped,
        lenses={**graph.lenses, **fitted},
    )


def component_poses(links: Sequence[PairLink]) -> dict[int, tuple[int, FloatArray]]:
    """Each linked panel's component root and camera-to-component rotation.

    Rotations are composed along accepted links in the order they were found, which
    is a spanning tree of each component; loop closures are left for R3.
    """
    poses = _Poses()
    for link in links:
        if link.accepted:
            poses.join(link)
    return {panel: (poses.root[panel], poses.pose[panel]) for panel in poses.root}


def graph_components(links: Sequence[PairLink]) -> tuple[tuple[int, ...], ...]:
    """Connected panel groups (project indices) from the accepted links."""
    linked = sorted({i for link in links if link.accepted for i in (link.left, link.right)})
    position = {panel: n for n, panel in enumerate(linked)}
    groups = components(
        len(linked),
        [(position[link.left], position[link.right]) for link in links if link.accepted],
    )
    return tuple(tuple(linked[n] for n in group) for group in groups)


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
                "fitted_focal_px": rounded(graph.lenses[item.index].focal_px, 1)
                if item.index in graph.lenses
                else None,
                "fitted_k1": rounded(graph.lenses[item.index].k1, 4)
                if item.index in graph.lenses
                else None,
                "seconds": rounded(item.seconds, 2),
                **({"turns": item.turns} if item.turns else {}),
            }
            for item in graph.panels
        ],
        "links": [
            {
                "panels": [link.left + 1, link.right + 1],
                "accepted": link.accepted,
                "reason": link.reason,
                "manual": link.reason.startswith("manual"),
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
        "skipped_pairs": graph.skipped_pairs,
        "seconds": {
            "detect": rounded(graph.detect_seconds, 2),
            "match": rounded(graph.match_seconds, 2),
        },
    }

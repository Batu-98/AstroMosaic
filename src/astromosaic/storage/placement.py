"""Yaw, pitch, roll and shift of a project's sky grid, for the CLI and the desktop (R4c)."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, replace
from pathlib import Path

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.core.masks import SKY
from astromosaic.geometry import SkyProjection
from astromosaic.geometry.camera import PanelCamera
from astromosaic.geometry.camera_sky import CameraGeometry
from astromosaic.pipeline.framing import (
    SkyPose,
    fit_preview_grid,
    level_pose,
    relative_frame_locks,
)
from astromosaic.pipeline.mosaic import RenderSpec
from astromosaic.pipeline.sky_pose import ViewAngles, pose_from_angles, view_angles
from astromosaic.pipeline.straighten import StraightenResult, keeping_view, straighten
from astromosaic.storage.project import MosaicProject

# Straightened views of these planes look at the horizon, so a fixed grid needs a shift.
_SHIFTED_PROJECTIONS: tuple[SkyProjection, ...] = ("TAN", "PANINI")


@dataclass(frozen=True, slots=True)
class SkyFraming:
    """The grid a sky preview or export of the project uses, and its level pose."""

    grid: RenderSpec
    level: SkyPose
    fitted: bool

    @property
    def angles(self) -> ViewAngles:
        pose = SkyPose(self.grid.center, self.grid.rotation_deg)
        return view_angles(self.level, pose, self.grid.projection)


def _sky_frame(project: MosaicProject) -> tuple[dict[int, PanelCamera], bool]:
    alignment = project.current_alignment()
    indices = project.color_indices()
    frame = alignment.largest_frame(indices) if alignment is not None else None
    if alignment is None or frame is None:
        raise ValueError("Align the project first: its view needs a current alignment.")
    placed = alignment.render_cameras(frame)
    cameras = {index: placed[index] for index in indices if index in placed}
    return cameras, alignment.frames[frame].status != "unanchored"


def sky_cameras(project: MosaicProject) -> Mapping[int, PanelCamera]:
    """The cameras of the sky layer by project panel index; needs a current alignment."""
    return _sky_frame(project)[0]


def sky_framing(project: MosaicProject, context: JobContext) -> SkyFraming:
    """The project's framing from its alignment and sky masks, without reading panel pixels."""
    cameras, anchored = _sky_frame(project)
    panels = []
    for index, camera in cameras.items():
        panel = project.panels[index]
        mask = panel.sky_input()
        width, height = camera.intrinsics.width, camera.intrinsics.height
        bounds = Region(0, 0, width, height) if mask is None else (
            mask.bounds(SKY) if not isinstance(mask, Path) else Region(0, 0, width, height)
        )
        if bounds is None:
            raise ValueError(
                f"{panel.source.path.name} has no sky in its saved mask. Edit the sky mask."
            )
        panels.append((panel.source.path, CameraGeometry(camera, anchored), bounds))
    level = level_pose(panels, context)
    if level is None:
        raise ValueError("The aligned panels have no usable sky footprint.")
    spec, locks = project.render, project.frame_locks
    fitted = project.auto_frame_preview or not anchored
    if not anchored:
        locks = relative_frame_locks(spec, locks, auto_frame=project.auto_frame_preview)
    if fitted:
        spec = fit_preview_grid(spec, panels, context, locks=locks).grid
    return SkyFraming(spec, level, fitted)


def place_view(
    project: MosaicProject,
    context: JobContext,
    *,
    yaw: float | None = None,
    pitch: float | None = None,
    roll: float | None = None,
    shift_x: float | None = None,
    shift_y: float | None = None,
) -> MosaicProject:
    """The project with new angles from its level pose and a new shift; None keeps a value.

    Auto Frame stays on and frames the turned view. A shift is measured in a grid of a fixed
    size, so a shifted project keeps the framed grid instead.
    """
    framing = sky_framing(project, context)
    now = framing.angles
    if any(value is not None for value in (yaw, pitch, roll)):
        angles = ViewAngles(
            now.yaw if yaw is None else yaw,
            now.pitch if pitch is None else pitch,
            now.roll if roll is None else roll,
        )
        pose = pose_from_angles(framing.level, angles, framing.grid.projection)
        project = _turned(project, pose)
    shift = framing.grid.shift
    shift = (shift[0] if shift_x is None else shift_x, shift[1] if shift_y is None else shift_y)
    if shift == project.render.shift:
        return project
    if not any(shift):
        return replace(project, render=replace(project.render, shift=shift))
    fixed = sky_framing(project, context).grid
    return replace(project, render=replace(fixed, shift=shift), auto_frame_preview=False)


def reset_view(project: MosaicProject) -> MosaicProject:
    """The project with its Auto Frame view: no chosen center, roll or shift."""
    return replace(
        project,
        render=replace(project.render, rotation_deg=0.0, shift=(0.0, 0.0)),
        auto_frame_preview=True,
        frame_locks=project.frame_locks - {"center"},
    )


def straighten_view(
    project: MosaicProject, framing: SkyFraming
) -> tuple[MosaicProject, StraightenResult]:
    """The project turned so its marked lines are upright and level in ``framing``."""
    cameras = sky_cameras(project)
    result = straighten(project.straighten_lines, cameras, framing.grid, framing.level)
    turned = _turned(project, result.pose)
    fixed_size = not project.auto_frame_preview and (
        not framing.fitted or turned.render.size == framing.grid.size
    )
    if fixed_size and framing.grid.projection in _SHIFTED_PROJECTIONS:
        grid = replace(framing.grid, center=result.pose.center, rotation_deg=result.pose.roll)
        turned = replace(turned, render=keeping_view(framing.grid, grid))
    return turned, result


def _turned(project: MosaicProject, pose: SkyPose) -> MosaicProject:
    return replace(
        project,
        render=replace(project.render, center=pose.center, rotation_deg=pose.roll),
        frame_locks=project.frame_locks | {"center"},
    )

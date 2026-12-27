"""Preview work as plain requests, so that the window or its preview process can run it."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from pathlib import Path

from astromosaic.core import Region
from astromosaic.core.job import JobContext
from astromosaic.pipeline.composition import LayerView
from astromosaic.pipeline.gpu_scene import GpuDetail, GpuScene, build_detail
from astromosaic.pipeline.mosaic import PreviewFrame, RenderSpec
from astromosaic.storage.project import (
    Layer,
    MosaicProject,
    preview_project,
    preview_project_layer,
)


@dataclass(frozen=True, slots=True)
class LayerRequest:
    """A preview of one layer of a project."""

    project: MosaicProject
    layer: Layer
    band: str | None
    view: LayerView
    adaptive_edge: int | None
    resolution_scale: int
    grid: RenderSpec | None  # sky only: this grid instead of the project's
    inspect_crop: bool
    gpu_scene: bool
    proxies: bool  # also send the coarse pictures
    star_catalog: Path | None = field(default=None, kw_only=True)  # the user's, for Auto color


@dataclass(frozen=True, slots=True)
class DetailRequest:
    """Native pixels of a window of a preview's grid."""

    project: MosaicProject
    layer: Layer
    band: str | None
    view: LayerView
    grid: RenderSpec
    window: Region
    star_catalog: Path | None = field(default=None, kw_only=True)


@dataclass(frozen=True, slots=True, eq=False)
class GridsRequest:
    """Finer node grids for a close view of a GPU scene."""

    scene_id: str
    window: Region
    step: int
    scene: GpuScene | None  # None: the receiver knows the scene by its id


type Request = LayerRequest | DetailRequest | GridsRequest
type Picture = Callable[[PreviewFrame], None]
type Answer = PreviewFrame | GpuDetail


def run_request(request: Request, context: JobContext, on_picture: Picture | None = None) -> Answer:
    """Do the work of ``request`` in this process."""
    if isinstance(request, GridsRequest):
        if request.scene is None:
            raise ValueError("The request for detail grids names no known scene.")
        return build_detail(request.scene, request.window, request.step, context)
    context = replace(context, star_catalog=request.star_catalog)
    if isinstance(request, DetailRequest):
        if request.layer == "sky":
            return preview_project(
                request.project,
                context,
                band=request.band,
                grid=request.grid,
                window=request.window,
                allow_visual=True,
            )
        return preview_project_layer(
            request.project, request.layer, context, window=request.window, view=request.view
        )
    pictures = on_picture if request.proxies else None
    if request.layer == "sky":
        return preview_project(
            request.project,
            context,
            pictures,
            band=request.band,
            allow_visual=True,
            adaptive_edge=request.adaptive_edge,
            resolution_scale=request.resolution_scale,
            grid=request.grid,
            inspect_crop=request.inspect_crop,
            gpu_scene=request.gpu_scene,
        )
    return preview_project_layer(
        request.project,
        request.layer,
        context,
        pictures,
        band=request.band,
        adaptive_edge=request.adaptive_edge,
        resolution_scale=request.resolution_scale,
        view=request.view,
        gpu_scene=request.gpu_scene,
    )

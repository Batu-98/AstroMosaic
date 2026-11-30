# ADR-0039 GPU mosaic viewer on verified node grids

- **Date** 2026-11-30
- **Status** Accepted. Implements the design in [Section 6.1](../core_base_update.md#61-gpu-mosaic-viewer) for stage [R4a](../core_base_update.md#r4a--gpu-mosaic-viewer).

## Context

The desktop preview samples, blends and tones every pixel on the CPU workers. OpenGL only displays the finished frame. Pan and zoom therefore wait for CPU jobs, and the earlier compute sampler was slower than `cv2.remap` because it moved only the weighted sum to the GPU ([ADR-0038](0038-retire-gpu-preview-compute-sampler.md)). The owner chose to start R4a after R3, so the viewer is built on the camera-model geometry that now renders aligned projects.

## Decision

- **Display only.** The GPU draws the interactive view. Export and the settled "final blend" stay on the CPU reference.
- **Geometry from the CPU node grids.** For each panel and output raster, the CPU packs the R1 warp node grid (`geometry/node_grid.py`, `PanelNodeGrid`). The grid is uploaded as an RG32F node texture, an R32I cell-state texture and an RG32F override atlas. Cells that pass the CPU interpolation check are interpolated in the shader with the same Catmull-Rom weights. Cells that fail it carry exact per-pixel source coordinates in an override slot. Cells whose support nodes and check points all miss the panel are outside. This holds while a panel spans more than three cells of the raster. Coordinates without a mapping use the sentinel −1e30, because NaN tests in shaders are unreliable.
- **Sampling like the CPU visual path.** The panel's pyramid level is uploaded as an RGB32F (or R32F) texture with invalid pixels set to zero, plus an R8 validity texture. The shader reads four texels with `texelFetch` and float32 weights and keeps a sample only with full support (≥ 1 − 1e−5), as `sample_visual` does. It applies the panel gain, offset and gradient in level-0 source coordinates.
- **Accumulation.** Each panel is one full-view draw into an RGBA32F target with additive blending of `weight × value` and `weight`. Weights are divided by the largest panel weight. The number of panels is not limited by texture units.
- **OpenGL 3.3 core.** The shaders need only GLSL 3.30 (`texelFetch`, integer samplers and float render targets), not OpenGL 4.3. Software renderers are refused, as is a level wider than `GL_MAX_TEXTURE_SIZE` until paging lands. Every failure raises `GpuMosaicUnavailable`, and the caller then uses the CPU preview.

## Consequences

- The first slice (`ui/gpu_mosaic.py`) runs on an offscreen context and is checked against the CPU path behind `ASTROMOSAIC_TEST_OPENGL=1`. On the owner RTX 4070, GPU source coordinates match `TileWarp` within 0.05 px on a reduced overview, a 1:1 detail window and a ZEA domain edge with override cells. Coverage matches except in a one-pixel band at each panel edge. Interior blended values differ by less than 5 × 10⁻⁴ on smooth test data, which is the size of OpenCV's 1/32 px position rounding.
- At strong reduction (for example 24× on a wide SIP field), most cells fail the 0.02 source-pixel check and become override cells. The atlas then holds exact coordinates for most of the raster. A tolerance scaled to the pyramid level factor would shrink it. This applies to the CPU preview as well and is left for measurement.
- **Desktop viewport (2026-11-30).** A sky photo preview with decode cache pyramids carries a `GpuScene` (`pipeline/gpu_scene.py`). The scene holds each panel's node grid on the overview raster, limited to the panel footprint, and the pyramid level the CPU rule picks for that raster, copied into memory. The scene is at most 1 GiB until page residency lands. `OpenGLPreview` composites the scene into an RGBA32F target at the widget's device resolution on every paint. A resolve pass then applies the frame's linked levels, midtones or preserved tone, and sRGB, as `stretch_rgba` does. Pan and zoom change only the view mapping. Scientific (non-visual) previews, layers, previews without a pyramid and any compositor failure keep the existing display of the CPU frame. A failure is logged, and later previews stop preparing scenes.
- **Blend state.** The OpenGL preview now disables blending at the start of each paint. Blending left on in the widget context added the background colour to the CPU frame display.
- **First view.** The scene is built before the CPU frames, on a raster the size of the overview the viewport asked for. Every proxy carries it, so the GPU view appears with the first 160 px proxy, using that proxy's levels until the finer frames refine them. The pyramid level comes from the median spacing between neighboring mapped nodes, which avoids sampling the grid.
- Still to come in R4a: finer levels and page residency within the VRAM budget, GPU overlays, CPU final tiles, the scientific preview path and the acceptance timings on `t2` and `panaroma1`.

# ADR-0038 Retire the GPU preview compute sampler

- **Date** 2026-11-29
- **Status** Accepted. Supersedes [ADR-0031](0031-gpu-sky-preview-sampling.md).

## Context

ADR-0031 added an OpenGL 4.3 compute shader for bilinear preview sampling. The CPU mapped the coordinates, gathered four neighbors per sample, uploaded them, and read the results back for blending and toning. R1 then added the decode cache, verified warp grids, `cv2.remap` sampling and parallel tiles. On one synthetic 512 × 512 three-channel tile:

| Path | Time per tile |
| --- | --- |
| Compute sampler | 43.7 ms |
| `cv2.remap` | 12.3 ms |
| float64 CPU reference | 33.9 ms |

The sampler also forced previews onto one worker. Its native parity test failed on the PA4 photo pair because CPU photo previews round sample positions like OpenCV. [Measurement](../core_base_update.md#6-rendering-engine) · [Q-046](../../questions_open_topics.md#q-046---gpu-mosaic-viewer-scope-and-the-compute-sampler)

## Decision

The owner chose on 2026-11-29 to remove the compute sampler before the R4a GPU mosaic viewer exists. The following go with it:

- `ui/preview_compute.py`
- the `PreviewInterpolator` hook in resampling, the pipeline and the project API
- the direct TIFF point reads (`PointSampleSource`, `read_sample_pixels`)
- the one-worker preview restriction

Previews sample on the parallel CPU workers. The **GPU Acceleration** setting and `--cpu-preview` still choose between the OpenGL and CPU display of the finished frame. The PTGui-style viewer of [Section 6.1](../core_base_update.md#61-gpu-mosaic-viewer) is the planned GPU path and does not reuse this code.

## Consequences

- Preview pixels on a machine with a GPU are now the same as on a machine without one.
- Previews use every render worker.
- The completion message no longer names a sampling backend.
- Original TIFF files are no longer memory-mapped during previews.
- Until R4a, nothing on the GPU speeds up sampling.

# ADR-0050 Export stays on the CPU

- **Date** 2026-12-26
- **Status** Superseded on 2026-12-26 by [ADR-0051](0051-optional-gpu-export.md), after faster CPU reading removed its reason. Accepted by the owner earlier the same day. [Q-082](../../questions_open_topics.md#q-082---acceleration-infrastructure-for-preview-align-and-export)

## Context

Stage 4 of [R12](../core_base_update.md#r12--acceleration-infrastructure) adds GPU compute only if the whole export, transfers included, becomes at least 1.5 times faster on the owner's PC.

The gate was checked without a prototype. A share of the *Sky + Ground* photo export of `panaroma1` (23 RAW panels, 273 megapixels) was timed as it is, and again with sampling, brightness correction and blending left out. That second run stands for a GPU that costs no time at all.

| Part | Now | With a GPU that costs nothing |
| --- | --- | --- |
| Tiles, 6 % of the picture | 13.1 s and 13.2 s | 8.8 s |
| Whole export, 2.04 GiB TIFF | 246 s | Roughly 175 s, calculated |
| Gain | - | About 1.5 times for the tiles, 1.4 times for the whole export |

## Decision

No GPU compute for export, and no OpenCL or `wgpu` dependency. The GPU keeps drawing the viewer.

## Reason

Even a GPU that costs nothing stays below the limit, and transfers of the panels and of the output come on top. Writing the file takes 29 s of the 246 s. The rest of the time goes to reading and converting RAW panels, refining the masks at the ridge, filling the gap and calculating positions in 64-bit.

## Consequences

- Exports stay the same on every PC. The question of a tolerance between PCs does not arise.
- The limit was measured on one PC and one project, with prepared caches. It does not cover moving the RAW conversion, the mask refinement and the gap fill to the GPU as well; that would mean writing all three a second time.
- Two small CPU changes were tried and not kept: a longer queue of tiles (about 5 % faster) and reading without locks (no gain).

# ADR-0051 A checked GPU renderer may draw large photo exports

- **Date** 2026-12-26
- **Status** Implemented and merged into the local `main` (`a76c39f`), off by default. The owner decides on the tolerance and the default ([Q-083](../../questions_open_topics.md#q-083---gpu-export-tolerance-and-default)). Supersedes [ADR-0050](0050-no-gpu-compute-for-export.md).

## Context

[ADR-0050](0050-no-gpu-compute-for-export.md) closed stage 4 of [R12](../core_base_update.md#r12--acceleration-infrastructure) because reading took more than half of an export, so even a GPU that costs nothing missed the gate of 1.5. The CPU work after that removed the repeated reading: an export of `panaroma1` (23 RAW panels, 273 megapixels) fell from 246 s to 83 s. The bound no longer held, and the owner asked for stage 4 on 2026-12-26.

## Decision

- The OpenGL compositor of the viewer draws the tiles of a layered photo export at output scale, from native pixels. It adds no dependency. OpenCL and `wgpu` are not needed.
- The renderer is **passed in** (`pipeline/scene_render.py`, `ui/gpu_export.py`). Processing and CLI code stay free of Qt and the GPU, and the CLI always uses the CPU.
- **Checked first.** Five areas of 192 x 192 pixels are drawn both ways. They are compared in the codes of the file, after the stretch. The CPU draws the export when a channel differs by more than half an 8-bit code on average, when 99 % of the pixels of an area do not agree within 4 codes, or when the coverage differs in more than 0.2 % of an area.
- **The CPU goes on.** A failure in the middle, an OpenGL error, a driver reset (Qt reset notification, asked before each tile is written) or a non-finite pixel gives the rest of the picture to the CPU, from exactly the tile that failed. Tiles are written once, so no file is damaged. Software OpenGL is refused.
- Exports below 50 megapixels stay on the CPU, because building and checking the scene takes 5 to 9 s.
- The switch in *Settings → GPU Acceleration* is **off** until the owner agrees to the differences below.

## Measurements

RTX 4070 and i5-14600K, prepared caches, complete exports with writing.

| Export | CPU | GPU |
| --- | --- | --- |
| `panaroma1`, 16294 x 16766, 2.04 GiB, *Preserve Tone* | 83.2 s | 35 to 37 s, 2.3 times faster |
| The same with the default stretch | 112.6 s | 45.9 s, 2.5 times faster |
| The same from the desktop with the GPU viewer open | - | 38.2 s, at most 8.2 GB of video memory in use on the whole PC |
| `s4_sg`, 3640 x 1085, before the 50 megapixel limit | 11.4 s | 14.5 s |

Every pixel compared, in 16-bit codes (one 8-bit step is 257):

| | `panaroma1`, *Preserve Tone* | Default stretch (0.25) | Strong stretch (0.10) | `s4_sg`, *Preserve Tone* |
| --- | --- | --- | --- | --- |
| Median, P99, P99.9 | 7, 63, 130 | 16, 251, 656 | 17, 416, 1,264 | 0, 1, 2 |
| More than one 8-bit step apart | 0.008 % | 0.95 % | 2.2 % | 4 pixels |
| Largest difference | 23,020 | 54,330 | 61,014 | 1,360 |

Coverage differs in 121 of 235.7 million pixels of `panaroma1` and in none of `s4_sg`. A stretch enlarges the differences of the dark sky. They are noise from pixel to pixel: in the five checked areas the average of a channel differs by at most 0.002 of one 8-bit step, even with the strongest stretch (0.05).

**Cause of the differences.** The CPU rounds a sample position to 1/32 source pixel (OpenCV) and the shader does not, and the two position calculations differ by a few thousandths of a pixel. That explains the small differences. Seven of the largest ones were followed panel by panel. The masks are the same on both sides, and where both use a panel its values agree. In each case the position lies within 0.006 pixel of a whole pixel, right beside a masked one, so one of the two counts that panel and the other does not. They are single pixels at a mask edge.

## Consequences

- An export with the switch on is not bit-identical to one of the CPU, and may differ between graphics cards.
- The report of a GPU export does not tell how many pixels the horizon gap fill supplied (`None`, not 0). The file's history names the renderer.
- Only layered photo exports (*Composition* and *Ground*) use it. *Sky*, linear exports and the alpha file stay on the CPU.
- Not tested on AMD or Intel graphics.

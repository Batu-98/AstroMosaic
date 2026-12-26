# Acceleration B, remaining parts of stages 2 and 4: design

Follows the [acceleration report](../../acceleration-infrastructure-report.md) and [ADR-0050](../../adr/0050-no-gpu-compute-for-export.md). The owner asked on 2026-12-26 for the skipped parts of stage 2 and for stage 4.

## What was measured first

Sky + Ground photo export of `panaroma1` (23 RAW panels, 273 megapixels), 4 % of the tiles, i5-14600K, prepared caches.

| Run | Time | Whole picture |
| --- | --- | --- |
| Now, 8 threads, tiles of 512 / 1024 pixels | 11.1 s / 11.9 s | 183 s / 195 s |
| 20 threads, queue of 3 tiles per thread | 10.9 s | 178 s |
| 3 processes with 4 threads, 3 times the work | 29.6 s | 162 s per share |
| No mask refinement and no gap fill | 6.3 s | 103 s |

- More threads or processes do not help: the memory of the PC is the limit, not the processors.
- A tile reads 345 pixels of margin on every side, to refine the mask and fill the gap again. That is 8.4 RAW pixels per output pixel instead of 3.7.
- The GPU viewer has no native pixels at all: its scene starts at the 2x level. That is why a CPU patch of at most 1 megapixel lies over the picture in close views.
- The two-pass blend edge is already in the program (`171a3be`). The report listed it as missing by mistake.

## 1. Panel content kept once

Each panel with a mask boundary gets its finished native content, computed once and read through a memory map from the decode cache folder:

- `labels-<key>`: one byte per source pixel, sky, ground or unusable, after refinement.
- `fill-<key>`: the fill pixels of the horizon gap, sorted by row, with their values before the photo decode.

The keys name everything that decides the result: the source pixels, the corrected mask, the refiner settings, the gap model and band, and a version. `CACHE_SCHEMA` and the keys of the existing entries stay, so no saved cache is lost. The filled sky, plain sky and ground views then read only the pixels they return. Without a decode cache the views compute as before.

**Rule:** compared with the present code, the exported picture may differ no more than it already does between two tile sizes: the same valid pixels, values within 1e-6, at most a few layer codes per million.

## 2. Export

Uses the panel content. The queue length, the writing thread and the blending code are measured again afterwards, because the balance changes.

## 3. One image path

- The scene gets a level of factor 1. Its pages come from the source file and the panel content, read by the loader threads.
- A panel whose pages are still loading is drawn from its finest complete level, not from its base level.
- A native page that cannot be read turns off that level for its panel only.
- With a GPU scene no CPU patch is requested or drawn. The CPU view keeps it.

## 4. Fast tone step

The viewer keeps the blended picture of the last frame. When only the stretch changed, only the tone pass runs. If panning with native pages exceeds 33 ms (P95), the kept picture is also shifted and only the new strips are drawn.

## 5. CPU view

The CPU view keeps native tiles without tone in memory, up to a fixed size, asks only for missing ones, and stretches them again from memory.

## 6. GPU compute for export

Measured last, against the faster CPU export. Gate as before: the whole job at least 1.5 times faster, transfers included. The first candidate is the existing OpenGL compositor, because it adds no dependency. Processing and CLI code stay free of Qt and the GPU, so a renderer would be passed in. A GPU export stays off until the owner has agreed on a tolerance.

## Fallback

Every step works without a GPU, and steps 1, 2 and 5 make PCs without one faster. A cache that cannot be written means today's computation per tile.

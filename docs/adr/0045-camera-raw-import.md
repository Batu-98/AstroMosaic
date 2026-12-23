# ADR-0045 Camera RAW files as project panels

- **Date** 2026-12-23
- **Status** Accepted. [Design](../superpowers/specs/2026-12-23-raw-import-design.md), [implementation plan](../superpowers/plans/2026-12-23-raw-import.md), open item [Q-009](../../questions_open_topics.md#q-009---dual-fits-and-tiff-workflows-and-camera-raw-import).

## Context

Nightscape panels start as camera RAW files. Until now they were developed to TIFF outside the application. That development clips values below the black level to zero, which raises blue in dark corners ([Q-075](../../questions_open_topics.md#q-075---r5b-multiband-against-the-remaining-panel-pattern)). The owner chose on 2026-12-23 to keep the RAW file as the project source. Writing a TIFF on import, or developing in memory on every open, were the alternatives.

## Decision

- Develop RAW files with LibRaw through `rawpy`, an ordinary dependency that is imported only when a RAW file is opened.
- Do not let LibRaw subtract the black level. It stays in the data as a pedestal through demosaicing and is subtracted afterwards in float32, so values below black survive.
- Develop with the camera's daylight white balance and `HighlightMode.Ignore`, so only the sensor's own saturation clips. The project's white balance and the camera matrix are applied when a tile is read.
- Develop each file once into a `raw-<key>` folder of the per-user decode cache. The cache can be deleted at any time; the RAW file is never changed.
- Clipped pixels stay valid and are reported separately, because marking them invalid would cut holes into bright stars.
- Read no GPS position, capture time or lens name.

## Consequences

- A 24 MP panel takes about 145 MB of cache and a 36 MP panel about 217 MB. They count toward the existing 20 GiB limit.
- The Windows package gains `raw_r.dll` (LibRaw 0.22.2) and `vcomp140.dll`. rawpy is under the MIT license. LibRaw is used under LGPL-2.1 as an unmodified, replaceable library; the package notices name its source.
- Only the Nikon D5300 and Sony A7R are tested. Other cameras that LibRaw supports open with a *not tested* note, and sensors without a three-color mosaic are refused.
- A new rawpy or LibRaw version changes the cache key, so panels are developed again after such an update.

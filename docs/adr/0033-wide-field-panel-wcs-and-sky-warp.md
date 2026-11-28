# ADR-0033 — Persist wide-angle panel geometry and compose the sky warp

**Status** Proposed for Phase 11.

Use overlapping source-pixel windows to collect verified correspondences for one continuous WCS per original panel. Save the accepted panel WCS and its distortion in the source- and mask-bound WCS sidecar. Keep window fits and support as evidence. Repeated stars in overlapping windows contribute one observation per panel, with held-out auditing kept independent of application-controlled fitting. [Phase 11 delivery gates](../phase-11.md#delivery-and-acceptance)

Rebuild each mosaic warp from the accepted WCS, the output grid and any qualified overlap correction. Persist the parameters and their identity, and keep sampled maps rebuildable. This supports crop or projection changes without refitting a source WCS, avoids discontinuities at window boundaries, and preserves single-pass sampling of original data. [Shared renderer geometry](0013-shared-preview-grid.md) · [Source-bound optics](0026-configurable-color-photometry-and-optics.md)

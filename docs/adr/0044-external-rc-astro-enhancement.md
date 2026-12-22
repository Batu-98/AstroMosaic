# ADR-0044 Panel enhancement through the user's RC Astro CLI

- **Date** 2026-12-15
- **Status** Accepted (2026-12-22). Stage [R9](../core_base_update.md#r9--rc-astro-panel-enhancement), [design](../superpowers/specs/2026-12-15-r9-rc-astro-enhancement-design.md), open items [Q-072](../../questions_open_topics.md#q-072---r9-rc-astro-enhancement-open-items).

## Context

Nightscape panels are noisy, and wide lenses blur stars toward the corners. The owner denoises panels in PixInsight before building a project; the master set `pano16-denoise` is made that way. RC Astro's BlurXTerminator (BXT) and NoiseXTerminator (NXT) are the reference tools for this, but they are closed and commercial, and their models may not be redistributed or used outside RC Astro's software. Since 2026 RC Astro ships a stand-alone CLI (`rc-astro`, version 2.7.0 checked) that is designed to be called by host applications. It has machine-readable parameter documents, an NDJSON progress stream, a stable exit code (77) for an unlicensed product, and a `--host` option. Siril already uses it. The open alternatives checked on 2026-12-15 either have non-commercial model licenses (GraXpert, CC BY-NC-SA 4.0) or proprietary models (Cosmic Clarity).

## Decision

- Support BXT and NXT only by calling the RC Astro CLI that the user installed and licensed. AstroMosaic never ships, downloads or loads RC Astro files, and never reads its models.
- Run them as an optional, per-project **panel enhancement** step on the decoded panel, before Align. AstroMosaic writes its own float32 input with an explicit, invertible [0, 1] value map, runs BXT and then NXT, inverts the map, and blends BXT with the original through the sky mask.
- Keep the results in a rebuildable per-user cache keyed by the source, the decode settings, the mask, the settings, the CLI version and the model versions. The original files stay unchanged, and the project stores only the settings (manifest version 21).
- Enhanced pixels feed Align, preview and export alike. Changing the enhancement makes the saved alignment stale.
- An export whose enhancement cannot be built (no CLI, or no license) refuses instead of exporting plain panels.

## Consequences

- Users with RC Astro licenses get the PixInsight-quality step inside AstroMosaic. Users without them see a disabled menu item and nothing else changes.
- AstroMosaic's own license and distribution ([Q-005](../../questions_open_topics.md#q-005---application-licensing-and-distribution-model)) are unaffected, because nothing of RC Astro is distributed.
- RC Astro's license forbids using its outputs to train models. Enhanced frames are therefore excluded from the planned sky-mask training samples.
- The enhancement cache can reach about 10 GB for a 23-panel project. It has its own size limit and eviction.
- A project that relies on enhancement cannot export on a machine without the CLI until the user turns enhancement off. This is deliberate, so that an incomplete export never looks complete.
- CI tests use a fake CLI. Real runs are checked only on machines with the licensed tool.

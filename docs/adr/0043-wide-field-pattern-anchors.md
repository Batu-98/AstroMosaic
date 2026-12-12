# ADR-0043 Wide-field pattern anchors from a bundled star catalog

- **Date** 2026-12-12
- **Status** Accepted. The catalog ships as a separately licensed data component (owner decision 2026-12-12, [Q-070](../../questions_open_topics.md#q-070---gaia-dr4-and-bright-star-data-license-for-a-bundled-catalog)). Stage [R8](../core_base_update.md#r8--wide-field-star-catalog-and-pattern-anchors), [design](../superpowers/specs/2026-12-12-r8-wide-field-catalog-design.md).

## Context

Anchors come from WCS sidecars or ASTAP solves of a central crop ([plan, Section 5.3](../core_base_update.md#53-multi-anchor-sky-placement)). ASTAP solves few wide-angle panels (0 of 5 on `pano16-denoise`, 10 of 23 on `panaroma1`, 0 of 7 public wide-angle panels), costs up to 30 s per failed panel and must be installed separately with its catalogs. Without an anchor the mosaic has no sky WCS and the lens is not calibrated against the catalog. Gaia DR4 was released on 2026-12-02.

## Decision

- Add a third anchor source, `wide-pattern`: detected sky-mask stars become unit rays through the lens group's seed model, four-star angle patterns are looked up in a precomputed index, and a candidate rotation is accepted only above a log-odds threshold against chance matches. It produces an ordinary `AnchorCandidate`; the existing correctness and majority checks, catalog matching and bundle adjustment are unchanged.
- Build a small star catalog and pattern index of our own from Gaia DR4 (down to G 9–10, measured), with a bright-star supplement for stars Gaia lacks or saturates. A reproducible builder script queries the ESA archive by TAP; the component carries a manifest with queries, hashes, licenses and credit lines, and its own version.
- The same catalog serves catalog matching (Section 5.3 step 5) when ASTAP is not configured. ASTAP crops stay for narrow fields and as a fallback.
- Implement the method ourselves over the existing camera model, following tetra3 (Apache-2.0) for patterns and astrometry.net / SetiAstro (GPL-3) for verification.

## Consequences

- Nightscape projects can be anchored without ASTAP. Solve time is bounded at 10 s per panel instead of 30 s per failed ASTAP crop.
- Gaia data are under CC BY-NC 3.0 IGO, not the GPL. The catalog is a separate data component with its own license and credit ("ESA, Gaia DPAC"), installed with the Windows package in `catalog/`. The bright-star supplement comes from the Hipparcos new reduction table of the same ESA archive.
- A new manifest version records `wide-pattern` anchors and the catalog version.
- A wrong pattern match is the main new risk; the log-odds gate, the frame majority check and a synthetic false-positive test guard it.

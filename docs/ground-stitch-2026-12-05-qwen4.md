# Ground-stitch section code review (S2)

- **Date:** 2026-12-05
- **Reviewer:** qwen4 (agent review, no code changes)
- **Scope:** the S2 ground-stitch section at commit `a557a35` (merge of `sg2-ground-stitch`):
  - [`alignment/ground_links.py`](../src/astromosaic/alignment/ground_links.py) — pair matching (ratio test, RANSAC over rotations, refit)
  - [`alignment/ground_solution.py`](../src/astromosaic/alignment/ground_solution.py) — persisted manifest section, format 1
  - [`alignment/ground_solve.py`](../src/astromosaic/alignment/ground_solve.py) — ground bundle adjustment with held-out residuals
  - [`pipeline/ground_stitch_features.py`](../src/astromosaic/pipeline/ground_stitch_features.py) — SIFT detection on ground masks
  - [`pipeline/ground_align.py`](../src/astromosaic/pipeline/ground_align.py) — pipeline entry `align_ground`
  - Tests: `tests/numerical/test_ground_stitch_features.py`, `test_ground_links.py`, `test_ground_solve.py`, and the ground-related integration tests.

## Verdict

The section is well built and consistent with the project rules in AGENTS.md: numerical code is
Qt-free and GPU-free, types are annotated, dataclasses are frozen and validated, the pipeline entry
is cancellation-aware and isolates per-panel failures, and the persisted schema is versioned and
strictly decoded. Tests pass (25 numerical, 58 integration ground tests passed, 18 skipped as
real-data tests). The findings below are maintainability and clarity items, not correctness defects
found in the tested paths.

## Strengths

1. **Clean layering.** Features (detection) → links (pair matching) → solve (bundle adjustment) →
   solution (persistence) → `ground_align` (entry). Each module has one job; the pipeline entry
   composes them without leaking algorithms into the UI or CLI.
2. **Deterministic held-out residuals.** `held_out_mask` seeds with `[seed, left, right, count]`,
   so held-out sets are reproducible and independent of execution order; unmeasurable held-out
   matches get a finite penalty (image diagonal) that keeps them in the percentiles instead of
   silently improving the report.
3. **Memory discipline.** `_ratio_matches` chunks the descriptor distance block (never an N×M
   matrix), `_ransac` bounds its scoring block at ~1M×3 float64 values, and `_view` reserves an
   explicit byte budget per SIFT view. This matches the AGENTS.md resource rules.
4. **Gates measured on real data.** The acceptance constants (`_RATIO`, `_INLIER_RADIUS_PX`,
   `_MIN_INLIERS`, `_MIN_SPREAD`, `_MAX_PER_CELL`) carry comments naming the dataset
   (pano16-denoise) and the run date, which is exactly the evidence style the plan requires.
5. **Strict persistence.** `GroundSolution.from_json` rejects booleans where integers are expected,
   validates the 64-hex fingerprint, the format version, and panel/link consistency through the
   dataclass `__post_init__` checks. A stale solution is dropped when the sources change
   (`ground_sources_key`).
6. **Resilient pipeline entry.** Per-panel detection errors (OSError, ValueError) become unplaced
   reasons while other panels continue; a missing OpenCV backend fails the whole stage once rather
   than every panel; progress and cancellation are checked between units of work.

## Findings

Ordered by importance. None blocks the merge; F1 and F3 are worth a small follow-up commit.

### F1 — Private symbols imported across modules (maintainability)

`ground_links.py` imports `_batch_rotations` and `_spread` from `alignment/links.py`. Underscore
names are module-private by Python convention; using them from another module makes both modules
fragile under refactoring and hides the dependency from readers. `_spread` also swallows every
exception around `Delaunay` (`except Exception`), which is defensible for degenerate point sets but
should be visible at the call site.
**Suggested follow-up:** promote the two helpers to public names (e.g. `batch_rotations`,
`coverage_spread`) or move them to a small shared module, and keep the `# noqa` rationale comment
with the definition.

### F2 — Undocumented magic numbers

- `_view` in `ground_stitch_features.py`: `reserve = 272 * width * height + 8 * _MIB`. The 272
  bytes-per-view-pixel factor (SIFT pyramids, native buffers, capped descriptors) has no derivation
  comment; a one-line note on how it was measured would help future budget changes.
- `SIFT_create(contrastThreshold=0.018, ...)`: no comment on where 0.018 came from.
- `ground_links.py` constants are documented as a group; consider one sentence per constant or a
  short table in the module docstring.

### F3 — `GroundPlacement.matches` counts inliers, not fit matches (clarity)

`solve_ground` accumulates `matches[panel]` from the full inlier lists of the accepted links, while
the bundle fit uses only the `~held-out` subset (`fitting_link`). The docstring of
`GroundPlacement` says only "placement of one project panel". Either document that `matches` is the
number of accepted inlier correspondences (including held-out ones) or count the fit matches, so
the persisted number has one unambiguous meaning.

### F4 — Mixed-size projects cannot ground-stitch at all (design limitation)

`align_ground` picks one lens (first sky-placed panel whose size matches a labelled panel) and marks
every labelled panel with a different source size as `"no lens group"`. A project mixing two panel
sizes therefore gets zero placed panels even when each size group is internally consistent. The
per-panel reason is at least clear, but the limitation is not stated in the user-facing docs.
**Suggested follow-up:** document it in the workflow docs, or extend the stage to solve one size
group at a time in a later phase.

### F5 — `_SIFT_LOCK` serializes detection (accepted trade-off, record it)

The module-global lock forces one SIFT worker per process, which is intentional (the comment says
so) and protects against OpenCV thread oversubscription. It means detection time scales linearly
with panel count on an idle machine. This is a reasonable decision under AGENTS.md §6; consider
recording it in the R-stage notes so it is not "optimized" away later without measurement.

### F6 — Silent empty results lose their cause (observability)

`detect_ground_features` returns empty features when the thumbnail has fewer than 64 valid pixels or
when no allowed cell survives the margin filter. The panel then reports `"no ground features"` with
no way to tell "mask too sparse", "margin too large", or "detection found nothing". A distinct
reason string per case would make mask tuning on real data faster.

### F7 — O(n²) candidate pairs for ground panels (scale note)

`candidate_pairs` tries every pair that includes at least one ground panel, so a project with many
ground panels matches all of them against each other. With the current chunked matching this is
affordable for panorama-sized sets (tens of panels), but a large set would benefit from a predicted
overlap prefilter for ground-vs-ground pairs as well. Not urgent.

### F8 — Minor style items

- Two `# type: ignore[arg-type]` on `**base` in `match_ground_pair`; a typed dict or explicit
  kwargs would remove the ignores.
- `_ransac` adds the pre-filter block size to `tried` before dropping non-distinct samples, so the
  classic RANSAC stopping count slightly overstates the work done. Harmless, but worth a comment.
- `ground_solve.py` line 163 `assert link.left_indices is not None` inside a loop over `used` — the
  invariant is established by `match_ground_pair`; an assert is fine, but a comment naming the
  invariant would help.

## Checks performed

- `poetry run pytest tests/numerical/test_ground_stitch_features.py tests/numerical/test_ground_links.py tests/numerical/test_ground_solve.py`: **25 passed**.
- `poetry run pytest tests/integration -q -k ground`: **58 passed, 18 skipped** (skips are the real-data acceptance tests, per the Phase 6/7 data rules).
- Working tree clean at `a557a35`; no code changes were made for this review.

## Suggested next steps

1. Small follow-up commit for F1 (public helper names) and F3 (document or fix `matches`).
2. F2/F6 comments and distinct empty-result reasons when the next change touches these files.
3. F4 wording in the workflow docs; decide in a later phase whether multi-size projects need
   per-size-group solving.
4. Track F1–F8 under the register entry added in `questions_open_topics.md`.
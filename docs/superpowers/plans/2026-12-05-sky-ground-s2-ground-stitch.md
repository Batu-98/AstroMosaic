# Sky and Ground S2: Ground Stitch Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Deliver stage S2 of the sky and ground workflow: a ground solution, one rotation per ground-contributing panel, found from masked ground features and saved beside the sky alignment. No change to rendering (that is S3).

**Architecture:**
- A Qt-free feature step finds SIFT features only inside each panel's ground label, shrunk from the ridge.
- A pair step matches them and fits a pure rotation by RANSAC, with the lens taken from the sky solution. It returns the existing `PairLink`, so the existing bundle adjuster (`alignment/bundle.py`) runs on ground matches with the lens held fixed.
- The result is a `GroundSolution` stored in the project (manifest 17) with a sources key that includes the masks and roles, so a mask edit makes it stale.
- The sky solution is never modified.

**Tech Stack:** Python 3.13, NumPy, SciPy, OpenCV (SIFT, CLAHE; already a main dependency), PySide6 (panel list only), pytest. Run tools from `.venv\Scripts\`.

**Spec:** [docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md](../specs/2026-12-04-sky-ground-workflow-design.md), Section 7.2 and Section 11 (S2). Builds on [S1](2026-12-05-sky-ground-s1-roles-and-masks.md), merged into `main`.

## Global Constraints

- Use `.venv\Scripts\python.exe`, `pytest.exe`, `ruff.exe check src tests` and `mypy.exe`. The mypy baseline is 22 errors; do not add any.
- New processing modules import no PySide6 (AGENTS.md §4). Long work checks `context.check_cancelled()` and reports progress through `JobContext`.
- Float64 geometry (rays, rotations), float32 image data. Memory stays bounded: panels are read through `read_thumbnail` or tiles with the project's `working_bytes` budget, never whole at full size.
- *Simple* mode behavior and output stay unchanged. A project without a ground solution keeps manifest version 16; version 17 is written only when `ground_solution` is present.
- The sky solution (`MosaicProject.alignment`) is read-only here. A test proves it is unchanged after a ground solve.
- Ground residual target: 20% of each pair's inlier matches are held out of the fit; on them the residual is ≤ 1.5 px P95 at full resolution on `pano16-denoise`. This is **reported, not a gate** (product-first preference). A miss is recorded with its cause in `progression.md`.
- Real observational data only for the acceptance run (AGENTS.md §7). Unit tests use synthetic images with a known rotation.
- English UI and log text. Panel list labels: "Ground placed", "Ground unplaced", "Ground stale".
- Keep each file's existing line endings (many are CRLF).
- Commits end with `Co-Authored-By: Claude Sonnet 5.5 <noreply@anthropic.com>`. Work on branch `sg2-ground-stitch`, merged into `main` with `--no-ff`.

## Review Focus

1. **A *Sky + Ground* panel whose ground label is thinner than the boundary margin** (a strip of terrain at the bottom). Expected: zero features, the panel is reported as "no ground features" and shown *Ground unplaced*; the other panels still solve. Test in Task 2.
2. **A pair of repetitive or low-texture terrain (snow, water) whose matches fit an almost-identity rotation.** Expected: rejected by the spread gate, not accepted as a link. Test in Task 3.
3. **Ground alignment requested while the sky alignment is missing or stale.** Expected: a clear error naming the missing sky alignment; nothing is written. Test in Task 5.
4. **A mask edit or a role change after the ground solve.** Expected: `current_ground_solution()` returns `None`, while `current_alignment()` still returns the sky solution. Test in Task 1.
5. **A ground panel with no link to any other panel, and two ground groups that do not link.** Expected: the unlinked panel is *Ground unplaced*; each group is solved in its own frame and reported; no exception. Test in Task 4.

---

### Task 1: Ground solution model, storage and staleness

**Files:**
- Create: `src/astromosaic/alignment/ground_solution.py`
- Modify: `src/astromosaic/storage/project.py` (`MosaicProject.ground_solution`, `ground_sources_key`, `current_ground_solution`, encode and decode, `_WORKFLOW_SCHEMA_VERSION = 17`)
- Test: `tests/integration/test_sky_ground_project.py`

**Interfaces:**
- Produces in `ground_solution.py`:
  - `GroundStatus = Literal["placed", "unplaced"]`
  - `GroundPlacement` (frozen dataclass): `status: GroundStatus`, `group: int | None`, `rotation_vector: tuple[float, float, float] | None` (rotation taking the panel's camera rays into its group frame), `matches: int`, `reason: str | None`.
  - `GroundLinkStat` (frozen dataclass): `left: int`, `right: int`, `inliers: int`, `held_out: int`, `held_out_p50_px: float | None`, `held_out_p95_px: float | None`.
  - `GroundSolution` (frozen dataclass): `sources_key: str`, `panels: tuple[GroundPlacement, ...]` (one per project panel), `links: tuple[GroundLinkStat, ...]`, `held_out_p95_px: float | None`, `application_version: str`; methods `to_json() -> dict[str, object]` and `from_json(value: object, panel_count: int) -> GroundSolution`.
- Produces on `MosaicProject`:
  - field `ground_solution: GroundSolution | None = None`, added last.
  - `ground_sources_key() -> str`: SHA-256 over `alignment_sources_key()`, and for each panel its `role` and, when it has a mask, the mask's `labels` bytes and `source_size`. Panels with role `sky` contribute only their role.
  - `current_ground_solution() -> GroundSolution | None`: the saved solution while `sources_key == ground_sources_key()` and the panel count matches, else `None`.

- [ ] **Step 1: Write the failing tests** in `tests/integration/test_sky_ground_project.py`, reusing that file's project fixtures:
  - `test_ground_solution_round_trips`: save a project with a `GroundSolution`, reload, assert equality and `schema_version == 17` in the manifest.
  - `test_project_without_ground_solution_stays_version_16`: a *Sky + Ground* project with masks and no solution saves as 16.
  - `test_mask_edit_makes_ground_solution_stale`: after `replace` of one panel's `source_mask`, `current_ground_solution()` is `None` and `current_alignment()` is unchanged.
  - `test_role_change_makes_ground_solution_stale`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/integration/test_sky_ground_project.py -k ground_solution -v`. Expected: FAIL (`ground_solution` missing).
- [ ] **Step 3: Implement** `ground_solution.py` with the signatures above (validate: key is 64 hex characters, finite rotation vectors, `placed` requires a rotation and a group, `unplaced` requires a reason), then the project fields, key and manifest changes. Older manifests (≤ 16) with a `ground_solution` entry are rejected like the existing `workflow` check.
- [ ] **Step 4: Run** the same command. Expected: PASS. Then `.venv\Scripts\pytest.exe tests/integration/test_project.py -q`. Expected: PASS (no regression).
- [ ] **Step 5: Commit** `feat: ground solution model and manifest 17`.

### Task 2: Masked ground features

**Files:**
- Create: `src/astromosaic/pipeline/ground_stitch_features.py`
- Test: `tests/numerical/test_ground_stitch_features.py`

**Interfaces:**
- Consumes: `SourceMask` (`core/masks.py`: `read_labels`, `grid`, labels `SKY = 1`, `FOREGROUND = 2`), `read_thumbnail` (`pipeline/masking.py`), `PanelSource` (`io`), `LensIntrinsics.pixels_to_rays`.
- Produces: `GroundFeatures` (frozen dataclass): `panel: int`, `x`, `y` (float64 zero-based source pixels), `descriptors` (float32, N×128), `rays` (float64, N×3, unit vectors in the panel camera frame), `source_size: tuple[int, int]`, `ground_cells: int`.
- Produces: `detect_ground_features(source: PanelSource, mask: SourceMask, lens: LensIntrinsics, panel: int, budget: int, context: JobContext, *, margin_cells: int = 2, max_features: int = 2000) -> GroundFeatures`.

- [ ] **Step 1: Write the failing tests.**
  - `test_features_stay_inside_the_ground_label_margin`: a synthetic textured image with a mask whose upper half is sky; every returned `(x, y)` lies in a ground cell whose distance to the nearest sky cell is ≥ `margin_cells` cells.
  - `test_no_features_on_a_strip_thinner_than_the_margin`: the Review Focus 1 case; returns `GroundFeatures` with `x.size == 0` and no exception.
  - `test_dark_terrain_gives_features`: the same texture scaled to 2% brightness still yields at least 100 features (proves the CLAHE step).
  - `test_rays_are_unit_vectors`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_ground_stitch_features.py -v`. Expected: FAIL (module missing).
- [ ] **Step 3: Implement** `detect_ground_features`. Read a reduced cache level through `read_thumbnail` with the budget (reuse the view logic of `pipeline/ground_features.py::_feature_view`, copying its size rule rather than importing a private name; that module is retired in S5). Apply CLAHE to an 8-bit stretch of the log-compressed image, run `cv2.SIFT_create` with the ground label eroded by `margin_cells` as the detection mask, keep the strongest `max_features` with at most 12 per grid cell, and convert the keypoints to full-resolution source coordinates (`_source_coordinate` rule in the same module).
- [ ] **Step 4: Run** the test file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: masked ground feature detection`.

### Task 3: Ground pair matching on a pure rotation

**Files:**
- Create: `src/astromosaic/alignment/ground_links.py`
- Test: `tests/numerical/test_ground_links.py`

**Interfaces:**
- Consumes: `GroundFeatures` (Task 2), `PairLink` (`alignment/links.py`), `LensIntrinsics`, `predicted_overlap(lens, left_to_right)` (`alignment/graph.py`).
- Produces: `match_ground_pair(left: GroundFeatures, right: GroundFeatures, *, seed: int = 0) -> PairLink`. The returned `PairLink` carries `rotation_vector` (left camera rays to right camera rays), `left_indices` and `right_indices` into the features' arrays, `inliers`, `spread`, and `residual_p50_px` / `residual_p95_px` of the inliers at the feature's pixel scale.
- Produces: `candidate_pairs(panels: Sequence[int], roles: Mapping[int, PanelRole], sky_rotations: Mapping[int, FloatArray], lens: LensIntrinsics) -> list[tuple[int, int]]`: pairs of *Sky + Ground* panels whose predicted overlap from the sky rotations is ≥ 0.02, plus every pair that includes a *Ground* panel.
- Gates (module constants, left to the builder to tune, start here): ratio test 0.8, RANSAC inlier radius 3 px at full resolution, `_MIN_INLIERS = 12`, `_MIN_SPREAD = 0.15` of the overlap area inside the inlier hull.

- [ ] **Step 1: Write the failing tests.**
  - `test_recovers_a_known_rotation`: two synthetic feature sets generated from one random point cloud and a known 0.7° rotation, 15% outliers; the recovered rotation matches to 0.01° and `accepted` is true.
  - `test_unrelated_features_are_rejected`: independent random features give `accepted == False`.
  - `test_clustered_almost_identity_matches_are_rejected` (Review Focus 2): 60 matches inside a 40 px patch, `accepted == False` with reason containing "spread".
  - `test_candidate_pairs_use_predicted_overlap_and_all_ground_pairs`.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_ground_links.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** both functions. Ratio-test with a brute-force or `cv2.BFMatcher` kNN, then RANSAC over rotations from 3-match minimal samples (`scipy.spatial.transform.Rotation.align_vectors` on ray pairs), refit on the inliers. Compute `spread` the same way `links._spread` does (reuse it if its signature fits, otherwise a local convex-hull ratio).
- [ ] **Step 4: Run** the test file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: ground pair matching`.

### Task 4: Ground bundle adjustment with held-out residuals

**Files:**
- Create: `src/astromosaic/alignment/ground_solve.py`
- Test: `tests/numerical/test_ground_solve.py`

**Interfaces:**
- Consumes: `adjust_component(panels, links, stars, lens, *, lens_terms=(), extended_terms=())` and `graph_components(links)` from the existing modules; `GroundFeatures`; `GroundSolution`, `GroundPlacement`, `GroundLinkStat`.
- Produces: `solve_ground(features: Mapping[int, GroundFeatures], links: Sequence[PairLink], lens: LensIntrinsics, panel_count: int, sources_key: str, version: str, *, holdout_fraction: float = 0.2, seed: int = 0) -> GroundSolution`.
- Behavior: for each accepted link, hold out `holdout_fraction` of the inlier matches (seeded, at least 1 when the link has ≥ 5 inliers); fit the adjuster on the rest through `StarList` wrappers (`x`, `y` from the features, zeros for the unused fields, an all-true `coverage` of the right shape); one panel per component is the gauge reference (the adjuster's own reference rule); then evaluate each held-out match by rotating the left ray into the right frame with the solved poses, projecting with `lens`, and measuring the pixel distance to the right feature. The solution's `held_out_p95_px` is the P95 over all held-out matches. A panel in no accepted link, or without features, is `unplaced` with a reason.

- [ ] **Step 1: Write the failing tests.**
  - `test_five_panel_chain_recovers_rotations`: five synthetic panels with known rotations, links between neighbours; the solved relative rotations match to 0.01° and `held_out_p95_px < 0.5`.
  - `test_held_out_matches_are_not_in_the_fit`: poison the held-out matches (move them 30 px) and assert the placed rotations barely change while `held_out_p95_px` is large (proves they are only measured).
  - `test_unlinked_panel_is_unplaced` and `test_two_groups_are_solved_separately` (Review Focus 5): two chains without a link give two group numbers and no exception.
  - `test_lens_is_kept`: the solution's group lens equals the input lens (`lens_terms=()`).
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/numerical/test_ground_solve.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `solve_ground` as described. If `adjust_component` rejects empty `lens_terms`, add a minimal "lens held" path to it and cover the change with the existing `tests/numerical` bundle tests.
- [ ] **Step 4: Run** the test file and `.venv\Scripts\pytest.exe tests/numerical -q -k "bundle or links"`. Expected: PASS.
- [ ] **Step 5: Commit** `feat: ground bundle adjustment with held-out residuals`.

### Task 5: Pipeline entry point and the sky-unchanged guarantee

**Files:**
- Create: `src/astromosaic/pipeline/ground_align.py`
- Test: `tests/integration/test_ground_align.py`

**Interfaces:**
- Consumes: Tasks 1–4; `MosaicProject.current_alignment()`; `AlignmentSolution.camera(index)` for each panel's lens and sky rotation; `open_panel`.
- Produces: `GroundAlignResult` (frozen dataclass): `solution: GroundSolution`, `report: dict[str, object]`.
- Produces: `align_ground(project: MosaicProject, budget: int, context: JobContext) -> GroundAlignResult`. It raises `ValueError("Ground alignment needs a current sky alignment; align the sky first.")` when `current_alignment()` is `None`, and when no panel has a ground label. The report has keys `panels` (status, reason, matches per panel, one-based numbers), `links` (inliers, held-out count, held-out P50 and P95), `groups`, `held_out_p95_px`, `seconds`.

- [ ] **Step 1: Write the failing tests** with synthetic image files in a temporary project (the existing helpers in `test_sky_ground_project.py` build such projects):
  - `test_ground_align_places_all_panels`: three overlapping synthetic ground panels with known rotations are all `placed`.
  - `test_sky_alignment_is_unchanged`: compare `project.alignment` before and after (`==`).
  - `test_requires_a_current_sky_alignment` (Review Focus 3): stale or missing sky alignment raises and returns nothing.
  - `test_progress_and_cancellation`: cancelling mid-run raises the project's cancellation exception and leaves the project untouched.
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/integration/test_ground_align.py -v`. Expected: FAIL.
- [ ] **Step 3: Implement** `align_ground`: candidate panels are those with role ≠ `sky` and a mask; detect features per panel (progress per panel), build candidate pairs, match each, then `solve_ground` with `project.ground_sources_key()`. The caller stores the result with `replace(project, ground_solution=result.solution)`.
- [ ] **Step 4: Run** the test file. Expected: PASS.
- [ ] **Step 5: Commit** `feat: ground alignment pipeline entry`.

### Task 6: CLI and desktop surface

**Files:**
- Modify: `src/astromosaic/cli/__init__.py` (`_run_align`, the `align` subparser: `--no-ground`)
- Modify: the desktop panel table and align action (find them with `graphify query "panel table role column align action"`)
- Test: `tests/integration/test_sky_ground_project.py` (CLI), `tests/integration/test_desktop_sky_ground.py` (desktop)

**Interfaces:**
- Consumes: `align_ground`, `GroundSolution`, `MosaicProject.current_ground_solution()`.
- Behavior (CLI): in a *Sky + Ground* project `align` runs the ground stage after the sky stage and `--save` stores both; the JSON report gains `"ground"` (the Task 5 report) and `"gap"` is left for S3. `--no-ground` skips it. *Simple* projects behave as before.
- Behavior (desktop): the align action runs the ground stage after the sky stage in *Sky + Ground* mode, on the worker thread with progress; the panel table shows "Ground placed", "Ground unplaced" or "Ground stale" for ground-contributing panels; a stale state offers no silent re-run.

- [ ] **Step 1: Write the failing tests.** CLI: `test_align_reports_ground_stage` on the synthetic project; `test_align_no_ground_matches_simple_output`. Desktop (offscreen Qt): `test_panel_table_shows_ground_states`, including "Ground stale" after `apply_mask_estimates` on a panel.
- [ ] **Step 2: Run** the two test files with `-k ground`. Expected: FAIL.
- [ ] **Step 3: Implement** the CLI flag and report key, then the desktop worker call and the table column text. Open any test window on the second monitor when one exists (AGENTS.md §7).
- [ ] **Step 4: Run** `.venv\Scripts\pytest.exe tests/integration -q`. Expected: all pass apart from the existing skips.
- [ ] **Step 5: Commit** `feat: ground stage in the align command and the panel table`.

### Task 7: Real-data acceptance run and records

**Files:**
- Modify: `progression.md`, `questions_open_topics.md` (Q-055 next action), `docs/superpowers/specs/2026-12-04-sky-ground-workflow-design.md` (§7.2 final gate values), `docs/core_base_update.md` (S2 line)
- Test: `tests/integration/test_real_ground_align.py` (real data, skipped when the set is absent, following the skip pattern of `test_real_solve_diagnostics.py`)

- [ ] **Step 1: Write the real-data test** for `pano16-denoise`: run sky `align`, `auto-masks`, then `align_ground`; assert every adjacent pair has an accepted link and the sky solution is unchanged; **record, do not assert**, the held-out P95 (print it into the report file the test writes to the scratchpad).
- [ ] **Step 2: Run** `.venv\Scripts\pytest.exe tests/integration/test_real_ground_align.py -v -s`. Expected: PASS, with the numbers.
- [ ] **Step 3: Run** the full suite, `.venv\Scripts\ruff.exe check src tests` and `.venv\Scripts\mypy.exe`. Expected: all tests pass, Ruff clean, mypy at the 22-error baseline.
- [ ] **Step 4: Run the same on `pano16` and `panaroma1`** and note each set's links, unplaced panels and held-out P95. If the P95 is above 1.5 px, record the cause (for example parallax for approach C) in Q-055 and in the entry.
- [ ] **Step 5: Append** the S2 entry to `progression.md` above "## Entry Template" (what changed, the numbers, next step S3) and update the "Current State" summary.
- [ ] **Step 6: Commit** `docs: record S2 ground stitch results`; merge into `main` with `--no-ff` after the owner reviews the numbers.

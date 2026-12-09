# R6b: manual control points and lens groups

Planned stage [R6b](../../core_base_update.md#r6b--manual-control-points-and-lens-groups). The owner asked on 2026-12-09 to finish the plan without further questions, so the lead chose this design; [ADR-0042](../../adr/0042-manual-control-points.md) records the decision.

## 1. Intent

Align links sky panels by star patterns and ground panels by SIFT features. When a panel has too few stars in the overlap (a reduced mask, clouds, a short exposure) or too little shared ground texture, it stays *unlinked* (sky) or *Ground unplaced*. Today the user can only change masks and try again. R6b lets the user tell the solver which points correspond, and lets the user decide which panels share one lens.

## 2. Scope

1. **Control pairs.** A project stores, for a pair of panels and a layer (sky or ground), up to 20 point correspondences in source pixels.
2. **Sky recovery.** When the automatic star match of a pair is rejected and the pair has sky control points, Align fits the rotation from the points and runs the existing guided star matching from that rotation. The link joins the panel graph like an automatic link and is marked *manual*.
3. **Ground recovery.** When a ground pair has ground control points, the pair is always matched, even when the sky rotations do not predict an overlap. The rotation comes from the points; descriptor matches that agree with it are added; the manual points themselves join the link as features.
4. **Lens groups.** A panel may carry a lens group name. Panels with a name link only with panels of the same name; panels without one keep the automatic grouping (image size, projection, focal length within tolerance).
5. **Desktop.** A *Control Points* dialog (More menu and the panel context menu) shows two panels side by side; clicking a point on the left and then on the right adds a pair. Pairs can be removed. A *Lens Groups* dialog lists the panels with an editable group name. Every change is one undo step.
6. **CLI parity.** `project set-control-points` (`--add` keeps saved points, `--clear` removes them), `project control-points` (list) and `project set-lens-group` (with `--auto`).

## 3. Numerical rules

- **Sky snapping.** Each sky control point moves to the nearest detected star within 12 px (about 1.5 pixels of the editor's 768 px panel view), scaled from 1 at the center to 2 at the corners like the automatic match radii. A point without a star nearby is reported and left out.
- **Sky fit.** At least two snapped pairs are needed. The rotation is the Kabsch fit of their camera rays with the panel lens held fixed. Every snapped pair must agree with the fit within 25 px (the loose radius of the automatic match); otherwise the link is rejected with the pair that disagrees, so a typing or clicking error does not distort the mosaic.
- **Sky guided match.** From that rotation, the mutual-nearest matching runs at 25, 12, 6 and 3 px, as in the automatic match, with the lens held. The snapped manual pairs are always kept. The link is accepted with at least 3 matches in total. The chance-coincidence gate of the automatic match does not apply, because the user asserts the correspondence; the report shows the inlier count and the residuals so the user can judge it.
- **Ground fit.** At least three pairs are needed (a ground rotation from two points is too sensitive to click error at the feature scale of about 10 px). The manual points are appended to both panels' feature lists, the rotation is fitted from them, and ratio matches within the automatic inlier radius of that rotation are added; refitting follows the automatic rule. The coverage-spread gate does not apply to a manual link.
- **Precedence.** An accepted automatic link wins over control points; control points recover rejected or missing links only. The *manual* reason and the count of manual points appear in the Align report and the CLI JSON.

## 4. Data model

- `astromosaic.alignment.control_points`: `ControlPair(layer, left, right, points)` with `left < right` and `points` a tuple of `(left_x, left_y, right_x, right_y)` in zero-based source pixels. Validation: distinct panels, finite coordinates, at most 20 points.
- `MosaicProject.control_pairs: tuple[ControlPair, ...]`, at most one entry per (layer, left, right).
- `ProjectPanel.lens_group: str | None` (1-40 printable characters).
- Manifest version 19 stores both. Older readers refuse the file, as for every new manifest field. Control points do not change the alignment and ground solution keys: adding points keeps the current solutions, and the next Align uses the points. Lens groups change which panels link, so a lens group change also leaves the solutions in place until the next Align.

## 5. Acceptance

- Synthetic test (cloud): two star panels whose overlap is masked down until the automatic match is rejected; three manual pairs recover the link with a rotation within 0.05° of the truth.
- Ground synthetic test: a ground pair without shared features is placed from three manual points.
- Lens group test: two panels with equal optics but different group names do not link; the same names link.
- Undo and redo restore control pairs and lens groups in the desktop.
- Real data (owner workstation, R7): one `pano16-denoise` panel with its mask reduced is recovered with at most three star pairs.

## 6. Out of scope

- Automatic suggestions of candidate pairs.
- Per-group lens parameters other than the existing per-panel optics; a group shares the lens fit that Align already computes per group.

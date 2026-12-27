# Match star colors between panels

- **Date** 2026-12-27
- **Status** Rejected after measurement on 2026-12-27, before any product code. The first section says why; the plan below it is kept as history.
- **Depends on** *Auto color* on the branch `panorama-color` ([design](2026-12-27-panorama-color-design.md)), whose star measurement it reuses.

## Why it was rejected

The first step of the work was to check whether the difference really belongs to the panels. It does not. The step values below are in stops, red/green and blue/green, on stars the fit did not see.

| Check | `pano16-denoise` | `panaroma1` |
|---|---|---|
| Spread between panels, stars outside the overlaps, today | 0.137 / 0.244 | 0.087 / 0.163 |
| The same with a correction per panel | 0.164 / 0.280 (worse) | 0.126 / 0.181 (worse) |
| Step inside the overlaps, today | 0.729 / 0.421 | 0.168 / 0.147 |
| With a correction per panel | 0.712 / 0.387 | 0.163 / 0.121 |
| With one term for the place in the frame, the same in every panel | 0.206 / 0.132 | 0.099 / 0.118 |

- **The color of a star depends on its place in the frame.** One pattern for all panels explains far more than a value per panel. In a single row of panels such a pattern looks like a panel difference, which misled the plan.
- **The panels themselves have the same color.** In broad light the TIFFs of `pano16-denoise` agree with their camera files within 0.05 stop in every panel. A white balance per file is not the cause. The assumption of *Standard*, one gain for all channels, holds for both sets.
- **A color correction by place in the frame is no option now.** On `pano16-denoise` it would be more than a stop at the corner and would tint a sky that already matches. On `panaroma1` a good part of it comes from the measuring window: at full resolution red changes by 0.06 stop from center to edge instead of 0.24.
- **Still possible:** panels from different cameras or with a different white balance. No such set is available. With one, this plan can be taken up again.

The check led to one improvement of *Auto color*: it now uses only stars of magnitude 6.5 to 7.5 ([design](2026-12-27-panorama-color-design.md#measured-on-2026-12-27)).

## Intent

*Auto color* sets one color for the whole panorama. The same star can still have a different color in two neighboring panels. An optional correction per panel shall remove that difference automatically. The user sets nothing per panel. The owner allows a revision of the *Standard* brightness matching for it (2026-12-27).

## Why the panels differ today

*Standard* gives each panel one gain for all three channels, measured on green star light. Red and blue star light was found too noisy for the few stars it reads. When a panel really has another color, only the offset per channel can follow. The sky background then matches, but stars and the Milky Way keep the wrong color, and dark areas get a tint.

## What was measured

The step is the color difference of the same stars in two overlapping panels, in stops, red/green and blue/green, without the noise. The fit saw one half of the stars and was judged on the other half, six times.

| Method | `pano16-denoise` (5 TIFF, 7 overlaps) | `panaroma1` (23 RAW, 63 overlaps) |
|---|---|---|
| Today | 0.169 / 0.163 | 0.120 / 0.119 |
| Each panel to its catalog colors | 0.111 / 0.124 | 0.131 / 0.124 (worse) |
| **Same stars in both panels** | **0.105 / 0.056** | **0.114 / 0.087** |
| Same stars, plus a lens term | 0.106 / 0.060 | 0.108 / 0.087 |

- **The difference on `pano16-denoise` belongs to the panels.** Two methods agree (correlation 0.96 and 0.91). With the correction in the solve, the offsets that hid the difference shrink by a factor of four: red 0.189 to 0.046, blue 0.064 to 0.016 (thousandths). The largest panel term is 0.27 stop.
- **On `panaroma1` the gain is small.** Red hardly changes and the blue offsets grow from 0.85 to 1.30. The rest changes inside the panels, which one value per panel cannot correct.
- **Catalog colors alone are the wrong target.** They also contain the air, which reddens low panels, and errors toward the panel edges. The same star in two panels was seen through the same air.
- **No new seam in the sky.** Held-out sky steps with the correction, P95 in red/green/blue: `pano16-denoise` 1.38/0.93/1.58% to 1.36/0.93/1.10%, `panaroma1` 3.12/3.01/5.47% to 3.83/3.01/5.35%. Red on `panaroma1` gets a little worse.
- **The stars that *Standard* reads are too few.** Their red and blue made the step larger on `pano16-denoise` (0.197 / 0.239) and in red on `panaroma1` (0.163). The median is 60 and 20 stars per overlap, against 1023 and 297 catalog stars.
- **A lens term is not safe.** On `pano16-denoise` it reached -1.5 stops at the corner without a benefit.
- The fit takes 0.05 s or less. The solve has to run a second time.

## What the user sees

One more switch in *Light & Color*, below *Vignetting* and *Gradient*:

```text
  Match star colors   [on]   Star color step 0.17 -> 0.11 stops.
```

- Off by default, saved in the project, one undo step, and a normal preview update when it changes.
- It works with or without *Auto color*.
- When it cannot help, the picture stays as it is and the line gives the reason: *Run Align again to place the panels on the star catalog*, *Star catalog not found*, *Needs Standard brightness*, *Too few stars in the overlaps*, or *The panels already match*.
- CLI: `project set-photo --match-star-colors / --no-match-star-colors`.

## Approaches

1. **Gains per channel inside *Standard* (chosen).** Red and blue gains come from catalog stars that two panels share; the solve then fits offsets, gradients and vignetting with these gains held. The background stays matched, because it is fitted after the gains.
2. **Multiply the panels after *Standard*.** Simpler, but a gain of 0.1 stop also changes the sky of one panel by 7%, which is a visible seam.
3. **Match each panel to the catalog.** Made `panaroma1` worse, see above.
4. **Red and blue of the stars that *Standard* reads now.** No catalog needed, but too few stars.
5. **A color change inside each panel.** Could remove more on `panaroma1`. It needs a measurement of its cause first and is not in this plan.

## Rule

1. Run *Standard* as today. Its vignetting corrects the star light.
2. Read the catalog stars on the reduced level, as *Auto color* does. Keep the stars that two overlapping panels both show, with the same limit of three times the typical light. An overlap needs 30 of them.
3. For each overlap, add up the light of the shared stars per channel in both panels. The two red/green ratios give one equation, and so do the two blue/green ratios.
4. Solve all overlaps for one red and one blue term per panel, weighted by the number of stars. A prior of 0.15 stop pulls weakly linked panels to zero. In each connected group the reference panel of *Standard* keeps its color.
5. Judge the result on stars the fit did not see. Red and blue are used separately, and only when their step falls by at least 20%. By this rule `panaroma1` gets blue only.
6. Solve again with these gains held. Go back to the first solution when the held-out sky step of a changed channel rises by more than 0.5 percentage points at P95.

The limits in steps 5 and 6 are proposals from two sets and are checked in step 1 of the work.

## Changes in the code

| Place | Change |
|---|---|
| `photometry/star_match.py` (new) | Shared stars to panel terms and the judgement. Pure NumPy. |
| `pipeline/auto_color.py` | Split the star reading from the gain estimate, so both use one reading. |
| `photometry/tonal.py` | `log_gain_prior` may be given per channel. The achromatic star fit already keeps a difference between channels. |
| `pipeline/tonal_fit.py` | The second solve reuses the overlap samples and star pairs of the first. |
| `pipeline/mosaic.py` | Pass the setting, use the second solution, measure *Auto color* after it, report the result. |
| `photometry/photo_settings.py`, `storage/project.py` | The switch, in manifest version 23 if it lands before that version is released, else in version 24. |
| `ui/preview_settings_panel.py`, `cli/project.py` | Switch, status line and option. |

- The result has its own entry in the step store, with the first solution, the panels and the catalog in its key. `TonalSettings` gets no new field, because that would discard every stored solution.
- With the switch off, no line of the present path changes.
- The ground panels take the corrections of their sky panels as today, and the ground tone is fitted after that. The trial picture did not show how far this changes the ground, so step 3 checks it.

## Acceptance

1. Switch off: preview and exports of both real sets are bit-identical to before.
2. A known color error of 0.2 stop in one panel of a real set is found within 0.03 stop.
3. `pano16-denoise`: the step on unseen stars falls to 0.12 stop or less in red and 0.08 or less in blue.
4. `panaroma1`: no channel gets a larger star step or a P95 sky step more than 0.5 points higher.
5. No new color seam in the ground overlaps of either set.
6. Preview, detail windows, CPU export and GPU export use the same terms.
7. The first preview takes at most 5 s longer, the next ones do not.
8. Each reason above is shown, and the picture is then unchanged.
9. The owner compares both sets by eye.

## Order of work

1. `star_match.py` with tests, and the limits of the judgement on both sets. Stop here if the known error of acceptance 2 is not found.
2. Gains per channel in the solve, the second solve and the step store.
3. Both real sets: sky, ground, CPU and GPU export.
4. Project, CLI, switch and status line.
5. Guide, ADR and records.

## Open

- **Why the TIFF panels of `pano16-denoise` differ.** A white balance per file in the raw developer would explain it. The owner may know.
- **Mixed cameras.** One term per panel fits this case best, but no such set is available for a test.
- **Default.** The switch stays off until the owner has judged it. Making it a fixed part of *Standard* would change existing projects.

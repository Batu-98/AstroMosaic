# ADR-0048 Save view-independent steps and prepare previews in their own process

- **Date** 2026-12-26
- **Status** Implemented on branch `acceleration-stage-1`; waits for the owner's approval. [Q-081](../../questions_open_topics.md#q-081---zooming-and-panning-the-preview-is-slow), [Q-082](../../questions_open_topics.md#q-082---acceleration-infrastructure-for-preview-align-and-export)

## Context

Every preview computed the mask correction, the gap fits and the edge settings of all panels again, although only the view had changed. Turning the sky on `panaroma1` (23 RAW panels) took 54 s, and the view was blank for 47 s of it. The ground tone was fitted in the user's view, so its gains also changed with the view. The preview ran in the window's process and competed with it for Python's interpreter lock.

## Decision

- **Step store.** Results that do not depend on the view are saved by their inputs, in memory and on disk beside the decode cache (1 GiB, oldest use first): `cell-mask`, `gap-model`, `edge-strips`, `tonal` and `ground-tone`. Preview, export and CLI share them. A step's version number is raised whenever its code changes.
- **Ground tone on its own grid.** The gains are fitted on an equal-area grid that follows from the ground panels alone, at the position Align gave them. The view, crop, projection and ground offset do not change them. The owner decided this: where the user looks must not change the data.
- **Kept picture.** The viewer keeps its last picture during a rebuild and says when it is old.
- **Preview process.** One lasting process, spawned after the window is shown, runs previews, native detail and detail grids. A GPU scene is sent without its pixels, which the window opens from the same decode cache entries. A job that loses its process runs once more in a new one. After that the session goes on in the window's process, as before.

Everything here runs on the CPU, so PCs without a usable GPU get it too.

## Alternatives

- Results in memory only: opening a project again would compute everything once more.
- A process pool for the panels: the first mask pass reaches its target with threads, after a slow NumPy call was replaced.
- Shared memory for the panel images: the decode cache files already hold them.
- Keeping the ground tone fit in the user's view: 18 of 26 s after a turn on `panaroma1`, and gains that changed by 38 % (median) when the view turned.

## Consequences

- The ground brightness of existing *Sky + Ground* projects changes once. Against the former fit at the saved view the gains differ by 1.6 % (median) and at most 7.6 % on `panaroma1`, and by 0.4 % and 1.7 % on `s4_sg`. The sky and everything else stay bit-identical.
- Projects in which no panel is placed in both the sky and the ground lose one more step: the *Standard* brightness fit of the ground panels, which measured stars in the user's view. The change there is not measured.
- Preview and export keep separate ground tone fits, because they read different pixels. Scientific exports without cached pixels fit it each time.
- The preview process needs memory of its own.
- `ASTROMOSAIC_STEP_STORE=off` and `ASTROMOSAIC_PREVIEW_WORKER=off` turn the parts off.

# ADR-0049 Align in separate processes and keep the detected stars

- **Date** 2026-12-26
- **Status** Implemented on branch `acceleration-stage-2`; waits for the owner's approval. [Q-082](../../questions_open_topics.md#q-082---acceleration-infrastructure-for-preview-align-and-export)

## Context

Align used one CPU core. On `panaroma1` (23 RAW panels) star detection and pair matching took most of about three minutes, and every Align started again from the pixels. The star detection library holds Python's interpreter lock, so threads do not help.

## Decision

- **Processes.** Star detection, pair matching and ground features run in up to eight spawned processes with low priority. `ASTROMOSAIC_RENDER_WORKERS` limits them, as in the renderer. Small jobs stay in the calling process. When processes cannot start or one is lost, the rest of the work runs in the calling process. RAW files without a developed copy count against the memory limit, because each process would develop its own.
- **Saved results.** The step store of [ADR-0048](0048-saved-steps-and-preview-worker.md) keeps `star-list` and `ground-features` for each panel. Their keys hold everything the result depends on: file, enhancement, mask, tile side or view size, limits, library version and application version. A second Align detects only panels that changed. Failures are not saved, and neither is a result whose file changed meanwhile.
- **Same result for every number of processes.** The detection tile and the ground view follow from the whole memory budget. Only the number of processes follows from the share each one needs. Pairs are matched ahead of their turn, but the original loop decides in the original order which ones count.

Only the calling process writes to the store.

## Alternatives

- Threads: no gain while the detection library holds the interpreter lock.
- A smaller memory budget for each process: it changes the detection tile, and with it the stars.
- Saving the pair links too: a second Align of `panaroma1` spends about 16 s there. Left out for now, because their key would need the lens and both star lists.

## Consequences

- Placements stay identical to the former code on both test sets.
- Each process needs its own memory: eight of them and the program took 2.4 GB on `panaroma1`. Task Manager shows them while Align runs.
- The checks of the star catalog still run in one process. They take about 20 s of an Align of `panaroma1`.
- The step version must be raised whenever star or ground detection changes.
- `ASTROMOSAIC_RENDER_WORKERS=1` and `ASTROMOSAIC_STEP_STORE=off` turn the parts off.

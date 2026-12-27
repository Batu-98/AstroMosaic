# ADR-0053 Large CPU exports run in four processes on the performance cores

- **Date** 2026-12-27
- **Status** Implemented on branch `export-processes`, not merged. Requested by the owner.

## Context

A CPU export used at most eight threads of one process. On an i5-14600K (6 performance cores with 12 logical processors, 8 efficiency cores) that is about a quarter of the processor. The owner asked for four parts that cover all performance cores, and for one part when a part would get fewer than three threads.

## Decision

- **Shares.** The threads are the logical processors of the performance cores, or all usable ones when the cores are of one kind. The working budget can lower the number. Four processes share them, here 4 x 3. With fewer than 12 threads the export stays in one process with at most eight threads, as before. `ASTROMOSAIC_RENDER_WORKERS` still sets the number of threads.
- **Cores.** The processes prefer the performance cores through Windows CPU sets and run at low priority. The other cores stay free for the file writer and other programs.
- **Size.** Exports below 24 megapixels stay in one process, because the start takes 1 to 1.5 s.
- **One preparation.** The processes get the prepared panels of the caller and fit nothing again. Arrays in memory go to one shared block, mapped files are mapped again, and panel files are opened again and compared with their fingerprint. The projection is sent with its exact numbers, because astropy sends it as rounded header text, which changed pixels by up to 3e-8.
- **Same picture.** Tile size and order do not change. The caller writes the file and reports progress and cancellation.
- **One process goes on** from the next tile when the processes cannot start, memory is short or a process is lost.

The code is in `pipeline/export_processes.py`.

## Measurements

i5-14600K, `panaroma1` (23 RAW panels, 16294 x 16766), prepared caches, *Preserve Tone*, complete export with writing, from source, one run each:

| | One process, 8 threads | Four processes, 12 threads |
| --- | --- | --- |
| Complete export | 79.1 s | 69.4 s |
| File | SHA-256 `d816de3b...` | the same |

On a part of the picture the tiles came 1.2 to 1.4 times faster. All processes together used about 0.7 GiB more memory than before the export; the shared block holds 10 MB.

**The limit is not the number of threads.** Four threads in four processes gave 3.4 megapixels/s and twelve gave 3.9 to 4.2; a pixel then costs 2.5 times the thread time. About a third of the processor time was spent in the Windows kernel, which points to large temporary arrays that are allocated and released for every tile. This was not examined further. Using all cores instead of the performance cores gave 0 to 13 % more speed at about 1.5 times the processor load. Tiles of 256 pixels gave about 10 % in one run.

## Consequences

- The packaged EXE, other processors and computers with little memory were not tested.
- Reusing the temporary arrays is the next candidate for a faster CPU export, with or without processes.

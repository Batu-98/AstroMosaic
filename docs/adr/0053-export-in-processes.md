# ADR-0053 Large CPU exports run in four processes on the performance cores

- **Date** 2026-12-27
- **Status** Implemented and merged into the local `main`, off by default. Requested by the owner.

## Context

A CPU export used at most eight threads of one process. On an i5-14600K (6 performance cores with 12 logical processors, 8 efficiency cores) that is about a quarter of the processor. The owner asked for four parts that cover all performance cores, and for one part when a part would get fewer than three threads.

## Decision

- **Off until chosen.** *Settings → Partitioned CPU Export* turns the four processes on for exports from the desktop (owner, 2026-12-27). The CLI always uses one process. `JobContext.split_export` carries the choice.
- **Shares.** The threads are the logical processors of the performance cores, or all usable ones when the cores are of one kind. The working budget can lower the number. Four processes share them, here 4 x 3. With fewer than 12 threads the export stays in one process with at most eight threads, as before. `ASTROMOSAIC_RENDER_WORKERS` still sets the number of threads.
- **Cores.** The processes prefer the performance cores through Windows CPU sets and run at low priority. The other cores stay free for other programs.
- **Size.** Exports below 24 megapixels stay in one process, because the start takes 1 to 1.5 s.
- **One preparation.** The processes get the prepared panels of the caller and fit nothing again. Arrays in memory go to one shared block, mapped files are mapped again, and panel files are opened again and compared with their fingerprint. The projection is sent with its exact numbers, because astropy sends it as rounded header text, which changed pixels by up to 3e-8.
- **Small arrays.** The processes use tiles of 240 pixels, and blend 16384 pixels at a time. Windows maps and clears new memory for every array from about 508 KiB, and most arrays of a 512 pixel tile are larger. One process keeps 512 and 32768 pixels, because smaller tiles and blocks made its threads slower. A tile size in the project settings still wins.
- **One process too.** Its export threads, and the thread that writes the file, prefer the performance cores while the export runs. Windows gave them mostly efficiency cores when the program was in the background.
- **Same picture.** The pixels do not depend on the tile size. The caller writes the file and reports progress and cancellation.
- **Old rotation keywords.** A panel whose projection has `CROTA` keeps the export in one process.
- **One process goes on** from the next tile when the processes cannot start, memory is short or a process is lost.

The code is in `pipeline/export_processes.py`.

## Measurements

i5-14600K, `panaroma1` (23 RAW panels, 16294 x 16766), prepared caches, *Preserve Tone*, complete export with writing, from source, started in the background. All files have the SHA-256 `d816de3b...`.

| | Complete export |
| --- | --- |
| One process as before, no choice of cores | 79 s |
| The same with blocks of 16384 pixels | 116, 135 and 180 s |
| One process on the performance cores, blocks of 16384 pixels | 86 s |
| Four processes, 512 pixel tiles | 69 s |
| Four processes, 240 pixel tiles, writer not on the performance cores | 59, 64, 72, 73, 70 and 74 s |
| Four processes, final | 62, 63, 69 and 73 s |

Without a choice of cores the time varies a lot: in slow runs the efficiency cores were 50 to 80 % busy and the performance cores mostly 10 to 30 %. On the same part of the picture the choice of cores alone doubled the speed of one process: 1.6 and 1.7 to 3.5 megapixels/s with the old blocks, 1.5 to 3.3 and 3.4 with the small ones (two runs each).

The memory for new arrays was measured with one thread: 1330 MiB of new pages for a megapixel, and 13 % of the time in the Windows kernel. With an allocator that keeps the memory it was 68 MiB and the thread was 1.2 times faster; four processes went from 3.7 to 4.9 megapixels/s. That allocator needs undocumented NumPy interfaces, so it stayed an experiment. Smaller tiles gave 4.5 to 4.6.

## Consequences

- The packaged EXE, other processors and computers with little memory were not tested.
- The GPU export is not changed.

# TODO

## Done
- [x] 2026-10-23 Probed real Logic 2.4.48 via the Automation API: simulated Logic 8 / Pro 8 / Pro 16 all save `.sal` and export binary v0 as `digital_N.bin`; `.sal` is a zip whose `meta.json` carries names, rate and device
- [x] 2026-10-23 Core: readers (binary v0 + v1, CSV, .sal meta), edge engine (searchsorted + parity, glitch state machine), measurement, waveform decimation, Excel writer
- [x] 2026-10-23 Logic 2 session (reuses a user instance on 10430, otherwise launches its own on a free port and closes it on exit) + export cache with LRU cap and size verification against each header
- [x] 2026-10-23 52 pytest tests: hand-worked cases, random captures checked against a naive sample-by-sample search (mutation-checked: two deliberate engine bugs were both caught), binary vs CSV of the same capture, real Logic 2 export reproduces hand exports bit for bit
- [x] 2026-10-23 UI: instrument shell, canvas waveform (zoom/pan/select, Δt markers, reference line), results table + evidence panel, coverage tab, both themes
- [x] 2026-10-23 16 Playwright tests ×2 themes: workflows, axe (no serious/critical), fold probe at 1366×768 and 1440×900, no page scroll, no clipping, reference line pixel-checked at its computed x
- [x] 2026-10-23 Benchmark: 60 s / 16 ch / 5.86 M edges — CSV path ≈ 80 s, Edge Bench 2.0 s cold, 8 ms warm
- [x] 2026-10-23 macOS install (.command, .app, App Launcher tile), Windows zips (online 1 MB, offline 76 MB with wheels for CPython 3.12/3.13), Quit button for the window-less Windows run
- [x] 2026-10-24 Fixed: install.sh's `--exclude dist` also dropped `ui/dist` (installed app showed {"detail":"Not Found"}); a missing UI now says so
- [x] 2026-10-24 **Compare A ↔ B**: same settings on two captures, per-channel verdict (same / changed / critical) with reasons, A/B overlay view, comparison workbook. Tested on a planted "new firmware" fixture (5 differences, all found), naive cross-checks for the span metrics, 14 new pytest + 6 new Playwright tests
- [x] 2026-10-24 Compare: **match channels by name** (case/space-insensitive; reference and exclusions follow the name; duplicates paired in channel order; `D1 ↔ D3` labels). Tested on a rewired fixture: by name reproduces the original verdicts exactly
- [x] 2026-10-29 **Windows 11 first run failed** (0.1.0): cp1252 decode of constants.json at import, hidden by pythonw. 0.1.1: explicit UTF-8 everywhere, PYTHONUTF8=1 in the launcher, `main.py --check` run visibly before every start, crash → message box + crash.log, proxies bypassed for local HTTP/gRPC, CRLF .bat + .gitattributes, UI auto-build from a source checkout. Guarded by tests/test_windows_readiness.py (mutation-checked)

- [x] 2026-10-30 **Windows 11, 0.1.1**: started, but opening a `.sal` and a binary export failed, and a retry took a 64 GB PC to full RAM / 99 % CPU. 0.1.2: chunked CSV reader (252 MB file: 50 s / 1.44 GB → 3.2 s / 233 MB, fuzzed against a row-by-row reference), single-instance OS lock, memory guard, Logic 2 in a Windows job object, no Retry while loading, cancel on remove, `main.py --wait` in the launcher. 11 tests in tests/test_safety.py (mutation-checked against the old reader)

- [x] 2026-11-07 **Windows 11, 0.1.2**: the .sal exported but would not open, with a RAM error. Found: the cache evicted an export bigger than its 20 GB limit right after making it; Compare's span metrics copied every edge of the span into RAM (~32 B/edge). 0.1.3: the fresh export is never evicted, Compare walks spans in 4 M-edge chunks (same results at chunk 1/2/7/4 M), the export is watched (GB written shown, stops before the disk is full, cancelled when the capture is removed), Logic 2 is memory-capped by its Windows job (60 % of RAM), errors name the busiest channels (sizes stored in the .sal). 6 new tests, the cache fix mutation-checked

- [x] 2026-11-08 **Direct .sal reader** (0.2.0): Logic 2's channel format decoded from 15 recorded captures (3 simulated devices, 1–250 MS/s, trigger, trimmed), every edge on Logic 2's own exported sample, every chunk re-encodes to Logic 2's bytes (2157 chunks). Lazy times with a mark every 4096 edges: 100 M edges indexed at 9 M edges/s, measured in 12 ms, full view in 1 ms, 375 MB peak RSS (149 MB of it the mapped file). Unknown layouts fall back to the export. 34 new pytest + 2 Playwright tests; 7 planted decoder bugs all caught

- [x] 2026-11-08 **In-place updates** (0.3.0): `updater.py` (stage → hand over to the new version's own updater → journalled swap → deps only when requirements change → `main.py --check` → keep or restore), update folder + header offer + What's new from CHANGELOG.md, install from a file, rollback both ways, `Update Edge Bench.bat`, launcher `--prepare` (crash recovery, deps, UI rebuild in a git clone), MANIFEST.json in packages, `scripts/release.sh`. 13 pytest (incl. a power cut after every possible move, and a running app updating itself end to end) + 4 Playwright; 6 planted updater bugs all caught; both real 0.3.0 zips installed over a 0.2.9
- [x] 2026-11-11 **Fixes from the Windows PC** (0.3.1): unaligned v0 memory maps copied a whole channel per search (`binary.MappedTimes`), the page says when the app has stopped, two tests made portable
- [x] 2026-11-11 **Windows, 0.3.1 (you): binary fast, .sal slow to open, Compare showed only the two signals.** Reproduced with a 60 M-edge capture: 6.3 s to open (90 % of it my index pass), 13 s per comparison because it walked every edge of both captures. 0.4.0: index built while unpacking, on several threads, with a leaner tokenizer (0.6 s; 1.2 billion edges 130 s → 12 s at 200 MB); per-stretch summaries in the index so a span costs nothing (16 ms; 9 ms on 1.2 billion edges), the same summary for large binary exports; Compare answers the measured edges first, says "Comparing…" and shows errors. 46 new pytest + 6 Playwright; 39 planted bugs, 38 caught after 6 new tests, 1 was a redundant line
- [x] 2026-11-12 **Could the laptop's NVIDIA card speed it up? (you)** Measured: no better than the CPU can. A GPU could only take the index step; unzipping is one sequential stream. Built instead, as an option: the two reader loops compiled with numba (0.5.0), 4–6x faster per core and on all cores, so a first open is now within 20 % of the unzip alone (3.3 billion edges: 21 s → 9.7 s; unzip 8.2 s). Optional package, self-test at every start, numpy as the fallback, switch in the App tab. Every reader test runs with both engines; 17 planted bugs caught by the tests, 18 of 18 wrong loops refused by the on-PC self-test
- [x] 2026-11-18 **Cursor as the reference (you)** (0.6.0): third reference mode; double-click places, drag moves, typed time; per-capture cursors, in Compare (A and B) and in the Excel export; snapped to a sample. 7 pytest + 4 Playwright. Found on the way: every status pill on a selected row in the light theme was at 4.1–4.45:1, now 5.0–5.5:1
- [x] 2026-11-18 **Updates straight from GitHub (you)** (0.7.0): release page redirect + raw CHANGELOG (no API rate limit), SHA256SUMS-verified downloads, offline zip only when packages change, background check with *Check now* and an off switch, download with progress and cancel, `Update Edge Bench.bat` without arguments, `scripts/publish_github.sh`. 6 pytest against a local fake GitHub + 2 Playwright; 14 planted bugs caught (2 after adding tests)
- [x] 2026-11-28 **Compare: a reference for each capture, MATCH, channel pairs (you)** (0.8.0): B's own reference, per-channel Δt match with the allowed ±, every channel pair as a matrix, MATCH / NOT MATCHED with reasons ("only the reference moved" told apart), all in Excel. Tested against an independent sample-by-sample oracle on 150 random cases + 24 hand-built ones; found and fixed on the way: float rounding flagged exact 2-sample moves late in long captures (1478 of 3000), a reference-only channel was not compared, B's own reference inherited A's search start, an excluded reference channel was reported as lost, the export ignored B's cursor. 3 Playwright tests; 30 planted bugs, 27 caught, 3 equivalent
- [x] 2026-11-28 **The sequence (you): events sorted by Δt, Td between consecutive events, A vs B, figures** (0.9.0): sequence in Measure (# and Td) and Compare (chain, per-step gauge against the tolerance band, order swaps, lanes in sequence order), Excel Sequence sheet with two native charts. Oracle extended to the sequence on all 150 random cases; 8 new hand-built tests; 15 planted bugs caught (3 after new tests); found on the way: the compare waveform did not redraw when the lane order changed
- [x] 2026-11-28 **The sequence, clearly (you: the charts were unclear; show if the order changed and how)** (0.10.0): ladder figure (crossing red lines = swapped) in the app and the report, drawn with Pillow so it can be checked by eye; the report's header-row bug fixed; timing figure with signal names

## Doing
- [ ] Publish 0.7.0 on GitHub (needs your go-ahead and `gh auth login` or a token), then install it once on each PC; later versions arrive from GitHub
- [ ] Windows run of 0.5.0: does *App → Fast indexing* say "On — compiled for this PC"? (numba's Windows build has not been run by me.)
- [ ] Windows run of 0.4.0 on a real capture (you): the capture list shows the seconds to open, and "via Logic 2 export" if the direct reader did not know the file (the Coverage tab says why). Real-hardware captures are still untested here
- [ ] First real update on Windows (you): install 0.3.0 by hand once; the next release then comes through the update folder. Windows-only parts not run yet: the installer's console window, waiting on the app's process, pythonw restart

## Next
0. **Logic 2 timing markers as cursors**: a .sal stores them in meta.json (`timingMarkers`); offer them as the cursor. Needs a .sal with markers placed in Logic 2 to read the format from (the automation API cannot place them).
0. **A real-hardware .sal in the corpus** (a long idle channel at 250–500 MS/s gives 4-byte runs, which the simulator never writes), and a Logic MSO file.
1. **Repeated cycles with statistics.** Every reference edge is a cycle, with min / mean / max / σ per channel and a *Cycles* sheet. This is the most likely follow-up; `find_edge` already supports it.
2. **Per-channel edge kind** (e.g. D3 rising, D5 falling) instead of one global target edge.
3. **"Nearest edge" rule** (Δt may be negative) for channels that switch before the reference.
4. **Measurement presets** per test setup (named JSON in `~/.config/edge-bench/presets`), so a bench procedure is one click.
5. **Pass/fail limits** per channel (Δt within [min, max]) with red/green cells in Excel.

## Someday
- Logic 1.x `.logicdata` reader.
- Start a live capture from the app (Automation API `start_capture`).
- A single-file Windows build (PyInstaller) so the PC needs no Python.

## Won't do (and why)
- Decoding the `.sal` internal data ourselves: it is an undocumented compressed format that would break silently on a Logic 2 update.
- Raw edge dumps to Excel: Excel caps at about 1 M rows and nobody reads them; the binary is the raw data.

## Untested / limitations
- Windows: `.bat` files, Explorer reveal, `Logic.exe` detection and the offline wheel install were written and packaged on macOS, **never run on Windows**.
- Binary format v1 (newer devices): parser from Saleae's published spec, tested on synthetic files only.
- Real hardware captures: only Logic 2's simulated devices were used.
- Two Logic 2 instances side by side: works on macOS; Windows unknown.

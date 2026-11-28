# Architecture — Edge Bench

*Written before the code, kept true after every change.*

## What this app is for

Saleae Logic 2 captures (`.sal`) from the bench, opened offline. Pick a
**reference channel and edge** (or let the app take the first channel that
changes), and Edge Bench reports, for every other channel, the **first edge
after that reference** and the time between them. The results go into a table,
a waveform view that shows the edges it picked, and an **Excel** workbook.

It replaces the CSV export, which is too large and too slow for long captures.
Edge Bench has Logic 2 export **binary** data in the background, then
memory-maps the files and binary-searches them, so there is no text to parse
and no full scan.

Works with every Saleae model that Logic 2 supports (Logic 8, Pro 8, Pro 16 and
newer). It reads binary export formats v0 and v1, and a CSV fallback, because the
format is chosen by the device, not by us.

## Layers

```
ui/  ──HTTP /api──▶  server/  ──imports──▶  app/                shared/constants.json
(React + TS,         (FastAPI: routes,     (pure Python:          shared/themes.json
 canvas waveform)     jobs, no maths)       readers, edges,        (read by both sides)
                                            measure, excel,
                                            logic2 session)
```

Dependencies point one way. `app/` runs and is tested with the server absent.
`app/` never imports FastAPI; `server/` never does arithmetic on edges.

Inside `app/`:

| Module | Job |
|---|---|
| `readers/` | Registry of capture formats → one `Capture` object. `binary.py` (v0 + v1), `csv_digital.py`, `sal.py` (`meta.json` straight from the zip — names, rate, device, without Logic 2) |
| `capture.py` | `Capture` / `Channel` / `Segment`: edge times (float64, memory-mapped) + initial level per segment. Level alternates at each edge, so direction is parity — no per-edge storage |
| `edges.py` | `find_edge()` — binary search to t, parity for direction, optional glitch filter (state machine over the few edges near t) |
| `measure.py` | Reference resolution (manual / auto-first-change) and per-channel Δt. Returns plain dataclasses |
| `waveform.py` | Decimation for the viewport: exact edges when few, per-pixel "busy" buckets when many |
| `compare.py` | Pairs channels (`pair_channels`: by number, or by name with the reference and exclusions translated to B's numbers), then baseline (A) against new (B): same settings, each aligned on its own reference; per-channel metrics over a common span; verdicts same / changed / critical with reasons |
| `units.py` | Time as text for sentences the core writes (reasons, Excel notes), same digits rule as the UI |
| `excel.py` | Workbook writers: results (Results, Batch matrix, Settings) and comparison (Comparison, Baseline, New, Settings) |
| `logic2.py` | Find / connect to / launch Logic 2, export binary, verify the files are complete |
| `cache.py` | Exported binaries keyed by (path, size, mtime); LRU size cap |
| `dialogs.py` | Native file dialog in a child process (tkinter), because a browser cannot hand over a path |

## Data flow — "measure a .sal"

1. **Add files** → `POST /api/dialog/open` → `dialogs.open_files()` returns paths
   → `POST /api/files` registers them.
2. The server reads `meta.json` from each `.sal` straight away (channel names,
   rate, device). A background job then reads the edges **directly**
   (`readers/sal_native.py`): each channel file is inflated once into the
   cache and indexed, and edge times are decoded on demand. Only a `.sal` in a
   layout the direct reader does not know goes through `logic2.export_binary()`
   (the capture's notes say why).
3. The UI polls `GET /api/files` until the file is `ready`, then calls
   `POST /api/measure {file_id, settings}` → `measure.run()` → a JSON result.
4. The waveform asks `GET /api/waveform?file_id&t0&t1&px` → `waveform.decimate()`.
5. **Export Excel** → `POST /api/export` → `excel.write()` → saved next to the
   capture (or to a chosen path) and revealed.

## Where state lives

| State | Home | Survives restart? |
|---|---|---|
| unpacked .sal channels + index, or exported binaries | `~/.cache/edge-bench/<key>/` (key includes the kind) | yes (LRU-capped) |
| file list, results | server memory | no |
| measurement settings, theme, last folder | browser `localStorage` | yes |
| Logic 2 path override, update folder | `~/.config/edge-bench/settings.json` | yes |
| program files | the install folder (an update replaces them) | until the next update |
| previous version, staged update, journal, last result | `<install>/.update/` | yes |
| Python packages (+ the requirements hash they match) | `<install>/.venv/` | yes, reinstalled when requirements change |

## How to add a new X

**A new capture format** (say the Logic 1.x `.logicdata`):
1. Write `app/readers/<name>.py` with `sniff(path) -> bool` and `load(path) -> Capture`.
2. Add it to `app/readers/__init__.py::REGISTRY`.
3. Add its extension to `constants.json → files.extensions`. The UI dialog filter follows.

**A new measurement column** (say pulse width after the edge):
1. Add the field to `measure.ChannelResult` and compute it in `measure.run()`.
2. Add the column to `constants.json → excel.results_columns` and `ui.result_columns`.
3. Test it in `tests/test_measure.py` with two independent examples.

**A new comparison check** (e.g. "frequency of a clock"):
1. Add the field to `compare.Metrics` and compute it in `compare.metrics_for()` (vectorised over the span, like `span_activity`).
2. Add the rule to `compare._compare_row()`: a `Reason` with severity and a sentence; its tolerance goes in `Tolerance` and `constants.json → compare`.
3. Add the A/B columns in `excel.write_comparison` and a line in `CompareResults.tsx → Detail`. Test it in `tests/test_compare.py` against a naive computation.

**Repeated cycles** (the planned next mode):
1. `measure.run_cycles()` loops `find_edge()` over every reference edge.
   `Capture` already supports it, so nothing below that changes.
2. Add a `cycles` sheet writer to `excel.SHEETS`.
3. Add a mode to the settings registry in `constants.json → measure.modes`.

## Decisions

| Decision | Why | Rejected alternative |
|---|---|---|
| Logic 2 binary export via Automation API | Only Logic 2 can read `.sal` (the in-zip data is an undocumented compressed format). Binary is 8 bytes per edge per channel and needs no parsing | CSV: one text row per edge on *any* channel, slow to write and to read. Decoding `.sal` ourselves: undocumented, would break on the next Logic release |
| Memory-map + `searchsorted` | The first edge after t is O(log n). Nothing is loaded that is not looked at. v0 times sit after a 44-byte header, so they are unaligned and numpy's `searchsorted` would copy the whole channel per call: `binary.MappedTimes` bisects instead (log2 n reads) | Loading the whole channel into a list; `np.searchsorted` on an unaligned map (2 GB of RAM per search, found on Windows) |
| Direction from parity, not stored | The level flips at each edge (Saleae's own definition), so `initial ^ (i & 1)` is free | A per-edge direction array |
| Launch our own Logic 2 on a free port, or reuse one already on 10430 | The user can keep their own Logic 2 window. Our instance is closed when the app exits | `Manager.launch()` — it hard-codes the port and needs pywin32 job objects on Windows |
| Native dialog in a child process | Browsers never reveal file paths, and Logic 2 needs a path. tkinter on a non-main thread crashes on macOS, so it runs in its own process | Uploading a 1 GB `.sal` into the server |
| Glitch filter as a state machine around t | Exact (same as a hardware deglitch), and it only visits the handful of edges near the event | Pre-filtering the whole channel |
| FastAPI + browser UI | His standard stack; the core stays testable | Electron (150 MB per app), Qt |
| Digits from the sample period | A Δt at 10 ns resolution shows 2.1884 ms, not 2.19 ms; Excel values are rounded the same way, so no 2188.3999999 | A fixed 3-significant-digit formatter (hides real precision) |
| Quit button + `/api/quit` | On Windows the app runs under pythonw.exe with no window, so closing the tab cannot stop it | Killing it from Task Manager |
| Windows zip with prebuilt UI + wheels | Work PCs have no Node.js and may sit behind a proxy | Building on the PC |

## The direct .sal reader (`app/readers/sal_native.py`)

Logic 2's channel files (`digital-N.bin` inside the `.sal` zip) are
undocumented; the layout is in the module docstring. In short: a header
(rate, an optional trim window), then chunks `[a, b)` that each hold run
lengths, which add up to exactly `b - a`. Each run is 1 to 9 bytes, big-endian,
7 bits per byte.

- **How it was decoded, and how it is checked.** `scripts/make_sal_corpus.py`
  records captures with Logic 2's simulated devices, together with Logic 2's
  own binary export of each; the result is `tests/fixtures/sal_corpus`
  (Logic 2.4.48). The checks:
  - every decoded edge sits on Logic 2's sample;
  - re-encoding every chunk gives Logic 2's bytes exactly;
  - measurement and waveform results equal the export path's;
  - `tests/salgen.py`, an independent encoder, adds long runs, trim windows,
    split chunks and millions of edges.

  After a Logic 2 update, re-record the corpus and run `tests/test_sal_native.py`.
- **Never guess.** Any mismatch raises `NativeFormatError`, and `sal.load` uses
  the Logic 2 export instead:
  - an unknown version or header flag;
  - a gap between chunks;
  - runs that don't add up to the chunk;
  - trailing bytes;
  - glitch filter on;
  - an unknown time origin.
- **Memory follows what is looked at, not the edge count.**
  - The raw file is memory-mapped for reading edges later; the index is built
    from the bytes as they are unpacked.
  - A *mark* (byte offset, sample and edge number of an edge's token) is set
    at most every 4096 edges, so any edge or `searchsorted` decodes at most
    4096 tokens. Stretches between marks are **not all the same length**: each
    index block starts its own. Never compute a stretch as `edge // 4096`; use
    `m_edge`.
  - Decoded stretches share a 256 MB LRU.
  - The waveform calls a pixel busy without decoding when a mark lies strictly
    inside it.
- **The index is the only pass over all the data, so it is built to be cheap**
  (0.4.0; it was 90 % of the time to open a `.sal`):
  - `Indexer` is fed the channel file while `unpack` inflates it. Complete
    chunks are cut into pieces, pieces are collected into 256 kB blocks, and
    each block is decoded on a thread pool (`max_workers`); numpy and zlib
    release the GIL. Results are put together in file order, and at most
    4 blocks per worker wait, so memory does not follow the file size.
  - A block is decoded on its own: nothing in it depends on the blocks before.
    The indexer adds the sample and edge number each block starts at. That is
    sound because chunks follow each other without a gap and every chunk's
    runs add up to its length; both are checked, and a file that fails either
    goes to the Logic 2 export.
  - `_tokens` parses the run-length grammar without a loop over bytes: a byte
    below 0x40 always ends a token, so the next byte starts one (a "reset");
    between resets the bytes pair up. Runs come back as uint8 / uint16 when
    they fit: most of the time goes into moving arrays through memory.
  - One channel failing stops the others at once (`_Stopped`), so the fallback
    to the Logic 2 export does not wait for a full unpack first.
  - Measured on an 8-core Mac: 1.2 billion edges (1.5 GB unpacked) in 12 s at
    about 200 MB peak RSS; 0.3.1 needed about 130 s. Unpacking the zip is now
    the larger part.
- **Compiled loops are optional and never trusted blindly** (`sal_fast`, `_sal_kernels`, 0.5.0):
  - `requirements-fast.txt` (numba) is not a requirement. `updater.ensure_optional`
    installs it with the main list as a constraint, once, and a failure never
    fails an update or a start. `sal_native._tokens` and `_index_block` ask
    `sal_fast.kernels()` for every block; `None` means numpy.
  - Before first use, `_self_test` holds both loops against the numpy code:
    every token length, pieces, both mark spacings, and every byte sequence the
    grammar forbids. Planted in the loops, 18 of 18 bugs were refused by that
    self-test alone. A failure, a compile error or an unexpected exception while
    running switches them off for the session, and numpy redoes that block.
  - The loops are bounds-checked (`boundscheck=True`, about 20 % slower): a
    damaged file can make them return an error code, not touch memory outside
    their arrays.
  - Every reader test runs with both engines (`engine` fixture), and
    `tests/test_fast.py` compares the two on all recorded captures and on
    random bytes. When you change the grammar or the index layout, change
    **both** `_tokens_numpy` / `_index_block_numpy` and `_sal_kernels.py`.
  - A GPU was considered and measured against: it could only take this same
    step, and after compiling it the unzip is the limit (8.2 of 9.7 s).
- **Span statistics come from the index** (`LazyTimes.pulses`, `m_even`,
  `m_min`): per stretch, the samples in its 1st, 3rd, 5th ... run and its
  shortest run. `capture.pulse_stats` adds whole stretches up and reads only
  the two ends of a span, so Compare on 10^9 edges costs what it costs on 10^4.
  `binary.MappedTimes.pulses` builds the same summary for a large binary
  export on first use (one read through the file, kept in memory).
- **Times** are `(sample - trigger_sample) / rate`, correctly rounded. Logic 2's
  export differs by a few ULPs on some edges (it accumulates in floating
  point): about 1e-19 s, on the same sample.
- **Not seen in any Logic 2 file yet:** runs of 4 bytes or more (over about
  1 M samples, so a channel idle for longer than that at high sample rates).
  The decoder reads them as the same scheme extended, and the synthetic tests
  cover that. If Logic 2 writes them differently, the chunk sums fail and the
  export takes over.
- **Callers** read times only with `len`, `[i]`, `[a:b]` and `times.searchsorted`.
  `np.searchsorted(times, …)` or `np.asarray(times)` would decode a whole
  channel.

## Updates (`updater.py`)

`updater.py` is standard-library only, because it runs before the packages
exist. An update runs in this order:

1. **Stage:** unzip into `.update/staged` and check that it is Edge Bench, is
   newer, and carries its own `updater.py`.
2. **Hand over:** run the *staged* `updater.py`, so each release installs
   itself the way it wants. The running app quits; the installer waits for its
   process to end.
3. **Swap:** move this version's files into `.update/previous` and the new
   ones in. These are renames on one disk, so they are instant. Each phase is
   written to `.update/journal.json` before it starts.
4. **Dependencies:** `pip` runs only if the hash of `requirements.txt` differs
   from `.venv/edge-bench-requirements.sha256`. It installs from `wheels/`
   when the package carries them.
5. **Check:** `main.py --check` of the new version. If it fails, or anything
   else does (Ctrl+C included), `restore()` puts the old files back and
   `.update/last.json` records why.
6. **Start the new version.**

Crash safety: `restore()` can finish or undo any partly done swap, and running
it twice does no harm. The launcher runs `updater.py --prepare` before every
start, and that calls it whenever a journal is not marked `done`.
`tests/test_updater.py` cuts the power after every possible number of moves
and checks that the install comes back intact.

Rules for future versions:

- **Never write user data into the install folder.** It is replaced, and only
  `.venv`, `.update` and `.git` survive. Settings, logs and caches belong in
  the `paths` folders of `constants.json`.
- **A release that changes stored data** (settings keys, cache layout) adds a
  step to `updater.migrate()`. That runs once, in the new version, after its
  check. A rollback does not undo it, so keep data readable by the previous
  version, or bump `cache.key_version` and let the cache rebuild.
- **New top-level files** need nothing extra:
  - `make_windows_package.sh` lists every entry in `MANIFEST.json`.
  - The next update replaces exactly those entries.
  - A file the user put in the folder is never touched.
- **Changing how updates work** is safe: the *new* version's `updater.py` runs
  the update, so a fix ships with the release that needs it. An old updater
  only ever stages and hands over.
- **Every release** needs a `CHANGELOG.md` section. `scripts/release.sh`
  enforces it, and the app shows it to users before they install.


### From GitHub (0.7.0)

- **No API.** `github.com/<repo>/releases/latest` answers with a redirect to
  `.../releases/tag/vX.Y.Z`; *What's new* is `raw.githubusercontent.com/<repo>/vX.Y.Z/CHANGELOG.md`;
  files are `.../releases/download/vX.Y.Z/<name>`. The REST API allows 60
  unauthenticated requests an hour per address, and an office shares one.
  Checks are cached for `update.github.check_every_s` (`~/.cache/edge-bench/github-latest.json`).
- **Nothing unverified is installed.** A release must carry `SHA256SUMS.txt`;
  a zip whose hash differs (or a release without the file) is refused, and
  the `.part` file is removed. Then `read_package` checks it is Edge Bench
  and the version, exactly as for a zip from a folder.
- **Small zip first.** The offline zip (wheels, 161 MB) is fetched only on
  Windows and only when the version's `requirements.txt` differs from the one
  the venv was built for. The wheels are never used off Windows (win_amd64).
- **The app** checks in a background thread (`server/api.py` `UPD`), the
  download runs as one job with progress and cancel, then stages and hands
  over like *Install from a file*. GitHub and the update folder are both
  sources; the newer wins, a tie goes to the folder (no download).
- **Tests never reach github.com**: `tests/test_updater.py` serves the same
  URLs from 127.0.0.1 (`FakeGitHub`), and Playwright's server gets
  `EDGE_BENCH_GITHUB_SITE` pointing at a closed port.
- **Publishing**: `scripts/publish_github.sh` (via `release.sh --github`).
  The first release with this code (0.7.0) has to reach each PC once by
  hand or by the update folder; older versions do not know GitHub.

## Known sharp edges

- **Always pass `encoding="utf-8"`** to every text read/write/subprocess. Windows reads text as cp1252 by default and constants.json holds µ, Δ, ⏱ — 0.1.0 died on its first line on Windows 11, invisibly under pythonw. `tests/test_windows_readiness.py` fails the build if any app code relies on the default.
- Local HTTP/gRPC must bypass proxies (`ProxyHandler({})`, `grpc.enable_http_proxy=0`): work PCs set proxies that cannot reach 127.0.0.1.
- `.bat` files stay CRLF (`.gitattributes`); cmd.exe can miss GOTO labels in LF files.
- **Never read a capture into Python objects.** The first CSV reader used `pd.read_csv(dtype=str)`: about 5.5x the file size in RAM and 50 s per 250 MB. On Windows 11 a large work file took a 64 GB PC to 100 % RAM / 99 % CPU. The reader now goes chunk by chunk and keeps only edge times (3.2 s, 233 MB peak for the same file). `tests/test_safety.py` measures the peak against the file size.
- **One instance per user**: an OS file lock (`state_dir/instance.lock`, released by the OS however the process ends). A port file alone cannot tell "busy" from "dead", and a busy first instance once got a second one started beside it. A second start opens the first, or says it is busy; it never serves.
- **Memory guard** (`app/guard.py`): above `guard.max_private_frac` of physical RAM in *private* memory (memory-mapped captures do not count), the app writes crash.log, shows why and exits. Windows and Linux only.
- **Logic 2 is a process tree** (Electron). On Windows it runs in a job object that is closed on drop/exit, so no headless Logic 2 is left holding memory. `terminate()` alone stops only the main process.
- **The cache keeps the export it just made**, even when that alone is over `cache.max_gb` (0.1.2 evicted it and then could not open it). Older entries make room instead.
- **No per-edge arrays over a whole span, and no walk over it either**: `compare.span_activity` asks `capture.pulse_stats`, which answers from per-block summaries and reads only the ends of the span (anything without a summary is read in `span_chunk_edges` chunks). 0.3.1 walked every edge of both captures on each change of a setting: 13 s for two 60 M-edge captures, minutes for real ones, and the screen showed only the two signals meanwhile.
- **Compare answers twice**: `activity=False` (measured edges only, instant) and the full comparison. The UI shows the quick one only if the full one is not there after `compare.quick_show_ms`, and says what is still coming. An error replaces the "Comparing…" note; it never spins forever.
- **Exports are watched** (`logic2.ExportWatch`): GB written goes to the progress line, the export stops below `min_free_disk_gb`, and removing the capture stops it. Only a Logic 2 we started can be stopped. On Windows that Logic 2's job may commit at most `job_memory_frac` of RAM.
- **The page notices a dead server**: a heartbeat calls `/api/whoami` every `ui.heartbeat_ms`; after `ui.heartbeat_misses` refused connections in a row the page shows "Edge Bench has stopped". Any HTTP reply counts as alive, so a busy server never trips it, and it is off after Quit and during an update. Before this, a server ended by the memory guard left a page that looked as if files had stopped loading.
- Retry is refused while a capture is loading; removing a loading capture cancels it at the reader's next progress step.

- **Cursor reference** (`ref_mode: "cursor"`, 0.6.0): `Reference.channel` is `None` and `edge` is `"cursor"`; never assume a reference has a channel (use `Reference.describe()` / the UI's `refLabel()`). The cursor is per capture: the UI keeps `form.cursors[path]`, sends A's as `settings.cursor_s`, B's as `cursor_b_s` (Compare) and each capture's in `cursors` (Excel export, which skips a capture without one and names it). It is snapped to a whole sample when placed. Placing or dragging it never re-frames the view (`keepView`).
- **Compare: one reference per capture, and MATCH** (0.8.0). `compare(..., reference_b=...)` gives B its own reference; every one of `REF_FIELDS` is then B's, and anything it leaves out is the *default*, never A's value (the oracle in `tests/test_compare_match.py` caught that leak). A channel is compared whenever both captures have its edge: the reference row counts as Δt = 0, so a channel that is the reference in one capture and not in the other is compared (before 0.8.0 only "ok"/"ok" rows were). A channel kept because it is a reference on one side is measured on the other side too (`measure.measure_channel`), even if excluded there. `Pair` = every two channels with an edge in both, delay A against B under the delay limit. `outcome` = MATCH iff both references, every row same/excluded, every pair matched; its reasons distinguish moved, lost, new, pairs, missing, other, and "only the reference moved" (every bad pair involves a reference channel and the others still line up).
- **The sequence** (`app/sequence.py`, `compare._sequence`, 0.9.0): events = channels with an edge after the reference, sorted by Δt (equal Δt: the reference row first, then channel order); a cursor reference is event 1 as a point in time, not a channel. Td_k = event k+1 − event k. Compare walks **A's** order and takes the same two channels in B; a negative Td in B is a swap. Steps are a subset of the channel pairs (plus, with a cursor, the first channel's Δt), so they can never contradict MATCH; `outcome.steps` counts them and the "Sequence:" reason names the bad ones. A swap inside tolerance is a note, not a difference. The UI's Measure table computes the same (`Results.sequenceOf`), so keep the two orderings in step.
- **Report figures are drawn, not charted** (`app/figures.py`, Pillow, 0.10.0): Excel's native charts placed labels by themselves ("Series1; Td2; 300"), and Excel here refuses scripted opening, so they could not even be looked at. The ladder (order in A and B, crossing = changed) and the timing dumbbell are PNGs drawn at 2x and placed at half size; text in ink colours, A/B and matched/differs on the marks, "differs" also in words; fonts: the PC's own sans (Segoe UI / Arial), Pillow's built-in one with ASCII stand-ins otherwise. Tests read the pixels (the moved lines are red).
- **Never `ws.freeze_panes = None`** (0.10.1): openpyxl drops the pane but keeps the selection in it, and Excel will not open the file. `_header(freeze=False)` instead; `test_every_workbook_is_one_excel_opens` reads every sheet's XML for that, inf/nan numbers and control characters.
- **`excel._header` returns the row it wrote**: an empty `ws.append([])` advances the row without creating one, so computing `max_row + 1` put the header colour on a blank row and made charts use the header as data (seen in the user's Excel). `test_header_colour_is_only_on_header_rows` checks every sheet.
- **Every timing limit allows 1/1000 of a sample** (`compare._within`, `match_slack_samples`): edge times late in a long capture are ~1e12 samples, and subtracting them left up to ~1e-4 samples of float error, which flagged exact 2-sample moves against the 2-sample floor in about half of all cases. A real difference is a whole number of samples, so the slack never accepts one more.
- **How Compare is tested**: `tests/test_compare_match.py` holds an oracle that works on the raw sample streams in whole samples and shares no code with app/. It is held against `compare()` on 150 random capture pairs with random references in A and B (channel / first-to-change / cursor, occurrence, search start, exclusions, rising / falling / either, absolute and relative limits): 539 channel and 704 pair decisions, the references, the counts and the verdict. 30 planted bugs: 27 caught, 3 equivalent.
- Compare rows are not unique by channel number once channels are matched by name (B's D0 can sit beside A's D0). The UI keys rows with `rowId()` (A's number, or -(B's number + 1)); never key them by `index` alone.

- Compare: "time high" is only compared on channels with >= `duty_min_edges` edges. On a single transition it restates Δt, and before this rule a shifted edge was flagged twice, so raising the delay tolerance could never clear it.
- UI requests use "newest request wins" (an id counter), not AbortController. An abort landing while a finished response was still being read once lost a comparison result.

- numpy 2.5 has no Python 3.11 wheels: the Windows launcher accepts Python 3.12+ only.
- `logic2-automation` depends on pywin32 on Windows; `make_windows_package.sh` adds that wheel by hand, because `pip download --platform` does not evaluate the marker for the target platform.

- `export_raw_data_binary` returns **before** the files are fully written
  (reported on the Saleae forum). `logic2.wait_complete()` checks every file
  against the size its own header promises. Do not remove that check.
- Logic 2 timestamps are relative to its time base (usually capture start).
  Every Δt is a difference, so this never matters, but absolute times are
  shown only as "t in capture".
- Format v1 files can have **gaps between chunks**. An edge is never searched across
  a gap, and the level at the start of each chunk comes from that chunk's own
  `initial_state`.
- Excel has 1,048,576 rows. Results are one row per channel per file, so this
  is never reached — but never export raw edges to Excel.

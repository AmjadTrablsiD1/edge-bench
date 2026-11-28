# Changelog

What changed in each version, newest first. The app shows these sections as
"What's new" before an update. Each heading is `## <version> — <date>`, and the
bullets underneath are written for the people who use Edge Bench.

## 0.10.1 — 2026-11-28
- Fixed: Excel could not open a comparison report made by 0.10.0 (the Sequence sheet's view settings pointed at a frozen pane that was not there).

## 0.10.0 — 2026-11-28
- The sequence, clearly: a ladder shows A's events on the left and B's on the right, each signal joined to itself. When the order changed, the lines of the signals that swapped cross and turn red. Every event has its name and time; the time to the next event is written between the rows. In the app (Compare → Sequence) and in the Excel report.
- Excel: the Sequence sheet now says ORDER CHANGED or Same order, lists which signals moved (place in A → place in B), shows A's and B's order side by side, and has two clear figures with signal names (the ladder, and when each signal fired in A and B). The unclear charts of 0.9.0 are gone.
- Fixed: in the Excel report the header colour sat on an empty row and the charts took the header for data.

## 0.9.0 — 2026-11-28
- The sequence: the events sorted by their delay from the reference. Td1 is the time from the first event to the second, Td2 from the second to the third, and so on. The Measure table shows each channel's place (#) and its Td.
- Compare: a Sequence tab with the chain of events, each step ✓ or ✗ with its time in A and B, and a gauge per step showing where it falls against the allowed difference. A change in the order of events is named.
- "1→n" puts the waveform lanes in sequence order, so the waveform reads as a staircase.
- Excel: a Sequence sheet with the steps and two charts (Td per step for A and B, and B − A against the tolerance with the failing steps in red). A single capture's workbook gets its sequence and a chart too.

## 0.8.0 — 2026-11-28
- Compare: B can have its own reference (another channel, edge, occurrence, start time, first-to-change or a cursor), for when the event starts somewhere else in B.
- A clear MATCH / NOT MATCHED, with the reasons. Per channel, "Δt match" shows whether its delay from the reference matches, and by how much it may differ.
- "Between channels": the delay between every two channels, A against B, as a matrix. When only the reference moved and the channels still line up, Compare says so.
- Fixed: late in long captures, a timing difference of exactly 2 samples could be flagged as a change (rounding); it never is now.
- Fixed: a channel that is the reference in one capture but not in the other was not compared; a reference channel's own pulse width is compared too.
- Excel: the verdict and its reasons at the top, "Allowed ±" and "Δt matched" columns, a "Channel pairs" sheet, and B's reference rule. The export now also uses B's cursor.

## 0.7.0 — 2026-11-18
- Updates straight from GitHub: Edge Bench checks for a new release when it starts and offers it at the top ("Update X.Y"). One click downloads, checks and installs it; the old version is still put back if anything fails.
- Every download is checked against the release's checksums before anything is installed. When a version needs other Python packages, the offline package is fetched, so pypi.org is never needed.
- "Update Edge Bench.bat" (double-click) does the same without opening the app. An update folder still works, and the newer of the two wins.
- App -> Updates: "Check now", and a switch to turn GitHub off.

## 0.6.0 — 2026-11-18
- A cursor as the reference: double-click the waveform (or type a time) and every channel is measured from there, like a Logic 2 timing marker. Drag the cursor's line to move it; each capture keeps its own.
- Compare can align A and B on a cursor in each; Excel says which cursor every capture was measured from.
- Fixed: in the light theme, status pills on a selected row were slightly too faint to read.

## 0.5.0 — 2026-11-12
- Fast indexing (App tab): the first open of a large .sal is about twice as fast again (3.3 billion edges: 21 s → 10 s). It is optional: the offline package installs it, a switch turns it off, and Edge Bench uses its own code whenever it is missing or does not pass its self-test.
- The results are identical with it on or off.

## 0.4.0 — 2026-11-11
- A .sal capture opens about 10 times faster the first time (1.2 billion edges: 12 s, was about 130 s), with the same low memory. Opening it again is still instant.
- Compare shows its result at once, also on very large captures. Before, it could take minutes and the screen showed only the two signals.
- While a comparison is being worked out the screen says so, and an error is shown where the result would be.
- The capture list says when a .sal had to go through a Logic 2 export.

## 0.3.1 — 2026-11-08
- Large binary exports measure and draw quickly without copying the whole channel into memory (a 2 GB channel: 2.2 GB → 0.3 GB, seconds → instant).
- If Edge Bench stops (for example its memory guard ends it), the page now says so instead of going quiet.

## 0.3.0 — 2026-11-08
- Updates in place: set an update folder (a network share works), and Edge Bench offers each new version itself; or drag a zip onto "Update Edge Bench.bat".
- Each update checks itself before it stays; if anything fails, the old version is put back automatically.
- "Roll back" returns to the previous version; settings, logs and the cache are never touched.
- Python packages are reinstalled only when a version needs different ones.

## 0.2.0 — 2026-11-08
- .sal captures are read directly: Logic 2 is no longer needed, and there is no huge binary export.
- A capture is unpacked once (about 1–3 bytes per edge) and then opens instantly; only what is measured or shown is decoded.
- A .sal in a layout Edge Bench does not know is still exported through Logic 2; the Coverage tab says so.

## 0.1.3 — 2026-11-07
- Fixed: a large export could be deleted right after it was made ("exported but would not open").
- Compare no longer loads whole channels into memory.
- An export shows how many GB are written and stops before the disk is full.

## 0.1.2 — 2026-10-30
- Edge Bench can no longer take the PC down: only one copy runs, and it stops itself before using half the RAM.
- Large CSV files load about 15 times faster with a fraction of the memory.
- The launcher window shows the app's address.

## 0.1.1 — 2026-10-29
- Fixed: on Windows the app closed silently at start-up.

## 0.1.0 — 2026-10-24
- First version: reference edge to every channel, Excel export, Compare A ↔ B.

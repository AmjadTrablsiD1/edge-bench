EDGE BENCH FOR WINDOWS
======================

Saleae edge timing: pick a reference edge, get the delay to the first edge
on every other channel, export to Excel.

You need
  1. Python 3.12 or 3.13      https://www.python.org/downloads/windows/
     (Python 3.11 and older will not work: numpy 2.5 needs 3.12+)
  2. Saleae Logic 2           https://www.saleae.com/downloads/
     (only for .sal files; CSV and binary exports work without it)

Install
  1. Unzip this folder anywhere you can write to (e.g. Documents\EdgeBench).
  2. Double-click  "Create desktop shortcut.bat"  (optional, once).
  3. Double-click  "run-edge-bench.bat"  (or the new desktop shortcut).
     The first start installs the Python packages into a private .venv
     folder. The "-offline" zip carries them in .\wheels, so no internet
     or proxy is needed. Later starts take a second or two.

Use
  Edge Bench opens in your web browser. It runs only on this PC
  (127.0.0.1); nothing is sent anywhere.
  Add captures -> pick the reference -> read the table -> Export Excel.
  App tab -> Quit stops it (and the Logic 2 it started in the background).

If Logic 2 is not found
  App tab -> "Choose Logic 2..." and pick Logic.exe
  (normally C:\Program Files\Logic\Logic.exe).

You do NOT need Node.js
  This zip contains the built user interface. Node.js is only needed when
  running from the source folder (git clone); run-edge-bench.bat then builds
  the interface itself on the first start.

If it does not start
  run-edge-bench.bat checks the app in its own window before starting it.
  If something is wrong, that window stays open and says what - send a
  photo of it. Logs are in
  %USERPROFILE%\.local\state\edge-bench\logs   (crash.log, edge-bench.log)
  To start completely fresh: delete the .venv folder next to this file.
  If the PC gets slow: Task Manager -> end "pythonw.exe" and "Logic".

Updating
  From 0.3.0 on, new versions install over this one:
  - From 0.7.0: straight from GitHub. The app checks when it starts and
    shows "Update X.Y" at the top; App tab -> Updates -> "Download X.Y and
    restart". Or double-click "Update Edge Bench.bat". Downloads are checked
    against the release's checksums before anything is installed.
  - App tab -> Updates -> "Choose update folder..." (e.g. a network share).
    New zips put there are offered in the app ("Update X.Y" at the top).
  - Or drag a new EdgeBench-...-windows.zip onto "Update Edge Bench.bat".
  The new version checks itself before it stays; if anything fails, the old
  version is put back. "Roll back" returns to the version before.
  Settings, logs and the cache are never touched.

Big captures
  Since 0.2.0 a .sal is read directly - Logic 2 does not need to be open
  or even installed. The first time, each channel is unpacked into the
  cache (its line in the list shows the progress); after that the file
  opens instantly. Only a .sal Edge Bench does not recognise is still
  exported through Logic 2; the Coverage tab then says so.

Status
  0.10.0: the sequence as a ladder (crossing red lines = order changed), in the
          app and the Excel report.
  0.9.0: the sequence: events sorted by delay, Td between each two, A against
         B, with figures in the app and in Excel.
  0.8.0: Compare: B can have its own reference; MATCH / NOT MATCHED, and the
         delay between every two channels, A against B.
  0.7.0: updates straight from GitHub (App tab -> Updates, or double-click
         "Update Edge Bench.bat").
  0.6.0: a cursor as the reference: double-click the waveform, every channel
         is measured from that time.
  0.5.0: optional fast indexing (App tab): large .sal files open about twice
         as fast again. The offline zip installs it; without it, or if it
         cannot load, Edge Bench uses its own code.
  0.4.0: a .sal opens about 10 times faster the first time; Compare shows
         its result at once, also on very large captures.
  0.3.1: big binary exports no longer copied into RAM per search; the page
         says when Edge Bench has stopped.
  0.3.0: in-place updates and rollback (see Updating).
  0.2.0: .sal files are read directly (no Logic 2, no export).
  0.1.3: a large export no longer disappears before it is opened, Compare
  no longer loads whole channels into RAM, and the export stops before the
  disk is full.
  0.1.2: Edge Bench can no longer take the PC down. Only one copy runs at a
  time, it stops itself before using half of the RAM, and the Logic 2 it
  starts in the background is always closed with it. The launcher window
  shows the app's address for a few seconds.
  If a capture does not open, the red text under it in the list says why.
  Please send that text, plus edge-bench.log from the logs folder above.

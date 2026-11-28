#!/usr/bin/env python3
"""Build test-data/: captures to try Edge Bench by hand, the same every time.

    .venv/bin/python scripts/make_test_data.py            measure + compare cases (~10 MB, a few seconds)
    .venv/bin/python scripts/make_test_data.py --large    ... and two big captures (60 M and 3.3 G edges, ~360 MB)

Everything is deterministic (fixed seeds), so the folder can be deleted and
made again identically.  test-data/ is not in git and not installed.

  test-data/
    README.md                  what each case is, how to set it up, what Edge Bench says
    cases.json                 the same, for scripts (and for Claude in a later session)
    measure/                   single captures: every input format Edge Bench reads
    compare/<case>/A_*, B_*    pairs with known, planted differences
    large/                     speed and memory (only with --large)
    edge-bench-test-data.zip   measure/ + compare/, to copy to a Windows PC

The compare cases are generated here (tests/salgen.py writes Logic 2's .sal
format), apart from a few fixtures copied from tests/fixtures.  The result
written into README.md is what this version of Edge Bench reports for the
stated settings -- run the script again after changing Compare to see what moved.
"""
from __future__ import annotations

import argparse
import json
import shutil
import struct
import sys
import time
import zipfile
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from tests import salgen  # noqa: E402

FIX = ROOT / "tests" / "fixtures"
OUT = ROOT / "test-data"

# ------------------------------------------------------------------ a board

RATE, END = 100e6, 50_000_000                  # 100 MS/s, 0.5 s
MS = 100_000                                   # samples per millisecond
US = 100                                       # samples per microsecond
NAMES = ["SPI_CLK", "SPI_MOSI", "UART_TX", "PWM_FAN", "PWR_GOOD", "RESET_N", "PLL_LOCK", "FAULT"]
EVENT = 10 * MS                                # PWR_GOOD rises at 10 ms: the event


def board(*, offset: int = 0, shift: dict[str, int] | None = None, drop: tuple[str, ...] = (),
          fault_glitch: bool = False, pwm_stop_ms: float | None = None, false_start: bool = False) -> dict[int, np.ndarray]:
    """A power-up sequence with bus traffic, as edge samples per channel.

    offset:      the whole sequence later in the file (another trigger point)
    shift:       {name: samples} one signal earlier (-) or later (+)
    drop:        names that never toggle
    fault_glitch a 30 ns pulse on FAULT 50 ms after the event
    pwm_stop_ms  the fan PWM stops this long after the event
    false_start  PWR_GOOD blips (rises 3 ms early for 100 µs) before the real rise
    """
    rng = np.random.default_rng(1)
    shift = shift or {}
    clk = EVENT + 10 * MS + np.arange(40_000) * 50                 # 1 MHz SPI clock burst at +10 ms
    mosi = clk[rng.random(clk.size) < 0.3] + 7
    uart = EVENT + 20 * MS + np.cumsum(rng.integers(868, 868 * 6, 3000))   # 115200 Bd
    pwm = EVENT + np.arange(1, 9601) * 5000                        # 10 kHz fan PWM from the event on
    if pwm_stop_ms is not None:
        pwm = pwm[pwm < EVENT + int(pwm_stop_ms * MS)]
        pwm = pwm[: pwm.size // 2 * 2]                             # stops low
    chans = {
        "SPI_CLK": clk, "SPI_MOSI": mosi, "UART_TX": uart[uart < END - 10], "PWM_FAN": pwm,
        "PWR_GOOD": np.array([EVENT]),
        "RESET_N": np.array([EVENT + 250 * US]),
        "PLL_LOCK": np.array([EVENT + 9 * MS]),
        "FAULT": np.array([EVENT + 50 * MS, EVENT + 50 * MS + 3]) if fault_glitch else np.array([], np.int64),
    }
    if false_start:
        chans["PWR_GOOD"] = np.array([EVENT - 3 * MS, EVENT - 3 * MS + 100 * US, EVENT])
    out = {}
    for i, name in enumerate(NAMES):
        e = np.asarray(chans[name], np.int64) + offset + shift.get(name, 0)
        out[i] = np.zeros(0, np.int64) if name in drop else e[(e > 0) & (e < END - 1)]
    return out


def write_board(path: Path, edges: dict[int, np.ndarray], names: dict[int, str] | None = None) -> Path:
    """A Logic 2 .sal of these edges, with the channel names Logic 2 would show."""
    names = names or dict(enumerate(NAMES))
    files = {c: salgen.channel_file(RATE, salgen.chunks_from_edges(e, 0, 0, END, int(RATE / 30))) for c, e in edges.items()}
    salgen.write_sal(path, files, RATE)
    with zipfile.ZipFile(path) as z:
        meta = json.loads(z.read("meta.json"))
        blobs = {n: z.read(n) for n in z.namelist() if n != "meta.json"}
    row = meta["data"]["rowsSettings"][0]
    meta["data"]["rowsSettings"] = [dict(row, id=f"row-{c}", name=names[c], channel=dict(row["channel"], deviceChannel=c))
                                    for c in sorted(files)]
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("meta.json", json.dumps(meta))
        for n, b in blobs.items():
            z.writestr(n, b)
    return path


# ------------------------------------------------------------------- cases

def cases() -> list[dict]:
    """Each: folder, files A/B (made or copied), what was planted, settings, and the settings for compare()."""
    pg = NAMES.index("PWR_GOOD")
    ref_pg = {"ref_channel": pg, "ref_edge": "rising"}
    return [
        dict(folder="01_same_board_later_trigger", title="The same board, triggered 3.2 ms later",
             a=("A_board.sal", board()), b=("B_board_later.sal", board(offset=3 * MS + 20 * US)),
             planted="Nothing changed: B is the same sequence, 3.2 ms later in its file.",
             setup="Compare A ↔ B, Reference in A: Channel D4 PWR_GOOD, Rising. Reference in B: Same as A.",
             settings=ref_pg, expect="MATCH"),
        dict(folder="02_firmware_change", title="New firmware against the released one (CSV)",
             a=("A_released_fw.csv", FIX / "power_up_sequence.csv"), b=("B_new_fw.csv", FIX / "power_up_new_fw.csv"),
             planted="RESET_N released 500 µs later; PLL_LOCK never locks; SPI_SCK twice as fast; IRQ_N idles low "
                     "instead of high; LED bounces harder (10 ns spikes).  PWR_GOOD, CLK_EN, SPI_CS_N unchanged.",
             setup="Reference in A: Channel D0 PWR_GOOD, Rising. Reference in B: Same as A.",
             settings={"ref_channel": 0, "ref_edge": "rising"}, expect="NOT MATCHED"),
        dict(folder="03_probes_moved", title="The same new firmware, probes on other channels (CSV)",
             a=("A_released_fw.csv", FIX / "power_up_sequence.csv"), b=("B_new_fw_rewired.csv", FIX / "power_up_new_fw_rewired.csv"),
             planted="As 02, but in B the probes are on other inputs (LED on D0, PWR_GOOD on D1, ...) and RESET_N is "
                     "spelt Reset_N.",
             setup="Match channels: By name (Compare section).  By number it compares the wrong signals.",
             settings={"ref_channel": 0, "ref_edge": "rising"}, match="name", expect="NOT MATCHED"),
        dict(folder="04_board_planted", title="Board: one signal lost, a glitch, PWM stops early",
             a=("A_board.sal", FIX / "board_a.sal"), b=("B_board.sal", FIX / "board_b.sal"),
             planted="PLL_LOCK never locks; a 30 ns glitch on FAULT at +50 ms; fan PWM stops 100 ms early; "
                     "RESET_N +20 µs (inside the default tolerance: matched).",
             setup="Reference in A: Channel D4 PWR_GOOD, Rising. Reference in B: Same as A.",
             settings=ref_pg, expect="NOT MATCHED"),
        dict(folder="05_reference_moved", title="Only the reference moved",
             a=("A_board.sal", board()), b=("B_pwr_good_early.sal", board(shift={"PWR_GOOD": -150 * US})),
             planted="PWR_GOOD rises 150 µs earlier in B; every other signal is exactly where it was.",
             setup="Reference in A: Channel D4 PWR_GOOD, Rising. Reference in B: Same as A.  "
                   "Look at Between channels: only the pairs with PWR_GOOD differ.",
             settings=ref_pg, expect="NOT MATCHED"),
        dict(folder="06_one_channel_late", title="One signal late",
             a=("A_board.sal", board()), b=("B_pll_late.sal", board(shift={"PLL_LOCK": 800 * US})),
             planted="PLL_LOCK locks 800 µs later (9.8 ms instead of 9 ms; 5 % of 9 ms = 450 µs allowed).",
             setup="Reference in A: Channel D4 PWR_GOOD, Rising. Reference in B: Same as A.  "
                   "Between channels: only the pairs with PLL_LOCK differ.",
             settings=ref_pg, expect="NOT MATCHED"),
        dict(folder="07_false_start_use_own_reference", title="B's power-up has a false start: give B its own reference",
             a=("A_board.sal", board()), b=("B_false_start.sal", board(false_start=True)),
             planted="In B, PWR_GOOD blips 3 ms before the real rise (100 µs pulse); the real power-up is unchanged.",
             setup="First with Reference in B: Same as A -> NOT MATCHED (B is aligned on the blip).  "
                   "Then Reference in B: Its own, Channel D4 PWR_GOOD, Rising, Occurrence 2 -> MATCH on timing.",
             settings=ref_pg, reference_b={"ref_mode": "manual", "ref_channel": pg, "ref_edge": "rising", "occurrence": 2},
             expect="MATCH"),
        dict(folder="08_same_capture_binary_vs_csv", title="One capture, read from a binary export and from a CSV",
             a=("A_logic8_bin", FIX / "logic8_bin"), b=("B_logic8_digital.csv", FIX / "logic8_digital.csv"),
             planted="Nothing: both are Logic 2 exports of the same Logic 8 capture.",
             setup="Reference in A: Channel D0, Rising.  Add the A_logic8_bin folder itself (Folder… or paste its path).",
             settings={"ref_channel": 0, "ref_edge": "rising"}, expect="MATCH"),
        dict(folder="09_order_swapped", title="Two events in the other order",
             a=("A_board.sal", board()), b=("B_reset_after_pll.sal", board(shift={"RESET_N": 9250 * US})),
             planted="In B, RESET_N is released at 9.5 ms, after PLL_LOCK locks (9 ms): in A it came first (0.25 ms).",
             setup="Reference in A: Channel D4 PWR_GOOD, Rising. Reference in B: Same as A.  Open the Sequence tab: "
                   "the order in B is shown under the chain, and the steps around RESET_N are red.",
             settings=ref_pg, expect="NOT MATCHED"),
    ]


MEASURE = [
    ("sim_logic8.sal", FIX / "sim_logic8.sal", "Logic 8, simulated, 8 channels (Logic 2.4.48)"),
    ("sim_pro16.sal", FIX / "sim_pro16.sal", "Logic Pro 16, simulated, 16 channels"),
    ("logic_pro_8_250MSs.sal", FIX / "sal_corpus" / "logic_pro_8_250000k_0.5s.sal", "Logic Pro 8 at 250 MS/s, 0.5 s"),
    ("logic8_trigger.sal", FIX / "sal_corpus" / "logic_8_25000k_trigger.sal", "a trigger capture: time 0 is the trigger"),
    ("logic8_trimmed.sal", FIX / "sal_corpus" / "logic_8_25000k_trimmed.sal", "trimmed in Logic 2 (a window of the data)"),
    ("power_up_sequence.csv", FIX / "power_up_sequence.csv", "Logic 2 digital CSV, 8 named signals"),
    ("logic8_bin", FIX / "logic8_bin", "a Logic 2 binary export folder (digital_N.bin, v0)"),
    ("pro16_bin", FIX / "pro16_bin", "binary export of the Logic Pro 16 capture"),
]


# ------------------------------------------------------------- big captures

def large_random(path: Path) -> None:
    """60 M edges, 8 channels, 10 s at 100 MS/s: a fast clock, data lines, slow signals (~56 MB)."""
    rate, end = 100e6, 1_000_000_000
    rng = np.random.default_rng(1)
    plan = {0: 40_000_000, 1: 15_000_000, 2: 5_000_000, 3: 200_000, 4: 2000, 5: 40, 6: 3, 7: 0}
    files = {}
    for c, n in plan.items():
        if not n:
            e = np.zeros(0, np.int64)
        elif n < 1_000_000:
            e = np.sort(rng.choice(end - 2, n, replace=False) + 1)
        else:
            e = np.cumsum(rng.geometric(n / end, int(n * 1.02)).astype(np.int64))
            e = e[e < end - 1][:n]
        files[c] = salgen.channel_file(rate, salgen.chunks_from_edges(e, 0, 0, end, int(rate / 30)))
    salgen.write_sal(path, files, rate)


def large_clocks(path: Path, scale: int = 80) -> None:
    """3.3 G edges: steady clocks and a data line, 4.2 GB unpacked, ~300 MB as a .sal (written chunk by chunk)."""
    rate = 100e6
    rng = np.random.default_rng(0)
    with zipfile.ZipFile(salgen.META_FROM) as z:
        meta = json.loads(z.read("meta.json"))
    d = meta["data"]
    d["legacySettings"]["enabledChannels"] = [{"type": "Digital", "index": c} for c in range(3)]
    d["legacySettings"]["sampleRate"]["digital"] = rate
    d["legacySettings"]["glitchFilter"]["enabled"] = False
    d["timeManager"] = {"t0": {"type": "startOfCapture"}}
    d["digitalTriggerTime"] = -1

    def data(k):
        return rng.choice([37, 74, 111, 148, 185], k).astype(np.int64)

    def chan(make, per_chunk, steady):
        head = b"<SALEAE>" + struct.pack("<iiBdQd", 4, 100, 1, rate, 1_792_787_920_273, 0.5) + b"\0\0"
        n = 300 * scale
        yield head + struct.pack("<Q", n)
        a = 0
        pay = span = None
        for i in range(n):
            if pay is None or not steady:
                runs = make(per_chunk)
                pay, span = salgen.encode_runs(runs), int(runs.sum())
            yield struct.pack("<QQBBQ", a, a + span, 0, 0, len(pay)) + pay
            a += span

    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        z.writestr("meta.json", json.dumps(meta))
        for c, (make, k, steady) in enumerate([(lambda k: np.full(k, 200, np.int64), 16000, True),
                                               (lambda k: np.full(k, 37, np.int64), 90000, True), (data, 30000, False)]):
            with z.open(f"digital-{c}.bin", "w", force_zip64=True) as f:
                for part in chan(make, k, steady):
                    f.write(part)


# ------------------------------------------------------------------ build

def place(src, dest: Path) -> None:
    if isinstance(src, Path):
        if src.is_dir():
            shutil.copytree(src, dest)
        else:
            shutil.copy2(src, dest)
    else:
        write_board(dest, src)


def what_edge_bench_says(case: dict, a: Path, b: Path, report: Path) -> dict:
    from app import compare, excel, readers
    from app.measure import Settings
    ca, cb = readers.load(a), readers.load(b)
    s = Settings(**case["settings"])
    c = compare.compare(ca, cb, s, match=case.get("match", "number"), reference_b=case.get("reference_b"))
    excel.write_comparison(c, report, unit="ms")          # the Excel report, charts included
    out = {"headline": c.outcome["headline"], "channels": c.outcome["channels"], "pairs": c.outcome["pairs"],
           "steps": c.outcome["steps"],
           "sequence": [f"Td{x.k} {x.name_i} → {x.name_j}: A {x.td_a * 1e3:.6g} ms, B "
                        + ("—" if x.td_b is None else f"{x.td_b * 1e3:.6g} ms") + (" ✓" if x.matched else " ✗")
                        for x in c.steps],
           "reasons": c.outcome["reasons"], "summary": c.summary}
    if case.get("reference_b"):
        same = compare.compare(ca, cb, s, match=case.get("match", "number"))
        out["with_same_reference"] = {"headline": same.outcome["headline"], "reasons": same.outcome["reasons"]}
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--large", action="store_true", help="also the two big captures (~360 MB, a minute or two)")
    ap.add_argument("--out", type=Path, default=OUT)
    a = ap.parse_args()
    out: Path = a.out
    import tempfile
    from app.constants import C
    C["paths"]["cache_dir"] = tempfile.mkdtemp(prefix="edge-bench-test-data-")   # not the real cache
    keep_large = out / "large"
    for sub in ("measure", "compare", "reports"):
        shutil.rmtree(out / sub, ignore_errors=True)
    (out / "measure").mkdir(parents=True)
    t = time.time()

    for name, src, _what in MEASURE:
        place(src, out / "measure" / name)
    results = []
    for case in cases():
        folder = out / "compare" / case["folder"]
        folder.mkdir(parents=True)
        pa, pb = folder / case["a"][0], folder / case["b"][0]
        place(case["a"][1], pa)
        place(case["b"][1], pb)
        (out / "reports").mkdir(exist_ok=True)
        said = what_edge_bench_says(case, pa, pb, out / "reports" / f"{case['folder']}.xlsx")
        if said["headline"] != case["expect"]:
            print(f"!! {case['folder']}: expected {case['expect']}, Edge Bench says {said['headline']}: {said['reasons']}")
            return 1
        results.append({k: v for k, v in case.items() if k not in ("a", "b")} |
                       {"a": case["a"][0], "b": case["b"][0], "edge_bench_says": said})
        print(f"  {case['folder']:40s} {said['headline']}")

    if a.large:
        keep_large.mkdir(exist_ok=True)
        for name, make in (("random_60M_edges.sal", large_random), ("clocks_3G_edges.sal", large_clocks)):
            if not (keep_large / name).exists():
                print(f"  writing large/{name} ...", flush=True)
                make(keep_large / name)

    from app.constants import C as K
    (out / "cases.json").write_text(json.dumps({"made_by": f"scripts/make_test_data.py, Edge Bench {K.app.version}",
                                                "measure": [{"file": n, "what": w} for n, _s, w in MEASURE],
                                                "compare": results}, indent=2, ensure_ascii=False, default=str),
                                    encoding="utf-8")
    (out / "README.md").write_text(readme(results, K.app.version, keep_large), encoding="utf-8")
    z = out / "edge-bench-test-data.zip"
    z.unlink(missing_ok=True)
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED) as zf:
        for p in sorted([*(out / "measure").rglob("*"), *(out / "compare").rglob("*"), *(out / "reports").rglob("*"),
                         out / "README.md", out / "cases.json"]):
            if p.is_file():
                zf.write(p, Path("edge-bench-test-data") / p.relative_to(out))
    size = sum(p.stat().st_size for p in out.rglob("*") if p.is_file())
    print(f"{out}: {size / 1e6:,.0f} MB in {time.time() - t:.0f} s  (zip for Windows: {z.stat().st_size / 1e6:.1f} MB)")
    return 0


def readme(results: list[dict], version: str, large: Path) -> str:
    lines = [
        "# Edge Bench test data", "",
        f"Made by `scripts/make_test_data.py` (Edge Bench {version}). Delete the folder and run the script again to get",
        "exactly the same files; `--large` adds the big captures. Not in git, not installed.", "",
        "`edge-bench-test-data.zip` holds `measure/`, `compare/` and `reports/` with this README: copy it to a Windows PC.", "",
        "`reports/` has the Excel report Edge Bench writes for each compare case (settings as below, times in ms): open",
        "the *Sequence* sheet for the step table and its two charts.", "",
        "## measure/ — one capture at a time", "",
        "Open any of these (Add files…, or paste the path). Pick a reference channel; every other channel gets its Δt.", "",
        "| File | What it is |", "|---|---|",
        *[f"| `{n}` | {w} |" for n, _s, w in MEASURE],
        "", "To try the **cursor** reference: open any of them and double-click the waveform.", "",
        "## compare/ — pairs with known differences", "",
        "Add both files of a folder, switch to **Compare A ↔ B**, pick `A_…` as baseline and `B_…` as new, then set",
        "what *Setup* says. The default tolerances are used (delay ±1 µs or ±5 %, pulse ±10 ns or ±10 %).", "",
    ]
    for r in results:
        said = r["edge_bench_says"]
        lines += [f"### {r['folder']} — {r['title']}", "",
                  f"- **Files:** `{r['a']}` (A, baseline), `{r['b']}` (B, new)",
                  f"- **Planted:** {r['planted']}",
                  f"- **Setup:** {r['setup']}",
                  f"- **Edge Bench says:** **{said['headline']}** — sequence {said['steps']['matched']}/{said['steps']['compared']} steps, "
                  f"Δt from the reference {said['channels']['matched']}/"
                  f"{said['channels']['compared']}, between channels {said['pairs']['matched']}/{said['pairs']['compared']}"]
        lines += [f"  - {x}" for x in said["reasons"]]
        lines += ["- **Sequence (events sorted by Δt in A; Td = time to the next event):**"] + [f"  - {x}" for x in said["sequence"]]
        if "with_same_reference" in said:
            w = said["with_same_reference"]
            lines += [f"- **With Reference in B: Same as A instead:** **{w['headline']}**"] + [f"  - {x}" for x in w["reasons"]]
        lines.append("")
    lines += ["## large/ — speed and memory", ""]
    if large.exists() and any(large.iterdir()):
        lines += ["| File | What it is |", "|---|---|",
                  "| `random_60M_edges.sal` | 60 M edges, 8 channels, 10 s at 100 MS/s (~56 MB). First open 0.5–2 s on an 8-core Mac. |",
                  "| `clocks_3G_edges.sal` | 3.3 G edges of steady clocks (~300 MB, 4.2 GB unpacked). First open about 10 s with fast indexing, 21 s without. |",
                  "", "The first open unpacks into the cache; open it again to see the cached speed. App → Export cache → Clear cache resets that."]
    else:
        lines += ["Not made yet: run the script with `--large`."]
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    raise SystemExit(main())

"""Compare: a reference for each capture, Δt per channel, every channel pair, MATCH.

The core of this file is an oracle that knows nothing of app/: it works on the
raw 0/1 sample streams in whole samples (an edge at sample k is samples[k] !=
samples[k-1]), finds each capture's reference and every channel's first edge
by walking the samples, and decides "matched" from the tolerance rule written
out again here.  compare() must agree with it on every channel, every pair and
the verdict, for random captures and every kind of reference in A and in B.
"""
from __future__ import annotations

import itertools
from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient
from openpyxl import load_workbook

from app import excel
from app.capture import Capture, Channel, Segment
from app.compare import Tolerance, compare
from app.constants import C
from app.measure import Settings

RATE = 1e6                                   # 1 µs per sample
FLOOR = C.compare.resolution_floor_samples   # never flagged: up to this many samples


# ----------------------------------------------------------------- captures

def capture(samples: dict[int, np.ndarray], names: dict[int, str] | None = None, rate: float = RATE,
            start: int = 0) -> Capture:
    """Channels from sample streams; edge times k / rate, exactly as Logic 2 stores them."""
    chans = []
    for i, s in sorted(samples.items()):
        k = np.flatnonzero(np.diff(s)) + 1
        chans.append(Channel(i, (names or {}).get(i, f"CH{i}"),
                             [Segment(int(s[0]), start / rate, (start + len(s) - 1) / rate, (start + k) / rate)]))
    return Capture(path=Path("synthetic"), source="csv", channels=chans, sample_rate=rate)


def stream(n: int, edges: list[int], level0: int = 0) -> np.ndarray:
    s = np.full(n, level0, np.int8)
    for k in sorted(edges):
        s[k:] ^= 1
    return s


# ------------------------------------------------------------------- oracle

def edges_of(s: np.ndarray, kind: str, from_k: int) -> list[tuple[int, bool]]:
    """(sample, rising) of every edge of `kind` at sample >= from_k."""
    out = []
    for k in range(max(1, from_k), len(s)):
        if s[k] != s[k - 1]:
            rising = s[k] > s[k - 1]
            if kind == "any" or (kind == "rising") == rising:
                out.append((k, rising))
    return out


def oracle_reference(samples, ref: dict, excluded: list[int]):
    """(sample, channel or None, rising or None) of the reference, or None."""
    mode = ref.get("ref_mode", "manual")
    from_k = 0 if ref.get("search_from_s") is None else int(np.ceil(ref["search_from_s"] * RATE - 1e-9))
    if mode == "cursor":
        k = int(round(ref["cursor_s"] * RATE))
        return (k, None, None) if 0 <= k < len(next(iter(samples.values()))) else None
    if mode == "manual":
        found = edges_of(samples[ref["ref_channel"]], ref.get("ref_edge", "rising"), from_k)
        occ = ref.get("occurrence", 1)
        return (found[occ - 1][0], ref["ref_channel"], found[occ - 1][1]) if len(found) >= occ else None
    best = None
    for i in sorted(samples):
        if i in excluded:
            continue
        found = edges_of(samples[i], ref.get("ref_edge", "rising"), from_k)
        if found and (best is None or found[0][0] < best[0]):
            best = (found[0][0], i, found[0][1])
    return best


def oracle_channel(s, ref_k: int, kind: str):
    """(dt in samples, rising) of the first `kind` edge at or after the reference sample, or None."""
    found = edges_of(s, kind, ref_k)
    return (found[0][0] - ref_k, found[0][1]) if found else None


def allowed(dt_a_samples: float, tol: Tolerance) -> float:
    """The tolerance rule, in seconds: absolute or relative, whichever is larger, never below the floor."""
    return max(tol.time_abs_s, tol.time_rel * abs(dt_a_samples) / RATE, FLOOR / RATE)


AMBIGUOUS = "ambiguous"


def decide(delta: int, base: int, tol: Tolerance):
    """|delta| within the limit (both in samples)?  None within a thousandth of a sample of it: either is right."""
    limit = allowed(base, tol) * RATE
    if abs(abs(delta) - limit) < 1e-3:
        return None
    return abs(delta) < limit


def oracle(samples_a, samples_b, ref_a: dict, ref_b: dict, target: str, tol: Tolerance, excluded_a=()):
    """Everything compare() decides about timing, from the samples alone."""
    ra = oracle_reference(samples_a, ref_a, list(excluded_a))
    rb = oracle_reference(samples_b, ref_b, list(excluded_a))
    per = {}
    for i in sorted(samples_a):
        is_ref = (ra and ra[1] == i) or (rb and rb[1] == i)
        if i in excluded_a and not is_ref:
            continue

        def one(samples, r):
            if r is None:
                return None
            if r[1] == i:
                return (0, r[2])                     # the reference channel: Δt = 0
            return oracle_channel(samples[i], r[0], target)

        a, b = one(samples_a, ra), one(samples_b, rb)
        if a is None and b is None:
            per[i] = None
        elif a is None or b is None:
            per[i] = False
        else:
            if a[1] != b[1]:
                per[i] = False                       # the direction flipped: never a match
            else:
                m = decide(b[0] - a[0], a[0], tol)
                per[i] = AMBIGUOUS if m is None else m
        per[i] = (per[i], a, b)
    found = [i for i, (_m, a, b) in per.items() if a is not None and b is not None]
    pairs = {}
    for x, y in itertools.combinations(found, 2):
        da = per[y][1][0] - per[x][1][0]
        db = per[y][2][0] - per[x][2][0]
        m = decide(db - da, da, tol)
        pairs[(x, y)] = (da, db, AMBIGUOUS if m is None else m)
    return ra, rb, per, pairs


def oracle_sequence(ra, per, tol):
    """A's events sorted by Δt (the reference channel first among equals, then channel order), and every step.

    Returns [(from, to, td_a, td_b or None, matched or AMBIGUOUS, swapped)], from = None for a cursor.
    """
    if ra is None:
        return []
    found = sorted((i for i, (_m, a, _b) in per.items() if a is not None),
                   key=lambda i: (per[i][1][0], i != ra[1], i))
    chain = ([None] if ra[1] is None else []) + found
    out = []
    for x, y in zip(chain, chain[1:]):
        ax = 0 if x is None else per[x][1][0]
        td_a = per[y][1][0] - ax
        bx = 0 if x is None else (per[x][2][0] if per[x][2] is not None else None)
        by = per[y][2][0] if per[y][2] is not None else None
        td_b = None if bx is None or by is None else by - bx
        m = False if td_b is None else decide(td_b - td_a, td_a, tol)
        out.append((x, y, td_a, td_b, AMBIGUOUS if m is None else m, td_b is not None and td_b < 0))
    return out


# ------------------------------------------------------- the random check

def settings_of(ref: dict, target: str, excluded=()) -> Settings:
    return Settings(**{k: v for k, v in ref.items()}, target_edge=target, excluded=list(excluded))


def random_reference(rng, samples, n: int) -> dict:
    mode = rng.choice(["manual", "manual", "auto", "cursor"])
    ref = {"ref_mode": str(mode), "ref_edge": str(rng.choice(["rising", "falling", "any"]))}
    if mode == "manual":
        ref["ref_channel"] = int(rng.choice(sorted(samples)))
        ref["occurrence"] = int(rng.integers(1, 4))
    if mode == "cursor":
        ref["cursor_s"] = int(rng.integers(0, n)) / RATE
    elif rng.random() < 0.3:
        ref["search_from_s"] = int(rng.integers(0, n // 2)) / RATE
    return ref


def perturb(rng, samples: dict[int, np.ndarray]) -> dict[int, np.ndarray]:
    """B: A with some channels moved by a few samples, some by many, one sometimes silenced."""
    out = {}
    for i, s in samples.items():
        shift = int(rng.choice([0, 0, 0, 1, 2, 3, 5, 40]))
        t = np.roll(s, shift)
        t[:shift] = s[0]
        if rng.random() < 0.08:
            t[:] = s[0]                              # this channel never toggles in B
        out[i] = t
    return out


@pytest.mark.parametrize("seed", range(150))
def test_compare_agrees_with_the_sample_by_sample_oracle(seed):
    rng = np.random.default_rng(seed)
    n = int(rng.integers(400, 1500))
    chans = int(rng.integers(2, 7))
    samples_a = {i: synth_stream(rng, n) for i in range(chans)}
    samples_b = perturb(rng, samples_a) if rng.random() < 0.8 else dict(samples_a)
    ref_a = random_reference(rng, samples_a, n)
    ref_b = random_reference(rng, samples_b, n) if rng.random() < 0.6 else None
    target = str(rng.choice(["rising", "falling", "any"]))
    excluded = [int(x) for x in rng.choice(chans, int(rng.integers(0, 2)), replace=False)]
    tol = Tolerance(time_abs_s=float(rng.choice([2, 2.5, 3, 7.5])) / RATE,
                    time_rel=float(rng.choice([0.0, 0.0, 0.01, 0.05, 0.1234])))

    cap_a, cap_b = capture(samples_a), capture(samples_b)
    if ref_b is None:                                  # B follows A's reference (same channel number)
        ref_b_eff = dict(ref_a)
    else:
        ref_b_eff = ref_b
    try:
        c = compare(cap_a, cap_b, settings_of(ref_a, target, excluded), tol, activity=False,
                    reference_b=ref_b, cursor_b_s=ref_a.get("cursor_s") if ref_b is None else None)
    except ValueError:
        pytest.fail("a valid comparison raised")
    ra, rb, per, pairs = oracle(samples_a, samples_b, ref_a, ref_b_eff, target, tol, excluded)

    # the references
    assert (c.reference_a is None) == (ra is None)
    assert (c.reference_b is None) == (rb is None)
    if ra:
        assert round(c.reference_a["time"] * RATE) == ra[0] and c.reference_a["channel"] == ra[1]
    if rb:
        assert round(c.reference_b["time"] * RATE) == rb[0] and c.reference_b["channel"] == rb[1]

    # Δt from the reference, channel by channel
    rows = {r.index: r for r in c.rows if r.verdict != "excluded"}
    assert set(rows) == set(per)
    for i, (m, a, b) in per.items():
        r = rows[i]
        if m != AMBIGUOUS:
            assert r.dt_matched == m, (i, a, b, r.dt_delta, r.dt_limit)
        if a is not None and b is not None:
            assert round(r.dt_delta * RATE) == b[0] - a[0]
            assert r.dt_limit == pytest.approx(allowed(a[0], tol), rel=1e-12)

    # every pair
    got = {(p.i, p.j): p for p in c.pairs}
    assert set(got) == set(pairs)
    for key, (da, db, m) in pairs.items():
        p = got[key]
        assert (round(p.delay_a * RATE), round(p.delay_b * RATE)) == (da, db), key
        if m != AMBIGUOUS:
            assert p.matched == m, key
        assert round(p.delta * RATE) == db - da

    # the sequence: A's order, every step against B
    want = oracle_sequence(ra, per, tol) if rb is not None or ra is None else oracle_sequence(ra, per, tol)
    got_steps = [(st.i, st.j, round(st.td_a * RATE), None if st.td_b is None else round(st.td_b * RATE), st.matched, st.swapped)
                 for st in c.steps]
    assert [g[:4] for g in got_steps] == [w[:4] for w in want]
    for g, w in zip(got_steps, want):
        if w[4] != AMBIGUOUS:
            assert g[4] == w[4], (g, w)
        assert g[5] == w[5], (g, w)
    if c.outcome["matched"]:
        assert all(st.matched for st in c.steps)

    # the counts, and the verdict as far as timing decides it
    o = c.outcome
    if any(v[0] == AMBIGUOUS for v in per.values()) or any(v[2] == AMBIGUOUS for v in pairs.values()):
        return                                       # on a limit: the counts may go either way
    compared = [v for v in per.values() if v[0] is not None]
    assert o["channels"] == {"matched": sum(1 for v in compared if v[0]), "compared": len(compared)}
    assert o["pairs"] == {"matched": sum(1 for v in pairs.values() if v[2]), "compared": len(pairs)}
    timing_ok = ra is not None and rb is not None and all(v[0] for v in compared) and all(v[2] for v in pairs.values())
    if not timing_ok:
        assert not o["matched"] and o["headline"] == "NOT MATCHED" and o["reasons"]
    if o["matched"]:
        assert timing_ok and all(r.verdict in ("same", "excluded") for r in c.rows)


def synth_stream(rng, n: int) -> np.ndarray:
    s = np.zeros(n, np.int8)
    lvl, k = int(rng.integers(0, 2)), 0
    p = float(rng.choice([0.005, 0.02, 0.1]))
    while k < n:
        run = int(rng.geometric(p))
        s[k:k + run] = lvl
        k += run
        lvl ^= 1
    return s


# --------------------------------------------------------- what it is for

N = 6000
BOARD = {                                     # a power-up sequence, edges in samples (1 µs)
    0: [1000],                                # PWR_GOOD  rises: the event
    1: [1200],                                # RESET_N   +200 µs
    2: [1350],                                # CLK_EN    +350 µs
    3: [2100, 2400],                          # PLL_LOCK  +1.1 ms, a 300 µs pulse
    4: [2600, 2601],                          # SPI_CS_N  +1.6 ms, a 1-sample glitch
}
NAMES = {0: "PWR_GOOD", 1: "RESET_N", 2: "CLK_EN", 3: "PLL_LOCK", 4: "SPI_CS_N"}


def board(shift: dict[int, int] | None = None, offset: int = 0, names=NAMES, drop=()) -> Capture:
    shift = shift or {}
    return capture({i: stream(N, [] if i in drop else [k + offset + shift.get(i, 0) for k in e])
                    for i, e in BOARD.items()}, names)


def test_the_same_board_matches_everywhere():
    c = compare(board(), board(), Settings(ref_channel=0))
    o = c.outcome
    assert o["matched"] and o["headline"] == "MATCH" and o["reasons"] == []
    assert o["channels"] == {"matched": 5, "compared": 5} and o["pairs"] == {"matched": 10, "compared": 10}
    assert all(r.dt_matched for r in c.rows) and all(p.matched for p in c.pairs)


def test_a_capture_started_later_matches_with_its_own_reference_time():
    """B recorded the same sequence 3 ms later in its file: each aligned on its own PWR_GOOD edge."""
    c = compare(board(), board(offset=3000 - 1000 + 17), Settings(ref_channel=0))
    assert c.outcome["matched"], c.outcome["reasons"]


def test_b_with_its_own_reference_channel():
    """In B the event is taken from RESET_N (probe on D0 was missing, say): its Δt are 200 µs shorter."""
    c = compare(board(), board(), Settings(ref_channel=0),
                reference_b={"ref_mode": "manual", "ref_channel": 1, "ref_edge": "rising"})
    assert c.reference_b["channel"] == 1 and round(c.reference_b["time"] * RATE) == 1200
    by = {r.index: r for r in c.rows}
    # PWR_GOOD was the reference in A (Δt 0); in B it fired before the reference: lost
    assert by[0].a.status == "reference" and by[0].b.status == "no_edge" and by[0].dt_matched is False
    # RESET_N: an edge 200 µs after the reference in A, the reference itself (Δt 0) in B -- compared, not skipped
    assert by[1].a.status == "ok" and by[1].b.status == "reference"
    assert round(by[1].dt_delta * RATE) == -200 and by[1].dt_matched is False
    for i in (2, 3, 4):
        assert round(by[i].dt_delta * RATE) == -200 and not by[i].dt_matched
    # between channels nothing changed
    assert c.pairs and all(p.matched for p in c.pairs)
    o = c.outcome
    assert not o["matched"]
    assert any("moved together by about -200 µs" in r and "the reference itself moved" in r for r in o["reasons"])
    assert o["reference_shift"] == pytest.approx(-200e-6)
    assert any(r.startswith("An edge after the reference in A but not in B: D0 PWR_GOOD") for r in o["reasons"])


def test_moving_only_the_reference_is_told_apart_from_moving_channels():
    """PWR_GOOD rises 150 µs earlier in B, nothing else changes."""
    c = compare(board(), board({0: -150}), Settings(ref_channel=0))
    o = c.outcome
    assert [r.dt_matched for r in c.rows] == [True, False, False, False, False]
    assert not o["matched"] and o["reference_shift"] == pytest.approx(150e-6)
    # pairs with PWR_GOOD differ (it is a channel too); the pairs among the others all match
    bad = {(p.i, p.j) for p in c.pairs if not p.matched}
    assert bad == {(0, 1), (0, 2), (0, 3), (0, 4)}
    assert any("The other channels moved together by about +150 µs" in r for r in o["reasons"])


def test_one_late_channel_fails_itself_and_exactly_its_pairs():
    c = compare(board(), board({3: 80}), Settings(ref_channel=0))        # PLL_LOCK 80 µs late (limit 55 µs at 1.1 ms)
    by = {r.index: r for r in c.rows}
    assert [i for i, r in by.items() if not r.dt_matched] == [3]
    assert by[3].dt_limit == pytest.approx(max(C.compare.time_abs_s, C.compare.time_rel * 1100e-6))
    bad = sorted((p.i, p.j) for p in c.pairs if not p.matched)
    assert bad == [(0, 3), (1, 3), (2, 3), (3, 4)]
    o = c.outcome
    assert o["channels"] == {"matched": 4, "compared": 5} and o["pairs"] == {"matched": 6, "compared": 10}
    assert o["reasons"][0] == "Δt from the reference differs on 1 of 5 channels: D3 PLL_LOCK."
    assert o["reasons"][1] == "Sequence: 2 of 4 steps differ: Td3 CLK_EN → PLL_LOCK (+80 µs), Td4 PLL_LOCK → SPI_CS_N (-80 µs)."
    assert o["reasons"][2] == "Between channels, 4 of 10 pairs differ."
    assert o["steps"] == {"matched": 2, "compared": 4}


@pytest.mark.parametrize("late, matched", [(2, True), (3, False)])
def test_the_two_sample_floor_holds_far_into_a_long_capture(late, matched):
    """1 h into a 100 MS/s capture, times are ~3.6e11 samples: the float error must not flag 2 samples."""
    rate, base = 100e6, 360_000_000_000
    def cap(extra):
        times = {0: [base], 1: [base + 123_457 + extra], 2: [base + 999_983]}
        return Capture(path=Path("long"), source="sal", sample_rate=rate,
                       channels=[Channel(i, f"C{i}", [Segment(0, 0.0, (base + 2_000_000) / rate, np.array(t) / rate)])
                                 for i, t in times.items()])
    tol = Tolerance(time_abs_s=0.0, time_rel=0.0)
    c = compare(cap(0), cap(late), Settings(ref_channel=0), tol)
    assert {r.index: r.dt_matched for r in c.rows}[1] is matched
    assert sorted((p.i, p.j, p.matched) for p in c.pairs) == [(0, 1, matched), (0, 2, True), (1, 2, matched)]


@pytest.mark.parametrize("moved_us, matched", [(49, True), (51, False)])
def test_relative_tolerance_on_delays_and_on_pairs(moved_us, matched):
    """5 % of 1 ms = 50 µs; the absolute limit is set lower so the relative one decides."""
    a = capture({0: stream(N, [1000]), 1: stream(N, [2000])})
    b = capture({0: stream(N, [1000]), 1: stream(N, [2000 + moved_us])})
    tol = Tolerance(time_abs_s=10e-6, time_rel=0.05)
    c = compare(a, b, Settings(ref_channel=0), tol)
    assert c.rows[1].dt_matched is matched and c.pairs[0].matched is matched
    assert c.pairs[0].limit == pytest.approx(50e-6) and c.outcome["matched"] is matched


def test_no_reference_in_b_is_not_a_match():
    c = compare(board(), board(), Settings(ref_channel=0),
                reference_b={"ref_mode": "manual", "ref_channel": 0, "ref_edge": "falling"})
    o = c.outcome
    assert c.reference_b is None and not o["matched"]
    assert o["reasons"][0] == "No reference in B: nothing could be lined up."


def test_an_edge_found_in_neither_capture_is_not_held_against_them():
    a = capture({0: stream(N, [1000]), 1: stream(N, [2000]), 2: stream(N, [])})
    c = compare(a, a, Settings(ref_channel=0))
    assert [r.dt_matched for r in c.rows] == [True, True, None]
    assert c.outcome["channels"] == {"matched": 2, "compared": 2} and c.outcome["matched"]
    assert [(p.i, p.j) for p in c.pairs] == [(0, 1)]


def test_excluded_channels_are_left_out_of_channels_and_pairs():
    c = compare(board(), board({3: 500}), Settings(ref_channel=0, excluded=[3]))
    assert {r.index: r.verdict for r in c.rows}[3] == "excluded"
    assert all(3 not in (p.i, p.j) for p in c.pairs) and len(c.pairs) == 6
    assert c.outcome["matched"]
    # ... unless it is B's reference
    c = compare(board(), board(), Settings(ref_channel=0, excluded=[3]),
                reference_b={"ref_mode": "manual", "ref_channel": 3, "ref_edge": "rising"})
    assert {r.index: r.verdict for r in c.rows}[3] != "excluded"


def test_matched_by_name_with_its_own_reference_in_b():
    """Probes moved between captures: B's channels are numbered differently, B's reference is given in B's numbers."""
    order = [3, 0, 4, 1, 2]                           # A's D0 is B's D3, ...
    b_names = {order[i]: NAMES[i] for i in NAMES}
    b = capture({order[i]: stream(N, BOARD[i]) for i in BOARD}, b_names)
    c = compare(board(), b, Settings(ref_channel=0), match="name",
                reference_b={"ref_mode": "manual", "ref_channel": 3, "ref_edge": "rising"})   # PWR_GOOD in B
    assert c.reference_b["name"] == "PWR_GOOD" and c.outcome["matched"], c.outcome["reasons"]
    assert {(r.index, r.index_b) for r in c.rows} == {(i, order[i]) for i in NAMES}
    # B following A's reference by name gives the same answer
    same = compare(board(), b, Settings(ref_channel=0), match="name")
    assert same.outcome == c.outcome


def test_first_to_change_and_cursor_references_in_b():
    a, b = board(), board(offset=500)
    auto = compare(a, b, Settings(ref_channel=0), reference_b={"ref_mode": "auto", "ref_edge": "rising"})
    assert auto.reference_b["channel"] == 0 and auto.outcome["matched"]
    cur = compare(a, b, Settings(ref_channel=0), reference_b={"ref_mode": "cursor", "cursor_s": 1500 / RATE})
    assert cur.reference_b["channel"] is None and round(cur.reference_b["time"] * RATE) == 1500
    assert cur.outcome["matched"]                     # the cursor sits exactly on B's PWR_GOOD edge
    off = compare(a, b, Settings(ref_channel=0), reference_b={"ref_mode": "cursor", "cursor_s": 1400 / RATE})
    # the cursor is 100 µs before B's event: every channel, PWR_GOOD included, is 100 µs later -- and they line up
    assert not off.outcome["matched"] and off.outcome["reference_shift"] == pytest.approx(100e-6)
    assert all(p.matched for p in off.pairs)


def test_occurrence_and_search_from_in_b():
    """B's event is the second power-up in its capture."""
    # power down at 2.9 ms (a channel left high goes low), and the same sequence again 3 ms later
    twice = {i: stream(N, e + ([2900] if len(e) % 2 else []) + [k + 3000 for k in e]) for i, e in BOARD.items()}
    b = capture(twice, NAMES)
    first = compare(board(), b, Settings(ref_channel=0, ref_edge="rising"),
                    reference_b={"ref_mode": "manual", "ref_channel": 0, "ref_edge": "rising", "occurrence": 1})
    second = compare(board(), b, Settings(ref_channel=0, ref_edge="rising"),
                     reference_b={"ref_mode": "manual", "ref_channel": 0, "ref_edge": "rising", "occurrence": 2})
    later = compare(board(), b, Settings(ref_channel=0, ref_edge="rising"),
                    reference_b={"ref_mode": "manual", "ref_channel": 0, "ref_edge": "rising", "search_from_s": 0.003})
    assert round(second.reference_b["time"] * RATE) == round(later.reference_b["time"] * RATE) == 4000
    assert second.outcome["matched"] and later.outcome["matched"]
    # from the first power-up the timing matches, but B powers down and up again in the span after it
    o = first.outcome
    assert o["channels"]["matched"] == o["channels"]["compared"] == 5 and o["pairs"] == {"matched": 10, "compared": 10}
    assert not o["matched"] and o["reasons"] == [o["reasons"][0]] and o["reasons"][0].startswith("Other checks")
    assert {x.metric for r in first.rows for x in r.reasons} == {"duty", "min_pulse"}   # the second power-up shows


def test_bad_references_for_b_are_refused():
    for bad in ({"ref_mode": "manual"}, {"ref_mode": "cursor"}, {"ref_mode": "sideways"},
                {"ref_mode": "manual", "ref_channel": 0, "occurrence": 0}, {"colour": "red"}):
        with pytest.raises(ValueError):
            compare(board(), board(), Settings(ref_channel=0), reference_b=bad)
    with pytest.raises(KeyError):                                       # no such channel in B
        compare(board(), board(), Settings(ref_channel=0), reference_b={"ref_mode": "manual", "ref_channel": 9})


def test_without_a_reference_for_b_nothing_changed_from_before():
    """reference_b=None is the old behaviour: B uses A's reference (and A's settings) as before."""
    a, b = board(), board({2: 30})
    old = compare(a, b, Settings(ref_channel=0, ref_edge="rising", occurrence=1))
    explicit = compare(a, b, Settings(ref_channel=0, ref_edge="rising", occurrence=1),
                       reference_b={"ref_mode": "manual", "ref_channel": 0, "ref_edge": "rising", "occurrence": 1})
    assert old.outcome == explicit.outcome
    assert [(r.dt_delta, r.dt_matched, r.verdict) for r in old.rows] == [(r.dt_delta, r.dt_matched, r.verdict) for r in explicit.rows]


# ----------------------------------------------------------- out of the app

def test_workbook_carries_the_verdict_and_every_pair(tmp_path):
    from tests.test_compare import comparison_table
    c = compare(board(), board({3: 80}), Settings(ref_channel=0),
                reference_b={"ref_mode": "manual", "ref_channel": 0, "ref_edge": "rising", "search_from_s": 0.0005})
    wb = load_workbook(excel.write_comparison(c, tmp_path / "m.xlsx", unit="µs"))
    ws = wb["Comparison"]
    assert ws["A1"].value == "NOT MATCHED"
    assert ws["B2"].value == "Δt from the reference differs on 1 of 5 channels: D3 PLL_LOCK."
    hdr, rows = comparison_table(ws)
    assert rows[3][hdr.index("Δt matched")] == "NO" and rows[3][hdr.index("B − A [µs]")] == 80
    assert rows[1][hdr.index("Δt matched")] == "yes"
    pairs = list(wb[C.compare.sheet_pairs].iter_rows(min_row=2, values_only=True))
    assert len(pairs) == 10
    assert ("D1 RESET_N", "D3 PLL_LOCK", 900, 980, 80) in [p[:5] for p in pairs]
    assert sum(1 for p in pairs if p[6] == "NO") == 4
    settings = {r[0].value: r[1].value for r in wb["Settings"].iter_rows(min_row=2)}
    assert settings["Result"].startswith("NOT MATCHED: Δt from the reference differs on 1 of 5")
    assert settings["Reference rule in A"] == "channel 0, rising edge #1"
    assert settings["Reference rule in B"] == "channel 0, rising edge #1, searched from 0.0005 s"
    ok = load_workbook(excel.write_comparison(compare(board(), board(), Settings(ref_channel=0)), tmp_path / "ok.xlsx"))
    assert ok["Comparison"]["A1"].value == "MATCH"


def test_reference_b_over_http(tmp_path, monkeypatch):
    from server import api as srv
    fix = Path(__file__).parent / "fixtures"
    client = TestClient(srv.api)
    ids = []
    for name in ("power_up_sequence.csv", "power_up_sequence.csv"):
        f = client.post("/api/files", json={"paths": [str(fix / name)]}).json()["added"][0]
        ids.append(f["id"])
    a_id = ids[0]
    f = client.post("/api/files", json={"paths": [str(fix / "power_up_new_fw.csv")]}).json()["added"][0]
    b_id = f["id"]
    import time
    for _ in range(200):
        if all(x["status"] == "ready" for x in client.get("/api/files").json()["files"] if x["id"] in (a_id, b_id)):
            break
        time.sleep(0.05)
    body = {"a_id": a_id, "b_id": b_id, "settings": {"ref_channel": 0}}
    plain = client.post("/api/compare", json=body).json()
    assert plain["outcome"]["headline"] == "NOT MATCHED" and len(plain["pairs"]) == 21
    assert plain["rows"][1]["dt_matched"] is False and plain["rows"][1]["dt_limit"] == pytest.approx(1e-4)
    own = client.post("/api/compare", json={**body, "reference_b": {"ref_mode": "manual", "ref_channel": 1, "ref_edge": "any"}}).json()
    assert own["reference_b"]["channel"] == 1 and own["settings_b"]["ref_channel"] == 1
    for bad in ({"ref_mode": "manual"}, {"ref_mode": "manual", "ref_channel": 42}, {"colour": 1}):
        r = client.post("/api/compare", json={**body, "reference_b": bad})
        assert r.status_code == 422, (bad, r.text)
    out = tmp_path / "x.xlsx"
    e = client.post("/api/export/compare", json={**body, "reference_b": {"ref_mode": "auto", "ref_edge": "rising"},
                                                 "unit": "µs", "path": str(out)})
    assert e.status_code == 200, e.text
    settings = {r[0].value: r[1].value for r in load_workbook(out)["Settings"].iter_rows(min_row=2)}
    assert settings["Reference rule in B"] == "first channel to change, rising edge #1"


# ------------------------------------------- what the planted bugs showed

def test_float_rounding_never_flags_the_two_sample_floor():
    """Late in long captures an exactly-2-sample move came out as 2.00002 samples: 1478 of 3000 were flagged."""
    rng = np.random.default_rng(0)
    tol = Tolerance(time_abs_s=0.0, time_rel=0.0)
    for _ in range(400):
        rate = float(rng.choice([1e6, 25e6, 100e6, 250e6, 500e6]))
        base_a, base_b, gap = (int(x) for x in (rng.integers(0, 10**12), rng.integers(0, 10**12), rng.integers(1, 10**7)))

        def cap(base, extra):
            end = (base + 2 * gap + 10) / rate
            return Capture(path=Path("x"), source="sal", sample_rate=rate, channels=[
                Channel(0, "R", [Segment(0, 0.0, end, np.array([base]) / rate)]),
                Channel(1, "X", [Segment(0, 0.0, end, np.array([base + gap + extra]) / rate)]),
                Channel(2, "Y", [Segment(0, 0.0, end, np.array([base + 2 * gap]) / rate)])])
        two = compare(cap(base_a, 0), cap(base_b, 2), Settings(ref_channel=0), tol, activity=False)
        three = compare(cap(base_a, 0), cap(base_b, 3), Settings(ref_channel=0), tol, activity=False)
        assert two.rows[1].dt_matched and all(p.matched for p in two.pairs), (rate, base_a, base_b, gap)
        assert three.rows[1].dt_matched is False and [p.matched for p in three.pairs] == [False, True, False]


def test_exactly_on_the_limit_matches_one_sample_more_does_not():
    rate = float(2 ** 20)                              # exact in binary: no rounding at all
    def cap(extra):
        return capture({0: stream(N, [1000]), 1: stream(N, [1100 + extra])}, rate=rate)
    tol = Tolerance(time_abs_s=5 / rate, time_rel=0.0)
    assert compare(cap(0), cap(5), Settings(ref_channel=0), tol).rows[1].dt_matched is True
    assert compare(cap(0), cap(6), Settings(ref_channel=0), tol).rows[1].dt_matched is False


def test_a_pair_is_judged_on_its_own_delay():
    """Relative limit of a pair: 5 % of the delay between the two channels, not of either Δt."""
    a = capture({0: stream(N, [100]), 1: stream(N, [1100]), 2: stream(N, [3100])})
    b = capture({0: stream(N, [100]), 1: stream(N, [1100]), 2: stream(N, [3220])})   # 1 -> 2: 2000 -> 2120 µs
    c = compare(a, b, Settings(ref_channel=0), Tolerance(time_abs_s=10e-6, time_rel=0.05))
    p12 = next(p for p in c.pairs if (p.i, p.j) == (1, 2))
    assert p12.limit == pytest.approx(100e-6) and not p12.matched          # 120 > 5 % of 2000
    assert c.rows[2].dt_matched                                            # 120 <= 5 % of 3000 from the reference


def test_a_channel_only_in_a_is_named_in_the_verdict():
    a = capture({0: stream(N, [1000]), 1: stream(N, [1200]), 5: stream(N, [1300])}, {0: "REF", 1: "X", 5: "Z"})
    b = capture({0: stream(N, [1000]), 1: stream(N, [1200])}, {0: "REF", 1: "X"})
    o = compare(a, b, Settings(ref_channel=0)).outcome
    assert not o["matched"] and o["missing"] == 1 and "Not in both captures: D5 Z." in o["reasons"]


def test_unknown_settings_for_b_are_refused_even_with_a_valid_mode():
    with pytest.raises(ValueError, match="no setting 'colour'"):
        compare(board(), board(), Settings(ref_channel=0), reference_b={"ref_mode": "auto", "colour": "red"})


def test_b_with_its_own_cursor_has_no_borrowed_cursor_note():
    a_cur = Settings(ref_mode="cursor", cursor_s=1000 / RATE)
    own = compare(board(), board(offset=7), a_cur, reference_b={"ref_mode": "cursor", "cursor_s": 1007 / RATE})
    assert own.outcome["matched"] and not any("no cursor of its own" in n for n in own.notes)
    borrowed = compare(board(), board(), a_cur)
    assert any("no cursor of its own" in n for n in borrowed.notes)


def test_the_reference_moving_is_not_claimed_when_another_channel_moved_too():
    c = compare(board(), board({0: -150, 3: 80}), Settings(ref_channel=0))
    assert c.outcome["reference_shift"] is None
    assert not any("the reference itself moved" in r for r in c.outcome["reasons"])


def test_the_reference_channels_own_pulse_is_compared():
    """PLL_LOCK as the reference: its pulse is 300 µs in A, 500 µs in B."""
    a = board()
    b = capture({**{i: stream(N, e) for i, e in BOARD.items()}, 3: stream(N, [2100, 2600])}, NAMES)
    c = compare(a, b, Settings(ref_channel=3))
    ref_row = next(r for r in c.rows if r.index == 3)
    assert ref_row.a.status == "reference" and ref_row.a.first_pulse == pytest.approx(300e-6)
    assert [x.metric for x in ref_row.reasons] == ["first_pulse"] and not c.outcome["matched"]



# ------------------------------------------------------------ the sequence

def test_the_sequence_is_sorted_by_delay_and_each_step_is_the_time_to_the_next_event():
    """AC detect (the reference), then uC high, then amp reset: Td1 = uC - AC, Td2 = amp - uC."""
    from app.sequence import steps
    from app.measure import run
    names = {0: "AMP_RESET", 1: "AC_DETECT", 2: "UC_HIGH"}
    a = capture({0: stream(N, [4000]), 1: stream(N, [1000]), 2: stream(N, [2200])}, names)
    st = steps(run(a, Settings(ref_channel=1)))
    assert [(x.name_i, x.name_j, round(x.td * RATE)) for x in st] == [("AC_DETECT", "UC_HIGH", 1200), ("UC_HIGH", "AMP_RESET", 1800)]
    b = capture({0: stream(N, [4300]), 1: stream(N, [1000]), 2: stream(N, [2200])}, names)    # amp reset 300 µs later
    c = compare(a, b, Settings(ref_channel=1), Tolerance(time_abs_s=10e-6, time_rel=0.05))
    assert [(x.k, x.name_i, x.name_j, round(x.td_a * RATE), round(x.td_b * RATE), x.matched) for x in c.steps] == [
        (1, "AC_DETECT", "UC_HIGH", 1200, 1200, True), (2, "UC_HIGH", "AMP_RESET", 1800, 2100, False)]
    assert c.outcome["steps"] == {"matched": 1, "compared": 2}
    assert "Sequence: 1 of 2 steps differ: Td2 UC_HIGH → AMP_RESET (+300 µs)." in c.outcome["reasons"]
    assert c.sequence["order_a"] == [1, 2, 0] and c.sequence["order_b"] == [1, 2, 0] and c.sequence["swapped"] == []


def test_a_swapped_order_is_found_and_named():
    """In B the amp resets before the uC is up."""
    names = {0: "AC_DETECT", 1: "UC_HIGH", 2: "AMP_RESET"}
    a = capture({0: stream(N, [1000]), 1: stream(N, [2200]), 2: stream(N, [4000])}, names)
    b = capture({0: stream(N, [1000]), 1: stream(N, [4100]), 2: stream(N, [2500])}, names)
    c = compare(a, b, Settings(ref_channel=0))
    td = {x.k: x for x in c.steps}
    assert td[2].swapped and round(td[2].td_b * RATE) == -1600 and not td[2].matched
    assert c.sequence["order_b"] == [0, 2, 1] and c.sequence["swapped"] == [[1, 2]]
    assert any("Td2 UC_HIGH → AMP_RESET (-3.4 ms, order swapped)" in r for r in c.outcome["reasons"])


def test_a_swap_inside_tolerance_is_a_note_not_a_difference():
    """Two events 1 µs apart that trade places: inside the limit, so said but not held against B."""
    a = capture({0: stream(N, [1000]), 1: stream(N, [2000]), 2: stream(N, [2001])})
    b = capture({0: stream(N, [1000]), 1: stream(N, [2001]), 2: stream(N, [2000])})
    c = compare(a, b, Settings(ref_channel=0))
    assert c.outcome["matched"] and c.steps[1].swapped and c.steps[1].matched
    assert any(n.startswith("Order in B differs within tolerance: CH2 before CH1") for n in c.notes)


def test_a_cursor_starts_the_sequence_and_a_lost_event_breaks_two_steps():
    a = board()
    b = board(drop=(3,))                                            # PLL_LOCK never toggles in B
    c = compare(a, b, Settings(ref_mode="cursor", cursor_s=950 / RATE), cursor_b_s=950 / RATE)
    assert c.steps[0].i is None and c.steps[0].name_i == "Cursor" and c.sequence["start"] == "Cursor"
    assert round(c.steps[0].td_a * RATE) == 50                      # cursor -> PWR_GOOD
    lost = [x for x in c.steps if x.td_b is None]
    assert [(x.name_i, x.name_j) for x in lost] == [("CLK_EN", "PLL_LOCK"), ("PLL_LOCK", "SPI_CS_N")]
    assert not c.outcome["matched"]


def test_equal_delays_keep_the_reference_first_then_channel_order():
    a = capture({3: stream(N, [1000]), 1: stream(N, [1000]), 2: stream(N, [1500]), 0: stream(N, [1500])})
    c = compare(a, a, Settings(ref_channel=3))
    assert c.sequence["order_a"] == [3, 1, 0, 2]
    assert [(x.i, x.j, round(x.td_a * RATE)) for x in c.steps] == [(3, 1, 0), (1, 0, 500), (0, 2, 0)]


def test_events_only_in_b_are_listed_apart():
    a = capture({0: stream(N, [1000]), 1: stream(N, [1200]), 7: stream(N, [])})
    b = capture({0: stream(N, [1000]), 1: stream(N, [1200]), 7: stream(N, [3000, 3003])})   # a glitch only in B
    c = compare(a, b, Settings(ref_channel=0))
    assert c.sequence["extra_b"] == [7] and all(7 not in (x.i, x.j) for x in c.steps)


def test_the_sequence_sheet_shows_the_order_and_how_it_changed(tmp_path):
    """RESET_N 800 µs late: it now comes after CLK_EN.  The sheet says ORDER CHANGED, names both, shows them side by side."""
    from openpyxl import load_workbook
    c = compare(board(), board({1: 800}), Settings(ref_channel=0))
    wb = load_workbook(excel.write_comparison(c, tmp_path / "s.xlsx", unit="µs"))
    ws = wb[C.excel.sheet_sequence]
    assert ws["A1"].value == "ORDER CHANGED · 2 of 4 steps match"
    assert ws["A3"].value == "Moved (red): RESET_N (place 2 in A, 3 in B), CLK_EN (place 3 in A, 2 in B)."
    rows = list(ws.iter_rows(values_only=True))
    top = next(k for k, r in enumerate(rows) if r[0] == "Place")
    ladder = [r[:9] for r in rows[top + 1:top + 6]]
    assert [(r[0], r[1], r[5], r[8]) for r in ladder] == [
        (1, "PWR_GOOD", "PWR_GOOD", "same place"),
        (2, "RESET_N", "CLK_EN", "CLK_EN moved: place 3 → 2"),
        (3, "CLK_EN", "RESET_N", "RESET_N moved: place 2 → 3"),
        (4, "PLL_LOCK", "PLL_LOCK", "same place"),
        (5, "SPI_CS_N", "SPI_CS_N", "same place")]
    assert ladder[1][2] == 200 and ladder[1][6] == 350 and ladder[2][6] == 1000          # Δt A / Δt B [µs]
    assert ladder[0][3] == 200 and ladder[0][7] == 350                                    # Td to the next, A / B
    steps = next(k for k, r in enumerate(rows) if r[0] == "Step")
    st = [r[:8] for r in rows[steps + 1:steps + 5]]
    assert [(r[0], r[1], r[6], r[7]) for r in st] == [
        ("Td1", "PWR_GOOD → RESET_N", "NO", "same"), ("Td2", "RESET_N → CLK_EN", "NO", "swapped"),
        ("Td3", "CLK_EN → PLL_LOCK", "yes", "same"), ("Td4", "PLL_LOCK → SPI_CS_N", "yes", "same")]
    # the two figures beside the tables: the ladder (order) and the timing (A vs B), as pictures
    assert len(ws._images) == 2 and not ws._charts
    from PIL import Image
    import io
    pics = [Image.open(io.BytesIO(im._data())) for im in ws._images]
    assert all(p.format == "PNG" and p.width > 1000 for p in pics)
    ladder = pics[0].convert("RGB")
    red = tuple(int(C.excel.chart_bad[k:k + 2], 16) for k in (0, 2, 4))
    reds = sum(1 for px in ladder.get_flattened_data() if px == red)
    assert reds > 2000                                            # the two crossing lines (and the "moved" words)


def test_same_order_says_so():
    from openpyxl import load_workbook
    import tempfile
    c = compare(board(), board({3: 80}), Settings(ref_channel=0))       # later, but still in the same order
    wb = load_workbook(excel.write_comparison(c, Path(tempfile.mkdtemp()) / "s.xlsx"))
    assert wb[C.excel.sheet_sequence]["A1"].value.startswith("Same order · 2 of 4 steps match")


@pytest.mark.parametrize("which", ["compare", "measure"])
def test_header_colour_is_only_on_header_rows(which, tmp_path):
    """The bug in the user's screenshot: a header's colour on a blank row, and charts taking the header for data."""
    from openpyxl import load_workbook
    if which == "compare":
        out = excel.write_comparison(compare(board(), board({1: 800}), Settings(ref_channel=0)), tmp_path / "c.xlsx")
    else:
        from app.measure import run
        out = excel.write([run(board(), Settings(ref_channel=0)), run(board({1: 800}), Settings(ref_channel=0))], tmp_path / "m.xlsx")
    wb = load_workbook(out)
    for ws in wb.worksheets:
        for row in ws.iter_rows():
            filled = [c for c in row if c.fill is not None and c.fill.fgColor is not None and c.fill.fgColor.rgb
                      and str(c.fill.fgColor.rgb).endswith(C.excel.header_fill)]
            for cell in filled:
                assert cell.value not in (None, ""), f"{ws.title}!{cell.coordinate}: header colour on an empty cell"


def test_one_capture_sequence_ties_and_cursor():
    from app.sequence import events, steps
    from app.measure import run
    a = capture({3: stream(N, [1000]), 1: stream(N, [1000]), 2: stream(N, [1500])}, {1: "B", 2: "C", 3: "REF"})
    ev = events(run(a, Settings(ref_channel=3)))
    assert [e.index for e in ev] == [3, 1, 2]                               # the reference first among equals
    st = steps(run(a, Settings(ref_mode="cursor", cursor_s=900 / RATE)))
    assert [(x.i, x.name_i, x.j, round(x.td * RATE)) for x in st] == [(None, "Cursor", 1, 100), (1, "B", 3, 0), (3, "REF", 2, 500)]





def test_figures_draw_names_and_never_boxes(monkeypatch):
    """The figures name every signal; without a font that has −, Δ, µ the text falls back to ASCII."""
    from app import figures
    from PIL import Image
    import io
    a = [figures.Item(0, "AC_DETECT", 0.0), figures.Item(1, "UC_HIGH", 1.2e-3), figures.Item(2, "AMP_RESET", 3.0e-3)]
    b = [figures.Item(0, "AC_DETECT", 0.0), figures.Item(2, "AMP_RESET", 1.0e-3), figures.Item(1, "UC_HIGH", 2.0e-3)]
    png = figures.sequence_ladder(a, b, {1, 2}, set(), set(), 1e-3, "ms", "Sequence")
    img = Image.open(io.BytesIO(png))
    assert img.format == "PNG" and img.height > 400
    assert figures.auto_time(1.07e-6) == "1.07 µs" and figures.auto_time(-9.25e-3, signed=True) == "-9.25 ms"
    assert figures.auto_time(0.0) == "0 ms" and figures.auto_time(None) == "—"
    monkeypatch.setattr(figures, "FONTS", ("no-such-font.ttf",))
    monkeypatch.setattr(figures, "_found", [])
    figures._font(12)                                              # finds none: Pillow's own font
    assert figures._found == [None] and figures._t("B − A · Δt 3 µs") == "B - A - dt 3 us"
    single = Image.open(io.BytesIO(figures.sequence_ladder(a, None, set(), set(), set(), 1e-3, "ms", "One capture")))
    monkeypatch.setattr(figures, "_found", [])                     # the next test finds the real font again
    assert single.width < img.width                                # cropped to what it shows
    dumb = figures.timing_dumbbell([("AC_DETECT", 0.0, 0.0, True), ("UC_HIGH", 1.2e-3, 2.0e-3, False),
                                    ("AMP_RESET", 3e-3, None, False), ("NEW", None, 1e-3, None)], 1e-3, "ms", "When")
    assert Image.open(io.BytesIO(dumb)).format == "PNG"


def _excel_would_refuse(path) -> list[str]:
    """What Excel treats as a damaged file, read from the package itself (Excel cannot be scripted here)."""
    import re
    import zipfile as zf
    problems = []
    with zf.ZipFile(path) as z:
        for name in z.namelist():
            if not (name.startswith("xl/worksheets/sheet") and name.endswith(".xml")):
                continue
            x = z.read(name).decode("utf-8")
            panes = re.findall(r"<pane\b[^>]*>", x)
            for sel in re.findall(r"<selection\b[^>]*>", x):
                m = re.search(r'pane="(\w+)"', sel)
                if m and not any(f'activePane="{m.group(1)}"' in pn or m.group(1) == "topLeft" for pn in panes):
                    problems.append(f"{name}: selection in pane {m.group(1)}, but no such pane")
            if re.search(r"<v>(-?inf|nan)</v>", x, re.I):
                problems.append(f"{name}: inf or nan as a number")
            if any(ord(c) < 32 and c not in "\t\n\r" for c in x):
                problems.append(f"{name}: a control character")
    return problems


@pytest.mark.parametrize("case", ["order", "same", "cursor", "measure", "batch"])
def test_every_workbook_is_one_excel_opens(case, tmp_path):
    """The user could not open the 0.10.0 report: a selection in a frozen pane that had been removed."""
    from app.measure import run
    if case == "order":
        out = excel.write_comparison(compare(board(), board({1: 800}), Settings(ref_channel=0)), tmp_path / "x.xlsx")
    elif case == "same":
        out = excel.write_comparison(compare(board(), board(), Settings(ref_channel=0)), tmp_path / "x.xlsx")
    elif case == "cursor":
        out = excel.write_comparison(compare(board(), board({3: 80}), Settings(ref_mode="cursor", cursor_s=900 / RATE),
                                             cursor_b_s=900 / RATE), tmp_path / "x.xlsx")
    elif case == "measure":
        out = excel.write([run(board(), Settings(ref_channel=0))], tmp_path / "x.xlsx")
    else:
        out = excel.write([run(board(), Settings(ref_channel=0)), run(board({1: 800}), Settings(ref_channel=0))], tmp_path / "x.xlsx")
    assert _excel_would_refuse(out) == []

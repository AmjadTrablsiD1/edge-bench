"""Baseline (A) against new (B): did the hardware signals change in a risky way?

Both captures get the *same* measurement settings.  Each is aligned on its own
reference edge, so "time" below means time after that capture's reference.
Over a common span after the reference (default: as long as the shorter
capture allows), every channel is described by a few numbers:

  dt           first edge after the reference (the measurement itself)
  edge         its direction
  level_at_ref the level when the reference fired
  first_pulse  width of the first pulse: first edge to the next edge
  edges        edges inside the span (activity)
  duty         fraction of the span spent high (compared only on channels
               with >= duty_min_edges edges: on a single transition it would
               just restate dt)
  min_pulse    shortest pulse inside the span (new glitches show up here)

and A is compared with B channel by channel, and every pair of channels
with each other:

  critical  an edge appeared or vanished, its direction flipped, the level at
            the reference differs, or the channel started / stopped toggling
  changed   a number moved beyond tolerance
  same      nothing beyond tolerance

Each capture has its own reference: by default B's follows A's (the same
channel -- by number or by name -- the same edge and occurrence), or B gets
its own (`reference_b`), when the event starts somewhere else in B.

Δt from the reference: channel X fired `dt` after the reference, in A and
in B; matched when they differ by no more than the delay limit.  The
reference channel itself has dt = 0, so with different references in A and
B it is compared like any other channel.

Between channels: for every two channels X, Y with an edge in both
captures, the delay from X to Y (dt_Y - dt_X) in A and in B, under the same
limit.  This does not depend on the reference at all: when only the
reference moved, every Δt from it differs but every pair still matches, and
the result says so.

MATCH: both references found, every channel same (or left out), every pair
matched.  Anything else is NOT MATCHED, with the reasons in that order.

A difference counts only if it exceeds "absolute or relative, whichever is
larger" -- separately for delays (default ±1 µs / ±5 %) and pulse widths
(±10 ns / ±10 %) -- and never less than `resolution_floor_samples` sample
periods, because each edge time is only good to ±1 sample.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, replace

from app.capture import Capture, Channel, pulse_stats
from app.constants import C
from app.edges import find_edge
from app.measure import ChannelResult, Result, Settings, measure_channel, run
from app.units import fmt_pct, fmt_time

K = C.compare


@dataclass
class Tolerance:
    time_abs_s: float = K.time_abs_s
    time_rel: float = K.time_rel
    pulse_abs_s: float = K.pulse_abs_s
    pulse_rel: float = K.pulse_rel
    count_abs: int = K.count_abs
    count_rel: float = K.count_rel
    duty_abs: float = K.duty_abs

    @classmethod
    def from_dict(cls, d: dict | None) -> "Tolerance":
        d = d or {}
        t = cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d and d[k] is not None})
        for k, v in asdict(t).items():
            if v < 0:
                raise ValueError(f"tolerance {k} cannot be negative")
        return t


@dataclass
class Metrics:
    status: str
    dt: float | None = None
    edge: str | None = None
    level_at_ref: int | None = None
    first_pulse: float | None = None
    edges: int | None = None
    duty: float | None = None
    min_pulse: float | None = None


@dataclass
class Reason:
    metric: str
    severity: str           # changed | critical
    text: str


@dataclass
class Row:
    index: int                  # channel number in A (in B when the channel is only in B)
    index_b: int | None         # channel number in B -- differs from index when matched by name
    name_a: str | None
    name_b: str | None
    verdict: str            # same | changed | critical | excluded | missing
    a: Metrics | None
    b: Metrics | None
    reasons: list[Reason] = field(default_factory=list)
    dt_delta: float | None = None
    dt_limit: float | None = None       # the most Δt may move and still match
    dt_matched: bool | None = None      # None: no edge in either capture, or not compared


@dataclass
class Pair:
    """Channel i to channel j: when j fired after i, in A and in B (row ids, as Row.index)."""
    i: int
    j: int
    name_i: str
    name_j: str
    delay_a: float              # dt_j - dt_i in A
    delay_b: float
    delta: float                # delay_b - delay_a
    limit: float
    matched: bool


@dataclass
class SeqStep:
    """Td<k> of the sequence (A's order): from event k to event k+1, in A and in B."""
    k: int
    i: int | None               # from: row id (None: the cursor, event 1)
    j: int                      # to: row id
    name_i: str
    name_j: str
    td_a: float
    td_b: float | None          # None: one of the two events has no edge after B's reference
    delta: float | None
    limit: float
    matched: bool
    swapped: bool = False       # B has them the other way round (td_b < 0)


REF_FIELDS = ("ref_mode", "ref_channel", "ref_edge", "occurrence", "search_from_s", "cursor_s")


@dataclass
class Comparison:
    file_a: str
    file_b: str
    reference_a: dict | None
    reference_b: dict | None
    span_s: float | None
    resolution_s: float | None
    tolerance: Tolerance
    settings: Settings
    match: str                  # number | name
    rows: list[Row]
    summary: dict
    notes: list[str]
    result_a: Result
    result_b: Result
    activity: bool = True       # False: edges / time high / shortest pulse were not looked at yet
    pairs: list[Pair] = field(default_factory=list)
    steps: list[SeqStep] = field(default_factory=list)
    sequence: dict = field(default_factory=dict)      # orders in A and B, swaps, events only in B -- see _sequence
    outcome: dict = field(default_factory=dict)       # the MATCH / NOT MATCHED verdict, see _outcome
    settings_b: Settings | None = None                # what B was measured with (its own reference)

    def as_dict(self) -> dict:
        d = asdict(self)
        d["verdict_labels"] = dict(K.verdicts)
        d["status_labels"] = dict(C.measure.statuses)
        return d


# ------------------------------------------------------------------ metrics

def span_activity(ch: Channel, t0: float, t1: float) -> tuple[int, float | None, float | None]:
    """(edges in [t0, t1], fraction of covered time high, shortest pulse).

    The pulses between the edges come from capture.pulse_stats: a .sal read
    directly and a large binary export answer from their per-block summaries,
    so a span of 10^9 edges costs about what a span of 10^4 does.
    """
    count, high, covered = 0, 0.0, 0.0
    shortest: float | None = None
    for seg in ch.segments:
        a, b = max(t0, seg.begin), min(t1, seg.end)
        if a >= b:
            continue
        i0 = int(seg.times.searchsorted(a, side="left"))
        i1 = int(seg.times.searchsorted(b, side="right"))
        count += i1 - i0
        covered += b - a
        if i1 == i0:                                          # no edge: one level throughout
            high += (b - a) if seg.level_after(i0 - 1) == 1 else 0.0
            continue
        if seg.level_after(i0 - 1) == 1:                      # before the first edge
            high += float(seg.times[i0]) - a
        if seg.level_after(i1 - 1) == 1:                      # after the last one
            high += b - float(seg.times[i1 - 1])
        pulses = getattr(seg.times, "pulses", None)
        odd, total, low = pulses(i0, i1) if pulses else pulse_stats(seg.times, i0, i1)
        high += odd if seg.level_after(i0) == 1 else total - odd
        if low is not None:
            shortest = low if shortest is None else min(shortest, low)
    return count, (high / covered if covered > 0 else None), shortest


def metrics_for(ch: Channel, r: ChannelResult, t_ref: float, span: float | None, glitch_s: float) -> Metrics:
    m = Metrics(status=r.status, dt=r.dt, edge=r.edge, level_at_ref=r.level_at_ref)
    if r.status in ("ok", "reference") and r.time is not None:
        nxt = find_edge(ch, r.time, "any", glitch_s, inclusive=False)
        m.first_pulse = nxt.time - r.time if nxt else None
    if span is not None and span > 0:
        m.edges, m.duty, m.min_pulse = span_activity(ch, t_ref, t_ref + span)
    return m


# --------------------------------------------------------------- comparison

def _floor(res: float | None) -> float:
    return (res or 0.0) * K.resolution_floor_samples


def _time_limit(a: float, tol: Tolerance, res: float | None) -> float:
    """Allowed delay difference: ±abs or ±rel, whichever is larger."""
    return max(tol.time_abs_s, tol.time_rel * abs(a), _floor(res))


def _within(d: float, limit: float, res: float | None) -> bool:
    """|d| <= limit, allowing for float rounding.

    Every edge is on a whole sample, so a real difference is a whole number
    of samples; but late in a long capture an edge time is ~1e12 samples and
    subtracting two of them leaves ~1e-4 samples of float error.  Without the
    slack a 2-sample move there came out as 2.00002 samples and was flagged
    against the 2-sample floor in about half of all cases.
    """
    return abs(d) <= limit + K.match_slack_samples * (res or K.unknown_resolution_s)


def _pulse_limit(a: float, tol: Tolerance, res: float | None) -> float:
    """Allowed pulse-width difference -- its own limits, ns-scale."""
    return max(tol.pulse_abs_s, tol.pulse_rel * abs(a), _floor(res))


def _compare_row(row: Row, tol: Tolerance, res: float | None) -> None:
    a, b = row.a, row.b
    reasons = row.reasons
    found_a, found_b = a.status in ("ok", "reference"), b.status in ("ok", "reference")

    def crit(metric: str, text: str) -> None:
        reasons.append(Reason(metric, "critical", text))

    def chg(metric: str, text: str) -> None:
        reasons.append(Reason(metric, "changed", text))

    if a.level_at_ref is not None and b.level_at_ref is not None and a.level_at_ref != b.level_at_ref:
        crit("level_at_ref", f"Level when the reference fired changed: {a.level_at_ref} → {b.level_at_ref}")
    if found_a != found_b:
        row.dt_matched = False
    if found_a and not found_b:
        crit("dt", f"Edge disappeared: {a.edge} at {fmt_time(a.dt, res, True)} in A, "
                   f"{C.measure.statuses[b.status].lower()} in B")
    elif found_b and not found_a:
        crit("dt", f"New edge: {b.edge} at {fmt_time(b.dt, res, True)} in B, "
                   f"{C.measure.statuses[a.status].lower()} in A")
    elif found_a and found_b:
        if a.edge != b.edge:
            crit("edge", f"Edge direction flipped: {a.edge} → {b.edge}")
        d = b.dt - a.dt
        row.dt_delta = d
        row.dt_limit = _time_limit(a.dt, tol, res)
        row.dt_matched = _within(d, row.dt_limit, res) and a.edge == b.edge
        if not _within(d, row.dt_limit, res):
            rel = f" ({fmt_pct(d / a.dt, True)})" if a.dt else ""
            chg("dt", f"Δt moved {fmt_time(d, res, True)}{rel}: {fmt_time(a.dt, res)} → {fmt_time(b.dt, res)}")
        if a.first_pulse is not None and b.first_pulse is not None:
            dp = b.first_pulse - a.first_pulse
            if not _within(dp, _pulse_limit(a.first_pulse, tol, res), res):
                chg("first_pulse", f"First pulse width {fmt_time(a.first_pulse, res)} → {fmt_time(b.first_pulse, res)}")

    if a.edges is not None and b.edges is not None:
        if (a.edges == 0) != (b.edges == 0):
            crit("edges", f"Activity {'started' if a.edges == 0 else 'stopped'}: "
                          f"{a.edges} → {b.edges} edges in the span")
        elif abs(b.edges - a.edges) > max(tol.count_abs, tol.count_rel * a.edges):
            chg("edges", f"Edge count {a.edges} → {b.edges} in the span")
    # Time high only means something on a channel that toggles: with one or two
    # edges it just restates the edge times, and would flag a delay twice.
    toggles = max(a.edges or 0, b.edges or 0) >= K.duty_min_edges
    if toggles and a.duty is not None and b.duty is not None and abs(b.duty - a.duty) > tol.duty_abs:
        chg("duty", f"Time high {fmt_pct(a.duty)} → {fmt_pct(b.duty)} of the span")
    if a.min_pulse is not None and b.min_pulse is not None:
        if a.min_pulse - b.min_pulse > _pulse_limit(a.min_pulse, tol, res) + K.match_slack_samples * (res or K.unknown_resolution_s):
            chg("min_pulse", f"Shorter pulses than baseline: shortest {fmt_time(a.min_pulse, res)} → "
                             f"{fmt_time(b.min_pulse, res)}")
    elif a.min_pulse is None and b.min_pulse is not None and a.edges == 1:
        chg("min_pulse", f"Pulses where A had none: shortest {fmt_time(b.min_pulse, res)}")

    row.verdict = ("critical" if any(r.severity == "critical" for r in reasons)
                   else "changed" if reasons else "same")


def _norm(name: str) -> str:
    return " ".join(name.split()).casefold()


def pair_channels(cap_a: Capture, cap_b: Capture, match: str) -> tuple[list[tuple[int | None, int | None]], list[str]]:
    """[(index in A, index in B)], A order first, then channels only in B.

    number: D3 with D3.
    name:   same name, ignoring case and extra spaces.  A name used twice in one
            capture is paired in channel order (first with first), with a note.
    """
    notes: list[str] = []
    a_idx = [c.index for c in cap_a.channels]
    b_idx = [c.index for c in cap_b.channels]
    if match == "number":
        pairs = [(i, i if i in b_idx else None) for i in a_idx] + [(None, i) for i in b_idx if i not in a_idx]
        renamed = [f"D{i}: {cap_a.channel(i).name} / {cap_b.channel(i).name}"
                   for i in a_idx if i in b_idx and _norm(cap_a.channel(i).name) != _norm(cap_b.channel(i).name)]
        if renamed:
            notes.append("Channels are matched by number; these have different names "
                         "(try matching by name): " + "; ".join(renamed))
        return pairs, notes
    if match != "name":
        raise ValueError(f"channel matching must be one of {K.match_modes}, not {match!r}")
    groups_b: dict[str, list[int]] = {}
    for c in cap_b.channels:
        groups_b.setdefault(_norm(c.name), []).append(c.index)
    seen_a: dict[str, int] = {}
    dupes = set()
    pairs: list[tuple[int | None, int | None]] = []
    used_b: set[int] = set()
    for c in cap_a.channels:
        key = _norm(c.name)
        k = seen_a.get(key, 0)
        seen_a[key] = k + 1
        cands = groups_b.get(key, [])
        if k > 0 or len(cands) > 1:
            dupes.add(c.name)
        if k < len(cands):
            pairs.append((c.index, cands[k]))
            used_b.add(cands[k])
        else:
            pairs.append((c.index, None))
    pairs += [(None, c.index) for c in cap_b.channels if c.index not in used_b]
    if dupes:
        notes.append("Names used more than once were paired in channel order: " + ", ".join(sorted(dupes)))
    moved = [f"{cap_a.channel(a).name} D{a}→D{b}" for a, b in pairs if a is not None and b is not None and a != b]
    if moved:
        notes.append("Matched by name; on a different channel in B: " + "; ".join(moved))
    return pairs, notes


def _settings_for_b(s: Settings, pairs: list[tuple[int | None, int | None]],
                    cursor_b_s: float | None = None, reference_b: dict | None = None) -> tuple[Settings, str | None]:
    """A's settings, with channel numbers translated to B's (reference, exclusions) and B's own cursor.

    `reference_b`: B's own reference (REF_FIELDS, channel numbers as in B);
    everything else -- edge to find, window, glitch filter -- stays A's.
    """
    a_to_b = {a: b for a, b in pairs if a is not None}
    sb = replace(s, excluded=[a_to_b[i] for i in s.excluded if a_to_b.get(i) is not None])
    if reference_b is not None:
        unknown = set(reference_b) - set(REF_FIELDS)
        if unknown:
            raise ValueError(f"B's reference has no setting {sorted(unknown)[0]!r}")
        # all of B's reference is B's: what it leaves out is the default, never A's value
        plain = Settings()
        sb = replace(sb, **{k: reference_b.get(k, getattr(plain, k)) for k in REF_FIELDS})
        if sb.ref_mode != "manual":
            sb = replace(sb, ref_channel=None)
        if sb.ref_mode != "cursor":
            sb = replace(sb, cursor_s=None)
        sb.validate()
        return sb, None
    if s.ref_mode == "cursor" and cursor_b_s is not None:
        sb = replace(sb, cursor_s=cursor_b_s)
    if s.ref_mode != "manual" or s.ref_channel is None:
        return sb, None
    b_ref = a_to_b.get(int(s.ref_channel))
    if b_ref is None:
        return sb, "missing"
    return replace(sb, ref_channel=b_ref), None


def _pairs(rows: list[Row], tol: Tolerance, res: float | None) -> list[Pair]:
    """Every two channels with an edge in both captures: the delay between them, A against B."""
    found = [r for r in rows if r.a is not None and r.b is not None and r.a.dt is not None and r.b.dt is not None
             and r.a.status in ("ok", "reference") and r.b.status in ("ok", "reference")]
    out = []
    for k, x in enumerate(found):
        for y in found[k + 1:]:
            da, db = y.a.dt - x.a.dt, y.b.dt - x.b.dt
            limit = _time_limit(da, tol, res)
            out.append(Pair(i=x.index, j=y.index, name_i=x.name_a or x.name_b or "", name_j=y.name_a or y.name_b or "",
                            delay_a=da, delay_b=db, delta=db - da, limit=limit, matched=_within(db - da, limit, res)))
    return out


def _sequence(rows: list[Row], ra: Result, rb: Result, tol: Tolerance, res: float | None) -> tuple[list[SeqStep], dict]:
    """The sequence in A's order (app/sequence.py), each step against the same step in B.

    Events are rows with an edge after the reference in A, sorted by A's Δt
    (equal Δt: the reference row first, then channel order).  A cursor
    reference starts the chain as a point in time.  Td_k in B is the time
    between the same two channels in B; when B has them the other way round
    it is negative and the step is marked swapped.
    """
    ref = ra.reference
    if ref is None:
        return [], {"order_a": [], "order_b": [], "start": None, "extra_b": [], "swapped": []}
    found_a = sorted((r for r in rows if r.a is not None and r.a.status in ("ok", "reference") and r.a.dt is not None),
                     key=lambda r: (r.a.dt, r.a.status != "reference", r.index))
    found_b = sorted((r for r in rows if r.b is not None and r.b.status in ("ok", "reference") and r.b.dt is not None),
                     key=lambda r: (r.b.dt, r.b.status != "reference", r.index))
    chain: list[Row | None] = ([None] if ref.channel is None else []) + found_a      # None: the cursor at 0
    name = lambda r: ref.name if r is None else (r.name_a or r.name_b or "")        # noqa: E731
    out = []
    for k, (x, y) in enumerate(zip(chain, chain[1:]), 1):
        td_a = y.a.dt - (0.0 if x is None else x.a.dt)
        ok_b = y.b is not None and y.b.status in ("ok", "reference") and y.b.dt is not None and (
            x is None or (x.b is not None and x.b.status in ("ok", "reference") and x.b.dt is not None))
        td_b = (y.b.dt - (0.0 if x is None else x.b.dt)) if ok_b and rb.reference is not None else None
        limit = _time_limit(td_a, tol, res)
        delta = None if td_b is None else td_b - td_a
        out.append(SeqStep(k=k, i=None if x is None else x.index, j=y.index, name_i=name(x), name_j=name(y),
                           td_a=td_a, td_b=td_b, delta=delta, limit=limit,
                           matched=delta is not None and _within(delta, limit, res),
                           swapped=td_b is not None and td_b < 0 and td_a >= 0 and not _within(td_b, 0.0, res)))
    in_a = {r.index for r in found_a}
    return out, {"start": ref.name if ref.channel is None else None,
                 "order_a": [r.index for r in found_a],
                 "order_b": [r.index for r in found_b],
                 "extra_b": [r.index for r in found_b if r.index not in in_a],
                 "swapped": [[st.i, st.j] for st in out if st.swapped]}


def _outcome(rows: list[Row], pairs: list[Pair], ra: Result, rb: Result, res: float | None,
             seq: list[SeqStep] | None = None) -> dict:
    """MATCH or NOT MATCHED, how many channels and pairs matched, and why -- most important first."""
    def names(rs):
        shown = [f"D{r.index} {r.name_a or r.name_b}" for r in rs[:K.outcome_names]]
        return ", ".join(shown) + (f" and {len(rs) - K.outcome_names} more" if len(rs) > K.outcome_names else "")

    compared = [r for r in rows if r.dt_matched is not None]
    dt_bad = [r for r in compared if not r.dt_matched]
    moved = [r for r in dt_bad if r.dt_delta is not None]          # an edge in both, at another Δt (or flipped)
    only_a = [r for r in dt_bad if r.dt_delta is None and r.a.status in ("ok", "reference")]
    only_b = [r for r in dt_bad if r.dt_delta is None and r.b.status in ("ok", "reference")]
    pair_bad = [p for p in pairs if not p.matched]
    missing = [r for r in rows if r.verdict == "missing"]
    other = [r for r in rows if r.verdict in ("changed", "critical") and r not in dt_bad]
    reasons: list[str] = []
    refs = [n for n, r in (("A", ra), ("B", rb)) if r.reference is None]
    if refs:
        reasons.append(f"No reference in {' and '.join(refs)}: nothing could be lined up.")
    if moved:
        reasons.append(f"Δt from the reference differs on {len(moved)} of {len(compared)} channels: {names(moved)}.")
    if only_a:
        reasons.append(f"An edge after the reference in A but not in B: {names(only_a)}.")
    if only_b:
        reasons.append(f"An edge after the reference in B but not in A: {names(only_b)}.")
    seq = seq or []
    seq_bad = [st for st in seq if not st.matched]
    if seq_bad:
        def step_text(st):
            what = "not in B" if st.delta is None else f"{fmt_time(st.delta, res, True)}"
            return f"Td{st.k} {st.name_i} → {st.name_j} ({what}{', order swapped' if st.swapped else ''})"
        shown = ", ".join(step_text(st) for st in seq_bad[:K.outcome_names])
        more = f" and {len(seq_bad) - K.outcome_names} more" if len(seq_bad) > K.outcome_names else ""
        reasons.append(f"Sequence: {len(seq_bad)} of {len(seq)} steps differ: {shown}{more}.")
    if pair_bad:
        reasons.append(f"Between channels, {len(pair_bad)} of {len(pairs)} pairs differ.")
    if missing:
        reasons.append(f"Not in both captures: {names(missing)}.")
    if other:
        reasons.append(f"Other checks (pulses, activity, level) differ on {names(other)}.")
    # Did only the reference move?  Every other channel then moved alike relative to it, and the
    # pairs among them all match; the only pairs that differ are with the reference channel (when
    # the reference is a channel at all -- a cursor or another channel in B is not in any pair).
    ref_ids = {r.index for r in rows if r.a is not None and r.b is not None
               and "reference" in (r.a.status, r.b.status)}
    others = [r for r in moved if r.index not in ref_ids]
    shifted = None
    if (others and pairs and all(r.a.edge == r.b.edge for r in others)
            and all(p.i in ref_ids or p.j in ref_ids for p in pair_bad)
            and any(p.i not in ref_ids and p.j not in ref_ids for p in pairs)):
        shifted = sorted(r.dt_delta for r in others)[len(others) // 2]
        reasons.append(f"The other channels moved together by about {fmt_time(shifted, res, True)} relative to "
                       "the reference, and still line up with each other: the reference itself moved.")
    matched = not reasons
    return {"matched": matched,
            "channels": {"matched": len(compared) - len(dt_bad), "compared": len(compared)},
            "pairs": {"matched": len(pairs) - len(pair_bad), "compared": len(pairs)},
            "other": len(other), "missing": len(missing), "reference_shift": shifted,
            "steps": {"matched": len(seq) - len(seq_bad), "compared": len(seq)},
            "headline": "MATCH" if matched else "NOT MATCHED", "reasons": reasons}


def compare(cap_a: Capture, cap_b: Capture, s: Settings, tol: Tolerance | None = None,
            span_s: float | None = None, match: str = K.default_match, activity: bool = True,
            cursor_b_s: float | None = None, reference_b: dict | None = None) -> Comparison:
    """`activity=False` compares the measured edges only -- instant on any capture.
    The UI shows that first when the full answer takes a while (the first
    comparison of a very large binary export reads it through once).

    Cursor reference: A is measured from `s.cursor_s`, B from `cursor_b_s`
    (each capture has its own timeline); without one, B uses A's time.

    `reference_b`: B's own reference (any of REF_FIELDS; channel numbers as in
    B).  Without it B's reference follows A's.
    """
    tol = tol or Tolerance()
    pairs, notes = pair_channels(cap_a, cap_b, match)
    sb, ref_problem = _settings_for_b(s, pairs, cursor_b_s, reference_b)
    if reference_b is None and s.ref_mode == "cursor" and cursor_b_s is None:
        notes.append(f"Capture B has no cursor of its own; A's cursor time ({fmt_time(s.cursor_s)}) is used in B too.")
    ra = run(cap_a, s)
    if ref_problem:
        # B has no channel matching A's reference: B gets a result with no reference.
        rb = Result(file=str(cap_b.path), reference=None, resolution_s=cap_b.resolution_s, settings=sb,
                    channels=[ChannelResult(index=c.index, name=c.name, status="no_edge", edges_total=c.edge_count)
                              for c in cap_b.channels], notes=list(cap_b.notes))
        notes.append(f"Capture B has no channel named like A's reference "
                     f"({cap_a.channel(int(s.ref_channel)).name}) — only levels can be compared.")
    else:
        rb = run(cap_b, sb)
    res_values = [r for r in (cap_a.resolution_s, cap_b.resolution_s) if r]
    res = max(res_values) if res_values else None
    if cap_a.sample_rate and cap_b.sample_rate and cap_a.sample_rate != cap_b.sample_rate:
        notes.append(f"Sample rates differ ({cap_a.sample_rate:.4g} vs {cap_b.sample_rate:.4g} S/s): "
                     f"times compared to the coarser ±{fmt_time(res)}.")
    if reference_b is None and s.ref_mode == "auto" and ra.reference and rb.reference:
        pair_of_ref = dict((a, b) for a, b in pairs if a is not None).get(ra.reference.channel)
        if pair_of_ref != rb.reference.channel:
            notes.append(f"First channel to change differs: {ra.reference.name} in A, "
                         f"{rb.reference.name} in B — each capture is aligned on its own.")

    span = None
    if ra.reference and rb.reference:
        room = min(cap_a.end - ra.reference.time, cap_b.end - rb.reference.time)
        span = room if span_s is None else min(span_s, room)
        if span_s is not None and span_s > room:
            notes.append(f"Span shortened to {fmt_time(room, res)}: the shorter capture ends there.")
    elif not ref_problem:
        missing = [n for n, r in (("A", ra), ("B", rb)) if r.reference is None]
        notes.append(f"No reference edge in capture {' and '.join(missing)} — only levels can be compared. "
                     "Check the reference settings.")

    by_a = {c.index: c for c in ra.channels}
    by_b = {c.index: c for c in rb.channels}
    t_ref_a = ra.reference.time if ra.reference else cap_a.begin
    t_ref_b = rb.reference.time if rb.reference else cap_b.begin
    rows: list[Row] = []
    for ia, ib in pairs:
        ca = by_a.get(ia) if ia is not None else None
        cb = by_b.get(ib) if ib is not None else None
        row = Row(index=ia if ia is not None else ib, index_b=ib,
                  name_a=ca.name if ca else None, name_b=cb.name if cb else None,
                  verdict="missing", a=None, b=None)
        rows.append(row)
        if ca is None or cb is None:
            what = "name" if match == "name" else "channel number"
            row.reasons.append(Reason("channel", "changed",
                                      f"No channel with this {what} in {'B' if cb is None else 'A'}"))
            continue
        is_ref = (ra.reference and ra.reference.channel == ia) or (rb.reference and rb.reference.channel == ib)
        if ia in s.excluded and not is_ref:
            row.verdict = "excluded"
            continue
        # kept because it is the reference on one side: measure it on the other side too
        if ca.status == "excluded":
            ca = measure_channel(cap_a.channel(ia), ra.reference, s)
        if cb.status == "excluded":
            cb = measure_channel(cap_b.channel(ib), rb.reference, sb)
        row.a = metrics_for(cap_a.channel(ia), ca, t_ref_a, span if activity else None, s.glitch_s)
        row.b = metrics_for(cap_b.channel(ib), cb, t_ref_b, span if activity else None, s.glitch_s)
        _compare_row(row, tol, res)

    summary = {v: sum(1 for r in rows if r.verdict == v) for v in K.verdicts}
    links = _pairs(rows, tol, res)
    seq, seq_info = _sequence(rows, ra, rb, tol, res)
    swaps = [st for st in seq if st.swapped and st.matched]
    if swaps:                                     # the other way round, but within tolerance: worth saying
        notes.append("Order in B differs within tolerance: " + "; ".join(f"{st.name_j} before {st.name_i}" for st in swaps) + ".")
    return Comparison(
        file_a=str(cap_a.path), file_b=str(cap_b.path),
        reference_a=asdict(ra.reference) if ra.reference else None,
        reference_b=asdict(rb.reference) if rb.reference and not ref_problem else None,
        span_s=span, resolution_s=res, tolerance=tol, settings=s, match=match, rows=rows,
        summary=summary, notes=notes + ra.notes + [n for n in rb.notes if n not in ra.notes],
        result_a=ra, result_b=rb, activity=activity, pairs=links, steps=seq, sequence=seq_info,
        outcome=_outcome(rows, links, ra, rb, res, seq), settings_b=sb)

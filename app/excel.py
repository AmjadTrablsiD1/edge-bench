"""The Excel workbook: results only, never raw edges.

Sheets
  Results       one row per channel per capture, the reference row highlighted
  Batch matrix  (two or more captures) captures × channels, Δt in each cell
  Settings      every setting, the reference per capture, resolution, app version

Δt is written as a number in the chosen unit (µs by default), with the unit in
the header, so Excel can sort, filter and chart it straight away.
"""
from __future__ import annotations

import datetime as _dt
import math
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.marker import DataPoint
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from app.constants import C
from app.measure import Result
from app.sequence import steps as sequence_steps

X = C.excel
_HEAD_FILL = PatternFill("solid", fgColor=X.header_fill)
_HEAD_FONT = Font(bold=True, color=X.header_font)
_REF_FILL = PatternFill("solid", fgColor=X.ref_fill)
_MISS_FILL = PatternFill("solid", fgColor=X.miss_fill)


def unit_scale(unit: str) -> float:
    for u in C.units.time:
        if u["label"] == unit:
            return u["scale"]
    raise ValueError(f"unknown time unit {unit!r}")


def _header(ws, cols: list[str], widths: list[int] | None = None, row: int = 1) -> None:
    """The header row (row `row`; anything above it stays visible too)."""
    ws.append(cols)
    for i, _ in enumerate(cols, 1):
        cell = ws.cell(row=row, column=i)
        cell.fill, cell.font = _HEAD_FILL, _HEAD_FONT
        cell.alignment = Alignment(vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(i)].width = (widths or [])[i - 1] if widths else X.col_width
    ws.freeze_panes = f"A{row + 1}"


def _num(v: float | None, scale: float, resolution: float | None = None) -> float | None:
    """v in the chosen unit, rounded to what one sample period resolves
    (1 ns when the rate is unknown -- Logic 2's CSV precision).  Without this
    Excel shows binary-float noise such as 2188.3999999999 µs."""
    if v is None:
        return None
    res = resolution if resolution and resolution > 0 else 1e-9
    digits = max(0, min(12, math.ceil(math.log10(scale / res) - 1e-9)))
    return round(v / scale, digits)


def _results_sheet(ws, title: str, results: list[Result], unit: str) -> None:
    """One row per channel per capture; reference highlighted, misses marked."""
    sc = unit_scale(unit)
    labels = dict(C.measure.statuses)
    ws.title = title
    cols = ["Capture", "Channel", "Name", "Status", "Edge", f"Δt [{unit}]",
            "Edge time in capture [s]", f"Bounce before settling [{unit}]",
            f"Next edge (outside window) [{unit}]", "Level at reference", "Edges in capture"]
    w = [X.name_col_width, 9, X.name_col_width, 24, 10, X.col_width, 22, 18, 20, 12, 14]
    _header(ws, cols, w)
    for res in results:
        cap_name = Path(res.file).name
        for r in res.channels:
            rs = res.resolution_s
            ws.append([cap_name, r.index, r.name, labels.get(r.status, r.status), r.edge,
                       _num(r.dt, sc, rs), _num(r.time, 1.0, rs), _num(r.bounce, sc, rs),
                       _num(r.next_dt, sc, rs),
                       r.level_at_ref, r.edges_total])
            row = ws.max_row
            fill = _REF_FILL if r.status == "reference" else (
                _MISS_FILL if r.status in ("no_edge", "out_of_window", "no_data") else None)
            if fill:
                for c in range(1, len(cols) + 1):
                    ws.cell(row=row, column=c).fill = fill
            for c in (6, 8, 9):
                ws.cell(row=row, column=c).number_format = "0.0########"
            ws.cell(row=row, column=7).number_format = "0.000000000"
    ws.auto_filter.ref = ws.dimensions


def write(results: list[Result], out: Path, unit: str = C.units.default_export_unit) -> Path:
    if not results:
        raise ValueError("nothing to export: no measured captures")
    sc = unit_scale(unit)
    wb = Workbook()

    _results_sheet(wb.active, X.sheet_results, results, unit)
    _sequence_sheet_measure(wb, results, unit)

    # ---- Batch matrix ------------------------------------------------------
    if len(results) > 1:
        wm = wb.create_sheet(X.sheet_matrix)
        chans: dict[int, str] = {}
        for res in results:
            for r in res.channels:
                chans.setdefault(r.index, r.name)
        order = sorted(chans)
        _header(wm, ["Capture", "Reference"] + [f"{chans[i]} [{unit}]" for i in order],
                [X.name_col_width, X.name_col_width] + [X.col_width] * len(order))
        for res in results:
            by = {r.index: r for r in res.channels}
            ref = res.reference
            row = [Path(res.file).name, (f"{ref.name} {ref.edge}" if ref.channel is not None
                                         else f"{ref.name} at {ref.time:.9f} s") if ref else "none"]
            for i in order:
                r = by.get(i)
                row.append(_num(r.dt, sc, res.resolution_s) if r and r.status in ("ok", "reference") else None)
            wm.append(row)
            for c in range(3, len(row) + 1):
                cell = wm.cell(row=wm.max_row, column=c)
                cell.number_format = "0.0########"
                if cell.value is None:
                    cell.fill = _MISS_FILL

    # ---- Settings ----------------------------------------------------------
    st = wb.create_sheet(X.sheet_settings)
    _header(st, ["Setting", "Value"], [34, 60])
    s = results[0].settings
    rows = [
        ("Exported by", f"{C.app.name} {C.app.version}"),
        ("Exported at", _dt.datetime.now().isoformat(timespec="seconds")),
        ("Reference mode", {"auto": "first channel that changes", "cursor": "cursor (a time placed on the waveform)"}
         .get(s.ref_mode, "manual")),
        ("Reference channel", {"auto": "auto", "cursor": "none — each capture's cursor, below"}.get(s.ref_mode, s.ref_channel)),
        ("Reference edge", "—" if s.ref_mode == "cursor" else s.ref_edge),
        ("Reference occurrence", s.occurrence if s.ref_mode == "manual" else "—" if s.ref_mode == "cursor" else "first"),
        ("Search from [s]", "—" if s.ref_mode == "cursor" else "capture start" if s.search_from_s is None else s.search_from_s),
        ("Target edge", s.target_edge),
        ("Rule", "first edge at or after the reference (same sample counts, Δt = 0)"),
        (f"Window [{unit}]", "none" if s.window_s is None else _num(s.window_s, sc)),
        (f"Glitch filter [{unit}]", "off" if not s.glitch_s else _num(s.glitch_s, sc)),
        ("Excluded channels", ", ".join(map(str, s.excluded)) or "none"),
        ("Time unit", unit),
    ]
    for r in rows:
        st.append(list(r))
    st.append([])
    st.append(["Capture", "Reference · time in capture [s] · resolution ±[" + unit + "]"])
    for res in results:
        ref = res.reference
        st.append([Path(res.file).name,
                   (f"{ref.describe()} at {ref.time:.9f} s" if ref else "no reference edge")
                   + (f" · ±{res.resolution_s / sc:.6g}" if res.resolution_s else " · resolution unknown")])
        for n in res.notes:
            st.append(["", n])

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out


# ---------------------------------------------------------------- sequence

def _fill(chart_series, hex_color: str) -> None:
    chart_series.graphicalProperties.solidFill = hex_color
    chart_series.graphicalProperties.line.solidFill = hex_color


def _bar_chart(title: str, y_title: str, horizontal: bool) -> BarChart:
    ch = BarChart()
    ch.type = "bar" if horizontal else "col"
    ch.grouping = "clustered"
    ch.title = title
    ch.y_axis.title = y_title
    ch.y_axis.majorGridlines = None
    ch.legend.position = "b"
    ch.gapWidth = 60
    ch.overlap = -10
    if horizontal:                         # Td1 at the top, as in the table
        ch.x_axis.scaling.orientation = "maxMin"
    ch.x_axis.delete = False
    ch.y_axis.delete = False
    return ch


def _sequence_sheet_measure(wb, results: list[Result], unit: str) -> None:
    """Per capture: the events in the order they happened, and Td from each to the next (+ a chart)."""
    sc = unit_scale(unit)
    ws = wb.create_sheet(X.sheet_sequence)
    _header(ws, ["Capture", "Step", "From", "To", f"Td [{unit}]", f"Δt of 'To' from the reference [{unit}]"],
            [X.name_col_width, 8, 22, 22, X.col_width, 18])
    charts = 0
    for res in results:
        st = sequence_steps(res)
        first = ws.max_row + 1
        by = {c.index: c for c in res.channels}
        for x in st:
            ws.append([Path(res.file).name, f"Td{x.k}", f"D{x.i} {x.name_i}" if x.i is not None else x.name_i,
                       f"D{x.j} {x.name_j}", _num(x.td, sc, res.resolution_s), _num(by[x.j].dt, sc, res.resolution_s)])
            for c in (5, 6):
                ws.cell(row=ws.max_row, column=c).number_format = "0.0########"
        if st and charts < X.chart_max_captures:
            ch = _bar_chart(f"Td per step · {Path(res.file).name}", f"Td [{unit}]", horizontal=True)
            ch.add_data(Reference(ws, min_col=5, min_row=first, max_row=ws.max_row), titles_from_data=False)
            ch.set_categories(Reference(ws, min_col=2, min_row=first, max_row=ws.max_row))
            _fill(ch.series[0], X.chart_a)
            ch.legend = None                                   # one series: the title says what it is
            ch.height, ch.width = max(6, 1.0 + 0.6 * len(st)), 16
            ws.add_chart(ch, f"H{2 + charts * (int(ch.height * 2) + 2)}")
            charts += 1
        ws.append([])
    if ws.max_row > 1:
        ws.auto_filter.ref = f"A1:F{ws.max_row}"


def _sequence_sheet_compare(wb, cmp, unit: str) -> None:
    """The steps in A's order, A against B, and two charts: Td per step, and B − A against the tolerance."""
    sc, res = unit_scale(unit), cmp.resolution_s
    ws = wb.create_sheet(X.sheet_sequence, 1)
    o = cmp.outcome
    steps_ok = o.get("steps", {"matched": 0, "compared": 0})
    ws.append([f"Sequence: {steps_ok['matched']} of {steps_ok['compared']} steps match",
               "Events sorted by their time after the reference in A; Td<k> is the time from event k to event k+1."])
    ws.cell(row=1, column=1).font = Font(bold=True, size=13)
    ws.cell(row=1, column=1).fill = PatternFill("solid", fgColor=X.match_fill if steps_ok["matched"] == steps_ok["compared"]
                                                else X.miss_fill)
    name = {r.index: (r.name_a or r.name_b) for r in cmp.rows}
    order_b = " → ".join(f"{name.get(i, i)}" for i in cmp.sequence.get("order_b", []))
    order_a = " → ".join(f"{name.get(i, i)}" for i in cmp.sequence.get("order_a", []))
    ws.append(["Order in A", order_a])
    ws.append(["Order in B", order_b + ("   (differs)" if cmp.sequence.get("swapped") else "")])
    extra = cmp.sequence.get("extra_b", [])
    if extra:
        ws.append(["Only in B", ", ".join(f"D{i} {name.get(i, i)}" for i in extra)])
    ws.append([])
    top = ws.max_row + 1
    cols = ["Step", "From", "To", f"Td A [{unit}]", f"Td B [{unit}]", f"B − A [{unit}]", f"Allowed ± [{unit}]",
            "B − A, % of allowed", "Matched", "Order", "chart: % (clipped)", "chart: +allowed", "chart: −allowed"]
    _header(ws, cols, [8, 22, 22] + [X.col_width] * 4 + [12, 9, 10, 10, 10, 10], row=top)
    clip = X.chart_clip_pct
    for x in cmp.steps:
        pct = None if x.delta is None else (100.0 * x.delta / x.limit if x.limit else (0.0 if x.delta == 0 else math.inf))
        ws.append([f"Td{x.k}", f"D{x.i} {x.name_i}" if x.i is not None else x.name_i, f"D{x.j} {x.name_j}",
                   _num(x.td_a, sc, res), _num(x.td_b, sc, res), _num(x.delta, sc, res), _num(x.limit, sc, res),
                   None if pct is None or not math.isfinite(pct) else round(pct, 1),
                   "yes" if x.matched else "NO", "swapped" if x.swapped else ("not in B" if x.td_b is None else "same"),
                   None if pct is None else max(-clip, min(clip, pct)), 100, -100])
        row = ws.max_row
        for c in range(4, 8):
            ws.cell(row=row, column=c).number_format = "0.0########"
        if not x.matched:
            for c in (1, 2, 3, 9, 10):
                ws.cell(row=row, column=c).fill = _MISS_FILL
    last = ws.max_row
    for c in range(11, 14):                                   # chart helpers: visible, but grey
        ws.cell(row=top, column=c).font = Font(bold=True, color="FFFFFF")
        for r in range(top + 1, last + 1):
            ws.cell(row=r, column=c).font = Font(color="8A9AA8")
    if not cmp.steps:
        return
    n = len(cmp.steps)
    cats = Reference(ws, min_col=1, min_row=top + 1, max_row=last)

    # 1. Td per step, A and B side by side (one axis: both are times)
    ch = _bar_chart("Td per step, A and B", f"Td [{unit}]", horizontal=True)
    ch.add_data(Reference(ws, min_col=4, max_col=5, min_row=top, max_row=last), titles_from_data=True)
    ch.set_categories(cats)
    _fill(ch.series[0], X.chart_a)
    _fill(ch.series[1], X.chart_b)
    ch.height, ch.width = max(7, 1.5 + 0.9 * n), 16
    ws.add_chart(ch, f"O{top}")

    # 2. where it does not match: B − A as % of what is allowed; outside ±100 % = not matched
    dv = _bar_chart("Td: B − A as % of the allowed difference", "% of allowed (±100 % = the limit)", horizontal=False)
    dv.add_data(Reference(ws, min_col=11, min_row=top, max_row=last), titles_from_data=True)
    dv.set_categories(cats)
    dv.series[0].tx = None
    _fill(dv.series[0], X.chart_ok)
    for k, x in enumerate(cmp.steps):
        if not x.matched:
            pt = DataPoint(idx=k)
            pt.graphicalProperties.solidFill = X.chart_bad
            pt.graphicalProperties.line.solidFill = X.chart_bad
            dv.series[0].dPt.append(pt)
    dv.series[0].dLbls = DataLabelList()
    dv.series[0].dLbls.showVal = True
    dv.series[0].dLbls.numFmt = '0"%"'
    lim = LineChart()
    lim.add_data(Reference(ws, min_col=12, max_col=13, min_row=top, max_row=last), titles_from_data=True)
    for sr in lim.series:
        sr.graphicalProperties.line.solidFill = "8A9AA8"
        sr.graphicalProperties.line.dashStyle = "dash"
        sr.graphicalProperties.line.width = 12700
        sr.smooth = False
    dv.y_axis.scaling.min = -clip
    dv.y_axis.scaling.max = clip
    dv.y_axis.majorUnit = 100
    dv += lim
    dv.legend = None
    dv.height, dv.width = 8, max(16, 2.2 * n)
    ws.add_chart(dv, f"O{top + int(ch.height * 2) + 2}")


# ------------------------------------------------------------- comparison

_CHANGED_FILL = PatternFill("solid", fgColor=X.ref_fill)


def write_comparison(cmp, out: Path, unit: str = C.units.default_export_unit) -> Path:
    """Comparison sheet (verdict per channel, A, B, difference, why), then each
    capture's own results, then everything needed to reproduce it."""
    from app.units import fmt_pct, fmt_time

    sc = unit_scale(unit)
    res = cmp.resolution_s
    verdicts = dict(C.compare.verdicts)
    wb = Workbook()
    ws = wb.active
    ws.title = C.compare.sheet_compare
    out_ = cmp.outcome
    ws.append([f"{out_['headline']}", f"Δt from the reference: {out_['channels']['matched']} of "
               f"{out_['channels']['compared']} channels match · between channels: {out_['pairs']['matched']} of "
               f"{out_['pairs']['compared']} pairs match"])
    ws.cell(row=1, column=1).font = Font(bold=True, size=13)
    ws.cell(row=1, column=1).fill = PatternFill("solid", fgColor=X.match_fill if out_["matched"] else X.miss_fill)
    ws.cell(row=1, column=2).font = Font(bold=True)
    for reason in out_["reasons"]:
        ws.append(["", reason])
    ws.append([])
    top = ws.max_row
    cols = ["Channel A", "Channel B", "Name (A)", "Name (B)", "Verdict",
            f"Δt A [{unit}]", f"Δt B [{unit}]", f"B − A [{unit}]", f"Allowed ± [{unit}]", "Δt matched",
            "Edge A", "Edge B",
            "Level@ref A", "Level@ref B", f"First pulse A [{unit}]", f"First pulse B [{unit}]",
            "Edges A", "Edges B", "Time high A", "Time high B",
            f"Shortest pulse A [{unit}]", f"Shortest pulse B [{unit}]", "Why"]
    widths = [10, 10, 20, 20, 11] + [X.col_width] * 4 + [11, 9, 9, 11, 11] + [X.col_width] * 2 + [9, 9, 11, 11] \
        + [X.col_width] * 2 + [80]
    _header(ws, cols, widths, row=top + 1)
    at = {c: k + 1 for k, c in enumerate(cols)}
    for r in cmp.rows:
        a, b = r.a, r.b
        g = lambda m, k: getattr(m, k) if m is not None else None  # noqa: E731
        ws.append([
            r.index if r.name_a is not None else None, r.index_b, r.name_a, r.name_b,
            verdicts.get(r.verdict, r.verdict),
            _num(g(a, "dt"), sc, res), _num(g(b, "dt"), sc, res), _num(r.dt_delta, sc, res),
            _num(r.dt_limit, sc, res), {True: "yes", False: "NO", None: "—"}[r.dt_matched],
            g(a, "edge"), g(b, "edge"), g(a, "level_at_ref"), g(b, "level_at_ref"),
            _num(g(a, "first_pulse"), sc, res), _num(g(b, "first_pulse"), sc, res),
            g(a, "edges"), g(b, "edges"),
            None if g(a, "duty") is None else round(a.duty, 4),
            None if g(b, "duty") is None else round(b.duty, 4),
            _num(g(a, "min_pulse"), sc, res), _num(g(b, "min_pulse"), sc, res),
            "; ".join(x.text for x in r.reasons) or None,
        ])
        row = ws.max_row
        fill = {"critical": _MISS_FILL, "changed": _CHANGED_FILL}.get(r.verdict)
        if fill:
            for c in range(1, 6):
                ws.cell(row=row, column=c).fill = fill
        if r.dt_matched is False:
            ws.cell(row=row, column=at["Δt matched"]).fill = _MISS_FILL
        for c in cols:
            if c.endswith(f"[{unit}]"):
                ws.cell(row=row, column=at[c]).number_format = "0.0########"
        for c in ("Time high A", "Time high B"):
            ws.cell(row=row, column=at[c]).number_format = "0.0%"
        ws.cell(row=row, column=len(cols)).alignment = Alignment(wrap_text=True, vertical="top")
    ws.auto_filter.ref = f"A{top + 1}:{ws.cell(row=ws.max_row, column=len(cols)).coordinate}"

    # ---- every two channels: the delay between them, A against B
    wp = wb.create_sheet(C.compare.sheet_pairs)
    _header(wp, ["From", "To", f"Delay A [{unit}]", f"Delay B [{unit}]", f"B − A [{unit}]", f"Allowed ± [{unit}]",
                 "Matched"], [22, 22] + [X.col_width] * 4 + [10])
    for pr in cmp.pairs:
        wp.append([f"D{pr.i} {pr.name_i}", f"D{pr.j} {pr.name_j}", _num(pr.delay_a, sc, res), _num(pr.delay_b, sc, res),
                   _num(pr.delta, sc, res), _num(pr.limit, sc, res), "yes" if pr.matched else "NO"])
        for c in range(3, 7):
            wp.cell(row=wp.max_row, column=c).number_format = "0.0########"
        if not pr.matched:
            for c in (1, 2, 7):
                wp.cell(row=wp.max_row, column=c).fill = _MISS_FILL
    if cmp.pairs:
        wp.auto_filter.ref = wp.dimensions

    _sequence_sheet_compare(wb, cmp, unit)
    _results_sheet(wb.create_sheet(), C.compare.sheet_a, [cmp.result_a], unit)
    _results_sheet(wb.create_sheet(), C.compare.sheet_b, [cmp.result_b], unit)

    st = wb.create_sheet(X.sheet_settings)
    _header(st, ["Setting", "Value"], [34, 80])
    t, s = cmp.tolerance, cmp.settings

    def rule_text(x):
        if x.ref_mode == "cursor":
            return f"a cursor at {x.cursor_s:.9f} s" if x.cursor_s is not None else "a cursor"
        return (f"{'first channel to change' if x.ref_mode == 'auto' else f'channel {x.ref_channel}'}, "
                f"{x.ref_edge} edge #{x.occurrence}"
                + (f", searched from {x.search_from_s:.9g} s" if x.search_from_s is not None else ""))

    def ref_text(ref):
        if not ref:
            return "no reference edge"
        what = ref["name"] if ref["channel"] is None else f"{ref['name']} {ref['edge']} #{ref['occurrence']}"
        return f"{what} at {ref['time']:.9f} s in capture"

    rows = [
        ("Exported by", f"{C.app.name} {C.app.version}"),
        ("Exported at", _dt.datetime.now().isoformat(timespec="seconds")),
        ("Baseline (A)", cmp.file_a), ("New (B)", cmp.file_b),
        ("Reference in A", ref_text(cmp.reference_a)), ("Reference in B", ref_text(cmp.reference_b)),
        ("Result", f"{cmp.outcome['headline']}" + (": " + " ".join(cmp.outcome["reasons"]) if cmp.outcome["reasons"] else "")),
        ("Reference rule in A", rule_text(s)),
        ("Reference rule in B", rule_text(cmp.settings_b) if cmp.settings_b else rule_text(s)),
        ("Target edge", s.target_edge),
        ("Glitch filter", fmt_time(s.glitch_s) if s.glitch_s else "off"),
        ("Span compared after each reference", fmt_time(cmp.span_s, res) if cmp.span_s else "—"),
        ("Resolution used", f"±{fmt_time(res)}" if res else "unknown"),
        ("Delay tolerance", f"±{fmt_time(t.time_abs_s)} or ±{fmt_pct(t.time_rel)}, whichever is larger"),
        ("Pulse-width tolerance", f"±{fmt_time(t.pulse_abs_s)} or ±{fmt_pct(t.pulse_rel)}, whichever is larger"),
        ("Edge-count tolerance", f"±{t.count_abs} edges or ±{fmt_pct(t.count_rel)}, whichever is larger"),
        ("Time-high tolerance", f"±{fmt_pct(t.duty_abs)} of the span"),
        ("Never flagged", f"differences up to {C.compare.resolution_floor_samples} sample periods"),
        ("Matching", "by name (case and extra spaces ignored)" if cmp.match == "name"
                     else "by number (D0 with D0)"),
    ]
    for r in rows:
        st.append(list(r))
    for n in cmp.notes:
        st.append(["Note", n])

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)
    return out

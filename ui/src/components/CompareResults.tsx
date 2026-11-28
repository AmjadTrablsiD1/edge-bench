// Comparison table (verdict per channel, A vs B) and, beside it, why: every
// reason the core found, plus the side-by-side numbers it compared.
import { useMemo, useState } from "react";
import { measuredText, num } from "../format";
import type { ChannelPair, CompareRow, Comparison, Metrics, Verdict } from "../types";
import { rowId } from "./CompareWave";
import { Pill, Segmented } from "./ui";

const TONE: Record<Verdict, "ok" | "ref" | "miss" | "muted" | "busy"> = {
  same: "ok", changed: "busy", critical: "miss", excluded: "muted", missing: "muted",
};
const ORDER: Record<Verdict, number> = { critical: 0, changed: 1, missing: 2, same: 3, excluded: 4 };

/** "D1", or "D1 ↔ D3" when name matching paired different channel numbers. */
function chLabel(r: CompareRow): string {
  if (r.name_a === null) return `— ↔ D${r.index_b ?? r.index}`;
  if (r.index_b === null) return `D${r.index} ↔ —`;
  return r.index_b === r.index ? `D${r.index}` : `D${r.index} ↔ D${r.index_b}`;
}

const pct = (v: number | null | undefined) => (v === null || v === undefined ? "—" : `${num(v * 100)} %`);

export function CompareResults(p: { cmp: Comparison; selected: number | null; onSelect: (i: number) => void }) {
  const [byRisk, setByRisk] = useState(true);
  const [view, setView] = useState<"channels" | "pairs">("channels");
  const [pair, setPair] = useState<[number, number] | null>(null);
  const rows = useMemo(() => {
    const r = [...p.cmp.rows];
    if (byRisk) r.sort((a, b) => ORDER[a.verdict] - ORDER[b.verdict] || rowId(a) - rowId(b));
    return r;
  }, [p.cmp, byRisk]);
  const res = p.cmp.resolution_s;
  const sel = p.cmp.rows.find((r) => rowId(r) === p.selected) ?? null;
  const selPair = view === "pairs" && pair ? p.cmp.pairs.find((x) => x.i === pair[0] && x.j === pair[1]) ?? null : null;
  const dt = (m: Metrics | null) => (m && (m.status === "ok" || m.status === "reference") ? measuredText(m.dt, res)
    : m ? p.cmp.status_labels[m.status] ?? m.status : "—");

  return (
    <div className="workspace-bottom">
      <div className="table-wrap" data-test="compare-results">
        <div className="results-tabs">
          <Segmented label="Compare view" value={view} testId="compare-view" onChange={(v) => setView(v)}
            options={[{ value: "channels", label: `Δt from the reference ${p.cmp.outcome.channels.matched}/${p.cmp.outcome.channels.compared}` },
                      { value: "pairs", label: `Between channels ${p.cmp.outcome.pairs.matched}/${p.cmp.outcome.pairs.compared}` }]} />
        </div>
        {view === "pairs" ? <PairMatrix cmp={p.cmp} selected={pair} onSelect={setPair} /> : (
        <table className="results">
          <thead>
            <tr>
              <th className="sortable" aria-sort={byRisk ? "none" : "ascending"} onClick={() => setByRisk(false)}>Ch</th>
              <th>Name</th>
              <th className="sortable" aria-sort={byRisk ? "descending" : "none"} onClick={() => setByRisk(true)} title="Most risky first">Verdict {byRisk ? "▼" : ""}</th>
              <th>Why</th>
              <th className="num-col">B − A</th>
              <th className="num-col" title="Δt from the reference matches when B − A is within ± this">Δt match</th>
              <th className="num-col">Δt A</th>
              <th className="num-col">Δt B</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={rowId(r)} className={`${p.selected === rowId(r) ? "selected" : ""} v-${r.verdict}`}
                onClick={() => p.onSelect(rowId(r))} data-test={`cmp-row-${rowId(r)}`} tabIndex={0}
                onKeyDown={(e) => { if (e.key === "Enter") p.onSelect(rowId(r)); }}>
                <td className="mono" data-test={`cmp-ch-${rowId(r)}`}>{chLabel(r)}</td>
                <td className="name-cell">{r.name_a ?? r.name_b}{r.name_a && r.name_b && r.name_a !== r.name_b ? ` / ${r.name_b}` : ""}</td>
                <td><Pill tone={TONE[r.verdict]}>{p.cmp.verdict_labels[r.verdict]}</Pill></td>
                <td className="why-cell" title={r.reasons.map((x) => x.text).join("\n")}>
                  {r.reasons.length ? r.reasons[0].text + (r.reasons.length > 1 ? `  (+${r.reasons.length - 1} more)` : "") : ""}
                </td>
                <td className="num-col mono strong" data-test={`cmp-delta-${rowId(r)}`}>
                  {r.dt_delta === null ? "—" : `${r.dt_delta > 0 ? "+" : ""}${measuredText(r.dt_delta, res)}`}
                </td>
                <td className={`num-col mono ${r.dt_matched === false ? "bad" : ""}`} data-test={`cmp-match-${rowId(r)}`}
                  title={r.dt_limit !== null ? `allowed ±${measuredText(r.dt_limit, res)}` : undefined}>
                  {r.dt_matched === null ? "—" : r.dt_matched ? `✓ ±${measuredText(r.dt_limit, res)}` : "✗ no"}
                </td>
                <td className="num-col mono">{dt(r.a)}</td>
                <td className="num-col mono">{dt(r.b)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        )}
      </div>
      <div className="evidence-panel" data-test="compare-evidence" tabIndex={0} aria-label="Why this channel was flagged">
        {selPair ? <PairDetail cmp={p.cmp} x={selPair} /> : sel && view === "channels" ? <Detail cmp={p.cmp} r={sel} /> : <Summary cmp={p.cmp} />}
      </div>
    </div>
  );
}

/** Every two channels: B − A of the delay from the row channel to the column channel. */
function PairMatrix(p: { cmp: Comparison; selected: [number, number] | null; onSelect: (x: [number, number]) => void }) {
  const res = p.cmp.resolution_s;
  const ids = [...new Set(p.cmp.pairs.flatMap((x) => [x.i, x.j]))];
  const name = new Map(p.cmp.pairs.flatMap((x) => [[x.i, x.name_i], [x.j, x.name_j]] as [number, string][]));
  const at = new Map(p.cmp.pairs.map((x) => [`${x.i}|${x.j}`, x]));
  if (ids.length < 2) {
    return <p className="body-text pad">Fewer than two channels have an edge after the reference in both captures: no pairs to compare.</p>;
  }
  return (
    <table className="pair-matrix" data-test="pair-matrix" aria-label="Delay between every two channels, B minus A">
      <thead>
        <tr><th className="corner">from ↓ to →</th>
          {ids.slice(1).map((j) => <th key={j} scope="col" title={name.get(j)}><span className="mono">D{j}</span> {name.get(j)}</th>)}</tr>
      </thead>
      <tbody>
        {ids.slice(0, -1).map((i, row) => (
          <tr key={i}>
            <th scope="row" title={name.get(i)}><span className="mono">D{i}</span> {name.get(i)}</th>
            {ids.slice(1).map((j, col) => {
              if (col < row) return <td key={j} className="empty" />;
              const x = at.get(`${i}|${j}`)!;
              const sel = p.selected?.[0] === i && p.selected?.[1] === j;
              return (
                <td key={j} className={`cell mono ${x.matched ? "ok" : "bad"} ${sel ? "selected" : ""}`} data-test={`pair-${i}-${j}`}
                  tabIndex={0} role="button" onClick={() => p.onSelect([i, j])}
                  onKeyDown={(e) => { if (e.key === "Enter") p.onSelect([i, j]); }}
                  aria-label={`${name.get(i)} to ${name.get(j)}: ${x.matched ? "matched" : "differs"}, B minus A ${measuredText(x.delta, res)}`}
                  title={`D${i} ${x.name_i} → D${j} ${x.name_j}\nA ${measuredText(x.delay_a, res)} · B ${measuredText(x.delay_b, res)}\nallowed ±${measuredText(x.limit, res)}`}>
                  {x.matched ? "✓" : "✗"} {x.delta > 0 ? "+" : ""}{measuredText(x.delta, res)}
                </td>
              );
            })}
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function PairDetail({ cmp, x }: { cmp: Comparison; x: ChannelPair }) {
  const res = cmp.resolution_s;
  return (
    <>
      <div className="evidence-head">
        <span className="eyebrow">D{x.i} {x.name_i} → D{x.j} {x.name_j}</span>
        <Pill tone={x.matched ? "ok" : "miss"}>{x.matched ? "Matched" : "Differs"}</Pill>
      </div>
      <table className="ab-table" data-test="pair-detail">
        <thead><tr><th></th><th className="a">A · baseline</th><th className="b">B · new</th></tr></thead>
        <tbody>
          <tr><th>Delay</th><td>{measuredText(x.delay_a, res)}</td><td>{measuredText(x.delay_b, res)}</td></tr>
        </tbody>
      </table>
      <p className="body-text">B − A: <b>{x.delta > 0 ? "+" : ""}{measuredText(x.delta, res)}</b>, allowed ±{measuredText(x.limit, res)}.
        {" "}This does not depend on either reference: it is when {x.name_j} fired after {x.name_i}.</p>
    </>
  );
}

function Outcome({ cmp }: { cmp: Comparison }) {
  const o = cmp.outcome;
  return (
    <div className={`outcome ${o.matched ? "ok" : "bad"}`} data-test="compare-outcome-detail" role="status">
      <b>{o.headline}</b>
      <span>Δt from the reference {o.channels.matched}/{o.channels.compared} · between channels {o.pairs.matched}/{o.pairs.compared}</span>
      {o.reasons.length > 0 && <ul tabIndex={0} aria-label="Why not matched">{o.reasons.map((r, k) => <li key={k}>{r}</li>)}</ul>}
    </div>
  );
}

function Summary({ cmp }: { cmp: Comparison }) {
  const s = cmp.summary;
  return (
    <div>
      <Outcome cmp={cmp} />
      <div className="eyebrow">Comparison</div>
      <div className="verdict-grid" data-test="compare-summary">
        <div className="vcell critical"><b>{s.critical}</b><span>critical</span></div>
        <div className="vcell changed"><b>{s.changed}</b><span>changed</span></div>
        <div className="vcell same"><b>{s.same}</b><span>same</span></div>
      </div>
      <p className="body-text">
        {s.critical ? "Critical: an edge appeared or vanished, flipped direction, the level at the reference differs, or a channel started or stopped toggling."
          : s.changed ? "No structural change; some timing moved beyond tolerance."
          : "Nothing moved beyond tolerance."} Click a row for the details.
      </p>
      {!cmp.activity && <p className="body-text" data-test="compare-pending">Only the measured edges are compared so far. Edge counts, time high and the shortest pulse over the span follow; a very large binary export is read through once for that.</p>}
      {cmp.notes.length > 0 && <ul className="cover-list">{cmp.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>}
    </div>
  );
}

function Detail({ cmp, r }: { cmp: Comparison; r: CompareRow }) {
  const res = cmp.resolution_s;
  const line = (label: string, a: string, b: string) => (
    <tr key={label}><th>{label}</th><td>{a}</td><td>{b}</td></tr>
  );
  const m = (x: Metrics | null, f: (v: Metrics) => string) => (x ? f(x) : "—");
  return (
    <>
      <div className="evidence-head">
        <span className="eyebrow">{chLabel(r)} · {r.name_a ?? r.name_b}{r.name_a && r.name_b && r.name_a !== r.name_b ? ` / ${r.name_b}` : ""}</span>
        <Pill tone={TONE[r.verdict]}>{cmp.verdict_labels[r.verdict]}</Pill>
      </div>
      {r.reasons.length > 0 ? (
        <ul className="reason-list" data-test="reasons">
          {r.reasons.map((x, i) => <li key={i} className={x.severity}>{x.text}</li>)}
        </ul>
      ) : <p className="body-text">Nothing beyond tolerance on this channel.</p>}
      <table className="ab-table">
        <thead><tr><th></th><th className="a">A · baseline</th><th className="b">B · new</th></tr></thead>
        <tbody>
          {line("Δt", m(r.a, (v) => v.dt === null ? cmp.status_labels[v.status] : measuredText(v.dt, res)),
                      m(r.b, (v) => v.dt === null ? cmp.status_labels[v.status] : measuredText(v.dt, res)))}
          {r.dt_limit !== null && line("Δt match", r.dt_matched ? "matched" : "differs",
            `B − A ${r.dt_delta !== null && r.dt_delta > 0 ? "+" : ""}${measuredText(r.dt_delta, res)} (±${measuredText(r.dt_limit, res)})`)}
          {line("Edge", m(r.a, (v) => v.edge ?? "—"), m(r.b, (v) => v.edge ?? "—"))}
          {line("Level at ref", m(r.a, (v) => String(v.level_at_ref ?? "—")), m(r.b, (v) => String(v.level_at_ref ?? "—")))}
          {line("First pulse", m(r.a, (v) => measuredText(v.first_pulse, res)), m(r.b, (v) => measuredText(v.first_pulse, res)))}
          {line("Edges in span", m(r.a, (v) => String(v.edges ?? "—")), m(r.b, (v) => String(v.edges ?? "—")))}
          {line("Time high", m(r.a, (v) => pct(v.duty)), m(r.b, (v) => pct(v.duty)))}
          {line("Shortest pulse", m(r.a, (v) => measuredText(v.min_pulse, res)), m(r.b, (v) => measuredText(v.min_pulse, res)))}
        </tbody>
      </table>
    </>
  );
}

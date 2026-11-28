// Comparison table (verdict per channel, A vs B) and, beside it, why: every
// reason the core found, plus the side-by-side numbers it compared.
import { useMemo, useState } from "react";
import { measuredText, num } from "../format";
import type { ChannelPair, CompareRow, Comparison, Metrics, SeqStep, Verdict } from "../types";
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
  const [view, setView] = useState<"sequence" | "channels" | "pairs">("channels");
  const [pair, setPair] = useState<[number, number] | null>(null);
  const [step, setStep] = useState<number | null>(null);
  const rows = useMemo(() => {
    const r = [...p.cmp.rows];
    if (byRisk) r.sort((a, b) => ORDER[a.verdict] - ORDER[b.verdict] || rowId(a) - rowId(b));
    return r;
  }, [p.cmp, byRisk]);
  const res = p.cmp.resolution_s;
  const sel = p.cmp.rows.find((r) => rowId(r) === p.selected) ?? null;
  const selPair = view === "pairs" && pair ? p.cmp.pairs.find((x) => x.i === pair[0] && x.j === pair[1]) ?? null : null;
  const selStep = view === "sequence" && step !== null ? p.cmp.steps.find((x) => x.k === step) ?? null : null;
  const dt = (m: Metrics | null) => (m && (m.status === "ok" || m.status === "reference") ? measuredText(m.dt, res)
    : m ? p.cmp.status_labels[m.status] ?? m.status : "—");

  return (
    <div className="workspace-bottom">
      <div className="table-wrap" data-test="compare-results">
        <div className="results-tabs">
          <Segmented label="Compare view" value={view} testId="compare-view" onChange={(v) => setView(v)}
            options={[{ value: "sequence", label: `Sequence ${p.cmp.outcome.steps.matched}/${p.cmp.outcome.steps.compared}` },
                      { value: "channels", label: `Δt from the reference ${p.cmp.outcome.channels.matched}/${p.cmp.outcome.channels.compared}` },
                      { value: "pairs", label: `Between channels ${p.cmp.outcome.pairs.matched}/${p.cmp.outcome.pairs.compared}` }]} />
        </div>
        {view === "sequence" ? <SequenceView cmp={p.cmp} selected={step} onSelect={setStep} />
          : view === "pairs" ? <PairMatrix cmp={p.cmp} selected={pair} onSelect={setPair} /> : (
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
        {selStep ? <StepDetail cmp={p.cmp} x={selStep} /> : selPair ? <PairDetail cmp={p.cmp} x={selPair} />
          : sel && view === "channels" ? <Detail cmp={p.cmp} r={sel} /> : <Summary cmp={p.cmp} />}
      </div>
    </div>
  );
}

const signed = (v: number | null, res: number | null) => (v === null ? "—" : `${v > 0 ? "+" : ""}${measuredText(v, res)}`);
const GAUGE = { w: 132, h: 16, band: 1, max: 3 };      // ±1 = the allowed difference, drawn out to ±3

/** B − A against the allowed difference: the band is ±allowed; a dot outside it is a step that does not match. */
function Gauge({ x, res }: { x: SeqStep; res: number | null }) {
  const unit = (GAUGE.w - 16) / (2 * GAUGE.max);
  const mid = GAUGE.w / 2;
  const r = x.delta === null || x.limit <= 0 ? null : x.delta / x.limit;
  const clipped = r !== null && Math.abs(r) > GAUGE.max;
  const cx = r === null ? mid : mid + Math.max(-GAUGE.max, Math.min(GAUGE.max, r)) * unit;
  const what = x.delta === null ? "not in B" : `B − A ${signed(x.delta, res)}, allowed ±${measuredText(x.limit, res)}`;
  return (
    <svg width={GAUGE.w} height={GAUGE.h} className="gauge" role="img" aria-label={`Td${x.k}: ${what}`}>
      <title>{what}</title>
      <rect x={mid - unit} y={2} width={2 * unit} height={GAUGE.h - 4} rx={3} className="gauge-band" />
      <line x1={8} x2={GAUGE.w - 8} y1={GAUGE.h / 2} y2={GAUGE.h / 2} className="gauge-axis" />
      <line x1={mid} x2={mid} y1={1} y2={GAUGE.h - 1} className="gauge-zero" />
      {r === null ? <text x={mid} y={GAUGE.h - 4} textAnchor="middle" className="gauge-none">—</text>
        : clipped ? <path d={r > 0 ? `M${cx - 5},${GAUGE.h / 2 - 5} L${cx + 3},${GAUGE.h / 2} L${cx - 5},${GAUGE.h / 2 + 5} Z`
                                  : `M${cx + 5},${GAUGE.h / 2 - 5} L${cx - 3},${GAUGE.h / 2} L${cx + 5},${GAUGE.h / 2 + 5} Z`}
                    className={x.matched ? "gauge-dot ok" : "gauge-dot bad"} />
        : <circle cx={cx} cy={GAUGE.h / 2} r={4.5} className={x.matched ? "gauge-dot ok" : "gauge-dot bad"} />}
    </svg>
  );
}

/** A's events top to bottom on the left, B's on the right, each signal joined to itself.
 *  Straight grey lines: the same order.  Red lines that cross: those signals swapped places.
 *  Under each name its time after the reference; between rows, the time to the next event. */
function SequenceLadder({ cmp }: { cmp: Comparison }) {
  const res = cmp.resolution_s;
  const rows = new Map(cmp.rows.map((r) => [rowId(r), r]));
  const name = (i: number) => rows.get(i)?.name_a ?? rows.get(i)?.name_b ?? `D${i}`;
  const { order_a: A, order_b: B } = cmp.sequence;
  const common = A.filter((i) => B.includes(i));
  const placeB = new Map(B.filter((i) => common.includes(i)).map((i, k) => [i, k]));
  const moved = new Set(common.filter((i, k) => placeB.get(i) !== k));
  const lost = new Set(A.filter((i) => !B.includes(i)));
  const extra = new Set(B.filter((i) => !A.includes(i)));
  const dt = (i: number, side: "a" | "b") => rows.get(i)?.[side]?.dt ?? null;
  const n = Math.max(A.length, B.length);
  const W = 560, ROW = 40, TOP = 26, xa = 236, xb = 324;
  const y = (k: number) => TOP + k * ROW + 12;
  const H = TOP + n * ROW + 4;
  const label = (side: "a" | "b", i: number, k: number) => {
    const note = moved.has(i) ? "moved" : side === "a" && lost.has(i) ? "not in B" : side === "b" && extra.has(i) ? "only in B" : "";
    const x = side === "a" ? xa - 12 : xb + 12, anchor = side === "a" ? "end" : "start";
    return (
      <g key={`${side}${i}`} data-test={`ladder-${side}-${k + 1}`} className={note ? "flag" : ""}>
        <text x={x} y={y(k) - 1} textAnchor={anchor} className="lad-name">{k + 1}  {name(i)}{note ? `  · ${note}` : ""}</text>
        <text x={x} y={y(k) + 13} textAnchor={anchor} className="lad-time">{measuredText(dt(i, side), res)}</text>
      </g>
    );
  };
  const gap = (side: "a" | "b", list: number[], k: number) => {
    const t0 = dt(list[k], side), t1 = dt(list[k + 1], side);
    if (t0 === null || t1 === null) return null;
    const x = side === "a" ? 4 : W - 4;
    return <text key={`g${side}${k}`} x={x} y={(y(k) + y(k + 1)) / 2 + 4} textAnchor={side === "a" ? "start" : "end"}
      className="lad-gap">+{measuredText(t1 - t0, res)}</text>;
  };
  return (
    <svg className="ladder" viewBox={`0 0 ${W} ${H}`} width="100%" style={{ maxWidth: W }} role="img" data-test="ladder"
      aria-label={moved.size ? `Order changed: ${[...moved].map(name).join(", ")} moved` : "Same order in A and B"}>
      <text x={xa} y={12} textAnchor="end" className="lad-head">A · baseline</text>
      <text x={xb} y={12} className="lad-head">B · new</text>
      {[false, true].map((red) => A.filter((i) => B.includes(i) && moved.has(i) === red).map((i) => (
        <line key={`l${i}`} x1={xa} y1={y(A.indexOf(i))} x2={xb} y2={y(B.indexOf(i))}
          className={red ? "lad-line moved" : "lad-line"} data-test={red ? `ladder-moved-${i}` : undefined}>
          <title>{name(i)}: place {A.indexOf(i) + 1} in A, {B.indexOf(i) + 1} in B</title>
        </line>
      )))}
      {A.map((i, k) => <circle key={`da${i}`} cx={xa} cy={y(k)} r={5} className="lad-dot a" />)}
      {B.map((i, k) => <circle key={`db${i}`} cx={xb} cy={y(k)} r={5} className="lad-dot b" />)}
      {A.map((i, k) => label("a", i, k))}
      {B.map((i, k) => label("b", i, k))}
      {A.slice(0, -1).map((_i, k) => gap("a", A, k))}
      {B.slice(0, -1).map((_i, k) => gap("b", B, k))}
    </svg>
  );
}

/** The ladder (the order in A and B), then every step as a row with its gauge. */
function SequenceView(p: { cmp: Comparison; selected: number | null; onSelect: (k: number | null) => void }) {
  const c = p.cmp, res = c.resolution_s;
  const name = new Map(c.rows.map((r) => [rowId(r), r.name_a ?? r.name_b ?? ""]));
  if (!c.steps.length) {
    return <p className="body-text pad">No sequence: fewer than two events after the reference in A.</p>;
  }
  const differs = c.sequence.swapped.length > 0 || c.sequence.order_a.filter((i) => c.sequence.order_b.includes(i)).join() !==
    c.sequence.order_b.filter((i) => c.sequence.order_a.includes(i)).join();
  return (
    <div className="seq" data-test="sequence">
      <SequenceLadder cmp={c} />
      {differs && (
        <p className="seq-note warn-text" data-test="seq-order-b">Order in B: {c.sequence.order_b.map((i) => name.get(i)).join(" → ")}
          {c.sequence.swapped.length ? ` — ${c.sequence.swapped.map(([i, j]) => `${name.get(j)} before ${name.get(i!)}`).join(", ")}` : ""}</p>
      )}
      {c.sequence.extra_b.length > 0 && (
        <p className="seq-note">Only in B (no edge after the reference in A): {c.sequence.extra_b.map((i) => `D${i} ${name.get(i)}`).join(", ")}</p>
      )}
      <table className="results seq-table">
        <thead>
          <tr><th>Step</th>
            <th title="B − A against the allowed difference: the band is ±allowed, a dot outside it does not match">Deviation</th>
            <th className="num-col">B − A</th><th>From → to</th><th className="num-col">Td A</th><th className="num-col">Td B</th>
            <th className="num-col">Allowed ±</th></tr>
        </thead>
        <tbody>
          {c.steps.map((x) => (
            <tr key={x.k} className={`${p.selected === x.k ? "selected" : ""} ${x.matched ? "" : "v-critical"}`} tabIndex={0}
              onClick={() => p.onSelect(p.selected === x.k ? null : x.k)}
              onKeyDown={(e) => { if (e.key === "Enter") p.onSelect(p.selected === x.k ? null : x.k); }} data-test={`seq-row-${x.k}`}>
              <td className="mono">{x.matched ? "✓" : "✗"} Td{x.k}</td>
              <td><Gauge x={x} res={res} /></td>
              <td className={`num-col mono strong ${x.matched ? "" : "bad"}`}>{signed(x.delta, res)}</td>
              <td className="name-cell">{x.i === null ? x.name_i : `D${x.i} ${x.name_i}`} → D{x.j} {x.name_j}{x.swapped ? " (order swapped)" : ""}</td>
              <td className="num-col mono">{measuredText(x.td_a, res)}</td>
              <td className="num-col mono">{x.td_b === null ? "—" : measuredText(x.td_b, res)}</td>
              <td className="num-col mono">±{measuredText(x.limit, res)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function StepDetail({ cmp, x }: { cmp: Comparison; x: SeqStep }) {
  const res = cmp.resolution_s;
  return (
    <>
      <div className="evidence-head">
        <span className="eyebrow">Td{x.k} · {x.name_i} → {x.name_j}</span>
        <Pill tone={x.matched ? "ok" : "miss"}>{x.matched ? "Matched" : "Differs"}</Pill>
      </div>
      <table className="ab-table" data-test="step-detail">
        <thead><tr><th></th><th className="a">A · baseline</th><th className="b">B · new</th></tr></thead>
        <tbody><tr><th>Td{x.k}</th><td>{measuredText(x.td_a, res)}</td><td>{x.td_b === null ? "no edge after the reference" : measuredText(x.td_b, res)}</td></tr></tbody>
      </table>
      <p className="body-text">
        {x.td_b === null ? `${x.name_i} or ${x.name_j} has no edge after B's reference, so this step is missing in B.`
          : <>B − A: <b>{signed(x.delta, res)}</b>, allowed ±{measuredText(x.limit, res)}.{" "}
            {x.swapped ? `In B, ${x.name_j} came before ${x.name_i}.` : ""}</>}
        {" "}Td{x.k} is the time from event {x.k} to event {x.k + 1}, with the events sorted by their delay from the reference in A.
      </p>
    </>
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
      <span>Sequence {o.steps.matched}/{o.steps.compared} · Δt from the reference {o.channels.matched}/{o.channels.compared} · between channels {o.pairs.matched}/{o.pairs.compared}</span>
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

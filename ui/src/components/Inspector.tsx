// Right inspector: the measurement set-up, what was and was not evaluated,
// and the app's own settings (updates, Logic 2 path, cache).
import { useEffect, useState, type ReactNode } from "react";
import { C } from "../constants";
import { bytes, timeText, refLabel } from "../format";
import type { FormErrors, Form, ToleranceErrors } from "../settings";
import type { AppStatus, CaptureSummary, Comparison, EdgeKind, Result, UpdateInfo, UpdatePackage } from "../types";
import { Field, Icon, Segmented, TimeInput, type Quantity } from "./ui";

type Tab = "setup" | "coverage" | "app";

interface Props {
  mode: "measure" | "compare";
  cmp: Comparison | null;
  tolErrors: ToleranceErrors;
  form: Form;
  setForm: (f: Form) => void;
  errors: FormErrors;
  capture: CaptureSummary | null;
  result: Result | null;
  status: AppStatus | null;
  onBrowseLogic2: () => void;
  onResetLogic2: () => void;
  onClearCache: () => void;
  cursorFields: { path: string; label: string; hint: string; error?: string }[];   // A's cursor (or the capture's)
  refB: { path: string; chans: { index: number; name: string }[] } | null;          // Compare: capture B
  onSetFast: (on: boolean) => void;
  onInstallFast: () => void;
  fastBusy: boolean;
  onQuit: () => void;
  update: UpdateInfo | null;
  picked: UpdatePackage | null;      // a zip chosen with "Install from a file…"
  focusApp: number;                  // bumped to bring the App tab forward
  onChooseUpdateFolder: () => void;
  onClearUpdateFolder: () => void;
  onPickUpdate: () => void;
  onInstallUpdate: (pkg: UpdatePackage) => void;
  onRollback: () => void;
  onCheckUpdates: () => void;
  onSetGithub: (on: boolean) => void;
  onCancelDownload: () => void;
}

const EDGE_OPTS = (any: boolean) => [
  { value: "rising" as EdgeKind, label: "↑ Rising" },
  { value: "falling" as EdgeKind, label: "↓ Falling" },
  ...(any ? [{ value: "any" as EdgeKind, label: "Either" }] : []),
];

type RefMode = Form["refMode"];

/** The reference settings of one capture: mode, channel, edge, occurrence, search start. */
function RefFields(p: {
  prefix: string; chans: { index: number; name: string }[];
  mode: RefMode; channel: number | null; edge: EdgeKind; occurrence: string; searchFrom: Quantity;
  errors: { channel?: string; occurrence?: string; searchFrom?: string };
  onChange: (v: Partial<{ mode: RefMode; channel: number | null; edge: EdgeKind; occurrence: string; searchFrom: Quantity }>) => void;
  children?: ReactNode;
}) {
  const id = (s: string) => `${p.prefix}${s}`;
  return (
    <>
      <Field label="Reference is">
        <Segmented label={p.prefix ? "B's reference mode" : "Reference mode"} value={p.mode} testId={id("ref-mode")}
          onChange={(v) => p.onChange({ mode: v })}
          options={[{ value: "manual", label: "Channel", title: "An edge on a channel you choose" },
                    { value: "auto", label: "First to change", title: "The earliest edge on any included channel" },
                    { value: "cursor", label: "Cursor", title: "A time you place on the waveform, like a Logic 2 marker" }]} />
      </Field>
      {p.children}
      {p.mode === "manual" && (
        <Field label="Channel" htmlFor={id("ref-ch")} error={p.errors.channel}>
          <select id={id("ref-ch")} value={p.channel ?? ""} data-test={id("ref-channel")}
            onChange={(e) => p.onChange({ channel: e.target.value === "" ? null : Number(e.target.value) })}>
            {p.channel === null && <option value="">Choose…</option>}
            {p.chans.map((c) => <option key={c.index} value={c.index}>D{c.index} · {c.name}</option>)}
          </select>
        </Field>
      )}
      {p.mode !== "cursor" && (
        <Field label="Edge">
          <Segmented label={p.prefix ? "B's reference edge" : "Reference edge"} value={p.edge} options={EDGE_OPTS(true)}
            testId={id("ref-edge")} onChange={(v) => p.onChange({ edge: v })} />
        </Field>
      )}
      {p.mode !== "cursor" && (
        <div className="field-row">
          {p.mode === "manual" && (
            <Field label="Occurrence" htmlFor={id("occ")} error={p.errors.occurrence} hint="1 = first edge">
              <input id={id("occ")} type="text" inputMode="numeric" value={p.occurrence} data-test={id("occurrence")}
                onChange={(e) => p.onChange({ occurrence: e.target.value })} />
            </Field>
          )}
          <Field label="Search from" htmlFor={id("from")} error={p.errors.searchFrom} hint="empty = capture start">
            <TimeInput id={id("from")} value={p.searchFrom} onChange={(q) => p.onChange({ searchFrom: q })} placeholder="start"
              testId={id("search-from")} />
          </Field>
        </div>
      )}
    </>
  );
}

export function Inspector(p: Props) {
  const [tab, setTab] = useState<Tab>("setup");
  useEffect(() => { if (p.focusApp) setTab("app"); }, [p.focusApp]);
  const f = p.form;
  const set = (patch: Partial<Form>) => p.setForm({ ...f, ...patch });
  const chans = p.capture?.channels ?? [];

  return (
    <aside className="inspector" aria-label="Inspector">
      <div className="inspector-tabs" role="tablist">
        {([["setup", "Measurement"], ["coverage", "Coverage"], ["app", "App"]] as [Tab, string][]).map(([k, label]) => (
          <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "active" : ""}
            onClick={() => setTab(k)} data-test={`tab-${k}`}>{label}</button>
        ))}
      </div>

      <div className="inspector-scroll" role="tabpanel">
        {tab === "setup" && (
          <>
            <section className="well" data-test="ref-a">
              <h3 className="well-cap">{p.mode === "compare" ? "Reference in A" : "Reference"}</h3>
              <RefFields prefix="" chans={chans}
                mode={f.refMode} channel={f.refChannel} edge={f.refEdge} occurrence={f.occurrence} searchFrom={f.searchFrom}
                errors={{ channel: p.errors.refChannel, occurrence: p.errors.occurrence, searchFrom: p.errors.searchFrom }}
                onChange={(v) => set({
                  ...(v.mode !== undefined && { refMode: v.mode }), ...(v.channel !== undefined && { refChannel: v.channel }),
                  ...(v.edge !== undefined && { refEdge: v.edge }), ...(v.occurrence !== undefined && { occurrence: v.occurrence }),
                  ...(v.searchFrom !== undefined && { searchFrom: v.searchFrom }) })}>
                {f.refMode === "cursor" && p.cursorFields.map((c) => (
                  <Field key={c.label} label={c.label} htmlFor={`cur-${c.label}`} error={c.error} hint={c.hint}>
                    <TimeInput id={`cur-${c.label}`} value={f.cursors[c.path] ?? { text: "", unit: "ms" }} placeholder="not placed"
                      testId="cursor-a" onChange={(q) => set({ cursors: { ...f.cursors, [c.path]: q } })} />
                  </Field>
                ))}
                {f.refMode === "cursor" && p.cursorFields.length === 0 && (
                  <p className="body-text">Open a capture, then double-click its waveform where the measurement starts.</p>
                )}
              </RefFields>
            </section>

            {p.mode === "compare" && p.refB && (
              <section className="well" data-test="ref-b">
                <h3 className="well-cap">Reference in B</h3>
                <Field label="B is aligned on" hint={f.refBSame
                  ? `The same reference as A: ${f.refMode === "cursor" ? "a cursor of its own" : f.refMode === "auto" ? "the first channel to change"
                     : f.matchBy === "name" ? "the channel with the same name" : "the same channel number"}, edge and occurrence.`
                  : "Its own reference: use it when the event starts on another channel, edge or occurrence in B."}>
                  <Segmented label="B's reference" value={f.refBSame ? "same" : "own"} testId="ref-b-same"
                    onChange={(v) => set(v === "same" ? { refBSame: true } : {
                      refBSame: false, refBMode: f.refMode, refBEdge: f.refEdge, refBOccurrence: f.occurrence, refBSearchFrom: f.searchFrom,
                      refBChannel: f.refBChannel !== null && p.refB!.chans.some((c) => c.index === f.refBChannel) ? f.refBChannel
                        : p.refB!.chans.some((c) => c.index === f.refChannel) ? f.refChannel : p.refB!.chans[0]?.index ?? null })}
                    options={[{ value: "same", label: "Same as A" }, { value: "own", label: "Its own" }]} />
                </Field>
                {!f.refBSame && (
                  <RefFields prefix="ref-b-" chans={p.refB.chans}
                    mode={f.refBMode} channel={f.refBChannel} edge={f.refBEdge} occurrence={f.refBOccurrence} searchFrom={f.refBSearchFrom}
                    errors={{ channel: p.errors.refBChannel, occurrence: p.errors.refBOccurrence, searchFrom: p.errors.refBSearchFrom }}
                    onChange={(v) => set({
                      ...(v.mode !== undefined && { refBMode: v.mode }), ...(v.channel !== undefined && { refBChannel: v.channel }),
                      ...(v.edge !== undefined && { refBEdge: v.edge }), ...(v.occurrence !== undefined && { refBOccurrence: v.occurrence }),
                      ...(v.searchFrom !== undefined && { refBSearchFrom: v.searchFrom }) })} />
                )}
                {(f.refBSame ? f.refMode : f.refBMode) === "cursor" && (
                  <Field label="Cursor in B" htmlFor="cur-b" error={p.errors.cursorB}
                    hint={f.refBSame ? "time in capture B · empty = the same time as A" : "time in capture B"}>
                    <TimeInput id="cur-b" value={f.cursors[p.refB.path] ?? { text: "", unit: "ms" }} placeholder="not placed"
                      testId="cursor-b" onChange={(q) => set({ cursors: { ...f.cursors, [p.refB!.path]: q } })} />
                  </Field>
                )}
              </section>
            )}

            <section className="well">
              <h3 className="well-cap">Other channels</h3>
              <Field label="Edge to find" hint="the first such edge at or after the reference">
                <Segmented label="Target edge" value={f.targetEdge} options={EDGE_OPTS(true)} testId="target-edge"
                  onChange={(v) => set({ targetEdge: v })} />
              </Field>
              <div className="field-row">
                <Field label="Window" htmlFor="win" error={p.errors.window} hint="empty = no limit">
                  <TimeInput id="win" value={f.window} onChange={(q) => set({ window: q })} placeholder="none" testId="window" />
                </Field>
                <Field label="Glitch filter" htmlFor="gl" error={p.errors.glitch} hint="ignore shorter pulses">
                  <TimeInput id="gl" value={f.glitch} onChange={(q) => set({ glitch: q })} placeholder="off" testId="glitch" />
                </Field>
              </div>
              <Field label={`Channels included (${chans.length - f.excluded.filter((i) => chans.some((c) => c.index === i)).length}/${chans.length})`}>
                <div className="chip-grid" data-test="channel-chips">
                  {chans.map((c) => {
                    const on = !f.excluded.includes(c.index);
                    return (
                      <button key={c.index} type="button" className={`chip ${on ? "on" : ""}`} aria-pressed={on}
                        title={c.name}
                        onClick={() => set({ excluded: on ? [...f.excluded, c.index] : f.excluded.filter((i) => i !== c.index) })}>
                        D{c.index}
                      </button>
                    );
                  })}
                </div>
                {chans.length > 0 && (
                  <div className="chip-actions">
                    <button type="button" className="link-btn" onClick={() => set({ excluded: [] })}>All</button>
                    <button type="button" className="link-btn" onClick={() => set({ excluded: chans.map((c) => c.index) })}>None</button>
                  </div>
                )}
              </Field>
            </section>

            {p.mode === "compare" && (
              <section className="well" data-test="compare-settings">
                <h3 className="well-cap">Compare</h3>
                <Field label="Match channels" hint={f.matchBy === "name"
                  ? "Same name in A and B, wherever it is wired (case and spaces ignored). The reference follows its name."
                  : "D0 with D0, D1 with D1 … — use By name if probes were moved between captures."}>
                  <Segmented label="Match channels" value={f.matchBy} testId="match-by"
                    onChange={(v) => set({ matchBy: v })}
                    options={[{ value: "number", label: "By number" }, { value: "name", label: "By name" }]} />
                </Field>
                <p className="field-hint tight">A difference is flagged when it exceeds the absolute <b>or</b> the relative limit, whichever is larger — never below 2 samples.</p>
                <div className="field-row">
                  <Field label="Delay ±" htmlFor="td" error={p.tolErrors.tolDelay} hint="Δt after the reference">
                    <TimeInput id="td" value={f.tolDelay} onChange={(q) => set({ tolDelay: q })} testId="tol-delay" />
                  </Field>
                  <Field label="or ± %" htmlFor="tdp" error={p.tolErrors.tolDelayPct}>
                    <input id="tdp" type="text" inputMode="decimal" value={f.tolDelayPct} onChange={(e) => set({ tolDelayPct: e.target.value })} />
                  </Field>
                </div>
                <div className="field-row">
                  <Field label="Pulse width ±" htmlFor="tp" error={p.tolErrors.tolPulse} hint="first and shortest pulse">
                    <TimeInput id="tp" value={f.tolPulse} onChange={(q) => set({ tolPulse: q })} testId="tol-pulse" />
                  </Field>
                  <Field label="or ± %" htmlFor="tpp" error={p.tolErrors.tolPulsePct}>
                    <input id="tpp" type="text" inputMode="decimal" value={f.tolPulsePct} onChange={(e) => set({ tolPulsePct: e.target.value })} />
                  </Field>
                </div>
                <div className="field-row">
                  <Field label="Edge count ± %" htmlFor="tc" error={p.tolErrors.tolCountPct} hint={`and at least ±${C.compare.count_abs} edges`}>
                    <input id="tc" type="text" inputMode="decimal" value={f.tolCountPct} onChange={(e) => set({ tolCountPct: e.target.value })} />
                  </Field>
                  <Field label="Time high ± %" htmlFor="tdu" error={p.tolErrors.tolDutyPct} hint="points of the span">
                    <input id="tdu" type="text" inputMode="decimal" value={f.tolDutyPct} onChange={(e) => set({ tolDutyPct: e.target.value })} />
                  </Field>
                </div>
                <Field label="Span compared after the reference" htmlFor="span" error={p.tolErrors.span}
                  hint={p.cmp?.span_s ? `in use: ${timeText(p.cmp.span_s)} (empty = as far as both captures go)` : "empty = as far as both captures go"}>
                  <TimeInput id="span" value={f.span} onChange={(q) => set({ span: q })} placeholder="all" testId="span" />
                </Field>
              </section>
            )}

            <section className="well">
              <h3 className="well-cap">Excel</h3>
              <Field label="Time unit in the workbook">
                <Segmented label="Excel time unit" value={f.exportUnit} testId="export-unit"
                  onChange={(v) => set({ exportUnit: v })}
                  options={C.units.time.map((u) => ({ value: u.label, label: u.label }))} />
              </Field>
            </section>
          </>
        )}

        {tab === "coverage" && (p.mode === "compare" ? <CompareCoverage cmp={p.cmp} /> : <Coverage result={p.result} capture={p.capture} form={f} />)}

        {tab === "app" && (
          <>
            <Updates {...p} />
            <section className="well">
              <h3 className="well-cap">Logic 2</h3>
              <dl className="evidence">
                <dt>Status</dt><dd data-test="logic2-status">{logic2Text(p.status)}</dd>
                <dt>Executable</dt><dd className="path">{p.status?.logic2.executable ?? "not found"}</dd>
              </dl>
              <p className="body-text">.sal captures are read directly — Logic 2 is not needed. Only a .sal in a layout
                Edge Bench does not know is exported through Logic 2 (the capture's notes then say so).</p>
              <div className="btn-row">
                <button className="ghost-btn" onClick={p.onBrowseLogic2}><Icon name="folder" /> Choose Logic 2…</button>
                {p.status?.logic2.configured && <button className="ghost-btn" onClick={p.onResetLogic2}>Auto-detect</button>}
              </div>
            </section>
            <section className="well" data-test="fast">
              <h3 className="well-cap">Fast indexing</h3>
              <dl className="evidence">
                <dt>Status</dt><dd data-test="fast-status">{p.fastBusy ? "Installing…" : p.status?.fast.text ?? "—"}</dd>
              </dl>
              <p className="body-text">Opening a .sal for the first time reads all of it once. With this on, that step is
                compiled for this PC's processor and runs on all its cores: about twice as fast on large captures. The
                results are the same — Edge Bench checks that at every start, and uses its own code otherwise.</p>
              <div className="btn-row">
                {p.status && (
                  <Segmented label="Fast indexing" value={p.status.fast.wanted ? "on" : "off"} testId="fast-switch"
                    onChange={(v) => p.onSetFast(v === "on")}
                    options={[{ value: "on", label: "On" }, { value: "off", label: "Off" }]} />
                )}
                {p.status?.fast.wanted && p.status.fast.ready && !p.status.fast.installed && (
                  <button className="ghost-btn" onClick={p.onInstallFast} disabled={p.fastBusy} data-test="fast-install">Install…</button>
                )}
              </div>
            </section>
            <section className="well">
              <h3 className="well-cap">Export cache</h3>
              <dl className="evidence">
                <dt>Size</dt><dd>{p.status ? `${bytes(p.status.cache_bytes)} of ${p.status.cache_max_gb} GB` : "—"}</dd>
                <dt>Folder</dt><dd className="path">{p.status?.cache_dir ?? "—"}</dd>
              </dl>
              <p className="body-text">Each .sal is unpacked once (about 1–3 bytes per edge); reopening it is instant. Oldest entries are removed above the limit.</p>
              <div className="btn-row"><button className="ghost-btn" onClick={p.onClearCache}>Clear cache</button></div>
            </section>
            <section className="well">
              <h3 className="well-cap">About</h3>
              <p className="body-text">{C.app.name} {C.app.version} — {C.app.tagline}.</p>
              <p className="body-text">Closing the browser tab leaves Edge Bench running in the background, ready to reopen. Quit stops it, and the Logic 2 it started.</p>
              <div className="btn-row"><button className="ghost-btn" onClick={p.onQuit} data-test="quit">Quit Edge Bench</button></div>
            </section>
          </>
        )}
      </div>
    </aside>
  );
}

const mb = (b: number) => `${(b / 1e6).toFixed(b < 1e7 ? 1 : 0)} MB`;

function githubText(u: UpdateInfo | null): string {
  if (!u) return "—";
  const g = u.github;
  if (!g.enabled) return "off";
  if (g.state === "checking") return `${g.repo} · checking…`;
  if (g.state === "error") return `${g.repo} · not reachable`;
  if (!g.checked) return g.repo;
  const min = Math.max(0, Math.round((Date.now() / 1000 - g.checked) / 60));
  return `${g.repo} · checked ${min < 1 ? "just now" : min < 90 ? `${min} min ago` : `${Math.round(min / 60)} h ago`}`;
}

function Updates(p: Props) {
  const u = p.update;
  const pkg = p.picked ?? u?.available ?? null;
  const last = u?.last;
  return (
    <section className="well" data-test="updates">
      <h3 className="well-cap">Updates</h3>
      <dl className="evidence">
        <dt>Installed</dt><dd data-test="update-current">{C.app.version}</dd>
        <dt>GitHub</dt><dd data-test="update-github">{githubText(u)}</dd>
        <dt>Update folder</dt><dd className="path" data-test="update-folder">{u?.folder ?? "not set"}</dd>
        {u?.previous && <><dt>Kept for rollback</dt><dd>{u.previous}</dd></>}
      </dl>
      {u?.source_checkout ? (
        <p className="body-text">This is a source folder (git). Update it with <code>git pull</code>; the launcher then
          installs changed packages and rebuilds the interface by itself.</p>
      ) : (
        <>
          {u?.error && <p className="body-text warn-text">{u.error}</p>}
          {u?.github.enabled && u.github.state === "error" && (
            <p className="body-text warn-text" data-test="update-github-error">{u.github.error}</p>
          )}
          {u?.download.state === "error" && (
            <p className="body-text warn-text" data-test="update-download-error">
              Downloading {u.download.version} failed: {(u.download.error ?? "").replace(/\.?\s*$/, ".")} Nothing was changed.</p>
          )}
          {last && !last.ok && (
            <p className="body-text warn-text" data-test="update-failed">
              The {last.kind === "rollback" ? "rollback" : "update"}{last.to ? ` to ${last.to}` : ""} failed:{" "}
              {(last.error ?? "").replace(/\.?\s*$/, ".")}{last.from ? ` ${last.from} is still installed.` : ""}</p>
          )}
          {pkg ? (
            <div className="update-card" data-test="update-available">
              <p className="body-text"><b>{C.app.name} {pkg.version}</b>{" "}
                {!pkg.newer ? `is not newer than ${C.app.version}.` : pkg.remote ? "is available on GitHub." : "is ready to install."}
                {pkg.offline ? " Offline package: no internet needed." : ""}</p>
              {pkg.notes.map((n) => (
                <div key={n.version}>
                  <p className="notes-head">What's new in {n.version}{n.date ? ` — ${n.date}` : ""}</p>
                  <ul className="cover-list">{n.items.map((it, i) => <li key={i}>{it}</li>)}</ul>
                </div>
              ))}
              {pkg.newer && u?.download.state === "downloading" && u.download.version === pkg.version ? (
                <div data-test="update-progress">
                  <p className="body-text">Downloading {pkg.version} — {mb(u.download.done)}{u.download.total ? ` of ${mb(u.download.total)}` : ""}</p>
                  <div className="progress" role="progressbar" aria-label="Download"
                    aria-valuemin={0} aria-valuemax={100} aria-valuenow={u.download.total ? Math.round(100 * u.download.done / u.download.total) : undefined}>
                    <span style={{ width: u.download.total ? `${(100 * u.download.done) / u.download.total}%` : "30%" }}
                      className={u.download.total ? "" : "indeterminate"} />
                  </div>
                  <div className="btn-row"><button className="ghost-btn" onClick={p.onCancelDownload} data-test="update-cancel">Cancel</button></div>
                </div>
              ) : pkg.newer && (
                <div className="btn-row">
                  <button className="primary-btn" onClick={() => p.onInstallUpdate(pkg)} data-test="update-install">
                    {pkg.remote ? `Download ${pkg.version} and restart` : `Install ${pkg.version} and restart`}
                  </button>
                  {pkg.remote && pkg.url && <a className="link-btn" href={pkg.url} target="_blank" rel="noreferrer">Release page</a>}
                </div>
              )}
            </div>
          ) : (u?.folder && !u.error) || u?.github.state === "done" ? (
            <p className="body-text" data-test="update-none">{C.app.name} is up to date.</p>
          ) : null}
          <div className="btn-row">
            {u?.github.enabled && (
              <button className="ghost-btn" onClick={p.onCheckUpdates} disabled={u.github.state === "checking"}
                data-test="update-check">{u.github.state === "checking" ? "Checking…" : "Check now"}</button>
            )}
            {u && (
              <Segmented label="Check GitHub for updates" value={u.github.enabled ? "on" : "off"} testId="update-github-switch"
                onChange={(v) => p.onSetGithub(v === "on")}
                options={[{ value: "on", label: "GitHub on" }, { value: "off", label: "Off" }]} />
            )}
          </div>
          <div className="btn-row">
            <button className="ghost-btn" onClick={p.onChooseUpdateFolder} data-test="update-folder-choose">
              <Icon name="folder" /> {u?.folder ? "Change folder…" : "Choose update folder…"}</button>
            {u?.folder && <button className="ghost-btn" onClick={p.onClearUpdateFolder}>Clear</button>}
            <button className="ghost-btn" onClick={p.onPickUpdate} data-test="update-file">Install from a file…</button>
          </div>
          {u?.previous && (
            <div className="btn-row">
              <button className="ghost-btn" onClick={p.onRollback} data-test="rollback">Roll back to {u.previous}</button>
            </div>
          )}
        </>
      )}
      <p className="body-text">An update checks itself before it stays; if it fails, this version is put back.
        Settings, logs and the export cache are never touched.</p>
    </section>
  );
}

export function logic2Text(s: AppStatus | null): string {
  if (!s) return "—";
  const l = s.logic2;
  if (l.mode === "own") return `Running (started by Edge Bench) · ${l.version ?? ""} · port ${l.port}`;
  if (l.mode === "user") return `Using your open Logic 2 · ${l.version ?? ""} · port ${l.port}`;
  if (!l.executable) return "Not found — not needed to read .sal";
  return "Standby — fallback for unusual .sal files";
}

function Coverage(p: { result: Result | null; capture: CaptureSummary | null; form: Form }) {
  const r = p.result;
  return (
    <>
      <section className="well">
        <h3 className="well-cap">Evaluated</h3>
        <ul className="cover-list ok">
          <li>{r?.reference?.channel === null ? `Reference: the cursor at ${timeText(r.reference.time)} in the capture (no channel)`
            : `One reference edge: ${r?.reference ? refLabel(r.reference) : "none found"}`}.</li>
          <li>On every other included channel, the first {p.form.targetEdge === "any" ? "edge (either direction)" : `${p.form.targetEdge} edge`} at or after it. An edge in the same sample counts as Δt = 0.</li>
          <li>Window: {r?.settings.window_s ? `edges later than ${timeText(r.settings.window_s)} are reported as outside` : "none"}.</li>
          <li>Glitch filter: {r?.settings.glitch_s ? `pulses shorter than ${timeText(r.settings.glitch_s)} ignored; the edge reported is where the level settled (as Logic 2's own filter shows it)` : "off — every edge counts"}.</li>
          <li>Resolution: {r?.resolution_s ? `±${timeText(r.resolution_s)} on each Δt (one sample at ${(1 / r.resolution_s / 1e6).toPrecision(3)} MS/s)` : "unknown — the file does not carry the sample rate"}.</li>
        </ul>
      </section>
      <section className="well">
        <h3 className="well-cap">Not evaluated</h3>
        <ul className="cover-list no">
          <li>Edges <em>before</em> the reference (a negative Δt). A channel that switched earlier shows its next edge.</li>
          <li>Repeated cycles — only one reference event per capture. Statistics over every cycle is the next planned mode.</li>
          <li>Analog channels and protocol analyzers in the capture.</li>
          <li>Threshold or propagation effects: times are where Logic 2 sampled the logic level.</li>
        </ul>
      </section>
      {(r?.notes.length ?? 0) > 0 && (
        <section className="well">
          <h3 className="well-cap">Notes on this capture</h3>
          <ul className="cover-list">{r!.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
        </section>
      )}
    </>
  );
}

function CompareCoverage({ cmp }: { cmp: Comparison | null }) {
  return (
    <>
      <section className="well">
        <h3 className="well-cap">Compared, per channel</h3>
        <ul className="cover-list ok">
          <li>The same measurement on both captures; each aligned on its own reference edge{cmp?.reference_a ? ` (${cmp.reference_a.name} ${cmp.reference_a.edge})` : ""}.</li>
          <li><b>Critical</b> if an edge appears or vanishes, flips direction, the level at the reference differs, or the channel starts or stops toggling.</li>
          <li><b>Changed</b> if Δt, the first pulse width, the edge count, the time spent high, or the shortest pulse moves beyond tolerance.</li>
          <li>Span: {cmp?.span_s ? `${timeText(cmp.span_s)} after the reference, as far as both captures go` : "after the reference, as far as both captures go"}.</li>
          <li>Never flagged: differences up to {C.compare.resolution_floor_samples} sample periods{cmp?.resolution_s ? ` (${timeText(cmp.resolution_s * C.compare.resolution_floor_samples)})` : ""}, because each edge is ±1 sample.</li>
        </ul>
      </section>
      <section className="well">
        <h3 className="well-cap">Not compared</h3>
        <ul className="cover-list no">
          <li>Events before the reference, and anything after the span.</li>
          <li>The order of every edge in a burst: bursts are compared by count, time high and shortest pulse, not edge by edge.</li>
          <li>Protocol content (bytes on SPI/I²C/UART) and analog levels.</li>
          <li>{cmp?.match === "name" ? "Channels are matched by name; a name found in only one capture is listed as not in both." : "Channels are matched by number (D3 with D3); switch to By name if probes moved."}</li>
        </ul>
      </section>
      {(cmp?.notes.length ?? 0) > 0 && (
        <section className="well">
          <h3 className="well-cap">Notes on this pair</h3>
          <ul className="cover-list">{cmp!.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
        </section>
      )}
    </>
  );
}

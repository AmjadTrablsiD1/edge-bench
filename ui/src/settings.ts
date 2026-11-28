// The measurement form: what the user typed (text + unit), persisted per
// browser, and its conversion to the server's Settings (seconds, validated).
import { C } from "./constants";
import { parseDecimal, unitByLabel } from "./format";
import type { EdgeKind, MatchBy, ReferenceB, Settings, Tolerance } from "./types";
import type { Quantity } from "./components/ui";

export interface Form {
  refMode: "manual" | "auto" | "cursor";
  refChannel: number | null;
  refEdge: EdgeKind;
  occurrence: string;
  searchFrom: Quantity;
  targetEdge: EdgeKind;
  window: Quantity;
  glitch: Quantity;
  excluded: number[];
  exportUnit: string;
  // comparison (A = baseline, B = new)
  tolDelay: Quantity;
  tolDelayPct: string;
  tolPulse: Quantity;
  tolPulsePct: string;
  tolCountPct: string;
  tolDutyPct: string;
  span: Quantity;
  matchBy: MatchBy;
  cursors: Record<string, Quantity>;   // cursor reference: per capture (file path), time in capture
  // Compare: B's reference -- the same as A's (by number or name), or its own
  refBSame: boolean;
  refBMode: "manual" | "auto" | "cursor";
  refBChannel: number | null;          // a channel number in B
  refBEdge: EdgeKind;
  refBOccurrence: string;
  refBSearchFrom: Quantity;
}

const KEY = `${C.ui.storage_prefix}.form.v2`;
/** 1e-8 / 1e-9 is 9.999999999999998 in floating point; show "10". */
const clean = (v: number) => String(+v.toPrecision(6));

export const DEFAULT_FORM: Form = {
  refMode: C.measure.default_ref_mode as Form["refMode"],
  refChannel: null,
  refEdge: C.measure.default_ref_edge as EdgeKind,
  occurrence: String(C.measure.default_occurrence),
  searchFrom: { text: "", unit: "ms" },
  targetEdge: C.measure.default_target_edge as EdgeKind,
  window: { text: "", unit: "µs" },
  glitch: { text: "", unit: "ns" },
  excluded: [],
  exportUnit: C.units.default_export_unit,
  tolDelay: { text: clean(C.compare.time_abs_s / 1e-6), unit: "µs" },
  tolDelayPct: clean(C.compare.time_rel * 100),
  tolPulse: { text: clean(C.compare.pulse_abs_s / 1e-9), unit: "ns" },
  tolPulsePct: clean(C.compare.pulse_rel * 100),
  tolCountPct: clean(C.compare.count_rel * 100),
  tolDutyPct: clean(C.compare.duty_abs * 100),
  span: { text: "", unit: "ms" },
  matchBy: C.compare.default_match as MatchBy,
  cursors: {},
  refBSame: true,
  refBMode: "manual",
  refBChannel: null,
  refBEdge: C.measure.default_ref_edge as EdgeKind,
  refBOccurrence: String(C.measure.default_occurrence),
  refBSearchFrom: { text: "", unit: "ms" },
};

export function loadForm(): Form {
  try {
    const raw = localStorage.getItem(KEY);
    if (raw) return { ...DEFAULT_FORM, ...JSON.parse(raw) };
  } catch { /* storage blocked */ }
  return DEFAULT_FORM;
}

export function saveForm(f: Form): void {
  try { localStorage.setItem(KEY, JSON.stringify(f)); } catch { /* storage blocked */ }
}

export type FormErrors = Partial<Record<"occurrence" | "searchFrom" | "window" | "glitch" | "refChannel" | "cursor" | "cursorB"
  | "refBChannel" | "refBOccurrence" | "refBSearchFrom", string>>;

function seconds(q: Quantity): number | null {
  const v = parseDecimal(q.text);
  if (v === null) return null;
  return v * unitByLabel(q.unit).scale;
}

/** The cursor placed on this capture, in seconds: null if none, NaN if the text is not a number. */
export function cursorSeconds(f: Form, path: string | null | undefined): number | null {
  const q = path ? f.cursors[path] : undefined;
  return q ? seconds(q) : null;
}

/** A cursor time as the form keeps it: in `unit`, with every digit a sample needs. */
export function cursorQuantity(t: number, unit: string): Quantity {
  return { text: String(+(t / unitByLabel(unit).scale).toPrecision(12)), unit };
}

/** Form -> Settings, or the per-field reasons it cannot be.  `cursorPath`: the
 *  capture whose cursor a cursor reference uses (in Compare: A's). */
export function toSettings(f: Form, cursorPath: string | null = null): { settings: Settings | null; errors: FormErrors } {
  const errors: FormErrors = {};
  const occ = Number(f.occurrence.trim());
  if (f.refMode === "manual" && (!Number.isInteger(occ) || occ < 1 || occ > C.measure.max_occurrence))
    errors.occurrence = `Whole number, 1 or more.`;
  const from = seconds(f.searchFrom);
  if (Number.isNaN(from)) errors.searchFrom = "Not a number.";
  const win = seconds(f.window);
  if (Number.isNaN(win)) errors.window = "Not a number.";
  else if (win !== null && win <= 0) errors.window = "Must be more than 0, or empty for no window.";
  const gl = seconds(f.glitch);
  if (Number.isNaN(gl)) errors.glitch = "Not a number.";
  else if (gl !== null && gl < 0) errors.glitch = "Cannot be negative.";
  if (f.refMode === "manual" && f.refChannel === null) errors.refChannel = "Choose a reference channel.";
  const cursor = f.refMode === "cursor" ? cursorSeconds(f, cursorPath) : null;
  if (f.refMode === "cursor" && cursor === null) errors.cursor = "Double-click the waveform to place the cursor, or type its time.";
  else if (Number.isNaN(cursor)) errors.cursor = "Not a number.";
  if (Object.keys(errors).length) return { settings: null, errors };
  return {
    errors,
    settings: {
      ref_mode: f.refMode,
      ref_channel: f.refMode === "manual" ? f.refChannel : null,
      ref_edge: f.refEdge,
      occurrence: f.refMode === "manual" ? occ : 1,
      search_from_s: from,
      target_edge: f.targetEdge,
      window_s: win,
      glitch_s: gl ?? 0,
      excluded: f.excluded,
      cursor_s: f.refMode === "cursor" ? cursor : null,
    },
  };
}

/** Compare: what B is measured from.  Same as A: no reference_b (and B's cursor, if A uses a cursor);
 *  its own: every reference setting, channel numbers as in B. */
export function toReferenceB(f: Form, pathB: string | null): {
  reference_b: ReferenceB | null; cursor_b_s: number | null; errors: FormErrors;
} {
  const errors: FormErrors = {};
  const mode = f.refBSame ? f.refMode : f.refBMode;
  const cursor = mode === "cursor" ? cursorSeconds(f, pathB) : null;
  if (Number.isNaN(cursor)) errors.cursorB = "Not a number.";
  if (f.refBSame) {
    return { reference_b: null, cursor_b_s: cursor !== null && !Number.isNaN(cursor) ? cursor : null, errors };
  }
  if (mode === "cursor" && cursor === null) errors.cursorB = "Place B's cursor (double-click B's waveform in Measure) or type its time.";
  if (mode === "manual" && f.refBChannel === null) errors.refBChannel = "Choose B's reference channel.";
  const occ = Number(f.refBOccurrence.trim());
  if (mode === "manual" && (!Number.isInteger(occ) || occ < 1 || occ > C.measure.max_occurrence))
    errors.refBOccurrence = "Whole number, 1 or more.";
  const from = seconds(f.refBSearchFrom);
  if (Number.isNaN(from)) errors.refBSearchFrom = "Not a number.";
  if (Object.keys(errors).length) return { reference_b: null, cursor_b_s: null, errors };
  return {
    errors, cursor_b_s: null,
    reference_b: {
      ref_mode: mode,
      ref_channel: mode === "manual" ? f.refBChannel : null,
      ref_edge: f.refBEdge,
      occurrence: mode === "manual" ? occ : 1,
      search_from_s: mode === "cursor" ? null : from,
      cursor_s: mode === "cursor" ? cursor : null,
    },
  };
}

export type ToleranceErrors = Partial<Record<"tolDelay" | "tolDelayPct" | "tolPulse" | "tolPulsePct" | "tolCountPct" | "tolDutyPct" | "span", string>>;

function nonNeg(v: number | null, err: ToleranceErrors, key: keyof ToleranceErrors, fallback: number): number {
  if (v === null) return fallback;
  if (Number.isNaN(v)) { err[key] = "Not a number."; return fallback; }
  if (v < 0) { err[key] = "Cannot be negative."; return fallback; }
  return v;
}

/** Comparison limits from the form; empty fields fall back to constants.json. */
export function toTolerance(f: Form): { tolerance: Tolerance | null; span_s: number | null; errors: ToleranceErrors } {
  const e: ToleranceErrors = {};
  const pct = (t: string) => { const v = parseDecimal(t); return v === null || Number.isNaN(v) ? v : v / 100; };
  const tolerance: Tolerance = {
    time_abs_s: nonNeg(seconds(f.tolDelay), e, "tolDelay", C.compare.time_abs_s),
    time_rel: nonNeg(pct(f.tolDelayPct), e, "tolDelayPct", C.compare.time_rel),
    pulse_abs_s: nonNeg(seconds(f.tolPulse), e, "tolPulse", C.compare.pulse_abs_s),
    pulse_rel: nonNeg(pct(f.tolPulsePct), e, "tolPulsePct", C.compare.pulse_rel),
    count_abs: C.compare.count_abs,
    count_rel: nonNeg(pct(f.tolCountPct), e, "tolCountPct", C.compare.count_rel),
    duty_abs: nonNeg(pct(f.tolDutyPct), e, "tolDutyPct", C.compare.duty_abs),
  };
  let span = seconds(f.span);
  if (span !== null && (Number.isNaN(span) || span <= 0)) { e.span = "Must be more than 0, or empty for all of it."; span = null; }
  return { tolerance: Object.keys(e).length ? null : tolerance, span_s: span, errors: e };
}

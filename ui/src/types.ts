export type EdgeKind = "rising" | "falling" | "any";

export interface ChannelSummary { index: number; name: string; edges: number }

export interface CaptureSummary {
  source: "sal" | "binary" | "csv";
  device: string | null;
  sample_rate: number | null;
  resolution_s: number | null;
  format_version: number | null;
  via: string | null;           // "logic2-export": a .sal the direct reader did not know
  begin: number;
  end: number;
  channels: ChannelSummary[];
  notes: string[];
}

export interface FileEntry {
  id: number;
  path: string;
  name: string;
  kind: string;
  status: "queued" | "loading" | "ready" | "error";
  step: string;
  error: string | null;
  meta: { device?: string; sample_rate?: number; digital?: number[]; names?: Record<string, string> };
  load_s: number | null;
  capture?: CaptureSummary;
}

export interface Settings {
  ref_mode: "manual" | "auto" | "cursor";
  ref_channel: number | null;
  ref_edge: EdgeKind;
  occurrence: number;
  search_from_s: number | null;
  target_edge: EdgeKind;
  window_s: number | null;
  glitch_s: number;
  excluded: number[];
  cursor_s: number | null;      // ref_mode "cursor": time in capture
}

export interface Reference {
  channel: number | null;       // null: the cursor
  name: string; edge: "rising" | "falling" | "cursor";
  time: number; first_cross: number; occurrence: number;
}

export interface ChannelResult {
  index: number; name: string;
  status: "ok" | "no_edge" | "out_of_window" | "reference" | "excluded" | "no_data";
  edge: "rising" | "falling" | null;
  time: number | null; dt: number | null; bounce: number | null; next_dt: number | null;
  level_at_ref: number | null; edges_total: number;
}

export interface Result {
  file: string;
  reference: Reference | null;
  channels: ChannelResult[];
  resolution_s: number | null;
  settings: Settings;
  notes: string[];
  status_labels: Record<string, string>;
  compute_s: number;
}

export interface WaveSegment {
  mode: "exact" | "buckets";
  begin: number; end: number;
  level?: number; times?: number[];
  levels?: number[]; counts?: number[];
}
export interface WaveChannel { index: number; name: string; segments: WaveSegment[] }
export interface Wave { t0: number; t1: number; px: number; channels: WaveChannel[] }

export interface UpdateNotes { version: string; date: string; items: string[] }
export interface UpdatePackage {
  source: string; name: string; version: string; offline: boolean; newer: boolean; notes: UpdateNotes[];
  remote?: boolean;             // a GitHub release: downloaded when installed
  url?: string;
}
export interface UpdateInfo {
  current: string; folder: string | null; available: UpdatePackage | null; error: string | null;
  source_checkout: boolean; previous: string | null;
  last: { ok: boolean; kind: "update" | "rollback"; from: string | null; to: string | null;
          error: string | null; time: number } | null;
  github: { enabled: boolean; repo: string; url: string; state: "off" | "idle" | "checking" | "done" | "error";
            error: string | null; checked: number | null };
  download: { state: "idle" | "downloading" | "installing" | "error"; version: string | null;
              done: number; total: number | null; error: string | null };
}

export interface AppStatus {
  logic2: { mode: string; port: number | null; version: string | null; executable: string | null;
            configured: string | null; user_port_open: boolean };
  platform: string; cache_bytes: number; cache_dir: string; cache_max_gb: number;
  fast: FastStatus;
}

/** Compiled indexing of .sal captures (optional; app/readers/sal_fast.py). */
export interface FastStatus {
  wanted: boolean;              // the user's switch
  ready: boolean;               // loading (or compiling) is over
  active: boolean;              // in use
  installed: boolean;
  text: string;
  load_s: number | null;
}

export type MatchBy = "number" | "name";

export type Verdict = "same" | "changed" | "critical" | "excluded" | "missing";

export interface Metrics {
  status: ChannelResult["status"];
  dt: number | null; edge: "rising" | "falling" | null; level_at_ref: number | null;
  first_pulse: number | null; edges: number | null; duty: number | null; min_pulse: number | null;
}

export interface CompareRow {
  index: number; index_b: number | null; name_a: string | null; name_b: string | null; verdict: Verdict;
  a: Metrics | null; b: Metrics | null;
  reasons: { metric: string; severity: "changed" | "critical"; text: string }[];
  dt_delta: number | null;
  dt_limit: number | null;      // the most Δt may move and still match
  dt_matched: boolean | null;   // null: no edge in either capture
}

/** Channel i to channel j: the delay between them in A and in B (row ids). */
export interface ChannelPair {
  i: number; j: number; name_i: string; name_j: string;
  delay_a: number; delay_b: number; delta: number; limit: number; matched: boolean;
}

/** Td<k>: from event k to event k+1 in A's order (events sorted by Δt), A against B. */
export interface SeqStep {
  k: number; i: number | null; j: number; name_i: string; name_j: string;
  td_a: number; td_b: number | null; delta: number | null; limit: number; matched: boolean; swapped: boolean;
}

export interface Outcome {
  matched: boolean; headline: "MATCH" | "NOT MATCHED";
  channels: { matched: number; compared: number };
  pairs: { matched: number; compared: number };
  steps: { matched: number; compared: number };
  other: number; missing: number; reference_shift: number | null;
  reasons: string[];
}

/** B's own reference (compare.REF_FIELDS); channel numbers as in B. */
export interface ReferenceB {
  ref_mode: "manual" | "auto" | "cursor"; ref_channel: number | null; ref_edge: EdgeKind;
  occurrence: number; search_from_s: number | null; cursor_s: number | null;
}

export interface Tolerance {
  time_abs_s: number; time_rel: number; pulse_abs_s: number; pulse_rel: number;
  count_abs: number; count_rel: number; duty_abs: number;
}

export interface Comparison {
  file_a: string; file_b: string;
  reference_a: Reference | null; reference_b: Reference | null;
  span_s: number | null; resolution_s: number | null;
  tolerance: Tolerance; settings: Settings; match: MatchBy;
  rows: CompareRow[];
  summary: Record<Verdict, number>;
  notes: string[];
  verdict_labels: Record<Verdict, string>;
  status_labels: Record<string, string>;
  compute_s: number;
  activity: boolean;            // false: only the measured edges are compared so far
  pairs: ChannelPair[];
  steps: SeqStep[];
  sequence: { start: string | null; order_a: number[]; order_b: number[]; extra_b: number[]; swapped: [number, number][] };
  outcome: Outcome;
  settings_b: Settings | null;
}

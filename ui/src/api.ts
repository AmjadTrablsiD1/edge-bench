// Thin fetch wrappers.  Errors become one readable sentence (the server's
// `detail`), never a stack trace in the UI.
import { API } from "./constants";
import type { AppStatus, Comparison, FileEntry, MatchBy, ReferenceB, Result, Settings, Tolerance, UpdateInfo, UpdatePackage, Wave } from "./types";

export class ApiError extends Error {}
export class ServerGone extends ApiError {}     // no answer at all, as opposed to an error reply

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  let r: Response;
  try {
    r = await fetch(API(path), {
      ...init,
      headers: init?.body ? { "Content-Type": "application/json" } : undefined,
    });
  } catch (e) {
    if ((e as Error).name === "AbortError") throw e;
    throw new ServerGone("Edge Bench's server is not answering. Restart the app from its shortcut.");
  }
  if (!r.ok) {
    let msg = `${r.status} ${r.statusText}`;
    try {
      const body = await r.json();
      if (body?.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch { /* not JSON */ }
    throw new ApiError(msg);
  }
  return r.json() as Promise<T>;
}

const post = <T>(path: string, body: unknown, signal?: AbortSignal) =>
  call<T>(path, { method: "POST", body: JSON.stringify(body), signal });

export const api = {
  whoami: () => call<{ pid: number }>("whoami"),
  status: () => call<AppStatus>("status"),
  files: () => call<{ files: FileEntry[] }>("files"),
  add: (paths: string[]) => post<{ added: FileEntry[] }>("files", { paths }),
  remove: (id: number) => call<{ ok: boolean }>(`files/${id}`, { method: "DELETE" }),
  retry: (id: number) => post<FileEntry>(`files/${id}/retry`, {}),
  measure: (file_id: number, settings: Settings, signal?: AbortSignal) =>
    post<Result>("measure", { file_id, settings }, signal),
  waveform: (file_id: number, t0: number, t1: number, px: number, signal?: AbortSignal) =>
    call<Wave>(`waveform?file_id=${file_id}&t0=${t0}&t1=${t1}&px=${Math.round(px)}`, { signal }),
  dialog: (kind: "files" | "folder" | "save" | "exe" | "zip", initial?: string, name?: string) =>
    post<{ paths: string[] }>("dialog", { kind, initial, name }),
  // cursors: each capture's own cursor (seconds), for the cursor reference
  export: (file_ids: number[], settings: Settings, unit: string, path: string, cursors: Record<number, number> = {}) =>
    post<{ path: string; captures: number; skipped: string[] }>("export", { file_ids, settings, unit, path, cursors }),
  reveal: (path: string) => post<{ ok: boolean }>("reveal", { path }),
  setLogic2: (path: string | null) => post<AppStatus["logic2"]>("settings/logic2", { path }),
  // activity=false: the measured edges only (instant); true adds edge counts, time high, shortest pulse
  compare: (a_id: number, b_id: number, settings: Settings, tolerance: Tolerance, span_s: number | null, match: MatchBy,
            activity = true, cursor_b_s: number | null = null, reference_b: ReferenceB | null = null) =>
    post<Comparison>("compare", { a_id, b_id, settings, tolerance, span_s, match, activity, cursor_b_s, reference_b }),
  exportCompare: (a_id: number, b_id: number, settings: Settings, tolerance: Tolerance, span_s: number | null, match: MatchBy, unit: string, path: string,
                  cursor_b_s: number | null = null, reference_b: ReferenceB | null = null) =>
    post<{ path: string; captures: number; skipped: string[] }>("export/compare", { a_id, b_id, settings, tolerance, span_s, match, unit, path, cursor_b_s, reference_b }),
  quit: () => post<{ ok: boolean }>("quit", {}),
  update: () => call<UpdateInfo>("update"),
  setUpdateFolder: (path: string | null) => post<UpdateInfo>("update/folder", { path }),
  inspectUpdate: (path: string) => post<UpdatePackage>("update/inspect", { path }),
  installUpdate: (path: string) => post<{ version: string }>("update/install", { path }),
  rollback: () => post<{ version: string }>("update/rollback", {}),
  checkUpdates: () => post<UpdateInfo>("update/check", {}),
  setGithub: (enabled: boolean) => post<UpdateInfo>("update/github", { enabled }),
  downloadUpdate: (version: string) => post<UpdateInfo>("update/download", { version }),
  cancelDownload: () => post<UpdateInfo>("update/cancel", {}),
  setFast: (enabled: boolean) => post<AppStatus["fast"]>("settings/fast", { enabled }),
  installFast: () => post<AppStatus["fast"]>("fast/install", {}),
  clearCache: () => post<{ cache_bytes: number }>("cache/clear", {}),
};

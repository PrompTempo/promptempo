// Typed client for the local `pt ui` server (docs/data-contract.md, "Live API").
import type { AccountRow, Insights, Payload, Org } from "../types";
import { devMock } from "./devMock";

const TOKEN_KEY = "promptempo-token";

export type Mode = "static" | "live" | "dev";

export function detectMode(): Mode {
  if (window.__PT_DATA__ || window.__PT_MODE__ === "static") return "static";
  if (import.meta.env.DEV) return "dev";
  return "live";
}

/** Read ?token= once (from the real query string or the hash's), keep it in sessionStorage, strip it from the URL. */
export function captureToken(): void {
  try {
    const url = new URL(window.location.href);
    let token = url.searchParams.get("token");
    let changed = false;
    if (token) {
      url.searchParams.delete("token");
      changed = true;
    }
    const hash = url.hash;
    const qi = hash.indexOf("?");
    if (qi >= 0) {
      const hp = new URLSearchParams(hash.slice(qi + 1));
      const ht = hp.get("token");
      if (ht) {
        token = token || ht;
        hp.delete("token");
        const rest = hp.toString();
        url.hash = hash.slice(0, qi) + (rest ? "?" + rest : "");
        changed = true;
      }
    }
    if (token) sessionStorage.setItem(TOKEN_KEY, token);
    if (changed) window.history.replaceState(null, "", url.toString());
  } catch {
    /* storage blocked: requests will fail with a friendly auth message */
  }
}

function token(): string {
  try {
    return sessionStorage.getItem(TOKEN_KEY) || "";
  } catch {
    return "";
  }
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status = 0) {
    super(message);
    this.status = status;
  }
}

function friendly(status: number, detail: string): string {
  if (status === 401 || status === 403)
    return "The dashboard's access token is missing or expired. Close this tab and run `pt ui` again.";
  if (status === 404) return "This version of the local server doesn't support that action yet.";
  if (status >= 500) return `The local server hit an error${detail ? `: ${detail}` : "."}`;
  return detail || `Request failed (HTTP ${status}).`;
}

async function request(method: string, path: string, body?: unknown): Promise<Response> {
  if (import.meta.env.DEV && !window.__PT_DATA__) {
    const mocked = await devMock(method, path);
    if (mocked) return mocked;
  }
  let res: Response;
  try {
    res = await fetch(path, {
      method,
      headers: { "X-PT-Token": token(), ...(body !== undefined ? { "Content-Type": "application/json" } : {}) },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      cache: "no-store",
    });
  } catch {
    throw new ApiError("Can't reach the local Promptempo server. Is `pt ui` still running?");
  }
  if (!res.ok) {
    let detail = "";
    try {
      const j = await res.clone().json();
      detail = j.error || j.detail || j.reason || "";
    } catch {
      try { detail = (await res.text()).slice(0, 200); } catch { /* ignore */ }
    }
    throw new ApiError(friendly(res.status, detail), res.status);
  }
  return res;
}

async function json<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await request(method, path, body);
  try {
    return (await res.json()) as T;
  } catch {
    throw new ApiError("The local server sent a reply this dashboard couldn't read.");
  }
}

interface CollectResult {
  run: number; files_seen: number; files_read: number; new_usage: number; new_msgs: number;
  new_calls: number; new_sessions: number; new_cost: number; total_cost: number; error: string | null | false;
}
export interface PosterTemplate { id: string; name: string; description: string; width: number; height: number }
export interface SignIn { state: "none" | "starting" | "waiting" | "done" | "failed"; code?: string; link?: string; error?: string; approved?: boolean; device?: string }
export interface PublishPreview {
  personal?: string; handle: string; crew: string | null; site: string; type: string | null; level: number | null; cost: number | null;
  tokens: number; prompts: number; also: string[]; left_out: string[]; parts: string[];
}
interface AccountInfo {
  mode: string; server: string | null; site: string | null; signed_in: boolean; org: Org | null; company_key?: boolean;
  sync: { enabled?: boolean; last?: string | null }; published?: string | null; key?: string;
}
export interface SyncResult {
  ok: boolean; records: number;
  detail: { company: string; days: number; rows: number; from: string | null; to: string | null; encrypted: boolean };
}
interface PosterParams { template: string; range: string; theme: "light" | "dark"; handle?: string }
export interface ShareKit { text: string; url: string | null; links: Record<string, string> }
export interface UpdateStatus {
  version: string; state: "unreleased" | "offline" | "ready" | "newer" | "current" | "installed";
  text: string; command?: string; can_install?: boolean; newest?: string | null;
}
export interface AccountChange { name?: string | null; plan_usd_month?: number | null; share?: boolean; sync?: boolean }

export const api = {
  insights: (from: string, to: string) => json<Insights>("GET", `/api/insights?from=${from}&to=${to}`),
  kit: (range: string) => json<ShareKit>("GET", `/api/share/kit?range=${range}`),
  changeAccount: (id: string, change: AccountChange) => json<{ ok: boolean; accounts: AccountRow[] }>("POST", "/api/accounts", { id, ...change }),
  data: () => json<Payload>("GET", "/api/data"),
  collect: () => json<CollectResult>("POST", "/api/collect", {}),
  setConfig: (key: string, value: unknown) => json<{ ok: boolean }>("POST", "/api/config", { key, value }),
  posterTemplates: () => json<PosterTemplate[]>("GET", "/api/poster/templates"),
  poster: async (p: PosterParams): Promise<Blob> => {
    const q = new URLSearchParams();
    for (const [k, v] of Object.entries(p)) if (v) q.set(k, String(v));
    const res = await request("GET", "/api/poster?" + q.toString());
    return res.blob();
  },
  signIn: (server: string) => json<SignIn>("POST", "/api/login", { server }),
  signInState: () => json<SignIn>("GET", "/api/login"),
  look: (handle: string, realName: boolean) => json<PublishPreview>("GET", "/api/publish?" + new URLSearchParams({ handle, ...(realName ? { real_name: "1" } : {}) })),
  publish: (handle: string, agreed: string[], realName: boolean) => json<{ url: string; rank?: number; of?: number }>("POST", "/api/publish", { handle, agreed, real_name: realName }),
  unpublish: () => json<{ handle: string }>("POST", "/api/unpublish", {}),
  account: () => json<AccountInfo>("GET", "/api/account"),
  update: () => json<UpdateStatus>("GET", "/api/update"),
  checkUpdate: () => json<UpdateStatus>("POST", "/api/update", {}),
  installUpdate: () => json<UpdateStatus>("POST", "/api/update/install", {}),
  sync: (dryRun: boolean) => json<SyncResult>("POST", "/api/sync", { dry_run: dryRun }),
};

export const errMsg = (e: unknown) => (e instanceof Error ? e.message : String(e));

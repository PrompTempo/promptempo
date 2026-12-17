// Payload types for data contract v1 (docs/data-contract.md). Rows are positional tuples.

export interface Tool {
  id: string;
  name: string;
  vendor: string;
  token_data: boolean;
  experimental: boolean;
  slot: number;
}

export interface Model {
  id: string;
  label: string;
  tool: number;
  priced: string;
}

// [d, tool, model, project, auth, device, cost, responses, input_tok, output_tok, cache_read_tok,
//  cache_write_tok, cost_input, cost_output, cost_cache_read, cost_cache_write]
export type FactRow = number[];
export const F = {
  d: 0, t: 1, m: 2, p: 3, a: 4, dv: 5, cost: 6, n: 7, inp: 8, out: 9, cr: 10, cw: 11,
  ci: 12, co: 13, ccr: 14, ccw: 15,
} as const;

// [d, hour, tool, device, cost, responses, output_tok, prompts, replies, prompt_chars]
export type HourlyRow = number[];
export const HR = { d: 0, h: 1, t: 2, dv: 3, cost: 4, resp: 5, out: 6, prompts: 7, replies: 8, chars: 9 } as const;

// [d, tool, name, count]
export type CallRow = [number, number, number, number];

// [session, ts_epoch_seconds, model, input_tok, output_tok, cache_read_tok, cache_write_tok, cost,
//  1-hour part of the cache writes?, 1 if fast?] (the last two are left out when zero)
export type UsageRow = number[];
export const SU = { s: 0, ts: 1, m: 2, inp: 3, out: 4, cr: 5, cw: 6, cost: 7, cw1: 8, fast: 9 } as const;

export interface Session {
  tool: number;
  sid: string;
  device: number;
  title: string | null;
  project: string | null;
  path: string | null;
  auth: string | null;
  acct: number; // index into accounts
  first: string | null;
  last: string | null;
  firstd: string | null;
  lastd: string | null;
  hours: number;
  n: number;
  prompts: number;
  replies: number;
  tc: number;
  cost: number;
  enc: boolean;
  gone: boolean;
  calls: [number, number][];
}

export interface Run {
  id: number;
  at: string;
  ts: number;
  dur: number;
  device: string;
  seen: number;
  read: number;
  skipped: number;
  missing: number;
  bytes: number;
  nu: number;
  nm: number;
  ns: number;
  nc: number;
  cost: number;
  total: number;
  tools: Record<string, number>;
  err: boolean | string;
}

export interface Coverage {
  tool: number;
  sessions: number;
  msgs: number;
  usage: number;
  calls: number;
  files: number;
  missing: number;
}

export interface SourceRoot {
  path: string;
  exists: boolean;
  files: number;
  device: string | null;
  label: string;
}

export interface Source {
  tool: string;
  name: string;
  found: boolean;
  experimental: boolean;
  token_data: boolean;
  note: string;
  roots: SourceRoot[];
}

export interface PricedModel {
  model: string;
  tool: number;
  key: string | null;
  how: string;
  source: string;
  input?: number | null;
  output?: number | null;
  cache_read?: number | null;
  cache_write?: number | null;
}

export interface Endpoint {
  name: string;
  url: string;
  format: string;
  enabled: boolean;
}

export interface Pricing {
  status: Record<string, string>;
  unpriced: [string, number][];
  models: PricedModel[];
  endpoints: Endpoint[];
  overrides: Record<string, Record<string, number>>;
}

export interface AccountRow {
  id: string; label: string; named: boolean; tools: string[]; sessions: number; tokens: number; cost: number; cost_30d: number;
  last: number | null; plan_usd_month: number | null; share: boolean; sync: boolean;
}

// ---- vibe type, level, badges (src/promptempo/insights.py) ----
export interface Axis { id: string; letter: string; name: string; hi: string; lo: string; value: number | null; lean: number; what: string; known: boolean; icon: string }
export interface Persona { code: string; name: string; line: string; icon: string; axes: Axis[] }
export interface Badge {
  id: string; name: string; icon: string; what: string; unit: string; value: number; tier: number; tier_name: string | null;
  on: string | null; next: number | null; steps: number[];
}
export interface Quest { id: string; name: string; what: string; icon: string; goal: number; unit: string; value: number; progress: number; done: boolean }
export interface Insights {
  period: {
    from: string; to: string; prompts: number; sessions: number; tool_calls: number; responses: number; tokens: number; output: number; cost: number;
    active_days: number; hours: number[]; grid: number[][]; median_prompt: number | null; cache_hit_rate: number | null; agent_hours: number;
  };
  persona: Persona | null;
  traits: { id: string; name: string; detail: string }[];
  records: { id: string; label: string; value: number; unit: string; on: string | null }[];
  equivalents: { words: number; novels: number; reading_days: number; typed_pages: number };
  level: { n: number; rank: string; cost: number; from: number; next_at: number; progress: number; days_left: number | null; next_rank: { name: string; level: number; at: number } | null };
  quests: { ends_in: number; list: Quest[] };
  closest: string[];
  streak: { current: number; longest: number; longest_end: string | null; active_today: boolean };
  achievements: Badge[];
  badges: number; badges_total: number;
  since: string | null;
  tools_used: string[];
  plan: { usd_month: number; value_30d: number; leverage: number } | null;
}
export interface VibeType { code: string; name: string; line: string; icon: string }
export interface AxisDef { id: string; hi: string; lo: string; cut: number; max: number; hi_name: string; lo_name: string; what: string; hi_icon: string; lo_icon: string }

export interface Org { id: string; name: string; role: string; status: string }

export type PrivacyKey =
  | "store_titles" | "store_projects" | "store_project_paths"
  | "store_prompt_lengths" | "store_tool_names" | "store_auth_fingerprints" | "offline";

export interface Payload {
  contract: number;
  app: { name: string; display: string; version: string; tagline: string };
  generated: string;
  generated_ts: number;
  today: string;
  device: string;
  tools: Tool[];
  devices: string[];
  days: string[];
  facts: FactRow[];
  hourly: HourlyRow[];
  calls: CallRow[];
  names: string[];
  projects: string[];
  auths: string[];
  models: Model[];
  sessions: Session[];
  session_usage: UsageRow[];
  prompts: [number, number, number | null][]; // [session, ts, characters]
  session_calls: [number, number, number, number, number, number][]; // [session, d, model, account, calls, edits]
  account_changes: [number, number, number][]; // [session, from_ts, account]
  what_if: { edges: number[]; fast: number; models: { id: string; label: string; rates: number[][] }[] };
  unattended: [number, number, number][]; // [session, start_ts, seconds]
  accounts: AccountRow[];
  insights: { all: Insights; month: Insights };
  types: VibeType[];
  game: { axes: AxisDef[]; ranks: { level: number; name: string; at: number; icon: string; color: string }[]; tiers: string[]; min_prompts: number; idle: number; night_hours: number[]; long_session: number };
  runs: Run[];
  coverage: Coverage[];
  sources: Source[];
  pricing: Pricing;
  privacy: Record<PrivacyKey, boolean>;
  share: {
    handle: string | null; endpoint: string | null; crew: string | null; include: Record<string, boolean>; agreed: string[] | null;
    published: { url: string; handle: string; endpoint: string; at: number; rank?: number | null; of?: number | null } | null;
  };
  account: { mode: string; server: string | null; org: Org | null };
  sync: { enabled: boolean; last: string | null };
  storage: { db: string; db_size: number; config: string; data_dir: string };
}

declare global {
  interface Window {
    __PT_DATA__?: Payload;
    __PT_MODE__?: string;
  }
}

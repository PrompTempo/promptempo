// Derived structures: per-day arrays, months, colors, and the aggregate for the selected range.
import type { FactRow, HourlyRow, Payload, Session } from "../types";
import { F, HR } from "../types";
import type { MetricKey } from "../lib/format";
import { fmtDay, monthName, parseDay, shortDay } from "../lib/format";

export interface Month { key: string; s: number; e: number }

export interface Base {
  ND: number;
  NT: number;
  toolColor: string[];
  modelColor: string[];
  modelOrder: number[]; // model indices by all-time cost, desc (fixed for the payload)
  months: Month[];
  dayIndex: Map<string, number>;
  priced: Set<number>; // tools that have priced usage
  usageBySession: Map<number, number[][]>;
  dayStart: Float64Array; // epoch seconds at local midnight of each day
  dayOf: (ts: number) => number;
  rates: ({ input: number; read: number } | null)[]; // list price per million tokens, by model index
}

const SLOT = (k: number) => `var(--s${(k % 8) + 1})`;
// Model colors: fixed by all-time cost rank in this payload so filters never repaint a model.
const MODEL_SLOTS = [0, 1, 2, 3, 4, 6, 7, 5];

export function buildBase(D: Payload): Base {
  const ND = D.days.length, NT = D.tools.length;
  const toolColor = D.tools.map((t, i) => SLOT(typeof t.slot === "number" ? t.slot : i));
  const mc = new Float64Array(D.models.length);
  for (const f of D.facts) mc[f[F.m]] += f[F.cost];
  const modelOrder = [...mc.keys()].sort((a, b) => mc[b] - mc[a]);
  const modelColor = new Array<string>(D.models.length).fill("var(--other)");
  modelOrder.slice(0, MODEL_SLOTS.length - 1).forEach((m, i) => (modelColor[m] = SLOT(MODEL_SLOTS[i])));
  const months: Month[] = [];
  let cur = "";
  D.days.forEach((d, i) => {
    const k = d.slice(0, 7);
    if (k !== cur) { months.push({ key: k, s: i, e: i }); cur = k; } else months[months.length - 1].e = i;
  });
  const dayIndex = new Map(D.days.map((d, i) => [d, i] as [string, number]));
  const priced = new Set(D.facts.map((f) => f[F.t]));
  let usageCache: Map<number, number[][]> | null = null;
  const dayStart = Float64Array.from(D.days, (d) => parseDay(d).getTime() / 1000);
  const dayOf = (ts: number) => {
    let lo = 0, hi = ND - 1;
    while (lo < hi) { const mid = (lo + hi + 1) >> 1; if (dayStart[mid] <= ts) lo = mid; else hi = mid - 1; }
    return lo;
  };
  const price = new Map(D.pricing.models.map((m) => [m.model + "|" + m.tool, m]));
  const rates = D.models.map((m) => {
    const p = price.get(m.id + "|" + m.tool);
    return p && p.input ? { input: p.input, read: p.cache_read ?? p.input * 0.1 } : null;
  });
  return {
    ND, NT, toolColor, modelColor, modelOrder, months, dayIndex, priced, dayStart, dayOf, rates,
    get usageBySession() {
      if (!usageCache) {
        usageCache = new Map();
        for (const r of D.session_usage) {
          const a = usageCache.get(r[0]);
          if (a) a.push(r); else usageCache.set(r[0], [r]);
        }
        for (const a of usageCache.values()) a.sort((x, y) => x[1] - y[1]);
      }
      return usageCache;
    },
  };
}

// ---------- filters ----------
export type RangeKind = "7d" | "30d" | "90d" | "all" | "month" | "custom";
export interface Filters {
  range: RangeKind;
  month: string | null;
  from: string | null;
  to: string | null;
  metric: MetricKey;
  hideTools: string[]; // tool ids
  hideDevices: string[]; // device names
}
export const DEFAULT_FILTERS: Filters = { range: "30d", month: null, from: null, to: null, metric: "cost", hideTools: [], hideDevices: [] };

export interface Range { s: number; e: number; label: string; first: string; last: string; days: number }

export function resolveRange(D: Payload, B: Base, f: Filters): Range {
  const ND = B.ND;
  let s = 0, e = ND - 1, label = "All time";
  if (f.range === "7d" || f.range === "30d" || f.range === "90d") {
    const n = Number(f.range.slice(0, -1));
    s = Math.max(0, ND - n);
    label = `Last ${n} days`;
  } else if (f.range === "month" && f.month) {
    const mo = B.months.find((m) => m.key === f.month);
    if (mo) { s = mo.s; e = mo.e; label = monthName(mo.key); }
  } else if (f.range === "custom" && f.from && f.to) {
    const clamp = (iso: string) => {
      if (B.dayIndex.has(iso)) return B.dayIndex.get(iso)!;
      if (iso < D.days[0]) return 0;
      return ND - 1;
    };
    let a = clamp(f.from), b = clamp(f.to);
    if (a > b) [a, b] = [b, a];
    s = a; e = b; label = "Custom range";
  }
  if (ND === 0) return { s: 0, e: -1, label, first: D.today, last: D.today, days: 0 };
  return { s, e, label, first: D.days[s], last: D.days[e], days: e - s + 1 };
}

// ---------- per-day arrays for the current tool/device filter ----------
export interface View {
  on: (t: number) => boolean;
  devOn: (d: number) => boolean;
  vis: number[]; // visible tool indices
  DT: Record<MetricKey | "chars", Float64Array[]>; // [day] -> per tool
  CALLS: Float64Array[];
  facts: FactRow[]; // all days, filtered
  hourly: HourlyRow[];
  sessions: { s: Session; i: number }[];
  sumT: (arr: ArrayLike<number>) => number;
  day: (m: MetricKey | "chars" | "calls", d: number) => number;
  presentTools: (rows: ArrayLike<number>[]) => number[];
  deviceFiltered: boolean;
}

export function buildView(D: Payload, B: Base, f: Filters): View {
  const hiddenT = new Set(f.hideTools.map((id) => D.tools.findIndex((t) => t.id === id)).filter((i) => i >= 0));
  const hiddenD = new Set(f.hideDevices.map((n) => D.devices.indexOf(n)).filter((i) => i >= 0));
  const on = (t: number) => !hiddenT.has(t);
  const devOn = (d: number) => !hiddenD.has(d);
  const mk = () => D.days.map(() => new Float64Array(B.NT));
  const DT: View["DT"] = { cost: mk(), prompts: mk(), responses: mk(), output: mk(), chars: mk() };
  const hourly: HourlyRow[] = [];
  for (const r of D.hourly) {
    if (!devOn(r[HR.dv])) continue;
    const d = r[HR.d], t = r[HR.t];
    DT.cost[d][t] += r[HR.cost]; DT.prompts[d][t] += r[HR.prompts]; DT.responses[d][t] += r[HR.resp];
    DT.output[d][t] += r[HR.out]; DT.chars[d][t] += r[HR.chars];
    if (on(t)) hourly.push(r);
  }
  const CALLS = mk();
  for (const [d, t, , n] of D.calls) CALLS[d][t] += n; // calls carry no device
  const facts = D.facts.filter((r) => on(r[F.t]) && devOn(r[F.dv]));
  const sessions = D.sessions.map((s, i) => ({ s, i })).filter(({ s }) => on(s.tool) && devOn(s.device));
  const sumT = (arr: ArrayLike<number>) => { let s = 0; for (let t = 0; t < B.NT; t++) if (on(t)) s += arr[t]; return s; };
  const vis = [...Array(B.NT).keys()].filter(on);
  return {
    on, devOn, vis, DT, CALLS, facts, hourly, sessions, sumT,
    day: (m, d) => sumT(m === "calls" ? CALLS[d] : DT[m][d]),
    presentTools: (rows) => vis.filter((t) => rows.some((r) => r[t] > 0)),
    deviceFiltered: hiddenD.size > 0,
  };
}

// ---------- range aggregate ----------
export interface Agg { cost: number; n: number }
export interface RangeAgg {
  facts: FactRow[];
  hourly: HourlyRow[];
  models: Map<number, Agg>; projects: Map<number, Agg>; auths: Map<number, Agg>; tools: Map<number, Agg>; devices: Map<number, Agg>;
  tok: { inp: number; out: number; cr: number; cw: number };
  parts: { ci: number; co: number; ccr: number; ccw: number };
  cost: number; resp: number; prompts: number; calls: number; chars: number;
  active: number; // days with any use
  sessInRange: { s: Session; i: number }[];
}

export function aggregate(V: View, R: Range): RangeAgg {
  const { s, e } = R;
  const facts = V.facts.filter((f) => f[F.d] >= s && f[F.d] <= e);
  const models = new Map<number, Agg>(), projects = new Map<number, Agg>(), auths = new Map<number, Agg>(), tools = new Map<number, Agg>(), devices = new Map<number, Agg>();
  const tok = { inp: 0, out: 0, cr: 0, cw: 0 }, parts = { ci: 0, co: 0, ccr: 0, ccw: 0 };
  let cost = 0, resp = 0;
  const add = (m: Map<number, Agg>, k: number, f: FactRow) => {
    const v = m.get(k) || { cost: 0, n: 0 };
    v.cost += f[F.cost]; v.n += f[F.n]; m.set(k, v);
  };
  for (const f of facts) {
    add(models, f[F.m], f); add(projects, f[F.p], f); add(auths, f[F.a], f); add(tools, f[F.t], f); add(devices, f[F.dv], f);
    tok.inp += f[F.inp]; tok.out += f[F.out]; tok.cr += f[F.cr]; tok.cw += f[F.cw];
    parts.ci += f[F.ci]; parts.co += f[F.co]; parts.ccr += f[F.ccr]; parts.ccw += f[F.ccw];
    cost += f[F.cost]; resp += f[F.n];
  }
  let prompts = 0, calls = 0, chars = 0, active = 0;
  for (let d = s; d <= e; d++) {
    const p = V.day("prompts", d);
    prompts += p; calls += V.day("calls", d); chars += V.day("chars", d);
    if (V.day("cost", d) > 0.01 || p > 0 || V.day("responses", d) > 0) active++;
  }
  const hourly = V.hourly.filter((r) => r[HR.d] >= s && r[HR.d] <= e);
  const sessInRange = V.sessions.filter(({ s: x }) => x.lastd && x.firstd && x.lastd >= R.first && x.firstd <= R.last);
  return { facts, hourly, models, projects, auths, tools, devices, tok, parts, cost, resp, prompts, calls, chars, active, sessInRange };
}

/** Day buckets (≤ maxDaily days) or Monday-start weeks. */
interface Bucket { s: number; e: number; label: string; x: string }
export function buckets(D: Payload, R: Range, maxDaily: number): Bucket[] {
  const out: Bucket[] = [];
  if (R.days <= maxDaily) {
    for (let i = R.s; i <= R.e; i++) out.push({ s: i, e: i, label: fmtDay(D.days[i]), x: shortDay(D.days[i]) });
    return out;
  }
  let i = R.s;
  while (i <= R.e) {
    const dt = parseDay(D.days[i]);
    const toSun = 6 - ((dt.getDay() + 6) % 7);
    const e = Math.min(R.e, i + toSun);
    out.push({ s: i, e, label: `Week of ${shortDay(D.days[i])}`, x: shortDay(D.days[i]) });
    i = e + 1;
  }
  return out;
}

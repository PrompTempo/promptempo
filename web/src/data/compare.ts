// Measures any slice of your usage: a period, tool, model, account or project. Definitions match
// src/promptempo/insights.py, so a period here gives the same numbers as `pt me` for that range.
import type { Axis, Payload, VibeType } from "../types";
import { SU } from "../types";
import { isoDay, monthName, parseDay, shortDay } from "../lib/format";
import type { Base, Range } from "./model";

export type Kind = "period" | "tool" | "model" | "account" | "project";
export const KINDS: Kind[] = ["period", "tool", "model", "account", "project"];

export interface Side { id: string; name: string; s: number; e: number; note?: string; only?: { kind: Exclude<Kind, "period">; id: string } }

// ---- periods ----------------------------------------------------------------------------
export const PERIODS: [string, string][] = [
  ["this-month", "This month"], ["last-month", "Last month"], ["this-week", "This week"], ["last-week", "Last week"],
  ["last-7", "Last 7 days"], ["before-7", "The 7 days before"], ["last-30", "Last 30 days"], ["before-30", "The 30 days before"], ["all", "All time"],
];
const CUSTOM = /^(\d{4}-\d{2}-\d{2})\.\.(\d{4}-\d{2}-\d{2})$/;
export const customId = (from: string, to: string) => (from <= to ? `${from}..${to}` : `${to}..${from}`);
export const customDays = (id: string) => CUSTOM.exec(id)?.slice(1) as [string, string] | undefined;

/** First and last day (as ISO dates) and a name for a period id, or null if it isn't one. */
function periodOf(D: Payload, id: string): { from: string; to: string; name: string } | null {
  const now = parseDay(D.today), day = (back: number) => isoDay(new Date(now.getFullYear(), now.getMonth(), now.getDate() - back));
  const named = PERIODS.find(([k]) => k === id)?.[1], monday = (now.getDay() + 6) % 7;
  const month = (back: number) => [isoDay(new Date(now.getFullYear(), now.getMonth() - back, 1)), isoDay(new Date(now.getFullYear(), now.getMonth() - back + 1, 0))];
  const make = (from: string, to: string, name = named || "") => ({ from, to, name });
  switch (id) {
    case "this-month": return make(month(0)[0], D.today);
    case "last-month": return make(month(1)[0], month(1)[1]);
    case "this-week": return make(day(monday), D.today);
    case "last-week": return make(day(monday + 7), day(monday + 1));
    case "last-7": return make(day(6), D.today);
    case "before-7": return make(day(13), day(7));
    case "last-30": return make(day(29), D.today);
    case "before-30": return make(day(59), day(30));
    case "all": return make(D.days[0] || D.today, D.today);
  }
  if (/^\d{4}-\d{2}$/.test(id)) { const [y, m] = id.split("-").map(Number); return make(`${id}-01`, isoDay(new Date(y, m, 0)), monthName(id)); }
  const c = customDays(id);
  return c ? make(c[0], c[1], `${shortDay(c[0])} – ${shortDay(c[1])}`) : null;
}

/** Two periods as day ranges. If one is still running, the other counts the same number of days unless told otherwise. */
export function periodSides(D: Payload, B: Base, a: string, b: string, whole: boolean): { sides: [Side, Side]; cut: boolean; uneven: boolean } | null {
  const pa = periodOf(D, a), pb = periodOf(D, b);
  if (!pa || !pb || !B.ND) return null;
  // days before the history starts still count towards the length, so both sides stay comparable
  const at = (iso: string) => Math.round((parseDay(iso).getTime() - parseDay(D.days[0]).getTime()) / 86400000);
  const raw = [pa, pb].map((p) => ({ s: at(p.from), e: Math.min(at(p.to), B.ND - 1) })), len = raw.map((r) => r.e - r.s + 1);
  const uneven = len[0] !== len[1] && a !== "all" && b !== "all" && raw.some((r) => r.e === B.ND - 1), cut = uneven && !whole;
  const n = Math.min(...len);
  const sides = [pa, pb].map((p, i) => {
    const e = cut ? raw[i].s + n - 1 : raw[i].e;
    return { id: i ? b : a, name: p.name, s: raw[i].s, e, note: cut && len[i] > n ? `first ${n} ${n === 1 ? "day" : "days"}` : undefined };
  }) as [Side, Side];
  return { sides, cut, uneven };
}

// ---- tools, models, accounts, projects --------------------------------------------------
interface Option { id: string; name: string; cost: number }
export function options(D: Payload, kind: Exclude<Kind, "period">): Option[] {
  const cost = new Map<string, number>(), add = (k: string, v: number) => cost.set(k, (cost.get(k) || 0) + v);
  for (const r of D.facts) add(kind === "tool" ? D.tools[r[1]].id : kind === "model" ? D.models[r[2]].id : kind === "project" ? D.projects[r[3]] : "", r[6]);
  const names: [string, string][] = kind === "tool" ? D.tools.map((t) => [t.id, t.name]) : kind === "model" ? D.models.map((m) => [m.id, m.label])
    : kind === "account" ? D.accounts.map((a) => [a.id, a.label === "Not recorded" ? `${a.tools.map((t) => D.tools.find((x) => x.id === t)?.name ?? t).join(", ")}, sign-in not recorded` : a.label]) : [...new Set([...D.projects, ...D.sessions.filter((s) => s.prompts).map((s) => s.project || "—")])].map((p) => [p, p === "—" ? "No project recorded" : p]);
  if (kind === "account") for (const a of D.accounts) cost.set(a.id, a.cost);
  return [...new Map(names)].map(([id, name]) => ({ id, name, cost: cost.get(id) || 0 })).sort((a, b) => b.cost - a.cost || a.name.localeCompare(b.name));
}
export const entitySide = (kind: Exclude<Kind, "period">, o: Option, R: Range): Side => ({ id: o.id, name: o.name, s: R.s, e: R.e, only: { kind, id: o.id } });

// ---- measuring --------------------------------------------------------------------------
export interface Measured {
  cost: number; responses: number; prompts: number; calls: number | null; edits: number | null; sessions: number; active: number; streak: number;
  hit: number | null; agentHours: number; tokens: number; output: number; perPrompt: number | null; median: number | null;
  byDay: number[]; promptsByDay: number[]; byHour: number[]; promptsByHour: number[]; grid: number[][];
  axes: Axis[] | null; type: VibeType | null;
  rows: number[][]; // the priced responses, for "what if"
}

export function measure(D: Payload, B: Base, side: Side): Measured {
  const s = Math.max(0, side.s), e = Math.min(B.ND - 1, side.e), only = side.only;
  const from = s <= e ? B.dayStart[s] : Infinity, to = e + 1 < B.ND ? B.dayStart[e + 1] : Infinity;
  const tool = only?.kind === "tool" ? D.tools.findIndex((t) => t.id === only.id) : -1;
  const acct = only?.kind === "account" ? D.accounts.findIndex((a) => a.id === only.id) : -1;
  const models = only?.kind === "model" ? new Set(D.models.flatMap((m, i) => (m.id === only.id ? [i] : []))) : null;
  const inSession = (i: number) => {
    const x = D.sessions[i];
    return (tool < 0 || x.tool === tool) && (only?.kind !== "project" || (x.project || "—") === only.id);
  };
  const changes = new Map<number, [number, number][]>();
  if (acct >= 0) for (const [i, ts, a] of D.account_changes) { const l = changes.get(i); if (l) l.push([ts, a]); else changes.set(i, [[ts, a]]); }
  const onAccount = (i: number, ts: number) => {
    if (acct < 0) return true;
    const l = changes.get(i);
    if (!l) return D.sessions[i].acct === acct;
    let a = l[0][1];
    for (const [at, b] of l) if (at <= ts) a = b;
    return a === acct;
  };

  const n = Math.max(0, side.e - side.s + 1), zero = () => new Array<number>(n).fill(0);
  const byDay = zero(), promptsByDay = zero(), byHour = new Array<number>(24).fill(0), promptsByHour = byHour.slice();
  const grid = Array.from({ length: 7 }, () => new Array<number>(24).fill(0)), days = new Set<number>(), seen = new Set<number>(), rows: number[][] = [];
  let cost = 0, inp = 0, out = 0, cr = 0, cw = 0, busy = 0;
  for (const [i, list] of B.usageBySession) {
    if (!inSession(i)) continue;
    let prev = 0;
    for (const r of list) {
      const ts = r[SU.ts];
      if (ts < from || ts >= to) continue;
      const gap = prev ? ts - prev : 0;
      prev = ts;
      if ((models && !models.has(r[SU.m])) || !onAccount(i, ts)) continue;
      if (gap <= D.game.idle) busy += gap;
      cost += r[SU.cost]; inp += r[SU.inp]; out += r[SU.out]; cr += r[SU.cr]; cw += r[SU.cw];
      const d = B.dayOf(ts);
      byDay[d - side.s] += r[SU.cost]; byHour[new Date(ts * 1000).getHours()] += r[SU.cost];
      days.add(d); seen.add(i); rows.push(r);
    }
  }

  // a prompt belongs to the model that answered it: the first response after it in that session
  const answeredBy = (i: number, ts: number) => {
    const list = B.usageBySession.get(i);
    if (!list) return -1;
    let lo = 0, hi = list.length;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (list[mid][SU.ts] < ts) lo = mid + 1; else hi = mid; }
    return lo < list.length ? list[lo][SU.m] : -1;
  };
  const per = new Map<number, number>(), lengths: number[] = [];
  let prompts = 0;
  for (const [i, ts, chars] of D.prompts) {
    if (ts < from || ts >= to || !inSession(i) || !onAccount(i, ts) || (models && !models.has(answeredBy(i, ts)))) continue;
    const at = new Date(ts * 1000), d = B.dayOf(ts);
    prompts++; promptsByDay[d - side.s]++; promptsByHour[at.getHours()]++; grid[(at.getDay() + 6) % 7][at.getHours()]++;
    days.add(d); seen.add(i); per.set(i, (per.get(i) || 0) + 1);
    if (chars != null) lengths.push(chars);
  }
  let calls = 0, edits = 0;
  for (const [i, d, m, a, k, ed] of D.session_calls)
    if (d >= s && d <= e && inSession(i) && (acct < 0 || a === acct) && (!models || models.has(m))) { calls += k; edits += ed; }

  let streak = 0, run = 0, last = -9;
  for (const d of [...days].sort((x, y) => x - y)) { run = d === last + 1 ? run + 1 : 1; last = d; streak = Math.max(streak, run); }
  lengths.sort((x, y) => x - y);
  const mid = lengths.length >> 1, median = lengths.length ? (lengths.length % 2 ? lengths[mid] : (lengths[mid - 1] + lengths[mid]) / 2) : null;

  let axes: Axis[] | null = null, type: VibeType | null = null;
  if (prompts >= D.game.min_prompts) {
    const long = [...per.values()].filter((v) => v >= D.game.long_session).reduce((x, v) => x + v, 0);
    const value: Record<string, number | null> = { clock: D.game.night_hours.reduce((x, h) => x + promptsByHour[h], 0) / prompts, voice: median, leash: calls / prompts, pace: long / prompts };
    axes = D.game.axes.map((x) => {
      const v = value[x.id] ?? null, hi = v != null && v >= x.cut;
      const lean = v == null ? 0 : hi ? 0.5 + 0.5 * Math.min(1, (v - x.cut) / (x.max - x.cut)) : (0.5 * v) / x.cut;
      return { id: x.id, letter: hi ? x.hi : x.lo, name: hi ? x.hi_name : x.lo_name, hi: x.hi_name, lo: x.lo_name, value: v, lean, what: x.what, known: v != null, icon: hi ? x.hi_icon : x.lo_icon };
    });
    const code = axes.map((x) => x.letter).join("");
    type = D.types.find((t) => t.code === code) ?? null;
  }
  return {
    cost, responses: rows.length, prompts, calls, edits: D.privacy.store_tool_names ? edits : null, sessions: seen.size, active: days.size, streak,
    hit: inp + cr + cw > 0 ? cr / (inp + cr + cw) : null, agentHours: busy / 3600, tokens: inp + out + cr + cw, output: out, perPrompt: prompts && cost > 0 ? cost / prompts : null, median,
    byDay, promptsByDay, byHour, promptsByHour, grid, axes, type, rows,
  };
}

/** The same responses, token for token, at another model's list price. */
export function priceOn(D: Payload, rows: number[][], model: string): number {
  const W = D.what_if, rates = W.models.find((m) => m.id === model)?.rates;
  if (!rates) return 0;
  let total = 0;
  for (const r of rows) {
    const size = r[SU.inp] + r[SU.cr] + r[SU.cw], g = W.edges.filter((x) => size > x).length, [i, o, c, w5, w1] = rates[g], hour = r[SU.cw1] || 0;
    total += ((r[SU.inp] * i + r[SU.out] * o + r[SU.cr] * c + (r[SU.cw] - hour) * w5 + hour * w1) / 1e6) * (r[SU.fast] ? W.fast : 1);
  }
  return total;
}

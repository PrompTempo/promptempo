// Numbers the pages share beyond the basic aggregate: the period before, cache savings, time agents
// worked, and per-project and per-session figures. Everything comes from rows in the payload.
import type { Payload, Session } from "../types";
import { F, SU } from "../types";
import { monthName, shortDay } from "../lib/format";
import type { Base, Filters, Range, RangeAgg, View } from "./model";

/** The same number of days just before R, or the month before. Null when there's nothing before it. */
export function before(D: Payload, B: Base, f: Filters, R: Range): Range | null {
  if (!R.days || R.s === 0 || f.range === "all") return null;
  let s = R.s - R.days, e = R.s - 1;
  if (f.range === "month") {
    const i = B.months.findIndex((m) => m.s === R.s);
    if (i < 1) return null;
    s = B.months[i - 1].s;
    // a month still running is compared with the same days of the one before
    e = R.e === B.ND - 1 ? Math.min(B.months[i - 1].e, s + R.days - 1) : B.months[i - 1].e;
  }
  if (s < 0) return null; // a partial period would make every change look bigger than it is
  const whole = f.range === "month" && R.e !== B.ND - 1;
  return { s, e, first: D.days[s], last: D.days[e], days: e - s + 1, label: whole ? monthName(D.days[s].slice(0, 7)) : `${shortDay(D.days[s])} – ${shortDay(D.days[e])}` };
}

/**
 * Estimated effect of prompt caching. Cached input is valued at the model's input price; the factor
 * between list price and what was charged (fast mode, long context) is read off the cache-read cost.
 */
export function cacheSavings(B: Base, A: RangeAgg) {
  let saved = 0, premium = 0, reads = 0;
  for (const r of A.facts) {
    const p = B.rates[r[F.m]];
    if (!p || !p.read) continue;
    const list = (r[F.cr] * p.read) / 1e6, k = list > 0 ? r[F.ccr] / list : 1;
    saved += ((r[F.cr] * p.input) / 1e6) * k - r[F.ccr];
    premium += r[F.ccw] - ((r[F.cw] * p.input) / 1e6) * k;
    reads += r[F.ccr];
  }
  return { saved, premium, net: saved - premium, reads };
}

/** This month so far and where it lands if the last 7 full days keep up. */
export function projection(D: Payload, B: Base, V: View) {
  const mo = B.months[B.months.length - 1];
  if (!mo) return null;
  const day = (d: number) => (d >= 0 ? V.day("cost", d) : 0);
  const [y, m] = mo.key.split("-").map(Number);
  const length = new Date(y, m, 0).getDate(), today = Number(D.days[B.ND - 1].slice(8)), left = length - today;
  let soFar = 0, week = 0;
  for (let d = mo.s; d <= mo.e; d++) soFar += day(d);
  const n = Math.min(7, B.ND - 1);
  for (let k = 1; k <= n; k++) week += day(B.ND - 1 - k);
  const pace = n ? week / n : 0;
  const prev = B.months[B.months.length - 2];
  let last = 0;
  if (prev) for (let d = prev.s; d <= prev.e; d++) last += day(d);
  return { key: mo.key, soFar, pace, left, length, today, total: soFar + pace * left, last: prev ? { key: prev.key, cost: last } : null };
}

// ---- time agents worked -----------------------------------------------------------------
const SLOT = 300;
export interface Work {
  hours: Float64Array[]; // [day] -> hours per tool
  peak: { n: number; at: number }[]; // most sessions responding in the same five minutes, per day
  together: Float64Array[]; // [day] -> hours with exactly k sessions at work (index k, last = that many or more)
  solo: { i: number; ts: number; secs: number; d: number }[];
  bySession: Map<number, number>; // seconds, whole session
}
export const MOST = 8;

export function buildWork(D: Payload, B: Base, V: View): Work {
  const hours = D.days.map(() => new Float64Array(B.NT)), bySession = new Map<number, number>(), slots = new Map<number, number>();
  for (const { s, i } of V.sessions) {
    const u = B.usageBySession.get(i);
    if (!u) continue;
    let prev = 0, slot = -1, total = 0;
    for (const r of u) {
      const ts = r[SU.ts], gap = ts - prev, k = Math.floor(ts / SLOT);
      if (prev && gap > 0 && gap <= D.game.idle) { hours[B.dayOf(ts)][s.tool] += gap / 3600; total += gap; }
      if (k !== slot) { slots.set(k, (slots.get(k) || 0) + 1); slot = k; }
      prev = ts;
    }
    bySession.set(i, total);
  }
  const peak = D.days.map(() => ({ n: 0, at: 0 })), together = D.days.map(() => new Float64Array(MOST + 1));
  for (const [k, n] of slots) {
    const d = B.dayOf(k * SLOT);
    if (n > peak[d].n) peak[d] = { n, at: k * SLOT };
    together[d][Math.min(n, MOST)] += SLOT / 3600;
  }
  const mine = new Set(V.sessions.map((x) => x.i));
  const solo = D.unattended.filter((r) => mine.has(r[0])).map(([i, ts, secs]) => ({ i, ts, secs, d: B.dayOf(ts) }));
  return { hours, peak, together, solo, bySession };
}

// ---- inside a range ---------------------------------------------------------------------
interface SessionIn { s: Session; i: number; cost: number; n: number; prompts: number }
/** Sessions by what they cost inside the range, not over their whole life. */
export function sessionsIn(D: Payload, B: Base, V: View, R: Range): SessionIn[] {
  const from = B.dayStart[R.s] ?? 0, to = R.e + 1 < B.ND ? B.dayStart[R.e + 1] : Infinity, typed = new Map<number, number>();
  for (const [i, ts] of D.prompts) if (ts >= from && ts < to) typed.set(i, (typed.get(i) || 0) + 1);
  const out: SessionIn[] = [];
  for (const { s, i } of V.sessions) {
    let cost = 0, n = 0;
    for (const r of B.usageBySession.get(i) || []) if (r[SU.ts] >= from && r[SU.ts] < to) { cost += r[SU.cost]; n++; }
    const prompts = typed.get(i) || 0;
    if (n || prompts) out.push({ s, i, cost, n, prompts });
  }
  return out.sort((a, b) => b.cost - a.cost || b.prompts - a.prompts);
}

interface ProjectIn { name: string; cost: number; before: number; sessions: number; prompts: number; n: number; secs: number; tools: Set<number>; model: string; last: string | null }
export function projectsIn(D: Payload, B: Base, V: View, R: Range, P: Range | null, W: Work): ProjectIn[] {
  const by = new Map<string, ProjectIn>();
  const get = (name: string) => {
    let p = by.get(name);
    if (!p) by.set(name, (p = { name, cost: 0, before: 0, sessions: 0, prompts: 0, n: 0, secs: 0, tools: new Set(), model: "–", last: null }));
    return p;
  };
  for (const x of sessionsIn(D, B, V, R)) {
    const p = get(x.s.project || "—");
    p.sessions++; p.prompts += x.prompts; p.tools.add(x.s.tool); p.secs += W.bySession.get(x.i) || 0;
    if (x.s.lastd && (!p.last || x.s.lastd > p.last)) p.last = x.s.lastd;
  }
  const models = new Map<string, Map<number, number>>();
  for (const r of V.facts) {
    const name = D.projects[r[F.p]], now = r[F.d] >= R.s && r[F.d] <= R.e;
    if (now) {
      const p = get(name);
      p.cost += r[F.cost]; p.n += r[F.n];
      const m = models.get(name) || new Map<number, number>();
      m.set(r[F.m], (m.get(r[F.m]) || 0) + r[F.cost]); models.set(name, m);
    } else if (P && r[F.d] >= P.s && r[F.d] <= P.e) get(name).before += r[F.cost];
  }
  for (const [name, m] of models) { const top = [...m].sort((a, b) => b[1] - a[1])[0]; if (top && top[1] > 0) by.get(name)!.model = D.models[top[0]].label; }
  return [...by.values()].filter((p) => p.sessions || p.cost > 0 || p.before > 0).sort((a, b) => b.cost - a.cost || b.prompts - a.prompts);
}

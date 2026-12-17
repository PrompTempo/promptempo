import { useMemo } from "react";
import { useNavigate } from "react-router-dom";
import { useData, useFilters, useWork } from "../state";
import { Card, PageHead, Section, TableView, Tiles, rowLink } from "../components/ui";
import { Prompts, ToolCalls } from "./Agents";
import { MOST } from "../data/extra";
import { buckets } from "../data/model";
import { bucketXLabels, monthXLabels } from "../lib/labels";
import { Calendar, HeatGrid, Legend, ScaleLegend, StackedBars, seqItems, seqScale } from "../components/charts";
import { F, HR } from "../types";
import type { MetricKey } from "../lib/format";
import { WD, clock, compact, dur, fmtDay, hourLabel, hourRange, longDay, money, money2, monthName, num, parseDay, pct, signedPct } from "../lib/format";

const HR_FIELD: Record<MetricKey, number> = { cost: HR.cost, prompts: HR.prompts, responses: HR.resp, output: HR.out };

export function Activity() {
  return (
    <>
      <PageHead title="Activity" sub="When you work, and what you and the agents did" />
      <Months />
      <CalendarCard />
      <When />
      <AgentTime />
      <section className="split2">
        <ToolCalls />
        <Prompts />
      </section>
    </>
  );
}

function Months() {
  const { D, B } = useData();
  const { V, M, f, R, goMonth } = useFilters();
  const aggs = useMemo(() => B.months.map((mo) => {
    const tools = new Float64Array(B.NT);
    let cost = 0, prompts = 0, resp = 0, out = 0, calls = 0, active = 0;
    for (let d = mo.s; d <= mo.e; d++) {
      const v = V.DT[f.metric][d];
      for (let t = 0; t < B.NT; t++) if (V.on(t)) tools[t] += v[t];
      const c = V.day("cost", d), p = V.day("prompts", d), n = V.day("responses", d);
      cost += c; prompts += p; resp += n; out += V.day("output", d); calls += V.day("calls", d);
      if (c > 0.01 || p > 0 || n > 0) active++;
    }
    const ms = D.days[mo.s], me = D.days[mo.e];
    const sessions = V.sessions.filter(({ s }) => s.lastd && s.firstd && s.lastd >= ms && s.firstd <= me).length;
    const bym = new Map<number, number>();
    for (const r of V.facts) if (r[F.d] >= mo.s && r[F.d] <= mo.e) bym.set(r[F.m], (bym.get(r[F.m]) || 0) + r[F.cost]);
    const top = [...bym.entries()].sort((a, b) => b[1] - a[1])[0];
    return { tools, cost, prompts, resp, out, calls, active, sessions, top: top ? D.models[top[0]].label : "–", days: mo.e - mo.s + 1 };
  }), [D, B, V, f.metric]);
  const rows = aggs.map((a) => a.tools);
  const keys = V.presentTools(rows);
  const mv = (x: typeof aggs[number]) => (f.metric === "cost" ? x.cost : f.metric === "prompts" ? x.prompts : f.metric === "responses" ? x.resp : x.out);
  const sel = (i: number) => B.months[i].e >= R.s && B.months[i].s <= R.e;
  const tableRows = [];
  for (let i = B.months.length - 1; i >= 0; i--) {
    const a = aggs[i], prev = aggs[i - 1];
    if (!(a.cost > 0 || a.prompts > 0 || a.resp > 0)) continue;
    const ch = prev && mv(prev) > 0 ? ((mv(a) - mv(prev)) / mv(prev)) * 100 : null;
    tableRows.push({ i, a, ch });
  }
  return (
    <Card title={`${M.label} by month`} icon="calendar-range" sub={f.range === "month" && f.month ? `Showing ${monthName(f.month)}. Click another month to switch.` : "Click a month to see it day by day"}
      right={<Legend items={keys.map((k) => ({ label: D.tools[k].name, color: B.toolColor[k] }))} />}>
      <StackedBars rows={rows} keys={keys} color={(k) => B.toolColor[k]} name={(k) => D.tools[k].name}
        fmt={M.fmt} short={M.short} axis={M.axis} height={230} maxBar={46} minSlots={6} topLabels={12} aria={`${M.label} per month`}
        xlabels={monthXLabels(B.months)}
        tip={(i) => ({ head: monthName(B.months[i].key), extra: [{ label: "Active days", value: `${aggs[i].active} of ${aggs[i].days}` }], foot: "Click to see this month day by day" })}
        onClick={(i) => goMonth(B.months[i].key)} sel={sel} />
      <details className="tableview"><summary>Show as table</summary><div className="table-wrap">
        <table>
          <thead><tr>
            <th>Month</th><th className="num">Cost</th><th className="num">Prompts</th><th className="num">Responses</th><th className="num">Tool calls</th>
            <th className="num">Output</th><th className="num">Sessions</th><th className="num" title="Days with any use">Active</th><th className="num" title="Cost per active day">$/day</th>
            <th className="num" title="Cost per prompt">$/prompt</th><th className="num" title={`${M.label}, compared with the month before`}>vs prev</th><th>Top model</th>
          </tr></thead>
          <tbody>
            {tableRows.length ? tableRows.map(({ i, a, ch }) => {
              const go = () => goMonth(B.months[i].key);
              return (
                <tr key={i} className={"click" + (f.range === "month" && f.month === B.months[i].key ? " sel" : "")} tabIndex={0}
                  onClick={go} onKeyDown={(e) => { if (e.key === "Enter") go(); }}>
                  <td className="nowrap">{monthName(B.months[i].key)}</td>
                  <td className="num">{money2(a.cost)}</td><td className="num">{num(a.prompts)}</td><td className="num">{num(a.resp)}</td>
                  <td className="num">{num(a.calls)}</td><td className="num">{compact(a.out)}</td><td className="num">{num(a.sessions)}</td>
                  <td className="num">{a.active}/{a.days}</td><td className="num">{a.active ? money2(a.cost / a.active) : "–"}</td>
                  <td className="num">{a.prompts ? money(a.cost / a.prompts, 2) : "–"}</td>
                  <td className={"num" + (ch == null ? "" : ch >= 0 ? " up" : " down")} title={i === B.months.length - 1 ? "This month is still in progress" : undefined}>{signedPct(ch)}</td>
                  <td className="topm">{a.top}</td>
                </tr>
              );
            }) : <tr><td colSpan={12} className="empty">No usage recorded yet.</td></tr>}
          </tbody>
        </table>
      </div></details>
    </Card>
  );
}

function CalendarCard() {
  const { D } = useData();
  const { V, M, f, R, goMonth } = useFilters();
  const vals = useMemo(() => D.days.map((_, d) => V.day(f.metric, d)), [D, V, f.metric]);
  const sc = useMemo(() => seqScale(vals), [vals]);
  return (
    <Card title="Calendar" icon="calendar-days" sub={D.days.length ? `${M.label} per day since ${longDay(D.days[0])}` : ""}
      right={<ScaleLegend items={seqItems(sc, M.short)} />}>
      <Calendar days={D.days} values={vals} sc={sc} inRange={(d) => d >= R.s && d <= R.e} label={`Calendar of ${M.lower} per day`}
        tipRows={(d) => [
          { label: "Cost", value: money2(V.day("cost", d)) }, { label: "Prompts", value: num(V.day("prompts", d)) },
          { label: "Responses", value: num(V.day("responses", d)) }, { label: "Tool calls", value: num(V.day("calls", d)) },
        ]}
        onClick={(d) => goMonth(D.days[d].slice(0, 7))} />
    </Card>
  );
}

function When() {
  const { D } = useData();
  const { A, M, f } = useFilters();
  const { wk, hourTot } = useMemo(() => {
    const field = HR_FIELD[f.metric], wk = Array.from({ length: 7 }, () => new Float64Array(24)), hourTot = new Float64Array(24);
    for (const r of A.hourly) { wk[parseDay(D.days[r[HR.d]]).getDay()][r[HR.h]] += r[field]; hourTot[r[HR.h]] += r[field]; }
    return { wk, hourTot };
  }, [A, D, f.metric]);
  const order = [1, 2, 3, 4, 5, 6, 0], punch = order.map((i) => wk[i]);
  const sc = useMemo(() => seqScale(punch.flatMap((r) => Array.from(r))), [punch]);
  const tot = hourTot.reduce((a, b) => a + b, 0), peak = hourTot.indexOf(Math.max(...hourTot));
  return (
    <section className="split2">
      <Card title="Your week" icon="clock-3" sub={`${M.label} by weekday and hour`}>
        <HeatGrid rows={punch} sc={sc} rowLabel={(i) => [WD[order[i]], WD[order[i]]]}
          head={(i, hr) => `${WD[order[i]]} · ${hourRange(hr)}`} fmt={M.fmt} short={M.short} label={M.label} aria={`${M.label} by weekday and hour`} />
        <ScaleLegend items={seqItems(sc, M.short)} />
      </Card>
      <Card title="Your day" icon="sun" sub={tot > 0 ? `Busiest hour: ${hourRange(peak)}, ${pct(hourTot[peak], tot)} of ${M.lower}` : undefined}>
        <StackedBars rows={Array.from(hourTot, (v) => [v])} keys={[0]} color={() => "var(--s1)"} name={() => M.label}
          fmt={M.fmt} short={M.short} axis={M.axis} height={200} topLabels={1} maxBar={22} aria={`${M.label} by hour of day`}
          xlabels={(i) => (i % 3 === 0 ? [hourLabel(i)] : null)}
          tip={(i) => ({ head: hourRange(i), extra: [{ label: "Share", value: pct(hourTot[i], tot) }] })} />
        <TableView head={["Hour", M.label, "Share"]} rows={Array.from(hourTot, (v, i) => [hourRange(i), M.fmt(v), pct(v, tot)])} />
      </Card>
    </section>
  );
}

/** How long agents worked, how many at once, and how long on their own. */
function AgentTime() {
  const { D, B } = useData();
  const { V, R, A, search } = useFilters();
  const W = useWork();
  const nav = useNavigate();
  const Bk = useMemo(() => buckets(D, R, 62), [D, R]);
  const x = useMemo(() => {
    const hours = Bk.map((b) => { const a = new Float64Array(B.NT); for (let d = b.s; d <= b.e; d++) for (const t of V.vis) a[t] += W.hours[d][t]; return a; });
    const peaks = Bk.map((b) => W.peak.slice(b.s, b.e + 1).reduce((m, p) => (p.n > m.n ? p : m), { n: 0, at: 0 }));
    const together = new Float64Array(MOST + 1);
    for (let d = R.s; d <= R.e; d++) W.together[d].forEach((v, k) => (together[k] += v));
    const solo = W.solo.filter((r) => r.d >= R.s && r.d <= R.e).sort((a, b) => b.secs - a.secs);
    return { hours, peaks, together, solo, total: hours.reduce((a, r) => a + r.reduce((p, v) => p + v, 0), 0), most: peaks.reduce((m, p) => (p.n > m.n ? p : m), { n: 0, at: 0 }) };
  }, [Bk, B, V, W, R]);
  const keys = V.presentTools(x.hours), weekly = Bk.length > 0 && Bk[0].s !== Bk[0].e, unit = weekly ? "week" : "day";
  const sum = (a: Float64Array) => a.reduce((p, v) => p + v, 0);
  const many = sum(x.together.slice(2)), any = sum(x.together);
  const hours = (v: number) => `${v.toFixed(1)} h`;
  const first = x.solo[0];
  return (
    <>
      <Section title="When your agents work" icon="bot" sub={R.label} />
      <Tiles tiles={[
        { label: "Agent time", icon: "timer", v: hours(x.total), d: `${A.active ? (x.total / A.active).toFixed(1) : 0} h per active day, pauses over ${D.game.idle / 60} minutes left out` },
        { label: "Longest solo run", icon: "moon-star", v: first ? dur(first.secs / 3600) : "–", d: first ? fmtDay(D.days[first.d]) : "no run over 2 minutes", go: first ? () => nav({ pathname: `/sessions/${first.i}`, search }) : undefined },
        { label: "Agents at once", icon: "layers", v: x.most.n ? num(x.most.n) : "–", d: x.most.n ? clock(x.most.at) : "" },
        { label: "Two or more at once", icon: "network", v: hours(many), d: `${pct(many, any)} of the time anything was running` },
      ]} />
      <section className="split2">
        <Card title={`Agent hours by ${unit}`} icon="bot" sub="Time between responses, added up over every session" right={<Legend items={keys.map((k) => ({ label: D.tools[k].name, color: B.toolColor[k] }))} />}>
          <StackedBars rows={x.hours} keys={keys} color={(k) => B.toolColor[k]} name={(k) => D.tools[k].name} fmt={hours} axis={(v) => `${+v.toFixed(1)} h`} height={210} topLabels={1}
            aria={`Agent hours per ${unit}`} xlabels={bucketXLabels(Bk)} tip={(i) => ({ head: Bk[i].label })} empty="No agent activity in this range." />
          <TableView head={[weekly ? "Week of" : "Day", "Agent hours", "Most at once"]} rows={Bk.map((b, i) => [b.x, sum(x.hours[i]).toFixed(1), num(x.peaks[i].n)])} />
        </Card>
        <Card title="Longest solo runs" icon="moon-star" sub="An agent kept going with no prompt from you">
        <div className="table-wrap">
          <table>
            <thead><tr><th>Session</th><th className="hide-sm">Started</th><th className="num">Ran for</th></tr></thead>
            <tbody>
              {x.solo.slice(0, 5).map((r) => {
                const s = D.sessions[r.i];
                return (
                  <tr key={`${r.i}-${r.ts}`} {...rowLink(() => nav({ pathname: `/sessions/${r.i}`, search }))}>
                    <td className="title"><span className="t">{s.title || <span className="muted">Untitled session</span>}</span><span className="proj">{s.project}</span></td>
                    <td className="nowrap hide-sm">{clock(r.ts)}</td><td className="num">{dur(r.secs / 3600)}</td>
                  </tr>
                );
              })}
              {!x.solo.length && <tr><td colSpan={3} className="empty">No solo runs in this range.</td></tr>}
            </tbody>
          </table>
        </div>
        </Card>
      </section>
    </>
  );
}

import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useData, useFilters, useWork } from "../state";
import { Card, Change, PageHead, TableView, Tiles, ToolName, rowLink } from "../components/ui";
import { BarList, Legend, StackedBars } from "../components/charts";
import { projectsIn, sessionsIn } from "../data/extra";
import { buckets } from "../data/model";
import { F } from "../types";
import { METRICS, dur, longDay, money, money2, num, pct } from "../lib/format";
import { bucketXLabels } from "../lib/labels";

const LIMIT = 10;

function useProjects() {
  const { D, B } = useData();
  const { V, R, P } = useFilters();
  const W = useWork();
  return useMemo(() => projectsIn(D, B, V, R, P, W), [D, B, V, R, P, W]);
}

export function ProjectTable() {
  const { D } = useData();
  const { P, search } = useFilters();
  const nav = useNavigate();
  const rows = useProjects();
  const [q, setQ] = useState("");
  const [all, setAll] = useState(false);
  const found = rows.filter((p) => p.name.toLowerCase().includes(q.trim().toLowerCase()));
  const shown = all ? found : found.slice(0, LIMIT);
  const max = Math.max(0.0001, ...rows.map((p) => p.cost));
  return (
    <>
      <Card title="Projects" icon="folder-git-2">
        <div className="controls">
          <input type="search" placeholder="Search projects" aria-label="Search projects" value={q} onChange={(e) => setQ(e.target.value)} />
          <span className="muted count">{num(found.length)} projects</span>
        </div>
        {!D.privacy.store_projects && <p className="sub">Project names aren't stored (privacy setting), so each project shows as a code.</p>}
        <div className="table-wrap">
          <table>
            <thead><tr>
              <th>Project</th><th className="num">Cost</th><th className="share hide-sm"><span className="sr">Relative cost</span></th>{P && <th className="num">Change</th>}
              <th className="num hide-sm">Sessions</th><th className="num hide-sm">Prompts</th><th className="num hide-sm">Responses</th><th className="num hide-sm">$/prompt</th><th className="hide-sm">Top model</th><th className="hide-sm">Last active</th>
            </tr></thead>
            <tbody>
              {shown.map((p) => (
                <tr key={p.name} {...rowLink(() => nav({ pathname: `/spend/projects/${encodeURIComponent(p.name)}`, search }))}>
                  <td className="title">{p.name}<span className="show-sm"><br /><span className="muted small">{num(p.sessions)} {p.sessions === 1 ? "session" : "sessions"} · {num(p.prompts)} {p.prompts === 1 ? "prompt" : "prompts"}</span></span></td>
                  <td className="num">{p.n ? money2(p.cost) : "–"}</td>
                  <td className="share hide-sm"><div style={{ width: `${Math.max(p.cost > 0 ? 2 : 0, (p.cost / max) * 100)}%`, background: "var(--s1)" }} /></td>
                  {P && <td className="num"><Change now={p.cost} before={p.before} /></td>}
                  <td className="num hide-sm">{num(p.sessions)}</td><td className="num hide-sm">{num(p.prompts)}</td><td className="num hide-sm">{num(p.n)}</td>
                  <td className="num hide-sm">{p.prompts && p.cost ? money(p.cost / p.prompts, 2) : "–"}</td><td className="topm hide-sm">{p.model}</td>
                  <td className="nowrap hide-sm">{p.last ? longDay(p.last) : "–"}</td>
                </tr>
              ))}
              {!shown.length && <tr><td colSpan={10} className="empty">No projects match.</td></tr>}
            </tbody>
          </table>
        </div>
        {!all && found.length > LIMIT && <button className="more" type="button" onClick={() => setAll(true)}>Show all {num(found.length)} projects</button>}
      </Card>
    </>
  );
}

export function ProjectDetail() {
  const { name: raw } = useParams();
  const name = raw || "";
  const { D, B } = useData();
  const { V, R, P, A, search } = useFilters();
  const nav = useNavigate();
  const p = useProjects().find((x) => x.name === name);
  const index = D.projects.indexOf(name);
  const facts = useMemo(() => A.facts.filter((r) => r[F.p] === index), [A, index]);
  const Bk = useMemo(() => buckets(D, R, 62), [D, R]);
  const rows = useMemo(() => Bk.map((b) => { const a = new Float64Array(B.NT); for (const r of facts) if (r[F.d] >= b.s && r[F.d] <= b.e) a[r[F.t]] += r[F.cost]; return a; }), [Bk, facts, B]);
  const keys = V.presentTools(rows);
  const models = useMemo(() => {
    const m = new Map<number, { cost: number; n: number }>();
    for (const r of facts) { const v = m.get(r[F.m]) || { cost: 0, n: 0 }; v.cost += r[F.cost]; v.n += r[F.n]; m.set(r[F.m], v); }
    return [...m].sort((a, b) => b[1].cost - a[1].cost);
  }, [facts]);
  const sessions = useMemo(() => sessionsIn(D, B, V, R).filter((x) => (x.s.project || "—") === name), [D, B, V, R, name]);
  const weekly = Bk.length > 0 && Bk[0].s !== Bk[0].e;
  const back = <Link className="back" to={{ pathname: "/spend", search }}>← Spend</Link>;
  if (!p) return <>{back}<PageHead title={name || "Project not found"} sub="Nothing here in the selected range. Try a longer one." /></>;
  return (
    <>
      {back}
      <PageHead title={name} sub={`${R.label}${P ? `, compared with ${P.label}` : ""}`} />
      <Tiles className="cols5" tiles={[
        { label: "Cost", icon: "circle-dollar-sign", v: money2(p.cost), d: P ? <><Change now={p.cost} before={p.before} /> from {money2(p.before)}</> : `${pct(p.cost, A.cost)} of all cost` },
        { label: "Sessions", icon: "messages-square", v: num(p.sessions), d: [...p.tools].map((t) => D.tools[t]?.name).join(", ") },
        { label: "Prompts", icon: "message-square", v: num(p.prompts), d: p.prompts ? `${money(p.cost / p.prompts, 2)} each` : "" },
        { label: "Responses", icon: "bot", v: num(p.n), d: p.prompts ? `${(p.n / p.prompts).toFixed(1)} per prompt` : "" },
        { label: "Agent time", icon: "timer", v: dur(p.secs / 3600), d: "whole sessions, pauses left out" },
      ]} />
      <Card title={`Cost by ${weekly ? "week" : "day"}`} icon="calendar-days" right={<Legend items={keys.map((k) => ({ label: D.tools[k].name, color: B.toolColor[k] }))} />}>
        <StackedBars rows={rows} keys={keys} color={(k) => B.toolColor[k]} name={(k) => D.tools[k].name} fmt={money2} short={METRICS.cost.short} axis={METRICS.cost.axis}
          height={210} aria={`Cost of ${name} over time`} xlabels={bucketXLabels(Bk)} tip={(i) => ({ head: Bk[i].label })} empty="No priced usage in this range." />
        <TableView head={[weekly ? "Week of" : "Day", "Cost"]} rows={Bk.map((b, i) => [b.x, money2(rows[i].reduce((a, v) => a + v, 0))]).filter((_, i) => rows[i].some((v) => v > 0))} />
      </Card>
      <section className="split2">
        <Card title="Models" icon="cpu">
          <BarList fmt={money2} empty="No priced responses." tipHead="Model" rows={models.slice(0, 8).map(([m, v]) => ({ label: D.models[m].label, v: v.cost, color: B.modelColor[m], note: `${num(v.n)} responses · ${pct(v.cost, p.cost)}` }))} />
        </Card>
        <Card title="Sessions" icon="messages-square" sub="By cost in this range">
          <ul className="list">
            {sessions.slice(0, 10).map((x) => (
              <li key={x.i}><span><Link to={{ pathname: `/sessions/${x.i}`, search }}>{x.s.title || "Untitled session"}</Link><br /><span className="muted small"><ToolName t={x.s.tool} /></span></span><span className="mono">{x.n ? money2(x.cost) : "–"}</span></li>
            ))}
          </ul>
          {sessions.length > 10 && <button className="more" type="button" onClick={() => nav({ pathname: "/sessions", search })}>{num(sessions.length - 10)} more in Sessions</button>}
        </Card>
      </section>
    </>
  );
}

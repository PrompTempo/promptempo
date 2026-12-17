import { useMemo } from "react";
import { useData, useFilters } from "../state";
import { Card, StatRow } from "../components/ui";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { Legend, StackedBars } from "../components/charts";
import { axisCount, compact, num, pct } from "../lib/format";

const LENGTHS = [25, 50, 100, 200, 400, 800, 1600, 3200]; // upper edges, in characters; the last group is open
// Kinds of work, read off the tool's name; the first match wins and anything unfamiliar is "Other".
const KINDS: [string, IconName, RegExp][] = [
  ["Connected services", "plug", /mcp|^[^ ]+: /i],
  ["Subagents", "bot", /^(task|agent)$|subagent|spawn|workflow|sendmessage/i],
  ["Planning and tracking", "clipboard-check", /todo|plan|task|question|skill|^cron/i],
  ["Web", "network", /web|fetch|browser|url|http/i],
  ["Running commands", "terminal", /bash|shell|exec|terminal|command|process|stdin/i],
  ["Writing and editing files", "pen-line", /edit|write|patch|replace|create|insert|notebook|delete/i],
  ["Reading and searching", "scroll-text", /read|grep|glob|search|find|list|^ls$|view|open/i],
];
const kindOf = (name: string) => { const i = KINDS.findIndex(([, , re]) => re.test(name)); return i < 0 ? KINDS.length : i; };

export function ToolCalls() {
  const { D } = useData();
  const { A, R, V } = useFilters();
  const { arr, callTot } = useMemo(() => {
    const byName = new Map<number, number>();
    for (const [d, t, ni, n] of D.calls) if (d >= R.s && d <= R.e && V.on(t)) byName.set(ni, (byName.get(ni) || 0) + n);
    const arr = [...byName.entries()].sort((a, b) => b[1] - a[1]);
    return { arr, callTot: arr.reduce((a, [, n]) => a + n, 0) };
  }, [D, R, V]);
  const byKind = new Map<number, { n: number; top: string[] }>();
  for (const [ni, n] of arr) {
    const name = D.names[ni] ?? "?", k = kindOf(name), v = byKind.get(k) ?? { n: 0, top: [] };
    v.n += n; if (v.top.length < 3) v.top.push(name.replace(/^mcp__.*__/, ""));
    byKind.set(k, v);
  }
  const kinds = [...byKind].sort((a, b) => b[1].n - a[1].n);
  return (
    <Card title="What the agents did" icon="wrench" sub="Tool calls made by the models">
      <StatRow items={[
        [num(callTot), "tool calls"],
        [A.prompts ? (callTot / A.prompts).toFixed(1) : "–", "per prompt"],
        [A.resp ? (callTot / A.resp).toFixed(2) : "–", "per response"],
        [num(arr.length), "different tools"],
      ]} />
      {!D.privacy.store_tool_names && <p className="sub">Tool names aren't stored (privacy setting), so calls can't be broken down.</p>}
      {D.privacy.store_tool_names && callTot > 0 && (
        <ul className="list kinds">
          {kinds.map(([k, v]) => <li key={k}><Icon name={KINDS[k]?.[1] ?? "blocks"} /><span>{KINDS[k]?.[0] ?? "Other"}<br /><span className="muted small">{v.top.join(", ")}</span></span><span className="mono">{num(v.n)} <span className="muted">{pct(v.n, callTot)}</span></span></li>)}
        </ul>
      )}
    </Card>
  );
}

export function Prompts() {
  const { D, B } = useData();
  const { A, R, V } = useFilters();
  const activeP = useMemo(() => { let a = 0; for (let d = R.s; d <= R.e; d++) if (V.day("prompts", d) > 0) a++; return a; }, [R, V]);
  const E = LENGTHS;
  const groups = [...E.map((e, i) => `${i ? compact(E[i - 1]) : "1"}–${compact(e)}`), `${compact(E[E.length - 1])}+`];
  const cnt = useMemo(() => {
    const cnt = Array.from({ length: E.length + 1 }, () => new Float64Array(B.NT));
    for (const [i, ts, chars] of D.prompts) {
      const s = D.sessions[i], d = B.dayOf(ts);
      if (chars == null || d < R.s || d > R.e || !V.on(s.tool) || !V.devOn(s.device)) continue;
      const g = E.findIndex((e) => chars <= e);
      cnt[g < 0 ? E.length : g][s.tool]++;
    }
    return cnt;
  }, [D, B, R, V, E]);
  const counts = cnt.map((r) => r.reduce((x, v) => x + v, 0)), known = counts.reduce((x, v) => x + v, 0);
  const keys = V.presentTools(cnt);
  return (
    <Card title="Your prompts" icon="message-square" sub="Messages you typed">
      <StatRow items={[
        [num(A.prompts), "prompts"],
        [activeP ? (A.prompts / activeP).toFixed(1) : "–", "per active day"],
        [A.prompts ? num(A.chars / A.prompts) : "–", "avg characters"],
        [compact(A.chars), "characters typed"],
      ]} />
      <div className="card-head tight">
        <div className="eyebrow">Prompt length (characters)</div>
        <Legend items={keys.map((k) => ({ label: D.tools[k].name, color: B.toolColor[k] }))} />
      </div>
      {D.privacy.store_prompt_lengths ? (
        <StackedBars rows={cnt} keys={keys} color={(k) => B.toolColor[k]} name={(k) => D.tools[k].name} height={200}
          fmt={num} axis={axisCount} maxBar={40} topLabels={9} aria="Prompt length distribution"
          xlabels={(i, band) => (band < 62 && i % 2 ? null : [groups[i]])} tip={(i) => ({ head: `${groups[i]} characters`, extra: [{ label: "Share", value: pct(counts[i], known) }] })}
          empty="No prompts in this range." />
      ) : <p className="empty">Prompt lengths aren't stored (privacy setting).</p>}
    </Card>
  );
}


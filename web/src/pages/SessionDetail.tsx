import { useMemo } from "react";
import { Link, useParams } from "react-router-dom";
import { useData, useFilters, useWork } from "../state";
import { Card, PageHead, TableView, Tiles, ToolName } from "../components/ui";
import { BarList, Legend, RunningTotal, StackedBars } from "../components/charts";
import { SU } from "../types";
import { METRICS, clock, compact, dur, money, money2, num, pct } from "../lib/format";

export function SessionDetail() {
  const { index } = useParams();
  const { D, B } = useData();
  const { search } = useFilters();
  const W = useWork();
  const i = Number(index);
  const s = Number.isInteger(i) ? D.sessions[i] : undefined;
  const usage = useMemo(() => (s ? B.usageBySession.get(i) || [] : []), [B, i, s]);
  const back = <Link className="back" to={{ pathname: "/sessions", search }}>← All sessions</Link>;
  if (!s)
    return (
      <>
        {back}
        <PageHead title="Session not found" sub="It may have been removed in a newer collection. Go back to the list and pick another." />
      </>
    );
  const tool = D.tools[s.tool];
  const solo = D.unattended.filter((r) => r[0] === i).sort((a, b) => b[2] - a[2]), worked = W.bySession.get(i) || 0;
  return (
    <>
      {back}
      <PageHead title={s.title || "Untitled session"}
        sub={<>
          <ToolName t={s.tool} />
          {s.enc && <span className="badge">Encrypted</span>}
          {s.gone && <span className="badge gone">Deleted from disk</span>}
          <span className="muted mono small"> · {s.sid}</span>
        </>} />
      <Tiles className="cols5" tiles={[
        { label: "Cost", icon: "circle-dollar-sign", v: s.n ? money2(s.cost) : "–", d: tool && !tool.token_data ? "this tool stores no token counts" : `${num(s.n)} priced responses` },
        { label: "Prompts", icon: "message-square", v: num(s.prompts), d: s.prompts && s.n ? `${(s.n / s.prompts).toFixed(1)} responses each` : "" },
        { label: "Replies", icon: "messages-square", v: num(s.replies), d: s.n && s.prompts ? `${money(s.cost / s.prompts, 2)} cost per prompt` : "messages from the model" },
        { label: "Tool calls", icon: "wrench", v: num(s.tc), d: s.prompts && s.tc ? `${(s.tc / s.prompts).toFixed(1)} per prompt` : "" },
        { label: "Length", icon: "timer", v: s.enc ? "–" : dur(s.hours), d: s.enc ? "no readable times" : "first to last message" },
        { label: "Agent time", icon: "bot", v: worked ? dur(worked / 3600) : "–", d: `pauses over ${D.game.idle / 60} minutes left out` },
        { label: "Longest solo run", icon: "moon-star", v: solo[0] ? dur(solo[0][2] / 3600) : "–", d: solo[0] ? `${clock(solo[0][1])} · ${num(solo.length)} ${solo.length === 1 ? "run" : "runs"} over 2 min` : "none over 2 minutes" },
      ]} />
      <Card>
        <dl className="facts">
          <dt>Started</dt><dd>{s.first || "–"}</dd>
          <dt>Last active</dt><dd>{s.last || "–"}</dd>
          <dt>Project</dt><dd>{s.project || "–"}</dd>
          {s.path && <><dt>Path</dt><dd className="mono">{s.path}</dd></>}
          <dt>Sign-in</dt><dd>{s.auth || "–"}</dd>
          <dt>Device</dt><dd>{D.devices[s.device] ?? "–"}{D.devices[s.device] === D.device ? " (this device)" : ""}</dd>
          {s.gone && <><dt>Source</dt><dd>The tool's own copy was deleted; numbers are kept in the Promptempo database.</dd></>}
        </dl>
      </Card>
      <Timeline usage={usage} />
      <section className="split2">
        <TokensAndModels usage={usage} />
        <Card title="Top tool calls" icon="wrench" sub="Most-used tools in this session (top 12)">
          <BarList fmt={num} empty="No tool calls recorded for this session." tipHead="Tool call"
            rows={s.calls.map(([ni, n]) => ({ label: D.names[ni] ?? "?", v: n, note: `${pct(n, s.tc)} of calls`, color: B.toolColor[s.tool] }))} />
        </Card>
      </section>
    </>
  );
}

function Timeline({ usage }: { usage: number[][] }) {
  const { D, B } = useData();
  const NM = D.models.length;
  const t = useMemo(() => {
    if (!usage.length) return null;
    const t0 = usage[0][SU.ts], t1 = usage[usage.length - 1][SU.ts];
    const nb = Math.max(1, Math.min(usage.length, 80));
    const span = Math.max(1, t1 - t0), w = span / nb;
    const keyOf = (m: number) => (B.modelColor[m] === "var(--other)" ? NM : m);
    const rows = Array.from({ length: nb }, () => new Float64Array(NM + 1));
    const counts = new Array<number>(nb).fill(0);
    for (const r of usage) {
      const b = Math.min(nb - 1, Math.floor((r[SU.ts] - t0) / w));
      rows[b][keyOf(r[SU.m])] += r[SU.cost];
      counts[b]++;
    }
    const keys = [...B.modelOrder, NM].filter((m) => (m === NM || keyOf(m) === m) && rows.some((x) => x[m] > 0));
    return { t0, w, nb, rows, counts, keys, totals: rows.map((x) => x.reduce((a, v) => a + v, 0)) };
  }, [usage, B, NM]);
  if (!t) return <Card title="Timeline"><p className="empty">No priced responses recorded for this session, so there's no cost timeline.</p></Card>;
  const name = (m: number) => (m === NM ? "Other models" : D.models[m].label);
  const color = (m: number) => (m === NM ? "var(--other)" : B.modelColor[m]);
  const label = (b: number) => `${clock(t.t0 + b * t.w)} – ${clock(t.t0 + (b + 1) * t.w)}`;
  const every = Math.ceil(t.nb / 6);
  return (
    <Card title="Timeline" icon="activity" sub={`Cost of responses over time, in ${t.nb} equal time slices${t.w >= 60 ? ` of about ${dur(t.w / 3600)}` : ""}. Colors are models.`}
      right={<Legend items={t.keys.map((k) => ({ label: name(k), color: color(k) }))} />}>
      <StackedBars rows={t.rows} keys={t.keys} color={color} name={name} height={200} fmt={money2} short={(v) => money(v, v < 10 ? 2 : 0)}
        axis={METRICS.cost.axis} topLabels={2} aria="Cost per time slice"
        xlabels={(i) => (i % every === 0 ? [clock(t.t0 + i * t.w)] : null)}
        tip={(i) => ({ head: label(i), extra: [{ label: "Responses", value: num(t.counts[i]) }] })} />
      <div style={{ marginTop: 16 }}>
        <div className="eyebrow" style={{ marginBottom: 6 }}>Cumulative cost</div>
        <RunningTotal values={t.totals} head={label} fmt={money2} axis={METRICS.cost.axis} aria="Cumulative session cost" dayLabel="This slice" />
      </div>
      <TableView head={["Slice", "Responses", "Cost"]} rows={t.totals.map((v, i) => ({ v, i })).filter((x) => x.v > 0 || t.counts[x.i]).map(({ v, i }) => [label(i), num(t.counts[i]), money2(v)])} />
    </Card>
  );
}

function TokensAndModels({ usage }: { usage: number[][] }) {
  const { D, B } = useData();
  const agg = useMemo(() => {
    const tok = { inp: 0, out: 0, cr: 0, cw: 0 };
    const byModel = new Map<number, { cost: number; n: number }>();
    for (const r of usage) {
      tok.inp += r[SU.inp]; tok.out += r[SU.out]; tok.cr += r[SU.cr]; tok.cw += r[SU.cw];
      const v = byModel.get(r[SU.m]) || { cost: 0, n: 0 };
      v.cost += r[SU.cost]; v.n++; byModel.set(r[SU.m], v);
    }
    return { tok, byModel };
  }, [usage]);
  const T = agg.tok, inSide = T.inp + T.cr + T.cw, all = inSide + T.out;
  const tf = (v: number) => compact(v) + " tok";
  return (
    <Card title="Tokens and models" icon="cpu" sub={inSide ? `Cache hit rate ${((T.cr / inSide) * 100).toFixed(1)}% of input tokens` : "Token counts from each priced response"}>
      <BarList fmt={tf} keepZero={all > 0} empty="No token counts recorded." tipHead="Tokens" rows={[
        { label: "Cache reads", v: T.cr, note: `${pct(T.cr, all)} of tokens` },
        { label: "Cache writes", v: T.cw, note: `${pct(T.cw, all)} of tokens` },
        { label: "Output", v: T.out, note: `${pct(T.out, all)} of tokens` },
        { label: "Uncached input", v: T.inp, note: `${pct(T.inp, all)} of tokens` },
      ]} />
      <div className="eyebrow" style={{ margin: "18px 0 8px" }}>Models used</div>
      <BarList fmt={money2} empty="No priced responses." tipHead="Model"
        rows={[...agg.byModel.entries()].sort((a, b) => b[1].cost - a[1].cost).map(([m, v]) => ({
          label: D.models[m]?.label ?? "?", v: v.cost, color: B.modelColor[m], note: `${num(v.n)} responses · priced as ${D.models[m]?.priced ?? "?"}`,
        }))} />
      <TableView head={["Model", "Responses", "Cost"]}
        rows={[...agg.byModel.entries()].map(([m, v]) => [D.models[m]?.label ?? "?", num(v.n), money2(v.cost)])} />
    </Card>
  );
}

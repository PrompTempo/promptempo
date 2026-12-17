import { useMemo } from "react";
import { Link } from "react-router-dom";
import { useData, useFilters } from "../state";
import { Card, Change, PageHead, TableView, ToolName } from "../components/ui";
import { Icon } from "../components/Icon";
import { BarList, LineChart } from "../components/charts";
import type { BarRow } from "../components/charts";
import type { Agg } from "../data/model";
import { buckets } from "../data/model";
import { cacheSavings } from "../data/extra";
import { F } from "../types";
import { compact, money, money2, num, pct } from "../lib/format";
import { ProjectTable } from "./Projects";

export function Spend() {
  const { R, A, P, PA, search } = useFilters();
  return (
    <>
      <PageHead title="Spend" sub={<><span>{money2(A.cost)} at API prices · {R.label}</span>{P && PA && <span><Change now={A.cost} before={PA.cost} /> against {P.label}</span>}</>}
        right={<Link className="btn" to={{ pathname: "/spend/compare", search }}><Icon name="layers" size={16} />Compare</Link>} />
      <ModelTable />
      <ProjectTable />
      <section className="split2">
        <ByTool />
        <PaidFor />
      </section>
      <Trends />
    </>
  );
}

function topN(map: Map<number, Agg>, n: number, labelOf: (k: number) => string, colorOf: ((k: number) => string) | null,
  noteOf: (k: number, v: Agg) => string, total: number): BarRow[] {
  const arr = [...map.entries()].sort((a, b) => b[1].cost - a[1].cost);
  const rows: BarRow[] = arr.slice(0, n).map(([k, v]) => ({
    label: labelOf(k), v: v.cost, color: colorOf ? colorOf(k) : null, note: noteOf(k, v),
    extra: [{ label: "Responses", value: num(v.n) }, { label: "Share of cost", value: pct(v.cost, total) }],
  }));
  const rest = arr.slice(n);
  if (rest.length) {
    const c = rest.reduce((a, [, v]) => a + v.cost, 0), nn = rest.reduce((a, [, v]) => a + v.n, 0);
    rows.push({ label: `${rest.length} others`, v: c, note: `${num(nn)} responses · ${pct(c, total)}`, color: "var(--other)" });
  }
  return rows;
}

function ByTool() {
  const { D, B } = useData();
  const { A } = useFilters();
  const total = A.cost, empty = "No priced usage in this range.";
  return (
    <Card title="Tools" icon="terminal">
      <BarList fmt={money2} empty={empty} tipHead="Tool"
        rows={topN(A.tools, 8, (k) => D.tools[k].name, (k) => B.toolColor[k], (_k, v) => `${num(v.n)} responses · ${pct(v.cost, total)}`, total)} />
      {D.devices.length > 1 && (
        <>
          <h3 className="h3">Computers</h3>
          <BarList fmt={money2} empty={empty} tipHead="Computer"
            rows={topN(A.devices, 8, (k) => D.devices[k] + (D.devices[k] === D.device ? " (this one)" : ""), null, (_k, v) => `${num(v.n)} responses · ${pct(v.cost, total)}`, total)} />
        </>
      )}
    </Card>
  );
}

const PARTS = [
  { label: "Cache reads", cost: F.ccr, tok: F.cr, color: "var(--s1)", note: "re-reading the conversation" },
  { label: "Cache writes", cost: F.ccw, tok: F.cw, color: "var(--s3)", note: "new context stored" },
  { label: "Output", cost: F.co, tok: F.out, color: "var(--s2)", note: "text, code and tool calls" },
  { label: "Uncached input", cost: F.ci, tok: F.inp, color: "var(--s4)", note: "sent at full price" },
];

function PaidFor() {
  const { B } = useData();
  const { A } = useFilters();
  const sum = PARTS.map((p) => ({ cost: A.facts.reduce((a, r) => a + r[p.cost], 0), tok: A.facts.reduce((a, r) => a + r[p.tok], 0) }));
  const cache = cacheSavings(B, A);
  return (
    <Card title="Kinds of token" icon="receipt">
      <BarList fmt={money2} empty="No priced usage in this range." keepZero={A.cost > 0} tipHead="Kind of token"
        rows={PARTS.map((p, k) => ({ label: p.label, v: sum[k].cost, color: p.color, note: `${pct(sum[k].cost, A.cost)} · ${compact(sum[k].tok)} tokens, ${p.note}` }))} />
      {cache.net > 0 && <p className="sub" style={{ marginTop: 16 }}>Caching saved about {money2(cache.net)}, going by each model's list prices.</p>}
    </Card>
  );
}

function ModelTable() {
  const { D } = useData();
  const { A, PA, P } = useFilters();
  const rows = useMemo(() => {
    const m = new Map<number, number[]>();
    for (const r of A.facts) { const v = m.get(r[F.m]) || [0, 0, 0, 0, 0, 0]; [F.cost, F.n, F.inp, F.out, F.cr, F.cw].forEach((f, i) => (v[i] += r[f])); m.set(r[F.m], v); }
    return [...m].sort((a, b) => b[1][0] - a[1][0]);
  }, [A]);
  return (
    <Card title="Models" icon="cpu">
      <div className="table-wrap"><table>
        <thead><tr><th>Model</th><th className="hide-sm">Tool</th><th className="num">Cost</th>{P && <th className="num">Change</th>}<th className="num">Responses</th><th className="num hide-sm">$/response</th><th className="num hide-sm">Output</th><th className="num hide-sm">Cache reads</th><th className="num hide-sm">Cache writes</th><th className="num hide-sm">Input</th></tr></thead>
        <tbody>
          {rows.map(([k, [cost, n, inp, out, cr, cw]]) => (
            <tr key={k}><td>{D.models[k].label}</td><td className="tool hide-sm"><ToolName t={D.models[k].tool} /></td><td className="num">{money2(cost)}</td>{P && <td className="num"><Change now={cost} before={PA?.models.get(k)?.cost || 0} /></td>}
              <td className="num">{num(n)}</td><td className="num hide-sm">{n ? money(cost / n, 3) : "–"}</td><td className="num hide-sm">{compact(out)}</td><td className="num hide-sm">{compact(cr)}</td><td className="num hide-sm">{compact(cw)}</td><td className="num hide-sm">{compact(inp)}</td></tr>
          ))}
          {!rows.length && <tr><td colSpan={10} className="empty">No priced usage in this range.</td></tr>}
        </tbody>
      </table></div>
    </Card>
  );
}

function Trends() {
  const { D } = useData();
  const { A, R, V } = useFilters();
  const Bk = useMemo(() => buckets(D, R, 21), [D, R]);
  const pts = useMemo(() => Bk.map((b) => {
    let cost = 0, p = 0, n = 0, inp = 0, cr = 0, cw = 0;
    for (let d = b.s; d <= b.e; d++) { cost += V.day("cost", d); p += V.day("prompts", d); n += V.day("responses", d); }
    for (const r of A.facts) if (r[F.d] >= b.s && r[F.d] <= b.e) { inp += r[F.inp]; cr += r[F.cr]; cw += r[F.cw]; }
    return { b, cost, p, n, hit: inp + cr + cw > 0 ? cr / (inp + cr + cw) : null };
  }), [Bk, A, V]);
  const weekly = Bk.length > 0 && Bk[0].s !== Bk[0].e;
  return (
    <Card title={weekly ? "Week by week" : "Day by day"} icon="trending-up">
        <div className="trio">
          <div>
            <h3>Cost per prompt</h3><p className="sub">API-equivalent cost divided by prompts typed</p>
            <LineChart label="Cost per prompt" fmt={(v) => money(v, 2)}
              pts={pts.map((x) => ({ x: x.b.x, label: x.b.label, v: x.p > 0 ? x.cost / x.p : null, extra: [{ label: "Prompts", value: num(x.p) }, { label: "Cost", value: money2(x.cost) }] }))} />
          </div>
          <div>
            <h3>Cache hit rate</h3><p className="sub">Share of input tokens read from cache</p>
            <LineChart label="Cache hit rate" fmt={(v) => (v * 100).toFixed(0) + "%"} fixedMax={1}
              pts={pts.map((x) => ({ x: x.b.x, label: x.b.label, v: x.hit }))} />
          </div>
          <div>
            <h3>Responses per prompt</h3><p className="sub">Model turns for each message you send</p>
            <LineChart label="Responses per prompt" fmt={(v) => v.toFixed(1)}
              pts={pts.map((x) => ({ x: x.b.x, label: x.b.label, v: x.p > 0 && x.n > 0 ? x.n / x.p : null, extra: [{ label: "Responses", value: num(x.n) }, { label: "Prompts", value: num(x.p) }] }))} />
          </div>
        </div>
        <TableView head={[weekly ? "Week of" : "Day", "Cost per prompt", "Cache hit rate", "Responses per prompt"]}
          rows={pts.filter((x) => x.p > 0 || x.hit != null).map((x) => [x.b.x, x.p > 0 ? money(x.cost / x.p, 2) : "–", x.hit != null ? (x.hit * 100).toFixed(1) + "%" : "–", x.p > 0 ? (x.n / x.p).toFixed(1) : "–"])} />
    </Card>
  );
}

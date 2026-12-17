import { useMemo } from "react";
import { useData, useFilters } from "../state";
import { Card, Change, Tiles, TableView } from "../components/ui";
import type { TileDef } from "../components/ui";
import { FilterBar } from "../components/FilterBar";
import { Profile } from "../components/profile";
import { projection } from "../data/extra";
import { dayXLabels } from "../lib/labels";
import { Legend, StackedBars } from "../components/charts";
import { compact, fmtDay, money, money2, num, signedPct } from "../lib/format";

/** Opens with the all-time profile. The filters sit under it, right above the part they change. */
export function Overview() {
  return (
    <>
      <Profile />
      <div className="range-part">
        <FilterBar parts={["range", "metric", "tools"]} />
        <Summary />
        <Daily />
      </div>
    </>
  );
}

function Summary() {
  const { D, B } = useData();
  const { V, R, A, P, PA } = useFilters();
  const ND = B.ND;
  const dayCost = (d: number) => (d >= 0 && d < ND ? V.day("cost", d) : 0);
  const sumBack = (from: number) => { let s = 0; for (let k = 0; k < 7; k++) s += dayCost(from - k); return s; };
  const last7 = sumBack(ND - 1), prev7 = sumBack(ND - 8);
  const ch = prev7 > 0 ? ((last7 - prev7) / prev7) * 100 : null;
  const [dollars, cents] = A.cost.toFixed(2).split(".");
  const pace = projection(D, B, V);
  const tiles: TileDef[] = [
    { label: "Today", icon: "sun", v: money(dayCost(ND - 1), 2), d: ND ? `${num(V.day("prompts", ND - 1))} prompts · ${fmtDay(D.days[ND - 1])}` : "" },
    { label: "Last 7 days", icon: "calendar-range", v: money2(last7), d: ch === null ? "no prior week" : `${signedPct(ch)} vs prior 7 days`, cls: ch === null ? "" : ch >= 0 ? "up" : "down" },
    { label: "This month", icon: "trending-up", v: pace ? money2(pace.soFar) : "–", d: pace ? `about ${money(pace.total, 0)} by month end (estimated)` : "" },
    { label: "Cost per prompt", icon: "message-square", v: A.prompts ? money(A.cost / A.prompts, 2) : "–", d: R.label },
  ];
  return (
    <section className="summary">
      <div className="card hero">
        <div className="eyebrow">{R.label}, at API prices</div>
        <div className="value">${Number(dollars).toLocaleString("en-US")}<small>.{cents}</small></div>
        {P && PA && <p className="versus"><Change now={A.cost} before={PA.cost} /> against {P.label}{PA.cost > 0 && ` (${signedPct(((A.cost - PA.cost) / PA.cost) * 100)})`}</p>}
        <div className="kv">
          <span><b>{num(A.prompts)}</b> prompts</span>
          <span><b>{num(A.calls)}</b> tool calls</span>
          <span><b>{A.active} of {R.days}</b> days active</span>
        </div>
      </div>
      <Tiles tiles={tiles} />
    </section>
  );
}

function Daily() {
  const { D, B } = useData();
  const { V, R, M, f } = useFilters();
  const rows = useMemo(() => { const out: Float64Array[] = []; for (let d = R.s; d <= R.e; d++) out.push(V.DT[f.metric][d]); return out; }, [V, R, f.metric]);
  const keys = V.presentTools(rows);
  const days = D.days.slice(R.s, R.e + 1);
  return (
    <Card title={`${M.label} by day · ${R.label}`} icon="calendar-days" sub="Local time. Hover a day for the breakdown."
      right={<Legend items={keys.map((k) => ({ label: D.tools[k].name, color: B.toolColor[k] }))} />}>
      <StackedBars rows={rows} keys={keys} color={(k) => B.toolColor[k]} name={(k) => D.tools[k].name}
        fmt={M.fmt} short={M.short} axis={M.axis} aria={`${M.label} per day`}
        xlabels={dayXLabels(days, rows.length)}
        empty={f.metric === "cost" ? "No priced usage in this range." : `No ${M.lower} in this range.`}
        tip={(i) => {
          const d = R.s + i;
          return {
            head: fmtDay(days[i]),
            extra: f.metric === "cost"
              ? [{ label: "Prompts", value: num(V.day("prompts", d)) }, { label: "Tool calls", value: num(V.day("calls", d)) }]
              : [{ label: "Cost", value: money2(V.day("cost", d)) }],
          };
        }} />
      <TableView summary="Day-by-day table" head={["Day", "Cost", "Prompts", "Responses", "Tool calls", "Output tokens", "$ / prompt"]}
        rows={days.map((ds, i) => {
          const d = R.s + i, c = V.day("cost", d), p = V.day("prompts", d), n = V.day("responses", d);
          return { ds, c, p, n, d };
        }).filter((x) => x.c > 0.005 || x.p || x.n).reverse().map(({ ds, c, p, n, d }) => [
          fmtDay(ds), money2(c), num(p), num(n), num(V.day("calls", d)), compact(V.day("output", d)), p ? money(c / p, 2) : "–",
        ])} />
    </Card>
  );
}


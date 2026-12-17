import { useEffect, useState } from "react";
import { useData, useFilters } from "../state";
import { METRICS, METRIC_KEYS, monthName, shortDay } from "../lib/format";
import type { RangeKind } from "../data/model";
import { Icon } from "./Icon";

/** What a page follows. The bar shows only those rows, so it never offers a control that does nothing. */
export type FilterPart = "range" | "metric" | "tools";

const PRESETS: [RangeKind, string][] = [["7d", "7d"], ["30d", "30d"], ["90d", "90d"], ["all", "All"]];

export function FilterBar({ parts }: { parts: FilterPart[] }) {
  const { D, B } = useData();
  const { f, setF, R } = useFilters();
  const [custom, setCustom] = useState(f.range === "custom");
  const [from, setFrom] = useState(f.from || R.first);
  const [to, setTo] = useState(f.to || R.last);
  useEffect(() => { if (f.range === "custom") setCustom(true); }, [f.range]);
  useEffect(() => { setFrom(R.first); setTo(R.last); }, [R.first, R.last]);

  const toggleTool = (id: string) =>
    setF({ hideTools: f.hideTools.includes(id) ? f.hideTools.filter((x) => x !== id) : [...f.hideTools, id] });
  const toggleDev = (n: string) =>
    setF({ hideDevices: f.hideDevices.includes(n) ? f.hideDevices.filter((x) => x !== n) : [...f.hideDevices, n] });
  const applyCustom = (a: string, b: string) => {
    if (a && b) setF({ range: "custom", from: a <= b ? a : b, to: a <= b ? b : a, month: null });
  };
  const first = D.days[0] || D.today, last = D.days[D.days.length - 1] || D.today;

  return (
    <div className="filters" role="group" aria-label="Filters">
      <div className="frow">
        <span className="flabel">Range</span>
        <div className="seg" role="group" aria-label="Date range">
          {PRESETS.map(([k, label]) => (
            <button key={k} type="button" aria-pressed={f.range === k}
              onClick={() => { setCustom(false); setF({ range: k, month: null, from: null, to: null }); }}>{label}</button>
          ))}
          <button type="button" aria-pressed={f.range === "custom" || (custom && f.range !== "month")} aria-expanded={custom}
            onClick={() => setCustom((c) => !c)}>Custom</button>
        </div>
        <select className={"pick" + (f.range === "month" ? " on" : "")} aria-label="Pick a month" value={f.range === "month" ? f.month || "" : ""}
          onChange={(e) => { if (e.target.value) { setCustom(false); setF({ range: "month", month: e.target.value, from: null, to: null }); } }}>
          <option value="">Month…</option>
          {[...B.months].reverse().map((m) => <option key={m.key} value={m.key}>{monthName(m.key)}</option>)}
        </select>
        {custom && (
          <span className="custom">
            <input type="date" aria-label="From" min={first} max={last} value={from}
              onChange={(e) => { setFrom(e.target.value); applyCustom(e.target.value, to); }} />
            <span className="muted">to</span>
            <input type="date" aria-label="To" min={first} max={last} value={to}
              onChange={(e) => { setTo(e.target.value); applyCustom(from, e.target.value); }} />
          </span>
        )}
        <span className="rangenote" title={R.label}>{R.days ? `${shortDay(R.first)} – ${shortDay(R.last)} · ${R.days}d` : "no days"}</span>
      </div>
      {parts.length > 1 && <div className="frow">
        {parts.includes("metric") && <><span className="flabel">Metric</span>
        <div className="seg" role="group" aria-label="Metric for time charts">
          {METRIC_KEYS.map((k) => (
            <button key={k} type="button" aria-pressed={f.metric === k} onClick={() => setF({ metric: k })}>{METRICS[k].label}</button>
          ))}
        </div></>}
        <div className="chips" role="group" aria-label="Tools">
          {D.tools.map((t, i) => (
            <button key={t.id} type="button" className="chip" aria-pressed={!f.hideTools.includes(t.id)} onClick={() => toggleTool(t.id)}
              title={t.token_data ? `${t.vendor}` : "Chats only: this tool stores no token counts, so it has no cost"}>
              <i className="dot" style={{ background: B.toolColor[i] }} />{t.name}
            </button>
          ))}
        </div>
        {D.devices.length > 1 && (
          <div className="chips" role="group" aria-label="Devices">
            {D.devices.map((n) => (
              <button key={n} type="button" className="chip dev" aria-pressed={!f.hideDevices.includes(n)} onClick={() => toggleDev(n)}>
                <Icon name={n === D.device ? "laptop" : "server"} size={14} />
                {n}{n === D.device ? " (this)" : ""}
              </button>
            ))}
          </div>
        )}
      </div>}
    </div>
  );
}

// App-wide state: the payload, the mode, URL-synced filters and the derived aggregates.
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router-dom";
import type { Payload } from "./types";
import type { Mode } from "./data/api";
import { api } from "./data/api";
import type { Base, Filters, Range, RangeAgg, RangeKind, View } from "./data/model";
import { DEFAULT_FILTERS, aggregate, buildBase, buildView, resolveRange } from "./data/model";
import { before, buildWork } from "./data/extra";
import type { Work } from "./data/extra";
import type { MetricDef, MetricKey } from "./lib/format";
import { METRICS, METRIC_KEYS } from "./lib/format";

// ---------- payload ----------
interface DataCtx { D: Payload; B: Base; mode: Mode; live: boolean; reload: () => Promise<void> }
const DataContext = createContext<DataCtx | null>(null);

export function DataProvider({ initial, mode, children }: { initial: Payload; mode: Mode; children: ReactNode }) {
  const [D, setD] = useState(initial);
  const B = useMemo(() => buildBase(D), [D]);
  const reload = useCallback(async () => { setD(await api.data()); }, []);
  const value = useMemo(() => ({ D, B, mode, live: mode !== "static", reload }), [D, B, mode, reload]);
  return <DataContext.Provider value={value}>{children}</DataContext.Provider>;
}
export function useData(): DataCtx {
  const c = useContext(DataContext);
  if (!c) throw new Error("useData outside DataProvider");
  return c;
}

// ---------- filters in the URL ----------
const FILTER_KEYS = ["range", "month", "from", "to", "metric", "hide", "hidedev"];
const RANGES: RangeKind[] = ["7d", "30d", "90d", "all"];

function parseFilters(p: URLSearchParams): Filters {
  const f: Filters = { ...DEFAULT_FILTERS, hideTools: [], hideDevices: [] };
  const r = p.get("range");
  if (r && (RANGES as string[]).includes(r)) f.range = r as RangeKind;
  const month = p.get("month"), from = p.get("from"), to = p.get("to");
  if (month && /^\d{4}-\d{2}$/.test(month)) { f.range = "month"; f.month = month; }
  else if (from && to && /^\d{4}-\d{2}-\d{2}$/.test(from) && /^\d{4}-\d{2}-\d{2}$/.test(to)) { f.range = "custom"; f.from = from; f.to = to; }
  const m = p.get("metric");
  if (m && (METRIC_KEYS as string[]).includes(m)) f.metric = m as MetricKey;
  const hide = p.get("hide"); if (hide) f.hideTools = hide.split(",").filter(Boolean);
  const hd = p.get("hidedev"); if (hd) f.hideDevices = hd.split(",").filter(Boolean);
  return f;
}

function writeFilters(p: URLSearchParams, f: Filters) {
  for (const k of FILTER_KEYS) p.delete(k);
  if (f.range === "month" && f.month) p.set("month", f.month);
  else if (f.range === "custom" && f.from && f.to) { p.set("from", f.from); p.set("to", f.to); }
  else if (f.range !== DEFAULT_FILTERS.range) p.set("range", f.range);
  if (f.metric !== "cost") p.set("metric", f.metric);
  if (f.hideTools.length) p.set("hide", f.hideTools.join(","));
  if (f.hideDevices.length) p.set("hidedev", f.hideDevices.join(","));
}

interface FilterCtx {
  f: Filters;
  setF: (patch: Partial<Filters>) => void;
  /** Query string with only the global filters, for links between pages. */
  search: string;
  V: View; R: Range; A: RangeAgg; M: MetricDef;
  /** The period of the same length just before, when the history goes back that far. */
  P: Range | null; PA: RangeAgg | null;
  goMonth: (key: string) => void;
}
const FilterContext = createContext<FilterCtx | null>(null);

export function FilterProvider({ children }: { children: ReactNode }) {
  const { D, B } = useData();
  const [params, setParams] = useSearchParams();
  const key = FILTER_KEYS.map((k) => params.get(k) || "").join("|");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const f = useMemo(() => parseFilters(params), [key]);
  const setF = useCallback((patch: Partial<Filters>) => {
    setParams((prev) => {
      const next = new URLSearchParams(prev);
      writeFilters(next, { ...parseFilters(prev), ...patch });
      return next;
    }, { replace: true });
  }, [setParams]);
  const hideKey = f.hideTools.join(",") + "|" + f.hideDevices.join(",");
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const V = useMemo(() => buildView(D, B, f), [D, B, hideKey]);
  const R = useMemo(() => resolveRange(D, B, f), [D, B, f]);
  const A = useMemo(() => aggregate(V, R), [V, R]);
  const P = useMemo(() => before(D, B, f, R), [D, B, f, R]);
  const PA = useMemo(() => (P ? aggregate(V, P) : null), [V, P]);
  const search = useMemo(() => {
    const p = new URLSearchParams();
    writeFilters(p, f);
    const t = params.get("theme"); if (t) p.set("theme", t);
    const s = p.toString();
    return s ? "?" + s : "";
  }, [f, params]);
  const goMonth = useCallback((k: string) => setF({ range: "month", month: k, from: null, to: null }), [setF]);
  const value = useMemo(() => ({ f, setF, search, V, R, A, P, PA, M: METRICS[f.metric], goMonth }), [f, setF, search, V, R, A, P, PA, goMonth]);
  return <FilterContext.Provider value={value}>{children}</FilterContext.Provider>;
}
export function useFilters(): FilterCtx {
  const c = useContext(FilterContext);
  if (!c) throw new Error("useFilters outside FilterProvider");
  return c;
}

// Time agents worked takes a pass over every response, so it's built once per filter and only when a page asks.
const work = new WeakMap<View, Work>();
export function useWork(): Work {
  const { D, B } = useData(), { V } = useFilters();
  let w = work.get(V);
  if (!w) work.set(V, (w = buildWork(D, B, V)));
  return w;
}

// ---------- theme ----------
export type Theme = "auto" | "light" | "dark";
const THEME_KEY = "promptempo-theme";
export function useTheme(): [Theme, () => void] {
  const loc = useLocation();
  const forced = new URLSearchParams(loc.search).get("theme");
  const [theme, setTheme] = useState<Theme>(() => {
    try {
      const t = localStorage.getItem(THEME_KEY);
      if (t === "light" || t === "dark") return t;
    } catch { /* storage blocked */ }
    return "auto";
  });
  const eff: Theme = forced === "light" || forced === "dark" ? forced : theme;
  useEffect(() => {
    if (eff === "auto") document.documentElement.removeAttribute("data-theme");
    else document.documentElement.setAttribute("data-theme", eff);
  }, [eff]);
  const cycle = useCallback(() => {
    setTheme((t) => {
      const n: Theme = t === "auto" ? "light" : t === "light" ? "dark" : "auto";
      try { localStorage.setItem(THEME_KEY, n); } catch { /* ignore */ }
      return n;
    });
  }, []);
  return [eff, cycle];
}

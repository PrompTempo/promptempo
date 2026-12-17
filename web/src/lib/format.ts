// Number, date and duration formatting.

const grp = (s: string) => s.replace(/\B(?=(\d{3})+(?!\d))/g, ",");

export const money = (v: number, dp?: number) => {
  const neg = v < 0 ? "−" : "";
  v = Math.abs(v);
  const s = dp === undefined ? (v >= 100 ? v.toFixed(0) : v.toFixed(2)) : v.toFixed(dp);
  return neg + "$" + grp(s);
};
export const money2 = (v: number) => money(v, 2);
export const num = (v: number) => Math.round(v).toLocaleString("en-US");
export const compact = (v: number): string => {
  const a = Math.abs(v);
  if (a >= 1e9) return (v / 1e9).toFixed(2) + "B";
  if (a >= 1e6) return (v / 1e6).toFixed(1) + "M";
  if (a >= 1e4) return (v / 1e3).toFixed(0) + "K";
  if (a >= 1e3) return (v / 1e3).toFixed(1) + "K";
  return String(Math.round(v));
};
export const bytes = (v: number) =>
  v >= 1e9 ? (v / 1e9).toFixed(2) + " GB" : v >= 1e6 ? (v / 1e6).toFixed(1) + " MB" : v >= 1e3 ? (v / 1e3).toFixed(0) + " KB" : v + " B";
export const pct = (a: number, b: number) => (b > 0 ? a > 0 && a / b < 0.0005 ? "<0.1%" : ((a / b) * 100).toFixed(a / b >= 0.1 ? 0 : 1) + "%" : "–");
export const signedPct = (ch: number | null) => (ch == null ? "–" : `${ch >= 0 ? "+" : "−"}${Math.abs(ch).toFixed(0)}%`);

export const WD = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
export const MO = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export const parseDay = (s: string) => {
  const [y, m, d] = s.split("-").map(Number);
  return new Date(y, m - 1, d);
};
export const isoDay = (dt: Date) =>
  `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}-${String(dt.getDate()).padStart(2, "0")}`;
export const fmtDay = (s: string) => {
  const d = parseDay(s);
  return `${WD[d.getDay()]} ${MO[d.getMonth()]} ${d.getDate()}`;
};
export const shortDay = (s: string) => {
  const d = parseDay(s);
  return `${MO[d.getMonth()]} ${d.getDate()}`;
};
export const longDay = (s: string) => {
  const d = parseDay(s);
  return `${MO[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
};
export const monthName = (k: string) => {
  const [y, m] = k.split("-").map(Number);
  return `${MO[m - 1]} ${y}`;
};
export const hourLabel = (h: number) => (h === 0 ? "12a" : h < 12 ? h + "a" : h === 12 ? "12p" : h - 12 + "p");
export const hourRange = (h: number) => `${hourLabel(h)}–${hourLabel((h + 1) % 24)}`;
export const ago = (s: number) =>
  s < 90 ? `${Math.round(s)}s` : s < 5400 ? `${Math.round(s / 60)} min` : s < 172800 ? `${Math.floor(s / 3600)}h ${Math.round((s % 3600) / 60)}m` : `${Math.round(s / 86400)} days`;
export const dur = (h: number) =>
  h < 1 / 60 ? "<1 min" : h < 1 ? `${Math.round(h * 60)} min` : h < 48 ? `${h.toFixed(h < 10 ? 1 : 0)} h` : `${(h / 24).toFixed(1)} days`;
export const clock = (ts: number) => {
  const d = new Date(ts * 1000);
  return `${MO[d.getMonth()]} ${d.getDate()} ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
};

export const niceMax = (v: number) => {
  if (!(v > 0)) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p;
  return 10 * p;
};

/** A round gridline step >= v (1, 2, 2.5, 5 × 10^k); integer-only steps for counts. */
export const niceStep = (v: number, integer = false) => {
  if (!(v > 0)) return 1;
  if (integer && v <= 1) return 1;
  const p = Math.pow(10, Math.floor(Math.log10(v)));
  for (const m of [1, 2, 2.5, 5, 10]) {
    const s = m * p;
    if (s >= v && (!integer || Number.isInteger(s))) return s;
  }
  return 10 * p;
};
const trim = (v: number, dp: number) => String(+v.toFixed(dp));
/** Axis labels for counts: exact below 10K, else compact with enough precision for quarter steps. */
export const axisCount = (v: number) => (Math.abs(v) < 1e4 ? (Number.isInteger(v) ? grp(String(v)) : trim(v, 2)) : Math.abs(v) < 1e6 ? trim(v / 1e3, 1) + "K" : Math.abs(v) < 1e9 ? trim(v / 1e6, 2) + "M" : trim(v / 1e9, 2) + "B");

export type MetricKey = "cost" | "prompts" | "responses" | "output";
export interface MetricDef {
  key: MetricKey;
  label: string;
  lower: string;
  fmt: (v: number) => string;
  short: (v: number) => string;
  axis: (v: number) => string;
}
export const METRICS: Record<MetricKey, MetricDef> = {
  cost: {
    key: "cost", label: "Cost", lower: "cost", fmt: money2, short: (v) => money(v, v < 10 ? 2 : 0),
    axis: (v) => "$" + (v < 100 ? trim(v, 2) : grp(Math.round(v).toString())),
  },
  prompts: { key: "prompts", label: "Prompts", lower: "prompts", fmt: num, short: compact, axis: axisCount },
  responses: { key: "responses", label: "Responses", lower: "responses", fmt: num, short: compact, axis: axisCount },
  output: { key: "output", label: "Output tokens", lower: "output tokens", fmt: (v) => compact(v) + " tok", short: compact, axis: axisCount },
};
export const METRIC_KEYS: MetricKey[] = ["cost", "prompts", "responses", "output"];

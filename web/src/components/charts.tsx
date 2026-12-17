// Hand-written SVG charts: stacked bars, running total,
// small-multiple lines with crosshair, heat grids, calendar, horizontal bar lists, legends.
import { useLayoutEffect, useRef, useState } from "react";
import type { KeyboardEvent, PointerEvent as RPointerEvent, ReactNode, RefObject } from "react";
import { hoverProps, tip } from "./Tooltip";
import type { TipRow } from "./Tooltip";
import { MO, WD, hourLabel, longDay, niceMax, niceStep, parseDay } from "../lib/format";

// ---------- layout helpers ----------
function useWidth<T extends HTMLElement>(): [RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(0);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const read = () => setW(Math.floor(el.getBoundingClientRect().width));
    read();
    if (typeof ResizeObserver === "undefined") return;
    let raf = 0;
    const ro = new ResizeObserver(() => { cancelAnimationFrame(raf); raf = requestAnimationFrame(read); });
    ro.observe(el);
    return () => { ro.disconnect(); cancelAnimationFrame(raf); };
  }, []);
  return [ref, w];
}

const activate = (fn: () => void) => (e: KeyboardEvent) => {
  if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fn(); }
};

function topRounded(x: number, y: number, w: number, h: number, r: number) {
  r = Math.min(r, h, w / 2);
  return `M${x},${y + h} V${y + r} Q${x},${y} ${x + r},${y} H${x + w - r} Q${x + w},${y} ${x + w},${y + r} V${y + h} Z`;
}

export function Empty({ children }: { children: ReactNode }) {
  return <div className="empty">{children}</div>;
}

interface LegendItem { label: string; color: string }
export function Legend({ items, className }: { items: LegendItem[]; className?: string }) {
  if (items.length < 2) return null;
  return (
    <div className={"legend" + (className ? " " + className : "")}>
      {items.map((it, i) => (
        <span key={i}><i style={{ background: it.color }} />{it.label}</span>
      ))}
    </div>
  );
}
/** Legend that always renders (used for sequential scales, where one swatch still needs a key). */
export function ScaleLegend({ items }: { items: LegendItem[] }) {
  if (!items.length) return null;
  return (
    <div className="legend scale">
      {items.map((it, i) => <span key={i}><i style={{ background: it.color }} />{it.label}</span>)}
    </div>
  );
}

/** Horizontal lines with their values on the left. The lowest one is the axis. */
function Grid({ at, l, r, y, label, gap = 8 }: { at: number[]; l: number; r: number; y: (v: number) => number; label: (v: number) => string; gap?: number }) {
  return (
    <>
      {at.map((v, i) => (
        <g key={i}>
          <line x1={l} x2={r} y1={y(v)} y2={y(v)} stroke={i ? "var(--grid)" : "var(--axis)"} />
          <text x={l - gap} y={y(v) + 4} textAnchor="end">{label(v)}</text>
        </g>
      ))}
    </>
  );
}

/** Where the pointer is inside a chart W units wide. */
function pointerX(e: RPointerEvent<SVGRectElement>, W: number) {
  const r = e.currentTarget.ownerSVGElement!.getBoundingClientRect();
  return (e.clientX - r.left) * (W / r.width);
}

const between = (i: number, n: number) => Math.max(0, Math.min(n - 1, i));

/** A line that stops where there's no value. */
function linePath(values: (number | null)[], X: (i: number) => number, Y: (v: number) => number) {
  let d = "", pen = false;
  values.forEach((v, i) => {
    if (v != null) d += `${pen ? "L" : "M"}${X(i).toFixed(1)},${Y(v).toFixed(1)} `;
    pen = v != null;
  });
  return d;
}

// ---------- stacked bars ----------
interface StackedBarsProps {
  rows: ArrayLike<number>[];
  keys: number[];
  color: (k: number) => string;
  name: (k: number) => string;
  fmt: (v: number) => string;
  short?: (v: number) => string;
  axis: (v: number) => string;
  height?: number;
  xlabels?: (i: number, band: number) => (string | null)[] | null;
  tip: (i: number) => { head: string; extra?: TipRow[]; foot?: string };
  onClick?: (i: number) => void;
  sel?: (i: number) => boolean;
  clip?: number; // index excluded from the y scale (shown off-scale)
  ymax?: number;
  maxBar?: number;
  minSlots?: number;
  topLabels?: number;
  empty?: string;
  aria: string;
  hideTotal?: boolean;
}

export function StackedBars(o: StackedBarsProps) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const [hover, setHover] = useState(-1);
  const totals = o.rows.map((r) => o.keys.reduce((a, k) => a + (r[k] || 0), 0));
  const hasData = Math.max(0, ...totals) > 0;
  let body: ReactNode = null;
  if (!hasData) body = <Empty>{o.empty || "Nothing in this range."}</Empty>;
  else if (W > 0) {
    const H = o.height || (W < 560 ? 220 : 250);
    const m = { l: 52, r: 8, t: 22, b: o.xlabels ? 36 : 10 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const scaleVals = totals.filter((_, i) => i !== o.clip);
    // four gridlines at round values: pick a nice quarter, not a nice max
    const ints = o.rows.every((r) => o.keys.every((k) => Number.isInteger(r[k] || 0)));
    const ymax = o.ymax || niceStep((Math.max(...scaleVals, 1e-9) * 1.05) / 4, ints) * 4;
    const y = (v: number) => m.t + ih - (Math.min(v, ymax) / ymax) * ih;
    const n = o.rows.length, band = iw / Math.max(n, o.minSlots || 1);
    const bw = Math.max(1, Math.min(o.maxBar || 26, band * 0.66));
    const top = band >= 14 ? [...totals.keys()].sort((a, b) => totals[b] - totals[a]).slice(0, o.topLabels ?? 3).filter((i) => totals[i] > 0) : [];
    const short = o.short || o.fmt;
    body = (
      <svg viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label={o.aria}>
        <Grid at={[0, 1, 2, 3, 4].map((i) => (ymax / 4) * i)} l={m.l} r={W - m.r} y={y} label={o.axis} />
        {o.rows.map((r, i) => {
          const cx = m.l + band * i + band / 2, x = cx - bw / 2;
          const segs = o.keys.filter((k) => (r[k] || 0) > 0);
          let acc = 0;
          const marks = segs.map((k, j) => {
            const y0 = y(acc), y1 = y(acc + r[k]);
            acc += r[k];
            const hgt = Math.max(0, y0 - y1 - (j > 0 && bw > 3 ? 2 : 0));
            if (hgt <= 0.3) return null;
            const fill = o.color(k);
            return j === segs.length - 1
              ? <path key={k} d={topRounded(x, y1, bw, hgt, bw > 6 ? 4 : 1)} fill={fill} />
              : <rect key={k} x={x} y={y1} width={bw} height={hgt} fill={fill} />;
          });
          const xl = o.xlabels ? o.xlabels(i, band) : null;
          const t = () => {
            const tt = o.tip(i);
            return {
              head: tt.head,
              rows: [...segs.map((k) => ({ label: o.name(k), value: o.fmt(r[k]), color: o.color(k) })), ...(tt.extra || [])],
              total: o.hideTotal || segs.length < 2 ? undefined : { label: "Total", value: o.fmt(totals[i]) },
              foot: tt.foot,
            };
          };
          return (
            <g key={i}>
              {o.sel && o.sel(i) && <rect x={m.l + band * i} y={m.t} width={band} height={ih} fill="var(--sel)" />}
              <g className={"col" + (hover === i ? " on" : "")}>{marks}</g>
              {i === o.clip ? (
                <text x={cx + 6} y={m.t - 8} className="lbl-strong">{`${o.fmt(totals[i])} ↑ off scale`}</text>
              ) : top.includes(i) ? (
                <text x={cx} y={y(totals[i]) - 6} textAnchor="middle" className="lbl-strong">{short(totals[i])}</text>
              ) : null}
              {xl && xl[0] != null && <text x={cx} y={H - m.b + 16} textAnchor="middle">{xl[0]}</text>}
              {xl && xl[1] && <text x={cx} y={H - m.b + 30} textAnchor="middle">{xl[1]}</text>}
              <rect
                className={"hit" + (o.onClick ? " click" : "")}
                x={m.l + band * i} y={m.t} width={band} height={ih + (o.xlabels ? 20 : 0)}
                tabIndex={totals[i] > 0 ? 0 : -1}
                aria-label={`${o.tip(i).head}: ${o.fmt(totals[i])}`}
                {...hoverProps(t, () => setHover(i), () => setHover(-1))}
                onClick={o.onClick ? () => o.onClick!(i) : undefined}
                onKeyDown={o.onClick ? activate(() => o.onClick!(i)) : undefined}
              />
            </g>
          );
        })}
      </svg>
    );
  }
  return <div className="chart" ref={ref}>{body}</div>;
}

// ---------- running total (area + line, crosshair) ----------
export function RunningTotal({ values, head, fmt, axis, height = 110, aria, dayLabel = "That day" }: {
  values: number[]; head: (i: number) => string; fmt: (v: number) => string; axis: (v: number) => string;
  height?: number; aria: string; dayLabel?: string;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const [hi, setHi] = useState(-1);
  const n = values.length;
  const cum: number[] = [];
  values.reduce((a, v, i) => (cum[i] = a + v), 0);
  let body: ReactNode = null;
  if (n && cum[n - 1] > 0 && W > 0) {
    const H = height, m = { l: 52, r: 8, t: 16, b: 8 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const ymax = niceMax(cum[n - 1] * 1.08), band = iw / n;
    const X = (i: number) => m.l + band * i + band / 2, Y = (v: number) => m.t + ih - (v / ymax) * ih;
    const pts = cum.map((v, i) => `${X(i).toFixed(1)},${Y(v).toFixed(1)}`);
    const move = (e: RPointerEvent<SVGRectElement>) => {
      const i = between(Math.floor((pointerX(e, W) - m.l) / band), n);
      setHi(i);
      tip.show(e, { head: head(i), rows: [{ label: dayLabel, value: fmt(values[i]) }], total: { label: "Running total", value: fmt(cum[i]) } });
    };
    body = (
      <svg viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label={aria}>
        <Grid at={[0, ymax / 2, ymax]} l={m.l} r={W - m.r} y={Y} label={axis} />
        <path d={`M${X(0)},${Y(0)} L${pts.join(" L")} L${X(n - 1)},${Y(0)} Z`} fill="var(--wash)" />
        <path d={`M${pts.join(" L")}`} fill="none" stroke="var(--s1)" strokeWidth={2} strokeLinejoin="round" />
        <circle cx={X(n - 1)} cy={Y(cum[n - 1])} r={4} fill="var(--s1)" stroke="var(--surface)" strokeWidth={2} />
        <text x={X(n - 1) - 8} y={Y(cum[n - 1]) - 8} textAnchor="end" className="lbl-strong">{fmt(cum[n - 1])}</text>
        {hi >= 0 && <line x1={X(hi)} x2={X(hi)} y1={m.t} y2={m.t + ih} stroke="var(--axis)" />}
        {hi >= 0 && <circle cx={X(hi)} cy={Y(cum[hi])} r={4} fill="var(--s1)" stroke="var(--surface)" strokeWidth={2} />}
        <rect className="hit" x={m.l} y={0} width={iw} height={H} onPointerMove={move} onPointerLeave={() => { setHi(-1); tip.hide(); }} />
      </svg>
    );
  }
  return <div className="chart" ref={ref}>{body}</div>;
}

// ---------- line chart (small multiple, crosshair) ----------
interface LinePt { x: string; label: string; v: number | null; extra?: TipRow[] }
export function LineChart({ pts, fmt, label, fixedMax, height = 150 }: {
  pts: LinePt[]; fmt: (v: number) => string; label: string; fixedMax?: number; height?: number;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const [hi, setHi] = useState(-1);
  const ok = (v: number | null): v is number => v != null && isFinite(v);
  const vals = pts.map((p) => p.v).filter(ok);
  let body: ReactNode = null;
  if (vals.length < 2) body = <Empty>Not enough data in this range.</Empty>;
  else if (W > 0) {
    const H = height, m = { l: 46, r: 12, t: 18, b: 22 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b, n = pts.length;
    const ymax = fixedMax || niceMax(Math.max(...vals) * 1.1);
    const X = (i: number) => m.l + (n === 1 ? iw / 2 : (iw * i) / (n - 1)), Y = (v: number) => m.t + ih - (v / ymax) * ih;
    // isolated points (no neighbours) need a dot to be visible
    const lone = pts.map((p, i) => ok(p.v) && !ok(pts[i - 1]?.v ?? null) && !ok(pts[i + 1]?.v ?? null));
    const lastI = pts.map((p) => ok(p.v)).lastIndexOf(true);
    const lv = pts[lastI].v as number;
    const move = (e: RPointerEvent<SVGRectElement>) => {
      const i = between(Math.round((pointerX(e, W) - m.l) / (iw / Math.max(1, n - 1))), n);
      setHi(i);
      const p = pts[i];
      tip.show(e, { head: p.label || p.x, rows: [{ label, value: ok(p.v) ? fmt(p.v) : "no data" }, ...(p.extra || [])] });
    };
    body = (
      <svg viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label={label}>
        <Grid at={[0, ymax / 2, ymax]} l={m.l} r={W - m.r} y={Y} label={fmt} gap={6} />
        <path d={linePath(pts.map((p) => (ok(p.v) ? p.v : null)), X, Y)} fill="none" stroke="var(--s1)" strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
        {pts.map((p, i) => lone[i] && ok(p.v) ? <circle key={i} cx={X(i)} cy={Y(p.v)} r={2.5} fill="var(--s1)" /> : null)}
        <circle cx={X(lastI)} cy={Y(lv)} r={4} fill="var(--s1)" stroke="var(--surface)" strokeWidth={2} />
        <text x={X(lastI) - 6} y={Y(lv) - 8} textAnchor="end" className="lbl-strong">{fmt(lv)}</text>
        <text x={m.l} y={H - 4}>{pts[0].x}</text>
        <text x={W - m.r} y={H - 4} textAnchor="end">{pts[n - 1].x}</text>
        {hi >= 0 && <line x1={X(hi)} x2={X(hi)} y1={m.t} y2={m.t + ih} stroke="var(--axis)" />}
        {hi >= 0 && ok(pts[hi].v) && <circle cx={X(hi)} cy={Y(pts[hi].v as number)} r={4} fill="var(--s1)" stroke="var(--surface)" strokeWidth={2} />}
        <rect className="hit" x={m.l} y={0} width={iw} height={H} onPointerMove={move} onPointerLeave={() => { setHi(-1); tip.hide(); }} />
      </svg>
    );
  }
  return <div className="chart" ref={ref}>{body}</div>;
}

// ---------- two lines on one axis (compare) ----------
export function TwoLines({ names, colors, series, x, head, fmt, axis, aria, note, top = Infinity, height = 230 }: {
  names: [string, string]; colors: string[]; series: [(number | null)[], (number | null)[]]; x: string[]; head: string[];
  fmt: (v: number) => string; axis: (v: number) => string; aria: string; note?: (i: number) => string; top?: number; height?: number;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const [hi, setHi] = useState(-1);
  const n = x.length, max = Math.max(0, ...series.flat().map((v) => v ?? 0));
  let body: ReactNode = null;
  if (!(max > 0)) body = <Empty>Nothing to chart on either side.</Empty>;
  else if (W > 0) {
    const H = height, m = { l: 52, r: 12, t: 12, b: 24 }, iw = W - m.l - m.r, ih = H - m.t - m.b, ymax = Math.min(top, niceStep((max * 1.05) / 4) * 4);
    const X = (i: number) => m.l + (n === 1 ? iw / 2 : (iw * i) / (n - 1)), Y = (v: number) => m.t + ih - (v / ymax) * ih;
    const every = Math.max(1, Math.ceil(n / Math.max(2, Math.floor(iw / 64))));
    const show = (e: RPointerEvent<SVGRectElement>) => {
      const i = between(Math.round((pointerX(e, W) - m.l) / (iw / Math.max(1, n - 1))), n);
      setHi(i);
      tip.show(e, { head: head[i], rows: series.map((s, k) => ({ label: names[k], value: s[i] == null ? "no day" : fmt(s[i] as number), color: colors[k] })), foot: note?.(i) });
    };
    body = (
      <svg viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label={aria}>
        <Grid at={[0, 1, 2, 3, 4].map((k) => (ymax / 4) * k)} l={m.l} r={W - m.r} y={Y} label={axis} />
        {x.map((t, i) => (i % every === 0 ? <text key={i} x={X(i)} y={H - 6} textAnchor={i === 0 ? "start" : X(i) > W - m.r - 24 ? "end" : "middle"}>{t}</text> : null))}
        {[1, 0].map((k) => (
          <g key={k}>
            <path d={linePath(series[k], X, Y)} fill="none" stroke={colors[k]} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
            {series[k].map((v, i) => (v != null && series[k][i - 1] == null && series[k][i + 1] == null ? <circle key={i} cx={X(i)} cy={Y(v)} r={3} fill={colors[k]} /> : null))}
          </g>
        ))}
        {hi >= 0 && <line x1={X(hi)} x2={X(hi)} y1={m.t} y2={m.t + ih} stroke="var(--axis)" />}
        {hi >= 0 && series.map((s, k) => (s[hi] != null ? <circle key={k} cx={X(hi)} cy={Y(s[hi] as number)} r={4} fill={colors[k]} stroke="var(--surface)" strokeWidth={2} /> : null))}
        <rect className="hit" x={m.l} y={0} width={iw} height={H} onPointerMove={show} onPointerLeave={() => { setHi(-1); tip.hide(); }} />
      </svg>
    );
  }
  return <><Legend items={names.map((label, k) => ({ label, color: colors[k] }))} /><div className="chart" style={{ marginTop: 12 }} ref={ref}>{body}</div></>;
}

// ---------- sequential scale (quantiles of the values on screen) ----------
interface SeqScale { color: (v: number) => string; stops: number[] }
export function seqScale(values: ArrayLike<number>): SeqScale {
  const nz = Array.from(values).filter((v) => v > 0).sort((a, b) => a - b);
  if (!nz.length) return { color: () => "var(--h0)", stops: [] };
  const q = (p: number) => nz[Math.min(nz.length - 1, Math.floor(p * nz.length))];
  let stops: (number | null)[] = [0.15, 0.3, 0.45, 0.6, 0.75, 0.9].map(q);
  stops = stops.map((v, i) => (i && v! <= (stops[i - 1] as number) ? null : v));
  const st = stops.filter((v): v is number => v != null);
  // drop duplicates created by the null pass
  const uniq = st.filter((v, i) => i === 0 || v > st[i - 1]);
  const color = (v: number) => {
    if (!(v > 0)) return "var(--h0)";
    let i = uniq.findIndex((s) => v <= s);
    if (i < 0) i = uniq.length;
    return `var(--h${Math.min(7, Math.round(1 + (i * 6) / Math.max(1, uniq.length)))})`;
  };
  return { color, stops: uniq };
}
export function seqItems(sc: SeqScale, fmt: (v: number) => string): LegendItem[] {
  const items: LegendItem[] = [{ label: "0", color: "var(--h0)" }];
  sc.stops.forEach((s) => items.push({ label: "≤ " + fmt(s), color: sc.color(s) }));
  if (sc.stops.length) items.push({ label: "more", color: sc.color(sc.stops[sc.stops.length - 1] * 1.0001 + 1e-9) });
  return items;
}

// ---------- heat grid (rows × 24 hours) ----------
export function HeatGrid({ rows, sc, rowLabel, head, fmt, short, label, aria }: {
  rows: ArrayLike<number>[]; sc: SeqScale; rowLabel: (i: number) => [string, string];
  head: (i: number, hr: number) => string; fmt: (v: number) => string; short: (v: number) => string; label: string; aria: string;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  const any = rows.some((r) => Array.from(r).some((v) => v > 0));
  let body: ReactNode = null;
  if (!any) body = <Empty>Nothing in this range.</Empty>;
  else if (W > 0) {
    const narrow = W < 460, m = { l: narrow ? 46 : 74, r: 52, t: 18, b: 2 };
    const cw = (W - m.l - m.r) / 24, ch = Math.max(10, Math.min(20, cw * 0.9)), gap = 2, H = m.t + ch * rows.length + m.b;
    body = (
      <svg viewBox={`0 0 ${W} ${H}`} height={H} role="img" aria-label={aria}>
        {[0, 6, 12, 18].map((hr) => <text key={hr} x={m.l + cw * hr + cw / 2} y={11} textAnchor="middle">{hourLabel(hr)}</text>)}
        {rows.map((row, i) => {
          const yy = m.t + ch * i, lab = rowLabel(i);
          let tot = 0; for (let k = 0; k < 24; k++) tot += row[k];
          return (
            <g key={i}>
              <text x={m.l - 6} y={yy + ch / 2 + 4} textAnchor="end">{narrow ? lab[1] : lab[0]}</text>
              {Array.from({ length: 24 }, (_, hr) => {
                const v = row[hr];
                return (
                  <rect key={hr} className="cell" x={m.l + cw * hr + gap / 2} y={yy + gap / 2} width={Math.max(1, cw - gap)} height={ch - gap} rx={2}
                    fill={sc.color(v)} tabIndex={v > 0 ? 0 : -1}
                    {...(v > 0 ? hoverProps(() => ({ head: head(i, hr), rows: [{ label, value: fmt(v) }], total: { label: "Row total", value: fmt(tot) } })) : {})} />
                );
              })}
              {tot > 0 && <text x={W - m.r + 6} y={yy + ch / 2 + 4}>{short(tot)}</text>}
            </g>
          );
        })}
      </svg>
    );
  }
  return <div className="chart" ref={ref}>{body}</div>;
}

// ---------- calendar (GitHub-style, whole history) ----------
export function Calendar({ days, values, inRange, sc, tipRows, onClick, label }: {
  days: string[]; values: number[]; inRange: (d: number) => boolean; sc: SeqScale;
  tipRows: (d: number) => TipRow[]; onClick: (d: number) => void; label: string;
}) {
  const [ref, W] = useWidth<HTMLDivElement>();
  let body: ReactNode = null;
  if (!days.length) body = <Empty>No days recorded yet.</Empty>;
  else if (W > 0) {
    const m = { l: 30, t: 18, r: 4, b: 4 };
    // On narrow screens keep cells tappable (>= 10px) and show only the most recent weeks.
    const allLead = parseDay(days[0]).getDay(), allWeeks = Math.ceil((days.length + allLead) / 7);
    const fitWeeks = Math.max(4, Math.floor((W - m.l - m.r) / 10));
    let off = 0;
    if ((W - m.l - m.r) / allWeeks < 9 && allWeeks > fitWeeks) {
      const lastWeekStart = days.length - 1 - parseDay(days[days.length - 1]).getDay();
      off = Math.max(0, lastWeekStart - (fitWeeks - 1) * 7);
    }
    const shown = off ? days.slice(off) : days;
    const ND = shown.length, lead = parseDay(shown[0]).getDay(), weeks = Math.ceil((ND + lead) / 7);
    const cs = Math.max(6, Math.min(16, (W - m.l - m.r) / weeks)), H = m.t + cs * 7 + m.b;
    const width = Math.min(W, m.l + cs * weeks + m.r);
    const monthLabels: { x: number; t: string }[] = [];
    let lastMonth = -1, lastX = -99, lastEnd = -99;
    shown.forEach((ds, d) => {
      const k = d + lead, wk = Math.floor(k / 7), wd = k % 7, dt = parseDay(ds);
      if (dt.getMonth() !== lastMonth && wd <= 3) {
        lastMonth = dt.getMonth();
        const lx = m.l + wk * cs;
        const t = MO[lastMonth] + (lastMonth === 0 || lastX < 0 ? " " + String(dt.getFullYear()).slice(2) : "");
        if (lx >= lastEnd + 6) {
          monthLabels.push({ x: lx, t });
          lastX = lx;
          lastEnd = lx + t.length * 6.8;
        }
      }
    });
    body = (
      <>
      {off > 0 && <p className="sub small" style={{ margin: "0 0 6px" }}>Showing the last {weeks} weeks; widen the window for the full history.</p>}
      <svg viewBox={`0 0 ${width} ${H}`} height={H} style={{ maxWidth: width }} role="img" aria-label={label}>
        {[1, 3, 5].map((wd) => <text key={wd} x={m.l - 6} y={m.t + cs * wd + cs * 0.75} textAnchor="end">{WD[wd]}</text>)}
        {monthLabels.map((l, i) => <text key={i} x={l.x} y={11}>{l.t}</text>)}
        {shown.map((ds, j) => {
          const d = j + off, k = j + lead, wk = Math.floor(k / 7), wd = k % 7;
          const go = () => onClick(d);
          return (
            <rect key={d} className="cell click" x={m.l + wk * cs + 1} y={m.t + wd * cs + 1} width={cs - 2} height={cs - 2} rx={2}
              fill={sc.color(values[d])} opacity={inRange(d) ? 1 : 0.5} tabIndex={values[d] > 0 ? 0 : -1}
              {...hoverProps(() => ({ head: `${longDay(ds)} (${WD[parseDay(ds).getDay()]})`, rows: tipRows(d), foot: "Click to open this month" }))}
              onClick={go} onKeyDown={activate(go)} />
          );
        })}
      </svg>
      </>
    );
  }
  return <div className="chart" ref={ref}>{body}</div>;
}

// ---------- horizontal bar list ----------
export interface BarRow { label: string; v: number; color?: string | null; note?: string; extra?: TipRow[] }
export function BarList({ rows, fmt, keepZero, empty, tipHead }: {
  rows: BarRow[]; fmt: (v: number) => string; keepZero?: boolean; empty?: string; tipHead?: string;
}) {
  const shown = keepZero ? rows : rows.filter((r) => r.v > 0.0049);
  if (!shown.length || !shown.some((r) => r.v > 0)) return <Empty>{empty || "Nothing in this range."}</Empty>;
  const max = Math.max(...shown.map((r) => r.v));
  return (
    <div className="hbars">
      {shown.map((r, i) => (
        <div className="hbar" key={i} tabIndex={0}
          {...hoverProps(() => ({
            head: tipHead ? `${tipHead} · ${r.label}` : r.label,
            rows: [{ label: "Value", value: fmt(r.v), color: r.color || undefined }, ...(r.extra || [])],
            foot: r.note,
          }))}>
          <div className="top">
            <span>{r.color && <i className="dot" style={{ background: r.color }} />}<span className="lbl">{r.label}</span></span>
            <b>{fmt(r.v)}</b>
          </div>
          <div className="track"><div className="fill" style={{ width: (max > 0 ? (r.v / max) * 100 : 0) + "%", background: r.color || undefined }} /></div>
          {r.note && <div className="note">{r.note}</div>}
        </div>
      ))}
    </div>
  );
}

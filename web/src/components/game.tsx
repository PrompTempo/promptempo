// Drawings for your profile and badges: the 24-hour dial, medals, axis tracks and progress bars.
import type { Axis, AxisDef, Badge, Insights, Quest } from "../types";
import { WD, compact, hourRange, money, num } from "../lib/format";
import { useData } from "../state";
import { hoverProps } from "./Tooltip";
import { Icon } from "./Icon";

const amount = (unit: string, v: number) => (unit === "$" ? (v >= 10000 ? "$" + compact(v) : money(v, v < 10 && v % 1 ? 2 : 0)) : unit === "h" ? `${+v.toFixed(1)} h` : v < 1000 ? num(v) : compact(v).replace(/\.0(?=[KMB])|\.00(?=B)/, ""));
export const badgeAmount = (b: Badge, v: number) => amount(b.unit, v);

/** Prompts by hour and weekday: midnight at the top, Monday innermost. */
export function Dial({ grid, size = 320, icon, code }: { grid: number[][]; size?: number; icon?: string; code?: string }) {
  const c = size / 2, hole = 0.3, ring = (c * (1 - hole)) / 7, gap = Math.max(1, size / 220), max = Math.max(1, ...grid.flat());
  const at = (r: number, a: number) => `${(c + r * Math.sin(a)).toFixed(1)} ${(c - r * Math.cos(a)).toFixed(1)}`;
  const cells = grid.flatMap((row, day) => row.map((v, h) => {
    const r0 = c * hole + day * ring + gap / 2, r1 = c * hole + (day + 1) * ring - gap / 2, pad = gap / (r0 + r1);
    const a0 = (h / 24) * Math.PI * 2 + pad, a1 = ((h + 1) / 24) * Math.PI * 2 - pad;
    const q = v ? 1 + Math.min(6, Math.floor(((Math.max(1, Math.round((v / max) * 9)) - 1) * 7) / 9)) : 0;
    return (
      <path key={day * 24 + h} className="cell" fill={`var(--h${q})`}
        d={`M${at(r0, a0)}L${at(r1, a0)}A${r1.toFixed(1)} ${r1.toFixed(1)} 0 0 1 ${at(r1, a1)}L${at(r0, a1)}A${r0.toFixed(1)} ${r0.toFixed(1)} 0 0 0 ${at(r0, a0)}Z`}
        {...(v ? hoverProps(() => ({ head: `${WD[(day + 1) % 7]} · ${hourRange(h)}`, rows: [{ label: "Prompts", value: num(v) }] })) : {})} />
    );
  }));
  const m = 40, box = size + m * 2;
  return (
    <svg className="dial" viewBox={`${-m} ${-m} ${box} ${box}`} role="img" aria-label="Your prompts by hour and weekday, as a 24-hour dial">
      {cells}
      <text x={c} y={-10} textAnchor="middle">12 am</text><text x={size + 6} y={c + 4}>6 am</text>
      <text x={c} y={size + 20} textAnchor="middle">12 pm</text><text x={-6} y={c + 4} textAnchor="end">6 pm</text>
      {icon && <svg x={c - size * 0.07} y={c - size * 0.095} width={size * 0.14} height={size * 0.14} className="dial-icon"><Icon name={icon} size={size * 0.14} stroke={1.75} /></svg>}
      {code && <text x={c} y={c + size * 0.085} textAnchor="middle" className="dial-code">{code}</text>}
    </svg>
  );
}

const axisValue = (a: Axis, def?: AxisDef) => {
  if (a.value == null) return "Not recorded";
  if (a.id === "voice") return num(a.value);
  return def && def.max <= 1 ? Math.round(a.value * 100) + "%" : a.value.toFixed(1);
};

/** One letter: where you sit between its two ends, with the cut-off marked in the middle. */
export function AxisRow({ a, def }: { a: Axis; def?: AxisDef }) {
  const hi = def ? a.letter === def.hi : a.lean >= 0.5;
  const cut = def ? (def.max <= 1 ? Math.round(def.cut * 100) + "%" : String(def.cut)) : "";
  return (
    <div className="axis">
      <div className="axis-ends">
        <span className={hi ? "" : "on"}>{def && <Icon name={def.lo_icon} size={16} />}{a.lo}</span>
        <span className={hi ? "on" : ""}>{a.hi}{def && <Icon name={def.hi_icon} size={16} />}</span>
      </div>
      <div className="axis-track" role="img" aria-label={`${a.name}: ${axisValue(a, def)} ${a.what}. The line is at ${cut}.`}>
        <i className="axis-cut" />{a.known && <i className="axis-dot" style={{ left: `${a.lean * 100}%` }} />}
      </div>
      <p className="axis-note"><b>{axisValue(a, def)}</b>{a.known ? ` ${a.what}` : ", so this letter is a default"}{cut && <span className="muted"> · line at {cut}</span>}</p>
    </div>
  );
}

export function Medal({ icon, tier, size = 56 }: { icon: string; tier: number; size?: number }) {
  const pts = Array.from({ length: 6 }, (_, i) => `${(28 + 25 * Math.sin((i * Math.PI) / 3)).toFixed(1)},${(28 - 25 * Math.cos((i * Math.PI) / 3)).toFixed(1)}`).join(" ");
  return (
    <svg className={`medal t${tier}`} width={size} height={size} viewBox="0 0 56 56" aria-hidden="true">
      <polygon points={pts} fill="currentColor" fillOpacity={tier ? 0.14 : 0.05} stroke="currentColor" strokeWidth={2} strokeLinejoin="round" strokeDasharray={tier ? undefined : "3 4"} />
      <svg x={17} y={tier ? 14 : 17} width={22} height={22}><Icon name={icon} size={22} stroke={1.75} /></svg>
      {Array.from({ length: tier }, (_, i) => <circle key={i} cx={28 + (i - (tier - 1) / 2) * 6} cy={43.5} r={1.8} fill="currentColor" />)}
    </svg>
  );
}

export function Bar({ value, label }: { value: number; label: string }) {
  return (
    <div className="bar" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(value * 100)}>
      <i style={{ width: `${Math.max(value > 0 ? 1 : 0, Math.min(1, value) * 100)}%` }} />
    </div>
  );
}

const QUEST: Record<string, (v: number) => string> = { pct: (v) => (v * 100).toFixed(v < 1 && v > 0.9 ? 1 : 0) + "%", h: (v) => `${+v.toFixed(1)} h`, n: (v) => num(v) };
export function QuestRow({ q }: { q: Quest }) {
  const f = QUEST[q.unit] || QUEST.n;
  const yesNo = q.unit === "n" && q.goal === 1;
  return (
    <li className={"quest" + (q.done ? " done" : "")}>
      <span className="quest-icon"><Icon name={q.done ? "check" : q.icon} /></span>
      <div>
        <div className="quest-top"><b>{q.name}</b><span className="mono">{yesNo ? (q.done ? "Done" : "Not yet") : `${f(q.value)} of ${f(q.goal)}`}</span></div>
        <p className="sub">{q.what}</p>
        {!yesNo && !q.done && <Bar value={q.progress} label={q.name} />}
      </div>
    </li>
  );
}

export function LevelBar({ ins }: { ins: Insights }) {
  const { D } = useData();
  const L = ins.level, rank = D.game.ranks.find((r) => r.name === L.rank);
  return (
    <div className="level">
      <div className="level-top">{rank && <span style={{ color: rank.color, alignSelf: "center", display: "inline-flex" }}><Icon name={rank.icon} size={24} /></span>}<span className="level-n">Level {L.n}</span><span className="level-rank">{L.rank}</span><span className="mono muted">{money(Math.max(0, L.next_at - L.cost), 0)} to level {L.n + 1}</span></div>
      <Bar value={L.progress} label={`Progress to level ${L.n + 1}`} />
    </div>
  );
}

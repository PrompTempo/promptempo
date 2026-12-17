// Two sides of your own usage next to each other. Every choice is in the URL, so a comparison can be reopened.
import { useMemo, useState } from "react";
import type { ReactNode } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useData, useFilters } from "../state";
import { Card, Msg, PageHead, TableView } from "../components/ui";
import { FilterBar } from "../components/FilterBar";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { TwoLines } from "../components/charts";
import { Dial } from "../components/game";
import { KINDS, PERIODS, customDays, customId, entitySide, measure, options, periodSides, priceOn } from "../data/compare";
import type { Kind, Measured, Side } from "../data/compare";
import { METRICS, fmtDay, hourLabel, hourRange, money, money2, monthName, num, shortDay } from "../lib/format";

const KIND_LABEL: Record<Kind, [string, IconName]> = { period: ["Periods", "calendar-range"], tool: ["Tools", "terminal"], model: ["Models", "cpu"], account: ["Accounts", "wallet"], project: ["Projects", "folder-git-2"] };
const PERIOD_CHIPS: [string, string, string][] = [
  ["This month and last", "this-month", "last-month"], ["This week and last", "this-week", "last-week"], ["Last 7 days and the 7 before", "last-7", "before-7"], ["Last 30 days and the 30 before", "last-30", "before-30"],
];
const COLORS = ["var(--s1)", "var(--s2)"];

export function Compare() {
  const { D, B } = useData();
  const { R, search } = useFilters();
  const [params, setParams] = useSearchParams();
  const kind: Kind = KINDS.find((k) => k === params.get("by")) ?? "period";
  const set = (change: Record<string, string | null>) => setParams((prev) => {
    const next = new URLSearchParams(prev);
    for (const [k, v] of Object.entries(change)) if (v == null) next.delete(k); else next.set(k, v);
    return next;
  }, { replace: true });
  const list = useMemo(() => (kind === "period" ? [] : options(D, kind)), [D, kind]);
  const whole = params.get("whole") === "1";
  const picked = useMemo(() => {
    const a = params.get("a"), b = params.get("b");
    if (kind === "period") {
      const got = periodSides(D, B, a || "this-month", b || "last-month", whole) ?? periodSides(D, B, "this-month", "last-month", whole);
      return got && { ...got };
    }
    const first = list.find((o) => o.id === a) ?? list.find((o) => o.id !== b), second = list.find((o) => o.id === b) ?? list.find((o) => o !== first);
    return first && second ? { sides: [entitySide(kind, first, R), entitySide(kind, second, R)] as [Side, Side], cut: false, uneven: false } : null;
  }, [D, B, kind, list, params, whole, R]);
  const sides = picked?.sides;
  const got = useMemo(() => sides?.map((s) => measure(D, B, s)) as [Measured, Measured] | undefined, [D, B, sides]);
  const chips = useMemo(() => {
    if (kind === "period") return PERIOD_CHIPS;
    const top = list.filter((o) => o.cost > 0).slice(0, 4), out: [string, string, string][] = [];
    for (let i = 0; i < top.length; i++) for (let j = i + 1; j < top.length; j++) out.push([`${top[i].name} and ${top[j].name}`, top[i].id, top[j].id]);
    return out.slice(0, 5);
  }, [kind, list]);

  return (
    <>
      <Link className="back" to={{ pathname: "/spend", search }}>← Spend</Link>
      <PageHead title="Compare" sub="Two sides of your own usage, next to each other" />
      <Card className="picker">
        <div className="seg" role="group" aria-label="What to compare">
          {KINDS.map((k) => <button key={k} type="button" aria-pressed={k === kind} onClick={() => set({ by: k === "period" ? null : k, a: null, b: null, whole: null })}><Icon name={KIND_LABEL[k][1]} size={16} />{KIND_LABEL[k][0]}</button>)}
        </div>
        {chips.length > 0 && <div className="chips">{chips.map(([label, a, b]) => <button key={a + b} type="button" className="chip" aria-current={sides?.[0].id === a && sides[1].id === b} onClick={() => set({ a, b })}>{label}</button>)}</div>}
        {sides ? (
          <div className="sides">
            <Pick i={0} kind={kind} side={sides[0]} list={list} set={(id) => set({ a: id, b: sides[1].id })} />
            <button type="button" className="btn" onClick={() => set({ a: sides[1].id, b: sides[0].id })}><Icon name="refresh-cw" size={16} />Swap</button>
            <Pick i={1} kind={kind} side={sides[1]} list={list} set={(id) => set({ a: sides[0].id, b: id })} />
          </div>
        ) : <p className="empty">You need at least two {KIND_LABEL[kind][0].toLowerCase()} in your history to compare them.</p>}
        {picked?.uneven && sides && (
          <p className="sub">
            {picked.cut ? `One side is still running, so ${sides.filter((s) => s.note).map((s) => `${inline(s)} counts only its ${s.note}`).join(" and ")}.` : "One side is still running, so the two cover different numbers of days."}{" "}
            <button type="button" className="linkish" onClick={() => set({ whole: whole ? null : "1" })}>{whole ? "Compare the same number of days" : "Count every day"}</button>
          </p>
        )}
      </Card>
      {kind !== "period" && <FilterBar parts={["range"]} />}
      {sides && got && (sides[0].id === sides[1].id ? <Msg kind="info">Both sides are the same. Pick another one to compare with.</Msg> : (
        <>
          <Result kind={kind} sides={sides} got={got} />
          <Charts kind={kind} sides={sides} got={got} />
          {(kind === "period" || kind === "account") && <Types sides={sides} got={got} />}
          <WhatIf sides={sides} got={got} on={params.get("on")} pick={(on) => set({ on })} />
          <p className="sub">This shows activity: how much you used the tools, and when. It can't show whether the work was any good.</p>
        </>
      ))}
    </>
  );
}

const key = (i: number) => <i className="dot" style={{ background: COLORS[i] }} />;
/** A side's name inside a sentence: "This month" becomes "this month", names stay as they are. */
const inline = (s: Side) => (/^last-\d/.test(s.id) ? `the ${s.name[0].toLowerCase()}${s.name.slice(1)}` : PERIODS.some(([id]) => id === s.id) ? s.name[0].toLowerCase() + s.name.slice(1) : s.name);

function Pick({ i, kind, side, list, set }: { i: number; kind: Kind; side: Side; list: { id: string; name: string; cost: number }[]; set: (id: string) => void }) {
  const { D, B } = useData();
  const custom = kind === "period" ? customDays(side.id) : undefined;
  const days = [Math.max(0, side.s), Math.max(0, Math.min(B.ND - 1, side.e))].map((d) => D.days[d]);
  return (
    <div className="side-pick">
      <label>{key(i)}<span className="sr">{i ? "Second side" : "First side"}</span>
        <select value={custom ? "custom" : side.id} onChange={(e) => set(e.target.value === "custom" ? customId(days[0], days[1]) : e.target.value)}>
          {kind === "period" ? (
            <>
              {PERIODS.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
              {[...B.months].reverse().map((m) => <option key={m.key} value={m.key}>{monthName(m.key)}</option>)}
              <option value="custom">Custom dates</option>
            </>
          ) : list.map((o) => <option key={o.id} value={o.id}>{o.name}{o.cost > 0 ? `, ${money(o.cost, 0)} all time` : ""}</option>)}
        </select>
      </label>
      {custom ? (
        <span className="custom">
          <input type="date" aria-label="From" min={D.days[0]} max={D.today} value={custom[0]} onChange={(e) => e.target.value && set(customId(e.target.value, custom[1]))} />
          <span className="muted">to</span>
          <input type="date" aria-label="To" min={D.days[0]} max={D.today} value={custom[1]} onChange={(e) => e.target.value && set(customId(custom[0], e.target.value))} />
        </span>
      ) : kind === "period" && <span className="mono muted small">{shortDay(days[0])} – {shortDay(days[1])}</span>}
    </div>
  );
}

// ---- differences in words ---------------------------------------------------------------
type Unit = "$" | "n" | "h" | "pts" | "days";
/** How A differs from B: "$412 more", "23% fewer", "2.4 times as many". */
function differ(a: number | null, b: number | null, unit: Unit): string {
  if (a == null || b == null) return "–";
  if (unit === "$") [a, b] = [Math.round(a * 100) / 100, Math.round(b * 100) / 100]; // so the difference adds up with what's shown
  const d = a - b, size = Math.abs(d), more = d > 0;
  if (unit === "$") return size < 0.005 ? "the same" : `${money(size, size < 100 ? 2 : 0)} ${more ? "more" : "less"}`;
  if (unit === "pts") return size < 0.0005 ? "the same" : `${(size * 100).toFixed(1)} points ${more ? "higher" : "lower"}`;
  if (unit === "days") return d === 0 ? "the same" : `${num(size)} ${size === 1 ? "day" : "days"} ${more ? "more" : "fewer"}`;
  if (unit === "h" && size < 0.05) return "the same";
  if (unit === "n" && d === 0) return "the same";
  const [big, small] = more ? [a, b] : [b, a];
  if (small <= 0) return more ? "only here" : "only on the other side";
  if (more && big / small >= 2) return `${(big / small).toFixed(big / small < 10 ? 1 : 0)} times as ${unit === "h" ? "much" : "many"}`;
  const p = (size / b) * 100;
  return `${p < 1 ? "under 1" : !more && p > 99 ? "over 99" : p.toFixed(0)}% ${more ? "more" : unit === "h" ? "less" : "fewer"}`;
}

function Result({ kind, sides, got }: { kind: Kind; sides: [Side, Side]; got: [Measured, Measured] }) {
  const [a, b] = got, [A, Bs] = sides;
  const rows: [IconName, string, (m: Measured) => ReactNode, (m: Measured) => number | null, Unit][] = [
    ["circle-dollar-sign", "API value", (m) => (m.responses ? money2(m.cost) : "–"), (m) => (m.responses ? m.cost : null), "$"],
    ["message-square", kind === "model" ? "Prompts it answered" : "Prompts", (m) => num(m.prompts), (m) => m.prompts, "n"],
    ["wrench", "Tool calls", (m) => num(m.calls ?? 0), (m) => m.calls, "n"],
    ["pen-line", "Agent edits", (m) => (m.edits == null ? "–" : num(m.edits)), (m) => m.edits, "n"],
    ["calendar-days", "Active days", (m) => num(m.active), (m) => m.active, "days"],
    ["flame", "Longest streak", (m) => `${num(m.streak)} ${m.streak === 1 ? "day" : "days"}`, (m) => m.streak, "days"],
    ["bot", "Agent hours", (m) => (m.responses ? `${m.agentHours.toFixed(1)} h` : "–"), (m) => (m.responses ? m.agentHours : null), "h"],
    ["badge-dollar-sign", "Cost per prompt", (m) => (m.perPrompt == null ? "–" : money2(m.perPrompt)), (m) => m.perPrompt, "$"],
    ["database", "Cache hit rate", (m) => (m.hit == null ? "–" : `${(m.hit * 100).toFixed(1)}%`), (m) => m.hit, "pts"],
    ["messages-square", "Sessions", (m) => num(m.sessions), (m) => m.sessions, "n"],
  ];
  const name = A.name, other = inline(Bs);
  const priced = a.responses > 0 && b.responses > 0, gap = Math.abs(a.cost - b.cost);
  const head = !a.prompts && !a.responses ? `Nothing recorded for ${inline(A)}` : !b.prompts && !b.responses ? `Nothing recorded for ${other}`
    : priced ? (gap < 0.005 ? `${name} cost the same as ${other}` : `${name} cost ${money(gap, gap < 100 ? 2 : 0)} ${a.cost > b.cost ? "more" : "less"} than ${other}`)
      : `${name} had ${differ(a.prompts, b.prompts, "n")}${/more|fewer/.test(differ(a.prompts, b.prompts, "n")) ? " prompts than" : " prompts as"} ${other}`.replace("the same prompts as", "as many prompts as").replace("the same prompts than", "as many prompts as");
  const say = (v: string, what: string) => (v === "the same" ? `as many ${what}` : v.startsWith("only") ? "" : `${v} ${what}`);
  const also = [say(differ(a.prompts, b.prompts, "n"), "prompts"), say(differ(a.calls, b.calls, "n"), "tool calls"), say(differ(a.active, b.active, "days").replace(/ days? /, " "), Math.abs(a.active - b.active) === 1 ? "active day" : "active days")].filter((x) => x && !x.startsWith("–"));
  return (
    <Card className="result">
      <p className="headline">{head}</p>
      {a.prompts + a.responses > 0 && b.prompts + b.responses > 0 && <p className="sub">{cap(also.join(", "))}</p>}
      <div className="table-wrap">
        <table className="versus-table">
          <thead><tr><th /><th className="num">{key(0)}{A.name}{A.note && <span className="muted"> ({A.note})</span>}</th><th className="num">{key(1)}{Bs.name}{Bs.note && <span className="muted"> ({Bs.note})</span>}</th><th className="diff">Difference</th></tr></thead>
          <tbody>
            {rows.map(([icon, label, show, value, unit], i) => (
              <tr key={label} className={i ? "" : "lead"}><td><span className="rowname"><Icon name={icon} size={16} />{label}</span></td><td className="num">{show(a)}</td><td className="num">{show(b)}</td><td className="diff">{differ(value(a), value(b), unit)}</td></tr>
            ))}
          </tbody>
        </table>
      </div>
      {kind === "model" && <p className="sub small">A prompt counts for the model that answered it first, and a tool call for the model that made it, matched by time.</p>}
    </Card>
  );
}
const cap = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

function Charts({ kind, sides, got }: { kind: Kind; sides: [Side, Side]; got: [Measured, Measured] }) {
  const { D } = useData();
  const [what, setWhat] = useState<"cost" | "prompts">("cost");
  const cost = what === "cost" && got.some((m) => m.cost > 0);
  const fmt = cost ? money2 : num, axis = cost ? METRICS.cost.axis : METRICS.prompts.axis;
  const daily = got.map((m) => (cost ? m.byDay : m.promptsByDay));
  const n = Math.max(daily[0].length, daily[1].length), size = n > 70 ? 7 : 1;
  // periods line up by day number, everything else by date
  const bins = Array.from({ length: Math.ceil(n / size) }, (_, i) => i * size);
  const sum = (a: number[], at: number) => (at < a.length ? a.slice(at, at + size).reduce((x, v) => x + v, 0) : null);
  const day = (side: Side, at: number) => D.days[Math.max(0, side.s + at)];
  const x = (at: number) => (kind === "period" ? (size > 1 ? `Week ${at / 7 + 1}` : `Day ${at + 1}`) : shortDay(day(sides[0], at)));
  const head = (at: number) => (kind === "period" ? x(at) : size > 1 ? `Week of ${shortDay(day(sides[0], at))}` : fmtDay(day(sides[0], at)));
  const hours = got.map((m) => (cost ? m.byHour : m.promptsByHour)), tot = hours.map((h) => h.reduce((a, v) => a + v, 0));
  const share = (i: number, h: number) => (tot[i] > 0 ? hours[i][h] / tot[i] : null);
  const names = sides.map((s) => s.name) as [string, string], per = size > 1 ? "week" : "day";
  const series = [0, 1].map((i) => bins.map((at) => sum(daily[i], at))) as [(number | null)[], (number | null)[]];
  return (
    <section className="split2">
      <Card title={`${cost ? "Cost" : "Prompts"} by ${per}`} icon="calendar-days" sub={kind === "period" ? "Lined up from the first day of each side" : "Same dates for both sides"}
        right={<div className="seg" role="group" aria-label="What to chart"><button type="button" aria-pressed={cost} disabled={!got.some((m) => m.cost > 0)} onClick={() => setWhat("cost")}>Cost</button><button type="button" aria-pressed={!cost} onClick={() => setWhat("prompts")}>Prompts</button></div>}>
        <TwoLines names={names} colors={COLORS} series={series} x={bins.map(x)} head={bins.map(head)} fmt={fmt} axis={axis} aria={`${cost ? "Cost" : "Prompts"} per ${per} for both sides`}
          note={kind === "period" ? (i) => sides.map((s, k) => (bins[i] < daily[k].length && s.s + bins[i] >= 0 ? shortDay(day(s, bins[i])) : "–")).join(" and ") : undefined} />
        <TableView head={[cap(per), ...names]} rows={bins.map((at, i) => [x(at), ...series.map((r) => (r[i] == null ? "–" : fmt(r[i] as number)))])} />
      </Card>
      <Card title="Share by hour of day" icon="clock-3" sub={`How each side's ${cost ? "cost" : "prompts"} spread over the day. Each line adds up to 100%.`}>
        <TwoLines names={names} colors={COLORS} series={[0, 1].map((i) => Array.from({ length: 24 }, (_, h) => share(i, h))) as [(number | null)[], (number | null)[]]}
          x={Array.from({ length: 24 }, (_, h) => hourLabel(h))} head={Array.from({ length: 24 }, (_, h) => hourRange(h))} top={1} fmt={(v) => `${(v * 100).toFixed(1)}%`} axis={(v) => `${+(v * 100).toFixed(1)}%`} aria="Share by hour of day for both sides" />
        <TableView head={["Hour", ...names]} rows={Array.from({ length: 24 }, (_, h) => [hourRange(h), ...[0, 1].map((i) => { const v = share(i, h); return v == null ? "–" : `${(v * 100).toFixed(1)}%`; })])} />
      </Card>
    </section>
  );
}

function Types({ sides, got }: { sides: [Side, Side]; got: [Measured, Measured] }) {
  const { D } = useData();
  return (
    <section className="split2">
      {got.map((m, i) => (
        <Card key={i} className="vibe">
          <p className="eyebrow">{key(i)} {sides[i].name}</p>
          <p className="type-name">{m.type ? m.type.name : "No type yet"}</p>
          <p className="sub">{m.type ? m.type.line : `A type needs ${D.game.min_prompts} prompts and this side has ${num(m.prompts)}.`}</p>
          <Dial grid={m.grid} icon={m.type?.icon} code={m.type?.code} size={280} />
          {m.axes && <ul className="list axes-list">{m.axes.map((x) => <li key={x.id}><Icon name={x.icon} /><span>{x.name}</span><span className="muted">{x.value == null ? "not recorded" : `${x.id === "voice" ? num(x.value) : x.id === "leash" ? x.value.toFixed(1) : `${Math.round(x.value * 100)}%`} ${x.what}`}</span></li>)}</ul>}
        </Card>
      ))}
    </section>
  );
}

function WhatIf({ sides, got, on, pick }: { sides: [Side, Side]; got: [Measured, Measured]; on: string | null; pick: (id: string) => void }) {
  const { D } = useData();
  const [all, setAll] = useState(false);
  const rows = useMemo(() => D.what_if.models.map((m) => ({ ...m, cost: got.map((g) => priceOn(D, g.rows, m.id)) })).sort((a, b) => b.cost[0] - a.cost[0] || b.cost[1] - a.cost[1]), [D, got]);
  if (!rows.length || !got.some((m) => m.rows.length)) return null;
  const used = new Set(D.pricing.models.map((m) => m.key));
  const chosen = rows.find((m) => m.id === on) ?? rows.find((m) => used.has(m.id) && m.cost[0] > 0 && Math.abs(m.cost[0] - got[0].cost) > got[0].cost * 0.05) ?? rows[0];
  const shown = all ? rows : rows.filter((m) => used.has(m.id) || m === chosen);
  const times = (v: number, was: number) => (was > 0 ? `${(v / was).toFixed(2)}×` : "");
  const first = got[0].rows.length ? 0 : 1;
  return (
    <Card title="What if you had used another model" icon="flask-conical" sub="The same tokens at other list prices"
      right={<label className="field inline">Price it on<select value={chosen.id} onChange={(e) => pick(e.target.value)}>{[...rows].sort((a, b) => a.label.localeCompare(b.label)).map((m) => <option key={m.id} value={m.id}>{m.label}</option>)}</select></label>}>
      <p className="headline small">Priced on {chosen.label}, {inline(sides[first])} comes to {money2(chosen.cost[first])} instead of {money2(got[first].cost)}</p>
      <p className="sub">A different model would also have used a different number of tokens, so read this as a price comparison and not a forecast.</p>
      <div className="table-wrap" style={{ marginTop: 16 }}>
        <table>
          <thead><tr><th>Model</th>{sides.map((s, i) => <th key={i} className="num">{key(i)}{s.name}</th>)}</tr></thead>
          <tbody>
            <tr className="lead"><td>What you used</td>{got.map((m, i) => <td key={i} className="num">{m.rows.length ? money2(m.cost) : "–"}</td>)}</tr>
            {shown.map((m) => (
              <tr key={m.id} className={m === chosen ? "sel" : ""}><td>{m.label}</td>{m.cost.map((v, i) => <td key={i} className="num">{got[i].rows.length ? <>{money2(v)} <span className="muted ratio">{times(v, got[i].cost)}</span></> : "–"}</td>)}</tr>
            ))}
          </tbody>
        </table>
      </div>
      {shown.length < rows.length && <button className="more" type="button" onClick={() => setAll(true)}>Show {num(rows.length - shown.length)} models you haven't used</button>}
    </Card>
  );
}

// Who you are, all time: your type, what it all came to, and your level.
import { useData } from "../state";
import { compact, money, monthName, num } from "../lib/format";
import { Dial, LevelBar } from "./game";
import { Icon } from "./Icon";
import type { IconName } from "./Icon";

export function Profile() {
  const { D } = useData();
  const ins = D.insights.all, { persona: p, period: a, plan } = ins;
  const [dollars, cents] = a.cost.toFixed(2).split(".");
  const stats: [IconName, string, string][] = [
    ["message-square", "Prompts", num(a.prompts)], ["wrench", "Tool calls", compact(a.tool_calls)], ["calendar-days", "Active days", num(a.active_days)],
    ["flame", "Streak now", `${num(ins.streak.current)}d`], ["flame", "Best streak", `${num(ins.streak.longest)}d`],
  ];
  return (
    <section className="profile" aria-label="Your profile, all time">
      <div className="profile-hero">
        <div>
          <p className="eyebrow">All time, every tool and device{ins.since ? ` · since ${monthName(ins.since)}` : ""}</p>
          <h1 className="type-name with-type"><Icon name={p?.icon ?? "circle-help"} size={32} />{p ? p.name : "Still warming up"}{p && <span className="mono muted">{p.code}</span>}</h1>
          <p className="type-line">{p ? p.line : `A vibe type needs at least ${D.game.min_prompts} prompts.`}</p>
          <div className="hero"><div className="value">${Number(dollars).toLocaleString("en-US")}<small>.{cents}</small></div></div>
          <p className="sub">of AI coding at API prices{!plan && <>, {money(D.insights.month.period.cost, 0)} of it in the last 30 days. <a href="#/settings">Add what you pay</a> to see what your plan gives you</>}</p>
          {plan && <p className="type-line">Your <b>{money(plan.usd_month, 0)} a month</b> gave you <b>{money(plan.value_30d, 0)}</b> of API value in 30 days</p>}
          <div style={{ marginTop: 20, maxWidth: 560 }}><LevelBar ins={ins} /></div>
        </div>
        <Dial grid={a.grid} icon={p?.icon} code={p?.code} />
      </div>
      <dl className="stats">{stats.map(([icon, k, v]) => <div key={k}><dt><Icon name={icon} size={16} />{k}</dt><dd>{v}</dd></div>)}</dl>
    </section>
  );
}

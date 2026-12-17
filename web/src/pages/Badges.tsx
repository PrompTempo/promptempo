// Your vibe type, rank, quests, badges and records. All of it counts everything you've ever done.
import { useData } from "../state";
import { Card, PageHead } from "../components/ui";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { AxisRow, Bar, Medal, QuestRow, badgeAmount } from "../components/game";
import type { Badge, Insights } from "../types";
import { compact, longDay, money, num } from "../lib/format";

export function BadgesPage() {
  const { D } = useData();
  const ins = D.insights.all;
  return (
    <>
      <PageHead title="Badges" sub="Your type, rank, quests, badges and records, counting everything so far" />
      <section className="split2">
        <TypeCard />
        <Records ins={ins} />
      </section>
      <section className="split2">
        <Ranks ins={ins} />
        <Quests ins={ins} />
      </section>
      <Badges ins={ins} />
      <AllTypes mine={ins.persona?.code} />
    </>
  );
}

function TypeCard() {
  const { D } = useData();
  const ins = D.insights.all, p = ins.persona, now = D.insights.month.persona;
  if (!p) return <Card title="No type yet" icon="circle-help"><p className="sub">A type needs {D.game.min_prompts} prompts. You have {num(ins.period.prompts)} so far.</p></Card>;
  return (
    <Card title={`${p.name}, ${p.code}`} icon={p.icon as IconName} sub={now && now.code !== p.code ? `${p.line}. In the last 30 days you were closer to ${now.name}, ${now.code}` : p.line}>
      <div className="axes one">{p.axes.map((a) => <AxisRow key={a.id} a={a} def={D.game.axes.find((x) => x.id === a.id)} />)}</div>
    </Card>
  );
}

function Ranks({ ins }: { ins: Insights }) {
  const { D } = useData();
  const L = ins.level;
  return (
    <Card title="Ranks" icon="trending-up" sub={L.next_rank ? `${L.next_rank.name} is ${money(Math.max(0, L.next_rank.at - L.cost), 0)} away, at level ${L.next_rank.level}` : "You're at the top"}>
      <ul className="ranks" aria-label="Ranks">
        {D.game.ranks.map((r) => {
          const now = r.name === L.rank, done = L.n >= r.level;
          return <li key={r.name} className={now ? "now" : done ? "" : "todo"} title={`Level ${r.level}, from ${money(r.at, r.at < 100 ? 2 : 0)}`}><span className="heat" style={done ? { color: r.color } : undefined}><Icon name={r.icon} size={20} /></span><span>{r.name}<small>{now ? "You are here" : `Level ${r.level}`}</small></span></li>;
        })}
      </ul>
    </Card>
  );
}

function Quests({ ins }: { ins: Insights }) {
  const q = ins.quests, done = q.list.filter((x) => x.done).length;
  return (
    <Card title="This week's quests" icon="target" sub={`${done} of ${q.list.length} done · new ones in ${q.ends_in} ${q.ends_in === 1 ? "day" : "days"}`}>
      <ul className="quests">{q.list.map((x) => <QuestRow key={x.id} q={x} />)}</ul>
    </Card>
  );
}

function BadgeCard({ b }: { b: Badge }) {
  const { D } = useData();
  const from = b.tier ? b.steps[b.tier - 1] : 0;
  const steps = b.steps.map((s, i) => `${D.game.tiers[i] ?? ""} ${badgeAmount(b, s)}`).join(" · ");
  return (
    <li className={"badge-card" + (b.tier ? "" : " locked")} title={steps}>
      <Medal icon={b.icon} tier={b.tier} />
      <div>
        <b>{b.name}</b>
        {b.what}
        {b.next != null ? (
          <>
            <Bar value={Math.max(0, (b.value - from) / (b.next - from))} label={`${b.name}: progress to ${D.game.tiers[b.tier] ?? "the next tier"}`} />
            <span className="mono">{badgeAmount(b, b.value)} of {badgeAmount(b, b.next)} for {(D.game.tiers[b.tier] ?? "the next tier").toLowerCase()}</span>
          </>
        ) : <div className="mono" style={{ marginTop: 8 }}>{badgeAmount(b, b.value)} · every tier earned</div>}
        {b.tier > 0 && b.on && <div className="mono">{b.tier_name} since {longDay(b.on)}</div>}
      </div>
    </li>
  );
}

function Badges({ ins }: { ins: Insights }) {
  const close = ins.closest.map((id) => ins.achievements.find((b) => b.id === id)).filter((b): b is Badge => !!b);
  const rest = ins.achievements.filter((b) => !ins.closest.includes(b.id));
  const earned = rest.filter((b) => b.tier > 0), locked = rest.filter((b) => !b.tier);
  return (
    <Card title="Badges" icon="medal" sub={`${ins.badges} of ${ins.badges_total} tiers earned, all time. Each badge has four: bronze, silver, gold and platinum.`}>
      {close.length > 0 && <><h3 className="h3" style={{ marginTop: 0 }}>Closest to the next tier</h3><ul className="badges">{close.map((b) => <BadgeCard key={b.id} b={b} />)}</ul></>}
      {earned.length > 0 && <><h3 className="h3" style={{ marginTop: 32 }}>Earned</h3><ul className="badges">{earned.map((b) => <BadgeCard key={b.id} b={b} />)}</ul></>}
      {locked.length > 0 && <><h3 className="h3" style={{ marginTop: 32 }}>Still locked</h3><ul className="badges">{locked.map((b) => <BadgeCard key={b.id} b={b} />)}</ul></>}
    </Card>
  );
}

const RECORD_ICON: Record<string, IconName> = { tokens_day: "flame", prompts_day: "message-square", solo: "bot", parallel: "layers" };
function Records({ ins }: { ins: Insights }) {
  const e = ins.equivalents;
  const show = (v: number, unit: string) => (unit === "hours" ? `${v.toFixed(1)} h` : `${v >= 1e5 ? compact(v) : num(v)} ${unit}`);
  return (
    <Card title="Records" icon="trophy">
      {ins.records.length ? (
        <ul className="list">
          {ins.records.map((r) => (
            <li key={r.id}><Icon name={RECORD_ICON[r.id] ?? "trophy"} /><span>{r.label}{r.on && <span className="muted small"> · {longDay(r.on)}</span>}</span><span className="mono">{show(r.value, r.unit)}</span></li>
          ))}
        </ul>
      ) : <p className="empty">No records yet.</p>}
      {ins.traits.length > 0 && <><h3 className="h3">Habits</h3><ul className="list">{ins.traits.map((x) => <li key={x.id}><span>{x.name}</span><span className="muted">{x.detail}</span></li>)}</ul></>}
      {e.words > 0 && <p className="sub" style={{ marginTop: 12 }}>The models wrote about {compact(e.words)} words for you, the length of {num(e.novels)} novels (estimated from output tokens).</p>}
    </Card>
  );
}

function AllTypes({ mine }: { mine?: string }) {
  const { D } = useData();
  return (
    <Card title="All 16 types" icon="users" sub="One letter from each scale above">
      <ul className="types">
        {D.types.map((t) => (
          <li key={t.code} className={t.code === mine ? "mine" : ""}><Icon name={t.icon} /><span>{t.name}</span><span className="mono muted">{t.code}</span><p>{t.line}</p></li>
        ))}
      </ul>
    </Card>
  );
}

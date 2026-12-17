// Every sign-in found in the usage, what you pay for it, and where it's allowed to count.
import { useEffect, useState } from "react";
import { useData } from "../state";
import { Card, Msg, StaticNote, ToolName } from "../components/ui";
import { api, errMsg } from "../data/api";
import type { AccountChange } from "../data/api";
import type { AccountRow } from "../types";
import { money2 } from "../lib/format";

type Save = (id: string, change: AccountChange) => Promise<void>;

export function Plans() {
  const { D, live, reload } = useData();
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const save: Save = async (id, change) => {
    setMsg(null);
    try { await api.changeAccount(id, change); await reload(); setMsg({ kind: "ok", text: "Saved" }); } catch (e) { setMsg({ kind: "error", text: errMsg(e) }); await reload().catch(() => undefined); }
  };
  return (
    <Card title="Your sign-ins" icon="wallet" sub="Add what you pay, to see what each plan gives you. This stays on your computer">
      {!live && <StaticNote what="change these" />}
      <div className="table-wrap">
        <table>
          <thead><tr><th>Name</th><th className="hide-sm">Tool</th><th className="num hide-sm">Last 30 days</th><th className="num">Plan, $ a month</th><th className="num hide-sm">Worth</th><th>Share</th>{D.account.org && <th>{D.account.org.name}</th>}</tr></thead>
          <tbody>
            {D.accounts.map((r) => <Row key={r.id} r={r} save={save} />)}
            {!D.accounts.length && <tr><td colSpan={7} className="empty">None yet. They appear once there's usage.</td></tr>}
          </tbody>
        </table>
      </div>
      {msg && <Msg kind={msg.kind}>{msg.text}</Msg>}
    </Card>
  );
}

function Row({ r, save }: { r: AccountRow; save: Save }) {
  const { D, live } = useData();
  const title = r.named ? r.label : r.label === "Not recorded" ? "Not recorded" : r.label;
  const ids = r.tools.map((id) => D.tools.findIndex((t) => t.id === id)).filter((i) => i >= 0);
  return (
    <tr>
      <td><Box label={`Name for ${title}`} value={r.named ? r.label : ""} empty={title} off={!live} set={(v) => save(r.id, { name: v || null })} /></td>
      <td className="hide-sm">{ids.map((t) => <ToolName key={t} t={t} />)}</td>
      <td className="num hide-sm">{r.tokens > 0 ? money2(r.cost_30d) : "–"}</td>
      <td className="num"><Box number label={`What you pay for ${title}`} value={r.plan_usd_month ? String(r.plan_usd_month) : ""} empty="none" off={!live} set={(v) => save(r.id, { plan_usd_month: v ? Number(v) : null })} /></td>
      <td className="num hide-sm">{r.plan_usd_month ? `${(r.cost_30d / r.plan_usd_month).toFixed(1)}×` : "–"}</td>
      <td><Toggle label={`Count ${title} when sharing`} on={r.share} off={!live} set={(share) => save(r.id, { share })} /></td>
      {D.account.org && <td><Toggle label={`Count ${title} for ${D.account.org.name}`} on={r.sync} off={!live} set={(sync) => save(r.id, { sync })} /></td>}
    </tr>
  );
}

/** A text box in a table. Saves on Enter or when you leave it. */
function Box({ value, empty, label, off, number, set }: { value: string; empty: string; label: string; off: boolean; number?: boolean; set: (v: string) => void }) {
  const [v, setV] = useState(value);
  useEffect(() => setV(value), [value]);
  return <input className={number ? "box num" : "box"} type={number ? "number" : "text"} min={number ? 0 : undefined} max={number ? 100000 : undefined} step={number ? "any" : undefined} maxLength={40}
    value={v} placeholder={empty} aria-label={label} disabled={off} onChange={(e) => setV(e.target.value)}
    onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }} onBlur={(e) => { if (!e.target.validity.valid) return setV(value); if (v.trim() !== value) set(v.trim()); }} />;
}

function Toggle({ label, on, off, set }: { label: string; on: boolean; off: boolean; set: (v: boolean) => void }) {
  return <label className="toggle"><input type="checkbox" role="switch" aria-label={label} checked={on} disabled={off} onChange={(e) => set(e.target.checked)} /><span className="sw" aria-hidden="true" /></label>;
}

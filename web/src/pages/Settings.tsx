import { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { useData, useFilters } from "../state";
import { Card, Msg, PageHead, StaticNote, ToolName } from "../components/ui";
import { api, errMsg } from "../data/api";
import type { SyncResult } from "../data/api";
import { Icon } from "../components/Icon";
import type { IconName } from "../components/Icon";
import { Plans } from "./Accounts";
import { Collected, Method } from "./Sources";
import type { PrivacyKey } from "../types";
import { bytes, num } from "../lib/format";

const PRIVACY: [PrivacyKey, string, string][] = [
  ["offline", "Stay offline", "Nothing goes in or out. Off: prices update once a day, and you can sign in, publish or send to your company."],
  ["store_titles", "Session titles", "Keep chat and session titles, or the start of the first prompt where a tool has none. Off: sessions show as untitled."],
  ["store_projects", "Project names", "Keep project folder names. Off: replaced by a stable hash."],
  ["store_project_paths", "Project paths", "Keep full working-directory paths, not just the folder name."],
  ["store_prompt_lengths", "Prompt lengths", "Keep the character count of each prompt (never the text)."],
  ["store_tool_names", "Tool-call names", "Keep which tools the agents called (Bash, Edit, …) and their MCP servers."],
  ["store_auth_fingerprints", "Sign-in fingerprints", "Keep which account or API key a session used, as a short one-way hash."],
];

const TABS: [string, string, IconName][] = [["plans", "Plans", "wallet"], ["privacy", "Privacy", "eye-off"], ["data", "Data", "database"], ["prices", "Prices", "receipt"]];

export function Settings() {
  const { tab = "plans" } = useParams();
  const { search } = useFilters();
  const { D } = useData();
  return (
    <>
      <PageHead title="Settings" right={
        <div className="seg">{TABS.map(([id, label, icon]) => <Link key={id} to={{ pathname: `/settings/${id}`, search }} replace aria-current={id === tab ? "page" : undefined}><Icon name={icon} size={16} />{label}</Link>)}</div>} />
      {tab === "privacy" ? <Privacy /> : tab === "data" ? <><Collected /><Storage /></> : tab === "prices" ? <><PricingCard /><Method /></> : <>{D.account.org && <Company />}<Plans /></>}
    </>
  );
}

function Privacy() {
  const { D, live, reload } = useData();
  const [vals, setVals] = useState(D.privacy);
  const [busy, setBusy] = useState<PrivacyKey | null>(null);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  useEffect(() => setVals(D.privacy), [D.privacy]);
  const change = async (k: PrivacyKey, v: boolean) => {
    if (k !== "offline" && !v && !window.confirm("Turning this off also removes what's already stored for it. Continue?")) return;
    setBusy(k); setMsg(null);
    try {
      await api.setConfig(`privacy.${k}`, v);
      setVals((p) => ({ ...p, [k]: v }));
      setMsg({ kind: "ok", text: "Saved. Refreshing data…" });
      await reload();
      setMsg({ kind: "ok", text: "Saved." });
    } catch (e) { setMsg({ kind: "error", text: errMsg(e) }); } finally { setBusy(null); }
  };
  return (
    <Card title="Privacy" sub="What goes online, and what the local database keeps. Replies are never stored, and of a prompt at most its first line, as a title.">
      {!live && <StaticNote />}
      <ul className="toggles">
        {PRIVACY.map(([k, label, help]) => (
          <li key={k}>
            <label className="toggle">
              <input type="checkbox" role="switch" checked={!!vals[k]} disabled={!live || busy !== null} onChange={(e) => change(k, e.target.checked)} />
              <span className="sw" aria-hidden="true" />
              <span><b>{label}</b><span className="sub">{help}</span></span>
            </label>
            {busy === k && <span className="muted small">Saving…</span>}
          </li>
        ))}
      </ul>
      {msg && <Msg kind={msg.kind}>{msg.text}</Msg>}
    </Card>
  );
}

function PricingCard() {
  const { D } = useData();
  const P = D.pricing;
  const fmtP = (v: number | null | undefined) => (v == null ? "–" : "$" + (+v.toFixed(4)).toString());
  const overrides = Object.entries(P.overrides || {});
  return (
    <Card title="Pricing" sub="List API prices per million tokens. Price lists are merged in order: bundled, then endpoints, then your overrides.">
      {P.unpriced.length > 0 && (
        <div className="warnbox">
          <b>Not priced:</b> {P.unpriced.map(([m, c], i) => <span key={m}>{i ? ", " : ""}<code>{m}</code> ×{num(c)}</span>)}.
          {" "}These responses count as $0 until a price exists. Add an override with <code>pt config set pricing.overrides.&lt;model&gt; …</code>.
        </div>
      )}
      <h3 className="h3">Endpoints</h3>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Name</th><th>Status</th><th>Format</th><th>URL</th></tr></thead>
          <tbody>
            {P.endpoints.map((e) => (
              <tr key={e.name}>
                <td className="nowrap">{e.name}{!e.enabled && <span className="badge">Disabled</span>}</td>
                <td className="nowrap">{P.status[e.name] || "–"}</td>
                <td>{e.format}</td>
                <td className="url"><code>{e.url}</code></td>
              </tr>
            ))}
            {!P.endpoints.length && <tr><td colSpan={4} className="empty">No endpoints: only bundled prices are used.</td></tr>}
          </tbody>
        </table>
      </div>
      <h3 className="h3">Models in use</h3>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Model</th><th>Tool</th><th>Priced as</th><th>How</th><th>Source</th><th className="num">Input</th><th className="num">Output</th><th className="num">Cache read</th></tr></thead>
          <tbody>
            {P.models.map((m) => (
              <tr key={m.model + m.tool}>
                <td><code>{m.model}</code></td>
                <td className="tool">{D.tools[m.tool] ? <ToolName t={m.tool} /> : "–"}</td>
                <td>{m.key ? <code>{m.key}</code> : <span className="warn-text">unpriced</span>}</td>
                <td>{m.how !== "exact" ? <span className="badge" title={m.how === "alias" ? "Internal name mapped to the closest public model" : "Matched by name prefix"}>{m.how}</span> : "exact"}</td>
                <td>{m.source}</td>
                <td className="num">{fmtP(m.input)}</td><td className="num">{fmtP(m.output)}</td><td className="num">{fmtP(m.cache_read)}</td>
              </tr>
            ))}
            {!P.models.length && <tr><td colSpan={8} className="empty">No priced usage yet.</td></tr>}
          </tbody>
        </table>
      </div>
      <h3 className="h3">Overrides</h3>
      {overrides.length ? (
        <ul className="plain">{overrides.map(([k, v]) => <li key={k}><code>{k}</code>: {Object.entries(v).map(([f, p]) => `${f} $${p}`).join(", ")}</li>)}</ul>
      ) : <p className="sub">None. Set one with <code>pt config set pricing.overrides.&lt;model&gt; '{"{"}"input": 3, "output": 15{"}"}'</code>.</p>}
    </Card>
  );
}

function Company() {
  const { D, live } = useData();
  const org = D.account.org!;
  const [err, setErr] = useState<string | null>(null);
  const [sync, setSync] = useState<(SyncResult & { dry: boolean }) | null>(null);
  const [busy, setBusy] = useState(false);
  const doSync = async (dry: boolean) => {
    setBusy(true); setErr(null); setSync(null);
    try { setSync({ ...(await api.sync(dry)), dry }); } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); }
  };
  const days = sync?.detail;
  return (
    <Card title={org.name} icon="building-2" sub={org.status === "active" ? `You're a${org.role === "admin" ? "n" : ""} ${org.role} here. Sending is ${D.sync.enabled ? "automatic" : "only when you ask"}${D.sync.last ? `, last on ${D.sync.last.slice(0, 10)}` : ""}` : "Waiting for an admin to let you in"}>
      {!live ? <StaticNote what="send numbers to your company" /> : (
        <div className="btns">
          <button className="btn" type="button" disabled={busy} onClick={() => doSync(true)}>See what would be sent</button>
          <button className="btn primary" type="button" disabled={busy} onClick={() => doSync(false)}>Send to {org.name}</button>
        </div>
      )}
      {err && <Msg kind="error">{err}</Msg>}
      {sync && days && <Msg kind="ok">{days.days ? `${sync.dry ? "Would send" : "Sent"} ${num(days.days)} ${days.days === 1 ? "day" : "days"}, ${days.from} to ${days.to}${days.encrypted ? ", encrypted" : ""}` : "Nothing new to send"}</Msg>}
    </Card>
  );
}

function Storage() {
  const { D } = useData();
  const S = D.storage;
  return (
    <Card title="Storage" sub="Everything lives in these files. Delete the database to start over.">
      <dl className="facts">
        <dt>Database</dt><dd className="mono">{S.db} <span className="muted">({bytes(S.db_size)})</span></dd>
        <dt>Config</dt><dd className="mono">{S.config}</dd>
        <dt>Data folder</dt><dd className="mono">{S.data_dir}</dd>
        <dt>This device</dt><dd>{D.device}</dd>
        <dt>Version</dt><dd>{D.app.display} {D.app.version} · data contract {D.contract}</dd>
      </dl>
    </Card>
  );
}

import { useData } from "../state";
import { Card, ToolName } from "../components/ui";
import { bytes, money2, num } from "../lib/format";

/** What was read, when, and where it's kept. */
export function Collected() {
  return (
    <>
      <CoverageCard />
      <Places />
      <Runs />
    </>
  );
}

function Runs() {
  const { D } = useData();
  return (
    <Card title="Last checks" icon="refresh-cw">
      <div className="table-wrap">
        <table>
          <thead><tr><th>When</th><th className="num hide-sm">Took</th><th className="num hide-sm">Files read</th><th className="num hide-sm">Data read</th><th className="num">New responses</th><th className="num">New cost</th></tr></thead>
          <tbody>
            {D.runs.slice(0, 10).map((r) => (
              <tr key={r.id}>
                <td className="nowrap">{r.at}{r.err ? <span className="badge gone" title={typeof r.err === "string" ? r.err : "This check reported an error"}>Error</span> : null}</td>
                <td className="num hide-sm">{r.dur}s</td><td className="num hide-sm">{num(r.read)} of {num(r.seen)}</td><td className="num hide-sm">{bytes(r.bytes || 0)}</td>
                <td className="num">{num(r.nu)}</td><td className="num">{money2(r.cost)}</td>
              </tr>
            ))}
            {!D.runs.length && <tr><td colSpan={6} className="empty">None yet. Run <code>pt collect</code>.</td></tr>}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** Every place it looked. */
function Places() {
  const { D } = useData();
  const found = D.sources.filter((s) => s.found), missing = D.sources.filter((s) => !s.found);
  const Item = ({ s }: { s: typeof D.sources[number] }) => {
    const ti = D.tools.findIndex((t) => t.id === s.tool);
    const files = s.roots.reduce((a, r) => a + r.files, 0);
    return (
      <li className={"src" + (s.found ? " found" : "")}>
        <div className="src-head">
          <span className="src-name">
            {ti >= 0 ? <ToolName t={ti} /> : s.name}
          </span>
          <span className="badges">
            {s.experimental && <span className="badge warn" title="This adapter hasn't been checked against real data yet">Untested on real data</span>}
            {!s.token_data && <span className="badge" title="This tool stores no token counts: sessions and prompts only, no cost">Chats only</span>}
          </span>
          <span className="muted small">{s.found ? `${num(files)} files` : "not found"}</span>
        </div>
        {s.note && <p className="sub small">{s.note}</p>}
        {(() => {
          const list = (
            <ul className="roots">
              {s.roots.map((r, i) => (
            <li key={i} className={r.exists ? "" : "missing"}>
              <code>{r.path}</code>
              <span className="muted small">
                {r.label !== "default" ? r.label + " · " : ""}{r.device ? `device ${r.device} · ` : ""}
                {r.exists ? `${num(r.files)} files` : "doesn't exist"}
              </span>
            </li>
              ))}
            </ul>
          );
          return s.found || s.roots.length <= 2 ? list : (
            <details className="roots-more"><summary>{s.roots.length} places checked</summary>{list}</details>
          );
        })()}
      </li>
    );
  };
  return (
    <Card title="Where it looked" icon="plug" sub={`${found.length} tools with data here, ${missing.length} without`}>
      <ul className="srclist">{found.map((s) => <Item key={s.tool} s={s} />)}</ul>
      {missing.length > 0 && <details className="roots-more" style={{ marginTop: 16 }}><summary>{missing.length} tools not found</summary><ul className="srclist" style={{ marginTop: 12 }}>{missing.map((s) => <Item key={s.tool} s={s} />)}</ul></details>}
    </Card>
  );
}

function CoverageCard() {
  const { D } = useData();
  return (
    <Card title="Collected" icon="database" sub="A session's numbers stay even after the tool deletes it">
      <div className="table-wrap">
        <table>
          <thead><tr><th>Tool</th><th className="num">Sessions</th><th className="num">Messages</th><th className="num">Priced responses</th><th className="num">Tool calls</th><th className="num">Source files</th><th className="num">Gone from disk</th></tr></thead>
          <tbody>
            {D.coverage.length ? D.coverage.map((c) => (
              <tr key={c.tool}>
                <td className="tool"><ToolName t={c.tool} /></td>
                <td className="num">{num(c.sessions)}</td><td className="num">{num(c.msgs)}</td>
                <td className="num">{c.usage ? num(c.usage) : <span className="muted">no token data</span>}</td>
                <td className="num">{c.calls ? num(c.calls) : "–"}</td><td className="num">{num(c.files)}</td>
                <td className="num">{c.missing ? num(c.missing) : "–"}</td>
              </tr>
            )) : <tr><td colSpan={7} className="empty">Nothing collected yet.</td></tr>}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

/** What the numbers mean, for anyone who wants to check them. */
export function Method() {
  const { D } = useData();
  return (
    <Card title="How the numbers are made" icon="receipt">
      <div className="notes method">
        <p><b>Cost</b> is what the same use would cost at list API prices, worked out per response from its input, output, cache-read and cache-write tokens. A subscription costs you its plan price, not this.</p>
        <p><b>Prompts</b> are messages you typed. Tool results, automatic messages and text the tools add themselves don't count.</p>
        <p><b>Agent time</b> adds up the gaps between responses in a session, leaving out gaps over {D.game.idle / 60} minutes. A <b>solo run</b> is a stretch of it with no prompt from you.</p>
        <p><b>Sign-in</b> is the credential the tool recorded, kept as a short one-way code. Some tools record none, so those show as not recorded.</p>
        <p><b>Estimated</b> marks anything that isn't a direct count: the month-end figure, cache savings, and the words and novels under Records.</p>
        <p>Everything is kept in one SQLite file you can query. It has ready-made views: <code>daily</code>, <code>monthly</code>, <code>by_model</code>, <code>prompts_daily</code>, <code>tool_calls_daily</code>, <code>session_summary</code> and <code>run_log</code>.</p>
      </div>
    </Card>
  );
}

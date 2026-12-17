import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { useData, useFilters } from "../state";
import { Card, PageHead, ToolName, rowLink } from "../components/ui";
import { sessionsIn } from "../data/extra";
import { dur, money2, num } from "../lib/format";
import type { Session } from "../types";

type SortKey = "cost" | "recent" | "prompts" | "calls" | "hours";
interface UI { q: string; sort: SortKey; inRange: boolean; gone: boolean; tool: string; all: boolean }
// Kept outside React so the table state survives a visit to a session's page and back.
let saved: UI = { q: "", sort: "cost", inRange: true, gone: false, tool: "", all: false };

const CMP: Record<SortKey, (a: Session, b: Session) => number> = {
  cost: (a, b) => b.cost - a.cost || ((b.last || "") > (a.last || "") ? 1 : -1),
  recent: (a, b) => ((b.last || "") > (a.last || "") ? 1 : (b.last || "") < (a.last || "") ? -1 : 0),
  prompts: (a, b) => b.prompts - a.prompts,
  calls: (a, b) => b.tc - a.tc,
  hours: (a, b) => (b.enc ? -1 : b.hours) - (a.enc ? -1 : a.hours),
};
const LIMIT = 25;

export function Sessions() {
  const { D, B } = useData();
  const { V, A, R, search } = useFilters();
  const nav = useNavigate();
  const [ui, setUi] = useState<UI>(saved);
  const set = (p: Partial<UI>) => setUi((u) => (saved = { ...u, all: false, ...p }));
  const rows = useMemo(() => {
    const q = ui.q.trim().toLowerCase();
    let r = (ui.inRange ? A.sessInRange : V.sessions).filter(({ s }) => (!ui.gone || s.gone) && (!ui.tool || D.tools[s.tool]?.id === ui.tool));
    if (q) r = r.filter(({ s }) => [s.title, s.project, s.path, s.sid, s.auth, D.tools[s.tool]?.name, D.devices[s.device]].join(" ").toLowerCase().includes(q));
    return [...r].sort((a, b) => CMP[ui.sort](a.s, b.s));
  }, [ui, A, V, D]);
  const within = useMemo(() => new Map(sessionsIn(D, B, V, R).map((x) => [x.i, x.cost])), [D, B, V, R]);
  const part = R.days < B.ND; // with everything selected the two costs are the same
  const max = Math.max(0.0001, ...rows.map(({ s }) => s.cost));
  const shown = ui.all ? rows : rows.slice(0, LIMIT);
  const multiDev = D.devices.length > 1;
  const open = (i: number) => nav({ pathname: `/sessions/${i}`, search });
  return (
    <>
      <PageHead title="Sessions" sub="Every chat found, across all tools" />
      <Card>
        <div className="controls">
          <input type="search" placeholder="Search titles, projects, paths, ids" aria-label="Search sessions" value={ui.q} onChange={(e) => set({ q: e.target.value })} />
          <select aria-label="Sort sessions" value={ui.sort} onChange={(e) => set({ sort: e.target.value as SortKey })}>
            <option value="cost">Most expensive</option><option value="recent">Most recent</option><option value="prompts">Most prompts</option>
            <option value="calls">Most tool calls</option><option value="hours">Longest</option>
          </select>
          <select aria-label="Tool" value={ui.tool} onChange={(e) => set({ tool: e.target.value })}>
            <option value="">All tools</option>
            {D.tools.map((t, i) => V.on(i) && <option key={t.id} value={t.id}>{t.name}</option>)}
          </select>
          <label><input type="checkbox" checked={ui.inRange} onChange={(e) => set({ inRange: e.target.checked })} /> Active in {R.label.toLowerCase()}</label>
          <label><input type="checkbox" checked={ui.gone} onChange={(e) => set({ gone: e.target.checked })} /> Only deleted from disk</label>
          <span className="muted count">{num(rows.length)} sessions</span>
        </div>
        <div className="table-wrap">
          <table className="sessions">
            <thead><tr>
              <th>Session</th><th className="hide-sm">Tool</th><th className="hide-sm">Last active</th><th className="num" title="The whole session">Cost</th>{part && <th className="num hide-sm" title={`Only the part in: ${R.label}`}>In range</th>}<th className="share hide-sm"><span className="sr">Relative cost</span></th>
              <th className="num hide-sm">Prompts</th><th className="num hide-sm">Responses</th><th className="num hide-sm">Tool calls</th><th className="num hide-sm">Length</th>
            </tr></thead>
            <tbody>
              {shown.length ? shown.map(({ s, i }) => (
                <tr key={i} {...rowLink(() => open(i))}>
                  <td className="title">
                    <span className="t">{s.title || <span className="muted">Untitled session</span>}</span>
                    {s.enc && <span className="badge" title="Encrypted chat: no times or content can be read">Encrypted</span>}
                    {s.gone && <span className="badge gone" title="The tool's own copy is gone; its numbers are kept in the Promptempo database.">Deleted from disk</span>}
                    <span className="proj"><span className="show-sm">{D.tools[s.tool]?.name} · {s.last ? `last ${s.last}` : ""}<br /></span>{[s.project, multiDev ? D.devices[s.device] : null, D.auths.length > 1 && s.auth !== "Not recorded" ? s.auth : null].filter(Boolean).join(" · ")}</span>
                  </td>
                  <td className="tool hide-sm"><ToolName t={s.tool} /></td>
                  <td className="nowrap hide-sm">{s.last || "–"}</td>
                  <td className="num">{s.n ? money2(s.cost) : "–"}</td>
                  {part && <td className="num hide-sm">{s.n ? money2(within.get(i) || 0) : "–"}</td>}
                  <td className="share hide-sm"><div style={{ width: Math.max(s.cost > 0 ? 2 : 0, (s.cost / max) * 100) + "%", background: B.toolColor[s.tool] }} /></td>
                  <td className="num hide-sm">{s.prompts ? num(s.prompts) : "–"}</td>
                  <td className="num hide-sm">{s.n ? num(s.n) : s.replies ? num(s.replies) : "–"}</td>
                  <td className="num hide-sm">{s.tc ? num(s.tc) : "–"}</td>
                  <td className="num hide-sm">{s.hours > 0 && !s.enc ? dur(s.hours) : "–"}</td>
                </tr>
              )) : <tr><td colSpan={10} className="empty">No sessions match these filters.</td></tr>}
            </tbody>
          </table>
        </div>
        {!ui.all && rows.length > LIMIT && (
          <button className="more" type="button" onClick={() => setUi((u) => (saved = { ...u, all: true }))}>Show all {num(rows.length)} sessions</button>
        )}
      </Card>
    </>
  );
}

import type { KeyboardEvent, ReactNode } from "react";
import { useData } from "../state";
import { money } from "../lib/format";
import { Icon } from "./Icon";
import type { IconName } from "./Icon";

export function Card({ title, icon, sub, right, children, className, id }: {
  title?: ReactNode; icon?: IconName; sub?: ReactNode; right?: ReactNode; children: ReactNode; className?: string; id?: string;
}) {
  return (
    <section className={"card" + (className ? " " + className : "")} id={id}>
      {(title || sub || right) && (
        <div className="card-head">
          <div>{title && <h2>{icon && <Icon name={icon} />}{title}</h2>}{sub && <p className="sub">{sub}</p>}</div>
          {right}
        </div>
      )}
      {children}
    </section>
  );
}

export function PageHead({ title, sub, right }: { title: string; sub?: ReactNode; right?: ReactNode }) {
  return (
    <header className="page-head">
      <div><h1>{title}</h1>{sub && <p className="sub">{sub}</p>}</div>
      {right}
    </header>
  );
}

export function Section({ title, icon, sub }: { title: string; icon?: IconName; sub?: ReactNode }) {
  return <div className="section-title"><h2>{icon && <Icon name={icon} size={20} />}{title}</h2>{sub && <span className="sub">{sub}</span>}</div>;
}

export interface TileDef { label: string; icon?: IconName; v: ReactNode; d?: ReactNode; cls?: string; go?: () => void }
export function Tiles({ tiles, className }: { tiles: TileDef[]; className?: string }) {
  return (
    <div className={"tiles" + (className ? " " + className : "")}>
      {tiles.map((t, i) => {
        const inner = (
          <>
            <span className="label">{t.icon && <Icon name={t.icon} size={16} />}{t.label}</span>
            <span className="v">{t.v}</span>
            {t.d != null && t.d !== "" && <span className={"d" + (t.cls ? " " + t.cls : "")}>{t.d}</span>}
          </>
        );
        return t.go ? <button type="button" className="tile" key={i} onClick={t.go}>{inner}</button> : <div className="tile" key={i}>{inner}</div>;
      })}
    </div>
  );
}

export function StatRow({ items }: { items: [ReactNode, string][] }) {
  return <div className="statrow">{items.map(([v, l], i) => <span key={i}><b>{v}</b>{l}</span>)}</div>;
}

/** Collapsible table view of a chart's data (accessibility: tables available for main charts). */
export function TableView({ summary = "Show as table", head, rows, numCols }: {
  summary?: string; head: string[]; rows: ReactNode[][]; numCols?: number[];
}) {
  const nums = new Set(numCols ?? head.map((_, i) => i).filter((i) => i > 0));
  return (
    <details className="tableview">
      <summary>{summary}</summary>
      <div className="table-wrap">
        <table>
          <thead><tr>{head.map((h, i) => <th key={i} className={nums.has(i) ? "num" : ""}>{h}</th>)}</tr></thead>
          <tbody>
            {rows.length ? rows.map((r, i) => (
              <tr key={i}>{r.map((c, j) => <td key={j} className={nums.has(j) ? "num" : ""}>{c}</td>)}</tr>
            )) : <tr><td colSpan={head.length} className="empty">No rows.</td></tr>}
          </tbody>
        </table>
      </div>
    </details>
  );
}

export function ToolName({ t }: { t: number }) {
  const { D, B } = useData();
  return <span className="toolname"><i className="dot" style={{ background: B.toolColor[t] }} />{D.tools[t]?.name ?? "Unknown tool"}</span>;
}

/** Props that make a whole table row open something, by click or by keyboard. */
export const rowLink = (go: () => void) => ({ className: "click", tabIndex: 0, onClick: go, onKeyDown: (e: KeyboardEvent) => { if (e.key === "Enter") go(); } });

/** Dollars more or less than before. Spending more is the warm color, less is the green one. */
export function Change({ now, before }: { now: number; before: number }) {
  const d = now - before;
  if (Math.abs(d) < 0.005) return <span className="muted">no change</span>;
  return <span className={d > 0 ? "up" : "down"}>{d > 0 ? "+" : ""}{money(d, Math.abs(d) < 100 ? 2 : 0)}</span>;
}

export function StaticNote({ what = "change settings" }: { what?: string }) {
  return (
    <p className="note-static">
      This is a read-only export. Open with <code>pt ui</code> to {what}.
    </p>
  );
}

export function Msg({ kind, children }: { kind: "error" | "ok" | "info"; children: ReactNode }) {
  return <div className={"msg " + kind} role={kind === "error" ? "alert" : "status"}>{children}</div>;
}

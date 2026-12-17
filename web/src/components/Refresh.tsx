import { useState } from "react";
import { useData } from "../state";
import { api, errMsg } from "../data/api";
import { money2 } from "../lib/format";
import { Icon } from "./Icon";

/** Reads the tools' logs again and says what was new. */
export function Refresh() {
  const { live, reload } = useData();
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState("");
  if (!live) return null;
  const run = async () => {
    setBusy(true); setNote("");
    try {
      const r = await api.collect();
      await reload();
      setNote(r.error ? String(r.error) : r.new_usage ? `${money2(r.new_cost)} of new usage` : "Nothing new");
    } catch (e) { setNote(errMsg(e)); } finally { setBusy(false); }
  };
  return (
    <>
      <button className="theme" type="button" disabled={busy} onClick={run}><Icon name="refresh-cw" size={14} />{busy ? "Reading logs…" : "Check for new usage"}</button>
      {note && <span className="meta" role="status">{note}</span>}
    </>
  );
}

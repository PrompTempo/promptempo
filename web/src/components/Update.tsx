import { useEffect, useState } from "react";
import { useData } from "../state";
import { api, errMsg } from "../data/api";
import type { UpdateStatus } from "../data/api";

/** Under the version: look for a newer one, install it after a yes. Offline, only how to do it yourself. */
export function Update() {
  const { D, live } = useData();
  const [u, setU] = useState<UpdateStatus | null>(null);
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [copied, setCopied] = useState(false);
  const offline = D.privacy.offline;
  useEffect(() => {
    setOpen(false); setErr("");
    if (live) api.update().then(setU, () => setU(null));      // not worth a message: nobody asked yet
  }, [live, offline]);
  if (!live || !u) return null;

  const run = async (ask: () => Promise<UpdateStatus>) => {
    setBusy(true); setErr("");
    try { setU(await ask()); } catch (e) { setErr(errMsg(e)); } finally { setBusy(false); setOpen(true); }
  };
  const newer = u.state === "newer" && u.can_install;
  const click = () => {
    if (u.state === "offline") setOpen((o) => !o);
    else if (!newer) void run(api.checkUpdate);
    else if (window.confirm(`${u.text}. Install it with pip now?`)) void run(api.installUpdate);
  };
  const copy = () => navigator.clipboard.writeText(u.command!).then(() => setCopied(true), () => setErr("Copying didn't work, so select the command instead"));
  return (
    <div className="update">
      {u.state !== "installed" && (
        <button type="button" disabled={busy} aria-expanded={u.state === "offline" ? open : undefined} onClick={click}>
          {busy ? "Working…" : newer ? `Update to ${u.newest}` : u.state === "offline" ? "May be out of date" : "Check for updates"}
        </button>
      )}
      <div role="status">
        {open && !err && <p>{u.text}</p>}
        {err && <p>{err}</p>}
        {open && u.command && !newer && (u.state === "offline" || u.state === "newer") && (
          <p><code>{u.command}</code> <button type="button" onClick={copy}>{copied ? "Copied" : "Copy"}</button></p>
        )}
      </div>
    </div>
  );
}

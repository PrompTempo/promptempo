// Sharing: the global leaderboard first, then a picture and words to post. Badges for a README are on the site.
import { useEffect, useRef, useState } from "react";
import type { ReactNode } from "react";
import { useData } from "../state";
import { Card, Msg, PageHead } from "../components/ui";
import { Icon } from "../components/Icon";
import { api, errMsg } from "../data/api";
import type { PosterTemplate, PublishPreview, ShareKit, SignIn } from "../data/api";
import { ago, compact, money, num } from "../lib/format";

function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function Share() {
  const { live } = useData();
  return (
    <>
      <PageHead title="Share" />
      {live ? <><Board /><Post /></> : <Card><p className="notes">Sharing needs the live dashboard. Open it with <code>pt ui</code>.</p></Card>}
    </>
  );
}

/** Go online, sign in, push: whichever comes next. */
function Board() {
  const { D } = useData();
  const [note, setNote] = useState<ReactNode>(null);
  const on = D.share.published;
  return (
    <Card title="Global leaderboard" icon="trophy">
      <div className="board">
        {note && <Msg kind="info">{note}</Msg>}
        {D.privacy.offline ? <Offline up={!!on} /> : D.account.mode !== "cloud" ? <SignInStep done={setNote} /> : <Push />}
      </div>
    </Card>
  );
}

function Offline({ up }: { up: boolean }) {
  const { reload } = useData();
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const go = async () => {
    setBusy(true); setErr("");
    try { await api.setConfig("privacy.offline", false); await reload(); } catch (e) { setErr(errMsg(e)); setBusy(false); }
  };
  return (
    <>
      <p>You're offline{up ? ", and your last numbers are still on the leaderboard" : ""}. Go online to see where you rank and compare with other people</p>
      <button className="btn primary" type="button" disabled={busy} onClick={go}><Icon name="globe" size={16} />Go online</button>
      <p className="sub small">This also lets it download model prices once a day. Your numbers are only sent when you say so</p>
      {err && <Msg kind="error">{err}</Msg>}
    </>
  );
}

function SignInStep({ done }: { done: (note: ReactNode) => void }) {
  const { reload } = useData();
  const [site, setSite] = useState<string | null | undefined>(undefined);
  const [typed, setTyped] = useState("");
  const [s, setS] = useState<SignIn>({ state: "none" });
  const [err, setErr] = useState("");
  useEffect(() => { api.account().then((a) => setSite(a.site), (e) => { setSite(null); setErr(errMsg(e)); }); api.signInState().then((x) => x.state === "waiting" && setS(x), () => undefined); }, []);
  useEffect(() => {
    if (s.state === "done") {
      if (s.approved === false) done(<>One more step: on a computer you already use, run <code>pt devices approve {s.device}</code></>);
      void reload();
    }
    if (s.state !== "waiting") return;
    const t = setInterval(() => api.signInState().then(setS, (e) => setErr(errMsg(e))), 2000);
    return () => clearInterval(t);
  }, [s, reload, done]);
  const start = async () => {
    setErr(""); setS({ state: "starting" });
    try { setS(await api.signIn(typed.trim())); } catch (e) { setErr(errMsg(e)); setS({ state: "none" }); }
  };
  if (s.state === "waiting") return (
    <>
      <p>Sign in on the page that just opened, and check that it shows this code</p>
      <div className="signcode">{s.code}</div>
      <p className="sub small">No new tab? <a href={s.link} target="_blank" rel="noopener noreferrer">Open the sign-in page</a></p>
      {err && <Msg kind="error">{err}</Msg>}
    </>
  );
  return (
    <form className="board" onSubmit={(e) => { e.preventDefault(); void start(); }}>
      <p>You're online. Sign in to add your numbers. Nothing is sent yet</p>
      {site === null && <label className="field">Address of the site<input type="text" value={typed} placeholder="https://" onChange={(e) => setTyped(e.target.value)} /></label>}
      <button className="btn primary" type="submit" disabled={site === undefined || s.state === "starting" || (site === null && !typed.trim())}><Icon name="log-in" size={16} />{s.state === "starting" ? "Opening…" : "Sign in"}</button>
      {(err || s.error) && <Msg kind="error">{err || s.error}</Msg>}
    </form>
  );
}

const PARTS: [string, string][] = [["cost", "Cost and level"], ["tools", "AI tools"], ["models", "Models"], ["hours", "Hours you prompt"], ["months", "Months"], ["calendar", "Last 26 weeks, day by day"]];

function Push() {
  const { D, reload } = useData();
  const on = D.share.published, site = D.share.endpoint || D.account.server || "";
  const [handle, setHandle] = useState(on?.handle || D.share.handle || "");
  const [look, setLook] = useState<(PublishPreview & { real: boolean }) | null>(null);
  const [personal, setPersonal] = useState("");
  const [edit, setEdit] = useState(!on);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ kind: "ok" | "error"; text: string } | null>(null);
  const work = async (f: () => Promise<void>) => {
    setBusy(true); setMsg(null);
    try { await f(); } catch (e) { setMsg({ kind: "error", text: errMsg(e) }); } finally { setBusy(false); }
  };
  const send = async (p: PublishPreview, real: boolean) => {
    await api.publish(p.handle, p.parts, real);
    setLook(null); setEdit(false);
    await reload();
    setMsg({ kind: "ok", text: "Your numbers are on the leaderboard" });
  };
  /** Shows what would be public. An update with nothing new in it goes straight out. */
  const push = (real = false) => work(async () => {
    setPersonal(""); setLook(null);
    const p = await api.look(handle.trim(), real);
    if (p.personal) return setPersonal(p.personal);
    if (on && !edit && p.parts.every((x) => D.share.agreed?.includes(x))) return send(p, real);
    setLook({ ...p, real });
  });
  const include = (k: string, v: boolean) => work(async () => { setLook(null); await api.setConfig(`share.include.${k}`, v); await reload(); });
  const down = () => window.confirm(`Take @${on?.handle} off the leaderboard?`) && work(async () => {
    await api.unpublish(); await reload(); setEdit(true);
    setMsg({ kind: "ok", text: "You're off the leaderboard" });
  });
  return (
    <>
      {on && (
        <>
          <div>
            <div className="place">{on.rank ? `#${num(on.rank)}` : `@${on.handle}`}</div>
            <p className="sub">{on.rank ? `of ${num(on.of ?? on.rank)} as @${on.handle}, ` : ""}updated {ago(Math.max(0, Date.now() / 1000 - on.at))} ago</p>
          </div>
          <div className="btns">
            <button className="btn primary" type="button" disabled={busy} onClick={() => push()}><Icon name="refresh-cw" size={16} />{busy ? "Working…" : "Push my latest numbers"}</button>
            <a className="btn" href={site} target="_blank" rel="noopener noreferrer"><Icon name="trophy" size={16} />Leaderboard</a>
            <a className="btn" href={on.url} target="_blank" rel="noopener noreferrer"><Icon name="user-round" size={16} />Your profile</a>
            <a className="btn" href={`${site}/me/badges`} target="_blank" rel="noopener noreferrer"><Icon name="medal" size={16} />README badges</a>
          </div>
          <form className="fields" action={`${site}/vs`} method="get" target="_blank">
            <input type="hidden" name="a" value={on.handle} />
            <label className="field">Compare with<input type="text" name="b" required maxLength={25} placeholder="their nickname" autoCapitalize="none" spellCheck={false} /></label>
            <button className="btn" type="submit"><Icon name="swords" size={16} />Compare</button>
          </form>
        </>
      )}
      {edit && !look && (
        <form className="board" onSubmit={(e) => { e.preventDefault(); void push(); }}>
          {!on && <p>Pick a nickname and what people can see</p>}
          <label className="field">Nickname<input type="text" value={handle} maxLength={24} placeholder="not your real name" autoCapitalize="none" spellCheck={false} onChange={(e) => setHandle(e.target.value)} /></label>
          <div className="checks">{PARTS.map(([k, label]) => <label key={k}><input type="checkbox" checked={D.share.include[k] ?? k !== "calendar"} disabled={busy} onChange={(e) => void include(k, e.target.checked)} /> {label}</label>)}</div>
          <button className="btn primary" type="submit" disabled={busy || !handle.trim()}>{busy ? "Working…" : "Next"}</button>
        </form>
      )}
      {personal && <Msg kind="info">{personal[0].toUpperCase() + personal.slice(1)}. <button className="linkish" type="button" onClick={() => push(true)}>Use it anyway</button></Msg>}
      {look && (
        <div className="public">
          <b>Anyone will see this as @{look.handle}</b>
          <p className="sub">{[look.type && `Type ${look.type}`, look.level != null && `level ${look.level}`, look.cost != null && `${money(look.cost, 0)} at API prices`, `${compact(look.tokens)} tokens`, `${num(look.prompts)} prompts`, "badges, streaks and records", ...look.also].filter(Boolean).join(", ")}</p>
          <p className="sub">Not sent: your name, email, prompts, titles, projects{look.left_out.length ? `, and the accounts ${look.left_out.join(", ")}` : ""}</p>
          <p className="sub small">Publishing means you agree to the <a href={`${look.site}/terms`} target="_blank" rel="noopener noreferrer">terms</a></p>
          <div className="btns">
            <button className="btn primary" type="button" disabled={busy} onClick={() => work(() => send(look, look.real))}>{busy ? "Sending…" : "Yes, make it public"}</button>
            <button className="btn" type="button" disabled={busy} onClick={() => { setLook(null); setEdit(true); }}>Back</button>
          </div>
        </div>
      )}
      {msg && <Msg kind={msg.kind}>{msg.text}</Msg>}
      {on && !look && <div className="foot">
        <button className="linkish" type="button" onClick={() => setEdit((v) => !v)}>{edit ? "Keep it as it is" : "Change what people see"}</button>
        <button className="linkish" type="button" disabled={busy} onClick={down}>Take it down</button>
      </div>}
    </>
  );
}

const NETWORKS: Record<string, string> = { x: "X", bluesky: "Bluesky", threads: "Threads", linkedin: "LinkedIn", reddit: "Reddit", whatsapp: "WhatsApp" };

/** A picture and the words to go with it, for the same range. */
function Post() {
  const { D } = useData();
  const [templates, setTemplates] = useState<PosterTemplate[]>([]);
  const [tpl, setTpl] = useState("");
  const [range, setRange] = useState("all");
  const [theme, setTheme] = useState<"light" | "dark">("light");
  const [img, setImg] = useState<{ url: string; blob: Blob } | null>(null);
  const [kit, setKit] = useState<ShareKit | null>(null);
  const [err, setErr] = useState("");
  const last = useRef("");
  const handle = D.share.published?.handle;
  useEffect(() => { api.posterTemplates().then((t) => { setTemplates(t); setTpl(t[0]?.id ?? ""); }, (e) => setErr(errMsg(e))); return () => URL.revokeObjectURL(last.current); }, []);
  useEffect(() => {
    if (!tpl) return;
    let on = true;
    setErr(""); setImg(null);
    api.poster({ template: tpl, range, theme, handle }).then((blob) => {
      if (!on) return;
      URL.revokeObjectURL(last.current);
      last.current = URL.createObjectURL(blob);
      setImg({ url: last.current, blob });
    }, (e) => on && setErr(errMsg(e)));
    return () => { on = false; };
  }, [tpl, range, theme, handle]);
  useEffect(() => {
    let on = true;
    api.kit(range).then((k) => on && setKit(k), (e) => on && setErr(errMsg(e)));
    return () => { on = false; };
  }, [range, handle]);
  const t = templates.find((x) => x.id === tpl);
  return (
    <Card title="Post it" icon="share-2">
      <div className="poster">
        <div className="preview" style={t ? { aspectRatio: `${t.width} / ${t.height}`, maxWidth: Math.round((640 * t.width) / t.height) } : undefined}>
          {img ? <img src={img.url} alt={`${t?.name ?? "Picture"} with your numbers`} /> : <span className="muted">{err ? "No picture" : "Drawing…"}</span>}
        </div>
        <div className="side-form">
          <div className="fields">
            <label className="field">Picture<select value={tpl} onChange={(e) => setTpl(e.target.value)}>{templates.map((x) => <option key={x.id} value={x.id}>{x.name}</option>)}</select></label>
            <label className="field">Time<select value={range} onChange={(e) => setRange(e.target.value)}><option value="7d">Last 7 days</option><option value="30d">Last 30 days</option><option value={D.today.slice(0, 4)}>This year</option><option value="all">All time</option></select></label>
            <label className="field">Colors<select value={theme} onChange={(e) => setTheme(e.target.value as "light" | "dark")}><option value="light">Light</option><option value="dark">Dark</option></select></label>
          </div>
          <div className="btns"><button className="btn primary" type="button" disabled={!img} onClick={() => img && download(img.blob, `promptempo-${tpl}.png`)}>Download picture</button></div>
          {kit && (
            <>
              <textarea className="post" readOnly rows={8} value={kit.text} aria-label="Words to post" />
              <div className="links">
                <Copy text={kit.text}>Copy text</Copy>
                {Object.entries(kit.links).map(([k, url]) => <a key={k} className="btn small" href={url} target="_blank" rel="noopener noreferrer">{NETWORKS[k] ?? k}</a>)}
              </div>
              <p className="sub small">These open the site with the text filled in. Add the picture yourself</p>
            </>
          )}
          {err && <Msg kind="error">{err}</Msg>}
        </div>
      </div>
    </Card>
  );
}

/** Puts text on the clipboard and says so for a moment. */
function Copy({ text, children }: { text: string; children: string }) {
  const [state, setState] = useState<"" | "ok" | "no">("");
  const copy = () => {
    const done = (v: "ok" | "no") => { setState(v); setTimeout(() => setState(""), 1600); };
    if (!navigator.clipboard) return done("no");
    navigator.clipboard.writeText(text).then(() => done("ok"), () => done("no"));
  };
  return <button className="btn small" type="button" onClick={copy}><Icon name={state === "ok" ? "check" : "copy"} size={14} />{state === "ok" ? "Copied" : state === "no" ? "Copy failed" : children}</button>;
}

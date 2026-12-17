// Dev-only stand-ins for the local server so `npm run dev` works without Python.
// Only called behind `import.meta.env.DEV`, so the production build drops it.

const ok = (body: unknown) =>
  new Response(JSON.stringify(body), { status: 200, headers: { "Content-Type": "application/json" } });
const wait = (ms: number) => new Promise((r) => setTimeout(r, ms));

async function posterPng(q: URLSearchParams): Promise<Blob> {
  const c = document.createElement("canvas");
  c.width = 540; c.height = 675;
  const g = c.getContext("2d")!;
  const dark = q.get("theme") === "dark";
  g.fillStyle = dark ? "#16191d" : "#fcfcfd"; g.fillRect(0, 0, c.width, c.height);
  g.fillStyle = dark ? "#f2f3f5" : "#0e1116";
  g.font = "600 34px sans-serif"; g.fillText("Dev mock poster", 40, 90);
  g.font = "20px monospace";
  g.fillText(`${q.get("template")}  ${q.get("from")} → ${q.get("to")}`, 40, 140);
  if (q.get("handle")) g.fillText("@" + q.get("handle"), 40, 180);
  return new Promise((r) => c.toBlob((b) => r(b!), "image/png"));
}

export async function devMock(method: string, path: string): Promise<Response | null> {
  if (path === "/api/data") return fetch("/dev-data/sample-data.json", { cache: "no-store" });
  await wait(350);
  if (path === "/api/collect")
    return ok({ run: 2, files_seen: 100, files_read: 3, new_usage: 12, new_msgs: 30, new_calls: 9, new_sessions: 0, new_cost: 1.23, total_cost: 1000, error: null });
  if (path === "/api/config") return ok({ ok: true });
  if (path.startsWith("/api/update")) return ok({ version: "0.0.0", state: "offline", text: "Dev mode. It may be out of date", command: "pip install --upgrade example", can_install: false });
  if (path === "/api/poster/templates")
    return ok([
      { id: "summary", name: "Summary", description: "Headline total, top tools and models", width: 1080, height: 1350 },
      { id: "calendar", name: "Calendar", description: "A year of days as a heatmap", width: 1080, height: 1080 },
      { id: "wide", name: "Wide banner", description: "For a profile header", width: 1500, height: 500 },
    ]);
  if (path.startsWith("/api/poster?")) {
    const blob = await posterPng(new URLSearchParams(path.split("?")[1]));
    return new Response(blob, { status: 200, headers: { "Content-Type": "image/png" } });
  }
  if (path === "/api/login") return ok(method === "POST" ? { state: "failed", error: "Not in dev mode." } : { state: "none" });
  if (path === "/api/account") return ok({ mode: "local", server: null, site: null, org: null, sync: { enabled: false, level: "daily" }, signed_in: false });
  if (path.startsWith("/api/share/kit")) return ok({ text: "Made-up post text.", url: null, links: { x: "https://x.com/intent/post?text=test" } });
  if (path.startsWith("/api/publish")) return ok({ handle: "dev", crew: null, site: "https://example.com", type: "SAFD", level: 12, cost: 123.45, tokens: 1e6, prompts: 678, also: [], left_out: [], parts: ["tools"], url: "https://example.com/@dev" });
  if (path === "/api/accounts") return ok({ ok: true, accounts: [] });
  if (path.startsWith("/api/insights")) return ok(((await (await fetch("/dev-data/sample-data.json")).json()) as { insights: { all: unknown } }).insights.all);
  if (path === "/api/sync") return ok({ ok: false, records: 0, batches: 0, detail: "Not signed in (dev mock)." });
  return null;
}

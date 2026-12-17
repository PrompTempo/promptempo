import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { HashRouter } from "react-router-dom";
import "./styles.css";
import type { Payload } from "./types";
import { ApiError, api, captureToken, detectMode, errMsg } from "./data/api";
import type { Mode } from "./data/api";
import { DataProvider } from "./state";
import { App } from "./App";
import { Logo } from "./components/Logo";

function Boot() {
  const [mode] = useState<Mode>(detectMode);
  const [data, setData] = useState<Payload | null>(() => window.__PT_DATA__ || null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    if (data) return;
    captureToken();
    api.data().then(setData, (e) => setError(errMsg(e) + (e instanceof ApiError && e.status ? ` (HTTP ${e.status})` : "")));
  }, [data]);
  if (error)
    return (
      <div className="boot">
        <Logo size={40} />
        <h1>Couldn't load your usage data</h1>
        <p className="sub">{error}</p>
        <p className="sub">Run <code>pt ui</code> to open the live dashboard, or <code>pt export html</code> for a file you can open anywhere.</p>
        <button className="btn" type="button" onClick={() => { setError(null); setData(null); location.reload(); }}>Try again</button>
      </div>
    );
  if (!data)
    return (
      <div className="boot" aria-busy="true">
        <Logo size={40} />
        <p className="sub">Loading your usage…</p>
      </div>
    );
  if (data.contract !== 1)
    return (
      <div className="boot">
        <Logo size={40} />
        <h1>Unsupported data version</h1>
        <p className="sub">This dashboard reads data contract 1, but got {String(data.contract)}. Update Promptempo.</p>
      </div>
    );
  return (
    <DataProvider initial={data} mode={mode}>
      <HashRouter>
        <App />
      </HashRouter>
    </DataProvider>
  );
}

function start() {
  createRoot(document.getElementById("root")!).render(
    <StrictMode>
      <Boot />
    </StrictMode>,
  );
}
// The exporter may inline this script in <head>; wait for #root.
if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
else start();

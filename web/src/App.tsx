import { Fragment, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useLocation } from "react-router-dom";
import { FilterProvider, useData, useFilters, useTheme } from "./state";
import { Logo } from "./components/Logo";
import { Icon } from "./components/Icon";
import { Tooltip, tip } from "./components/Tooltip";
import { FilterBar } from "./components/FilterBar";
import { longDay } from "./lib/format";
import { PAGES, filtersAt, pageAt } from "./pages";
import { Refresh } from "./components/Refresh";
import { Update } from "./components/Update";

export function App() {
  return (
    <FilterProvider>
      <Shell />
      <Tooltip />
    </FilterProvider>
  );
}

const THEME_ICON = { auto: "monitor", light: "sun", dark: "moon" } as const;

function Shell() {
  const { D, mode } = useData();
  const { search } = useFilters();
  const [theme, cycleTheme] = useTheme();
  const [menu, setMenu] = useState(false);
  const loc = useLocation();
  useEffect(() => { setMenu(false); tip.hide(); window.scrollTo(0, 0); }, [loc.pathname]);
  const current = pageAt(loc.pathname), filters = filtersAt(loc.pathname);
  useEffect(() => { document.title = `${current ? current.label + " · " : ""}${D.app.display || "Promptempo"}`; }, [current, D.app.display]);
  const span = D.days.length ? `${longDay(D.days[0])} – ${longDay(D.days[D.days.length - 1])}` : "no data yet";

  return (
    <div className="app">
      <aside className="side" aria-label="Main">
        <div className="brand">
          <Logo size={30} />
          <div>
            <div className="wordmark">{D.app.display || "Promptempo"}</div>
            <div className="ver">v{D.app.version}</div>
            <Update />
          </div>
          <button className="menu-btn" type="button" aria-expanded={menu} aria-controls="nav" onClick={() => setMenu((m) => !m)}>
            {menu ? "Close" : "Menu"}
          </button>
        </div>
        <nav id="nav" className={menu ? "open" : ""}>
          {PAGES.map((p) => (
            <NavLink key={p.path} to={{ pathname: p.path, search }} end={p.path === "/"} className={({ isActive }) => (isActive ? "active" : "") + (p.gap ? " gap" : "")}>
              <Icon name={p.icon} />{p.label}
            </NavLink>
          ))}
        </nav>
        <div className={"side-foot" + (menu ? " open" : "")}>
          <div className="meta">
            {mode !== "live" && <span>{mode === "static" ? "Static export" : "Dev data"}</span>}
            <span title={span}>Updated {D.generated}</span>
          </div>
          <Refresh />
          <button className="theme" type="button" onClick={cycleTheme} aria-label={`Theme: ${theme}. Click to change.`}><Icon name={THEME_ICON[theme]} size={14} />Theme: {theme}</button>
        </div>
      </aside>
      <main className="main">
        {filters.length > 0 && <FilterBar parts={filters} />}
        <div className="page">
          <Routes>
            {PAGES.map((p) => (
              <Fragment key={p.path}>
                <Route path={p.path} element={p.element} />
                {p.below?.map((b) => <Route key={b.path} path={b.path} element={b.element} />)}
              </Fragment>
            ))}
            <Route path="*" element={<Navigate to={{ pathname: "/", search }} replace />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}

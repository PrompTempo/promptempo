// Every page in the app. To add one: write the component, then add a line here. The sidebar, routes,
// page title and filter bar all follow from this list. Each number has one home: before adding a
// section, check that no other page shows it already.
import type { ReactElement } from "react";
import type { FilterPart } from "../components/FilterBar";
import type { IconName } from "../components/Icon";
import { Activity } from "./Activity";
import { BadgesPage } from "./Badges";
import { Compare } from "./Compare";
import { Overview } from "./Overview";
import { ProjectDetail } from "./Projects";
import { SessionDetail } from "./SessionDetail";
import { Sessions } from "./Sessions";
import { Settings } from "./Settings";
import { Share } from "./Share";
import { Spend } from "./Spend";

interface Route { path: string; element: ReactElement; /** The filters shown in a bar at the top. Empty: no bar (Overview and Compare place their own). */ filters: FilterPart[] }
interface Page extends Route {
  label: string;
  icon: IconName;
  /** Starts a new block in the sidebar. */
  gap?: boolean;
  /** Pages below this one, like a single session. */
  below?: Route[];
}

const RANGE: FilterPart[] = ["range", "tools"];

export const PAGES: Page[] = [
  { path: "/", label: "Overview", icon: "house", element: <Overview />, filters: [] },
  { path: "/spend", label: "Spend", icon: "circle-dollar-sign", element: <Spend />, filters: RANGE,
    below: [{ path: "/spend/compare", element: <Compare />, filters: [] }, { path: "/spend/projects/:name", element: <ProjectDetail />, filters: RANGE }] },
  { path: "/activity", label: "Activity", icon: "calendar-days", element: <Activity />, filters: ["range", "metric", "tools"] },
  { path: "/sessions", label: "Sessions", icon: "messages-square", element: <Sessions />, filters: RANGE, below: [{ path: "/sessions/:index", element: <SessionDetail />, filters: RANGE }] },
  { path: "/badges", label: "Badges", icon: "medal", element: <BadgesPage />, filters: [] },
  { path: "/share", label: "Share", icon: "share-2", element: <Share />, filters: [], gap: true },
  { path: "/settings", label: "Settings", icon: "settings", element: <Settings />, filters: [], below: [{ path: "/settings/:tab", element: <Settings />, filters: [] }] },
];

export const pageAt = (pathname: string) => PAGES.find((p) => (p.path === "/" ? pathname === "/" : pathname === p.path || pathname.startsWith(p.path + "/")));
/** The filters for an address: those of the page below when it is one. */
export const filtersAt = (pathname: string): FilterPart[] => {
  const p = pageAt(pathname);
  return (p?.below?.find((b) => b.path.split("/:")[0] !== p.path && pathname.startsWith(b.path.split("/:")[0])) ?? p)?.filters ?? [];
};

// The pages with a new look, by address. Each loads only when first opened.
// The server lists the same pages in spa.py PAGES.

import { lazy, Suspense, type ReactNode } from "react";
import type { RouteObject } from "react-router";
import { Loading } from "./ui/basics";

const Scheduler = lazy(() => import("./pages/scheduler/Scheduler"));
const Home = lazy(() => import("./pages/home/Home"));
const Requests = lazy(() => import("./pages/requests/Requests"));
const Course = lazy(() => import("./pages/course/Course"));
const Students = lazy(() => import("./pages/students/Students"));
const Support = lazy(() => import("./pages/support/Support"));
const Recovery = lazy(() => import("./pages/recovery/Recovery"));
const Counseling = lazy(() => import("./pages/counseling/Counseling"));
const Eap = lazy(() => import("./pages/eap/Eap"));
const Transitions = lazy(() => import("./pages/transitions/Transitions"));
const Records = lazy(() => import("./pages/records/Records"));
const Attendance = lazy(() => import("./pages/attendance/Attendance"));
const Catalog = lazy(() => import("./pages/catalog/Catalog"));
const Workload = lazy(() => import("./pages/workload/Workload"));
const Rollover = lazy(() => import("./pages/rollover/Rollover"));
const CourseSetup = lazy(() => import("./pages/coursesetup/CourseSetup"));
const Evals = lazy(() => import("./pages/evals/Evals"));
const Planner = lazy(() => import("./pages/planner/Planner"));
const Me = lazy(() => import("./pages/me/Me"));
const CanvasTools = lazy(() => import("./pages/canvas/CanvasTools"));
const Blackbaud = lazy(() => import("./pages/blackbaud/Blackbaud"));
const Settings = lazy(() => import("./pages/settings/Settings"));
const Usage = lazy(() => import("./pages/usage/Usage"));
const Curriculum = lazy(() => import("./pages/curriculum/Curriculum"));
const Meetings = lazy(() => import("./pages/meetings/Meetings"));
const Accommodations = lazy(() => import("./pages/accommodations/Accommodations"));
const Runbook = lazy(() => import("./pages/runbook/Runbook"));
const Handover = lazy(() => import("./pages/handover/Handover"));
const Expected = lazy(() => import("./pages/expected/Expected"));
const Accounts = lazy(() => import("./pages/accounts/Accounts"));
const Lifecycle = lazy(() => import("./pages/lifecycle/Lifecycle"));
const Admits = lazy(() => import("./pages/admits/Admits"));
const Advisory = lazy(() => import("./pages/advisory/Advisory"));
const Retention = lazy(() => import("./pages/retention/Retention"));
const AdminTools = lazy(() => import("./pages/admintools/AdminTools"));
const Summer = lazy(() => import("./pages/summer/Summer"));
const Signatures = lazy(() => import("./pages/signatures/Signatures"));
const ClassCalendars = lazy(() => import("./pages/calendars/ClassCalendars"));
const SignIn = lazy(() => import("./pages/signin/SignIn"));
const History = lazy(() => import("./pages/history/History"));
const Patterns = lazy(() => import("./pages/patterns/Patterns"));

const wrap = (node: ReactNode) => <Suspense fallback={<Loading />}>{node}</Suspense>;

export const routes: RouteObject[] = [
  { path: "scheduler/*", element: wrap(<Scheduler />) },
  { path: "home", element: wrap(<Home />) },
  { path: "requests/*", element: wrap(<Requests />) },
  { path: "courses/:id/:tab?", element: wrap(<Course />) },
  { path: "students/:id?", element: wrap(<Students />) },
  { path: "support/*", element: wrap(<Support />) },
  { path: "recovery/:tab?/:id?", element: wrap(<Recovery />) },
  { path: "counseling/:a?/:b?/:c?", element: wrap(<Counseling />) },
  { path: "eap/:tab?/:id?", element: wrap(<Eap />) },
  { path: "transitions/:tab?/:id?", element: wrap(<Transitions />) },
  { path: "records/:tab?", element: wrap(<Records />) },
  { path: "attendance/:tab?", element: wrap(<Attendance />) },
  { path: "catalog", element: wrap(<Catalog />) },
  { path: "calendar", element: wrap(<Workload />) },
  { path: "rollover/:tab?", element: wrap(<Rollover />) },
  { path: "course-setup/:tab?", element: wrap(<CourseSetup />) },
  { path: "evals/:a?/:b?", element: wrap(<Evals />) },
  { path: "planner/:tab?/:id?", element: wrap(<Planner />) },
  { path: "curriculum/:view?/*", element: wrap(<Curriculum />) },
  { path: "me", element: wrap(<Me />) },
  { path: "usage", element: wrap(<Usage />) },
  { path: "canvas/:tab?", element: wrap(<CanvasTools />) },
  { path: "blackbaud/:tab?", element: wrap(<Blackbaud />) },
  { path: "settings/:area?/:anchor?", element: wrap(<Settings />) },
  { path: "meetings", element: wrap(<Meetings />) },
  { path: "accommodations", element: wrap(<Accommodations />) },
  { path: "runbook", element: wrap(<Runbook />) },
  { path: "handover", element: wrap(<Handover />) },
  { path: "expected", element: wrap(<Expected />) },
  { path: "accounts", element: wrap(<Accounts />) },
  { path: "lifecycle", element: wrap(<Lifecycle />) },
  { path: "admits", element: wrap(<Admits />) },
  { path: "advisory", element: wrap(<Advisory />) },
  { path: "retention", element: wrap(<Retention />) },
  { path: "admin-tools", element: wrap(<AdminTools />) },
  { path: "summer", element: wrap(<Summer />) },
  { path: "signatures", element: wrap(<Signatures />) },
  { path: "class-calendars", element: wrap(<ClassCalendars />) },
  { path: "signin", element: wrap(<SignIn />) },
  { path: "history", element: wrap(<History />) },
  { path: "patterns/:tab?", element: wrap(<Patterns />) },
  // A page without a new look yet: the server draws it (a full load).
  { path: "*", element: <Reload /> },
];

const first = typeof location !== "undefined" ? location.pathname : "";
function Reload() {
  // The page the server drew isn't one this knows: say so rather than loop.
  if (location.pathname === first) return <p className="u-notice error">This page doesn't have a new look yet. <a href={location.pathname + "?look=classic"}>Open the classic page</a>.</p>;
  location.reload();
  return <Loading />;
}

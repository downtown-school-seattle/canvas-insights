// What the server put in the page (insights/spa.py boot()): who's signed in,
// the menu bar's links and the look. Read once.

export type NavLink = { key: string; group: string; href: string; text: string; spa: boolean };

export type Boot = {
  page: string;
  title: string;
  school: string;
  csrf: string;
  user: { id: string; name: string; initials: string; student: boolean; staff: boolean; admin: boolean };
  nav: {
    links: NavLink[];
    groups: Record<string, string>;
    unread: number;
    students: boolean;
    settings: boolean;
    requests: boolean;
    share: { canvas: string; launch: string } | null;
    /** Docket's address, for anyone who can use it, whether or not it's in Insights' menu. */
    docket?: string;
  };
  ui: { theme: string; text: string; density: string; start: string; look: string; surprises?: string };
  version?: string;
  /** Canvas's own address (https://school.instructure.com), for links to a course or gradebook there. */
  canvas_url?: string;
  brand: { logo: string; name: string };
  /** Pages with a new look, by key: their address. */
  pages: Record<string, string>;
  /** "bare": no menu bar (the course view, inside Canvas's own menu). */
  chrome?: string;
};

let cached: Boot | null = null;

export function boot(): Boot {
  if (cached) return cached;
  const node = document.getElementById("boot");
  try {
    cached = JSON.parse(node?.textContent || "{}") as Boot;
  } catch {
    cached = null;
  }
  if (!cached || !cached.nav) {
    cached = {
      page: "", title: "Insights", school: "", csrf: "",
      user: { id: "", name: "", initials: "?", student: false, staff: false, admin: false },
      nav: { links: [], groups: {}, unread: 0, students: false, settings: false, requests: false, share: null },
      ui: { theme: "light", text: "normal", density: "comfortable", start: "/home", look: "school" },
      brand: { logo: "", name: "" }, pages: {},
    };
  }
  return cached;
}

/** Test hook: replace what the page "sent". */
export function setBoot(b: Boot) {
  cached = b;
}

/** What the school calls Insights (Settings → Getting started and admins), for titles and the wordmark. */
export function appName(): string {
  return boot().brand?.name || "Insights";
}

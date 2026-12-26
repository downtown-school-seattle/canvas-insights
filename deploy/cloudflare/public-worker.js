// Insights' public address: a Cloudflare Worker at a school address (insights.school.org) that passes on
// only the pages meant to be opened outside Canvas, and nothing else. docs/PUBLIC-ADDRESS.md has the steps.
//
//   /catalog/p/<link>   the course catalog for families (its own secret link)
//   /feed/<link>.ics    calendar links people put in Google Calendar
//   /school/...         the logo and colours those pages and emails use
//   /static/...         the catalog page's styles and print script
//   /health             for Insights' setup check
//
// Everything else (Insights' own pages, its API, sign-in) answers 404 here: those open from Canvas only.
// Cookies are neither sent nor kept, so nobody can be signed in through this address.
//
// One setting, a variable on the Worker: INSIGHTS_ORIGIN, Insights' own address
// (https://canvas-insights-123.us-west1.run.app).

const OPEN = [/^\/catalog\/p\/[A-Za-z0-9_-]+$/, /^\/feed\/[A-Za-z0-9_-]+\.ics$/, /^\/school\/[\w./-]+$/,
  /^\/static\/[\w./-]+$/, /^\/health$/, /^\/favicon\.ico$/];

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method !== "GET" && request.method !== "HEAD") {
      return new Response("Only reading is allowed here.", { status: 405, headers: { Allow: "GET, HEAD" } });
    }
    if (!OPEN.some((rule) => rule.test(url.pathname)) || url.pathname.includes("..")) {
      return new Response("This address only serves Insights' public pages. Open Insights from Canvas.",
        { status: 404, headers: { "Content-Type": "text/plain; charset=utf-8" } });
    }
    if (!env.INSIGHTS_ORIGIN) return new Response("INSIGHTS_ORIGIN isn't set on this Worker.", { status: 500 });
    const target = new URL(url.pathname + url.search, env.INSIGHTS_ORIGIN);
    const headers = new Headers();
    for (const name of ["accept", "accept-language", "user-agent", "if-none-match", "if-modified-since"]) {
      const value = request.headers.get(name);
      if (value) headers.set(name, value);
    }
    const answer = await fetch(target, { method: request.method, headers, redirect: "manual" });
    const out = new Response(answer.body, answer);
    out.headers.delete("set-cookie");
    return out;
  },
};

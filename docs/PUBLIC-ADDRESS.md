# A public address for links opened outside Canvas

Insights opens from Canvas. A few of its links are opened outside Canvas, by
people who aren't signed in to it:

- the course catalog's link for families (**Catalog → Share a link**)
- the calendar links people add to Google Calendar
- the school's logo in Insights' emails

Those links use Insights' own Cloud Run address, which looks like
`https://canvas-insights-1234.us-west1.run.app`. They work, but the address
isn't the school's. This optional step gives them a school address instead,
such as `https://insights.yourschool.org`. Nothing in Canvas changes, and
links already handed out keep working.

## How it works

A small Cloudflare Worker answers at the school address. It passes on only
those public pages, the catalog's styles and the logo, and `/health` for the
setup check. Everything else, including sign-in and Insights' own pages,
answers "Open Insights from Canvas" with a 404. It passes on reading only (no
forms) and no cookies, so nobody can be signed in to Insights through it.
The code is short and commented: `deploy/cloudflare/public-worker.js`.

Why not Cloud Run's own custom domains? Google lists them as a preview
feature that isn't meant for live use yet, and they'd put the whole app at
the new address. A Google load balancer works too, but it has a monthly charge of its own.

## Steps

You need the school's domain on Cloudflare (its DNS there). The Worker fits in
Cloudflare's free plan.

1. In Cloudflare, open **Workers & Pages → Create → Worker**. Name it
   `insights-public`, then **Deploy**.
2. **Edit code**: replace what's there with `deploy/cloudflare/public-worker.js`,
   then **Deploy**.
3. In the Worker's **Settings → Variables and Secrets**, add
   `INSIGHTS_ORIGIN` with Insights' own address (`TOOL_BASE_URL` in
   `deploy/env.yaml`).
4. In its **Settings → Domains & Routes → Add → Custom domain**, give the
   school address, like `insights.yourschool.org`. Cloudflare makes the DNS
   record and the certificate. It can take a few minutes.
5. In Cloud Shell, in your copy of Insights:

   ```
   git pull
   python3 scripts/setup.py public
   ```

   Give the address when it asks. It sets `PUBLIC_BASE_URL` on the app and
   its nightly jobs, and saves it in `deploy/env.yaml`.
6. In Insights, open **Settings → Getting started and admins** and run the
   setup check. **Public address** should say the catalog and calendar links
   use the new address. It also warns if the address passes on pages that
   should only open from Canvas.

If you use Cloudflare's command-line tool instead, edit the two addresses in
`deploy/cloudflare/wrangler.toml` and run `npx wrangler deploy` in that
folder, then carry on from step 5.

## Taking it away

Run `python3 scripts/setup.py public` and leave the address blank. Links made
while the public address was in use keep working only while the Worker does,
so leave the Worker in place for a while, or hand out new links.

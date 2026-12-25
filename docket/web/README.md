# Docket's screens

React and TypeScript, styled with Tailwind and shadcn/ui components copied
into `src/components/ui/`. The server (`docket/`) keeps every rule about who
can see and change what; this only shows things and sends changes to the API
in `docket/api.py`.

```sh
npm ci --ignore-scripts    # once, and when package-lock.json changes
npm run build              # into insights/static/docket (npm run watch rebuilds on save)
npm run check              # types
cd ../.. && python3 scripts/demo.py   # then open http://localhost:8000/demo/docket
```

- `src/App.tsx` the frame and which screen each address shows; `src/pages/` screens;
  `src/features/` list, board, calendar, timeline and dashboard; `src/components/` shared pieces.
- `src/router.tsx` and `src/api.ts` are the only files that know Docket lives at `/docket`.
- `src/google.ts` connects Google in a tab of its own, because it won't open inside Canvas.

`docket/tests/test_web.py` checks the rules that keep it inside Insights' security headers: no
inline styles or scripts, no `<style>` tags added at run time (so the native `<dialog>`, and menus
with `modal={false}`), no outside addresses, nothing about people kept in the browser, and only
the packages listed there.

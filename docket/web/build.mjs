// Builds the app into ../../insights/static/docket: the starting script (plus pieces in chunks/ that
// load when a screen first needs them, such as the editor), one stylesheet and the font
// files, their names carrying a fingerprint of their contents (so browsers never use a
// stale copy), and manifest.json saying which is which, for the server's page to load.
// Tailwind turns src/styles/tailwind.css into plain CSS first; esbuild then bundles the
// code, the CSS and the font into files. Nothing inline comes out, so the app's strict
// security headers hold.
import * as esbuild from "esbuild";
import { spawn, spawnSync } from "node:child_process";
import { mkdirSync, rmSync, writeFileSync } from "node:fs";
import { basename, dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const out = join(here, "..", "..", "insights", "static", "docket");
const tmp = join(here, ".build");
const watch = process.argv.includes("--watch");
const tailwind = join(here, "node_modules", ".bin", "tailwindcss");
const twArgs = ["-i", join(here, "src", "styles", "tailwind.css"), "-o", join(tmp, "tailwind.css")];

function writeManifest(result) {
  // The starting script is the one built from main.tsx; the lazily loaded screens are entries too.
  const [file, start] = Object.entries(result.metafile.outputs).find(([f, o]) => f.endsWith(".js") && o.entryPoint?.endsWith("src/main.tsx"));
  const js = basename(file);
  const css = basename(start.cssBundle || "");
  writeFileSync(join(out, "manifest.json"), JSON.stringify({ js, css }, null, 2) + "\n");
  console.log("built", js, css);
}

rmSync(out, { recursive: true, force: true });
mkdirSync(out, { recursive: true });
mkdirSync(tmp, { recursive: true });

// Tailwind first, so the CSS exists before esbuild looks for it.
const first = spawnSync(tailwind, [...twArgs, ...(watch ? [] : ["--minify"])], { stdio: ["ignore", "ignore", "inherit"] });
if (first.status !== 0) process.exit(first.status || 1);

const options = {
  entryPoints: [join(here, "src", "main.tsx")],
  bundle: true,
  outdir: out,
  entryNames: "app-[hash]",
  splitting: true,  // lazy screens and the editor come as separate files, loaded when first used
  chunkNames: "chunks/[name]-[hash]",
  assetNames: "fonts/[name]-[hash]",
  loader: { ".woff2": "file", ".woff": "file" },
  format: "esm",
  target: ["es2020", "safari15"],
  minify: !watch,
  sourcemap: false,
  legalComments: "none",
  jsx: "automatic",
  define: { "process.env.NODE_ENV": JSON.stringify(watch ? "development" : "production") },
  metafile: true,
  logLevel: "warning",
  plugins: [{ name: "manifest", setup(b) { b.onEnd((r) => { if (!r.errors.length) writeManifest(r); }); } }],
};

if (watch) {
  spawn(tailwind, [...twArgs, "--watch"], { stdio: "inherit" });
  const ctx = await esbuild.context(options);
  await ctx.watch();
  console.log("watching for changes...");
} else {
  await esbuild.build(options);
}

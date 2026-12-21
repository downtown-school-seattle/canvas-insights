import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// Built into insights/static/app/, served by Flask with the rest of static/.
// The manifest tells the page template which hashed files to load.
export default defineConfig({
  plugins: [react()],
  base: "/static/app/",
  build: {
    outDir: "../insights/static/app",
    emptyOutDir: true,
    manifest: true,
    sourcemap: false,
    target: "es2022",
    // One modulepreload polyfill would be an inline script; CSP forbids those.
    modulePreload: { polyfill: false },
    rollupOptions: { input: "src/main.tsx" },
  },
});

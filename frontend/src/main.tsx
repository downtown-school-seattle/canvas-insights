// The new look's front door: reads what the server put in the page, then
// draws the page it asked for inside the shared shell.

import { QueryClientProvider } from "@tanstack/react-query";
import { setNonce } from "get-nonce";
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { createBrowserRouter, Outlet, RouterProvider, ScrollRestoration } from "react-router";
import { queryClient } from "./lib/api";
import { boot } from "./lib/boot";
import { routes } from "./routes";
import { Shell } from "./shell/Shell";
import { ConfirmProvider, TipProvider } from "./ui/overlay";
import { Toaster } from "./ui/toast";
import "./ui/ui.css";
import "./ui/design.css";

// Dialogs add one small style sheet while open; the page's policy allows it
// by this value (spa.py nonce()).
const nonce = document.querySelector<HTMLMetaElement>('meta[name="csp-nonce"]')?.content;
if (nonce) setNonce(nonce);

function Root() {
  return (
    <ConfirmProvider>
      <Shell><Outlet /></Shell>
      <Toaster />
      <ScrollRestoration getKey={(loc) => loc.pathname} />
    </ConfirmProvider>
  );
}

boot();
const router = createBrowserRouter([{ path: "/", element: <Root />, children: routes }]);

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <TipProvider delayDuration={350}>
        <RouterProvider router={router} />
      </TipProvider>
    </QueryClientProvider>
  </StrictMode>,
);

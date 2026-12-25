// Connecting Google happens in a tab of its own: Google's sign-in won't open inside Canvas.
import { post } from "./api";
import { refresh } from "./data";
import { attempt } from "./components/toast";

export function connectGoogle() {
  // Opened now, while it's still the person's click (browsers block it after a wait), then sent on.
  const tab = window.open("", "_blank");
  if (tab) tab.opener = null;
  void attempt(async () => {
    try {
      const { url } = await post<{ url: string }>("/me/google/connect");
      if (!tab) throw new Error("Your browser blocked the new tab. Allow pop-ups for Canvas and try again.");
      tab.location.replace(url);
    } catch (e) {
      tab?.close();
      throw e;
    }
  });
  window.addEventListener("focus", () => refresh("/me"), { once: true });
}

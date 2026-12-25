// Light, dark or the device's. It's the same choice as on Insights' Your settings, so changing it
// here changes it everywhere. The server puts it on the page; this keeps up when it changes.
import { useEffect } from "react";

export function useTheme(choice: "system" | "light" | "dark" | undefined) {
  useEffect(() => {
    if (choice) document.documentElement.dataset.theme = choice;
  }, [choice]);
}

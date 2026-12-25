import { useEffect, useState } from "react";
import { bridge } from "./bridge";

export type Theme = "system" | "light" | "dark";

const dark = () => window.matchMedia?.("(prefers-color-scheme: dark)");

function apply(theme: Theme) {
  const resolved = theme === "system" ? (dark()?.matches ? "dark" : "light") : theme;
  document.documentElement.dataset.theme = resolved;
}

/** Reads the saved theme before the first paint. */
export async function startTheme(): Promise<void> {
  const saved = (await bridge.getSetting("theme").catch(() => null)) as Theme | null;
  apply(saved ?? "system");
  dark()?.addEventListener("change", async () => {
    if (((await bridge.getSetting("theme")) ?? "system") === "system") apply("system");
  });
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState<Theme>("system");
  useEffect(() => {
    void bridge.getSetting("theme").then((saved) => saved && setTheme(saved as Theme));
  }, []);
  return [
    theme,
    (next) => {
      setTheme(next);
      apply(next);
      void bridge.setSetting("theme", next);
    },
  ];
}

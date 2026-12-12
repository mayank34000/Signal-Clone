"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type ThemePreference = "system" | "light" | "dark";

type AppearanceContextValue = {
  theme: ThemePreference;
  setTheme: (theme: ThemePreference) => void;
};

const STORAGE_KEY = "signal-clone-theme";
const AppearanceContext = createContext<AppearanceContextValue | null>(null);

function applyTheme(theme: ThemePreference) {
  const prefersDark = window.matchMedia("(prefers-color-scheme: dark)").matches;
  const effective = theme === "system" ? (prefersDark ? "dark" : "light") : theme;
  document.documentElement.dataset.theme = effective;
  document.documentElement.style.colorScheme = effective;
}

export function AppearanceProvider({ children }: { children: ReactNode }) {
  const [theme, setThemeState] = useState<ThemePreference>("system");

  useEffect(() => {
    let stored: ThemePreference = "system";
    try {
      const value = localStorage.getItem(STORAGE_KEY);
      if (value === "light" || value === "dark" || value === "system") stored = value;
    } catch { /* The system preference remains a usable fallback. */ }
    queueMicrotask(() => setThemeState(stored));
    applyTheme(stored);

    const media = window.matchMedia("(prefers-color-scheme: dark)");
    const updateSystemTheme = () => { if (stored === "system") applyTheme("system"); };
    media.addEventListener("change", updateSystemTheme);
    const updateFromOtherTab = (event: StorageEvent) => {
      if (event.key !== STORAGE_KEY) return;
      const value = event.newValue;
      if (value === "light" || value === "dark" || value === "system") {
        stored = value;
        setThemeState(value);
        applyTheme(value);
      }
    };
    window.addEventListener("storage", updateFromOtherTab);
    return () => {
      media.removeEventListener("change", updateSystemTheme);
      window.removeEventListener("storage", updateFromOtherTab);
    };
  }, []);

  const setTheme = useCallback((value: ThemePreference) => {
    setThemeState(value);
    applyTheme(value);
    try { localStorage.setItem(STORAGE_KEY, value); } catch { /* Theme still applies for this session. */ }
  }, []);

  const value = useMemo(() => ({ theme, setTheme }), [theme, setTheme]);
  return <AppearanceContext.Provider value={value}>{children}</AppearanceContext.Provider>;
}

export function useAppearance() {
  const context = useContext(AppearanceContext);
  if (!context) throw new Error("useAppearance must be used inside AppearanceProvider");
  return context;
}

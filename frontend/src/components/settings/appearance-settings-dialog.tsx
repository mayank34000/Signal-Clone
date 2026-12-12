"use client";

import { useAppearance, type ThemePreference } from "@/components/settings/appearance-provider";

const choices: { value: ThemePreference; label: string; note: string }[] = [
  { value: "system", label: "System", note: "Follow your device setting" },
  { value: "light", label: "Light", note: "A bright, low contrast canvas" },
  { value: "dark", label: "Dark", note: "A comfortable darker canvas" },
];

export function AppearanceSettingsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/55 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section role="dialog" aria-modal="true" aria-labelledby="appearance-title" className="w-full max-w-md rounded-2xl border border-[#34424c] bg-[#151d24] p-5 text-[#e7edf2] shadow-2xl">
        <header className="mb-5 flex items-center justify-between">
          <div>
            <h2 id="appearance-title" className="text-base font-semibold">Appearance</h2>
            <p className="mt-1 text-xs text-[#98a6b0]">Choose how Signal Clone looks on this device.</p>
          </div>
          <button type="button" aria-label="Close appearance settings" onClick={onClose} className="rounded-lg px-2 py-1 text-[#9caab4] hover:bg-[#263543]">✕</button>
        </header>
        <AppearanceSettingsContent />
        <p className="mt-4 text-[11px] text-[#84939e]">Your appearance preference is stored locally in this browser.</p>
      </section>
    </div>
  );
}

export function AppearanceSettingsContent() {
  const { theme, setTheme } = useAppearance();

  return (
    <fieldset className="space-y-2">
      <legend className="mb-2 text-xs font-semibold uppercase tracking-wide text-[#8e9da8]">Theme</legend>
      {choices.map((choice) => (
        <label key={choice.value} className={`flex cursor-pointer items-center gap-3 rounded-xl border p-3 ${theme === choice.value ? "border-[#5688ef] bg-[#263543]" : "border-[#34424c] hover:bg-[#202b34]"}`}>
          <input type="radio" name="theme" value={choice.value} checked={theme === choice.value} onChange={() => setTheme(choice.value)} className="accent-[#3a76f0]" />
          <span className="min-w-0 flex-1"><span className="block text-sm font-medium">{choice.label}</span><span className="mt-0.5 block text-xs text-[#98a6b0]">{choice.note}</span></span>
        </label>
      ))}
    </fieldset>
  );
}

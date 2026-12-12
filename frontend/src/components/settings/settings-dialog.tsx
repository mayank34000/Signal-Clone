"use client";

import { useState } from "react";

import { AppearanceSettingsContent } from "@/components/settings/appearance-settings-dialog";
import { ComingSoonBadge, FeatureIcon, SettingsSectionCard, type FeatureIconName, useAccessibleDialogFocus } from "@/components/settings/feature-placeholders";

type SettingsSection = "appearance" | "devices" | "security";

const sections: { id: SettingsSection; label: string; icon: FeatureIconName }[] = [
  { id: "appearance", label: "Appearance", icon: "appearance" },
  { id: "devices", label: "Linked Devices", icon: "devices" },
  { id: "security", label: "Privacy & security", icon: "shield" },
];

export function SettingsDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [section, setSection] = useState<SettingsSection>("appearance");
  const dialogRef = useAccessibleDialogFocus(open, onClose);

  if (!open) return null;
  const current = sections.find((item) => item.id === section) ?? sections[0];

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-black/60 p-3 sm:p-5" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="settings-dialog-title" className="flex max-h-[min(760px,92dvh)] w-full max-w-3xl flex-col overflow-hidden rounded-3xl border border-[#34424c] bg-[#151d24] text-[#e7edf2] shadow-2xl">
        <header className="flex shrink-0 items-center justify-between border-b border-[#293640] px-5 py-4 sm:px-6">
          <div>
            <h2 id="settings-dialog-title" className="text-base font-semibold">Settings</h2>
            <p className="mt-1 text-xs text-[#98a6b0]">Personalize this device and review privacy details.</p>
          </div>
          <button type="button" aria-label="Close settings" onClick={onClose} className="rounded-lg px-2 py-1 text-[#9caab4] hover:bg-[#263543] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]">×</button>
        </header>

        <div className="grid min-h-0 flex-1 md:grid-cols-[210px_minmax(0,1fr)]">
          <nav aria-label="Settings sections" className="flex shrink-0 gap-1 overflow-x-auto border-b border-[#293640] p-2 md:flex-col md:overflow-y-auto md:border-b-0 md:border-r md:p-3">
            {sections.map((item) => (
              <button key={item.id} type="button" aria-current={section === item.id ? "page" : undefined} onClick={() => setSection(item.id)} className={`flex shrink-0 items-center gap-2 rounded-xl px-3 py-2.5 text-left text-xs font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed] md:w-full ${section === item.id ? "bg-[#263543] text-white" : "text-[#aab7c0] hover:bg-[#202b34] hover:text-white"}`}>
                <FeatureIcon name={item.icon} className="size-4 shrink-0" />
                <span>{item.label}</span>
              </button>
            ))}
          </nav>

          <div className="min-h-0 overflow-y-auto p-4 sm:p-6">
            <div className="mb-4 flex items-center gap-3">
              <div className="flex size-10 items-center justify-center rounded-xl bg-[#243443] text-[#b9d3e9]"><FeatureIcon name={current.icon} /></div>
              <div>
                <h3 className="text-sm font-semibold">{current.label}</h3>
                <p className="mt-0.5 text-xs text-[#91a0ab]">Settings for your Signal Clone experience.</p>
              </div>
            </div>

            {section === "appearance" ? (
              <div className="space-y-3">
                <section className="rounded-2xl border border-[#2e3c46] bg-[#18222a] p-4 sm:p-5">
                  <h4 className="mb-4 text-xs font-semibold uppercase tracking-wide text-[#8e9da8]">Theme</h4>
                  <AppearanceSettingsContent />
                  <p className="mt-4 text-[11px] text-[#84939e]">Your appearance preference is stored locally in this browser.</p>
                </section>
              </div>
            ) : section === "devices" ? (
              <SettingsSectionCard icon="devices" title="Linked Devices" description="Linking and managing your devices will be available soon.">
                <p className="text-xs leading-5 text-[#91a0ab]">Device pairing and session management are not available yet.</p>
              </SettingsSectionCard>
            ) : (
              <div className="space-y-3">
                <SettingsSectionCard icon="shield" title="End-to-end encryption" description="Actual end-to-end encryption is not implemented yet.">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-full border border-[#76623b] bg-[#342d20] px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.12em] text-[#e2c98e]">Simulated only</span>
                    <p className="text-xs leading-5 text-[#aab7c0]">Messages in this app are not protected by the Signal Protocol or real end-to-end encryption.</p>
                  </div>
                </SettingsSectionCard>
                <section className="rounded-2xl border border-[#2e3c46] bg-[#18222a] p-4 sm:p-5">
                  <div className="flex flex-wrap items-center gap-2"><h4 className="text-sm font-semibold">Security improvements</h4><ComingSoonBadge /></div>
                  <p className="mt-2 text-xs leading-5 text-[#98a6b0]">Cryptographic security features are not active in this clone. This notice is informational and does not perform encryption.</p>
                </section>
              </div>
            )}
          </div>
        </div>
      </section>
    </div>
  );
}

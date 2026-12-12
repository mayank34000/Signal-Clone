"use client";

import { useEffect, useRef, type ReactNode } from "react";

export type PlaceholderFeature = "voice-call" | "video-call" | "stories";
export type FeatureIconName = "voice" | "video" | "stories" | "devices" | "shield" | "appearance";

const placeholderCopy: Record<PlaceholderFeature, { title: string; description: string; icon: FeatureIconName }> = {
  "voice-call": {
    title: "Voice call",
    description: "Voice and video calling are coming soon.",
    icon: "voice",
  },
  "video-call": {
    title: "Video call",
    description: "Voice and video calling are coming soon.",
    icon: "video",
  },
  stories: {
    title: "Stories",
    description: "A simple way to share moments with your contacts is coming soon.",
    icon: "stories",
  },
};

export function FeatureIcon({ name, className = "size-5" }: { name: FeatureIconName; className?: string }) {
  const common = {
    className,
    viewBox: "0 0 24 24",
    fill: "none",
    stroke: "currentColor",
    strokeWidth: 1.7,
    strokeLinecap: "round" as const,
    strokeLinejoin: "round" as const,
    "aria-hidden": true as const,
  };

  switch (name) {
    case "voice":
      return <svg {...common}><path d="M12 2.8a2.7 2.7 0 0 0-2.7 2.7v6.1a2.7 2.7 0 0 0 5.4 0V5.5A2.7 2.7 0 0 0 12 2.8Z" /><path d="M6.8 10.8v.9a5.2 5.2 0 0 0 10.4 0v-.9M12 17v4m-3 0h6" /></svg>;
    case "video":
      return <svg {...common}><rect x="3" y="5" width="13" height="14" rx="2.5" /><path d="m16 10 5-3v10l-5-3" /></svg>;
    case "stories":
      return <svg {...common}><rect x="4" y="4" width="16" height="16" rx="5" /><path d="M8 15.5c1.1-2.2 2.5-3.3 4-3.3s2.9 1.1 4 3.3M9 9h.01M15 9h.01" /></svg>;
    case "devices":
      return <svg {...common}><rect x="3" y="4" width="13" height="15" rx="2" /><path d="M7 16h5M19 9h2v11h-7v-1" /></svg>;
    case "shield":
      return <svg {...common}><path d="M12 3 19 6v5.2c0 4.7-3 7.7-7 9.8-4-2.1-7-5.1-7-9.8V6l7-3Z" /><path d="m9 12 2 2 4-4" /></svg>;
    case "appearance":
      return <svg {...common}><path d="M12 3a9 9 0 1 0 0 18h1.2a2.3 2.3 0 0 0 1.6-3.9 1.4 1.4 0 0 1 1-2.4H18a3 3 0 0 0 3-3c0-4.8-4-8.7-9-8.7Z" /><path d="M7.5 10h.01M10 7.5h.01M14 7.5h.01M16.5 10h.01" /></svg>;
  }
}

export function ComingSoonBadge() {
  return <span className="inline-flex shrink-0 items-center rounded-full border border-[#49617a] bg-[#233446] px-2 py-0.5 text-[9px] font-semibold uppercase tracking-[0.12em] text-[#b6c9dc]">Coming Soon</span>;
}

export function useAccessibleDialogFocus(open: boolean, onClose: () => void) {
  const dialogRef = useRef<HTMLElement | null>(null);
  const openerRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    if (!open) return;

    const dialog = dialogRef.current;
    if (!dialog) return;

    if (!openerRef.current) {
      openerRef.current = document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    }

    const getFocusableElements = () => Array.from(
      dialog.querySelectorAll<HTMLElement>(
        'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
      ),
    ).filter((element) => !element.hasAttribute("hidden") && element.getAttribute("aria-hidden") !== "true");

    const focusableElements = getFocusableElements();
    (focusableElements[0] ?? dialog).focus();

    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        onCloseRef.current();
        return;
      }

      if (event.key !== "Tab") return;
      const currentFocusableElements = getFocusableElements();
      if (currentFocusableElements.length === 0) {
        event.preventDefault();
        dialog.focus();
        return;
      }

      const first = currentFocusableElements[0];
      const last = currentFocusableElements[currentFocusableElements.length - 1];
      const activeElement = document.activeElement;
      if (event.shiftKey && (activeElement === first || !dialog.contains(activeElement))) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && (activeElement === last || !dialog.contains(activeElement))) {
        event.preventDefault();
        first.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("keydown", handleKeyDown);
      if (openerRef.current?.isConnected) openerRef.current.focus();
      openerRef.current = null;
    };
  }, [open]);

  return dialogRef;
}

export function FeaturePlaceholderDialog({ feature, onClose }: { feature: PlaceholderFeature | null; onClose: () => void }) {
  const dialogRef = useAccessibleDialogFocus(feature !== null, onClose);
  if (!feature) return null;
  const copy = placeholderCopy[feature];

  return (
    <div className="fixed inset-0 z-[80] flex items-center justify-center bg-black/60 p-4" role="presentation" onMouseDown={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <section ref={dialogRef} tabIndex={-1} role="dialog" aria-modal="true" aria-labelledby="feature-dialog-title" className="w-full max-w-md rounded-3xl border border-[#34424c] bg-[#151d24] p-6 text-[#e7edf2] shadow-2xl sm:p-7">
        <div className="mb-5 flex items-start justify-between gap-4">
          <div className="flex size-12 items-center justify-center rounded-2xl border border-[#3a5369] bg-[#1d2c39] text-[#b9d3e9]"><FeatureIcon name={copy.icon} className="size-6" /></div>
          <button type="button" aria-label="Close" onClick={onClose} className="rounded-lg px-2 py-1 text-[#9caab4] hover:bg-[#263543] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#6b95ed]">×</button>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <h2 id="feature-dialog-title" className="text-lg font-semibold tracking-tight">{copy.title}</h2>
          <ComingSoonBadge />
        </div>
        <p className="mt-2 text-sm leading-6 text-[#aab7c0]">{copy.description}</p>
        <div className="mt-6 rounded-2xl border border-[#2e3c46] bg-[#18222a] p-4">
          <p className="text-xs leading-5 text-[#91a0ab]">This feature is not active yet. Your messages and account continue to work as usual.</p>
        </div>
        <button type="button" onClick={onClose} className="mt-6 w-full rounded-xl bg-[#3a76f0] px-4 py-2.5 text-sm font-semibold text-white transition hover:bg-[#4b83f3] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#9db9fa] focus-visible:ring-offset-2 focus-visible:ring-offset-[#151d24]">Got it</button>
      </section>
    </div>
  );
}

export function SettingsSectionCard({ icon, title, description, children }: { icon: FeatureIconName; title: string; description: string; children?: ReactNode }) {
  return (
    <section className="rounded-2xl border border-[#2e3c46] bg-[#18222a] p-4 sm:p-5">
      <div className="flex items-start gap-3">
        <div className="flex size-10 shrink-0 items-center justify-center rounded-xl bg-[#243443] text-[#b9d3e9]"><FeatureIcon name={icon} /></div>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2"><h3 className="text-sm font-semibold text-[#e7edf2]">{title}</h3><ComingSoonBadge /></div>
          <p className="mt-1 text-xs leading-5 text-[#98a6b0]">{description}</p>
        </div>
      </div>
      {children ? <div className="mt-4 border-t border-[#2b3943] pt-4">{children}</div> : null}
    </section>
  );
}

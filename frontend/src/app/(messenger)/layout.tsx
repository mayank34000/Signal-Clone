import type { ReactNode } from "react";

export default function MessengerLayout({ children }: { children: ReactNode }) {
  return <div className="min-h-dvh bg-[#10171d]">{children}</div>;
}

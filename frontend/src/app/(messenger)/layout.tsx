import type { ReactNode } from "react";

import { AuthRouteGuard } from "@/components/auth/auth-route-guard";

export default function MessengerLayout({ children }: { children: ReactNode }) {
  return (
    <AuthRouteGuard mode="authenticated">
      <div className="min-h-dvh bg-[#10171d]">{children}</div>
    </AuthRouteGuard>
  );
}

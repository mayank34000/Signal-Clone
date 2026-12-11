"use client";

import { useEffect, type ReactNode } from "react";
import { useRouter } from "next/navigation";

import { useAuth } from "@/components/auth/auth-provider";

type AuthRouteGuardProps = {
  children: ReactNode;
  mode: "authenticated" | "guest";
};

export function AuthRouteGuard({ children, mode }: AuthRouteGuardProps) {
  const router = useRouter();
  const { isAuthenticated, isLoading } = useAuth();
  const shouldRedirect =
    !isLoading &&
    (mode === "authenticated" ? !isAuthenticated : isAuthenticated);

  useEffect(() => {
    if (!shouldRedirect) return;
    router.replace(mode === "authenticated" ? "/login" : "/");
  }, [mode, router, shouldRedirect]);

  if (isLoading || shouldRedirect) {
    return (
      <div
        role="status"
        aria-label="Checking your session"
        className="flex min-h-dvh items-center justify-center bg-[#10171d]"
      >
        <span className="sr-only">Checking your session</span>
      </div>
    );
  }

  return children;
}

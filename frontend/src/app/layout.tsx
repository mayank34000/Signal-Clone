import type { Metadata } from "next";
import Script from "next/script";

import { AuthProvider } from "@/components/auth/auth-provider";
import { AppearanceProvider } from "@/components/settings/appearance-provider";
import "./globals.css";

export const metadata: Metadata = {
  title: "Signal Messenger",
  description: "A private and simple place to stay connected.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning>
      <Script id="signal-theme-init" strategy="beforeInteractive">
        {`(()=>{try{const p=localStorage.getItem("signal-clone-theme");const v=p==="light"||p==="dark"||p==="system"?p:"system";const d=v==="system"?matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light":v;document.documentElement.dataset.theme=d;document.documentElement.style.colorScheme=d}catch{document.documentElement.dataset.theme="dark"}})()`}
      </Script>
      <body>
        <AppearanceProvider><AuthProvider>{children}</AuthProvider></AppearanceProvider>
      </body>
    </html>
  );
}

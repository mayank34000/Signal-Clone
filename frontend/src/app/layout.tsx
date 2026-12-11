import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Signal Messenger",
  description: "A private and simple place to stay connected.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}

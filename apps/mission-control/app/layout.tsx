import type { Metadata } from "next";
import { headers } from "next/headers";
import type { ReactNode } from "react";
import { Inter, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import "./styles/panel-components.css";

import { DialogProvider } from "./components/dialog-provider";

const displayFont = Inter({
  subsets: ["latin"],
  variable: "--font-display",
  preload: false,
  display: "optional",
});
const monoFont = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  weight: ["400", "500", "700"],
  preload: false,
  display: "optional",
});

export const dynamic = "force-dynamic";

export const metadata: Metadata = {
  title: "Holy Grail Refinery — Mission Control",
  description: "Multi-agent AI software manufacturing system — mission intake, orchestration, and operator control.",
};

type RootLayoutProps = {
  children: ReactNode;
};

export default async function RootLayout({ children }: RootLayoutProps) {
  // Reading the per-request nonce header opts HTML responses into dynamic SSR
  // so Next.js stamps internal hydration scripts with the matching CSP nonce
  // emitted by proxy.ts (both web and Electron standalone deployments).
  const nonce = (await headers()).get("x-nonce") ?? undefined;

  return (
    <html lang="en" data-csp-nonce={nonce ? "active" : undefined}>
      <head />
      <body className={`${displayFont.variable} ${monoFont.variable}`}>
        <a className="skip-link" href="#main-content">
          Skip to main content
        </a>
        <DialogProvider>
          {children}
        </DialogProvider>
      </body>
    </html>
  );
}

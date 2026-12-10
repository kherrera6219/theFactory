"use client";

import { useEffect, useState } from "react";
import Link from "next/link";

import { getGatewayHealth } from "../lib/api-client";
import { electronGetAppVersion, isElectron } from "../lib/electron-bridge";

const DEFAULT_VERSION = process.env.NEXT_PUBLIC_APP_VERSION ?? "0.1.0";

export function ShellFooter() {
  const [appVersion, setAppVersion] = useState<string>(DEFAULT_VERSION);
  const [runtimeStatus, setRuntimeStatus] = useState<"checking" | "online" | "offline">("checking");

  useEffect(() => {
    let active = true;
    if (isElectron()) {
      void electronGetAppVersion().then((version) => {
        if (active && version) setAppVersion(version);
      });
    }
    void getGatewayHealth()
      .then((health) => {
        if (!active) return;
        setRuntimeStatus(health.ok ? "online" : "offline");
      })
      .catch(() => {
        if (active) setRuntimeStatus("offline");
      });
    return () => {
      active = false;
    };
  }, []);

  return (
    <footer className="shell-footer" aria-label="Mission Control footer">
      <div className="shell-footer-meta">
        <span>theFactory Mission Control v{appVersion}</span>
        <span className="shell-footer-dot" aria-hidden="true">·</span>
        <span className={`shell-footer-status ${runtimeStatus}`}>
          {runtimeStatus === "online"
            ? "Runtime connected"
            : runtimeStatus === "offline"
              ? "Runtime offline"
              : "Checking runtime…"}
        </span>
      </div>
      <nav className="shell-footer-links" aria-label="Footer navigation">
        <Link href="/settings">Settings</Link>
        <Link href="/missions/history">Mission History</Link>
        <Link href="/audit">Audit &amp; Compliance</Link>
      </nav>
    </footer>
  );
}

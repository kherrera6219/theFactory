import { defineConfig } from "vitest/config";
import path from "node:path";
import { fileURLToPath } from "node:url";

const rootDir = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  resolve: {
    alias: {
      "server-only": path.resolve(rootDir, "app/lib/test/server-only.ts"),
    },
  },
  test: {
    environment: "jsdom",
    include: ["app/**/*.test.{ts,tsx}", "electron/**/*.test.ts"],
    clearMocks: true,
    coverage: {
      provider: "v8",
      include: [
        "app/global-error.tsx",
        "app/components/error-recovery-card.tsx",
        "app/(shell)/missions/output/components/OutputHeader.tsx",
        "app/(shell)/missions/output/components/LivePreviewPane.tsx",
        "app/(shell)/missions/detail/panels/operational/MissionProgressPanel.tsx",
        "app/(shell)/chat/components/ChatSowSection.tsx",
        "app/lib/**/*.{ts,tsx}",
        "app/api/**/*.{ts,tsx}",
        "app/**/hooks/**/*.{ts,tsx}",
        "electron/{security,env-generator,factory-stack,tls-certs,tray,updater,preview-auth,window-lifecycle,ipc-handlers,backend-health,runtime-provider,runtime-external-docker,runtime-embedded-wsl2}.ts",
      ],
      exclude: [
        "**/*.test.{ts,tsx}",
        "app/lib/types.ts",
        "app/lib/types/**",
        "app/lib/test/**",
      ],
      thresholds: {
        lines: 80,
        statements: 80,
        functions: 80,
        branches: 80,
      },
      reporter: ["text", "json-summary"],
    },
  },
});

import { spawn, type ChildProcess } from "child_process";
import { randomBytes } from "crypto";
import fs from "fs";
import { createServer } from "net";
import path from "path";
import { app, safeStorage, session } from "electron";

import { resolveProtectedAdminKey } from "./security";
import { recordProcessIncident } from "./diagnostics";
import {
  embeddedServerEnv,
  parseEnvText,
  standaloneServerCandidates,
} from "./factory-stack";

export const DEFAULT_EMBEDDED_PORT = 47631;

export function userDataEnvPath(): string {
  return path.join(app.getPath("userData"), "backend.env");
}

function findFreePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const probe = createServer();
    probe.unref();
    probe.on("error", reject);
    probe.listen(0, "127.0.0.1", () => {
      const address = probe.address();
      if (address && typeof address === "object") {
        const { port } = address;
        probe.close(() => resolve(port));
      } else {
        probe.close(() => reject(new Error("Unable to determine a free port")));
      }
    });
  });
}

function canListenOn(port: number): Promise<boolean> {
  return new Promise((resolve) => {
    const probe = createServer();
    probe.unref();
    probe.once("error", () => resolve(false));
    probe.listen(port, "127.0.0.1", () => probe.close(() => resolve(true)));
  });
}

/**
 * A port that stays the same across launches. The page's origin includes the
 * port, so a fresh random port each launch wiped everything the UI keeps in
 * browser storage (chat history, tour dismissal, accepted deliveries). Reuse
 * the last port, then a fixed default, and only fall back to a random one --
 * remembering it -- when both are taken.
 */
export async function stableEmbeddedPort(): Promise<number> {
  const portFile = path.join(app.getPath("userData"), "embedded-port.json");
  let stored: number | null = null;
  try {
    const parsed = JSON.parse(fs.readFileSync(portFile, "utf-8")) as { port?: unknown };
    if (typeof parsed.port === "number" && parsed.port > 1024 && parsed.port < 65536) {
      stored = parsed.port;
    }
  } catch {
    // first launch or unreadable file: use the default
  }
  for (const candidate of [stored, DEFAULT_EMBEDDED_PORT]) {
    if (candidate !== null && (await canListenOn(candidate))) {
      if (candidate !== stored) fs.writeFileSync(portFile, JSON.stringify({ port: candidate }));
      return candidate;
    }
  }
  const port = await findFreePort();
  fs.writeFileSync(portFile, JSON.stringify({ port }));
  return port;
}

export function standaloneServerPath(): string {
  const candidates = standaloneServerCandidates(app.getAppPath(), process.cwd());
  return candidates.find((candidate) => fs.existsSync(candidate)) ?? candidates[0];
}

async function waitForServerReady(
  url: string,
  timeoutMs = 20_000,
  shouldStop?: () => boolean,
): Promise<boolean> {
  const start = Date.now();
  while (Date.now() - start < timeoutMs) {
    if (shouldStop?.()) {
      return false;
    }
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(3_000) });
      if (response.status < 500) {
        return true;
      }
    } catch {
      // Not accepting connections yet -- retry until the timeout.
    }
    if (shouldStop?.()) {
      return false;
    }
    await new Promise((resolve) => setTimeout(resolve, 300));
  }
  return false;
}

export function resolveDesktopAdminKey(logLine: (line: string) => void): string | undefined {
  const result = resolveProtectedAdminKey({
    userDataDir: app.getPath("userData"),
    envPath: userDataEnvPath(),
    cryptoBackend: safeStorage,
  });
  if (result.migrated) {
    logLine("migrated MISSION_CONTROL_ADMIN_KEY from backend.env into OS safeStorage");
  }
  return result.adminKey ?? undefined;
}

/** The installed stack's settings for the embedded server; {} when not configured. */
export function embeddedServerConfig(
  logLine: (line: string) => void,
  desktopToken?: string,
): Record<string, string> {
  const envPath = userDataEnvPath();
  if (!fs.existsSync(envPath)) return {};
  const vaultDir = path.join(app.getPath("userData"), "vault");
  fs.mkdirSync(vaultDir, { recursive: true });
  const env = embeddedServerEnv(
    parseEnvText(fs.readFileSync(envPath, "utf-8")),
    path.join(vaultDir, "vault.json"),
    desktopToken,
  );
  const adminKey = resolveDesktopAdminKey(logLine);
  if (adminKey) {
    env.MISSION_CONTROL_ADMIN_KEY = adminKey;
  }
  return env;
}

/**
 * Injects `X-Desktop-Auth` on top-level requests to the embedded server while
 * excluding `/api/local/preview/` and subframe requests so untrusted preview
 * iframes can never receive the desktop session token.
 */
export function installDesktopAuthHeaderInterceptor(
  url: string,
  desktopAuthToken: string,
): void {
  session.defaultSession.webRequest.onBeforeSendHeaders(
    { urls: [`${url}/*`] },
    (details, callback) => {
      let isPreviewRequest = false;
      try {
        const parsed = new URL(details.url);
        const normalizedPath = parsed.pathname.replace(/\/+/g, "/");
        isPreviewRequest =
          normalizedPath === "/api/local/preview" ||
          normalizedPath.startsWith("/api/local/preview/");
      } catch {
        isPreviewRequest = true;
      }
      if (isPreviewRequest || details.resourceType === "subFrame" || Boolean(details.frame?.parent)) {
        callback({ requestHeaders: details.requestHeaders });
        return;
      }
      callback({
        requestHeaders: {
          ...details.requestHeaders,
          "X-Desktop-Auth": desktopAuthToken,
        },
      });
    },
  );
}

export type EmbeddedServerController = {
  start(): Promise<string>;
  stop(): void;
};

/**
 * Manages the packaged `output: "standalone"` Next.js child process that serves
 * all `app/api/*` routes (vault, session, gateway proxy, repo import, etc.)
 * locally without requiring a system Node.js installation.
 */
export function createEmbeddedServerController(options: {
  logLine: (line: string) => void;
  isQuitting: () => boolean;
}): EmbeddedServerController {
  let embeddedServerProcess: ChildProcess | null = null;

  return {
    async start(): Promise<string> {
      const serverPath = standaloneServerPath();
      if (!fs.existsSync(serverPath)) {
        throw new Error(
          `Embedded Next.js server not found at ${serverPath}. Run "npm run electron:build" first.`,
        );
      }

      const port = await stableEmbeddedPort();
      const desktopAuthToken = randomBytes(32).toString("hex");
      const url = `http://localhost:${port}`;
      installDesktopAuthHeaderInterceptor(url, desktopAuthToken);

      embeddedServerProcess = spawn(process.execPath, [serverPath], {
        cwd: path.dirname(serverPath),
        env: {
          ...process.env,
          ...embeddedServerConfig(options.logLine, desktopAuthToken),
          MISSION_CONTROL_DESKTOP_TOKEN: desktopAuthToken,
          PORT: String(port),
          // "localhost", not "127.0.0.1" -- matches the setWindowOpenHandler /
          // will-navigate origin checks, which only trust http://localhost.
          HOSTNAME: "localhost",
          NODE_ENV: "production",
          // Runs the packaged Electron binary as a plain Node.js process -- no
          // separate Node.js installation required on the user's machine.
          ELECTRON_RUN_AS_NODE: "1",
        },
        stdio: ["ignore", "pipe", "pipe"],
        windowsHide: true,
      });
      embeddedServerProcess.stdout?.on("data", (chunk: Buffer) => {
        console.log(`[embedded-server] ${chunk.toString().trim()}`);
      });
      embeddedServerProcess.stderr?.on("data", (chunk: Buffer) => {
        console.error(`[embedded-server] ${chunk.toString().trim()}`);
      });
      let startupStopped = false;
      const spawnFailure = new Promise<Error>((resolve) => {
        embeddedServerProcess?.once("error", (error) => {
          startupStopped = true;
          console.error("Embedded Next.js server failed to start:", error);
          resolve(error);
        });
      });
      const exitFailure = new Promise<Error>((resolve) => {
        embeddedServerProcess?.once("exit", (code, signal) => {
          startupStopped = true;
          console.log(`Embedded Next.js server exited with code ${code}`);
          if (!options.isQuitting() && code !== 0) {
            options.logLine(`embedded server exited unexpectedly with code ${code ?? "null"}`);
            recordProcessIncident("embedded-server-exit", { exitCode: code });
          }
          embeddedServerProcess = null;
          const detail = signal ? `signal ${signal}` : `code ${code ?? "null"}`;
          resolve(new Error(`exited prematurely with ${detail}`));
        });
      });

      const outcome = await Promise.race([
        waitForServerReady(url, 20_000, () => startupStopped),
        spawnFailure,
        exitFailure,
      ]);
      startupStopped = true;
      if (outcome instanceof Error) {
        throw new Error(`Mission Control's built-in server could not start (${outcome.message}).`);
      }
      if (!outcome) {
        throw new Error("Embedded Next.js server did not become ready in time.");
      }
      return url;
    },

    stop(): void {
      if (embeddedServerProcess && !embeddedServerProcess.killed) {
        embeddedServerProcess.kill();
        embeddedServerProcess = null;
      }
    },
  };
}

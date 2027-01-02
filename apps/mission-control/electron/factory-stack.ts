/**
 * The installed factory's Docker stack, described without Electron.
 *
 * Everything the desktop app and the uninstaller need to agree on lives here:
 * the compose project name, which files and env to use, which images to pull,
 * and the exact argv for each lifecycle action. It imports nothing from
 * `electron`, so the uninstaller runs it under plain Node
 * (`ELECTRON_RUN_AS_NODE=1`, see maintenance.ts) and Vitest can test it.
 */

import fs from "fs";
import path from "path";

/**
 * Container runtime backend and database footprint profile.
 * Existing installations without runtime-config.json always stay on
 * external-docker + full (all 6 databases) and never switch silently.
 */
export type RuntimeBackendKind = "external-docker" | "embedded-wsl2";
export type StackTopologyProfile = "full" | "company-lite";

export const EMBEDDED_WSL_DISTRO_NAME = "theFactory-Engine";
export const EMBEDDED_WSL_ENGINE_USER = "factory-engine";
export const COMPANY_LITE_SLEEPING_SERVICES = ["milvus", "neo4j", "object-store"] as const;

export type PersistedRuntimeConfig = {
  runtimeKind: RuntimeBackendKind;
  topologyProfile: StackTopologyProfile;
  engineInstallId?: string;
  updatedAt?: string;
};

export function readPersistedRuntimeConfigFile(
  configPath: string,
  fileExists: (p: string) => boolean = fs.existsSync,
  readText: (p: string) => string = (p) => fs.readFileSync(p, "utf-8"),
): PersistedRuntimeConfig {
  if (!fileExists(configPath)) {
    return { runtimeKind: "external-docker", topologyProfile: "full" };
  }
  try {
    const raw = JSON.parse(readText(configPath)) as Record<string, unknown>;
    const runtimeKind: RuntimeBackendKind =
      raw.runtimeKind === "embedded-wsl2" ? "embedded-wsl2" : "external-docker";
    const topologyProfile: StackTopologyProfile =
      raw.topologyProfile === "company-lite" ? "company-lite" : "full";
    return {
      runtimeKind,
      topologyProfile,
      ...(typeof raw.engineInstallId === "string" && raw.engineInstallId.trim()
        ? { engineInstallId: raw.engineInstallId.trim() }
        : {}),
      ...(typeof raw.updatedAt === "string" ? { updatedAt: raw.updatedAt } : {}),
    };
  } catch {
    return { runtimeKind: "external-docker", topologyProfile: "full" };
  }
}

export function wslExePath(): string {
  const sysRoot = process.env.SystemRoot || "C:\\Windows";
  return path.win32.join(sysRoot, "System32", "wsl.exe");
}

export function wslDockerInvocation(
  dockerArgs: string[],
  distroName = EMBEDDED_WSL_DISTRO_NAME,
): { command: string; args: string[] } {
  return {
    command: wslExePath(),
    args: [
      "--distribution",
      distroName,
      "--user",
      EMBEDDED_WSL_ENGINE_USER,
      "--",
      "/usr/bin/docker",
      ...dockerArgs,
    ],
  };
}

/**
 * Compose project for the INSTALLED app. Deliberately not "deploy": compose
 * derives a default project name from the compose file's directory, which is
 * `deploy/` in both a developer checkout and the packaged resources. Sharing it
 * would let the installed app's uninstaller (`down -v`) delete a developer's
 * own stack and data.
 */
export const COMPOSE_PROJECT = "thefactory-app";

/** Registry the release workflow publishes to (see .github/workflows/release.yml). */
export const DEFAULT_IMAGE_REGISTRY = "ghcr.io/kherrera6219";

/**
 * Factory images published per release, and -- for the sandbox runners --
 * the local name runtime QC looks for. Runtime QC names its images
 * `thefactory/sandbox-*` (rqca_agent._VENDORED_TEST_RUNTIMES); the installer
 * pulls them from the registry and tags them under that name.
 */
export const SERVICE_IMAGES = [
  "orchestrator",
  "api-gateway",
  "protocol-bus-mcp",
  "dashboard",
  "pod-worker",
  "audit-worker",
  "mission-control",
] as const;

export const SANDBOX_IMAGES: ReadonlyArray<{ published: string; local: string }> = [
  { published: "sandbox-test-python", local: "thefactory/sandbox-test-python:1" },
  { published: "sandbox-test-java", local: "thefactory/sandbox-test-java:1" },
  { published: "sandbox-test-kotlin", local: "thefactory/sandbox-test-kotlin:1" },
  { published: "sandbox-test-scala", local: "thefactory/sandbox-test-scala:1" },
  { published: "sandbox-test-php", local: "thefactory/sandbox-test-php:1" },
  { published: "sandbox-test-r", local: "thefactory/sandbox-test-r:1" },
  { published: "sandbox-test-node", local: "thefactory/sandbox-test-node:1" },
  { published: "sandbox-csharp", local: "thefactory/sandbox-csharp:1" },
  { published: "sandbox-zig", local: "thefactory/sandbox-zig:1" },
  { published: "sandbox-mathematica", local: "thefactory/sandbox-mathematica:1" },
  { published: "sandbox-test-go", local: "thefactory/sandbox-test-go:1" },
  { published: "sandbox-browser", local: "thefactory/sandbox-browser:1" },
];

export type StackPaths = {
  /** Directory holding docker-compose.yaml and docker-compose.installer.yaml. */
  deployDir: string;
  /** The generated backend .env. */
  envPath: string;
};

/** Release tag the images were published under: "v" + the app version. */
export function imageTagForVersion(appVersion: string): string {
  const version = appVersion.trim().replace(/^v/i, "");
  if (!/^\d+\.\d+\.\d+([-.+][0-9A-Za-z.-]+)?$/.test(version)) {
    throw new Error(`Not a release version: ${appVersion}`);
  }
  return `v${version}`;
}

export function publishedImage(name: string, tag: string, registry = DEFAULT_IMAGE_REGISTRY): string {
  return `${registry.replace(/\/+$/, "")}/thefactory-${name}:${tag}`;
}

/** Every image a first run pulls, in the order the progress window shows. */
export function imagesToPull(tag: string, registry = DEFAULT_IMAGE_REGISTRY): string[] {
  return [
    ...SERVICE_IMAGES.map((name) => publishedImage(name, tag, registry)),
    ...SANDBOX_IMAGES.map((image) => publishedImage(image.published, tag, registry)),
  ];
}

/** `docker tag` pairs that give runtime QC its expected sandbox image names. */
export function sandboxRetags(
  tag: string,
  registry = DEFAULT_IMAGE_REGISTRY,
): Array<[string, string]> {
  return SANDBOX_IMAGES.map((image) => [publishedImage(image.published, tag, registry), image.local]);
}

/**
 * Local candidate tags to check before initiating a remote registry download.
 * If any of these are present in Docker Desktop, the runner can retag them
 * to the canonical published name and skip the multi-gigabyte pull.
 */
export function localImageCandidates(image: string, tag: string): string[] {
  const candidates: string[] = [];
  // 1. Sandbox image matching
  for (const s of SANDBOX_IMAGES) {
    if (image.includes(s.published)) {
      candidates.push(s.local);
      candidates.push(`thefactory/${s.published}:latest`);
      candidates.push(`thefactory/${s.published}:${tag}`);
      candidates.push(`${s.published}:latest`);
      candidates.push(`thefactory-${s.published}:latest`);
      candidates.push(`thefactory-${s.published}:${tag}`);
    }
  }

  // 2. Service image matching
  for (const svc of SERVICE_IMAGES) {
    if (image.includes(`thefactory-${svc}`)) {
      candidates.push(`thefactory-${svc}:${tag}`);
      candidates.push(`thefactory-${svc}:latest`);
      candidates.push(`thefactory-app-${svc}:latest`);
      candidates.push(`thefactory/${svc}:${tag}`);
      candidates.push(`thefactory/${svc}:latest`);
      candidates.push(`deploy-${svc}:latest`);
      candidates.push(`deploy-${svc}`);
      if (svc === "pod-worker") {
        candidates.push("thefactory-app-pod-a-worker:latest");
        candidates.push("thefactory-app-pod-b-worker:latest");
        candidates.push("thefactory-app-pod-c-worker:latest");
        candidates.push("thefactory-app-pod-d-worker:latest");
        candidates.push("deploy-pod-a-worker:latest");
        candidates.push("deploy-pod-a-worker");
        candidates.push("deploy-pod-b-worker:latest");
        candidates.push("deploy-pod-c-worker:latest");
        candidates.push("deploy-pod-d-worker:latest");
      }
    }
  }

  return Array.from(new Set(candidates)).filter((c) => c !== image);
}

/** Parses byte strings like '12.4MB', '500KB', '1.2GB', '45B' into raw bytes. */
export function parseByteUnit(val: string): number {
  const match = val.trim().match(/^([\d.]+)\s*([a-zA-Z]+)$/);
  if (!match) return 0;
  const num = parseFloat(match[1]);
  const unit = match[2].toUpperCase();
  switch (unit) {
    case "B": return Math.round(num);
    case "KB": case "KIB": return Math.round(num * 1024);
    case "MB": case "MIB": return Math.round(num * 1024 * 1024);
    case "GB": case "GIB": return Math.round(num * 1024 * 1024 * 1024);
    default: return Math.round(num);
  }
}

/**
 * Parses Docker pull progress lines such as:
 * "e387034c44c5: Downloading [=====> ] 12.3MB/114.2MB"
 * or "Extracting [========> ] 45.6MB/114.2MB"
 */
export function parsePullProgress(line: string): {
  layerId?: string;
  currentBytes: number;
  totalBytes: number;
  phase: string;
} | null {
  const layerMatch = line.match(/^([a-f0-9]+):\s*(Downloading|Extracting)\s+\[[=>\s]+\]\s+([\d.]+\s*[a-zA-Z]+)\/([\d.]+\s*[a-zA-Z]+)/i);
  if (layerMatch) {
    return {
      layerId: layerMatch[1],
      phase: layerMatch[2].toLowerCase(),
      currentBytes: parseByteUnit(layerMatch[3]),
      totalBytes: parseByteUnit(layerMatch[4]),
    };
  }
  return null;
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function formatThroughput(bytesPerSec: number): string {
  if (bytesPerSec <= 0) return "0.0 MB/s";
  return `${formatBytes(bytesPerSec)}/s`;
}

/** Leading `docker compose ...` arguments shared by every action. */
export function composeBase(
  paths: StackPaths,
  profile: StackTopologyProfile = "full",
): string[] {
  const args = [
    "compose",
    "--project-name", COMPOSE_PROJECT,
    "--env-file", paths.envPath,
    "--project-directory", paths.deployDir,
    "-f", path.join(paths.deployDir, "docker-compose.yaml"),
    "-f", path.join(paths.deployDir, "docker-compose.installer.yaml"),
  ];
  if (profile === "company-lite") {
    args.push("-f", path.join(paths.deployDir, "docker-compose.company-lite.yaml"));
  }
  return args;
}

export type StackAction = "up" | "stop" | "down" | "purge";

/**
 * Argv lists (each run as `docker <argv>`) for a lifecycle action.
 *
 * - up    start containers; never builds (--no-build), pulls are done first,
 *         one image at a time, so the progress window can count them.
 * - stop  stop containers, keep them and all data.
 * - down  remove containers and the network; KEEP volumes (the default
 *         uninstall: missions, vault and audit evidence survive a reinstall).
 * - purge remove containers, volumes, and the factory's own images.
 */
export function stackCommands(
  action: StackAction,
  paths: StackPaths,
  tag: string,
  profile: StackTopologyProfile = "full",
): string[][] {
  const base = composeBase(paths, profile);
  switch (action) {
    case "up":
      if (profile === "company-lite") {
        return [
          [...base, "up", "-d", "--no-build", "--remove-orphans"],
          [...composeBase(paths, "full"), "stop", ...COMPANY_LITE_SLEEPING_SERVICES],
        ];
      }
      return [[...base, "up", "-d", "--no-build", "--remove-orphans"]];
    case "stop":
      return [[...base, "stop"]];
    case "down":
      return [[...base, "down", "--remove-orphans"]];
    case "purge":
      return [
        [...composeBase(paths, "full"), "down", "--volumes", "--remove-orphans"],
        ...imagesToPull(tag).map((image) => ["image", "rm", "--force", image]),
        ...SANDBOX_IMAGES.map((image) => ["image", "rm", "--force", image.local]),
      ];
    default: {
      const unreachable: never = action;
      throw new Error(`Unknown stack action: ${String(unreachable)}`);
    }
  }
}

/** Steps shown in the first-run / startup progress window, in order. */
export const STARTUP_STEPS = [
  { id: "docker", label: "Check Docker Desktop" },
  { id: "configure", label: "Prepare configuration" },
  { id: "images", label: "Download factory images" },
  { id: "start", label: "Start services" },
  { id: "health", label: "Wait for services to report healthy" },
] as const;

export type StartupStepId = (typeof STARTUP_STEPS)[number]["id"];

/**
 * Overall 0-100 progress. Image downloads dominate a first run, so they get
 * the widest band; every other step is a fixed slice.
 */
export function overallProgress(step: StartupStepId, fraction = 0): number {
  const bands: Record<StartupStepId, [number, number]> = {
    docker: [0, 5],
    configure: [5, 10],
    images: [10, 80],
    start: [80, 90],
    health: [90, 100],
  };
  const [start, end] = bands[step];
  const bounded = Math.min(1, Math.max(0, fraction));
  return Math.round(start + (end - start) * bounded);
}

export type FactoryHealth = "running" | "starting" | "stopped" | "unreachable";

/** Tray wording for a health state. */
export function healthLabel(health: FactoryHealth): string {
  switch (health) {
    case "running":
      return "Factory running";
    case "starting":
      return "Factory starting…";
    case "stopped":
      return "Factory stopped";
    default:
      return "Factory not reachable";
  }
}

/**
 * The standalone server must run from a real directory. Inside the packaged
 * app, `app.getAppPath()` is `resources\app.asar` -- an archive file -- and a
 * child process cannot use a path inside it as its working directory: spawn
 * fails with ENOENT naming the executable, which is what crashed the first
 * installed build (2026-09-27). package.json build.asarUnpack extracts the
 * server to `resources\app.asar.unpacked`; prefer that.
 */
export function standaloneServerCandidates(appPath: string, cwd: string): string[] {
  const unpacked = appPath.replace(/app\.asar$/, "app.asar.unpacked");
  return [
    path.join(unpacked, ".next", "standalone", "server.js"),
    path.join(appPath, ".next", "standalone", "server.js"),
    path.join(cwd, ".next", "standalone", "server.js"),
  ];
}

/** Parses KEY=value lines (no expansion; comments and blanks ignored). */
export function parseEnvText(text: string): Record<string, string> {
  const values: Record<string, string> = {};
  for (const raw of text.split(/\r?\n/)) {
    const line = raw.trim();
    if (!line || line.startsWith("#")) continue;
    const eq = line.indexOf("=");
    if (eq <= 0) continue;
    values[line.slice(0, eq).trim()] = line.slice(eq + 1).trim().replace(/^"(.*)"$/, "$1");
  }
  return values;
}

/** Secrets the Mission Control container receives, mirrored for the embedded server. */
export const EMBEDDED_SERVER_SECRETS = [
  "INTERNAL_SERVICE_API_KEY",
  "ORCHESTRATOR_ADMIN_API_KEY",
  "MISSION_CONTROL_ADMIN_KEY",
  "MISSION_CONTROL_SESSION_SECRET",
  "VAULT_ADMIN_KEY",
  "APPROVAL_HMAC_SECRET",
] as const;

export function gatewayBaseUrl(backend: Record<string, string>): string {
  return `http://localhost:${backend.API_GATEWAY_HOST_PORT || "8100"}`;
}

/**
 * Environment for the desktop app's embedded Next.js server, equivalent to the
 * mission-control container's (deploy/docker-compose.yaml) but addressed from
 * the host: services by their published localhost ports, and the vault file in
 * the app's own data folder rather than %USERPROFILE%\.thefactory, which a
 * developer's Mission Control may also use. Without this the embedded server
 * held no key, so every gateway call was refused and the home page reported
 * "Mission metrics are unavailable" on a working install.
 */
/**
 * Rejects POSIX absolute paths (single leading `/`) when targeting Windows so a
 * WSL2 container path never leaks into the Windows-hosted Next.js process.
 * Windows drive paths (`C:\...`, `C:/...`) and UNC paths (`\\...`, `//...`)
 * are preserved.
 */
function isPosixPathOnWindows(value: string, platform: NodeJS.Platform): boolean {
  if (platform !== "win32") return false;
  const trimmed = value.trim();
  return trimmed.startsWith("/") && !trimmed.startsWith("//");
}

export function embeddedServerEnv(
  backend: Record<string, string>,
  vaultDataPath: string,
  desktopToken?: string,
  platform: NodeJS.Platform = process.platform,
): Record<string, string> {
  const trimmedToken = desktopToken?.trim() ?? "";
  const env: Record<string, string> = {
    MISSION_API_BASE_URL: gatewayBaseUrl(backend),
    NEXT_PUBLIC_API_BASE_URL: gatewayBaseUrl(backend),
    ORCHESTRATOR_INTERNAL_BASE_URL: `http://localhost:${backend.ORCHESTRATOR_HOST_PORT || "8101"}`,
    ...(trimmedToken
      ? { MISSION_CONTROL_DESKTOP_TOKEN: trimmedToken }
      : {
          // Fallback for standalone invocations/tests without a desktop launch secret.
          OPERATOR_SESSION_BYPASS: "true",
        }),
    MISSION_CONTROL_SESSION_SECURE: "false",
    VAULT_DATA_PATH: vaultDataPath,
  };
  // Same host folder the orchestrator delivers into (see configureBackend).
  if (backend.MISSION_OUTPUT_HOST_ROOT) {
    if (isPosixPathOnWindows(backend.MISSION_OUTPUT_HOST_ROOT, platform)) {
      console.warn(
        "[factory-stack] Dropping POSIX MISSION_OUTPUT_HOST_ROOT on Windows so embedded Mission Control does not resolve it as a Windows drive path.",
      );
    } else {
      env.MISSION_OUTPUT_ROOT = backend.MISSION_OUTPUT_HOST_ROOT;
    }
  }
  if (backend.SANDBOX_WORKSPACE_HOST_ROOT) {
    if (isPosixPathOnWindows(backend.SANDBOX_WORKSPACE_HOST_ROOT, platform)) {
      console.warn(
        "[factory-stack] Dropping POSIX SANDBOX_WORKSPACE_HOST_ROOT on Windows so embedded Mission Control does not use a WSL2 container path.",
      );
    } else {
      env.SANDBOX_WORKSPACE_HOST_ROOT = backend.SANDBOX_WORKSPACE_HOST_ROOT;
    }
  }
  for (const key of EMBEDDED_SERVER_SECRETS) {
    if (backend[key]) env[key] = backend[key];
  }
  return env;
}

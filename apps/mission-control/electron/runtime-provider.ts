/**
 * Container runtime provider abstraction (docs/EMBEDDED_ENGINE_PLAN.md Phase 2).
 *
 * Separates runtime backend selection (`ExternalDockerDesktopRuntime` vs
 * `EmbeddedWsl2MobyRuntime`) and database footprint (`full` 6-DB vs
 * `company-lite` 3-DB + local-fs fallback) from desktop startup without
 * importing `electron`, keeping pure-Node unit testing and NSIS maintenance clean.
 */

import { randomUUID } from "crypto";
import fs from "fs";
import path from "path";

import {
  readPersistedRuntimeConfigFile,
  type PersistedRuntimeConfig,
  type RuntimeBackendKind,
  type StackPaths,
  type StackTopologyProfile,
} from "./factory-stack";

export type RuntimeRunResult = {
  code: number | null;
  output: string;
};

export type RuntimeExecFn = (
  command: string,
  args: string[],
  onLine?: (line: string) => void,
  extraEnv?: Record<string, string>,
) => Promise<RuntimeRunResult>;

export type RuntimeProbeState =
  | "ready"
  | "daemon-stopped"
  | "cli-missing"
  | "wsl-missing"
  | "virtualization-disabled"
  | "policy-denied"
  | "distro-missing"
  | "distro-ownership-mismatch"
  | "port-conflict"
  | "disk-exhausted";

export type RuntimeProbeResult = {
  kind: RuntimeBackendKind;
  state: RuntimeProbeState;
  ready: boolean;
  version: string | null;
  detail: string;
  remediation: string;
};

export type ResolvedRuntimeHostMounts = {
  stackPaths: StackPaths;
  envOverrides: Record<string, string>;
};

export interface RuntimeProvider {
  readonly kind: RuntimeBackendKind;
  readonly label: string;
  probe(): Promise<RuntimeProbeResult>;
  provision(onProgress?: (detail: string, fraction: number) => void): Promise<boolean>;
  resolveHostMounts(options: {
    userDataDir: string;
    deployDir: string;
    envPath: string;
    tlsMounts: Record<string, string>;
  }): Promise<ResolvedRuntimeHostMounts>;
  runDocker(
    args: string[],
    onLine?: (line: string) => void,
    extraEnv?: Record<string, string>,
  ): Promise<RuntimeRunResult>;
  repair(onProgress?: (detail: string) => void): Promise<boolean>;
}

export const RUNTIME_CONFIG_FILENAME = "runtime-config.json";
export const RUNTIME_LOCK_FILENAME = "runtime.lock";

export function runtimeConfigPath(userDataDir: string): string {
  return path.join(userDataDir, RUNTIME_CONFIG_FILENAME);
}

export function loadRuntimeConfig(userDataDir: string): PersistedRuntimeConfig {
  return readPersistedRuntimeConfigFile(runtimeConfigPath(userDataDir));
}

export function saveRuntimeConfig(
  userDataDir: string,
  update: Partial<PersistedRuntimeConfig>,
): PersistedRuntimeConfig {
  fs.mkdirSync(userDataDir, { recursive: true });
  const current = loadRuntimeConfig(userDataDir);
  const next: PersistedRuntimeConfig = {
    runtimeKind:
      update.runtimeKind === "embedded-wsl2" || update.runtimeKind === "external-docker"
        ? update.runtimeKind
        : current.runtimeKind,
    topologyProfile:
      update.topologyProfile === "company-lite" || update.topologyProfile === "full"
        ? update.topologyProfile
        : current.topologyProfile,
    engineInstallId:
      update.engineInstallId ??
      current.engineInstallId ??
      (update.runtimeKind === "embedded-wsl2" ? randomUUID() : undefined),
    updatedAt: new Date().toISOString(),
  };

  const target = runtimeConfigPath(userDataDir);
  const tmp = `${target}.tmp-${process.pid}`;
  fs.writeFileSync(tmp, JSON.stringify(next, null, 2) + "\n", {
    encoding: "utf-8",
    mode: 0o600,
  });
  fs.renameSync(tmp, target);
  return next;
}

export type RuntimeLockHandle = {
  acquired: boolean;
  lockPath: string;
  conflictBackend?: string;
  release(): void;
};

/**
 * Per-installation runtime lock preventing external Docker Desktop and the
 * embedded WSL2 engine from mutating workspaces or binding ports concurrently.
 */
export function acquireRuntimeLock(
  userDataDir: string,
  backendKind: RuntimeBackendKind,
  pid = process.pid,
): RuntimeLockHandle {
  fs.mkdirSync(userDataDir, { recursive: true });
  const lockPath = path.join(userDataDir, RUNTIME_LOCK_FILENAME);
  if (fs.existsSync(lockPath)) {
    try {
      const existing = JSON.parse(fs.readFileSync(lockPath, "utf-8")) as {
        pid?: number;
        backendKind?: string;
      };
      if (
        existing.backendKind &&
        existing.backendKind !== backendKind &&
        typeof existing.pid === "number" &&
        isPidAlive(existing.pid)
      ) {
        return {
          acquired: false,
          lockPath,
          conflictBackend: existing.backendKind,
          release: () => {},
        };
      }
    } catch {
      // Stale/corrupt lock file — safe to replace below.
    }
  }

  const payload = JSON.stringify(
    { pid, backendKind, acquiredAt: new Date().toISOString() },
    null,
    2,
  );
  fs.writeFileSync(lockPath, payload + "\n", { encoding: "utf-8", mode: 0o600 });
  return {
    acquired: true,
    lockPath,
    release: () => {
      try {
        if (fs.existsSync(lockPath)) {
          fs.rmSync(lockPath, { force: true });
        }
      } catch {
        // Best-effort cleanup on exit.
      }
    },
  };
}

function isPidAlive(targetPid: number): boolean {
  if (targetPid <= 0) return false;
  try {
    process.kill(targetPid, 0);
    return true;
  } catch (err) {
    const code = (err as NodeJS.ErrnoException)?.code;
    return code === "EPERM";
  }
}

export function classifyTopologyRamEstimate(profile: StackTopologyProfile): {
  profile: StackTopologyProfile;
  activeDatabases: string[];
  sleepingDatabases: string[];
  estimatedIdleRamGb: number;
  composeMemCeilingGb: number;
} {
  if (profile === "company-lite") {
    return {
      profile: "company-lite",
      activeDatabases: ["PostgreSQL", "PgBouncer", "Redis", "Qdrant"],
      sleepingDatabases: ["Milvus", "Neo4j", "SeaweedFS (Local FS Fallback Active)"],
      estimatedIdleRamGb: 2.7,
      composeMemCeilingGb: 14.75,
    };
  }
  return {
    profile: "full",
    activeDatabases: ["PostgreSQL", "PgBouncer", "Redis", "Qdrant", "Milvus", "Neo4j", "SeaweedFS"],
    sleepingDatabases: [],
    estimatedIdleRamGb: 5.35,
    composeMemCeilingGb: 22.0,
  };
}

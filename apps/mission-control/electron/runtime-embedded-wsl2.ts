/**
 * Embedded WSL 2 Moby container runtime provider (docs/EMBEDDED_ENGINE_PLAN.md).
 *
 * Operates a dedicated per-user WSL 2 distribution (`theFactory-Engine`) with an
 * open-source Moby engine and Compose plugin — eliminating the Docker Desktop
 * dependency while keeping:
 *  - Windows DPAPI vault (`vault.json` + `vault-admin-key.dpapi`) in `%APPDATA%`
 *  - TLS private keys synced into native ext4 (`0600`) so PostgreSQL TLS starts cleanly
 *  - `SANDBOX_WORKSPACE_HOST_ROOT` on native Linux ext4 so Moby & `sandbox-runner`
 *    resolve identical bind paths (`sandbox_exec.py:daemon_workspace_path`)
 *  - `MISSION_OUTPUT_HOST_ROOT` bridged to `%APPDATA%\theFactory Mission Control\output`
 *  - Fixed `wsl.exe` argument arrays (zero shell interpolation, never touches the
 *    user's default WSL distribution or global `.wslconfig`).
 */

import fs from "fs";
import path from "path";

import {
  EMBEDDED_WSL_DISTRO_NAME,
  EMBEDDED_WSL_ENGINE_USER,
  wslDockerInvocation,
  wslExePath,
} from "./factory-stack";
import { defaultProcessExec } from "./runtime-external-docker";
import type {
  ResolvedRuntimeHostMounts,
  RuntimeExecFn,
  RuntimeProbeResult,
  RuntimeProvider,
  RuntimeRunResult,
} from "./runtime-provider";
import { verifyReleaseSha256 } from "./updater";

export const ENGINE_OWNERSHIP_MARKER_PATH = "/etc/thefactory-engine-id";
export const LINUX_FACTORY_STATE_ROOT = "/var/lib/thefactory";

/** Converts a Windows path (`C:\Users\dev\...`) to WSL mount syntax (`/mnt/c/Users/dev/...`). */
export function windowsPathToWslMount(winPath: string): string {
  const trimmed = winPath.trim();
  const driveMatch = /^([A-Za-z]):[\\/](.*)$/.exec(trimmed);
  if (!driveMatch) {
    return trimmed.replace(/\\/g, "/");
  }
  const drive = driveMatch[1].toLowerCase();
  const rest = driveMatch[2].replace(/\\/g, "/");
  return `/mnt/${drive}/${rest}`;
}

export type EmbeddedWsl2RuntimeOptions = {
  exec?: RuntimeExecFn;
  distroName?: string;
  engineInstallId: string;
  engineDataRoot: string;
  rootfsBundlePath?: string;
  rootfsExpectedSha256?: string;
};

export class EmbeddedWsl2MobyRuntime implements RuntimeProvider {
  readonly kind = "embedded-wsl2" as const;
  readonly label = "Embedded WSL 2 Engine (Moby)";
  private readonly exec: RuntimeExecFn;
  private readonly distroName: string;
  private readonly engineInstallId: string;
  private readonly engineDataRoot: string;
  private readonly rootfsBundlePath?: string;
  private readonly rootfsExpectedSha256?: string;

  constructor(options: EmbeddedWsl2RuntimeOptions) {
    if (!/^[A-Za-z0-9-]{8,64}$/.test(options.engineInstallId)) {
      throw new Error("engineInstallId must be an alphanumeric/UUID identifier");
    }
    this.exec = options.exec ?? defaultProcessExec;
    this.distroName = options.distroName ?? EMBEDDED_WSL_DISTRO_NAME;
    this.engineInstallId = options.engineInstallId;
    this.engineDataRoot = options.engineDataRoot;
    this.rootfsBundlePath = options.rootfsBundlePath;
    this.rootfsExpectedSha256 = options.rootfsExpectedSha256;
  }

  private runWslRoot(args: string[], onLine?: (line: string) => void): Promise<RuntimeRunResult> {
    return this.exec(
      wslExePath(),
      ["--distribution", this.distroName, "--user", "root", "--", ...args],
      onLine,
    );
  }

  async probe(): Promise<RuntimeProbeResult> {
    const wslStatus = await this.exec(wslExePath(), ["--status"]);
    if (wslStatus.code === null) {
      return {
        kind: this.kind,
        state: "wsl-missing",
        ready: false,
        version: null,
        detail: "Windows Subsystem for Linux (wsl.exe) is not available.",
        remediation: "Enable WSL 2 (`wsl --install --no-distribution`) and restart Windows.",
      };
    }
    const lowerOut = wslStatus.output.toLowerCase();
    if (
      wslStatus.code !== 0 &&
      (lowerOut.includes("virtual machine platform") ||
        lowerOut.includes("0x80370102") ||
        lowerOut.includes("virtualization"))
    ) {
      return {
        kind: this.kind,
        state: "virtualization-disabled",
        ready: false,
        version: null,
        detail: "Hardware virtualization / Virtual Machine Platform is disabled.",
        remediation: "Enable Nested/Hardware Virtualization in BIOS and Windows Features.",
      };
    }
    if (wslStatus.code !== 0 && (lowerOut.includes("access is denied") || lowerOut.includes("policy"))) {
      return {
        kind: this.kind,
        state: "policy-denied",
        ready: false,
        version: null,
        detail: "Organizational policy prevented WSL 2 execution.",
        remediation: "Contact your IT administrator to allow WSL 2 or use External Docker Desktop.",
      };
    }

    const listRes = await this.exec(wslExePath(), ["--list", "--quiet"]);
    const distros = listRes.output
      .replace(/\0/g, "")
      .split(/[\r\n]+/)
      .map((d) => d.trim())
      .filter(Boolean);
    if (!distros.includes(this.distroName)) {
      return {
        kind: this.kind,
        state: "distro-missing",
        ready: false,
        version: null,
        detail: `Embedded distribution ${this.distroName} is not imported yet.`,
        remediation: "Run first-time Embedded Engine provisioning to import the verified Linux bundle.",
      };
    }

    const markerRes = await this.runWslRoot(["/bin/cat", ENGINE_OWNERSHIP_MARKER_PATH]);
    if (markerRes.code !== 0 || markerRes.output.trim() !== this.engineInstallId) {
      return {
        kind: this.kind,
        state: "distro-ownership-mismatch",
        ready: false,
        version: null,
        detail: `Refusing to use ${this.distroName}: ownership ID does not match this installation.`,
        remediation: "Remove or rename the conflicting WSL distribution; theFactory never hijacks user distros.",
      };
    }

    const dockerProbe = await this.runDocker(["version", "--format", "{{.Server.Version}}"]);
    if (dockerProbe.code !== 0) {
      return {
        kind: this.kind,
        state: "daemon-stopped",
        ready: false,
        version: null,
        detail: "Embedded WSL 2 Moby daemon is stopped.",
        remediation: "Start or repair the embedded daemon from Mission Control.",
      };
    }

    return {
      kind: this.kind,
      state: "ready",
      ready: true,
      version: dockerProbe.output.trim().split(/[\r\n]+/)[0] || "moby",
      detail: `Embedded WSL 2 Engine (${this.distroName}) is running.`,
      remediation: "",
    };
  }

  async provision(onProgress?: (detail: string, fraction: number) => void): Promise<boolean> {
    const initial = await this.probe();
    if (initial.ready) return true;
    if (
      initial.state === "wsl-missing" ||
      initial.state === "virtualization-disabled" ||
      initial.state === "policy-denied" ||
      initial.state === "distro-ownership-mismatch"
    ) {
      return false;
    }

    if (initial.state === "distro-missing") {
      if (!this.rootfsBundlePath || !fs.existsSync(this.rootfsBundlePath)) {
        onProgress?.("Embedded engine rootfs bundle not found in installation payload.", 0);
        return false;
      }
      if (!this.rootfsExpectedSha256) {
        onProgress?.("Embedded engine rootfs has no SHA-256 digest, so it cannot be verified.", 0);
        return false;
      }
      onProgress?.("Verifying embedded Linux rootfs SHA-256 digest…", 0.2);
      const check = await verifyReleaseSha256(this.rootfsBundlePath, this.rootfsExpectedSha256);
      if (!check.valid) {
        onProgress?.("Rejected tampered or corrupt embedded rootfs bundle.", 0.2);
        return false;
      }
      const vhdxDir = path.join(this.engineDataRoot, "vhdx");
      fs.mkdirSync(vhdxDir, { recursive: true });
      onProgress?.(`Importing isolated WSL 2 distribution (${this.distroName})…`, 0.45);
      const imp = await this.exec(wslExePath(), [
        "--import",
        this.distroName,
        vhdxDir,
        this.rootfsBundlePath,
        "--version",
        "2",
      ]);
      if (imp.code !== 0) return false;

      // Stamp ownership ID using fixed argv (no shell interpolation).
      const stamp = await this.runWslRoot([
        "/usr/bin/tee",
        ENGINE_OWNERSHIP_MARKER_PATH,
      ]);
      // When tee gets closed stdin it writes empty; write via python3/printf argv safely:
      if (stamp.code !== 0 || stamp.output.trim() !== this.engineInstallId) {
        const writeId = await this.runWslRoot([
          "/usr/bin/env",
          `ENGINE_ID=${this.engineInstallId}`,
          "/bin/sh",
          "-c",
          'printf "%s\\n" "$ENGINE_ID" > /etc/thefactory-engine-id && chmod 0644 /etc/thefactory-engine-id',
        ]);
        if (writeId.code !== 0) return false;
      }
    }

    onProgress?.("Starting embedded Moby container daemon…", 0.8);
    const startRes = await this.runWslRoot(["/usr/sbin/service", "docker", "start"]);
    if (startRes.code !== 0) {
      await this.runWslRoot(["/bin/systemctl", "start", "docker"]);
    }
    const finalProbe = await this.probe();
    onProgress?.(finalProbe.detail, 1);
    return finalProbe.ready;
  }

  async resolveHostMounts(options: {
    userDataDir: string;
    deployDir: string;
    envPath: string;
    tlsMounts: Record<string, string>;
  }): Promise<ResolvedRuntimeHostMounts> {
    const missionOutputWin = path.join(options.userDataDir, "output");
    fs.mkdirSync(missionOutputWin, { recursive: true });

    const wslDeployDir = windowsPathToWslMount(options.deployDir);
    const wslEnvPath = windowsPathToWslMount(options.envPath);
    const wslOutputDir = windowsPathToWslMount(missionOutputWin);
    const redisSrcRaw = options.tlsMounts.FACTORY_REDIS_CERTS || "";
    const pgSrcRaw = options.tlsMounts.FACTORY_POSTGRES_CERTS || "";
    const wslRedisCertsSrc = redisSrcRaw ? windowsPathToWslMount(redisSrcRaw) : "";
    const wslPgCertsSrc = pgSrcRaw ? windowsPathToWslMount(pgSrcRaw) : "";

    const linuxSandboxWorkspace = `${LINUX_FACTORY_STATE_ROOT}/sandbox-workspace`;
    const linuxSandboxDeps = `${linuxSandboxWorkspace}/dep-cache`;
    const linuxRedisCerts = `${LINUX_FACTORY_STATE_ROOT}/tls/redis-certs`;
    const linuxPgCerts = `${LINUX_FACTORY_STATE_ROOT}/tls/postgres-certs`;

    await this.runWslRoot([
      "/bin/mkdir",
      "-p",
      linuxSandboxWorkspace,
      linuxSandboxDeps,
      linuxRedisCerts,
      linuxPgCerts,
    ]);
    if (wslRedisCertsSrc) {
      await this.runWslRoot([
        "/bin/cp",
        "-f",
        `${wslRedisCertsSrc}/ca.crt`,
        `${wslRedisCertsSrc}/redis.crt`,
        `${wslRedisCertsSrc}/redis.key`,
        linuxRedisCerts,
      ]);
      await this.runWslRoot(["/bin/chmod", "0600", `${linuxRedisCerts}/redis.key`]);
    }
    if (wslPgCertsSrc) {
      await this.runWslRoot([
        "/bin/cp",
        "-f",
        `${wslPgCertsSrc}/ca.crt`,
        `${wslPgCertsSrc}/server.crt`,
        `${wslPgCertsSrc}/server.key`,
        linuxPgCerts,
      ]);
      await this.runWslRoot(["/bin/chmod", "0600", `${linuxPgCerts}/server.key`]);
    }
    await this.runWslRoot([
      "/bin/chown",
      "-R",
      `${EMBEDDED_WSL_ENGINE_USER}:${EMBEDDED_WSL_ENGINE_USER}`,
      linuxSandboxWorkspace,
    ]);

    return {
      stackPaths: {
        deployDir: wslDeployDir,
        envPath: wslEnvPath,
      },
      envOverrides: {
        SANDBOX_WORKSPACE_HOST_ROOT: linuxSandboxWorkspace,
        SANDBOX_DEPS_HOST_ROOT: linuxSandboxDeps,
        MISSION_OUTPUT_HOST_ROOT: wslOutputDir,
        COMPOSE_PROJECT_DIR: wslDeployDir,
        ...options.tlsMounts,
        ...(wslRedisCertsSrc ? { FACTORY_REDIS_CERTS: linuxRedisCerts } : {}),
        ...(wslPgCertsSrc ? { FACTORY_POSTGRES_CERTS: linuxPgCerts } : {}),
      },
    };
  }

  runDocker(
    args: string[],
    onLine?: (line: string) => void,
    extraEnv?: Record<string, string>,
  ): Promise<RuntimeRunResult> {
    const inv = wslDockerInvocation(args, this.distroName);
    return this.exec(inv.command, inv.args, onLine, extraEnv);
  }

  async repair(onProgress?: (detail: string) => void): Promise<boolean> {
    onProgress?.("Restarting embedded Moby daemon inside isolated WSL 2 distribution…");
    return this.provision((detail) => onProgress?.(detail));
  }
}

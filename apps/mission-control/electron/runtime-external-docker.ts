/**
 * External Docker Desktop runtime provider (default for existing installations).
 *
 * Uses fixed `docker` executable invocation with argument arrays (never shell
 * interpolation) and maps `%APPDATA%\theFactory Mission Control` host paths
 * directly into Docker Desktop bind mounts.
 */

import { spawn } from "child_process";
import fs from "fs";
import path from "path";

import type {
  ResolvedRuntimeHostMounts,
  RuntimeExecFn,
  RuntimeProbeResult,
  RuntimeProvider,
  RuntimeRunResult,
} from "./runtime-provider";

export function defaultProcessExec(
  command: string,
  args: string[],
  onLine?: (line: string) => void,
  extraEnv?: Record<string, string>,
): Promise<RuntimeRunResult> {
  return new Promise((resolve) => {
    const child = spawn(command, args, {
      stdio: ["ignore", "pipe", "pipe"],
      windowsHide: true,
      shell: false,
      env: extraEnv ? { ...process.env, ...extraEnv } : process.env,
    });
    let output = "";
    const consume = (chunk: Buffer) => {
      const text = chunk.toString();
      output += text;
      for (const line of text.split(/[\r\n]+/)) {
        if (line.trim()) onLine?.(line.trim());
      }
    };
    child.stdout?.on("data", consume);
    child.stderr?.on("data", consume);
    child.on("error", (error) => resolve({ code: null, output: String(error) }));
    child.on("exit", (code) => resolve({ code, output }));
  });
}

export class ExternalDockerDesktopRuntime implements RuntimeProvider {
  readonly kind = "external-docker" as const;
  readonly label = "External Docker Desktop";
  private readonly exec: RuntimeExecFn;
  private readonly dockerBin: string;

  constructor(options: { exec?: RuntimeExecFn; dockerBin?: string } = {}) {
    this.exec = options.exec ?? defaultProcessExec;
    this.dockerBin = options.dockerBin ?? "docker";
  }

  async probe(): Promise<RuntimeProbeResult> {
    const res = await this.runDocker(["version", "--format", "{{.Server.Version}}"]);
    if (res.code === 0) {
      return {
        kind: this.kind,
        state: "ready",
        ready: true,
        version: res.output.trim().split(/[\r\n]+/)[0] || "unknown",
        detail: "Docker Desktop is running.",
        remediation: "",
      };
    }
    if (res.code === null) {
      return {
        kind: this.kind,
        state: "cli-missing",
        ready: false,
        version: null,
        detail: "Docker Desktop is not installed (docker CLI not found on PATH).",
        remediation:
          "Install Docker Desktop (with the WSL 2 backend) or switch to the Embedded WSL 2 Engine in Settings.",
      };
    }
    return {
      kind: this.kind,
      state: "daemon-stopped",
      ready: false,
      version: null,
      detail: "Docker Desktop is installed but the daemon is not running.",
      remediation: "Start Docker Desktop and wait until it reports running, then retry.",
    };
  }

  async provision(): Promise<boolean> {
    // External Docker Desktop is customer-managed; never install third-party software silently.
    const status = await this.probe();
    return status.ready;
  }

  async resolveHostMounts(options: {
    userDataDir: string;
    deployDir: string;
    envPath: string;
    tlsMounts: Record<string, string>;
  }): Promise<ResolvedRuntimeHostMounts> {
    const sandboxWorkspace = path.join(options.userDataDir, "sandbox-workspace");
    fs.mkdirSync(sandboxWorkspace, { recursive: true });
    const sandboxDeps = path.join(sandboxWorkspace, "dep-cache");
    fs.mkdirSync(sandboxDeps, { recursive: true });
    const missionOutput = path.join(options.userDataDir, "output");
    fs.mkdirSync(missionOutput, { recursive: true });

    const legacyOutput = path.join(options.deployDir, "..", "output");
    try {
      if (fs.existsSync(legacyOutput) && fs.readdirSync(missionOutput).length === 0) {
        fs.cpSync(legacyOutput, missionOutput, { recursive: true, errorOnExist: false });
      }
    } catch {
      // Best-effort legacy output migration; never block startup.
    }

    return {
      stackPaths: {
        deployDir: options.deployDir,
        envPath: options.envPath,
      },
      envOverrides: {
        SANDBOX_WORKSPACE_HOST_ROOT: sandboxWorkspace,
        SANDBOX_DEPS_HOST_ROOT: sandboxDeps,
        MISSION_OUTPUT_HOST_ROOT: missionOutput,
        COMPOSE_PROJECT_DIR: options.deployDir,
        ...options.tlsMounts,
      },
    };
  }

  runDocker(
    args: string[],
    onLine?: (line: string) => void,
    extraEnv?: Record<string, string>,
  ): Promise<RuntimeRunResult> {
    return this.exec(this.dockerBin, args, onLine, extraEnv);
  }

  async repair(): Promise<boolean> {
    const probe = await this.probe();
    return probe.ready;
  }
}

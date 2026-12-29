// @vitest-environment node
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("electron", () => ({
  app: {
    getPath: () => os.tmpdir(),
    getVersion: () => "3.0.0",
    isPackaged: false,
  },
}));

import { runMaintenance } from "./maintenance";
import {
  EmbeddedWsl2MobyRuntime,
  ENGINE_OWNERSHIP_MARKER_PATH,
  LINUX_FACTORY_STATE_ROOT,
  windowsPathToWslMount,
} from "./runtime-embedded-wsl2";

let tempDirs: string[] = [];

function makeTempDir(): string {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), "tf-wsl2-engine-"));
  tempDirs.push(dir);
  return dir;
}

afterEach(() => {
  for (const dir of tempDirs) {
    fs.rmSync(dir, { recursive: true, force: true });
  }
  tempDirs = [];
});

describe("EmbeddedWsl2MobyRuntime", () => {
  it("converts Windows drive paths to WSL /mnt/<drive> paths", () => {
    expect(windowsPathToWslMount("C:\\Users\\kevin\\AppData\\Roaming\\theFactory")).toBe(
      "/mnt/c/Users/kevin/AppData/Roaming/theFactory",
    );
    expect(windowsPathToWslMount("/var/lib/thefactory")).toBe("/var/lib/thefactory");
  });

  it("distinguishes missing WSL, disabled virtualization, ownership mismatch, and ready states", async () => {
    const dir = makeTempDir();
    const installId = "11111111-2222-3333-4444-555555555555";

    const missingExec = vi.fn().mockResolvedValue({ code: null, output: "ENOENT" });
    const rMissing = new EmbeddedWsl2MobyRuntime({
      exec: missingExec,
      engineInstallId: installId,
      engineDataRoot: dir,
    });
    expect((await rMissing.probe()).state).toBe("wsl-missing");

    const virtDisabledExec = vi.fn().mockResolvedValue({
      code: 1,
      output: "Please enable the Virtual Machine Platform Windows feature (0x80370102)",
    });
    const rVirt = new EmbeddedWsl2MobyRuntime({
      exec: virtDisabledExec,
      engineInstallId: installId,
      engineDataRoot: dir,
    });
    expect((await rVirt.probe()).state).toBe("virtualization-disabled");

    const mismatchExec = vi.fn(async (_cmd: string, args: string[]) => {
      if (args[0] === "--status") return { code: 0, output: "Default Version: 2" };
      if (args[0] === "--list") return { code: 0, output: "Ubuntu\ntheFactory-Engine\n" };
      if (args.includes(ENGINE_OWNERSHIP_MARKER_PATH)) {
        return { code: 0, output: "someone-elses-distro-id\n" };
      }
      return { code: 0, output: "" };
    });
    const rMismatch = new EmbeddedWsl2MobyRuntime({
      exec: mismatchExec,
      engineInstallId: installId,
      engineDataRoot: dir,
    });
    expect((await rMismatch.probe()).state).toBe("distro-ownership-mismatch");
    expect(await rMismatch.provision()).toBe(false);
  });

  it("verifies rootfs SHA-256 before import, rejects tampered tarballs, and stages ext4 TLS/workspace mounts", async () => {
    const dir = makeTempDir();
    const installId = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee";
    const bundlePath = path.join(dir, "rootfs.tar.gz");
    fs.writeFileSync(bundlePath, "verified-linux-rootfs-payload");
    const goodSha = createHash("sha256").update("verified-linux-rootfs-payload").digest("hex");
    const badSha = "0".repeat(64);

    let imported = false;
    let daemonStarted = false;
    const execMock = vi.fn(async (_cmd: string, args: string[]) => {
      if (args[0] === "--status") return { code: 0, output: "WSL 2" };
      if (args[0] === "--list") {
        return { code: 0, output: imported ? "theFactory-Engine\n" : "Ubuntu\n" };
      }
      if (args[0] === "--import") {
        imported = true;
        return { code: 0, output: "imported" };
      }
      if (args.includes(ENGINE_OWNERSHIP_MARKER_PATH) && args.includes("/bin/cat")) {
        return { code: 0, output: `${installId}\n` };
      }
      if (args.some((a) => a.endsWith("service")) && args.includes("docker")) {
        daemonStarted = true;
        return { code: 0, output: "started" };
      }
      if (args.includes("/usr/bin/docker") && args.includes("version")) {
        return daemonStarted ? { code: 0, output: "27.3.1\n" } : { code: 1, output: "down" };
      }
      return { code: 0, output: "" };
    });

    const badRuntime = new EmbeddedWsl2MobyRuntime({
      exec: execMock,
      engineInstallId: installId,
      engineDataRoot: dir,
      rootfsBundlePath: bundlePath,
      rootfsExpectedSha256: badSha,
    });
    expect(await badRuntime.provision()).toBe(false);
    expect(imported).toBe(false);

    const goodRuntime = new EmbeddedWsl2MobyRuntime({
      exec: execMock,
      engineInstallId: installId,
      engineDataRoot: dir,
      rootfsBundlePath: bundlePath,
      rootfsExpectedSha256: goodSha,
    });
    expect(await goodRuntime.provision()).toBe(true);
    expect(imported).toBe(true);

    const mounts = await goodRuntime.resolveHostMounts({
      userDataDir: path.join("C:\\Users\\kevin\\AppData\\Roaming", "theFactory Mission Control"),
      deployDir: "C:\\Program Files\\theFactory\\resources\\deploy",
      envPath: "C:\\Users\\kevin\\AppData\\Roaming\\theFactory Mission Control\\backend.env",
      tlsMounts: {
        FACTORY_REDIS_CERTS: "C:\\Users\\kevin\\AppData\\Roaming\\tls\\redis-certs",
        FACTORY_POSTGRES_CERTS: "C:\\Users\\kevin\\AppData\\Roaming\\tls\\postgres-certs",
      },
    });
    expect(mounts.envOverrides.SANDBOX_WORKSPACE_HOST_ROOT).toBe(
      `${LINUX_FACTORY_STATE_ROOT}/sandbox-workspace`,
    );
    expect(mounts.envOverrides.FACTORY_POSTGRES_CERTS).toBe(
      `${LINUX_FACTORY_STATE_ROOT}/tls/postgres-certs`,
    );
    expect(mounts.envOverrides.MISSION_OUTPUT_HOST_ROOT).toContain("/mnt/c/");
    expect(await goodRuntime.repair()).toBe(true);
    expect((await goodRuntime.runDocker(["ps"])).code).toBe(0);
  });

  it("passes company-lite profile to NSIS maintenance commands when configured", () => {
    const dir = makeTempDir();
    const envPath = path.join(dir, "backend.env");
    fs.writeFileSync(envPath, "API_GATEWAY_HOST_PORT=8100\n");
    fs.writeFileSync(
      path.join(dir, "runtime-config.json"),
      JSON.stringify({ runtimeKind: "external-docker", topologyProfile: "company-lite" }),
    );
    const seen: string[][] = [];
    const rc = runMaintenance(
      { action: "stop", deployDir: path.join(dir, "deploy"), envPath, version: "3.0.0" },
      () => {},
      (args) => {
        seen.push(args);
        return { status: 0, output: "27.0" };
      },
    );
    expect(rc).toBe(0);
    expect(seen.some((cmd) => cmd.some((a) => a.includes("docker-compose.company-lite.yaml")))).toBe(
      true,
    );
  });
});

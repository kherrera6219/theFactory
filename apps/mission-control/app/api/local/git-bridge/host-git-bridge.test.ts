import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import { NextResponse } from "next/server";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const sessionMock = vi.hoisted(() => ({
  requireOperatorRequestSessionAsync: vi.fn<(...args: unknown[]) => Promise<NextResponse | null>>(
    async () => null,
  ),
}));

vi.mock("../../../lib/server/operator-session", () => sessionMock);

import {
  AR_SPRINT_MESSAGES,
  EN_SPRINT_MESSAGES,
  ES_SPRINT_MESSAGES,
  FR_SPRINT_MESSAGES,
  SPRINT_LOCALE_CATALOGS,
  translateSprintMessage,
  type SprintMessageKey,
} from "../../../lib/i18n-slices/sprints";
import {
  bindAndSyncHostRepo,
  findBoundRepoEntry,
  HostGitBridgeError,
  internalServiceApiKey,
  loadBoundReposRegistry,
  orchestratorInternalBaseUrl,
  pushVerifiedBranchToHostRepo,
  resolveAllowedHostGitRoots,
  resolveBoundReposRegistryPath,
  resolveSandboxWorkspaceHostRoot,
  runHostGit,
  validateAndInspectHostGitRepo,
  validateFactoryPushBranch,
} from "./_lib/host-git-bridge";
import { POST as bindPost } from "./bind/route";
import { POST as pushBranchPost } from "./push-branch/route";
import { POST as syncPost } from "./sync/route";

function extractPlaceholders(msg: string): string[] {
  return Array.from(msg.matchAll(/\{([a-zA-Z0-9_]+)\}/g), (m) => m[1]).sort();
}

function initTempGitRepo(repoDir: string): string {
  fs.mkdirSync(repoDir, { recursive: true });
  execFileSync("git", ["init", "-b", "main"], { cwd: repoDir, stdio: "ignore" });
  execFileSync("git", ["config", "user.name", "Tester"], { cwd: repoDir, stdio: "ignore" });
  execFileSync("git", ["config", "user.email", "tester@local"], { cwd: repoDir, stdio: "ignore" });
  fs.writeFileSync(path.join(repoDir, "index.ts"), "export const v = 1;\n", "utf-8");
  execFileSync("git", ["add", "."], { cwd: repoDir, stdio: "ignore" });
  execFileSync("git", ["commit", "-m", "initial"], { cwd: repoDir, stdio: "ignore" });
  return execFileSync("git", ["rev-parse", "HEAD"], {
    cwd: repoDir,
    encoding: "utf-8",
  }).trim();
}

describe("i18n-slices/sprints 4-locale parity", () => {
  it("keeps 100% key and placeholder parity across en, es, fr, and ar", () => {
    const enKeys = Object.keys(EN_SPRINT_MESSAGES).sort() as SprintMessageKey[];
    expect(Object.keys(ES_SPRINT_MESSAGES).sort()).toEqual(enKeys);
    expect(Object.keys(FR_SPRINT_MESSAGES).sort()).toEqual(enKeys);
    expect(Object.keys(AR_SPRINT_MESSAGES).sort()).toEqual(enKeys);

    for (const key of enKeys) {
      const expected = extractPlaceholders(EN_SPRINT_MESSAGES[key]);
      for (const locale of ["en", "es", "fr", "ar"] as const) {
        expect(extractPlaceholders(SPRINT_LOCALE_CATALOGS[locale][key])).toEqual(expected);
      }
    }

    expect(translateSprintMessage("sprint.waveBadge", { wave: 2 }, "fr")).toContain("2");
    expect(translateSprintMessage("sprint.emptyTitle")).toContain("No multi-mission sprints");
    expect(
      translateSprintMessage("pushBranch.successTitle", { branch: "factory/m1" }, "es"),
    ).toContain("factory/m1");
  });
});

describe("host-git-bridge & API routes", () => {
  let tempRoot: string;
  const origEnv = { ...process.env };

  beforeEach(() => {
    tempRoot = fs.mkdtempSync(path.join(os.tmpdir(), "tf-git-bridge-"));
    process.env.SANDBOX_WORKSPACE_HOST_ROOT = path.join(tempRoot, "sandbox-ws");
    process.env.BOUND_REPOS_REGISTRY_PATH = path.join(tempRoot, "bound-repos.json");
    process.env.ORCHESTRATOR_INTERNAL_BASE_URL = "http://127.0.0.1:18101";
    delete process.env.INTERNAL_SERVICE_API_KEY;
    sessionMock.requireOperatorRequestSessionAsync.mockResolvedValue(null);
  });

  afterEach(() => {
    vi.restoreAllMocks();
    process.env = { ...origEnv };
    fs.rmSync(tempRoot, { recursive: true, force: true });
  });

  it("validates factory/* branches, rejects unsafe host paths, and inspects dirty git repos without mutating them", async () => {
    expect(orchestratorInternalBaseUrl()).toBe("http://127.0.0.1:18101");
    expect(internalServiceApiKey()).toBe("");
    expect(resolveSandboxWorkspaceHostRoot()).toContain("sandbox-ws");
    expect(resolveBoundReposRegistryPath()).toContain("bound-repos.json");

    delete process.env.BOUND_REPOS_REGISTRY_PATH;
    process.env.VAULT_DATA_PATH = path.join(tempRoot, "vault", "keys.json");
    expect(resolveBoundReposRegistryPath()).toContain(path.join("vault", "bound-repos.json"));
    delete process.env.VAULT_DATA_PATH;
    expect(resolveBoundReposRegistryPath()).toContain("bound-repos.json");
    process.env.BOUND_REPOS_REGISTRY_PATH = path.join(tempRoot, "bound-repos.json");

    // Cross-platform POSIX-on-Windows resolution tests run unconditionally on both Windows and Linux CI
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    try {
      expect(
        resolveSandboxWorkspaceHostRoot("win32", {
          SANDBOX_WORKSPACE_HOST_ROOT: "/home/factory-engine/sandbox-workspace",
          THEFACTORY_DATA_DIR: "C:\\FactoryData",
        }),
      ).toBe(path.win32.join("C:\\FactoryData", "sandbox-workspace"));
      expect(warnSpy).toHaveBeenCalledWith(expect.stringContaining("POSIX"));

      expect(
        resolveSandboxWorkspaceHostRoot("win32", {
          SANDBOX_WORKSPACE_HOST_ROOT: "/home/factory-engine/sandbox-workspace",
          APPDATA: "C:\\Users\\operator\\AppData\\Roaming",
        }),
      ).toBe(path.win32.join("C:\\Users\\operator\\AppData\\Roaming", "theFactory"));

      expect(() =>
        resolveSandboxWorkspaceHostRoot("win32", {
          SANDBOX_WORKSPACE_HOST_ROOT: "/home/factory-engine/sandbox-workspace",
        }),
      ).toThrow(HostGitBridgeError);

      expect(
        resolveSandboxWorkspaceHostRoot("win32", {
          SANDBOX_WORKSPACE_HOST_ROOT: "D:\\Custom\\sandbox-ws",
        }),
      ).toBe("D:\\Custom\\sandbox-ws");

      expect(
        resolveSandboxWorkspaceHostRoot("linux", {
          SANDBOX_WORKSPACE_HOST_ROOT: "/home/factory-engine/sandbox-workspace",
        }),
      ).toBe("/home/factory-engine/sandbox-workspace");
    } finally {
      warnSpy.mockRestore();
    }

    await expect(
      pushVerifiedBranchToHostRepo({ missionId: "m-no-key" }),
    ).rejects.toThrow(/INTERNAL_SERVICE_API_KEY/);

    expect(validateFactoryPushBranch("factory/mission-1")).toBe("factory/mission-1");
    expect(validateFactoryPushBranch("factory/sprint-1/mission-1")).toBe(
      "factory/sprint-1/mission-1",
    );
    for (const bad of ["", "main", "factory/../x", "factory//x", "factory/x.lock", "factory/a@{1}"]) {
      expect(() => validateFactoryPushBranch(bad)).toThrow(HostGitBridgeError);
    }

    await expect(validateAndInspectHostGitRepo("relative/path")).rejects.toThrow(HostGitBridgeError);
    await expect(validateAndInspectHostGitRepo("\\\\server\\share")).rejects.toThrow(HostGitBridgeError);
    if (process.platform === "win32") {
      await expect(validateAndInspectHostGitRepo("\\foo\\bar")).rejects.toThrow(HostGitBridgeError);
      await expect(validateAndInspectHostGitRepo("/foo/bar")).rejects.toThrow(HostGitBridgeError);
    }
    await expect(
      validateAndInspectHostGitRepo(path.join(tempRoot, "..", "escape") + "/.."),
    ).rejects.toThrow(HostGitBridgeError);
    await expect(validateAndInspectHostGitRepo(path.join(tempRoot, "missing"))).rejects.toThrow(
      HostGitBridgeError,
    );

    const plainDir = path.join(tempRoot, "plain");
    fs.mkdirSync(plainDir);
    await expect(validateAndInspectHostGitRepo(plainDir)).rejects.toThrow(HostGitBridgeError);

    const emptyGit = path.join(tempRoot, "empty-git");
    fs.mkdirSync(emptyGit);
    execFileSync("git", ["init"], { cwd: emptyGit, stdio: "ignore" });
    await expect(validateAndInspectHostGitRepo(emptyGit)).rejects.toThrow(HostGitBridgeError);

    const hostRepo = path.join(tempRoot, "my-app");
    const c1 = initTempGitRepo(hostRepo);
    fs.writeFileSync(path.join(hostRepo, "index.ts"), "// DIRTY EDIT\n", "utf-8");

    const inspected = await validateAndInspectHostGitRepo(hostRepo);
    expect(inspected.detectedBranch).toBe("main");
    expect(inspected.dirtyTreeDetected).toBe(true);
    expect(inspected.headCommit).toBe(c1);
    expect(fs.readFileSync(path.join(hostRepo, "index.ts"), "utf-8")).toBe("// DIRTY EDIT\n");
  });

  it("enforces GIT_BRIDGE_ALLOWED_ROOTS and blocks sensitive system/credential directories", async () => {
    const allowedDir = path.join(tempRoot, "allowed");
    const outsideDir = path.join(tempRoot, "outside");
    const allowedRepo = path.join(allowedDir, "app");
    const outsideRepo = path.join(outsideDir, "secret-app");
    initTempGitRepo(allowedRepo);
    initTempGitRepo(outsideRepo);

    expect(resolveAllowedHostGitRoots()).toEqual([]);
    process.env.GIT_BRIDGE_ALLOWED_ROOTS = allowedDir;
    expect(resolveAllowedHostGitRoots()).toHaveLength(1);

    const ok = await validateAndInspectHostGitRepo(allowedRepo);
    expect(ok.detectedBranch).toBe("main");
    await expect(validateAndInspectHostGitRepo(outsideRepo)).rejects.toMatchObject({
      status: 403,
    });

    delete process.env.GIT_BRIDGE_ALLOWED_ROOTS;

    // Filesystem root is always denied
    const fsRoot = path.parse(tempRoot).root;
    await expect(validateAndInspectHostGitRepo(fsRoot)).rejects.toMatchObject({
      status: 403,
    });

    // Sensitive credential dir (~/.ssh) is denied if it exists
    const sshDir = path.join(os.homedir(), ".ssh");
    if (fs.existsSync(sshDir)) {
      await expect(validateAndInspectHostGitRepo(sshDir)).rejects.toMatchObject({
        status: 403,
      });
    }
    const sysDir = process.platform === "win32" ? process.env.SystemRoot || "C:\\Windows" : "/etc";
    if (fs.existsSync(sysDir)) {
      await expect(validateAndInspectHostGitRepo(sysDir)).rejects.toMatchObject({
        status: 403,
      });
    }
  });

  it("binds bare mirror offline & via upstream, syncs incrementally, and pushes verified factory/* branches safely", async () => {
    const hostRepo = path.join(tempRoot, "my-service");
    const c1 = initTempGitRepo(hostRepo);
    fs.writeFileSync(path.join(hostRepo, "index.ts"), "// UNCOMMITTED\n", "utf-8");

    // Corrupted registry recovers cleanly
    fs.writeFileSync(resolveBoundReposRegistryPath(), "{not-json", "utf-8");
    expect(loadBoundReposRegistry().bindings).toEqual({});

    // 1. Offline mirror bind (when INTERNAL_SERVICE_API_KEY is unset)
    const offline = await bindAndSyncHostRepo({
      hostPath: hostRepo,
      projectId: "proj-svc",
      displayName: "My Service",
    });
    expect(offline.status).toBe(200);
    expect(offline.data.offline_mirror_only).toBe(true);
    expect(offline.data.synced_commit).toBe(c1);

    const foundByProj = findBoundRepoEntry({ projectId: "proj-svc" });
    expect(foundByProj).not.toBeNull();
    expect(findBoundRepoEntry({ bindingId: foundByProj?.binding_id })).not.toBeNull();
    expect(findBoundRepoEntry({ projectId: "unknown" })).toBeNull();

    // 2. Upstream orchestrator bind + push-branch with checked-out branch safety guard
    process.env.INTERNAL_SERVICE_API_KEY = "internal-secret";
    const confirmCalls: Array<Record<string, unknown>> = [];
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/internal/workspaces/bind-mirror")) {
        return new Response(
          JSON.stringify({
            binding: foundByProj,
            repository: { workspace_id: "ws-123", branch: "main", base_commit: c1 },
            index_stats: { files_reparsed: 1, files_reused: 0 },
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/push-local-branch/confirm")) {
        const parsedBody = JSON.parse(String(init?.body || "{}")) as Record<string, unknown>;
        confirmCalls.push(parsedBody);
        return new Response(
          JSON.stringify({
            confirmed: parsedBody.host_pushed === true,
            host_pushed: parsedBody.host_pushed === true,
            audit_event_type: "LOCAL_GIT_BRANCH_PUSHED",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      if (url.includes("/missions/m-ok/push-local-branch")) {
        return new Response(
          JSON.stringify({
            project_id: "proj-svc",
            binding_id: foundByProj?.binding_id,
            branch_name: "factory/m-ok",
            pushed_commit: c1,
            version_id: "ver-prep-1",
            audit_event_type: "MIRROR_BRANCH_PREPARED",
          }),
          { status: 200, headers: { "Content-Type": "application/json" } },
        );
      }
      return new Response(JSON.stringify({ detail: "Gate blocked" }), { status: 409 });
    });

    // Seed factory/m-ok inside the bare mirror so push from mirror -> hostRepo succeeds
    const mirrorDir = path.join(
      resolveSandboxWorkspaceHostRoot(),
      "repo-mirrors",
      foundByProj!.mirror_rel_path,
    );
    await runHostGit([`--git-dir=${mirrorDir}`, "update-ref", "refs/heads/factory/m-ok", c1]);

    const pushRes = await pushVerifiedBranchToHostRepo({
      missionId: "m-ok",
      projectId: "proj-svc",
      branchName: "factory/m-ok",
      forceUpdate: true,
    });
    expect(pushRes.status).toBe(200);
    expect(pushRes.data.host_pushed).toBe(true);
    expect(pushRes.data.host_push_confirmed).toBe(true);
    expect(pushRes.data.audit_event_type).toBe("LOCAL_GIT_BRANCH_PUSHED");
    expect(confirmCalls).toContainEqual(
      expect.objectContaining({
        branch_name: "factory/m-ok",
        pushed_commit: c1,
        version_id: "ver-prep-1",
        host_pushed: true,
      }),
    );
    expect(
      await runHostGit(["-C", hostRepo, "rev-parse", "refs/heads/factory/m-ok"]),
    ).toBe(c1);
    // Dirty working tree file remains untouched!
    expect(fs.readFileSync(path.join(hostRepo, "index.ts"), "utf-8")).toBe("// UNCOMMITTED\n");

    // Upstream 409 propagates cleanly
    const blockedRes = await pushVerifiedBranchToHostRepo({
      missionId: "m-blocked",
      projectId: "proj-svc",
    });
    expect(blockedRes.status).toBe(409);

    // Checked-out target branch guard rejects with 409 and reports host_pushed=false
    fs.writeFileSync(path.join(hostRepo, "index.ts"), "export const v = 1;\n", "utf-8");
    await runHostGit(["-C", hostRepo, "checkout", "factory/m-ok"]);
    await expect(
      pushVerifiedBranchToHostRepo({
        missionId: "m-ok",
        projectId: "proj-svc",
        branchName: "factory/m-ok",
      }),
    ).rejects.toThrow(/currently checked out/);
    expect(confirmCalls).toContainEqual(
      expect.objectContaining({
        branch_name: "factory/m-ok",
        pushed_commit: c1,
        host_pushed: false,
        failure_reason: expect.stringContaining("currently checked out"),
      }),
    );
    await runHostGit(["-C", hostRepo, "checkout", "main"]);

    // 3. Exercise bind/route.ts, sync/route.ts, and push-branch/route.ts POST handlers
    const bindReqOk = new Request("http://localhost/api/local/git-bridge/bind", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ host_path: hostRepo, project_id: "proj-svc" }),
    });
    expect((await bindPost(bindReqOk)).status).toBe(200);

    const bindReqMissing = new Request("http://localhost/api/local/git-bridge/bind", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    expect((await bindPost(bindReqMissing)).status).toBe(400);

    const bindReqBadJson = new Request("http://localhost/api/local/git-bridge/bind", {
      method: "POST",
      body: "not-json",
    });
    expect((await bindPost(bindReqBadJson)).status).toBe(400);

    const bindReqBadPath = new Request("http://localhost/api/local/git-bridge/bind", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ host_path: "relative/nope" }),
    });
    expect((await bindPost(bindReqBadPath)).status).toBe(400);

    const syncReqOk = new Request("http://localhost/api/local/git-bridge/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: "proj-svc" }),
    });
    expect((await syncPost(syncReqOk)).status).toBe(200);

    const syncReq404 = new Request("http://localhost/api/local/git-bridge/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: "missing-proj" }),
    });
    expect((await syncPost(syncReq404)).status).toBe(404);

    const syncReqBadJson = new Request("http://localhost/api/local/git-bridge/sync", {
      method: "POST",
      body: "{bad",
    });
    expect((await syncPost(syncReqBadJson)).status).toBe(400);

    const pushReqOk = new Request("http://localhost/api/local/git-bridge/push-branch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        mission_id: "m-ok",
        project_id: "proj-svc",
        branch_name: "factory/m-ok",
        force_update: true,
      }),
    });
    expect((await pushBranchPost(pushReqOk)).status).toBe(200);

    const pushReqMissing = new Request("http://localhost/api/local/git-bridge/push-branch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({}),
    });
    expect((await pushBranchPost(pushReqMissing)).status).toBe(400);

    const pushReqBadBranch = new Request("http://localhost/api/local/git-bridge/push-branch", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mission_id: "m-ok", branch_name: "main" }),
    });
    expect((await pushBranchPost(pushReqBadBranch)).status).toBe(400);

    const pushReqBadJson = new Request("http://localhost/api/local/git-bridge/push-branch", {
      method: "POST",
      body: "{bad",
    });
    expect((await pushBranchPost(pushReqBadJson)).status).toBe(400);

    // Unauthorized guard across all 3 routes
    sessionMock.requireOperatorRequestSessionAsync.mockResolvedValue(
      NextResponse.json({ detail: "Unauthorized" }, { status: 401 }),
    );
    expect(
      (await bindPost(new Request("http://localhost/api/local/git-bridge/bind", { method: "POST" })))
        .status,
    ).toBe(401);
    expect(
      (await syncPost(new Request("http://localhost/api/local/git-bridge/sync", { method: "POST" })))
        .status,
    ).toBe(401);
    expect(
      (
        await pushBranchPost(
          new Request("http://localhost/api/local/git-bridge/push-branch", { method: "POST" }),
        )
      ).status,
    ).toBe(401);

    expect(fetchSpy).toHaveBeenCalled();
  }, 20_000);

  it("handles missing or failing confirm endpoint gracefully without losing host push status", async () => {
    const hostRepo = path.join(tempRoot, "my-confirm-fallback");
    const c1 = initTempGitRepo(hostRepo);
    await bindAndSyncHostRepo({
      hostPath: hostRepo,
      projectId: "proj-confirm",
      displayName: "Confirm Fallback",
    });
    const bound = findBoundRepoEntry({ projectId: "proj-confirm" });
    expect(bound).not.toBeNull();

    const mirrorDir = path.join(
      resolveSandboxWorkspaceHostRoot(),
      "repo-mirrors",
      bound!.mirror_rel_path,
    );
    await runHostGit([`--git-dir=${mirrorDir}`, "update-ref", "refs/heads/factory/m-cf", c1]);

    process.env.INTERNAL_SERVICE_API_KEY = "internal-secret";
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/push-local-branch/confirm")) {
        return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
      }
      return new Response(
        JSON.stringify({
          project_id: "proj-confirm",
          binding_id: bound?.binding_id,
          branch_name: "factory/m-cf",
          pushed_commit: c1,
          audit_event_type: "MIRROR_BRANCH_PREPARED",
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    const res = await pushVerifiedBranchToHostRepo({
      missionId: "m-cf",
      projectId: "proj-confirm",
      branchName: "factory/m-cf",
    });
    expect(res.status).toBe(200);
    expect(res.data.host_pushed).toBe(true);
    expect(res.data.host_push_confirmed).toBe(false);
    expect(res.data.audit_event_type).toBe("MIRROR_BRANCH_PREPARED");
    expect(warnSpy).toHaveBeenCalled();
  }, 20_000);

  it("serializes concurrent bindAndSyncHostRepo registry updates without dropping entries", async () => {
    const repoA = path.join(tempRoot, "concurrent-a");
    const repoB = path.join(tempRoot, "concurrent-b");
    initTempGitRepo(repoA);
    initTempGitRepo(repoB);

    await Promise.all([
      bindAndSyncHostRepo({ hostPath: repoA, projectId: "proj-a", displayName: "Repo A" }),
      bindAndSyncHostRepo({ hostPath: repoB, projectId: "proj-b", displayName: "Repo B" }),
    ]);

    expect(findBoundRepoEntry({ projectId: "proj-a" })).not.toBeNull();
    expect(findBoundRepoEntry({ projectId: "proj-b" })).not.toBeNull();
  }, 20_000);

  it("rejects symlinked bound repo paths and sanitizes git push failure messages", async () => {
    const hostRepo = path.join(tempRoot, "push-sanitize");
    const c1 = initTempGitRepo(hostRepo);
    await bindAndSyncHostRepo({
      hostPath: hostRepo,
      projectId: "proj-san",
      displayName: "Sanitize Repo",
    });
    const bound = findBoundRepoEntry({ projectId: "proj-san" });
    expect(bound).not.toBeNull();

    process.env.INTERNAL_SERVICE_API_KEY = "internal-secret";
    const warnSpy = vi.spyOn(console, "warn").mockImplementation(() => undefined);
    const confirmBodies: Array<Record<string, unknown>> = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/push-local-branch/confirm")) {
        confirmBodies.push(JSON.parse(String(init?.body || "{}")) as Record<string, unknown>);
        return new Response(JSON.stringify({ confirmed: false }), { status: 200 });
      }
      return new Response(
        JSON.stringify({
          project_id: "proj-san",
          binding_id: bound?.binding_id,
          branch_name: "factory/m-missing",
          pushed_commit: c1,
        }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });

    // Missing ref in mirror triggers git push failure — HTTP 409 must not leak local filesystem paths
    let caught: HostGitBridgeError | null = null;
    try {
      await pushVerifiedBranchToHostRepo({
        missionId: "m-missing",
        projectId: "proj-san",
        branchName: "factory/m-missing",
      });
    } catch (err) {
      caught = err as HostGitBridgeError;
    }
    expect(caught).toBeInstanceOf(HostGitBridgeError);
    expect(caught?.status).toBe(409);
    expect(caught?.message).not.toContain(tempRoot);
    expect(warnSpy).toHaveBeenCalledWith(expect.stringContaining("git push failed detail"));

    // Symlink check rejects symlinked bound host_repo_realpath
    const lstatSpy = vi.spyOn(fs, "lstatSync").mockReturnValueOnce({
      isSymbolicLink: () => true,
      isDirectory: () => false,
    } as fs.Stats);
    await expect(
      pushVerifiedBranchToHostRepo({
        missionId: "m-missing",
        projectId: "proj-san",
        branchName: "factory/m-missing",
      }),
    ).rejects.toMatchObject({ status: 400 });
    lstatSpy.mockRestore();
  }, 20_000);
});

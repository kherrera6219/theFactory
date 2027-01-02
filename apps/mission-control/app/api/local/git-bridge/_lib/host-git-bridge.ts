import { execFile } from "node:child_process";
import { createHash, randomUUID } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { promisify } from "node:util";

import {
  fetchUpstreamWithTimeout,
  HEAVY_UPSTREAM_TIMEOUT_MS,
} from "../../../../lib/server/upstream-fetch";
import { branchLooksValid } from "../../../repo/shared";

export class HostGitBridgeError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "HostGitBridgeError";
    this.status = status;
  }
}

export type BoundHostRepoEntry = {
  binding_id: string;
  project_id: string;
  host_repo_realpath: string;
  mirror_rel_path: string;
  default_branch: string;
  bound_at: string;
  last_synced_commit?: string;
};

type BoundReposFile = {
  schema_version: "bound_host_repos.v1";
  bindings: Record<string, BoundHostRepoEntry>;
};

const SAFE_FACTORY_PUSH_BRANCH_RE =
  /^factory\/(?:sprint-[a-z0-9][a-z0-9._-]{0,48}\/)?[a-z0-9][a-z0-9._-]{0,80}$/;
const SAFE_PROJECT_SLUG_RE = /[^a-zA-Z0-9._-]+/g;
const GIT_TIMEOUT_MS = 45_000;
const GIT_MAX_BUFFER_BYTES = 10 * 1024 * 1024;
const execFileAsync = promisify(execFile);

const HARDENED_GIT_FLAGS = [
  "-c",
  "core.hooksPath=/dev/null",
  "-c",
  "protocol.ext.allow=never",
  "-c",
  "core.fsmonitor=false",
  "-c",
  "core.pager=cat",
  "-c",
  "diff.external=",
  "-c",
  "core.sshCommand=/bin/false",
  "-c",
  "filter.lfs.clean=",
  "-c",
  "filter.lfs.smudge=",
  "-c",
  "filter.lfs.process=",
  "-c",
  "uploadpack.packObjectsHook=",
  "-c",
  "core.gitProxy=",
  "-c",
  "core.alternateRefsCommand=",
];

export function orchestratorInternalBaseUrl(): string {
  return process.env.ORCHESTRATOR_INTERNAL_BASE_URL?.trim() || "http://localhost:8101";
}

export function internalServiceApiKey(): string {
  return process.env.INTERNAL_SERVICE_API_KEY?.trim() || "";
}

function isPosixPathOnPlatform(value: string, platform: NodeJS.Platform): boolean {
  if (platform !== "win32") return false;
  const trimmed = value.trim();
  return trimmed.startsWith("/") && !trimmed.startsWith("//");
}

export function resolveSandboxWorkspaceHostRoot(
  platform: NodeJS.Platform = process.platform,
  env: Record<string, string | undefined> = process.env,
): string {
  const pathMod = platform === "win32" ? path.win32 : path.posix;
  const configured = env.SANDBOX_WORKSPACE_HOST_ROOT?.trim();
  const droppedPosixOnWindows =
    Boolean(configured) && isPosixPathOnPlatform(configured!, platform);
  if (configured && !droppedPosixOnWindows) {
    return pathMod.resolve(configured);
  }
  if (droppedPosixOnWindows) {
    console.warn(
      "[host-git-bridge] Ignoring POSIX SANDBOX_WORKSPACE_HOST_ROOT on Windows; resolving to explicit Windows data directory instead.",
    );
  }
  const explicitDataDir = env.THEFACTORY_DATA_DIR?.trim();
  if (explicitDataDir && !isPosixPathOnPlatform(explicitDataDir, platform)) {
    return pathMod.join(pathMod.resolve(explicitDataDir), "sandbox-workspace");
  }
  const appData = env.APPDATA?.trim();
  if (platform === "win32" && appData && !isPosixPathOnPlatform(appData, platform)) {
    return pathMod.join(pathMod.resolve(appData), "theFactory");
  }
  if (droppedPosixOnWindows) {
    throw new HostGitBridgeError(
      409,
      "SANDBOX_WORKSPACE_HOST_ROOT is a POSIX path on Windows and no Windows data directory (THEFACTORY_DATA_DIR or APPDATA) is configured.",
    );
  }
  return path.resolve(process.cwd(), "..", "..", ".sandbox-workspace");
}

export function resolveBoundReposRegistryPath(): string {
  const explicit = process.env.BOUND_REPOS_REGISTRY_PATH?.trim();
  if (explicit) {
    return path.resolve(explicit);
  }
  const vaultData = process.env.VAULT_DATA_PATH?.trim();
  if (vaultData) {
    return path.join(path.dirname(path.resolve(vaultData)), "bound-repos.json");
  }
  return path.join(resolveSandboxWorkspaceHostRoot(), "bound-repos.json");
}

/** What Git needs to run. Everything else, API keys included, stays out of its environment. */
const GIT_ENV_ALLOWLIST = [
  "PATH", "PATHEXT", "SystemRoot", "windir", "SystemDrive", "ComSpec",
  "HOME", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
  "ProgramData", "ProgramFiles", "ProgramFiles(x86)", "XDG_CONFIG_HOME",
  "TEMP", "TMP", "TMPDIR", "LANG", "LC_ALL",
] as const;

/**
 * Environment for Git and for any hook it starts. A push runs the operator's own server-side
 * hooks, which may enforce their rules, so those still run; they just cannot read our secrets.
 */
function sanitizedGitEnv(): NodeJS.ProcessEnv {
  const inherited = Object.fromEntries(
    GIT_ENV_ALLOWLIST.filter((name) => process.env[name] !== undefined).map((name) => [
      name,
      process.env[name],
    ]),
  );
  return {
    ...inherited,
    NODE_ENV: process.env.NODE_ENV,
    GIT_TERMINAL_PROMPT: "0",
    GIT_CONFIG_NOSYSTEM: "1",
    GIT_CONFIG_GLOBAL: "/dev/null",
    GIT_AUTHOR_NAME: "theFactory",
    GIT_AUTHOR_EMAIL: "factory@local",
    GIT_COMMITTER_NAME: "theFactory",
    GIT_COMMITTER_EMAIL: "factory@local",
  };
}

export async function runHostGit(args: string[], cwd?: string): Promise<string> {
  const { stdout } = await execFileAsync("git", [...HARDENED_GIT_FLAGS, ...args], {
    cwd,
    env: sanitizedGitEnv(),
    encoding: "utf-8",
    timeout: GIT_TIMEOUT_MS,
    maxBuffer: GIT_MAX_BUFFER_BYTES,
    windowsHide: true,
  });
  return stdout.trim();
}

function normalizePathForCompare(target: string): string {
  const resolved = path.resolve(target);
  return process.platform === "win32" ? resolved.toLowerCase() : resolved;
}

function isPathWithinRoot(candidate: string, root: string): boolean {
  const normCandidate = normalizePathForCompare(candidate);
  const normRoot = normalizePathForCompare(root);
  const rel = path.relative(normRoot, normCandidate);
  return rel === "" || (!rel.startsWith("..") && !path.isAbsolute(rel));
}

function canonicalizeRoot(root: string): string {
  const resolved = path.resolve(root);
  try {
    return fs.realpathSync(resolved);
  } catch {
    return resolved;
  }
}

function sensitiveDeniedRoots(): string[] {
  const denied: string[] = [
    "/etc",
    "/proc",
    "/sys",
    "/dev",
    "/boot",
    "/sbin",
    "/usr/sbin",
    "/root",
    "/var/run",
    "/run",
  ];
  if (process.platform === "win32") {
    const systemDrive = (process.env.SystemDrive?.trim() || "C:").replace(/[\\/]+$/, "");
    const systemRoot = process.env.SystemRoot?.trim() || `${systemDrive}\\Windows`;
    denied.push(
      systemRoot,
      process.env.ProgramFiles?.trim() || `${systemDrive}\\Program Files`,
      process.env["ProgramFiles(x86)"]?.trim() || `${systemDrive}\\Program Files (x86)`,
      process.env.ProgramData?.trim() || `${systemDrive}\\ProgramData`,
      `${systemDrive}\\Recovery`,
      `${systemDrive}\\System Volume Information`,
    );
  }
  const home = os.homedir()?.trim();
  if (home) {
    denied.push(
      path.join(home, ".ssh"),
      path.join(home, ".aws"),
      path.join(home, ".gnupg"),
      path.join(home, ".kube"),
      path.join(home, ".docker"),
      path.join(home, ".azure"),
      path.join(home, ".config", "gcloud"),
    );
    if (process.platform === "win32") {
      denied.push(
        path.join(home, "AppData", "Roaming", "Microsoft", "Credentials"),
        path.join(home, "AppData", "Roaming", "Microsoft", "Protect"),
        path.join(home, "AppData", "Roaming", "Microsoft", "Crypto"),
        path.join(home, "AppData", "Local", "Microsoft", "Credentials"),
        path.join(home, "AppData", "Roaming", "gcloud"),
      );
    }
  }
  return denied;
}

export function resolveAllowedHostGitRoots(): string[] {
  const raw = process.env.GIT_BRIDGE_ALLOWED_ROOTS?.trim();
  if (!raw) {
    return [];
  }
  return raw
    .split(path.delimiter)
    .map((entry) => entry.trim())
    .filter((entry) => entry.length > 0 && path.isAbsolute(entry))
    .map((entry) => canonicalizeRoot(entry));
}

function assertHostRepoPathAllowed(realRepoPath: string): void {
  const resolved = path.resolve(realRepoPath);
  if (path.dirname(resolved) === resolved) {
    throw new HostGitBridgeError(
      403,
      "Filesystem root cannot be bound as a host Git repository.",
    );
  }
  for (const denied of sensitiveDeniedRoots()) {
    if (isPathWithinRoot(resolved, denied) || isPathWithinRoot(resolved, canonicalizeRoot(denied))) {
      throw new HostGitBridgeError(
        403,
        "Host repository path is inside a restricted system or credential directory.",
      );
    }
  }
  const allowedRoots = resolveAllowedHostGitRoots();
  if (allowedRoots.length > 0 && !allowedRoots.some((root) => isPathWithinRoot(resolved, root))) {
    throw new HostGitBridgeError(
      403,
      "Host repository path is outside GIT_BRIDGE_ALLOWED_ROOTS.",
    );
  }
}

export function validateFactoryPushBranch(branchName: string): string {
  const cleaned = branchName.trim();
  if (
    !cleaned ||
    cleaned.includes("..") ||
    cleaned.includes("//") ||
    cleaned.includes("@{") ||
    cleaned.endsWith(".lock") ||
    !SAFE_FACTORY_PUSH_BRANCH_RE.test(cleaned)
  ) {
    throw new HostGitBridgeError(
      400,
      `Target branch must match 'factory/<slug>' (received '${branchName}').`,
    );
  }
  return cleaned;
}

export async function validateAndInspectHostGitRepo(rawHostPath: string): Promise<{
  realRepoPath: string;
  detectedBranch: string;
  dirtyTreeDetected: boolean;
  headCommit: string;
}> {
  const trimmed = rawHostPath.trim();
  const isSingleSlashRootOnWin32 = process.platform === "win32" && /^[\\/]/.test(trimmed);
  if (
    !trimmed ||
    /[\r\n\0]/.test(trimmed) ||
    trimmed.startsWith("-") ||
    trimmed.startsWith("\\\\") ||
    trimmed.startsWith("//") ||
    isSingleSlashRootOnWin32 ||
    !path.isAbsolute(trimmed)
  ) {
    throw new HostGitBridgeError(
      400,
      "Host repository path must be a valid non-UNC absolute directory path.",
    );
  }
  const segments = trimmed.split(/[/\\]+/);
  if (segments.some((seg) => seg === "..")) {
    throw new HostGitBridgeError(400, "Host repository path must not contain '..' traversal.");
  }
  let realRepoPath: string;
  try {
    const stat = fs.lstatSync(trimmed);
    if (stat.isSymbolicLink() || !stat.isDirectory()) {
      throw new HostGitBridgeError(
        400,
        "Host repository path must be a real directory (symlinks rejected).",
      );
    }
    realRepoPath = fs.realpathSync(trimmed);
  } catch (err) {
    if (err instanceof HostGitBridgeError) throw err;
    throw new HostGitBridgeError(404, "Host repository directory does not exist.");
  }

  assertHostRepoPathAllowed(realRepoPath);

  try {
    await runHostGit(["-C", realRepoPath, "rev-parse", "--git-dir"]);
  } catch {
    throw new HostGitBridgeError(400, "Selected directory is not a valid Git repository.");
  }

  let headCommit = "";
  try {
    headCommit = await runHostGit(["-C", realRepoPath, "rev-parse", "HEAD"]);
  } catch {
    throw new HostGitBridgeError(
      400,
      "Host Git repository has no commits yet (create an initial commit before binding).",
    );
  }

  let detectedBranch = "main";
  try {
    const sym = await runHostGit(["-C", realRepoPath, "symbolic-ref", "--quiet", "--short", "HEAD"]);
    if (sym && branchLooksValid(sym)) {
      detectedBranch = sym;
    }
  } catch {
    // Detached HEAD; fall back to default "main" ref name for mirror tracking.
  }

  const porcelain = await runHostGit([
    "-C",
    realRepoPath,
    "--no-optional-locks",
    "status",
    "--porcelain",
  ]);
  return {
    realRepoPath,
    detectedBranch,
    dirtyTreeDetected: porcelain.length > 0,
    headCommit,
  };
}

export function loadBoundReposRegistry(): BoundReposFile {
  const regPath = resolveBoundReposRegistryPath();
  if (!fs.existsSync(regPath)) {
    return { schema_version: "bound_host_repos.v1", bindings: {} };
  }
  try {
    const parsed = JSON.parse(fs.readFileSync(regPath, "utf-8")) as BoundReposFile;
    if (parsed && typeof parsed.bindings === "object" && parsed.bindings !== null) {
      return parsed;
    }
  } catch {
    // Corrupted file fails closed to empty registry.
  }
  return { schema_version: "bound_host_repos.v1", bindings: {} };
}

let boundReposWriteChain: Promise<void> = Promise.resolve();

function saveBoundRepoEntry(entry: BoundHostRepoEntry): Promise<void> {
  const task = boundReposWriteChain.then(() => {
    const regPath = resolveBoundReposRegistryPath();
    fs.mkdirSync(path.dirname(regPath), { recursive: true });
    const current = loadBoundReposRegistry();
    current.bindings[entry.binding_id] = entry;
    const tmpPath = `${regPath}.tmp-${process.pid}-${randomUUID().slice(0, 8)}`;
    fs.writeFileSync(tmpPath, JSON.stringify(current, null, 2), { encoding: "utf-8", mode: 0o600 });
    fs.renameSync(tmpPath, regPath);
  });
  boundReposWriteChain = task.catch(() => undefined);
  return task;
}

export function findBoundRepoEntry(params: {
  bindingId?: string;
  projectId?: string;
}): BoundHostRepoEntry | null {
  const registry = loadBoundReposRegistry();
  if (params.bindingId && registry.bindings[params.bindingId]) {
    return registry.bindings[params.bindingId];
  }
  if (params.projectId) {
    const match = Object.values(registry.bindings).find(
      (item) => item.project_id === params.projectId,
    );
    if (match) return match;
  }
  return null;
}

function mirrorPathsForBinding(bindingId: string): {
  mirrorRelPath: string;
  mirrorHostDir: string;
} {
  const safeId = bindingId.replace(SAFE_PROJECT_SLUG_RE, "-").replace(/^-+|-+$/g, "");
  if (!safeId) {
    throw new HostGitBridgeError(400, "Invalid binding identifier.");
  }
  const mirrorRelPath = `${safeId}.git`;
  const mirrorsRoot = path.join(resolveSandboxWorkspaceHostRoot(), "repo-mirrors");
  fs.mkdirSync(mirrorsRoot, { recursive: true });
  const mirrorHostDir = path.resolve(mirrorsRoot, mirrorRelPath);
  const rel = path.relative(mirrorsRoot, mirrorHostDir);
  if (rel.startsWith("..") || path.isAbsolute(rel)) {
    throw new HostGitBridgeError(400, "Mirror path escapes repo-mirrors root.");
  }
  return { mirrorRelPath, mirrorHostDir };
}

async function isDetachedHead(repoPath: string): Promise<boolean> {
  try {
    await runHostGit(["-C", repoPath, "symbolic-ref", "--quiet", "HEAD"]);
    return false;
  } catch {
    return true;
  }
}

/** True when this server runs in a container with no operator folders made available to it. */
export function hostFoldersUnavailable(): boolean {
  if (!fs.existsSync("/.dockerenv")) {
    return false;
  }
  return !resolveAllowedHostGitRoots().some((root) => fs.existsSync(root));
}

export const HOST_FOLDERS_UNAVAILABLE_DETAIL =
  "Mission Control is running in Docker, so it cannot read folders on this computer. " +
  "Bind the repository from the desktop app, or mount its folder and set GIT_BRIDGE_ALLOWED_ROOTS.";

async function fetchHostCommitsIntoBareMirror(params: {
  realRepoPath: string;
  mirrorHostDir: string;
  branch: string;
  /** Set when nobody asked for this branch by name, so a detached HEAD may stand in for it. */
  allowDetachedHead: boolean;
}): Promise<string> {
  if (!fs.existsSync(path.join(params.mirrorHostDir, "HEAD"))) {
    fs.mkdirSync(params.mirrorHostDir, { recursive: true });
    await runHostGit(["init", "--bare", params.mirrorHostDir]);
    await runHostGit([`--git-dir=${params.mirrorHostDir}`, "config", "core.hooksPath", "/dev/null"]);
    await runHostGit([`--git-dir=${params.mirrorHostDir}`, "config", "gc.auto", "0"]);
  }

  try {
    await runHostGit([
      `--git-dir=${params.mirrorHostDir}`,
      "fetch",
      "--prune",
      "--no-tags",
      params.realRepoPath,
      `+refs/heads/${params.branch}:refs/heads/${params.branch}`,
    ]);
  } catch (err) {
    const branchExists = await runHostGit([
      "-C",
      params.realRepoPath,
      "rev-parse",
      "--verify",
      "--quiet",
      `refs/heads/${params.branch}`,
    ]).then(
      () => true,
      () => false,
    );
    if (branchExists) {
      throw err;
    }
    if (!params.allowDetachedHead || !(await isDetachedHead(params.realRepoPath))) {
      throw new HostGitBridgeError(400, `Branch '${params.branch}' does not exist in this repository.`);
    }
    await runHostGit([
      `--git-dir=${params.mirrorHostDir}`,
      "fetch",
      "--no-tags",
      params.realRepoPath,
      `+HEAD:refs/heads/${params.branch}`,
    ]);
  }
  await runHostGit([
    `--git-dir=${params.mirrorHostDir}`,
    "symbolic-ref",
    "HEAD",
    `refs/heads/${params.branch}`,
  ]);
  // Automatic packing is off for this mirror, so pack here once enough loose data builds up.
  await runHostGit([
    "-c", "gc.auto=2000", "-c", "gc.autoDetach=false",
    `--git-dir=${params.mirrorHostDir}`, "gc", "--auto",
  ]).catch(() => undefined);
  return runHostGit([`--git-dir=${params.mirrorHostDir}`, "rev-parse", `refs/heads/${params.branch}`]);
}

export async function bindAndSyncHostRepo(params: {
  hostPath: string;
  projectId?: string;
  displayName?: string;
  branch?: string;
  subdirectory?: string;
}): Promise<{ status: number; data: Record<string, unknown> }> {
  if (hostFoldersUnavailable()) {
    throw new HostGitBridgeError(409, HOST_FOLDERS_UNAVAILABLE_DETAIL);
  }
  const inspected = await validateAndInspectHostGitRepo(params.hostPath);
  const baseName = path.basename(inspected.realRepoPath) || "local-repo";
  const rawProjectId = (params.projectId || params.displayName || baseName)
    .trim()
    .toLowerCase()
    .replace(SAFE_PROJECT_SLUG_RE, "-")
    .replace(/^-+|-+$/g, "");
  const projectId = rawProjectId.slice(0, 80) || "local-project";
  const targetBranch = params.branch?.trim() || inspected.detectedBranch;
  if (!branchLooksValid(targetBranch)) {
    throw new HostGitBridgeError(400, "Invalid Git branch name.");
  }

  const pathDigest = createHash("sha256").update(inspected.realRepoPath).digest("hex").slice(0, 12);
  const existing = findBoundRepoEntry({ projectId });
  const bindingId = existing?.binding_id || `bind-${projectId.slice(0, 32)}-${pathDigest}`;
  const { mirrorRelPath, mirrorHostDir } = mirrorPathsForBinding(bindingId);
  const syncedCommit = await fetchHostCommitsIntoBareMirror({
    realRepoPath: inspected.realRepoPath,
    mirrorHostDir,
    branch: targetBranch,
    allowDetachedHead: !params.branch?.trim() || targetBranch === existing?.default_branch,
  });

  const entry: BoundHostRepoEntry = {
    binding_id: bindingId,
    project_id: projectId,
    host_repo_realpath: inspected.realRepoPath,
    mirror_rel_path: mirrorRelPath,
    default_branch: targetBranch,
    bound_at: existing?.bound_at || new Date().toISOString(),
    last_synced_commit: syncedCommit,
  };
  await saveBoundRepoEntry(entry);

  const apiKey = internalServiceApiKey();
  if (!apiKey) {
    return {
      status: 200,
      data: {
        binding: entry,
        dirty_tree_detected: inspected.dirtyTreeDetected,
        synced_commit: syncedCommit,
        offline_mirror_only: true,
      },
    };
  }

  const upstream = await fetchUpstreamWithTimeout(
    `${orchestratorInternalBaseUrl()}/internal/workspaces/bind-mirror`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-api-key": apiKey },
      body: JSON.stringify({
        project_id: projectId,
        binding_id: bindingId,
        mirror_rel_path: mirrorRelPath,
        display_path: baseName,
        display_name: params.displayName?.trim() || baseName,
        default_branch: targetBranch,
        dirty_tree_detected: inspected.dirtyTreeDetected,
        subdirectory: params.subdirectory || "/",
      }),
      cache: "no-store",
      timeoutMs: HEAVY_UPSTREAM_TIMEOUT_MS,
    },
  );
  const parsed = (await upstream.json().catch(() => ({}))) as Record<string, unknown>;
  return { status: upstream.status, data: parsed };
}

async function reportHostPushOutcome(params: {
  apiKey: string;
  missionId: string;
  branchName: string;
  pushedCommit: string;
  bindingId: string;
  versionId?: string;
  hostPushed: boolean;
  failureReason?: string;
}): Promise<{ confirmed: boolean; status: number }> {
  const url = `${orchestratorInternalBaseUrl()}/missions/${encodeURIComponent(params.missionId)}/push-local-branch/confirm`;
  try {
    const resp = await fetchUpstreamWithTimeout(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-api-key": params.apiKey },
      body: JSON.stringify({
        branch_name: params.branchName,
        pushed_commit: params.pushedCommit,
        binding_id: params.bindingId,
        ...(params.versionId ? { version_id: params.versionId } : {}),
        host_pushed: params.hostPushed,
        ...(params.failureReason ? { failure_reason: params.failureReason.slice(0, 300) } : {}),
      }),
      cache: "no-store",
      timeoutMs: HEAVY_UPSTREAM_TIMEOUT_MS,
    });
    if (!resp.ok) {
      console.warn(
        `[host-git-bridge] push confirmation endpoint returned HTTP ${resp.status} for mission=${params.missionId} branch=${params.branchName} host_pushed=${params.hostPushed}`,
      );
      return { confirmed: false, status: resp.status };
    }
    return { confirmed: true, status: resp.status };
  } catch (err) {
    console.warn(
      `[host-git-bridge] failed to report host push outcome for mission=${params.missionId} branch=${params.branchName}: ${err instanceof Error ? err.message : String(err)}`,
    );
    return { confirmed: false, status: 0 };
  }
}

export async function pushVerifiedBranchToHostRepo(params: {
  missionId: string;
  projectId?: string;
  bindingId?: string;
  branchName?: string;
  forceUpdate?: boolean;
}): Promise<{ status: number; data: Record<string, unknown> }> {
  const apiKey = internalServiceApiKey();
  if (!apiKey) {
    throw new HostGitBridgeError(503, "INTERNAL_SERVICE_API_KEY is not configured.");
  }
  const safeSlug = params.missionId
    .trim()
    .toLowerCase()
    .replace(/[^a-z0-9._-]+/g, "-")
    .replace(/^-+|-+$/g, "");
  const requestedBranch = params.branchName?.trim()
    ? params.branchName.trim()
    : `factory/${safeSlug || "delivery"}`;
  const validatedBranch = validateFactoryPushBranch(requestedBranch);

  const upstream = await fetchUpstreamWithTimeout(
    `${orchestratorInternalBaseUrl()}/missions/${encodeURIComponent(params.missionId)}/push-local-branch`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json", "x-api-key": apiKey },
      body: JSON.stringify({
        branch_name: validatedBranch,
        force_update: Boolean(params.forceUpdate),
      }),
      cache: "no-store",
      timeoutMs: HEAVY_UPSTREAM_TIMEOUT_MS,
    },
  );
  const gateData = (await upstream.json().catch(() => ({}))) as Record<string, unknown>;
  if (!upstream.ok) {
    return { status: upstream.status, data: gateData };
  }

  const resolvedBindingId =
    typeof gateData.binding_id === "string" ? gateData.binding_id : params.bindingId;
  const resolvedProjectId =
    typeof gateData.project_id === "string" ? gateData.project_id : params.projectId;
  const pushedCommit =
    typeof gateData.pushed_commit === "string" ? gateData.pushed_commit : "";
  const preparedVersionId =
    typeof gateData.version_id === "string" ? gateData.version_id : undefined;
  const reportFailure = async (reason: string) => {
    console.warn(
      `[host-git-bridge] host git push failed for mission=${params.missionId} branch=${validatedBranch}: ${reason}`,
    );
    if (resolvedBindingId && pushedCommit) {
      await reportHostPushOutcome({
        apiKey,
        missionId: params.missionId,
        branchName: validatedBranch,
        pushedCommit,
        bindingId: resolvedBindingId,
        versionId: preparedVersionId,
        hostPushed: false,
        failureReason: reason,
      });
    }
  };

  const bound = findBoundRepoEntry({
    bindingId: resolvedBindingId,
    projectId: resolvedProjectId,
  });
  if (!bound) {
    const reason = "No operator-registered local host repository found for this project binding.";
    await reportFailure(reason);
    throw new HostGitBridgeError(404, reason);
  }
  let realRepoPath: string;
  try {
    const stat = fs.lstatSync(bound.host_repo_realpath);
    if (stat.isSymbolicLink() || !stat.isDirectory()) {
      const reason = "Bound host repository path must be a real directory (symlinks rejected).";
      await reportFailure(reason);
      throw new HostGitBridgeError(400, reason);
    }
    realRepoPath = fs.realpathSync(bound.host_repo_realpath);
  } catch (err) {
    if (err instanceof HostGitBridgeError) throw err;
    const reason = "Bound host repository path is no longer present on disk.";
    await reportFailure(reason);
    throw new HostGitBridgeError(404, reason);
  }
  assertHostRepoPathAllowed(realRepoPath);

  let checkedOutBranch = "";
  try {
    checkedOutBranch = await runHostGit([
      "-C",
      realRepoPath,
      "symbolic-ref",
      "--quiet",
      "--short",
      "HEAD",
    ]);
  } catch {
    checkedOutBranch = "";
  }
  if (checkedOutBranch === validatedBranch) {
    const reason = `Branch '${validatedBranch}' is currently checked out in your local repo; switch branches first so your working tree stays untouched.`;
    await reportFailure(reason);
    throw new HostGitBridgeError(409, reason);
  }

  const { mirrorHostDir } = mirrorPathsForBinding(bound.binding_id);
  const refspec = `${params.forceUpdate ? "+" : ""}refs/heads/${validatedBranch}:refs/heads/${validatedBranch}`;
  try {
    await runHostGit([
      `--git-dir=${mirrorHostDir}`,
      "push",
      "--no-verify",
      realRepoPath,
      refspec,
    ]);
  } catch (err) {
    console.warn(
      `[host-git-bridge] git push failed detail for mission=${params.missionId} branch=${validatedBranch}: ${err instanceof Error ? err.message : String(err)}`,
    );
    const reason = "Local branch push rejected by the host repository. Check server logs for details.";
    await reportFailure(reason);
    throw new HostGitBridgeError(409, reason);
  }

  const confirmation = pushedCommit
    ? await reportHostPushOutcome({
        apiKey,
        missionId: params.missionId,
        branchName: validatedBranch,
        pushedCommit,
        bindingId: bound.binding_id,
        versionId: preparedVersionId,
        hostPushed: true,
      })
    : { confirmed: false, status: 0 };

  return {
    status: 200,
    data: {
      ...gateData,
      host_pushed: true,
      host_push_confirmed: confirmation.confirmed,
      audit_event_type: confirmation.confirmed
        ? "LOCAL_GIT_BRANCH_PUSHED"
        : (gateData.audit_event_type ?? "MIRROR_BRANCH_PREPARED"),
      host_repo_name: path.basename(realRepoPath),
    },
  };
}

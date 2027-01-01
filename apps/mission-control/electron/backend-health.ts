import fs from "fs";
import path from "path";
import { app, dialog, shell } from "electron";

import { desktopTlsMounts } from "./tls-certs";
import {
  backfillMissingEnvSecrets,
  generateEnvFile,
  releaseModelDefaults,
  upsertEnvValues,
  type LlmProviderKeys,
} from "./env-generator";
import { resolveDesktopAdminKey, userDataEnvPath } from "./preview-auth";
import type { TrayController } from "./tray";
import {
  STARTUP_STEPS,
  formatBytes,
  formatThroughput,
  gatewayBaseUrl,
  imageTagForVersion,
  imagesToPull,
  localImageCandidates,
  parseEnvText,
  parsePullProgress,
  sandboxRetags,
  stackCommands,
  type PersistedRuntimeConfig,
  type StackPaths,
  type StartupStepId,
} from "./factory-stack";
import { EmbeddedWsl2MobyRuntime } from "./runtime-embedded-wsl2";
import { ExternalDockerDesktopRuntime } from "./runtime-external-docker";
import { loadRuntimeConfig, saveRuntimeConfig, type RuntimeProvider } from "./runtime-provider";
import type { StatusUpdate } from "./starting-preload";

const GATEWAY_READYZ_URL =
  process.env.MISSION_CONTROL_GATEWAY_READYZ_URL?.trim() || "http://localhost:8100/readyz";
// A first start downloads ~15 images; give services this long to turn healthy
// once they are running before offering the manual retry/quit dialog.
const BACKEND_STARTUP_TIMEOUT_MS = 20 * 60 * 1000;
export const HEALTH_POLL_MS = 15_000;
const DOCKER_DESKTOP_URL = "https://docs.docker.com/desktop/setup/install/windows-install/";

type RunResult = { code: number | null; output: string };
type DockerState = "ready" | "not-running" | "missing";

function activeRuntimeConfig(): PersistedRuntimeConfig {
  return loadRuntimeConfig(app.getPath("userData"));
}

function embeddedEngineBundlePath(): string {
  return path.join(resourcesDeployDir(), "..", "engine", "rootfs.tar.gz");
}

/** Digest shipped beside the image as `rootfs.tar.gz.sha256`, in `sha256sum` format. */
function readEmbeddedEngineDigest(bundlePath: string): string | undefined {
  try {
    const digest = fs.readFileSync(`${bundlePath}.sha256`, "utf-8").trim().split(/\s+/)[0];
    return /^[0-9a-f]{64}$/i.test(digest) ? digest.toLowerCase() : undefined;
  } catch {
    return undefined;
  }
}

/** The embedded engine can only be selected when this install carries a verifiable image. */
export function isEmbeddedEngineAvailable(): boolean {
  const bundlePath = embeddedEngineBundlePath();
  return fs.existsSync(bundlePath) && readEmbeddedEngineDigest(bundlePath) !== undefined;
}

export function resolveActiveRuntimeProvider(): {
  provider: RuntimeProvider;
  config: PersistedRuntimeConfig;
} {
  const userData = app.getPath("userData");
  let config = loadRuntimeConfig(userData);
  if (config.runtimeKind === "embedded-wsl2") {
    if (!config.engineInstallId) {
      config = saveRuntimeConfig(userData, { runtimeKind: "embedded-wsl2" });
    }
    const localAppData = process.env.LOCALAPPDATA || userData;
    const engineDataRoot = path.join(localAppData, "theFactory", "Engine");
    const rootfsBundlePath = embeddedEngineBundlePath();
    return {
      provider: new EmbeddedWsl2MobyRuntime({
        engineInstallId: config.engineInstallId ?? "thefactory-engine-default",
        engineDataRoot,
        rootfsBundlePath: fs.existsSync(rootfsBundlePath) ? rootfsBundlePath : undefined,
        rootfsExpectedSha256: readEmbeddedEngineDigest(rootfsBundlePath),
      }),
      config,
    };
  }
  return { provider: new ExternalDockerDesktopRuntime(), config };
}

/** Runs `docker <args>` through the selected RuntimeProvider, streaming output lines. */
function runDocker(
  args: string[],
  onLine?: (line: string) => void,
  extraEnv?: Record<string, string>,
): Promise<RunResult> {
  const { provider } = resolveActiveRuntimeProvider();
  return provider.runDocker(args, onLine, extraEnv);
}

async function dockerState(): Promise<DockerState> {
  const { provider } = resolveActiveRuntimeProvider();
  const probe = await provider.probe();
  if (probe.ready) return "ready";
  return probe.state === "cli-missing" || probe.state === "wsl-missing" ? "missing" : "not-running";
}

/** process.resourcesPath/deploy in the packaged app, or the repo's deploy/ unpackaged. */
function resourcesDeployDir(): string {
  const packaged = process.resourcesPath ? path.join(process.resourcesPath, "deploy") : "";
  if (packaged && fs.existsSync(packaged)) {
    return packaged;
  }
  return path.join(app.getAppPath(), "..", "..", "deploy");
}

function stackPaths(): StackPaths {
  return { deployDir: resourcesDeployDir(), envPath: userDataEnvPath() };
}

function imageTag(): string {
  return imageTagForVersion(app.getVersion());
}

function gatewayReadyzUrl(): string {
  if (process.env.MISSION_CONTROL_GATEWAY_READYZ_URL?.trim()) return GATEWAY_READYZ_URL;
  const envPath = userDataEnvPath();
  if (!fs.existsSync(envPath)) return GATEWAY_READYZ_URL;
  return `${gatewayBaseUrl(parseEnvText(fs.readFileSync(envPath, "utf-8")))}/readyz`;
}

export async function isBackendReady(): Promise<boolean> {
  try {
    const response = await fetch(gatewayReadyzUrl(), { signal: AbortSignal.timeout(3_000) });
    return response.ok;
  } catch {
    return false;
  }
}

export type BackendHealthDeps = {
  logLine: (line: string) => void;
  getTray: () => TrayController | null;
  showStatusWindow: () => void;
  hideStatusWindow: () => void;
  resetStatus: () => void;
  report: (update: StatusUpdate) => void;
  stepReport: (step: StartupStepId, detail: string, fraction?: number, log?: string) => void;
  runFirstRunWizard: () => Promise<LlmProviderKeys>;
};

export type BackendHealthController = {
  ensureBackendReady(options: { interactive: boolean }): Promise<boolean>;
  stopFactory(): Promise<void>;
  pollHealth(): Promise<void>;
};

export function createBackendHealthController(deps: BackendHealthDeps): BackendHealthController {
  let pollInFlight = false;

  /** Operator decision: check and guide -- never install third-party software silently. */
  async function ensureDockerReady(): Promise<boolean> {
    const { provider } = resolveActiveRuntimeProvider();
    if (provider.kind === "embedded-wsl2") {
      for (;;) {
        deps.stepReport("docker", "Checking Embedded WSL 2 Engine…");
        const ok = await provider.provision((detail, frac) =>
          deps.stepReport("docker", detail, frac),
        );
        if (ok) {
          deps.stepReport("docker", "Embedded WSL 2 Engine is running.", 1);
          return true;
        }
        const probe = await provider.probe();
        deps.report({
          step: "docker",
          failed: true,
          detail: probe.detail,
          log: probe.remediation || probe.state,
        });
        const { response } = await dialog.showMessageBox({
          type: "warning",
          title: "Embedded WSL 2 Engine attention required",
          message: probe.detail,
          detail: probe.remediation || "Verify WSL 2 prerequisites and click Retry.",
          buttons: ["Retry", "Quit"],
          defaultId: 0,
          cancelId: 1,
          noLink: true,
        });
        if (response === 1) return false;
      }
    }

    for (;;) {
      deps.stepReport("docker", "Checking Docker Desktop…");
      const state = await dockerState();
      if (state === "ready") {
        deps.stepReport("docker", "Docker Desktop is running.", 1);
        return true;
      }
      const missing = state === "missing";
      deps.report({
        step: "docker",
        failed: true,
        detail: missing ? "Docker Desktop is not installed." : "Docker Desktop is not running.",
        log: missing ? "docker CLI not found on PATH" : "docker daemon did not answer",
      });
      const { response } = await dialog.showMessageBox({
        type: "warning",
        title: "Docker Desktop required",
        message: missing
          ? "theFactory runs on Docker Desktop, which is not installed."
          : "Docker Desktop is installed but not running.",
        detail: missing
          ? "Install Docker Desktop (with the WSL 2 backend), start it, then click Retry. " +
            "theFactory never installs third-party software for you."
          : "Start Docker Desktop and wait until it says it is running, then click Retry.",
        buttons: missing ? ["Get Docker Desktop", "Retry", "Quit"] : ["Retry", "Quit"],
        defaultId: 0,
        cancelId: missing ? 2 : 1,
        noLink: true,
      });
      if (missing && response === 0) {
        void shell.openExternal(DOCKER_DESKTOP_URL);
        continue;
      }
      if ((missing && response === 2) || (!missing && response === 1)) {
        return false;
      }
    }
  }

  /**
   * Returns a ready-to-use backend .env, running the first-run wizard only when
   * none exists. Values that must track the INSTALLED app, not the day of first
   * install, are refreshed on every start: the image tag (an upgraded app runs
   * the images released with it), the sandbox workspace path, and the TLS certs
   * (they live under the install directory, which an upgrade replaces).
   */
  async function ensureBackendConfigured(): Promise<string | null> {
    const { deployDir, envPath } = stackPaths();
    const templatePath = path.join(deployDir, "..", ".env.example");
    if (!fs.existsSync(envPath)) {
      if (!fs.existsSync(templatePath)) {
        deps.report({
          step: "configure",
          failed: true,
          detail: "Bundled configuration template is missing.",
          log: `.env.example not found at ${templatePath}`,
        });
        return null;
      }
      deps.stepReport("configure", "First run: choose an AI provider key…");
      deps.hideStatusWindow();
      const llmKeys = await deps.runFirstRunWizard();
      deps.showStatusWindow();
      generateEnvFile({ templatePath, outputEnvPath: envPath, llmKeys });
      deps.stepReport("configure", "Generated a private configuration with fresh secrets.", 0.5);
    }

    const tlsMounts = desktopTlsMounts(app.getPath("userData"));
    const { provider } = resolveActiveRuntimeProvider();
    const resolvedMounts = await provider.resolveHostMounts({
      userDataDir: app.getPath("userData"),
      deployDir,
      envPath,
      tlsMounts,
    });
    backfillMissingEnvSecrets(envPath);
    upsertEnvValues(envPath, {
      FACTORY_IMAGE_TAG: imageTag(),
      ...resolvedMounts.envOverrides,
      // Model defaults ship with the release; refresh them like the image tag.
      ...(fs.existsSync(templatePath) ? releaseModelDefaults(templatePath) : {}),
    });
    resolveDesktopAdminKey(deps.logLine);
    deps.stepReport("configure", "Configuration ready.", 1);
    return envPath;
  }

  /** Pulls each factory image not already present, counting them for the progress bar. */
  async function ensureImages(): Promise<boolean> {
    const tag = imageTag();
    const images = imagesToPull(tag);
    for (const [index, image] of images.entries()) {
      const fraction = index / images.length;
      const imgProgressText = `Image ${index + 1} of ${images.length}`;

      // 1. Check if exact published image is already present
      let present = await runDocker(["image", "inspect", "--format", "{{.Id}}", image]);

      // 2. Local cache detection: check candidate local / developer / pre-warmed tags
      if (present.code !== 0) {
        const candidates = localImageCandidates(image, tag);
        for (const candidate of candidates) {
          const candidateCheck = await runDocker(["image", "inspect", "--format", "{{.Id}}", candidate]);
          if (candidateCheck.code === 0) {
            await runDocker(["tag", candidate, image]);
            present = { code: 0, output: candidateCheck.output };
            deps.stepReport(
              "images",
              `${imgProgressText} pre-cached locally (${candidate}).`,
              fraction,
              `using local cache: ${candidate} -> ${image}`,
            );
            break;
          }
        }
      }

      if (present.code === 0) {
        deps.stepReport(
          "images",
          `${imgProgressText} already present.`,
          fraction,
          `present: ${image}`,
        );
        continue;
      }

      // 3. Download image with real-time throughput metrics
      deps.stepReport("images", `Downloading ${imgProgressText}…`, fraction, `pulling ${image}`);
      const downloadStartTime = Date.now();
      let lastBytes = 0;
      let lastTime = downloadStartTime;

      const pulled = await runDocker(["pull", image], (line) => {
        // Parse layer progress for real-time throughput
        const progress = parsePullProgress(line);
        if (progress && progress.totalBytes > 0) {
          const now = Date.now();
          const deltaSec = (now - lastTime) / 1000;
          if (deltaSec >= 0.5) {
            const deltaBytes = Math.max(0, progress.currentBytes - lastBytes);
            const bytesPerSec = deltaSec > 0 ? deltaBytes / deltaSec : 0;
            const currentThroughput = formatThroughput(bytesPerSec);
            const bytesProgress = `${formatBytes(progress.currentBytes)} / ${formatBytes(progress.totalBytes)}`;
            lastBytes = progress.currentBytes;
            lastTime = now;
            deps.report({
              step: "images",
              imageProgress: `${imgProgressText} (${Math.round((progress.currentBytes / progress.totalBytes) * 100)}%)`,
              throughput: currentThroughput,
              bytesProgress,
            });
          }
        }

        // Docker's per-layer progress is noisy; keep only milestone lines in the log view.
        if (/Pull complete|Downloaded newer|Status:|digest:|error/i.test(line)) {
          deps.report({ log: line });
        }
      });

      if (pulled.code !== 0) {
        deps.report({
          step: "images",
          failed: true,
          detail: `Could not download ${image}.`,
          log: pulled.output.trim().split("\n").slice(-3).join(" | "),
        });
        return false;
      }
    }

    for (const [source, local] of sandboxRetags(tag)) {
      await runDocker(["tag", source, local]);
    }
    deps.stepReport("images", `All ${images.length} images ready.`, 1);
    return true;
  }

  async function startFactoryStack(): Promise<boolean> {
    const adminKey = resolveDesktopAdminKey(deps.logLine);
    const dockerEnv = adminKey ? { MISSION_CONTROL_ADMIN_KEY: adminKey } : undefined;
    const { provider, config } = resolveActiveRuntimeProvider();
    const basePaths = stackPaths();
    const effectivePaths =
      provider.kind === "embedded-wsl2"
        ? (
            await provider.resolveHostMounts({
              userDataDir: app.getPath("userData"),
              deployDir: basePaths.deployDir,
              envPath: basePaths.envPath,
              tlsMounts: {},
            })
          ).stackPaths
        : basePaths;
    for (const argv of stackCommands("up", effectivePaths, imageTag(), config.topologyProfile)) {
      deps.stepReport("start", "Starting services…", 0.2, "docker compose up");
      const result = await runDocker(argv, (line) => deps.report({ log: line }), dockerEnv);
      if (result.code !== 0) {
        deps.report({
          step: "start",
          failed: true,
          detail: "Services failed to start. See the log below.",
        });
        return false;
      }
    }
    deps.stepReport("start", "Services started.", 1);
    const start = Date.now();
    while (Date.now() - start < BACKEND_STARTUP_TIMEOUT_MS) {
      if (await isBackendReady()) {
        deps.report({ step: "health", detail: "theFactory is ready.", progress: 100, log: "backend ready" });
        return true;
      }
      const waited = (Date.now() - start) / BACKEND_STARTUP_TIMEOUT_MS;
      deps.stepReport("health", "Waiting for services to report healthy…", Math.min(0.95, waited * 4));
      await new Promise((resolve) => setTimeout(resolve, 3_000));
    }
    deps.report({ step: "health", failed: true, detail: "Services did not become healthy in time." });
    return false;
  }

  return {
    async ensureBackendReady(options: { interactive: boolean }): Promise<boolean> {
      const tray = deps.getTray();
      if (await isBackendReady()) {
        tray?.setHealth("running");
        return true;
      }
      if (!app.isPackaged) {
        // A developer checkout runs its own stack (make up); the packaged images
        // for this version do not exist yet.
        await dialog.showMessageBox({
          type: "info",
          title: "Backend not running",
          message: "Start the development stack with `make up`, then relaunch.",
        });
        return false;
      }

      tray?.setBusy("Factory starting…");
      if (options.interactive) deps.showStatusWindow();
      deps.resetStatus();
      deps.report({ title: "Starting theFactory", steps: STARTUP_STEPS, progress: 0 });
      try {
        if (!(await ensureDockerReady())) return false;
        if (!(await ensureBackendConfigured())) return false;
        if (!(await ensureImages())) return false;
        if (!(await startFactoryStack())) return false;
        deps.getTray()?.setHealth("running");
        return true;
      } finally {
        deps.getTray()?.setBusy(null);
      }
    },

    async stopFactory(): Promise<void> {
      deps.getTray()?.setBusy("Stopping factory…");
      deps.logLine("stopping factory (containers kept, data kept)");
      const profile = activeRuntimeConfig().topologyProfile;
      for (const argv of stackCommands("stop", stackPaths(), imageTag(), profile)) {
        await runDocker(argv, (line) => deps.logLine(line));
      }
      deps.getTray()?.setBusy(null);
      deps.getTray()?.setHealth("stopped");
    },

    async pollHealth(): Promise<void> {
      const tray = deps.getTray();
      if (!tray || pollInFlight) return;
      pollInFlight = true;
      try {
        if (await isBackendReady()) {
          tray.setHealth("running");
          return;
        }
        const state = await dockerState();
        tray.setHealth(state === "ready" ? "stopped" : "unreachable");
      } finally {
        pollInFlight = false;
      }
    },
  };
}

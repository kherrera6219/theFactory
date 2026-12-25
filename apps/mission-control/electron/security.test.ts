// @vitest-environment node
import {
  mkdirSync,
  mkdtempSync,
  readFileSync,
  realpathSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import os from "node:os";
import path from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import {
  classifyNavigationUrl,
  resolveAllowedArtifactDir,
  resolveProtectedAdminKey,
  type SafeStorageLike,
} from "./security";

function mockSafeStorage(available = true): SafeStorageLike {
  return {
    isEncryptionAvailable: () => available,
    encryptString: (plainText: string) => Buffer.from(`enc:${plainText}`, "utf-8"),
    decryptString: (encrypted: Buffer) => {
      const text = encrypted.toString("utf-8");
      if (!text.startsWith("enc:")) throw new Error("bad blob");
      return text.slice(4);
    },
  };
}

describe("classifyNavigationUrl", () => {
  const appOrigin = "http://localhost:47631";

  it("allows only exact same-origin URLs inside the Electron window", () => {
    expect(classifyNavigationUrl("http://localhost:47631/chat?foo=bar", appOrigin)).toBe(
      "allow-internal",
    );
    expect(classifyNavigationUrl("http://localhost:47631/", appOrigin)).toBe("allow-internal");
  });

  it("denies same-origin navigation into /api/local/preview/ routes", () => {
    expect(
      classifyNavigationUrl(
        "http://localhost:47631/api/local/preview/abc/mission-1/index.html",
        appOrigin,
      ),
    ).toBe("deny");
    expect(
      classifyNavigationUrl(
        "http://localhost:47631//api//local///preview/abc/mission-1/index.html",
        appOrigin,
      ),
    ).toBe("deny");
  });

  it("blocks localhost prefix spoofing and different ports from internal navigation", () => {
    expect(classifyNavigationUrl("http://localhost.attacker.example/x", appOrigin)).toBe(
      "open-external",
    );
    expect(classifyNavigationUrl("http://localhost:9999/other", appOrigin)).toBe("open-external");
    expect(classifyNavigationUrl("https://github.com/kherrera6219/theFactory", appOrigin)).toBe(
      "open-external",
    );
  });

  it("denies dangerous schemes and malformed URLs", () => {
    expect(classifyNavigationUrl("file:///C:/Windows/win.ini", appOrigin)).toBe("deny");
    expect(classifyNavigationUrl("ms-msdt:/id PCWDiagnostic", appOrigin)).toBe("deny");
    expect(classifyNavigationUrl("search-ms:query=foo", appOrigin)).toBe("deny");
    expect(classifyNavigationUrl("javascript:alert(1)", appOrigin)).toBe("deny");
    expect(classifyNavigationUrl("data:text/html,<h1>hi</h1>", appOrigin)).toBe("deny");
    expect(classifyNavigationUrl("not-a-valid-url", appOrigin)).toBe("deny");
  });
});

describe("resolveProtectedAdminKey", () => {
  const tempDirs: string[] = [];
  const sampleKey = "a1b2c3d4".repeat(8);

  afterEach(() => {
    while (tempDirs.length > 0) {
      const dir = tempDirs.pop();
      if (dir) rmSync(dir, { recursive: true, force: true });
    }
  });

  function makeTempEnv(content: string): { userDataDir: string; envPath: string } {
    const userDataDir = mkdtempSync(path.join(os.tmpdir(), "tf-electron-sec-"));
    tempDirs.push(userDataDir);
    const envPath = path.join(userDataDir, "backend.env");
    writeFileSync(envPath, content, "utf-8");
    return { userDataDir, envPath };
  }

  it("migrates MISSION_CONTROL_ADMIN_KEY into safeStorage and scrubs backend.env", () => {
    const { userDataDir, envPath } = makeTempEnv(
      `POSTGRES_PASSWORD=keepme\r\nMISSION_CONTROL_ADMIN_KEY=${sampleKey}\r\nAPI_GATEWAY_HOST_PORT=8100\r\n`,
    );
    const cryptoBackend = mockSafeStorage(true);

    const first = resolveProtectedAdminKey({ userDataDir, envPath, cryptoBackend });
    expect(first).toEqual({ adminKey: sampleKey, migrated: true, protectedAtRest: true });

    const scrubbed = readFileSync(envPath, "utf-8");
    expect(scrubbed).not.toContain(sampleKey);
    expect(scrubbed).toContain("POSTGRES_PASSWORD=keepme");
    expect(scrubbed).toContain("API_GATEWAY_HOST_PORT=8100");
    expect(scrubbed).toMatch(/MISSION_CONTROL_ADMIN_KEY=\r?\n/);

    const second = resolveProtectedAdminKey({ userDataDir, envPath, cryptoBackend });
    expect(second).toEqual({ adminKey: sampleKey, migrated: false, protectedAtRest: true });
  });

  it("keeps key in backend.env when OS safeStorage is unavailable", () => {
    const { userDataDir, envPath } = makeTempEnv(`MISSION_CONTROL_ADMIN_KEY=${sampleKey}\n`);
    const result = resolveProtectedAdminKey({
      userDataDir,
      envPath,
      cryptoBackend: mockSafeStorage(false),
    });

    expect(result).toEqual({ adminKey: sampleKey, migrated: false, protectedAtRest: false });
    expect(readFileSync(envPath, "utf-8")).toContain(sampleKey);
  });
});

describe("resolveAllowedArtifactDir", () => {
  const tempDirs: string[] = [];

  afterEach(() => {
    while (tempDirs.length > 0) {
      const dir = tempDirs.pop();
      if (dir) rmSync(dir, { recursive: true, force: true });
    }
  });

  it("allows directories and parent dirs of files inside allowed roots", () => {
    const base = mkdtempSync(path.join(os.tmpdir(), "tf-artifact-"));
    tempDirs.push(base);
    const outputRoot = path.join(base, "output");
    const missionDir = path.join(outputRoot, "mission-1");
    const filePath = path.join(missionDir, "index.html");
    mkdirSync(missionDir, { recursive: true });
    writeFileSync(filePath, "<h1>ok</h1>", "utf-8");

    expect(resolveAllowedArtifactDir(missionDir, [outputRoot])).toBe(realpathSync(missionDir));
    expect(resolveAllowedArtifactDir(filePath, [outputRoot])).toBe(realpathSync(missionDir));
  });

  it("rejects UNC paths, traversal, and sensitive userData siblings outside output/", () => {
    const base = mkdtempSync(path.join(os.tmpdir(), "tf-artifact-"));
    tempDirs.push(base);
    const outputRoot = path.join(base, "output");
    const vaultDir = path.join(base, "vault");
    mkdirSync(outputRoot, { recursive: true });
    mkdirSync(vaultDir, { recursive: true });
    writeFileSync(path.join(base, "backend.env"), "SECRET=1", "utf-8");

    expect(resolveAllowedArtifactDir("\\\\server\\share\\folder", [outputRoot])).toBeNull();
    expect(resolveAllowedArtifactDir("//server/share/folder", [outputRoot])).toBeNull();
    expect(resolveAllowedArtifactDir(path.join(outputRoot, "..", "vault"), [outputRoot])).toBeNull();
    expect(resolveAllowedArtifactDir(vaultDir, [outputRoot])).toBeNull();
    expect(resolveAllowedArtifactDir(path.join(base, "backend.env"), [outputRoot])).toBeNull();
    expect(resolveAllowedArtifactDir(`${outputRoot}\0bad`, [outputRoot])).toBeNull();
  });

  it("rejects symlinks/junctions escaping the allowed root", () => {
    const base = mkdtempSync(path.join(os.tmpdir(), "tf-artifact-"));
    tempDirs.push(base);
    const outputRoot = path.join(base, "output");
    const outsideDir = path.join(base, "outside");
    mkdirSync(outputRoot, { recursive: true });
    mkdirSync(outsideDir, { recursive: true });
    const linkPath = path.join(outputRoot, "escape");
    try {
      symlinkSync(outsideDir, linkPath, process.platform === "win32" ? "junction" : "dir");
    } catch {
      return;
    }

    expect(resolveAllowedArtifactDir(linkPath, [outputRoot])).toBeNull();
  });
});

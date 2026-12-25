import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import os from "node:os";
import path from "node:path";
import { createHash } from "node:crypto";

import { describe, expect, it } from "vitest";

import {
  detectCommonRootPrefix,
  indexZipArchive,
  normalizeArchivePath,
  readZipTextFile,
  readZipTextFiles,
  safeRepoPath,
} from "./archive";

type ZipFixtureEntry = {
  name: string;
  content?: string | Buffer;
  externalFileAttributes?: number;
  generalPurposeBitFlag?: number;
};

describe("repo ZIP archive helpers", () => {
  it("normalizes safe repository paths and rejects dangerous entries", () => {
    expect(safeRepoPath("src\\main.ts")).toBe("src/main.ts");
    expect(safeRepoPath("repo-main/src/index.ts")).toBe("repo-main/src/index.ts");
    expect(safeRepoPath("../secrets.txt")).toBeNull();
    expect(safeRepoPath("src/../secrets.txt")).toBeNull();
    expect(safeRepoPath("/absolute/path.ts")).toBeNull();
    expect(safeRepoPath("C:/absolute/path.ts")).toBeNull();
    expect(safeRepoPath("\\\\server\\share\\path.ts")).toBeNull();
    expect(safeRepoPath("src//path.ts")).toBeNull();
    expect(safeRepoPath("src/\0/path.ts")).toBeNull();
  });

  it("detects and strips a common archive root", () => {
    expect(
      detectCommonRootPrefix([
        "sample-main/README.md",
        "sample-main/src/index.ts",
        "sample-main/package.json",
      ]),
    ).toBe("sample-main/");
    expect(normalizeArchivePath("sample-main/src/index.ts", "sample-main/")).toBe(
      "src/index.ts",
    );
    expect(normalizeArchivePath("src/index.ts", "sample-main/")).toBeNull();
    expect(detectCommonRootPrefix(["README.md", "src/index.ts"])).toBe("");
  });

  it("indexes ZIP files with common root stripping, subdirectory filtering, and limits", async () => {
    const zipBuffer = createStoredZip([
      { name: "sample-main/" },
      { name: "sample-main/README.md", content: "# Sample\n" },
      { name: "sample-main/src/index.ts", content: "export const value = 1;\n" },
      { name: "sample-main/src/util.ts", content: "export function util() {}\n" },
      { name: "sample-main/src/large.ts", content: "x".repeat(80) },
    ]);

    const result = await indexZipArchive(
      { kind: "buffer", buffer: zipBuffer },
      { subdirectory: "/src", maxFiles: 1, largeFileBytes: 50 },
    );

    expect(result.stats.archive_sha256).toBe(
      createHash("sha256").update(zipBuffer).digest("hex"),
    );
    expect(result.stats.root_prefix).toBe("sample-main/");
    expect(result.stats.selected_subdirectory).toBe("/src");
    expect(result.stats.skipped_directory_entries).toBe(1);
    expect(result.stats.skipped_unsafe_entries).toBe(0);
    expect(result.stats.skipped_large_files).toBe(1);
    expect(result.stats.total_files).toBe(2);
    expect(result.stats.truncated).toBe(true);
    expect(result.files).toHaveLength(1);
    expect(result.files[0]).toMatchObject({
      path: "src/util.ts",
      language: "TypeScript",
    });
  });

  it("rejects ZIP archives with traversal entries before indexing", async function () {
    const zipBuffer = createStoredZip([
      { name: "../escape.ts", content: "export const bad = true;\n" },
    ]);

    await expect(
      indexZipArchive({ kind: "buffer", buffer: zipBuffer }),
    ).rejects.toThrow("invalid relative path");
  });

  it("supports root-level ZIP files without forcing a synthetic root", async () => {
    const zipBuffer = createStoredZip([
      { name: "README.md", content: "# Root\n" },
      { name: "src/app.py", content: "print('hi')\n" },
    ]);

    const result = await indexZipArchive({ kind: "buffer", buffer: zipBuffer });

    expect(result.stats.root_prefix).toBe("");
    expect(result.files.map((file) => file.path)).toEqual(["src/app.py", "README.md"]);
  });

  it("includes required paths even when they fall outside the display slice", async () => {
    const zipBuffer = createStoredZip([
      { name: "README.md", content: "# Root\n" },
      { name: "src/app.py", content: "x".repeat(300) },
      { name: "src/util.py", content: "x".repeat(200) },
    ]);

    const result = await indexZipArchive(
      { kind: "buffer", buffer: zipBuffer },
      { maxFiles: 1, requiredPaths: ["README.md"] },
    );

    expect(result.stats.truncated).toBe(true);
    expect(result.files.map((file) => file.path)).toEqual(["src/app.py", "README.md"]);
  });

  it("marks entry and byte cap stops as truncated", async () => {
    const entryLimited = await indexZipArchive(
      {
        kind: "buffer",
        buffer: createStoredZip([
          { name: "a.txt", content: "a" },
          { name: "b.txt", content: "b" },
        ]),
      },
      { maxEntries: 1 },
    );
    expect(entryLimited.stats.entry_limit_reached).toBe(true);
    expect(entryLimited.stats.truncated).toBe(true);

    const byteLimited = await indexZipArchive(
      {
        kind: "buffer",
        buffer: createStoredZip([
          { name: "a.txt", content: "aaaa" },
          { name: "b.txt", content: "bbbb" },
        ]),
      },
      { maxTotalUncompressedBytes: 4 },
    );
    expect(byteLimited.stats.byte_limit_reached).toBe(true);
    expect(byteLimited.stats.truncated).toBe(true);
  });

  it("reads selected text entries by normalized repository path", async () => {
    const zipBuffer = createStoredZip([
      { name: "sample-main/README.md", content: "# Sample\n" },
      { name: "sample-main/src/index.ts", content: "export const value = 1;\n" },
    ]);

    const result = await readZipTextFile(
      { kind: "buffer", buffer: zipBuffer },
      "src/index.ts",
      { rootPrefix: "sample-main/" },
    );

    expect(result.text).toBe("export const value = 1;\n");
    expect(result.bytes).toBe(Buffer.byteLength(result.text));
    expect(result.sha256).toBe(
      createHash("sha256").update(result.text).digest("hex"),
    );
  });

  it("rejects binary-looking entries during text reads", async () => {
    const zipBuffer = createStoredZip([
      { name: "sample-main/assets/data.bin", content: Buffer.from([0, 1, 2, 3]) },
    ]);

    await expect(
      readZipTextFile(
        { kind: "buffer", buffer: zipBuffer },
        "assets/data.bin",
        { rootPrefix: "sample-main/" },
      ),
    ).rejects.toThrow("appears to be binary");
  });

  it("ignores __pycache__ and .pyc/.pyo bytecode entries when indexing", async () => {
    const zipBuffer = createStoredZip([
      { name: "app.py", content: "def main():\n    return 0\n" },
      { name: "__pycache__/app.cpython-313.pyc", content: Buffer.from([1, 2, 3, 4]) },
      { name: "pkg/mod.pyo", content: Buffer.from([5, 6, 7]) },
    ]);

    const result = await indexZipArchive({ kind: "buffer", buffer: zipBuffer });
    expect(result.files.map((f) => f.path)).toEqual(["app.py"]);
  });

  it("skips Unix S_IFLNK symlink entries during indexing and increments skipped_unsafe_entries", async () => {
    const symlinkAttrs = (0o120777 << 16) >>> 0;
    const regularAttrs = (0o100644 << 16) >>> 0;
    const zipBuffer = createStoredZip([
      {
        name: "sample-main/src/index.ts",
        content: "export const safe = true;\n",
        externalFileAttributes: regularAttrs,
      },
      {
        name: "sample-main/src/escape-link.ts",
        content: "../../../etc/passwd",
        externalFileAttributes: symlinkAttrs,
      },
      {
        name: "sample-main/src/dir-link",
        content: "../outside",
        externalFileAttributes: symlinkAttrs,
      },
    ]);

    const result = await indexZipArchive({ kind: "buffer", buffer: zipBuffer });

    expect(result.stats.skipped_unsafe_entries).toBe(2);
    expect(result.files.map((f) => f.path)).toEqual(["src/index.ts"]);
  });

  it("refuses to read Unix S_IFLNK symlink entries in readZipTextFiles and never returns target content", async () => {
    const symlinkAttrs = (0o120777 << 16) >>> 0;
    const regularAttrs = (0o100644 << 16) >>> 0;
    const zipBuffer = createStoredZip([
      {
        name: "sample-main/src/real.txt",
        content: "SAFE_CONTENT\n",
        externalFileAttributes: regularAttrs,
      },
      {
        name: "sample-main/src/secret.txt",
        content: "DO_NOT_LEAK_TARGET_SECRET\n",
        externalFileAttributes: regularAttrs,
      },
      {
        name: "sample-main/src/link-to-secret.txt",
        content: "src/secret.txt",
        externalFileAttributes: symlinkAttrs,
      },
    ]);

    const results = await readZipTextFiles(
      { kind: "buffer", buffer: zipBuffer },
      ["src/real.txt", "src/link-to-secret.txt"],
      { rootPrefix: "sample-main/" },
    );

    const realEntry = results.get("src/real.txt");
    expect(realEntry && !("error" in realEntry)).toBe(true);
    if (realEntry && !("error" in realEntry)) {
      expect(realEntry.text).toBe("SAFE_CONTENT\n");
    }

    const linkEntry = results.get("src/link-to-secret.txt");
    expect(linkEntry && "error" in linkEntry).toBe(true);
    if (linkEntry && "error" in linkEntry) {
      expect(linkEntry.error.message).toBe(
        "ZIP symlink entry is not allowed: src/link-to-secret.txt",
      );
      expect(linkEntry.error.message).not.toContain("DO_NOT_LEAK_TARGET_SECRET");
      expect(linkEntry.error.message).not.toContain("src/secret.txt");
    }

    await expect(
      readZipTextFile(
        { kind: "buffer", buffer: zipBuffer },
        "src/link-to-secret.txt",
        { rootPrefix: "sample-main/" },
      ),
    ).rejects.toThrow("ZIP symlink entry is not allowed: src/link-to-secret.txt");
  });

  it("handles file-based ZIP sources, encrypted entries, unsafe requests, missing entries, and size limits", async () => {
    const tempDir = mkdtempSync(path.join(os.tmpdir(), "tf-archive-test-"));
    try {
      const zipPath = path.join(tempDir, "repo.zip");
      const zipBuffer = createStoredZip([
        { name: "app/ok.ts", content: "export const ok = 1;\n" },
        { name: "app/big.ts", content: "x".repeat(200) },
        {
          name: "app/encrypted.ts",
          content: "secret",
          generalPurposeBitFlag: 0x0001,
        },
      ]);
      writeFileSync(zipPath, zipBuffer);

      const indexed = await indexZipArchive({ kind: "file", path: zipPath });
      expect(indexed.stats.archive_sha256).toBe(
        createHash("sha256").update(zipBuffer).digest("hex"),
      );
      expect(indexed.stats.skipped_unreadable_entries).toBe(1);
      expect(indexed.files.map((f) => f.path)).toEqual(["big.ts", "ok.ts"]);

      const readResults = await readZipTextFiles(
        { kind: "file", path: zipPath },
        ["ok.ts", "big.ts", "encrypted.ts", "missing.ts", "../escape.ts"],
        { rootPrefix: "app/", maxBytes: 50 },
      );

      expect(readResults.get("ok.ts")).toMatchObject({ text: "export const ok = 1;\n" });
      expect((readResults.get("big.ts") as { error: Error }).error.message).toContain(
        "exceeds text read limit",
      );
      expect((readResults.get("encrypted.ts") as { error: Error }).error.message).toContain(
        "cannot be decoded",
      );
      expect((readResults.get("missing.ts") as { error: Error }).error.message).toContain(
        "ZIP entry not found",
      );
      expect((readResults.get("../escape.ts") as { error: Error }).error.message).toContain(
        "Requested ZIP path is unsafe",
      );
    } finally {
      rmSync(tempDir, { recursive: true, force: true });
    }
  });
});

function createStoredZip(entries: ZipFixtureEntry[]): Buffer {
  const localParts: Buffer[] = [];
  const centralParts: Buffer[] = [];
  let offset = 0;

  for (const entry of entries) {
    const fileName = Buffer.from(entry.name, "utf-8");
    const bitFlag = entry.generalPurposeBitFlag ?? 0;
    const rawData = Buffer.isBuffer(entry.content)
      ? entry.content
      : Buffer.from(entry.content ?? "", "utf-8");
    const data = bitFlag & 0x0001 ? Buffer.concat([Buffer.alloc(12), rawData]) : rawData;
    const crc = crc32(rawData);
    const localHeader = Buffer.alloc(30);
    localHeader.writeUInt32LE(0x04034b50, 0);
    localHeader.writeUInt16LE(20, 4);
    localHeader.writeUInt16LE(bitFlag, 6);
    localHeader.writeUInt16LE(0, 8);
    localHeader.writeUInt16LE(0, 10);
    localHeader.writeUInt16LE(0, 12);
    localHeader.writeUInt32LE(crc, 14);
    localHeader.writeUInt32LE(data.length, 18);
    localHeader.writeUInt32LE(rawData.length, 22);
    localHeader.writeUInt16LE(fileName.length, 26);
    localHeader.writeUInt16LE(0, 28);
    localParts.push(localHeader, fileName, data);

    const centralHeader = Buffer.alloc(46);
    centralHeader.writeUInt32LE(0x02014b50, 0);
    centralHeader.writeUInt16LE(20, 4);
    centralHeader.writeUInt16LE(20, 6);
    centralHeader.writeUInt16LE(bitFlag, 8);
    centralHeader.writeUInt16LE(0, 10);
    centralHeader.writeUInt16LE(0, 12);
    centralHeader.writeUInt16LE(0, 14);
    centralHeader.writeUInt32LE(crc, 16);
    centralHeader.writeUInt32LE(data.length, 20);
    centralHeader.writeUInt32LE(rawData.length, 24);
    centralHeader.writeUInt16LE(fileName.length, 28);
    centralHeader.writeUInt16LE(0, 30);
    centralHeader.writeUInt16LE(0, 32);
    centralHeader.writeUInt16LE(0, 34);
    centralHeader.writeUInt16LE(0, 36);
    const externalAttrs =
      entry.externalFileAttributes ?? (entry.name.endsWith("/") ? 0x10 : 0);
    centralHeader.writeUInt32LE(externalAttrs >>> 0, 38);
    centralHeader.writeUInt32LE(offset, 42);
    centralParts.push(centralHeader, fileName);

    offset += localHeader.length + fileName.length + data.length;
  }

  const centralDirectory = Buffer.concat(centralParts);
  const end = Buffer.alloc(22);
  end.writeUInt32LE(0x06054b50, 0);
  end.writeUInt16LE(0, 4);
  end.writeUInt16LE(0, 6);
  end.writeUInt16LE(entries.length, 8);
  end.writeUInt16LE(entries.length, 10);
  end.writeUInt32LE(centralDirectory.length, 12);
  end.writeUInt32LE(offset, 16);
  end.writeUInt16LE(0, 20);

  return Buffer.concat([...localParts, centralDirectory, end]);
}

function crc32(buffer: Buffer): number {
  let crc = 0xffffffff;
  for (const byte of buffer) {
    crc = (crc >>> 8) ^ CRC_TABLE[(crc ^ byte) & 0xff];
  }
  return (crc ^ 0xffffffff) >>> 0;
}

const CRC_TABLE = Array.from({ length: 256 }, (_, tableIndex) => {
  let value = tableIndex;
  for (let bit = 0; bit < 8; bit += 1) {
    value = value & 1 ? 0xedb88320 ^ (value >>> 1) : value >>> 1;
  }
  return value >>> 0;
});

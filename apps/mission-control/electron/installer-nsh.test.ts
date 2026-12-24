import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

const nshPath = path.resolve(__dirname, "../build/installer.nsh");
const nshSource = fs.readFileSync(nshPath, "utf8");

function extractMacro(source: string, name: string): string {
  const start = source.indexOf(`!macro ${name}`);
  expect(start, `expected !macro ${name} to exist`).toBeGreaterThanOrEqual(0);
  const end = source.indexOf("!macroend", start);
  expect(end, `expected !macroend for ${name}`).toBeGreaterThan(start);
  return source.slice(start, end);
}

describe("build/installer.nsh", () => {
  it("restores SetShellVarContext all before customUnInstall exits for all-users uninstalls", () => {
    const customUnInstall = extractMacro(nshSource, "customUnInstall");
    const lastCurrent = customUnInstall.lastIndexOf("SetShellVarContext current");
    expect(lastCurrent).toBeGreaterThanOrEqual(0);

    const trailing = customUnInstall.slice(lastCurrent);
    expect(trailing).toMatch(
      /\$\{If\}\s+\$installMode\s*==\s*"all"[\s\S]*?SetShellVarContext\s+all[\s\S]*?\$\{EndIf\}/,
    );
  });

  it("creates Desktop launch and uninstall shortcuts during customInstall", () => {
    const customInstall = extractMacro(nshSource, "customInstall");
    expect(customInstall).toContain(
      'CreateShortCut "$DESKTOP\\${SHORTCUT_NAME}.lnk"',
    );
    expect(customInstall).toContain(
      'CreateShortCut "$DESKTOP\\Uninstall ${SHORTCUT_NAME}.lnk"',
    );
  });
});

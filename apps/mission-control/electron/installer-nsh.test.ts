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

  it("never deletes HKLM uninstall key for all-users installs or existing custom install paths", () => {
    const customInstall = extractMacro(nshSource, "customInstall");
    const deleteIdx = customInstall.indexOf(
      'DeleteRegKey HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\${UNINSTALL_APP_KEY}"',
    );
    expect(deleteIdx).toBeGreaterThan(0);

    // Must be gated behind $installMode != "all"
    const guardIdx = customInstall.indexOf('${If} $installMode != "all"');
    expect(guardIdx).toBeGreaterThanOrEqual(0);
    expect(guardIdx).toBeLessThan(deleteIdx);

    // Must inspect the HKLM entry's own InstallLocation and UninstallString before deleting
    const between = customInstall.slice(guardIdx, deleteIdx);
    expect(between).toContain(
      'ReadRegStr $1 HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\${UNINSTALL_APP_KEY}" "InstallLocation"',
    );
    expect(between).toContain(
      'ReadRegStr $3 HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\${UNINSTALL_APP_KEY}" "UninstallString"',
    );
    expect(between).toContain('${FileExists} "$1\\${APP_EXECUTABLE_FILENAME}"');
    expect(between).toContain('${FileExists} "$3"');
    expect(between).toContain('${If} $2 == "0"');

    // Guard block must close after the DeleteRegKey line
    const after = customInstall.slice(deleteIdx);
    expect(after).toMatch(/\$\{EndIf\}[\s\S]*\$\{EndIf\}/);
  });
});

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

type BlockFrame = { kind: "if" | "do"; line: string };

/** Parses NSIS LogicLib blocks and fails on unbalanced nesting. */
function validateBalancedLogicLib(macroBody: string): { maxIfDepth: number; maxDoDepth: number } {
  const stack: BlockFrame[] = [];
  let maxIfDepth = 0;
  let maxDoDepth = 0;

  for (const rawLine of macroBody.split(/\r?\n/)) {
    const line = rawLine.replace(/;.*$/, "").trim();
    if (!line) continue;
    if (/^\$\{(If|IfNot|if|ifNot)\}/i.test(line)) {
      stack.push({ kind: "if", line });
      const depth = stack.filter((f) => f.kind === "if").length;
      if (depth > maxIfDepth) maxIfDepth = depth;
    } else if (/^\$\{(ElseIf|ElseIfNot|Else|else)\}/i.test(line)) {
      expect(stack[stack.length - 1]?.kind, `unexpected ${line} outside If block`).toBe("if");
    } else if (/^\$\{(EndIf|endIf)\}/i.test(line)) {
      const top = stack.pop();
      expect(top?.kind, `unmatched ${line}`).toBe("if");
    } else if (/^\$\{Do\}/i.test(line)) {
      stack.push({ kind: "do", line });
      const depth = stack.filter((f) => f.kind === "do").length;
      if (depth > maxDoDepth) maxDoDepth = depth;
    } else if (/^\$\{Loop\}/i.test(line)) {
      const top = stack.pop();
      expect(top?.kind, `unmatched ${line}`).toBe("do");
    }
  }

  expect(stack, `unclosed LogicLib blocks: ${JSON.stringify(stack)}`).toEqual([]);
  return { maxIfDepth, maxDoDepth };
}

/** Returns the active enclosing ${If}/${IfNot} headers at the first line matching `needle`. */
function enclosingIfStack(macroBody: string, needle: string): string[] {
  const stack: BlockFrame[] = [];
  for (const rawLine of macroBody.split(/\r?\n/)) {
    const line = rawLine.replace(/;.*$/, "").trim();
    if (!line) continue;
    if (line.includes(needle)) {
      return stack.filter((f) => f.kind === "if").map((f) => f.line);
    }
    if (/^\$\{(If|IfNot|if|ifNot)\}/i.test(line)) {
      stack.push({ kind: "if", line });
    } else if (/^\$\{(EndIf|endIf)\}/i.test(line)) {
      stack.pop();
    } else if (/^\$\{Do\}/i.test(line)) {
      stack.push({ kind: "do", line });
    } else if (/^\$\{Loop\}/i.test(line)) {
      stack.pop();
    }
  }
  throw new Error(`needle not found: ${needle}`);
}

describe("build/installer.nsh", () => {
  it("keeps LogicLib blocks strictly balanced across custom macros", () => {
    for (const macro of ["customInstall", "customFinishPage", "customUnInstall"]) {
      validateBalancedLogicLib(extractMacro(nshSource, macro));
    }
  });

  it("restores SetShellVarContext all and guards operator data purge on all-users uninstalls", () => {
    const customUnInstall = extractMacro(nshSource, "customUnInstall");
    const lastCurrent = customUnInstall.lastIndexOf("SetShellVarContext current");
    expect(lastCurrent).toBeGreaterThanOrEqual(0);

    const trailing = customUnInstall.slice(lastCurrent);
    expect(trailing).toMatch(
      /\$\{If\}\s+\$installMode\s*==\s*"all"[\s\S]*?SetShellVarContext\s+all[\s\S]*?\$\{EndIf\}/,
    );

    // Reads OperatorDataDir before falling back and never blindly purges unverified admin $APPDATA
    expect(customUnInstall).toContain(
      'ReadRegStr $R7 HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\${UNINSTALL_APP_KEY}" "OperatorDataDir"',
    );
    const rmdirEnclosing = enclosingIfStack(customUnInstall, 'RMDir /r "$R8"');
    expect(rmdirEnclosing.some((l) => l.includes('$R9 == "purge"'))).toBe(true);
    expect(rmdirEnclosing.some((l) => l.includes('$installMode != "all"'))).toBe(true);

    // Removes both HKCU and HKLM autostart keys on all-users uninstall
    expect(customUnInstall).toContain(
      'DeleteRegValue HKLM "${FACTORY_RUN_KEY}" "${FACTORY_AUTOSTART_NAME}"',
    );
    expect(customUnInstall).toContain(
      'DeleteRegValue HKLM "${FACTORY_STARTUP_APPROVED_KEY}" "${FACTORY_AUTOSTART_NAME}"',
    );

    // Finish page routes all-users autostart to HKLM rather than elevating admin's HKCU
    const customFinishPage = extractMacro(nshSource, "customFinishPage");
    const hkcuEnclosing = enclosingIfStack(
      customFinishPage,
      'WriteRegStr HKLM "${FACTORY_RUN_KEY}" "${FACTORY_AUTOSTART_NAME}"',
    );
    expect(hkcuEnclosing.some((l) => l.includes('$installMode == "all"'))).toBe(true);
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

  it("safely parses HKLM uninstall entries, checks drive roots, and clears errors before exiting", () => {
    const customInstall = extractMacro(nshSource, "customInstall");
    const deleteNeedle =
      'DeleteRegKey HKLM "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\${UNINSTALL_APP_KEY}"';
    const enclosing = enclosingIfStack(customInstall, deleteNeedle);

    // DeleteRegKey MUST be strictly nested inside all three safety guards
    expect(enclosing).toEqual(
      expect.arrayContaining([
        '${If} $installMode != "all"',
        '${If} $2 == "0"',
        '${IfNot} ${FileExists} "$PROGRAMFILES64\\${PRODUCT_NAME}\\${APP_EXECUTABLE_FILENAME}"',
      ]),
    );

    const guardIdx = customInstall.indexOf('${If} $installMode != "all"');
    const deleteIdx = customInstall.indexOf(deleteNeedle);
    const guardSlice = customInstall.slice(guardIdx, deleteIdx);

    // Checks trailing quote before stripping the last character from InstallLocation
    const trailingQuoteCheckIdx = guardSlice.indexOf('StrCpy $4 $1 1 -1');
    const stripLastCharIdx = guardSlice.indexOf('StrCpy $1 $1 -1', trailingQuoteCheckIdx);
    expect(trailingQuoteCheckIdx).toBeGreaterThan(0);
    expect(stripLastCharIdx).toBeGreaterThan(trailingQuoteCheckIdx);

    // Trims leading/trailing spaces on UninstallString before ${FileExists} "$3"
    const trimUninstallIdx = guardSlice.indexOf('StrCpy $5 $3 1 -1');
    const fileExistsUninstallIdx = guardSlice.indexOf('${FileExists} "$3"');
    expect(trimUninstallIdx).toBeGreaterThan(0);
    expect(fileExistsUninstallIdx).toBeGreaterThan(trimUninstallIdx);

    // Checks drive-root accessibility before assuming custom drives are orphaned
    expect(guardSlice).toContain('${IfNot} ${FileExists} "$4\\NUL"');

    // Clears NSIS error flag before leaving the HKLM guard block
    const afterDelete = customInstall.slice(deleteIdx);
    expect(afterDelete).toMatch(/ClearErrors\s*\r?\n\s*\$\{EndIf\}/);
  });
});

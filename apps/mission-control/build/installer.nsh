; theFactory Mission Control -- custom NSIS pages and hooks.
;
; Included by electron-builder (package.json build.nsis.include). Operator
; decisions of 2026-09-27 (docs/ELECTRON_INSTALLER.md):
;   * Docker Desktop: check and guide -- never install third-party software.
;   * Closing the window keeps the factory running in the tray (app side).
;   * Start with Windows: OFF by default, opt-in checkbox on the finish page.
;   * Uninstall: KEEP data by default; removing everything is an explicit,
;     twice-confirmed choice because the data includes audit evidence under
;     legal hold.
;
; The uninstaller never runs Docker itself: it asks the app, run as plain Node
; (ELECTRON_RUN_AS_NODE=1), to execute resources\maintenance\maintenance.js,
; whose progress lines stream into the uninstall log.

!include nsDialogs.nsh
!include LogicLib.nsh

; Must equal AUTOSTART_NAME in electron/main.ts: one registry value, one setting.
!define FACTORY_AUTOSTART_NAME "com.holygrail.mission-control"
!define FACTORY_RUN_KEY "Software\Microsoft\Windows\CurrentVersion\Run"
!define FACTORY_STARTUP_APPROVED_KEY "Software\Microsoft\Windows\CurrentVersion\Explorer\StartupApproved\Run"
!define FACTORY_DOCKER_URL "https://docs.docker.com/desktop/setup/install/windows-install/"

; Installer and uninstaller are compiled in separate passes with warnings as
; errors, so each pass declares only what it uses. Declared at file level: this
; file is included before any page is defined.
!ifdef BUILD_UNINSTALLER
  Var FactoryKeepRadio
  Var FactoryRemoveRadio
  Var FactoryRemoveData
!else
  Var FactoryPrereqDialog
  Var FactoryDockerLabel
  Var FactoryWslLabel
  Var FactoryHintLabel
!endif

; ---------------------------------------------------------------------------
; Installer: prerequisites page (after the install-location page)
; ---------------------------------------------------------------------------
; Page functions are defined inside the page macro: electron-builder inserts it
; after Modern UI is loaded, which MUI_HEADER_TEXT needs.
!macro customPageAfterChangeDir
Function FactoryPrereqPage
  ${If} ${isUpdated}
    Abort ; an update keeps the machine it already runs on
  ${EndIf}
  ${If} ${Silent}
    Abort ; silent install skips custom UI dialog
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Prerequisites" "theFactory runs its services in Docker Desktop."
  nsDialogs::Create 1018
  Pop $FactoryPrereqDialog
  ${If} $FactoryPrereqDialog == error
    Abort
  ${EndIf}

  ${NSD_CreateLabel} 0 0 100% 24u "theFactory needs Docker Desktop with the WSL 2 backend. This installer checks for it but never installs third-party software for you."
  Pop $0
  ${NSD_CreateLabel} 0 32u 100% 12u ""
  Pop $FactoryDockerLabel
  ${NSD_CreateLabel} 0 48u 100% 12u ""
  Pop $FactoryWslLabel

  ${NSD_CreateButton} 0 70u 110u 16u "Get Docker Desktop"
  Pop $0
  ${NSD_OnClick} $0 FactoryOpenDockerDownload
  ${NSD_CreateButton} 118u 70u 70u 16u "Re-check"
  Pop $0
  ${NSD_OnClick} $0 FactoryRecheck

  ${NSD_CreateLabel} 0 96u 100% 36u "You can continue now and install Docker Desktop later: on first launch theFactory checks again and shows a status window while it downloads its services (several GB the first time)."
  Pop $FactoryHintLabel

  Call FactoryRefreshPrereqs
  nsDialogs::Show
FunctionEnd

Function FactoryPrereqLeave
FunctionEnd

  Page custom FactoryPrereqPage FactoryPrereqLeave
!macroend


!ifndef BUILD_UNINSTALLER

; Sets $0 to "running", "installed" or "missing".
Function FactoryDockerState
  ${If} ${FileExists} "$PROGRAMFILES64\Docker\Docker\Docker Desktop.exe"
    StrCpy $0 "installed"
  ${Else}
    StrCpy $0 "missing"
  ${EndIf}
FunctionEnd

; Sets $0 to "ok" or "missing".
Function FactoryWslState
  ${If} ${FileExists} "$WINDIR\System32\wsl.exe"
    StrCpy $0 "ok"
  ${ElseIf} ${FileExists} "$WINDIR\Sysnative\wsl.exe"
    StrCpy $0 "ok"
  ${ElseIf} ${FileExists} "$SYSDIR\wsl.exe"
    StrCpy $0 "ok"
  ${Else}
    StrCpy $0 "missing"
  ${EndIf}
FunctionEnd

Function FactoryRefreshPrereqs
  Call FactoryDockerState
  ${If} $0 == "running"
    ${NSD_SetText} $FactoryDockerLabel "Docker Desktop:  installed and running  (OK)"
  ${ElseIf} $0 == "installed"
    ${NSD_SetText} $FactoryDockerLabel "Docker Desktop:  installed, not running -- start it before first launch"
  ${Else}
    ${NSD_SetText} $FactoryDockerLabel "Docker Desktop:  NOT INSTALLED -- required to run the factory"
  ${EndIf}
  Call FactoryWslState
  ${If} $0 == "ok"
    ${NSD_SetText} $FactoryWslLabel "WSL 2:  available  (OK)"
  ${Else}
    ${NSD_SetText} $FactoryWslLabel "WSL 2:  not detected -- Docker Desktop's installer can enable it"
  ${EndIf}
FunctionEnd

Function FactoryOpenDockerDownload
  ExecShell "open" "${FACTORY_DOCKER_URL}"
FunctionEnd

Function FactoryRecheck
  Call FactoryRefreshPrereqs
FunctionEnd


!endif ; !BUILD_UNINSTALLER

!macro customInstall
  ${If} $installMode == "all"
    StrCpy $0 "/allusers"
  ${Else}
    StrCpy $0 "/currentuser"
  ${EndIf}
  CreateShortCut "$DESKTOP\${SHORTCUT_NAME}.lnk" "$INSTDIR\${APP_EXECUTABLE_FILENAME}" "" "$INSTDIR\${APP_EXECUTABLE_FILENAME}" 0
  CreateShortCut "$DESKTOP\Uninstall ${SHORTCUT_NAME}.lnk" "$INSTDIR\${UNINSTALL_FILENAME}" "$0" "$INSTDIR\${UNINSTALL_FILENAME}" 0
  ${If} ${FileExists} "$PROFILE\Desktop"
    CreateShortCut "$PROFILE\Desktop\${SHORTCUT_NAME}.lnk" "$INSTDIR\${APP_EXECUTABLE_FILENAME}" "" "$INSTDIR\${APP_EXECUTABLE_FILENAME}" 0
    CreateShortCut "$PROFILE\Desktop\Uninstall ${SHORTCUT_NAME}.lnk" "$INSTDIR\${UNINSTALL_FILENAME}" "$0" "$INSTDIR\${UNINSTALL_FILENAME}" 0
  ${EndIf}
  ; Clean up an orphaned HKLM uninstall entry ONLY during non-all-users
  ; installs, and ONLY when the existing HKLM entry's own InstallLocation
  ; and UninstallString do not point to an existing executable (preserving
  ; custom install directories such as D:\theFactory and unmounted drives).
  ${If} $installMode != "all"
    ClearErrors
    ReadRegStr $1 HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${UNINSTALL_APP_KEY}" "InstallLocation"
    StrCpy $2 "0"
    ${If} $1 != ""
      ; Trim leading and trailing spaces from InstallLocation
      ${Do}
        StrCpy $5 $1 1
        ${If} $5 == " "
          StrCpy $1 $1 "" 1
        ${Else}
          ${ExitDo}
        ${EndIf}
      ${Loop}
      ${Do}
        StrCpy $5 $1 1 -1
        ${If} $5 == " "
          StrCpy $1 $1 -1
        ${Else}
          ${ExitDo}
        ${EndIf}
      ${Loop}
      ; Strip leading quote, and strip trailing quote ONLY if present
      StrCpy $4 $1 1
      ${If} $4 == '"'
        StrCpy $1 $1 "" 1
        StrCpy $4 $1 1 -1
        ${If} $4 == '"'
          StrCpy $1 $1 -1
        ${EndIf}
      ${EndIf}
      ${If} $1 != ""
        ; Do not treat an unmounted/locked custom drive root as an orphan
        StrCpy $4 $1 2
        StrCpy $5 $1 1 1
        ${If} $5 == ":"
          ${IfNot} ${FileExists} "$4\NUL"
            StrCpy $2 "1"
          ${EndIf}
        ${EndIf}
        ${If} $2 == "0"
        ${AndIf} ${FileExists} "$1\${APP_EXECUTABLE_FILENAME}"
          StrCpy $2 "1"
        ${EndIf}
      ${EndIf}
    ${EndIf}
    ${If} $2 == "0"
      ClearErrors
      ReadRegStr $3 HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${UNINSTALL_APP_KEY}" "UninstallString"
      ${If} $3 != ""
        ; Trim leading spaces before checking quote style
        ${Do}
          StrCpy $5 $3 1
          ${If} $5 == " "
            StrCpy $3 $3 "" 1
          ${Else}
            ${ExitDo}
          ${EndIf}
        ${Loop}
        StrCpy $4 $3 1
        ${If} $4 == '"'
          StrCpy $3 $3 "" 1
          StrCpy $4 0
          ${Do}
            StrCpy $5 $3 1 $4
            ${If} $5 == '"'
              StrCpy $3 $3 $4
              ${ExitDo}
            ${EndIf}
            ${If} $5 == ""
              ${ExitDo}
            ${EndIf}
            IntOp $4 $4 + 1
          ${Loop}
        ${Else}
          StrCpy $4 0
          ${Do}
            StrCpy $5 $3 2 $4
            ${If} $5 == " /"
              StrCpy $3 $3 $4
              ${ExitDo}
            ${EndIf}
            StrCpy $5 $3 1 $4
            ${If} $5 == ""
              ${ExitDo}
            ${EndIf}
            IntOp $4 $4 + 1
          ${Loop}
        ${EndIf}
        ; Trim leading and trailing spaces from parsed UninstallString path
        ${Do}
          StrCpy $5 $3 1
          ${If} $5 == " "
            StrCpy $3 $3 "" 1
          ${Else}
            ${ExitDo}
          ${EndIf}
        ${Loop}
        ${Do}
          StrCpy $5 $3 1 -1
          ${If} $5 == " "
            StrCpy $3 $3 -1
          ${Else}
            ${ExitDo}
          ${EndIf}
        ${Loop}
        ${If} $3 != ""
          StrCpy $4 $3 2
          StrCpy $5 $3 1 1
          ${If} $5 == ":"
            ${IfNot} ${FileExists} "$4\NUL"
              StrCpy $2 "1"
            ${EndIf}
          ${EndIf}
          ${If} $2 == "0"
          ${AndIf} ${FileExists} "$3"
            StrCpy $2 "1"
          ${EndIf}
        ${EndIf}
      ${EndIf}
    ${EndIf}
    ${If} $2 == "0"
      ${IfNot} ${FileExists} "$PROGRAMFILES64\${PRODUCT_NAME}\${APP_EXECUTABLE_FILENAME}"
        DeleteRegKey HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${UNINSTALL_APP_KEY}"
      ${EndIf}
    ${EndIf}
    ClearErrors
  ${EndIf}
!macroend

; ---------------------------------------------------------------------------
; Installer: finish page with run-now and opt-in "Start with Windows"
; ---------------------------------------------------------------------------
!macro customFinishPage
  Function FactoryStartApp
    ${if} ${isUpdated}
      StrCpy $1 "--updated"
    ${else}
      StrCpy $1 ""
    ${endif}
    ${StdUtils.ExecShellAsUser} $0 "$launchLink" "open" "$1"
  FunctionEnd

  Function FactoryEnableAutostart
    ${If} $installMode == "all"
      WriteRegStr HKLM "${FACTORY_RUN_KEY}" "${FACTORY_AUTOSTART_NAME}" '"$INSTDIR\${APP_EXECUTABLE_FILENAME}" --hidden'
    ${Else}
      WriteRegStr HKCU "${FACTORY_RUN_KEY}" "${FACTORY_AUTOSTART_NAME}" '"$INSTDIR\${APP_EXECUTABLE_FILENAME}" --hidden'
    ${EndIf}
  FunctionEnd

  !define MUI_FINISHPAGE_RUN
  !define MUI_FINISHPAGE_RUN_TEXT "Launch theFactory Mission Control now"
  !define MUI_FINISHPAGE_RUN_FUNCTION "FactoryStartApp"
  ; MUI's second finish-page checkbox, repurposed; off unless the user opts in.
  !define MUI_FINISHPAGE_SHOWREADME ""
  !define MUI_FINISHPAGE_SHOWREADME_TEXT "Start theFactory when Windows starts (runs in the tray)"
  !define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
  !define MUI_FINISHPAGE_SHOWREADME_FUNCTION "FactoryEnableAutostart"
  !insertmacro MUI_PAGE_FINISH
!macroend

; ---------------------------------------------------------------------------
; Uninstaller: keep-or-remove-data page (before anything is removed)
; ---------------------------------------------------------------------------
!macro customUnWelcomePage
Function un.FactoryDataPage
  ${If} ${Silent}
    Abort ; silent uninstall skips custom UI dialog and keeps data
  ${EndIf}
  !insertmacro MUI_HEADER_TEXT "Your factory data" "Choose what happens to your missions, settings and audit evidence."
  nsDialogs::Create 1018
  Pop $0
  ${If} $0 == error
    Abort
  ${EndIf}

  ${NSD_CreateLabel} 0 0 100% 30u "theFactory's services and data live in Docker Desktop. The app itself is always removed; its data does not have to be."
  Pop $0

  ${NSD_CreateRadioButton} 0 36u 100% 12u "Keep my data (recommended)"
  Pop $FactoryKeepRadio
  ${NSD_CreateLabel} 12u 50u 96% 24u "Stops and removes the factory's containers. Missions, settings, the local vault and audit evidence are kept, and a reinstall picks them up again."
  Pop $0

  ${NSD_CreateRadioButton} 0 80u 100% 12u "Remove everything"
  Pop $FactoryRemoveRadio
  ${NSD_CreateLabel} 12u 94u 96% 32u "Also deletes all factory data volumes and images: every mission, the vault, and audit evidence -- including reports under legal hold and retention. This cannot be undone."
  Pop $0

  ${NSD_Check} $FactoryKeepRadio
  nsDialogs::Show
FunctionEnd

Function un.FactoryDataLeave
  StrCpy $FactoryRemoveData "0"
  ${NSD_GetState} $FactoryRemoveRadio $0
  ${If} $0 == ${BST_CHECKED}
    MessageBox MB_YESNO|MB_ICONEXCLAMATION|MB_DEFBUTTON2 \
      "Permanently delete ALL theFactory data?$\r$\n$\r$\nThis removes every mission, your local vault, and all audit evidence -- including failed-audit reports kept under legal hold for compliance.$\r$\n$\r$\nIf you might need them for an audit, choose No and keep your data." \
      IDYES factory_confirmed
    Abort ; back to the page, nothing removed
    factory_confirmed:
    StrCpy $FactoryRemoveData "1"
  ${EndIf}
FunctionEnd

  !insertmacro MUI_UNPAGE_WELCOME
  UninstPage custom un.FactoryDataPage un.FactoryDataLeave
!macroend


; ---------------------------------------------------------------------------
; Uninstaller: stop/remove the stack, then clean up app-level state
; ---------------------------------------------------------------------------
!macro customUnInstall
  ${ifNot} ${isUpdated}
    ; Silent uninstalls (/S) never show the page: they keep data.
    ${If} $FactoryRemoveData == "1"
      StrCpy $R9 "purge"
    ${Else}
      StrCpy $R9 "down"
    ${EndIf}

    SetShellVarContext current
    ; Electron's userData folder is named after the product name.
    ; Under all-users uninstall elevated as a different admin, $APPDATA points
    ; to the elevating admin's profile rather than the operator's; prefer an
    ; explicit OperatorDataDir registry value when present and avoid wiping an
    ; unverified profile on purge.
    StrCpy $R8 "$APPDATA\${PRODUCT_NAME}"
    StrCpy $R7 ""
    ${If} $installMode == "all"
      ClearErrors
      ReadRegStr $R7 HKLM "Software\Microsoft\Windows\CurrentVersion\Uninstall\${UNINSTALL_APP_KEY}" "OperatorDataDir"
      ClearErrors
      ${If} $R7 != ""
        StrCpy $R8 "$R7"
      ${ElseIfNot} ${FileExists} "$R8\backend.env"
        DetailPrint "Note: all-users uninstall could not confirm the owning operator data directory at $R8 (no OperatorDataDir record or backend.env found)."
      ${EndIf}
    ${EndIf}

    DetailPrint "Stopping theFactory services ($R9)..."
    System::Call 'Kernel32::SetEnvironmentVariable(t "ELECTRON_RUN_AS_NODE", t "1")'
    nsExec::ExecToLog '"$INSTDIR\${APP_EXECUTABLE_FILENAME}" "$INSTDIR\resources\maintenance\maintenance.js" $R9 --deploy-dir "$INSTDIR\resources\deploy" --env "$R8\backend.env" --version ${VERSION}'
    Pop $0
    System::Call 'Kernel32::SetEnvironmentVariable(t "ELECTRON_RUN_AS_NODE", i 0)'
    ${If} $0 != 0
      DetailPrint "Some factory services could not be stopped cleanly (code $0). See the log above."
    ${EndIf}

    DeleteRegValue HKCU "${FACTORY_RUN_KEY}" "${FACTORY_AUTOSTART_NAME}"
    DeleteRegValue HKCU "${FACTORY_STARTUP_APPROVED_KEY}" "${FACTORY_AUTOSTART_NAME}"
    ${If} $installMode == "all"
      DeleteRegValue HKLM "${FACTORY_RUN_KEY}" "${FACTORY_AUTOSTART_NAME}"
      DeleteRegValue HKLM "${FACTORY_STARTUP_APPROVED_KEY}" "${FACTORY_AUTOSTART_NAME}"
    ${EndIf}
    Delete "$DESKTOP\${SHORTCUT_NAME}.lnk"
    Delete "$DESKTOP\Uninstall ${SHORTCUT_NAME}.lnk"
    ${If} ${FileExists} "$PROFILE\Desktop\${SHORTCUT_NAME}.lnk"
      Delete "$PROFILE\Desktop\${SHORTCUT_NAME}.lnk"
    ${EndIf}
    ${If} ${FileExists} "$PROFILE\Desktop\Uninstall ${SHORTCUT_NAME}.lnk"
      Delete "$PROFILE\Desktop\Uninstall ${SHORTCUT_NAME}.lnk"
    ${EndIf}
    ${If} $installMode == "all"
      SetShellVarContext all
      Delete "$DESKTOP\${SHORTCUT_NAME}.lnk"
      Delete "$DESKTOP\Uninstall ${SHORTCUT_NAME}.lnk"
      SetShellVarContext current
    ${EndIf}

    ; Remove Next.js standalone runtime cache left outside the static asar payload.
    ${If} ${FileExists} "$INSTDIR\resources\app.asar.unpacked\.next\standalone\.next\server\route-cache\*.*"
      RMDir /r "$INSTDIR\resources\app.asar.unpacked\.next\standalone\.next\server\route-cache"
    ${EndIf}

    ${If} $R9 == "purge"
      ${If} $installMode != "all"
      ${OrIf} $R7 != ""
      ${OrIf} ${FileExists} "$R8\backend.env"
        DetailPrint "Removing application data in $R8"
        RMDir /r "$R8"
      ${Else}
        DetailPrint "Skipped removing $R8: could not confirm it belongs to the factory operator during elevated all-users uninstall."
      ${EndIf}
    ${Else}
      ; backend.env holds the secrets that unlock the kept volumes; a
      ; reinstall must find it or the old database can no longer be opened.
      DetailPrint "Kept application data in $R8 (configuration and secrets for your kept data)"
    ${EndIf}

    ClearErrors
    ; Restore shell context so electron-builder's subsequent DeleteRegKey
    ; SHELL_CONTEXT removes the HKLM uninstall key on all-users uninstalls.
    ${If} $installMode == "all"
      SetShellVarContext all
    ${EndIf}
  ${endIf}
!macroend

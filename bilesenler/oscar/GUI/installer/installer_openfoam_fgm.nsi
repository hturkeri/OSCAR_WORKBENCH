; FoamStudio per-user installer with the bundled OpenFOAM v2412 FGM package (MS-MPI + FGM solvers/libraries)
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64
!define OFDIR "$INSTDIR\OpenFOAM-v2412-FGM"

!define APPNAME "FoamStudio"
!define VERSION "1.0.0"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\FoamStudio"

Name "${APPNAME} ${VERSION}"
OutFile "FoamStudio-Setup-${VERSION}-OpenFOAM-FGM.exe"
InstallDir "$LOCALAPPDATA\Programs\FoamStudio"
InstallDirRegKey HKCU "Software\FoamStudio" "InstallDir"
BrandingText "FoamStudio - Fluent-style GUI for OpenFOAM"
VIProductVersion "1.0.0.0"
VIAddVersionKey "ProductName" "FoamStudio"
VIAddVersionKey "FileDescription" "FoamStudio Setup"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "LegalCopyright" "FoamStudio"

!include "MUI2.nsh"
!include "LogicLib.nsh"
!include "WordFunc.nsh"
!include "FileFunc.nsh"


!define MUI_ICON "payload\app\foamstudio.ico"
!define MUI_UNICON "payload\app\foamstudio.ico"
!define MUI_ABORTWARNING

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY

!insertmacro MUI_PAGE_COMPONENTS
!insertmacro MUI_PAGE_INSTFILES
!define MUI_FINISHPAGE_RUN "$INSTDIR\FoamStudio.exe"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\app\README_TR.md"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
!insertmacro MUI_PAGE_FINISH

!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES

!insertmacro MUI_LANGUAGE "Turkish"
!insertmacro MUI_LANGUAGE "English"

LangString SecMain ${LANG_TURKISH} "FoamStudio + OpenFOAM v2412 FGM (MS-MPI, FGM çözücüleri, gerekli)"
LangString SecMain ${LANG_ENGLISH} "FoamStudio + OpenFOAM v2412 FGM (MS-MPI, FGM solvers, required)"
LangString SecDesk ${LANG_TURKISH} "Masaüstü kısayolu"
LangString SecDesk ${LANG_ENGLISH} "Desktop shortcut"

Function .onInit
  !insertmacro MUI_LANGDLL_DISPLAY
FunctionEnd

Section "!$(SecMain)" SecApp
  SectionIn RO
  ; remove a previous version completely (keeps user cases, they are elsewhere)
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  SetOutPath "$INSTDIR"
  File "payload\FoamStudio.exe"
  File /r "payload\python"
  File /r "payload\app"
  ; bundled OpenFOAM v2412 (old binaries replaced, user cases in runs\ kept)
  RMDir /r "${OFDIR}\platforms"
  RMDir /r "${OFDIR}\etc"
  RMDir /r "${OFDIR}\bin"
  RMDir /r "${OFDIR}\mpi"
  RMDir /r "${OFDIR}\licenses"
  RMDir /r "${OFDIR}\META-INFO"
  RMDir /r "${OFDIR}\build-info"
  SetOutPath "$INSTDIR"
  File /r "payload_of\OpenFOAM-v2412-FGM"
  CreateDirectory "${OFDIR}\runs"
  ${WordReplace} "${OFDIR}" "\" "/" "+" $0
  FileOpen $1 "$INSTDIR\app\site.json" w
  FileWrite $1 '{"foam_root": "$0"}'
  FileClose $1
  ; use the bundled OpenFOAM-FGM on next start (forget an older folder chosen in Preferences)
  DeleteRegValue HKCU "Software\FoamStudio\FoamStudio" "foam_root"
  CreateDirectory "$SMPROGRAMS\FoamStudio"
  CreateShortCut "$SMPROGRAMS\FoamStudio\FoamStudio.lnk" "$INSTDIR\FoamStudio.exe" "" "$INSTDIR\FoamStudio.exe" 0
  CreateShortCut "$SMPROGRAMS\FoamStudio\FoamStudio (debug console).lnk" "$INSTDIR\FoamStudio.exe" "--debug" "$INSTDIR\FoamStudio.exe" 0
  CreateShortCut "$SMPROGRAMS\FoamStudio\OpenFOAM-FGM Prompt.lnk" "${OFDIR}\OpenFOAM-Prompt.bat" "" "$INSTDIR\FoamStudio.exe" 0
  CreateShortCut "$SMPROGRAMS\FoamStudio\FoamStudio README.lnk" "$INSTDIR\app\README_TR.md"
  CreateShortCut "$SMPROGRAMS\FoamStudio\Uninstall FoamStudio.lnk" "$INSTDIR\Uninstall.exe"
  WriteUninstaller "$INSTDIR\Uninstall.exe"
  WriteRegStr HKCU "Software\FoamStudio" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "FoamStudio ${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "FoamStudio"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\FoamStudio.exe"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Uninstall.exe"'
  WriteRegStr HKCU "${UNINSTKEY}" "QuietUninstallString" '"$INSTDIR\Uninstall.exe" /S'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  ${GetSize} "$INSTDIR" "/S=0K" $0 $1 $2
  IntFmt $0 "0x%08X" $0
  WriteRegDWORD HKCU "${UNINSTKEY}" "EstimatedSize" "$0"
SectionEnd

Section "$(SecDesk)" SecDesktop
  CreateShortCut "$DESKTOP\FoamStudio.lnk" "$INSTDIR\FoamStudio.exe" "" "$INSTDIR\FoamStudio.exe" 0
SectionEnd

Section "Uninstall"
  Delete "$DESKTOP\FoamStudio.lnk"
  RMDir /r "$SMPROGRAMS\FoamStudio"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\app"
  Delete "$INSTDIR\FoamStudio.exe"
  Delete "$INSTDIR\Uninstall.exe"
  ; OpenFOAM: remove everything except runs\ (user cases)
  FindFirst $0 $1 "${OFDIR}\*"
  ${DoWhile} $1 != ""
    ${If} $1 != "."
    ${AndIf} $1 != ".."
    ${AndIf} $1 != "runs"
      ${If} ${FileExists} "${OFDIR}\$1\*"
        RMDir /r "${OFDIR}\$1"
      ${Else}
        Delete "${OFDIR}\$1"
      ${EndIf}
    ${EndIf}
    FindNext $0 $1
  ${Loop}
  FindClose $0
  RMDir "${OFDIR}\runs"
  RMDir "${OFDIR}"
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegKey HKCU "Software\FoamStudio"
SectionEnd

Function un.onInit
  !insertmacro MUI_UNGETLANGUAGE
FunctionEnd

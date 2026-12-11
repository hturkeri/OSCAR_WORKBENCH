; FoamStudio per-user installer (no administrator rights, everything bundled)
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor /SOLID lzma
SetCompressorDictSize 64

!define APPNAME "FoamStudio"
!define VERSION "1.0.0"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\FoamStudio"

Name "${APPNAME} ${VERSION}"
OutFile "FoamStudio-Setup-${VERSION}.exe"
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

Var FoamDir

!define MUI_ICON "payload\app\foamstudio.ico"
!define MUI_UNICON "payload\app\foamstudio.ico"
!define MUI_ABORTWARNING

!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY

; second directory page: OpenFOAM installation folder
!define MUI_PAGE_HEADER_TEXT "$(FoamHeader)"
!define MUI_PAGE_HEADER_SUBTEXT "$(FoamSub)"
!define MUI_DIRECTORYPAGE_TEXT_TOP "$(FoamTop)"
!define MUI_DIRECTORYPAGE_TEXT_DESTINATION "$(FoamDest)"
!define MUI_DIRECTORYPAGE_VARIABLE $FoamDir
!define MUI_DIRECTORYPAGE_VERIFYONLEAVE
!define MUI_PAGE_CUSTOMFUNCTION_LEAVE FoamLeave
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

LangString FoamHeader ${LANG_TURKISH} "OpenFOAM Kurulumu"
LangString FoamHeader ${LANG_ENGLISH} "OpenFOAM Installation"
LangString FoamSub ${LANG_TURKISH} "FoamStudio'nun kullanacağı OpenFOAM v2412 klasörünü seçin."
LangString FoamSub ${LANG_ENGLISH} "Choose the OpenFOAM v2412 folder FoamStudio will use."
LangString FoamTop ${LANG_TURKISH} "etc\ ve platforms\ klasörlerini içeren OpenFOAM paketini seçin (ör. ...\OpenFOAM-v2412-Windows-x64). Daha sonra FoamStudio içinden File > Preferences ile değiştirilebilir."
LangString FoamTop ${LANG_ENGLISH} "Select the OpenFOAM package folder that contains etc\ and platforms\ (e.g. ...\OpenFOAM-v2412-Windows-x64). It can be changed later in File > Preferences."
LangString FoamDest ${LANG_TURKISH} "OpenFOAM klasörü"
LangString FoamDest ${LANG_ENGLISH} "OpenFOAM folder"
LangString FoamMissing ${LANG_TURKISH} "Bu klasörde OpenFOAM bulunamadı (etc\controlDict yok).$\r$\nYine de devam edilsin mi? (Klasör daha sonra FoamStudio içinden seçilebilir.)"
LangString FoamMissing ${LANG_ENGLISH} "No OpenFOAM installation found here (etc\controlDict missing).$\r$\nContinue anyway? (The folder can be chosen later inside FoamStudio.)"
LangString SecMain ${LANG_TURKISH} "FoamStudio (gerekli)"
LangString SecMain ${LANG_ENGLISH} "FoamStudio (required)"
LangString SecDesk ${LANG_TURKISH} "Masaüstü kısayolu"
LangString SecDesk ${LANG_ENGLISH} "Desktop shortcut"

Function .onInit
  !insertmacro MUI_LANGDLL_DISPLAY
  StrCpy $FoamDir ""
  ; prefer the OpenFOAM v2412 + FGM package (FGM solvers, MS-MPI)
  ${If} ${FileExists} "$EXEDIR\OpenFOAM-v2412-FGM-Windows-x64-MPI\etc\controlDict"
    StrCpy $FoamDir "$EXEDIR\OpenFOAM-v2412-FGM-Windows-x64-MPI"
  ${ElseIf} ${FileExists} "$EXEDIR\..\OpenFOAM-v2412-FGM-Windows-x64-MPI\etc\controlDict"
    GetFullPathName $FoamDir "$EXEDIR\..\OpenFOAM-v2412-FGM-Windows-x64-MPI"
  ${ElseIf} ${FileExists} "$PROFILE\Downloads\OpenFOAM-v2412-FGM-Windows-x64-MPI\etc\controlDict"
    StrCpy $FoamDir "$PROFILE\Downloads\OpenFOAM-v2412-FGM-Windows-x64-MPI"
  ${ElseIf} ${FileExists} "C:\CFD\OpenFOAM-v2412-FGM\etc\controlDict"
    StrCpy $FoamDir "C:\CFD\OpenFOAM-v2412-FGM"
  ${ElseIf} ${FileExists} "$EXEDIR\OpenFOAM-v2412-Windows-x64\etc\controlDict"
    StrCpy $FoamDir "$EXEDIR\OpenFOAM-v2412-Windows-x64"
  ${ElseIf} ${FileExists} "$EXEDIR\..\OpenFOAM-v2412-Windows-x64\etc\controlDict"
    GetFullPathName $FoamDir "$EXEDIR\..\OpenFOAM-v2412-Windows-x64"
  ${ElseIf} ${FileExists} "$EXEDIR\etc\controlDict"
    StrCpy $FoamDir "$EXEDIR"
  ${ElseIf} ${FileExists} "$DESKTOP\projeler\openfoam-v2412\OpenFOAM-v2412-Windows-x64\etc\controlDict"
    StrCpy $FoamDir "$DESKTOP\projeler\openfoam-v2412\OpenFOAM-v2412-Windows-x64"
  ${ElseIf} ${FileExists} "C:\CFD\OpenFOAM-v2412\etc\controlDict"
    StrCpy $FoamDir "C:\CFD\OpenFOAM-v2412"
  ${Else}
    StrCpy $FoamDir "$DESKTOP"
  ${EndIf}
FunctionEnd

Function FoamLeave
  ${IfNot} ${FileExists} "$FoamDir\etc\controlDict"
    MessageBox MB_YESNO|MB_ICONEXCLAMATION "$(FoamMissing)" IDYES +2
    Abort
  ${EndIf}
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
  ; OpenFOAM folder chosen on the previous page -> app\site.json
  ${If} ${FileExists} "$FoamDir\etc\controlDict"
    ${WordReplace} "$FoamDir" "\" "/" "+" $0
    FileOpen $1 "$INSTDIR\app\site.json" w
    FileWrite $1 '{"foam_root": "$0"}'
    FileClose $1
  ${EndIf}
  CreateDirectory "$SMPROGRAMS\FoamStudio"
  CreateShortCut "$SMPROGRAMS\FoamStudio\FoamStudio.lnk" "$INSTDIR\FoamStudio.exe" "" "$INSTDIR\FoamStudio.exe" 0
  CreateShortCut "$SMPROGRAMS\FoamStudio\FoamStudio (debug console).lnk" "$INSTDIR\FoamStudio.exe" "--debug" "$INSTDIR\FoamStudio.exe" 0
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
  RMDir "$INSTDIR"
  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegKey HKCU "Software\FoamStudio"
SectionEnd

Function un.onInit
  !insertmacro MUI_UNGETLANGUAGE
FunctionEnd

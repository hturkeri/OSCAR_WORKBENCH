; MiHAD Workbench (Milli Hesaplamalı Akışkanlar Dinamiği Yazılımı) — kullanıcı başına kurulum (yönetici yetkisi gerekmez)
; 2026.12.07: MitCad (taşınabilir), polyMesher v33.5, MCP sunucuları (workbench, polymesher, mitcad) + opencode yapılandırması,
;             persistCAD Qt6/OpenCASCADE çalışma zamanı gömülü (MSYS2 gerekmez), gömülü Python'a mcp 2.3.0
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor lzma
SetCompressorDictSize 64

!define APPNAME "MiHAD Workbench"
!define APPFULLNAME "MiHAD Workbench - Milli Hesaplamalı Akışkanlar Dinamiği Yazılımı"
!define OLDAPPNAME "MTAG Workbench"  ; önceki sürümlerin kısayollarını temizlemek için
!define APPID "MTAGWorkbench"
!define VERSION "2026.12.07"
!define PUBLISHER "TEI - Motor Tasarim Araclari Gelistirme"
!define UNINSTKEY "Software\Microsoft\Windows\CurrentVersion\Uninstall\${APPID}"

Name "${APPFULLNAME}"
OutFile "MiHAD_Workbench_Kurulum_${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\${APPNAME}"
InstallDirRegKey HKCU "Software\${APPID}" "InstallDir"
Icon "pkg\wb.ico"
UninstallIcon "pkg\wb.ico"
BrandingText "${APPNAME} ${VERSION}"
VIProductVersion "2026.12.7.0"
VIAddVersionKey "ProductName" "${APPFULLNAME}"
VIAddVersionKey "FileVersion" "${VERSION}"
VIAddVersionKey "ProductVersion" "${VERSION}"
VIAddVersionKey "CompanyName" "${PUBLISHER}"
VIAddVersionKey "FileDescription" "${APPNAME} Kurulumu"
VIAddVersionKey "LegalCopyright" "${PUBLISHER}"

!include "MUI2.nsh"
!define MUI_ICON "pkg\wb.ico"
!define MUI_UNICON "pkg\wb.ico"
!define MUI_ABORTWARNING
!define MUI_FINISHPAGE_RUN "$INSTDIR\MTAG_Workbench.exe"
!define MUI_FINISHPAGE_RUN_TEXT "MiHAD Workbench'i başlat"
!define MUI_FINISHPAGE_SHOWREADME "$INSTDIR\OPENCODE.md"
!define MUI_FINISHPAGE_SHOWREADME_TEXT "opencode ile kullanım notunu aç"
!define MUI_FINISHPAGE_SHOWREADME_NOTCHECKED
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH
!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Turkish"

Section "MiHAD Workbench" SecMain
  SectionIn RO
  SetShellVarContext current
  ; önceki sürümün program dosyalarını temizle (logs/, calisma/, calisma_mcp/ ve kullanıcı projeleri korunur)
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\workbench"
  RMDir /r "$INSTDIR\bilesenler"
  RMDir /r "$INSTDIR\mcp_servers"
  RMDir /r "$INSTDIR\araclar"
  SetOutPath "$INSTDIR"
  File /r "pkg\*.*"
  CreateDirectory "$INSTDIR\logs"
  CreateDirectory "$INSTDIR\bilesenler\mitcad\derleme_gunluk"
  CreateDirectory "$INSTDIR\bilesenler\mitcad\mcp_calisma"
  WriteUninstaller "$INSTDIR\Kaldir.exe"

  ; opencode: kurulum yollarıyla opencode.json (workbench, polymesher, mitcad MCP sunucuları)
  DetailPrint "opencode yapılandırması yazılıyor..."
  nsExec::ExecToLog '"$INSTDIR\python\python.exe" -I "$INSTDIR\araclar\opencode_ayarla.py"'
  Pop $0
  DetailPrint "opencode_ayarla.py çıkış kodu: $0"

  ; eski adla oluşturulmuş kısayolları kaldır
  RMDir /r "$SMPROGRAMS\${OLDAPPNAME}"
  Delete "$DESKTOP\${OLDAPPNAME}.lnk"
  CreateDirectory "$SMPROGRAMS\${APPNAME}"
  CreateShortCut "$SMPROGRAMS\${APPNAME}\${APPNAME}.lnk" "$INSTDIR\MTAG_Workbench.exe" "" "$INSTDIR\wb.ico"
  CreateShortCut "$SMPROGRAMS\${APPNAME}\opencode (MiHAD).lnk" "$INSTDIR\opencode_ac.bat" "" "$INSTDIR\wb.ico"
  CreateShortCut "$SMPROGRAMS\${APPNAME}\opencode ayari ve sinama.lnk" "$INSTDIR\opencode_ayarla.bat"
  CreateShortCut "$SMPROGRAMS\${APPNAME}\Kullanim Kilavuzu.lnk" "$INSTDIR\docs\KULLANIM.md"
  CreateShortCut "$SMPROGRAMS\${APPNAME}\Kaldir.lnk" "$INSTDIR\Kaldir.exe"
  CreateShortCut "$DESKTOP\${APPNAME}.lnk" "$INSTDIR\MTAG_Workbench.exe" "" "$INSTDIR\wb.ico"

  ; .wbpj ve .wbpz dosya ilişkilendirmesi (yalnız bu kullanıcı)
  WriteRegStr HKCU "Software\Classes\.wbpj" "" "MTAGWorkbench.Project"
  WriteRegStr HKCU "Software\Classes\.wbpz" "" "MTAGWorkbench.Project"
  WriteRegStr HKCU "Software\Classes\MTAGWorkbench.Project" "" "MiHAD Workbench Projesi"
  WriteRegStr HKCU "Software\Classes\MTAGWorkbench.Project\DefaultIcon" "" "$INSTDIR\wb.ico"
  WriteRegStr HKCU "Software\Classes\MTAGWorkbench.Project\shell\open\command" "" '"$INSTDIR\MTAG_Workbench.exe" "%1"'

  WriteRegStr HKCU "Software\${APPID}" "InstallDir" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayName" "${APPFULLNAME}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayVersion" "${VERSION}"
  WriteRegStr HKCU "${UNINSTKEY}" "Publisher" "${PUBLISHER}"
  WriteRegStr HKCU "${UNINSTKEY}" "DisplayIcon" "$INSTDIR\wb.ico"
  WriteRegStr HKCU "${UNINSTKEY}" "InstallLocation" "$INSTDIR"
  WriteRegStr HKCU "${UNINSTKEY}" "UninstallString" '"$INSTDIR\Kaldir.exe"'
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoModify" 1
  WriteRegDWORD HKCU "${UNINSTKEY}" "NoRepair" 1
  System::Call 'shell32::SHChangeNotify(i 0x08000000, i 0, p 0, p 0)'
SectionEnd

Section "Uninstall"
  SetShellVarContext current
  Delete "$DESKTOP\${APPNAME}.lnk"
  RMDir /r "$SMPROGRAMS\${APPNAME}"
  RMDir /r "$INSTDIR\python"
  RMDir /r "$INSTDIR\workbench"
  RMDir /r "$INSTDIR\bilesenler"
  RMDir /r "$INSTDIR\mcp_servers"
  RMDir /r "$INSTDIR\araclar"
  RMDir /r "$INSTDIR\docs"
  RMDir /r "$INSTDIR\ornekler"
  RMDir /r "$INSTDIR\.pm_mcp"
  RMDir /r "$INSTDIR\.wb_mcp"
  Delete "$INSTDIR\*.exe"
  Delete "$INSTDIR\*.bat"
  Delete "$INSTDIR\*.py"
  Delete "$INSTDIR\*.md"
  Delete "$INSTDIR\*.txt"
  Delete "$INSTDIR\opencode.json"
  Delete "$INSTDIR\wb.ico"
  RMDir "$INSTDIR"   ; logs/, calisma/, calisma_mcp/ ya da kullanıcı dosyaları varsa klasör kalır
  DeleteRegKey HKCU "Software\Classes\MTAGWorkbench.Project"
  ReadRegStr $0 HKCU "Software\Classes\.wbpj" ""
  StrCmp $0 "MTAGWorkbench.Project" 0 +2
    DeleteRegKey HKCU "Software\Classes\.wbpj"
  ReadRegStr $0 HKCU "Software\Classes\.wbpz" ""
  StrCmp $0 "MTAGWorkbench.Project" 0 +2
    DeleteRegKey HKCU "Software\Classes\.wbpz"
  DeleteRegKey HKCU "${UNINSTKEY}"
  DeleteRegKey HKCU "Software\${APPID}"
SectionEnd

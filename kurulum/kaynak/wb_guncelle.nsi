; MiHAD Workbench guncelleme kurulumu: var olan kurulumun workbench\, docs\, bilesenler\polymesher ve
; bilesenler\mitcad\uygulama (MitCad) klasorlerini gunceller. python\, OpenFOAM, OSCAR, persistCAD vb. dokunulmaz.
; Uretim: wb_guncelle_hazirla.sh (pkg/ klasorunu doldurur), sonra `makensis -DVERSION=<tarih> wb_guncelle.nsi`.
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor lzma

!define APPNAME "MiHAD Workbench"
!define APPID "MTAGWorkbench"
!ifndef VERSION
  !define VERSION "0"
!endif

Name "${APPNAME} güncellemesi ${VERSION}"
OutFile "MiHAD_Workbench_Guncelleme_${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\${APPNAME}"
InstallDirRegKey HKCU "Software\${APPID}" "InstallDir"
BrandingText "${APPNAME} ${VERSION}"

!include "MUI2.nsh"
!define MUI_DIRECTORYPAGE_TEXT_TOP "Güncellenecek MiHAD Workbench kurulum klasörünü seçin (içinde workbench ve bilesenler olmalı). Workbench ve MitCad kapalı olmalı."
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Turkish"

Function .onVerifyInstDir
  IfFileExists "$INSTDIR\workbench\*.*" 0 yok
  IfFileExists "$INSTDIR\bilesenler\*.*" 0 yok
  Return
  yok:
    Abort
FunctionEnd

Section "Workbench"
  ; onceki Python kodu workbench_onceki\ olarak saklanir (geri donus icin)
  RMDir /r "$INSTDIR\workbench_onceki"
  Rename "$INSTDIR\workbench" "$INSTDIR\workbench_onceki"
  SetOutPath "$INSTDIR"
  File /r "pkg\workbench"
  File /r "pkg\docs"
  DetailPrint "Workbench güncellendi (önceki: workbench_onceki)"
SectionEnd

Section "polyMesher"
  IfFileExists "$INSTDIR\bilesenler\polymesher\polyMesher.exe" 0 +2
    CopyFiles /SILENT "$INSTDIR\bilesenler\polymesher\polyMesher.exe" "$INSTDIR\bilesenler\polymesher\polyMesher_onceki.exe"
  SetOutPath "$INSTDIR\bilesenler\polymesher"
  File /r "pkg\bilesenler\polymesher\*.*"
  DetailPrint "polyMesher güncellendi (önceki exe: polyMesher_onceki.exe)"
SectionEnd

Section "MitCad"
  ; eski tasinabilir MitCad uygulama_onceki\ olarak saklanir
  RMDir /r "$INSTDIR\bilesenler\mitcad\uygulama_onceki"
  IfFileExists "$INSTDIR\bilesenler\mitcad\uygulama\*.*" 0 +2
    Rename "$INSTDIR\bilesenler\mitcad\uygulama" "$INSTDIR\bilesenler\mitcad\uygulama_onceki"
  SetOutPath "$INSTDIR\bilesenler\mitcad"
  File /r "pkg\bilesenler\mitcad\*.*"
  DetailPrint "MitCad güncellendi: $INSTDIR\bilesenler\mitcad\uygulama\bin\mitcad.exe (önceki: uygulama_onceki)"
SectionEnd

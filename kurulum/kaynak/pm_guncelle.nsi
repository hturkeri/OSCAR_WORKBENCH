; MiHAD Workbench - polyMesher (MiMesh) guncelleme kurulumu. Var olan Workbench kurulumunun
; bilesenler\polymesher klasorunu yeni polyMesher (OCCT + MiMesh exe, DLL'ler, GUI) ile gunceller.
; Uretim: pm_guncelle_hazirla.sh (pkg_pm/ klasorunu doldurur), sonra `makensis -DVERSION=<tarih> pm_guncelle.nsi`.
Unicode true
ManifestDPIAware true
RequestExecutionLevel user
SetCompressor /SOLID lzma

!define APPNAME "MiHAD Workbench"
!define APPID "MTAGWorkbench"
!ifndef VERSION
  !define VERSION "0"
!endif

Name "${APPNAME} - polyMesher (MiMesh) güncellemesi ${VERSION}"
OutFile "MiHAD_polyMesher_MiMesh_Guncelleme_${VERSION}.exe"
InstallDir "$LOCALAPPDATA\Programs\${APPNAME}"
InstallDirRegKey HKCU "Software\${APPID}" "InstallDir"
BrandingText "${APPNAME} polyMesher ${VERSION}"

!include "MUI2.nsh"
!define MUI_DIRECTORYPAGE_TEXT_TOP "Güncellenecek MiHAD Workbench kurulum klasörünü seçin (içinde bilesenler\polymesher olmalı)."
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_LANGUAGE "Turkish"

Function .onVerifyInstDir
  IfFileExists "$INSTDIR\bilesenler\polymesher\*.*" +2
    Abort
FunctionEnd

Section "polyMesher"
  SetOutPath "$INSTDIR\bilesenler\polymesher"
  ; eski exe'yi yedekle (geri donus icin)
  IfFileExists "$INSTDIR\bilesenler\polymesher\polyMesher.exe" 0 +2
    CopyFiles /SILENT "$INSTDIR\bilesenler\polymesher\polyMesher.exe" "$INSTDIR\bilesenler\polymesher\polyMesher_onceki.exe"
  File /r "pkg_pm\*.*"
  DetailPrint "polyMesher güncellendi: $INSTDIR\bilesenler\polymesher (önceki exe: polyMesher_onceki.exe)"
SectionEnd

## MTAG Workbench — Windows kurulumu (2026.11.30)

**Kurulum:** bu klasörü indirin (ya da depoyu klonlayın) ve `birlestir_ve_kur.bat`'a çift tıklayın. Betik
4 parçayı (`*.exe.parca00..03`, GitHub'ın 100 MB dosya sınırı nedeniyle bölündü) birleştirir, SHA-256'yı
doğrular ve kurulumu başlatır. Elle: `copy /b MTAG_Workbench_Kurulum_2026.11.30.exe.parca00+...parca01+...parca02+...parca03 MTAG_Workbench_Kurulum_2026.11.30.exe`.

Yönetici yetkisi gerektirmeyen, kullanıcı başına kurulum. Kurulumdan sonra ek paket gerekmez.

- Kurulum yeri: `%LOCALAPPDATA%\Programs\MTAG Workbench` (değiştirilebilir)
- Başlat menüsü ve masaüstü kısayolu, `.wbpj` / `.wbpz` ilişkilendirmesi (yalnız bu kullanıcı)
- Denetim Masası ▸ Programlar'dan kaldırılabilir (`logs/` ve kullanıcı dosyaları korunur)

**İçerik:** gömülü Python 3.11 (PySide6, PyQt5, VTK, OCP, NumPy, SciPy, Matplotlib, PyVista, pyqtgraph, h5py,
Cantera, openpyxl; MSVC çalışma zamanı dahil), OpenFOAM v2106 Windows çalışma zamanı + MS-MPI (app-local),
polyMesher + Gmsh 4.15, persistCAD, Swirler Designer, OSCAR FoamStudio. Komut satırı/journal: `mtagwb.bat`.

**Bilinen eksik:** persistCAD'in Qt6/OpenCASCADE DLL'leri bu sürümde gömülü değil. MSYS2 CLANG64
(`%USERPROFILE%\msys64`) kurulu olmayan bilgisayarlarda Geometri hücresinde persistCAD açılmaz; diğer her şey
(Swirler Designer → polyMesher → OSCAR dahil) çalışır. Bir sonraki sürümde eklenecek.

SHA-256: `e7e7e33ecf2a57387e91c98fce2fa10fb1eb603aa3c1d3066fdc1ba38f7ceda8`

# Bileşen ikililerini derleme ve yerleştirme

Depo kaynak kodla birlikte derlenmiş Windows ikililerini de içerir. Aşağıdakiler ikilileri kaynaktan yeniden
üretmek içindir. persistCAD çalışma zamanı DLL'leri `kurulum/kaynak/dll_closure.py <msys64/clang64> bilesenler/persistcad/bin`
ile toplanır (Qt eklentileri + `qt.conf`). İkililer yokken Workbench açılır;
ilgili hücre "bileşen bulunamadı" uyarısı verir. `run_windows_demo.bat` sahte motorlarla çalışır.

## persistCAD → `bilesenler/persistcad/bin/`
- Gereken: MSYS2 CLANG64 (Qt6, OpenCASCADE 7.6+, CMake, Ninja), `%USERPROFILE%\msys64`.
- MSYS2 CLANG64 kabuğunda:
  ```sh
  cd bilesenler/persistcad
  cmake -S . -B build-clang64 -G Ninja -DCMAKE_BUILD_TYPE=Release
  ninja -C build-clang64 persistcad persistcad_runner pc_mkapp pc_kesit pc_drawing_cli
  ```
- `build-clang64/bin/*.exe` → `bin/`, `build-clang64/share` → `share/`. Ayrıntı: `bilesenler/persistcad/README.md`,
  `scripts/windows`. Çalışma zamanında Workbench `msys64\clang64\bin`'i PATH'e ekler.

## polyMesher → `bilesenler/polymesher/`
- `polyMesher.exe` ve `gmsh-4.15.dll` (Gmsh 4.15.2 SDK). Derleme komutları: `bilesenler/polymesher/DERLEME.txt`.
- Büyük örnek geometriler (`ornek/CRM_*.step`) depoda yoktur.

## OSCAR / OpenFOAM v2106 Windows çalışma zamanı → `bilesenler/oscar/openfoam/bin/`
- WSL/MinGW çapraz derlenmiş OpenFOAM v2106 çözücüleri, yardımcıları ve EWT/FGM kütüphaneleri; `mpi/` MS-MPI.
- OSCAR'a özgü kaynaklar: `bilesenler/oscar/fgm/` (FGM/EWT kütüphaneleri, öğreticiler), paketleme:
  `bilesenler/oscar/packaging/` (`build_oscar_installer.ps1`, `prepare_full_bundle.py`, `oscar-installer.iss`).
- Üst akış OpenFOAM v2106 kaynakları (`sources/OpenFOAM-v2106-sources.tar.gz`) depoda yoktur:
  https://dl.openfoam.com/source/v2106/ adresinden alınır. Lisanslar: `bilesenler/oscar/openfoam/licenses/`.
- Linux'ta sistemdeki OpenFOAM kullanılabilir (Seçenekler ▸ OpenFOAM kökü).

## Swirler Designer
- Derleme gerekmez; `cadquery-ocp` vb. `requirements-swirler.txt` ile `install_windows.bat` kurar.

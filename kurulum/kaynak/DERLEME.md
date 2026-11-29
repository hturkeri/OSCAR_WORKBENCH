# Kurulum exe'sini yeniden üretme (Linux)

1. Taşınabilir CPython 3.11 (python-build-standalone, `x86_64-pc-windows-msvc-install_only`) → `pkg/python/`
2. Paketler: `pip install --target pkg/python/Lib/site-packages --platform win_amd64 --python-version 3.11
   --implementation cp --abi cp311 --only-binary=:all: -r requirements-kurulum.txt`; MSVC DLL'leri
   (`msvcp140*.dll`) `pkg/python/`'a.
3. `git archive HEAD` → `pkg/` (tests ve geliştirme betikleri hariç) + derlenmiş bileşenler:
   `bilesenler/oscar/openfoam/{bin,mpi}`, `bilesenler/persistcad/{bin,share}`, `bilesenler/polymesher/{polyMesher.exe,gmsh-4.15.dll}`.
4. persistCAD çalışma zamanı: `python dll_closure.py <msys64/clang64> pkg/bilesenler/persistcad/bin`.
5. Başlatıcı: `x86_64-w64-mingw32-windres` (wb.ico) + `x86_64-w64-mingw32-gcc -O2 -municode -mwindows launcher.c -static`
   → `pkg/MTAG_Workbench.exe`.
6. `makensis mtagwb.nsi` (pkg/ ile aynı klasörde).

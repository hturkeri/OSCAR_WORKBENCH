# Kurulum exe'sini yeniden üretme (Linux)

1. Taşınabilir CPython 3.11 (python-build-standalone, `x86_64-pc-windows-msvc-install_only`) → `pkg/python/`
   (2026.12.07: 2026.11.30 kurulumunun `python/` klasörü yeniden kullanıldı).
2. Paketler: `pip install --target pkg/python/Lib/site-packages --platform win_amd64 --python-version 3.11
   --implementation cp --abi cp311 --only-binary=:all: -r requirements-kurulum.txt`; MSVC DLL'leri
   (`msvcp140*.dll`) `pkg/python/`'a. Linux'ta pip Windows tekerleğini kurmayı reddederse: `pip download` +
   tekerlekleri `unzip` ile site-packages'a açın (2026.12.07'de `mcp==2.3.0` ve bağımlılıkları böyle eklendi;
   var olan paketlerin üzerine yazılmadı).
3. Bileşenler: geliştirme makinesinde `python3 paket_hazirla.py <ANSYS_WORKBENCH> <msys64/clang64> <çıktı> <grup>`
   (grup: kaynak, oscar, persistcad, polymesher, mitcad, persistcad_dll) → `pkg/` altına açılır. Seçim:
   workbench, docs, mcp_servers (tests hariç), ornekler (küçük dosyalar), bilesenler/{oscar, oscar_private, swirler,
   persistcad (bin+share+src+docs; Qt6/OCCT DLL kapanışı bin/ içinde), polymesher (exe, gmsh dll, GUI, docs, küçük
   örnekler), mitcad (uygulama/ taşınabilir sürüm + .bat/.md)}.
4. Kurulum kökü: `MTAG_Workbench.exe` (başlatıcı, launcher.c), `mtagwb.bat`, `wb.ico`, `AGENTS.md`, `OPENCODE.md`,
   `opencode_ac.bat`, `opencode_ayarla.bat`, `araclar/opencode_ayarla.py`; `ornek_*.bat` gömülü `python\` kullanır.
5. Başlatıcı: `x86_64-w64-mingw32-windres` (wb.ico) + `x86_64-w64-mingw32-gcc -O2 -municode -mwindows launcher.c -static`.
6. `TMPDIR=<geniş disk> makensis mtagwb.nsi` (pkg/ ile aynı klasörde). Not: 2.7 GB veride `/SOLID lzma` makensis
   3.09'u "Bus error" ile düşürür; katı olmayan `lzma` kullanılır (exe ~875 MB, 2 çekirdekte ~25 dk).
7. Yayın: exe'yi depoya **eklemeyin** (`.gitignore` engeller). GitHub ▸ Releases ▸ *Draft a new release*, etiket
   `kurulum-<tarih>`, exe'yi sürükleyip bırakın (dosya başına 2 GB sınırı, bölmeye gerek yok). `SHA256SUMS.txt`,
   `dogrula_ve_kur.bat` ve `OKUBENI.md`'deki tarih/özet değerlerini güncelleyin.

## polyMesher (MiMesh) güncelleme kurulumu

Tam kurulumu yeniden üretmeden yalnız `bilesenler\polymesher`'ı güncelleyen küçük kurulum (~90 MB):
`kurulum/kaynak/pm_guncelle_hazirla.sh <depo> <klasör>` (yükü `pkg_pm/` altına toplar; exe MiMesh içermiyorsa durur),
`pm_guncelle.nsi`'yi aynı klasöre kopyalayıp `makensis -DVERSION=<tarih> pm_guncelle.nsi`. Kurulum klasörünü
kayıt defterinden (HKCU\Software\MTAGWorkbench\InstallDir) bulur; önceki exe `polyMesher_onceki.exe` olarak saklanır.

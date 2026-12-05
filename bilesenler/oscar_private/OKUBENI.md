# OSCAR Private

Özgün, bağımsız bir sonlu hacim CFD çözücüsü (TEI MTAG). Workbench (Python) tarafından vaka JSON'u ile sürülür;
sonuç `summary.json`, `residuals.csv`, `result.vtu`, `boundary.vtp` olarak yazılır.

## Bağımlılık yasağı
Hiçbir açık kaynak/üçüncü taraf koda bağımlılık YOKTUR: yalnız **C++17 standart kütüphanesi**. JSON okuyucu,
doğrusal çözücüler (PCG, PBiCGStab, AMG), ağ okuyucu (OpenFOAM polyMesh *dosya biçimi*), VTK XML yazıcı
bu kaynakta özgün olarak yazılmıştır. OpenFOAM, PETSc, Eigen, nlohmann/json vb. eklenmez; `#include` yalnız `src/` içi
başlıklar ve standart başlıklar olabilir. Test betikleri yalnız Python standart kütüphanesi (+ isteğe bağlı numpy) kullanır.

## Dizin yapısı
```
oscar_private/
  src/                 tüm C++ kaynağı (*.hpp, *.cpp)
  tests/cases/*.json   doğrulama vakaları (poiseuille, cavity, conduction, heated_channel, turbulent_channel)
  tests/referans/*.json  regresyon referansları (summary.json) — 4 laminer/ısıl vaka
  tests/vturead.py     result.vtu / boundary.vtp okuyucu (numpy)
  tests/regresyon.py   L1-L4 regresyon betiği
  derle.sh             Linux/VM derleme (çıktı klasör DIŞINA)
  derle_windows.sh     MinGW-w64 ile statik Windows exe (çıktı bin/oscar_private.exe; İP-4)
  docs/SOZLESME.md     Python <-> çözücü dosya sözleşmesi (DONDURULDU)
```

## Derleme
Linux / VM (g++ >= 9, C++17):
```
bash derle.sh                  # çıktı: $HOME/op_build/oscar_private
bash derle.sh /yol/oscar_private
```
Eşdeğer elle komut: `g++ -std=c++17 -O2 -Wall -Wextra -o oscar_private src/*.cpp` — **0 uyarı** şarttır;
`derle.sh` uyarı görürse hata ile çıkar.
Windows exe (bulutta/Linux'ta, `x86_64-w64-mingw32-g++` ile): `bash derle_windows.sh [çıktı]` -> `bin/oscar_private.exe` (statik; yalnız KERNEL32/msvcrt). `derle.sh` çıktı yolu OP/ içindeyse reddeder.

## Çalıştırma
```
oscar_private <vaka.json> [--check] [--check-mesh] [--write-mesh <dizin>]
oscar_private --version
```
Göreli yollar (ağ yolu, `output.dir`) vaka dosyasının dizinine göredir. Çıktılar `output.dir` içine yazılır.
Durdurmak için vaka dizinine ya da çıktı dizinine `oscar_private.stop` dosyası konur. Çıkış kodları: 0 başarı, 1 hata, 2 kullanım. `--check` vakayı çözmeden doğrular. Hata durumunda çıktı dizinine `summary.json` (`status: error`) yazılır.
Ayrıntı: `docs/SOZLESME.md`.

## Regresyon
```
python3 tests/regresyon.py $HOME/op_build/oscar_private [$HOME/op_runs]
```
Vakaları çalışma dizinine (varsayılan `$HOME/op_runs`, OP/ dışında) kopyalayıp koşar; summary.json'u `tests/referans/` ile
(bağıl fark, eşik 1e-10, `elapsed_s` hariç) karşılaştırır; numpy varsa analitik ölçütleri (Poiseuille dp/dx ve profil,
kavite Ghia Re=100, iletim analitik, ısıtılan kanal Nu=7.541) tablo olarak yazar. Referansları bilinçli yenilemek için
`--referans-olustur` (yalnız mimar onayıyla).

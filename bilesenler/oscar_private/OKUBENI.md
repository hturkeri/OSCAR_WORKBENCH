# OSCAR Private

Özgün, bağımsız bir sonlu hacim CFD çözücüsü (TEI MTAG). Workbench (Python) tarafından vaka JSON'u ile sürülür;
sonuç `summary.json`, `residuals.csv`, `result.vtu`, `boundary.vtp` olarak yazılır.

## Bağımlılık yasağı
Hiçbir açık kaynak/üçüncü taraf koda bağımlılık YOKTUR: yalnız **C++17 standart kütüphanesi**. JSON okuyucu,
doğrusal çözücüler (PCG, PBiCGStab, AMG), ağ okuyucu (OpenFOAM polyMesh *dosya biçimi*), VTK XML yazıcı
bu kaynakta özgün olarak yazılmıştır. OpenFOAM, PETSc, Eigen, nlohmann/json vb. eklenmez; `#include` yalnız `src/` içi
başlıklar ve standart başlıklar olabilir. Test betikleri yalnız Python standart kütüphanesi (+ isteğe bağlı numpy) kullanır.

**Tek istisna: HDF5 (+ onun kullandığı zlib)**, kayıt / restart dosyaları için (kullanıcı kararı 2026-12-11). Statik
bağlanır, `<hdf5.h>` yalnız `src/io/output/hdf5/H5File.cpp` içinde. Kurulum ve lisanslar: `ucuncu_taraf/OKUBENI.md`.
HDF5'siz derleme de çalışır (yalnız `.ocas.h5` / `.odat.h5` özellikleri hata verir). HDF5 testleri h5py (+ isteğe bağlı vtk) kullanır.

## Dizin yapısı
```
oscar_private/
  src/                 tüm C++ kaynağı, kategorilere ayrılmış (docs/KAYNAK_DUZENI.md):
    core/ mesh/ linearAlgebra/ discretisation/ models/ solvers/ parallel/ io/ apps/
  docs/KAYNAK_DUZENI.md  kaynak düzeni kuralı; tests/kaynak_duzeni.py her PR'da denetler
  tests/cases/*.json   doğrulama vakaları (poiseuille, zigzag_poiseuille, cavity, conduction, heated_channel, turbulent_channel,
                       turb_channel_20, turb_channel_20_standard ...)
  tests/referans/*.json  regresyon referansları (summary.json; elle eklenen "referans_notu" alanı karşılaştırılmaz)
  tests/vturead.py     result.vtu / boundary.vtp okuyucu (numpy)
  tests/regresyon.py   L1-L4 regresyon betiği
  tests/bit_karsilastir.py  iki regresyon koşusunu bit düzeyinde karşılaştırır (CI bit kapısı)
  tests/lisans_denetimi.py  temiz oda lisans denetimi (yasaklı belirteç + OpenFOAM'a karşı winnowing benzerliği)
  tests/foam_cikti_testi.py  OpenFOAM biçiminde alan çıktısı testi (output.foam, İP-F1)
  tests/rapor_testi.py  rapor çıktısı (output.reports) + sınır türbülans girişleri testi (İP-F2)
  tests/decomp_tool_testi.sh  ön ayrıştırma aracı (--decompose) eşdeğerlik/doğrulama testi (İP-8d2)
  derle.sh             Linux/VM derleme (çıktı klasör DIŞINA)
  derle_windows.sh     MinGW-w64 ile statik Windows exe (çıktı bin/oscar_private.exe; İP-4)
  docs/SOZLESME.md     Python <-> çözücü dosya sözleşmesi (DONDURULDU)
  docs/KAYIT_HDF5.md   HDF5 vaka/veri dosyaları (.ocas.h5/.odat.h5), restart, XDMF, paralel yazım
  ucuncu_taraf/        HDF5 + zlib statik derleme betiği (hdf5_derle.sh) ve lisans metinleri
  tests/hdf5_restart_testi.py, tests/hdf5_mpi_testi.sh   kayıt/restart testleri (G0 kapısı)
```

## Derleme
Linux / VM (g++ >= 9, C++17):
```
bash ucuncu_taraf/hdf5_derle.sh   # bir kez: HDF5 + zlib statik ($HOME/op_build/hdf5-linux, ~30 s); yoksa HDF5'siz derlenir
bash derle.sh                  # çıktı: $HOME/op_build/oscar_private
bash derle.sh /yol/oscar_private
```
Eşdeğer elle komut: `g++ -std=c++17 -O2 -Wall -Wextra -o oscar_private $(find src -name '*.cpp')` — **0 uyarı** şarttır;
`derle.sh` uyarı görürse hata ile çıkar.
Windows exe (bulutta/Linux'ta, `x86_64-w64-mingw32-g++` ile): `bash derle_windows.sh [çıktı]` -> `bin/oscar_private.exe` (statik; yalnız Windows sistem DLL'leri: KERNEL32, msvcrt, WS2_32, HDF5'li derlemede SHLWAPI). HDF5 için önce `bash ucuncu_taraf/hdf5_derle.sh --hedef mingw`. `derle.sh` çıktı yolu OP/ içindeyse reddeder.

## Çalıştırma
```
oscar_private <vaka.json> [--check] [--check-mesh] [--write-mesh <dizin>]
oscar_private --version
oscar_private <vaka.json> --np N                      # masaüstü paralel (tek süreç, N rank; tek parça çıktı)
oscar_private <vaka.json> --decompose N [--regions bolgeler.json]   # küme için ön ayrıştırma (processor<K>/)
oscar_private <vaka.json> --comm tcp|mpi [--reduce tree|mpi]        # küme: dağıtık çözüm (processor<rank>/ okur)
oscar_private <vaka.json | kök> --reconstruct [--time N]           # processor<K>/<N>/ -> <kök>/<N>/
oscar_private <vaka.json> [--np N | --comm ...] --restart results/oscar.odat.h5   # HDF5 kaydından sürdür (her rank sayısıyla)
```
HDF5 kayıt: vakada `"output": {"hdf5": {"enabled": true, "write_interval": 100}}` -> `results/oscar.ocas.h5` (ağ + ayarlar),
`results/oscar.odat.h5` (çözüm + geçmiş), `results/oscar.xmf` (ParaView). Ayrıntı: `docs/KAYIT_HDF5.md`.
Göreli yollar (ağ yolu, `output.dir`) vaka dosyasının dizinine göredir. Çıktılar `output.dir` içine yazılır.
Durdurmak için vaka dizinine ya da çıktı dizinine `oscar_private.stop` dosyası konur. Çıkış kodları: 0 başarı, 1 hata, 2 kullanım. `--check` vakayı çözmeden doğrular. Hata durumunda çıktı dizinine `summary.json` (`status: error`) yazılır.
Ayrıntı: `docs/SOZLESME.md`.

## Regresyon
```
python3 tests/regresyon.py $HOME/op_build/oscar_private [$HOME/op_runs]
```
Vakaları çalışma dizinine (varsayılan `$HOME/op_runs`, OP/ dışında) kopyalayıp koşar; summary.json'u `tests/referans/` ile
(bağıl fark, eşik 1e-10, `elapsed_s` hariç) karşılaştırır; numpy varsa analitik ölçütleri (Poiseuille dp/dx ve profil,
zikzak 25° ağda Poiseuille dp/dx ve ağ yakınsaması, aynı ağın 30° döndürülüp polyMesh olarak okunan
türevi (zigzag_rot30, zigzag_rot30_100), türbülanslı kanal T1b/T2 (Spalding ve `wall_function: standard`),
kavite Ghia Re=100, iletim analitik, ısıtılan kanal Nu=7.541) tablo olarak yazar. Referansları bilinçli yenilemek için
`--referans-olustur` (yalnız mimar onayıyla).

## CI (`.github/workflows/oscar-private.yml`)
`bilesenler/oscar_private/**`'a dokunan her PR'da ve main'e her push'ta:
1. **Linux** (ubuntu-24.04, gcc 13): `derle.sh` (0 uyarı) + `tests/regresyon.py` (13 koşu, referansa karşı).
2. **Bit kapısı:** PR'ın hedef dalı (taban) aynı koşucuda derlenir, PR'ın vaka tanımlarıyla koşulur;
   `tests/bit_karsilastir.py --yalniz-ortak taban yeni` ile `result.vtu`, `boundary.vtp`, `residuals.csv`, `summary.json`
   (`elapsed_s` hariç) ve döndürülmüş ağ dosyaları BİT DÜZEYİNDE aynı olmalı. Regresyon referansı (bağıl 1e-8) 1e-14'lük
   sabit değişikliğini kaçırır; bit kapısı yakalar. Bilerek sayısal sonuç değiştiren PR'a `sayisal-degisiklik` etiketi
   konur (kapı farkı raporlar, işi düşürmez) ve referanslar `--referans-olustur` ile gerekçeli yenilenir.
3. **Lisans denetimi:** `tests/lisans_denetimi.py --kaynak OpenFOAM-v2106 --oz-test` (ESI resmi kaynak paketi, SHA-256
   sabit). Yerelde `--kaynak` olmadan da koşar (benzerlik ATLANIR).
4. **Windows:** MinGW-w64 posix ile statik exe (`derle_windows.sh`, 0 uyarı) ve `windows-latest`'te regresyon.

Yerelde bit kapısı: iki ikiliyi derleyip aynı `regresyon.py` ile iki ayrı dizinde koşun, sonra
`python3 -B tests/bit_karsilastir.py <taban_dizini> <yeni_dizini>`.

## HPC / TCP iletişimi (İP-8c, İP-8c2)
`oscar_private <vaka.json> --comm tcp` : Slurm/PBS kümesinde rank'lar TCP ile bağlanır (MPI yok; HMAC-SHA256 kimlikli, paylaşılan sır dosyası).
İP-8b7'den beri çözüm dağıtıktır: önce `--decompose N` (N = rank sayısı), sonra her rank yalnız `processor<rank>/` okur. Slurm iş betiği, PBS örneği, yerel benzetim ve ağ sertleştirme ayrıntıları: `hpc/OKUBENI.md`.
`oscar_private --make-secret <dosya>` sır dosyası üretir. Testler: `python3 tests/par_tcp_calistir.py`, `python3 tests/hpc_simulasyon.py <ikili>`.

## Ön ayrıştırma (İP-8d2) — `--decompose`
`oscar_private <vaka.json> --decompose N [--method rcb|graph] [--threads T]` : büyük ağı (hedef 80-100 M polihedral hücre, tek
düğüm, çok iş parçacıklı) N parçaya böler; `<vaka kökü>/processor<K>/constant/polyMesh` (ikili) + `*ProcAddressing` + kökte
`decomp.json` yazar. Global `Mesh` kurulmaz: ikili polyMesh akışlı olarak 32 bit kompakt dizilere okunur (ölçülen tepe bellek
~0.25 kB/hücre altıyüzlü, ~0.35 kB/hücre polihedral). Kökte `processor*` varsa HATA verir (silmez, üzerine yazmaz).
Ayrıntı: `docs/SOZLESME.md` (Komut satırı), test: `bash tests/decomp_tool_testi.sh [--catal <polyMesh>]`.

## OpenFOAM biçiminde sonuç (FoamStudio) — `output.foam` (İP-F1)
Vaka JSON'unda isteğe bağlı:
```
"output": {"dir": "results",
           "foam": {"enabled": true, "format": "ascii", "pressure": "kinematic", "operating_pressure": 101325}}
```
Çözüm sonunda alanlar (`U p [k omega nut] [T] yPlus [wallHeatFlux]`) OpenFOAM vaka kökünde `<N>/` (N = iterasyon
sayısı) dizinine yazılır; vaka kökü `mesh.path`'in iki üstüdür (`…/constant/polyMesh`) ya da `output.foam.case_dir`.
Vaka kökünde `0/` yoksa yazılmaz (uyarı); `0/`'a dokunulmaz. `format`: `ascii` | `binary`; `pressure`: `kinematic`
(p/rho) | `absolute` (Pa + `operating_pressure`). Anahtar yoksa davranış değişmez. Ayrıntı: `docs/SOZLESME.md` (e).
Test: `python3 -B tests/foam_cikti_testi.py $HOME/op_build/oscar_private [$HOME/op_runs_foam]`.

## Raporlar (FoamStudio) — `output.reports` ve sınır türbülans girişleri (İP-F2)
Vaka JSON'unda isteğe bağlı rapor listesi (FoamStudio rapor tanımlarının çevirisi):
```
"output": {"reports": [
  {"name": "mdot_inlet", "kind": "surface", "operation": "mass-flow-rate", "field": "phi", "patch": "inlet"},
  {"name": "p_inlet",    "kind": "surface", "operation": "area-weighted-average", "field": "p", "patch": "inlet"},
  {"name": "T_ort",      "kind": "volume",  "operation": "volume-average", "field": "T"},
  {"name": "F_duvar",    "kind": "force",   "operation": "force", "patches": ["walls"]}]}
```
Her iterasyonda `<vaka kökü>/postProcessing/<name>/0/{surfaceFieldValue,volFieldValue,force}.dat` dosyasına OpenFOAM
işlev nesnesi biçiminde bir satır eklenir (kutu ağında `case_dir` yoksa `output.dir/postProcessing`); dosyalar koşu
başında yeniden oluşturulur. `phi`/`p` birimi `output.foam.pressure`'a göre: `kinematic` (m³/s, m²/s²) | `absolute`
(kg/s, Pa mutlak). Anahtar yoksa davranış birebir aynıdır. Ayrıntı: `docs/SOZLESME.md` (e2).
Sınır anahtarları: `viscosity_ratio` (ω = k/(ν r)), `k_value`, `omega_value` (doğrudan) — giriş ve basınç sınırı
geri akışı için. Test: `python3 -B tests/rapor_testi.py $HOME/op_build/oscar_private [$HOME/op_runs_rapor] [--workbench <kök>]`.

## Çarpıklık düzeltmesi (İP-3z, İP-3z2) — `numerics.skew_correction`
Rhie–Chow yüz akısında (HbyA)_f, yüz merkezine k·(∇U)_f ile taşınır (k = C_f − (C_P + (1−w)d)). İP-3z2 sınırlayıcısı
(varsayılan, anahtar gerekmez): |k| ≤ 0.5|d| kırpması + düzeltilmiş yüz hızının P, N ve yüz komşularının [min,max]
aralığına kıstırılması. İsteğe bağlı: `"numerics": {"skew_correction": {"enabled": true, "limit": 0.5, "bound": "neighbours"}}`
(`bound`: `none` | `cell` | `neighbours`; `enabled: false` düzeltmeyi kapatır). Seçim ölçümleri `tests/regresyon.py` başlık
belgesinde; sözleşme `docs/SOZLESME.md` (numerics).

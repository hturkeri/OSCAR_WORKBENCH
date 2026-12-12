# OSCAR Private mimari geçişi (Faz 0, madde 8)

Hedef: fiziğin tek `Solver` sınıfında toplandığı yapıdan, kullanıcının okuyup elle model ekleyebileceği modüler, nesne
yönelimli bir `src/` ağacına geçmek. Yöntem "strangler": her PR küçük bir parçayı yeni sınıflara taşır, eski kod geçiş
takma adlarıyla çalışmaya devam eder. Her PR'da kapılar: 13 regresyon koşusu bit düzeyinde aynı (CI bit kapısı +
`tests/bit_vakalar/` ek vakaları), 1M hücreli kavitede hız kaybı ≤ %5, lisans denetimi geçer.

## Hedef ağaç

Kesin ağaç, katman yönü ve "yeni dosya nereye?" karar ağacı: `docs/KAYNAK_DUZENI.md` (her PR'da
`tests/kaynak_duzeni.py` ile denetlenir).

```
src/
  core/              temel tipler, JSON, forRange, ThreadPool, ModelRegistry (adla model fabrikası)
  mesh/              Mesh, MeshTopology, MeshGeometry, CellFaceAddressing
  linearAlgebra/     LDU matris, Krylov çözücüler, AMG
  discretisation/
    fields/          CellField<Type>
    boundaryConditions/  BoundaryCondition<Type> + alan başına alt dizinler (temperature/, ...)
  models/
    turbulence/      türbülans modelleri (k-ω SST, k-ε ailesi) ve duvar işlemleri
  solvers/simple/    SIMPLE/SIMPLEC çözücü (Solver sınıfı, denklem montajı)
  parallel/          communication/ (Comm + arka uçlar), decomposition/ (bölümleme, ayrıştırma), context/ (ParContext)
  io/                case/ (vaka sözlüğü), mesh/ (polyMesh), output/ (VTK, OpenFOAM biçimi, raporlar)
  apps/              oscarPrivate/main.cpp, utilities/decompose, utilities/reconstruct
```

## Adım 1 (bu PR) — yapılanlar

| Parça | Dosya | Durum |
|---|---|---|
| Döngü katmanı `forRange` (seri; ileride iş parçacığı / stdpar / GPU) | `core/forRange.hpp` | parctx.hpp'den taşındı |
| Adla model fabrikası + `OSCAR_REGISTER_MODEL` | `core/ModelRegistry.hpp` | yeni |
| Ağ topolojisi / geometri ayrımı | `mesh/MeshTopology.hpp`, `mesh/MeshGeometry.hpp` | `Mesh` ikisinden türer; eski erişimler aynı |
| Hücre->yüz CSR (atomiksiz montaj) | `mesh/CellFaceAddressing.hpp` | Solver'dan taşındı |
| Alan sınıfı | `discretisation/fields/CellField.hpp` | sıcaklık (`Solver::TField`); `T`, `Tb` geçiş takma adları |
| Sınır koşulu taban sınıfı | `discretisation/boundaryConditions/BoundaryCondition.hpp` | yeni |
| 6 sıcaklık sınır koşulu | `discretisation/boundaryConditions/temperature/*.cpp` | enum `switch`'lerinin yerini aldı |
| Enerji denklemi montajı | `solver_energy.cpp` | seri yol da "yüz-hesapla, hücre-topla"; tüm döngüler forRange |

Seri yolda hücre listesi (CSR) eski "yüz döngüsünde saçma" yolunun ekleme sırasıyla aynı olduğundan sonuç bit
düzeyinde değişmez; paralel yol zaten bu montajı kullanıyordu.

## Adım 2 — hız sınır koşulları

`Solver::UField` (`CellField<Vec3>`; `U`, `Ub` takma adları) ve `velocity/` altında 6 sınıf (`wallVelocity`,
`inflowVelocity`, `massFlowInflowVelocity`, `openingVelocity`, `slipVelocity`, `emptyPlane`). Başlangıç sınır
değerleri, her iterasyondaki sınır güncellemesi ve momentum matrisinin sınır katkıları bu sınıflardan gelir.
`TransportBcContext` artık iki denklemde ortak (laminer yayınım + μt·turbFactor); sıcaklığın ısı akısı `qWall`,
`TField.boundaryFlux()`'ın takma adıdır. Vaka anahtarı `velocity_bc` (+ `velocity_bc_params`). Ek bit vakası `tb_vel`
(vektör giriş hızı, hareketli duvar, simetri).

## Adım 3 — basınç sınır koşulları

`Solver::PField` (`CellField<scalar>`; `p`, `pb` takma adları) ve `pressure/` altında `fixedPressure`,
`extrapolatedPressure`. Basınç denklemi (seri ve paralel) sınır tipine bakmaz: Dirichlet katkısı `fixesValue()` olan
yüzlere, değeri `pb`'den; sınır kütle akıları (başlangıç ve H/A) hızın sınır koşullarının `boundaryMassFlux`'ından.
Vaka anahtarı `pressure_bc` (+ `pressure_bc_params`). Böylece U, p, T'nin bütün sınır işlemleri sınıflarda; FlowBc
enum'u yalnız türbülans (k, ω, duvar mesafesi), gradyan (empty) ve raporlarda kaldı.

## Adım 4 — k ve ω sınır koşulları

`Solver::KField`, `Solver::OmegaField` (`k`, `omega`, `kb`, `omegab` takma adları) ve `turbulence/` altında
`inflowTurbulence`, `backflowTurbulence`, `wallModelValue`, `wallModelDirichlet` (ω, `omega_wall = menter`),
`extrapolatedTurbulence`. Giriş / geri akış değerleri ve duvar yüz değerleri türbülans modelinin işidir (bağlamda
`inletValues`, `backflowValues`; duvarda model yazar); koşullar matris katkısını ve duvar dışı yüz değerlerini verir.
`solveTurbScalar` alanı (`CellField`) alır; `omegaWallDirichlet_` bayrağı kalktı. Vaka anahtarları `k_bc`, `omega_bc`
(+ `_params`). Ek bit vakaları `tb_turb_menter` (duvara kadar çözümlü ω) ve `tb_turb_open` (türbülanslı açıklık, geri akış).

## Adım 5 — türbülans modeli arayüzü, k-ω SST kayıtlı model

`src/models/turbulence/TurbulenceModel.hpp`: adla kayıtlı model arayüzü (`initialise`, `correct`, `updateWallValues`,
`thermalWallFunction`). Vakadaki `physics.turbulence` değeri kayıt adıdır; bilinmeyen ad kayıtlı modelleri listeleyen
bir hatayla durur. k-ω SST `src/models/turbulence/kOmegaSST/kOmegaSST.cpp` (`KOmegaSST`, kayıt adı `k-omega-sst`) altına
taşındı: denklemler, F1/F2, duvar hücresi ω'sı ve üretimi, ν_t ve duvar yüzü işlemi (ω duvar değeri, duvar ν_t'si, y+).
`turbulence.cpp` modelden bağımsız altyapı olarak kaldı: duvar uzaklığı, duvar fonksiyonları (Spalding, Jayatilleke),
giriş / geri akış k, ω değerleri, `solveTurbScalar`, sınır değerlerinin tazelenmesi, ısıl duvar fonksiyonu, mut halosu ve
PARCHECK noktaları. Modeller çözücüye `S.` üzerinden erişir (`solver.hpp`, "Model API" bölümü; strangler süresince açık).
İşlemci yüzü enterpolasyonu `pfInterp` `solver_internal.hpp`'ye alındı. Yeni vaka anahtarı `turbulence.model_params`
(kullanıcı modelinin parametreleri). Şablon: `docs/sablon/sablonTurbulansModeli.cpp` (Prandtl karışım uzunluğu);
`tests/model_ekleme_testi.sh` onu kopyalayıp derler, seri ve `--np 2` koşar.

## Adım 6 — k-ε ailesi ve duvar işlemleri

Aynı `TurbulenceModel` arayüzüyle iki yeni kayıtlı model ve adla seçilen duvar işlemleri (yayımlanmış denklemlerden
yazıldı; OpenFOAM / Fluent kaynağı kullanılmadı):

| Kayıt adı | Dosya | Kaynak |
|---|---|---|
| `k-epsilon` | `turbulence/kEpsilon/kEpsilon.cpp` | Launder & Spalding (1974) |
| `realizable-k-epsilon` | `turbulence/kEpsilon/realizableKEpsilon.cpp` | Shih, Liou, Shabbir, Yang & Zhu (1995) |
| `standard-wall-functions` (duvar işlemi) | `turbulence/wallTreatments/standardWallFunctions.cpp` | Launder & Spalding (1974) |
| `enhanced-wall-treatment` (duvar işlemi) | `turbulence/wallTreatments/enhancedWallTreatment.cpp` | Wolfshtein (1969), Chen & Patel (1988), Jongen (1998), Kader (1981) |

Ortak gövde `KEpsilonBase` (k ve ε denklemleri, ε'nin kendi `CellField`'i ve `epsilon_bc` sınır koşulları, üretim
sınırlayıcısı); türetilen sınıf yalnız ε kaynağını ve C_μ'yü verir. Duvar işlemi arayüzü `WallTreatment`: duvar yasası
u+(y*), duvar hücresi üretim çarpanı, ε'nin cebirsel verildiği hücreler, iki katmanlı ν_t harmanı ve ısıl duvar
fonksiyonu. Vaka anahtarları: `physics.turbulence` = `k-epsilon` | `realizable-k-epsilon`, `turbulence.wall_treatment`,
`turbulence.production_limiter`, sınırda `epsilon_bc`. FoamStudio çeviricisi (MiHAD CFD → OSCAR Private) standart /
realizable k-ε ve near_wall = enhanced'i artık çevirir.

Altyapı değişiklikleri (k-ω SST bit düzeyinde aynı): `solveTurbScalar` alanın halosunu parametre alır (ε için),
`TurbulenceModel::wallHeatConductivity` (ısıl duvar fonksiyonu modelden), model nesnesi duvar uzaklığından sonra kurulur.

Doğrulama: `python3 -B tests/dogrulama_ke.py <cozucu>` (regresyona girmez, ~20 dk): kanal (Dean Cf), düz levha (White
Cf), geri basamak (Driver & Seegmiller x_r/H = 6.26) ve düşük giriş türbülanslı sağlamlık vakası.

## İş parçacığı havuzu (İP-8t)

`src/core/ThreadPool.hpp`: kalıcı işçiler (çağıran tid 0), `run(fn(tid))`, `barrier()`, sabit dilim `block()`; işçiler
kısa süre döner sonra uyur. `forRange(n, fn, pool)` havuz verilince aralığı sabit dilimlere böler (4096 altı seri).
Çözücü: `oscar_private vaka.json --threads T` (seri kip; 0 = donanım sayısı; `--np` ile birlikte verilemez).
`Solver::setThreadPool` havuzu üç LDU matrisine ve Gamg'ye geçirir.

Havuzda çalışanlar: momentum/enerji/gradyan forRange döngüleri, `LduMatrix::Amul` (hücre-topla: hücre başına yüzler artan
sırada, seri yüz döngüsüyle aynı toplama sırası), `residual`, GAMG `Csr::mul`, V-döngüsü vektör işlemleri, kısıtlama
(kaba hücre başına ince hücreler artan sırada toplanır), FCG güncellemeleri. İndirgemeler (iç çarpım, |r| toplamı) seri.

Gauss-Seidel düzleştirici iki kipte:
* `numerics.amg_smoother: gauss-seidel` (varsayılan): doğal sıralı GS. İş parçacıklı sürüm **dalga cepheli**: satır i,
  taramada kendinden önce güncellenen komşularının en büyük dalgasından sonraki dalgadadır; aynı dalgadaki satırlar
  paralel güncellenir ve seri taramayla aynı değerleri görür → sonuç seri GS ile ve taban ikiliyle **bit düzeyinde aynı**.
  Ortalama dalga genişliği 256'nın altındaysa (pair kümelemeli kaba seviyelerin çoğu) o seviye seri taranır.
* `numerics.amg_smoother: multicolor` (isteğe bağlı): açgözlü boyamalı çok renkli GS (ileri tarama renk 0..C-1, geri
  tarama ters). Her seviyede ölçeklenir; sonuç iş parçacığı sayısından bağımsızdır ama doğal sıralı GS'den farklıdır
  (1M kavitede FCG yinelemesi 262 → 277).

Ölçüm (2026-12-12, 4 çekirdekli bulut, 1M hücre laminer kavite, 6 iterasyon, toplam süre; ağ kurulumu dahil):

| düzleştirici | 1 iş p. | 2 iş p. | 4 iş p. | GAMG çözüm süresi 1 → 4 |
|---|---|---|---|---|
| taban ikili (havuzsuz) | 50.4 s | – | – | – |
| gauss-seidel (bit aynı) | 51.6 s | 48.6 s | 35.2 s | 42.0 → 29.0 s |
| multicolor | 61.4 s | 38.3 s | 25.6 s | 53.3 → 18.8 s |

Denetimler: 13 regresyon koşusu taban ile ve `--threads 4` ile bit düzeyinde aynı; 400×120 SST / k-ε / realizable+EWT,
200k hücreli ısıl kanal ve 1M kavite `--threads 1` ile `--threads 3/4` arasında result.vtu, boundary.vtp, residuals.csv
bayt bayt aynı (multicolor dahil); ThreadSanitizer (dalga cepheli ve çok renkli yollar) temiz.

Sıradaki: kalan seri kısımlar (ağ kurulumu, DILU/BiCGStab momentum çözücüsü, iç çarpımlar); `--np` ile birlikte rank
başına iş parçacığı; çok renkli kipte satırların renk sırasına dizilmesi (tek iş parçacığında %20 yavaşlığı gidermek için).

## Bilinçli olarak sonraya kalanlar

* **Vec3 alanlarının SoA'ya geçişi** (U, Sf, C, Cf): şimdilik yapı dizisi (x,y,z yan yana). Bütün çekirdekleri etkiler,
  hız ölçümüyle ayrı PR'da yapılacak. Skaler alanlar ve adresleme dizileri zaten düz dizidir.
* ~~**Dosya taşımaları**~~ yapıldı (2026-12-12, davranışsız; 14 regresyon koşusu + ek bit vakaları bit düzeyinde aynı):
  bütün dosyalar kategori dizinlerinde, `turbulence.cpp` → `solvers/simple/solver_turbulence.cpp` (Solver üyeleri).
  Kalan katman borcu (`docs/kaynak_duzeni.json` → `gecici_istisnalar`, 15 dosya çifti): türbülans modelleri
  `Solver`/`solver_internal`/`ParContext`'e doğrudan erişiyor (dar `TurbulenceContext` arayüzü gerekli); `case`
  model adlarını kayıttan doğruluyor ve `SolverControls`'u linsolve'dan alıyor; `linsolve.cpp` `ProcPatch` uyarlayıcısı.
  Gradyan/sınırlayıcı (`solvers/simple/solver_grad.cpp`) ve duvar fonksiyonları (`solver_turbulence.cpp`) Solver
  üyesi oldukları için şimdilik `solvers/` altında; sınıf olarak çıkarılınca `discretisation/gradSchemes/` ve
  `models/turbulence/wallTreatments/` altına geçecekler.
* Vec3 SoA ölçümü (`tests/soa_olcum_main.cpp`, 2026-12-11, 4 çekirdekli bulut, gcc 13 -O2): 1M hücrede SoA
  Vec3-yoğun çekirdeklerde %8-21 hızlı (Green-Gauss saçma 13.0 → 10.8 ms, toplama 10.3 → 9.5 ms, yüz akısı
  13.6 → 10.7 ms), 216k hücrede karışık (saçma %18 yavaş, yüz akısı %8 hızlı). Bu çekirdekler iterasyon süresinin küçük
  bir payı olduğundan CPU'da toplam kazanç birkaç yüzdeyi geçmez; SoA'nın asıl gerekçesi GPU (birleşik bellek erişimi).
  İki düzen bit düzeyinde aynı sonucu verir.
* Sıradaki adım: Vec3 alanlarının SoA'ya geçişi (karar bekliyor). k-ε için `epsilon_value` giriş anahtarı ve ε'nin
  ayrı çıktı alanı (şimdilik çıktıda ω = ε/(C_μ k)) sonraya kaldı.

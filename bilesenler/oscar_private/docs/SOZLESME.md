# OSCAR Private — Dosya Sözleşmesi (DONDURULDU)

Sürüm: vaka `oscar-private-case/1`, sonuç `oscar-private-result/1`, çözücü 0.1.0.
Kaynak: `src/io/case/case.cpp`, `src/mesh/mesh.cpp` (kutu ağı), `src/io/output/output.cpp` (`writeSummary`, `writeHistory`),
`src/solvers/simple/solver.cpp` (`Solver::run`), `src/apps/oscarPrivate/main.cpp`. Aşağıdakiler bu kaynaklardan birebir çıkarılmıştır.

> **DEĞİŞİKLİK KURALI.** Bu sözleşmedeki anahtar, tip, varsayılan, sütun, mesaj biçimi ve çıkış kodları
> yalnızca **mimar onayıyla** ve **şema sürümü artırılarak** (`.../2`) değiştirilir. Geriye dönük uyumlu
> ekleme (yeni isteğe bağlı anahtar) bile onay ister. Workbench (Python) tarafı bu belgeye göre yazılır;
> çözücü tarafı bu belgeyi bozan değişiklik yapamaz. `tests/regresyon.py` bu sözleşmenin bekçisidir.

Genel JSON kuralları (`src/core/json.cpp`): UTF-8 (BOM kabul), `//` satır yorumu kabul edilir, **bilinmeyen anahtarlar
yok sayılır** (hata vermez; stdout'a ve summary `warnings`'e `UYARI: bilinmeyen anahtar '<yol>' (yok sayıldı)` yazılır, bkz. (c)), `null` değer "yok" sayılır (varsayılan kullanılır). Anahtar adları büyük/küçük
harfe duyarlıdır; `type` ve `thermal` değerleri küçük harfe çevrilerek okunur.
Birimler SI'dir (m, kg, s, K, Pa, W). Basınç gauge (kinematik değil, **Pa**) kabul edilir.

---------------------------------------------------------------------------------------------------

## (a) Vaka dosyası — `oscar-private-case/1`

Üst düzey anahtarlar: `schema, mesh, physics, fluid, turbulence, initial, boundaries, numerics, control, output`.
Hepsi isteğe bağlıdır (varsayılanlar aşağıda), ama pratikte `mesh` gerekir.

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `schema` | string | `"oscar-private-case/1"` | `oscar-private-case/` ile başlamıyorsa HATA ("vaka şeması tanınmadı"). Sürüm numarası ayrıştırılmaz. |

### mesh

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `mesh.type` | string | `"polyMesh"` | `polyMesh`, `box` veya `ocas` (HDF5 vaka dosyası `.ocas.h5`; bkz. (g)); başka değer HATA. |
| `mesh.scale` | number | `1.0` | Tüm nokta koordinatları bu çarpanla ölçeklenir (her iki tipte). |
| `mesh.path` | string | `"constant/polyMesh"` | (`polyMesh`) OpenFOAM polyMesh dizini; göreli ise vaka dosyası dizinine göredir. ascii/binary, label 32/64, scalar 32/64 desteklenir. (`ocas`) `.ocas.h5` dosyası (zorunlu). |
| `mesh.n` | [int,int,int] | **zorunlu** | (`box`) x,y,z hücre sayıları, hepsi >= 1; yoksa/yanlışsa HATA. |
| `mesh.min` | [x,y,z] | `[0,0,0]` | (`box`) alt köşe. |
| `mesh.max` | [x,y,z] | `[1,1,1]` | (`box`) üst köşe. |
| `mesh.grading` | [gx,gy,gz] | `[1,1,1]` | (`box`) eksen başına son hücre / ilk hücre boy oranı. |
| `mesh.faces` | object | her yüz kendi adı | (`box`) `xmin,xmax,ymin,ymax,zmin,zmax` -> yama adı. Aynı ada eşlenen yüzler tek yamada birleşir. Yamalar ilk görülme sırasıyla oluşur. |
| `mesh.types` | object | her yama `"patch"` | (`box`) yama adı -> yama tipi (`wall`, `empty`, `symmetry`, `patch` ...). |

Ağ tipi `empty` olan yama, vakada ne yazılırsa yazılsın `empty`'ye çevrilir (uyarı verilir). 2B vakada kalınlık yönü
`empty` yamalarla kapatılır; ağda tam bir `empty` yön çifti varsa o yönde denklem çözülmez (summary'de Uz/Uy yoktur, residuals'ta o sütun yoktur).

### physics

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `physics.flow` | bool | `true` | Momentum + basınç çözülür. |
| `physics.energy` | bool | `false` | Enerji (sıcaklık) denklemi çözülür. |
| `physics.heat_source` | number | `0` | Hacimsel ısı kaynağı [W/m³]. |
| `physics.turbulence` | string | `"laminar"` | `laminar` ya da kayıtlı bir türbülans modelinin adı (`src/models/turbulence/<model>/`, `OSCAR_REGISTER_MODEL(TurbulenceModel, ...)`); yerleşik: `k-omega-sst`, `k-epsilon` (standart, Launder-Spalding), `realizable-k-epsilon` (Shih vd. 1995). Takma adlar `kOmegaSST`, `sst`, `k-omega` -> `k-omega-sst`. Başka değer HATA ("physics.turbulence: laminar \| <kayıtlı adlar>"). |

`flow=false` ve `energy=false` birlikte HATA ("akış ve enerji kapalı"). `flow=false, energy=true` = yalnız ısı iletimi (katı).

### fluid  (hepsi > 0 olmalı, aksi HATA)

| Anahtar | Tip | Varsayılan | Birim |
|---|---|---|---|
| `fluid.rho` | number | `1.225` | kg/m³ |
| `fluid.mu` | number | `1.7894e-5` | Pa·s |
| `fluid.cp` | number | `1006.43` | J/kg/K |
| `fluid.k` | number | `0.0242` | W/m/K |

### turbulence (yalnız `physics.turbulence = k-omega-sst` iken anlamlı; blok her zaman okunur)

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `turbulence.intensity` | number | `0.05` | Türbülans şiddeti [-] (giriş/geri akış varsayılanı). |
| `turbulence.length_scale` | number | `0.01` | Türbülans uzunluk ölçeği [m]. |
| `turbulence.prt` | number | `0.85` | Türbülans Prandtl sayısı. |
| `turbulence.wall_treatment` | string | `"standard-wall-functions"` | k-ε ailesinin duvar işlemi: `standard-wall-functions` (duvar hücresi y* 30-300; u+ `turbulence.wall_function`'dan) ya da `enhanced-wall-treatment` (iki katmanlı + Kader harmanı; y+ ~ 1 ağlarda duvara kadar çözümlü, kaba ağlarda duvar fonksiyonu gibi). Takma adlar `standard`/`swf`, `enhanced`/`ewt`. Başka değer HATA (kayıtlı adlar listelenir). k-ω SST okumaz. |
| `turbulence.production_limiter` | bool | `true` | k-ε ailesi: G ≤ 10 ρ ε. Durgunluk noktası / keskin köşede k birikimini önler; denge akışlarında etkisiz. |
| `turbulence.model_params` | nesne | yok | Kullanıcının eklediği türbülans modelinin serbest parametreleri (`cs.turb.params.num("ad", varsayılan)`); nesne değilse HATA. Yerleşik modeller okumaz. |
| `turbulence.wall_distance` | string | `"exact"` | İP-8b4. Duvar uzaklığı (F1/F2 harmanları): `exact` = her hücre merkezinden EN YAKIN DUVAR YÜZÜ MERKEZİNE kesin uzaklık (tüm duvar yüzü merkezleri her rank'ta, k-d ağacı; eşitlikte (d², global yüz no) toplam sırası -> rank sayısından, ayrıştırmadan ve arka uçtan bağımsız, bit aynı); `meshwave` = eski en yakın duvar yüzü yayılımı (Gauss–Seidel taramaları; seride İP-8b4 öncesiyle bit aynı, ancak yaklaşık ve sıraya bağlı: çatal ağında kesin değerden %13'e varan sapma ve P'ye bağlı sonuç). Her ikisinde duvara bitişik hücrede yüze dik geometrik uzaklıkla min alınır. Kutu kanal vakalarında ikisi bit aynıdır. Başka değer HATA ("turbulence.wall_distance: exact \| meshwave"). |

### initial

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `initial.velocity` | [x,y,z] | `[0,0,0]` | m/s |
| `initial.pressure` | number | `0` | Pa (gauge) |
| `initial.temperature` | number | `300` | K |
| `initial.k` | number | `-1` | m²/s²; `<=0` ise girişten türetilir. |
| `initial.omega` | number | `-1` | 1/s; `<=0` ise girişten türetilir. |

### boundaries

Nesne: **yama adı -> sınır nesnesi**; ek olarak isteğe bağlı `"default"` anahtarı (koşulu verilmemiş yamalar için).
Eşleme kuralları (`CaseSpec::bind`): yama adı varsa o; yoksa ağ yama tipi `empty` -> `empty`; `symmetry`/`symmetryPlane` -> `symmetry`;
yoksa `"default"` varsa o (uyarı); yoksa adyabatik kaymaz **duvar** (uyarı, yüzü varsa). Vakada olup ağda olmayan ad -> uyarı (yok sayılır).
Ağda `empty` olan yama her koşulda `empty` yapılır (uyarı). Vakada `empty` yazılıp ağda `empty` olmayan yama -> uyarı, yüzleri denkleme katılmaz.

**`type`** (varsayılan `"wall"`; küçük harfe çevrilir; bilinmeyen -> HATA "sınır '<ad>': bilinmeyen tip '<t>'"):

| Değer(ler) | Dahili tip |
|---|---|
| `wall` | duvar |
| `velocity-inlet`, `inlet` | hız girişi |
| `mass-flow-inlet` | kütle debisi girişi |
| `pressure-outlet`, `outlet`, `pressure-inlet`, `pressure`, `opening` | basınç sınırı (hepsi aynı) |
| `symmetry`, `symmetryplane` | simetri |
| `empty` | 2B boş yön |

Sınır anahtarları (tümü isteğe bağlı):

| Anahtar | Tip | Varsayılan | Geçerli olduğu tip | Açıklama |
|---|---|---|---|---|
| `velocity_magnitude` (takma ad `vel_mag`) | number | `0` | velocity-inlet | Yüze dik **içeri** hız büyüklüğü [m/s]. Varsa `velocity` yerine bu kullanılır. |
| `velocity` | [x,y,z] | – | velocity-inlet | Vektör hız [m/s] (yalnız `velocity_magnitude/vel_mag` yoksa geçerli). |
| `mass_flow` | number | `0` | mass-flow-inlet | kg/s |
| `pressure` (takma ad `gauge_pressure`) | number | `0` | basınç sınırları | Pa (gauge). |
| `wall_velocity` | [x,y,z] | `[0,0,0]` | wall | Hareketli duvar [m/s]. |
| `temperature` | number | `300` | inlet: giriş sıcaklığı; basınç sınırı: geri akış sıcaklığı | K |
| `thermal` | string | `adiabatic` | wall | `adiabatic`, `temperature` (takma `fixed-temperature`), `heat-flux`, `convection`; başka -> HATA "bilinmeyen ısıl koşul". |
| `wall_temperature` | number | `temperature` değeri (300) | wall + `thermal=temperature` | K |
| `heat_flux` | number | `0` | wall + `thermal=heat-flux` | W/m², **akışkana doğru pozitif**. |
| `htc` | number | `10` | wall + `thermal=convection` | h [W/m²K] |
| `free_stream_temperature` (takma `t_inf`) | number | `300` | wall + `thermal=convection` | T∞ [K] |
| `temperature_bc` | string | (tip ve `thermal`'den) | tümü | Sıcaklık sınır koşulu modelinin kayıtlı adı (harfe duyarlı): `inflowTemperature`, `backflowTemperature`, `zeroFlux`, `fixedWallTemperature`, `wallHeatFlux`, `wallConvection` ya da kullanıcı modeli (docs/MODEL_EKLEME.md). Bilinmeyen ad -> HATA (kayıtlı adlar listelenir). |
| `temperature_bc_params` | object | yok | `temperature_bc` ile | Kullanıcı modelinin serbest parametreleri; içeriği denetlenmez. |
| `velocity_bc` | string | (tipten) | tümü | Hız sınır koşulu modelinin kayıtlı adı: `wallVelocity`, `inflowVelocity`, `massFlowInflowVelocity`, `openingVelocity`, `slipVelocity`, `emptyPlane` ya da kullanıcı modeli. Bilinmeyen ad -> HATA. |
| `velocity_bc_params` | object | yok | `velocity_bc` ile | Kullanıcı modelinin serbest parametreleri. |
| `pressure_bc` | string | (tipten) | tümü | Basınç sınır koşulu modelinin kayıtlı adı: `fixedPressure` (basınç sınırları), `extrapolatedPressure` (diğerleri) ya da kullanıcı modeli. Bilinmeyen ad -> HATA. |
| `pressure_bc_params` | object | yok | `pressure_bc` ile | Kullanıcı modelinin serbest parametreleri. |
| `k_bc`, `omega_bc` | string | (tipten) | tümü | k / ω sınır koşulu modeli: `inflowTurbulence`, `backflowTurbulence`, `wallModelValue`, `wallModelDirichlet`, `extrapolatedTurbulence` ya da kullanıcı modeli. Bilinmeyen ad -> HATA. |
| `k_bc_params`, `omega_bc_params` | object | yok | `k_bc` / `omega_bc` ile | Kullanıcı modelinin serbest parametreleri. |
| `turbulent_intensity` (takma `turb_intensity_frac`) | number | `-1` | giriş/geri akış | Şiddet [-]; `<0`: `turbulence.intensity` kullanılır. |
| `turb_intensity` | number | – | giriş/geri akış | Şiddet **yüzde** olarak; varsa `/100` ile yukarıdakini ezer. |
| `epsilon_bc` (+ `epsilon_bc_params`) | string (+ nesne) | tipten | hepsi | k-ε ailesinde ε sınır koşulu adı (`k_bc` ile aynı adlar ve varsayılanlar). ε giriş / geri akış değeri k ve ω'nın giriş değerlerinden ε = C_μ k ω (uzunluk ölçeğinden C_μ^¾ k^{3/2}/L, viskozite oranından C_μ ρ k²/(μ r)). |
| `length_scale` | number | `-1` | giriş/geri akış | m; `<=0`: `turbulence.length_scale`. |
| `hydraulic_diameter` | number | – | giriş/geri akış | `length_scale` verilmemişse `0.07 * Dh` kullanılır. |
| `viscosity_ratio` | number > 0 | – | giriş/geri akış | İP-F2. Türbülans viskozite oranı r = ν_t/ν: **ω = k / (ν · max(r, 1e-6))**, ν = `fluid.mu/fluid.rho` (FoamStudio casewriter `turbulence_values` ile aynı). k yine şiddetten: girişte k = 1.5 (|U_yüz| I)², geri akışta mevcut kural. Verilirse `length_scale`/`hydraulic_diameter` ω için kullanılmaz (ikisi birden verilirse UYARI). ≤0 / sonlu değil -> HATA. |
| `k_value` | number > 0 | – | giriş/geri akış | İP-F2. k [m²/s²] doğrudan (şiddetten türetilmez; şiddet de verilirse UYARI). ≤0 -> HATA. |
| `omega_value` | number > 0 | – | giriş/geri akış | İP-F2. ω [1/s] doğrudan; `viscosity_ratio` ve uzunluk ölçeğinden önceliklidir. ≤0 -> HATA. |

Türbülans girişi öncelik sırası (yalnız `k-omega-sst`; duvar/simetri/empty'de bu anahtarlar etkisizdir):
k: `k_value` > şiddet (`turb_intensity` / `turbulent_intensity` / `turbulence.intensity`);
ω: `omega_value` > `viscosity_ratio` > uzunluk ölçeği (`length_scale` / `0.07·hydraulic_diameter` / `turbulence.length_scale`;
basınç sınırında uzunluk ölçeği verilmemişse girişlerin alan ortalaması ω).

Isıl davranış: duvarda `thermal`'e göre; velocity-inlet / mass-flow-inlet'te her zaman sabit sıcaklık (`temperature`);
basınç sınırında çıkışta sıfır gradyan, geri akışta `temperature`. `symmetry` ve `empty` adyabatiktir.

### numerics

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `numerics.convection` | string | `"linearUpwind"` | `upwind` \| `linearUpwind`; başka -> HATA. |
| `numerics.limit_gradients` | bool | `true` | Gradyan sınırlayıcı. |
| `numerics.relax.U` | number | `0.7` | Momentum gevşetme. |
| `numerics.relax.p` | number | `0.3` | Basınç gevşetme. |
| `numerics.relax.T` | number | `0.9` | Sıcaklık gevşetme. |
| `numerics.relax.turbulence` (takma `k`) | number | `0.8` | k-omega gevşetme. |
| `numerics.algorithm` | string | `"SIMPLE"` | Basınç-hız bağlaması: `SIMPLE` (anahtar yokken eski davranış) \| `SIMPLEC` (Van Doormaal & Raithby: basınç denklemi katsayısı V/(a_P + Σa_N), HbyA ← HbyA − (V/a_P − V/ã_P)∇p; ã_P ≥ 0.1 a_P kırpması). SIMPLEC'te gevşetme varsayılanları U 0.9, p 1.0, türbülans 0.9 (`numerics.relax` anahtarları verilirse onlar geçerli). Seri ve tüm paralel kiplerde. Ölçüm (2026-12-12, 4 çekirdek, `--np 4`): ayrılmalı akışta iterasyon 2.5–3.2 kat az (125k kavite 671 → 212, basamak k-ω 1971 → 778, k-ε 2950 → 1058; OpenFOAM SIMPLEC ile aynı sayılar); sonuç SIMPLE ile mühendislik büyüklüklerinde aynı (kavite merkez hattı uçları 3e-5, basamak x_r/H 6.23 → 6.20). Başka değer -> HATA. |
| `numerics.non_orth_correctors` | int \| `"auto"` | `"auto"` | Non-ortogonal düzeltici sayısı (0..50). `auto` (varsayılan; 2026-12-12'ye kadar varsayılan 1'di): çözücü kurulumda ağın global en büyük non-ortogonalliğine (θ = atan\|n − d/(n·d)\|, işlemci yüzleri dahil) bakar; θ ≤ 5° ise 0, aksi halde 1 düzeltici, günlükte `Non-ortogonal düzeltici: otomatik -> N (...)`. Yakınsamış çözüm düzeltici sayısından bağımsızdır (düzeltme terimi bir önceki iterasyonun ∇p'siyle her zaman eklenir); dik ağda ikinci basınç çözümü yalnız süre harcar (1M kavite: 12 iterasyon 97 s → 70 s). Türbülans skalerlerinde non-ortogonal düzeltme terimi de bu değer > 0 iken etkindir. |
| `numerics.pressure_solver` | string | `"GAMG"` | `GAMG` ise AMG; başka herhangi bir değer PCG kullanır (doğrulanmaz). |
| `numerics.p_rel_tol` | number | `0.05` | Basınç doğrusal çözücü bağıl toleransı. |
| `numerics.skew_correction` | object | `{"enabled": true, "limit": 0.5, "bound": "neighbours"}` | İP-3z2, isteğe bağlı anahtar. **DİKKAT — davranış değişikliği (mimar onaylı, 2026-12-05):** anahtar yokken varsayılan AÇIKTIR; bu nedenle çarpık ağlarda sonuçlar İP-3z öncesinden farklıdır (ör. zigzag_poiseuille: 479 it / dp 1.2745 Pa, `enabled:false` ile 370 it / dp 2.1461 Pa). Dik ağlarda (k = 0) sonuç değişmez. Eski davranış `{"enabled": false}` ile geri alınır. Rhie–Chow yüz akısında (HbyA)_f çarpıklık düzeltmesi δ = k·(∇U)_f, k = C_f − (C_P + (1−w)d) ve sınırlayıcısı. Alt anahtarlar (bilinmeyen alt anahtar UYARI): `enabled` (bool; `false` -> düzeltme yok, İP-3z öncesi davranış), `limit` (number, 0 < limit ≤ 10, aksi HATA; \|k\| > limit·\|d\| ise k yönü korunarak limit·\|d\|'ye kırpılır; 10 pratikte kırpmasız), `bound` (`none` \| `cell` \| `neighbours`, başka -> HATA; düzeltilmiş yüz hızı U_lin+δ bileşen bazında `cell`: [min,max](U_P,U_N), `neighbours`: P, N ve tüm yüz komşuları (sınır yüz değerleri dahil) üzerindeki [min,max] aralığına kıstırılır). Dik/çarpık olmayan ağlarda (k = 0) hiçbir ayar sonucu değiştirmez. `cell` önerilmez: zikzak ağda C_f, P–N doğrusunun dışında olduğundan doğru düzeltmeyi de siler (L1z dp/dx hatası %55/%73/%82). Varsayılanın seçim ölçümleri: `tests/regresyon.py` başlık belgesi (İP-3z2). |
| `numerics.amg_aggregation` | string | `"quad"` | İP-8a2, isteğe bağlı; varsayılan 2026-12-12'de `pair`'den `quad`'a alındı (ölçüm: 1M kavite seri basınç çözümü 16.5 → 12.6 s, 4 çekirdek 125k kavite 15.9 → 13.2 s, geri basamak 65 → 55 s; yineleme sayısı artar ama yineleme başı iş daha çok azalır). GAMG kümeleme kipi: `pair` (ikili eşleme; 2026-12-12 öncesi varsayılan) \| `quad` (her seviyede ikili eşleme iki kez — ikinci eşleme ilk eşlemenin Galerkin kaba matrisinin bağ güçleriyle; ~4 hücrelik küme, seviye sayısı ~yarı, operatör karmaşıklığı ~1.3–1.6, GAMG belleği ~%30–35 az, FCG yineleme sayısı ~%40–55 fazla (ölçüm: tests/par_amg_olcek.sh)); başka -> HATA. Basınç ve saf iletim (T) GAMG'sinin tümüne uygulanır (seri ve paralel). Paralel toplama eşiği (İP-8a2): global boyut max(4000, 16·P) hücrenin altına inince kaba seviyeler rank 0'a toplanır (P < 251'de 4000, eski değer); `OSCAR_AMG_GATHER` ortam değişkeni verilirse o sürer (alt sınır 120). |
| `numerics.amg_coarse_scaling` | bool | `true` | İP-8a2, isteğe bağlı; YALNIZ paralelde etkili. `false`: seviye 0 dışındaki ve global boyutu P·1000 hücrenin (rank başına ortalama 1000; `OSCAR_AMG_SCALE_CUT` ile değişir) altında kalan dağıtık GAMG seviyelerinde V-döngüsü düzeltme ölçeklemesi kapatılır (α = 1; o seviyede 1 allreduce + 1 halo kalkar; yineleme sayısı biraz artabilir). `true` (varsayılan): eski davranış. Profil: `OSCAR_AMG_PROFILE=1` ortam değişkeni rank 0'da seviye başına global hücre/süre/iletişim payı ve kuyruk süresini stderr'e yazar (sonuçları değiştirmez). |
| `numerics.amg_smoother` | string | `"gauss-seidel"` | İP-8t, isteğe bağlı. GAMG düzleştiricisi: `gauss-seidel` (doğal sıralı; anahtar yokken eski davranış, bit düzeyinde aynı; `--threads` ile dalga cepheli paralel, sonuç yine aynı) \| `multicolor` (açgözlü boyamalı çok renkli Gauss-Seidel; iş parçacığıyla iyi ölçeklenir, sonuç iş parçacığı sayısından bağımsız ama `gauss-seidel`den farklı, yineleme sayısı ~%5 fazla); başka -> HATA. Basınç ve saf iletim GAMG'sine uygulanır. |

Doğrusal çözücü ayarları (U/T: PBiCGStab, mutlak tol 1e-10/1e-12, bağıl 0.1, azami 200; p: bağıl `p_rel_tol`, mutlak 1e-9, azami 2000) vaka dosyasından **ayarlanamaz**.

### control

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `control.iterations` | int | `500` | Azami iterasyon. |
| `control.tolerance.U` | number | `1e-5` | Hız kalıntı ölçütü. |
| `control.tolerance.p` | number | `1e-4` | Basınç kalıntı ölçütü. |
| `control.tolerance.T` | number | `1e-6` | Sıcaklık kalıntı ölçütü. |
| `control.tolerance.continuity` | number | `1e-6` | Bağıl süreklilik hatası `Σ\|∇·φ\| / giriş debisi` (giriş debisi ~0 ise `Σ\|φ\|` ile normalize edilir) için ölçüt; `flow` açıkken yakınsama testine girer. Önceki davranışta yalnız okunuyordu. Aşağıdaki **Davranış değişikliği** notuna bakın. |
| `control.tolerance.turbulence` (takma `k`) | number | `1e-4` | k ve omega kalıntı ölçütü. |
| `control.write_interval` | int | `0` | HDF5 ara kayıt aralığı (`output.hdf5` açıkken; `output.hdf5.write_interval` buna üstündür). 0: yalnız sonda. `output.hdf5` kapalıyken UYARI verir, yok sayılır. Diğer çıktılar (VTU, summary) yine yalnız sonda. |
| `control.log_interval` | int | `1` | stdout satırı her N iterasyonda; en az 1'e kıstırılır. |

Yakınsama: tüm etkin denklemlerin kalıntıları ölçütün altında ve iterasyon > 1 (U için `empty` yönü hariç; türbülanslıda k ve omega dahil); `flow` açıksa bağıl süreklilik hatası da `control.tolerance.continuity` altında olmalı.

> **Davranış değişikliği:** Süreklilik ölçütü artık yakınsama testine giriyor; önceki sürümde yalnız okunuyordu. Bu yüzden aynı vakalar daha geç yakınsayabilir ya da iterasyon sınırına kadar koşabilir. Eski davranışa yakın koşu için `control.tolerance.continuity` değerini büyük bir değere (örn. `1e3`) ayarlayabilirsiniz; bu durumda durdurma iterasyonu eskisiyle aynı olur, ancak sonuçlar yine de küçük farklılık gösterebilir. Varsayılan `1e-6` ile yakınsama daha sıkıdır.
`flow=false` iken yalnız `T` ölçütü.

### output

| Anahtar | Tip | Varsayılan | Açıklama |
|---|---|---|---|
| `output.dir` | string | `"results"` | Göreli ise **vaka dosyasının dizinine** göredir; mutlak yol (`/`, `\`, `X:` ile başlayan) olduğu gibi kullanılır. Yoksa oluşturulur. |
| `output.vtu` | bool | `true` | `false` ise `result.vtu` ve `boundary.vtp` yazılmaz (summary `files` yalnız `history` içerir). |
| `output.foam` | object \| bool | yok | İP-F1, isteğe bağlı. Verilirse çözüm sonunda alanlar **OpenFOAM vaka dizini biçiminde** de yazılır (bkz. (e)). **Anahtar yoksa davranış birebir aynıdır.** `true` = `{"enabled": true}`; `false` = kapalı. |
| `output.foam.enabled` | bool | `true` (blok varsa) | `false` ise yazılmaz. |
| `output.foam.format` | string | `"ascii"` | `ascii` \| `binary` (başka değer HATA). |
| `output.foam.pressure` | string | `"kinematic"` | `kinematic`: `p` = p_gauge/rho [m²/s²]; `absolute`: `p` = p_gauge + `operating_pressure` [Pa] (başka değer HATA). |
| `output.foam.operating_pressure` | number | `101325` | Pa; yalnız `pressure="absolute"` ile kullanılır (aksi UYARI, yok sayılır). |
| `output.foam.case_dir` | string | yok | OpenFOAM vaka kökü. Göreli ise vaka dosyasının dizinine göre. Yoksa `mesh.path`'ten türetilir (`…/constant/polyMesh` → iki üstü; `…/constant` → bir üstü; `constant/polyMesh/boundary` içeren dizin → kendisi). Kutu ağında (`mesh.type=box`) `case_dir` yoksa yazılmaz (UYARI). |
| `output.foam.keep` | int | `0` | İP-8o1. `k > 0`: zaman dizini yazıldıktan sonra çözücünün KENDİ yazdığı (içinde `oscar_written.lst` işareti olan) en yeni `k` zaman dizini kalır; daha eskilerinde yalnız çözücünün yazdığı alan dosyaları + işaret silinir (dizin boşalırsa kalkar). İşaretsiz dizinlere (`0/`, kullanıcı/OpenFOAM) ASLA dokunulmaz. `0`: hiçbir şey silinmez, işaret yazılmaz. Küme kipinde her `processor<K>/` için ayrı uygulanır. |
| `output.hdf5` | object \| bool | yok | HDF5 vaka (`<ad>.ocas.h5`) + veri (`<ad>.odat.h5`) dosyaları ve XDMF eki (bkz. (g), `docs/KAYIT_HDF5.md`). **Anahtar yoksa davranış birebir aynıdır.** Alt anahtarlar: `enabled` (blok varsa `true`), `name` (`"oscar"`), `write_interval` (vars. `control.write_interval`), `xdmf` (`true`), `compression` 0..9 (`1`), `aggregators` (`0` = otomatik), `keep` (`0`). HDF5'siz derlenmiş ikilide HATA. |
| `output.reports` | array | yok | İP-F2, isteğe bağlı. Rapor tanımları `[{name, kind, operation, field, patch \| patches}]`; her iterasyonda `postProcessing/<name>/0/<dosya>.dat`'a bir satır eklenir (bkz. (e2)). **Anahtar yoksa (ya da boş dizi) davranış birebir aynıdır; raporlar çözümü değiştirmez.** |

---------------------------------------------------------------------------------------------------

## (b) Sonuç özeti — `summary.json`, şema `oscar-private-result/1`

Konum: `<output.dir>/summary.json`. Çözüm başarıyla bitince (yakınsadı / durduruldu / iterasyon sınırı) yazılır;
HATA ile çıkışta (çözme kipinde, çıktı dizini belirlenebildiyse) yalnız `{"schema":"oscar-private-result/1","status":"error","message":"<Türkçe ileti>"}` yazılır (bozuk JSON gibi çıktı dizininin bilinemediği durumlarda hiç yazılmaz). Okuyucu önce `status`'a bakmalıdır. Anahtarlar alfabetik sırada, girinti 1, sayılar ~12 anlamlı basamak. Vektörler `[x,y,z]`.

| Anahtar | Tip | Açıklama |
|---|---|---|
| `schema` | string | Sabit `"oscar-private-result/1"` |
| `solver` | string | Sabit `"OSCAR Private"` |
| `status` | string | `converged` \| `stopped` \| `max_iterations` (hata özetinde `error`) |
| `converged` | bool | Yakınsadı mı |
| `iterations` | int | Yapılan iterasyon |
| `turbulence` | string | `laminar` \| `k-omega-sst` |
| `energy` | bool | Enerji açık mı |
| `elapsed_s` | number | Duvar saati süresi [s] (sonuç yazımı öncesi, ağ okuma dahil) |
| `residuals` | object | Son iterasyon kalıntıları. `flow` açıksa `Ux,Uy,Uz` (3'ü de; `empty` yön 0 olabilir), `p`, `continuity`; türbülanslıysa `k`, `omega`; `energy` açıksa `T`. |
| `mesh` | object | `cells, faces, points, volume, max_non_orthogonality_deg, max_skewness, min_volume` (hepsi number) |
| `patches` | array | Ağ yamasıyla aynı sırada nesneler (aşağıda) |
| `global` | object | Aşağıda |
| `warnings` | array<string> | vaka okuma (bilinmeyen anahtar, tamsayı kesme) ve `bind` uyarıları (boş olabilir) |
| `files` | object | `volume`=`result.vtu`, `boundary`=`boundary.vtp` (yalnız `output.vtu=true`), `history`=`residuals.csv` |

`patches[i]`: her zaman `name` (string), `type` (string), `faces` (number), `area` (m²).
`type` değeri: `wall/<thermal>` (ör. `wall/adiabatic`, `wall/temperature`, `wall/heat-flux`, `wall/convection`), `velocity-inlet`,
`mass-flow-inlet`, `pressure`, `symmetry`, `empty`.
`flow` açıksa ek: `mass_flow` (kg/s; **içeri akış negatif**), `p_avg` (Pa), `U_avg` [3], `force` [3] (N); türbülanslı ve `type` `wall` ile başlıyorsa `yplus_avg`, `yplus_max`.
`energy` açıksa ek: `T_avg_area`, `T_avg_mass` (K), `heat_rate` (W; akışkana giren **pozitif**). Tanım: duvarda duvar ısı akısı × alan toplamı; giriş/basınç sınırında akışkana giren entalpi (−cp·ṁ·T, ṁ içeri negatif) + difüzif iletim; hepsinde + = içeri.

`global`: `flow` açıksa `mass_imbalance`, `mass_imbalance_rel`, `inlet_mass_flow`, ve (varsa giriş/çıkış) `p_inlet_avg`, `p_outlet_avg`, `pressure_drop`
(`pressure_drop` yalnız ikisi birden varsa; alan ağırlıklı ortalamalar). `energy` açıksa `heat_imbalance`, `heat_source_total` (W).

---------------------------------------------------------------------------------------------------

## (c) residuals.csv, stdout biçimi, durdurma dosyası, çıkış kodları

### residuals.csv
Konum `<output.dir>/residuals.csv`; **her iterasyon** için bir satır (log_interval'dan bağımsız). İlk satır başlık, virgülle ayrılmış,
sayılar `%.4e` (U, p, T, k, omega) / `%.3e` (cont) / tamsayı (pIt):

`iteration,Ux,Uy,Uz,p,cont,pIt,k,omega,T`

Sütunlar koşullu: `Ux/Uy/Uz` yalnız `flow` açıkken ve **`empty` olmayan** yönler için (2B vakada bir yön eksiktir, empty yön için sütun hiç yazılmaz; ör. `iteration,Ux,Uy,p,cont,pIt`);
`p,cont,pIt` yalnız `flow` açıkken (`pIt`: basınç doğrusal çözücü iç iterasyon sayısı); `k,omega` yalnız `k-omega-sst`; `T` yalnız `energy` açıkken.
Sıra her zaman yukarıdaki gibidir. Başlık adları stdout satırındaki etiketlerle aynıdır.

### stdout (UTF-8, satır tamponlu; her satır `\n` ile biter)
Başlangıç: `====...` ve ` OSCAR Private 0.1.0 — ...` başlığı, `Vaka: <yol>`, ağ bilgisi/kalitesi, `UYARI: <metin>` satırları, `Fizik: ...`, `Sayısal: ...`, `  sınır ...`.
Çarpık iç yüz varsa (İP-3z2) ayrıca: `Çarpıklık düzeltmesi: <n> iç yüz, <m> yüzde |k| <limit>|d|'ye kırpıldı, sınır: <bound>` (bilgi satırı; ayrıştırılması gerekmez).

İlerleme satırı (iterasyon 1'de, her `log_interval`'da ve yakınsadığı iterasyonda):

```
Iter %6d  Ux %.4e  Uy %.4e  Uz %.4e  p %.4e  cont %.3e  pIt %d  k %.4e  omega %.4e  T %.4e  t %.1fs
```
Alanlar residuals.csv ile aynı koşullara bağlıdır (örn. 2B laminer: `Iter    100  Ux 1.2e-05  Uy 3.4e-06  p ...  cont ...  pIt 7  t 0.2s`).
Satır başı sabit `Iter`, ardından 6 genişlikte iterasyon; satır sonu `  t <saniye>s` (çözüm başından beri). Ayrıştırma önerisi: regex `^Iter\s+(\d+)\s+(.*?)\s+t\s+([\d.]+)s$`, orta kısım etiket-değer çiftleri.

Özel satırlar (satır başı sabit, ardından açıklama):

| Satır başı | Anlam |
|---|---|
| `YAKINSADI: <N> iterasyonda tüm kalıntılar ölçütün altında` | Yakınsama |
| `DURDURULDU: kullanıcı isteğiyle <N>. iterasyonda` | Durdurma dosyası görüldü |
| `HATA: <mesaj>` | Hata (istisna); işlem 1 ile çıkar |
| `UYARI: <mesaj>` | Uyarı (summary `warnings` ile aynı metinler) |
| `Rapor <ad> A=... mdot=... p=... T=... Q=...` | Yama raporu (çözüm sonrası) |
| `Sonuçlar: <çıktı dizini>` | Çıktı dizini |
| `Bitti: <N> iterasyon, <s> s, durum <YAKINSADI\|DURDURULDU\|ITERASYON SINIRI>` | Son satır (başarılı bitişte) |

Çözüm ıraksarsa HATA mesajı: `HATA: çözüm ıraksadı (NaN/Inf). Gevşetme katsayılarını düşürün ya da ağı denetleyin.` (summary yazılmaz).

### Durdurma dosyası
Dosya adı `oscar_private.stop`. Her iterasyon sonunda **vaka dosyasının dizininde** veya **çıktı dizininde** (`output.dir`) var mı diye bakılır;
varsa `DURDURULDU` satırı basılıp mevcut çözüm yazılır ve çıkış kodu 0 olur, summary `status=stopped`. İçeriği önemsizdir.
Dosyayı **çözücü silmez** (silmek Workbench'in işidir); Workbench sonraki koşudan önce silmelidir (yoksa yeni koşu 1. iterasyonda durur). Yakınsama kontrolü durdurma kontrolünden önce yapılır.

### Çıkış kodları
| Kod | Anlam |
|---|---|
| 0 | Başarı (yakınsadı, durduruldu veya iterasyon sınırına ulaşıldı; sonuç dosyaları yazıldı). Durum için summary `status` / `Bitti:` satırına bakın. `--version` da 0. |
| 1 | Hata (`HATA: ...` basılır; bozuk/eksik vaka, ağ hatası, ıraksama...). Ayrıca `--check-mesh` ile negatif hacimli hücre varsa 1. |
| 2 | Kullanım hatası (vaka dosyası yok, bilinmeyen bayrak, eksik bayrak argümanı, birden fazla vaka; `HATA: ...` + `Kullanım: ...` basılır). |

### Komut satırı
`oscar_private <vaka.json> [--threads T] [--check] [--check-mesh] [--write-mesh <dizin>]`, `oscar_private --version` (`OSCAR Private 0.1.0`; argv'nin **herhangi bir yerinde** geçerli, çıkış 0), `--help`/`-h` (kullanım, çıkış 0).
`--check`: vaka + ağ + sınır koşulu eşlemesini doğrular, çözmez; başarıda `KONTROL TAMAM: ...` satırı ve çıkış 0, aksi halde `HATA:` ve 1 (summary.json yazılmaz).
`--check-mesh` yalnız ağı okuyup kalite raporu verir; `--write-mesh` ağı OpenFOAM polyMesh olarak yazar.
`--restart <kayıt.odat.h5>` (her kipte: seri, `--np N`, `--comm tcp|mpi`): HDF5 veri dosyasından sürdürür; vakadaki `restart.file`'a üstündür (bkz. (g)).
`--threads T` (İP-8t; seri kip): paylaşımlı bellekte T iş parçacığı (varsayılan 1, 0 = donanım iş parçacığı sayısı, 0..1024 dışı/tamsayı olmayan -> kullanım hatası, çıkış 2). Sonuçlar T'den bağımsızdır (bit düzeyinde aynı); T > 1 iken günlükte `İş parçacığı: T ...` satırı basılır. `--np` ile birlikte -> kullanım hatası.
Bilinmeyen bayrak, `--write-mesh`'te eksik dizin, vaka dosyası yok ya da birden fazla vaka -> `HATA: <Türkçe ileti>` + kullanım, çıkış 2.
Tamsayı anahtarlarda aralık denetimi (aralık dışı/NaN -> HATA): `control.iterations` 1..1e8, `numerics.non_orth_correctors` 0..50 (ya da `"auto"`; başka metin -> HATA), `control.write_interval` 0..1e9, `control.log_interval` (<1 ise 1'e kıstırılır; üst sınır 1e9), `mesh.n[i]` 1..1e6 (toplam hücre <= 3e8). Tamsayı olmayan değer kesilir ve UYARI verilir.
Bilinmeyen anahtar denetimi (iç içe bloklar dahil, `boundaries.<yama>` anahtarları dahil; `mesh.types` ve yama adları serbest): `UYARI: bilinmeyen anahtar 'control.itrations' (yok sayıldı)`.
Çalışma dizini serbesttir; göreli yollar vaka dosyasının dizinine göre çözülür.

**Küme kipleri (ek; yukarıdaki seri sözleşme değişmez).** `--comm` verilmezse davranış birebir yukarıdaki gibidir.
* `oscar_private <vaka.json> --comm tcp [--secret-file F] [--port P] [--scheduler auto|slurm|pbs|env] [--comm-check]` (İP-8c2; her ikilide).
  `--help` tüm kipleri listeler (`--np`, `--comm`, `--reduce`, `--decompose`, `--regions`, `--reconstruct`).
* `oscar_private <vaka.json> --comm mpi [--comm-check] [--reduce tree|mpi]` (İP-8m; **yalnız MPI derlemesi**, `derle_mpi.sh`; `srun --mpi=pmix` ya da `mpirun -n N` ile
  başlatılır). `--reduce` (İP-8k1): `tree` (varsayılan; binomial ağaç, bit-aynı) | `mpi` (yerel MPI toplu işlemleri, D4; garanti yok);
  başka değer ya da eksik değer -> kullanım hatası (stderr `HATA: --reduce ...`, çıkış 2). Rank/size MPI'dan gelir; TCP'ye özgü bayraklar (`--secret-file`, `--port`, `--scheduler`, `--rank`, `--size`, `--master`, ...)
  MPI kipinde kullanım hatasıdır (stderr `HATA: ...`, çıkış 2). `--comm-check` vaka olmadan yalnız iletişim denetimi yapar.
  MPI'sız (varsayılan) ikilide `--comm mpi` -> stderr `HATA: bu ikili MPI desteği olmadan derlendi ...`, çıkış 2.
* **Dağıtık çözüm (İP-8b7).** Her iki kipte her rank yalnız `<vaka kökü>/processor<rank>/` alt ağını okur (global ağ hiçbir rank'ta
  kurulmaz; vaka kökü `output.foam` kökü kuralıyla, bkz. (e3)). Önce `--decompose N` (ya da `--decompose N --regions`) gerekir:
  `decomp.json` yoksa/bozuksa, `nParts` ≠ rank sayısı ise ya da bir rank'ın processor dizini eksikse **tüm rank'larda**
  `HATA: küme kipi: ...` (+ öneri satırı), summary `status=error`, çıkış 1 (toplu karar; asılı kalma yok). Vaka/processor ağı okuma
  hatası da toplu karara bağlanır (en küçük hatalı rank'ın iletisi, çıkış 1). Çözüm sırasında bir rank'ın hatası: TCP'de iptal yayılımı
  (çıkış 1/5), MPI'da `MPI_Abort`.
* **Çıktılar.** stdout, `summary.json`, `residuals.csv` yalnız rank 0. `summary.json` biçimi seriyle aynıdır; değerler dağıtık
  hesaplanır: yama raporları `Solver::globalReports()` (tek vektör indirgemesi), `mesh` bölümü toplu indirgemeyle (hücre/yüz sayısı,
  hacim toplamı, en büyük non-ortogonallik/çarpıklık — işlemci yüzleri dahil, seriyle bit aynı maks —, `points` = pointProcAddressing
  maks + 1), `heat_source_total` gSum. `files`: `history` (+ VTU açıksa `result.pvtu`/`boundary.pvtp`). postProcessing raporları
  `ReportWriter` ile (tüm rank'larda kurulur/çağrılır, yalnız rank 0 yazar). Alanlar `processor<K>/<N>/` (`output.foam`, (e3));
  VTU yalnız `output.vtu` açıkça `true` ise. `Rapor ...` satırları globalReports'tan. Ek stdout: `OSCAR küme kipi: ...`,
  `Paralel: küme tcp|mpi, P rank (processor dizinleri: <kök>)`, global ağ özeti.
* `--check`, `--check-mesh`, `--write-mesh` küme kipinde seri yoldan yalnız rank 0'da koşar (diğerleri bekler).
* Ortam: `OSCAR_MPI_RECV_TIMEOUT=<s>` (recv güvenlik ağı, vars. kapalı), `OSCAR_MPI_ALL_STDOUT=1` (tanı). MPI başlatılamazsa çıkış 6.

**Masaüstü paralel kip (İP-8b7).** `oscar_private <vaka.json> --np N` (1 ≤ N ≤ min(4096, hücre sayısı); geçersiz/eksik değer,
`--comm` ile birlikte -> `HATA: ...` + kullanım, çıkış 2; `--version` önceliklidir; `--check`/`--check-mesh`/`--write-mesh` ile seri yol).
* Tek süreç, N rank (bellek içi `ThreadWorld`). Vaka ve GLOBAL ağ bu süreçte okunur (masaüstünde kabul); hücre -> parça ataması
  `--decompose N` aracıyla AYNIDIR (RCB, varsayılan seçenekler, yaklaşık hücre merkezleri: yüz nokta ortalamalarının ortalaması),
  bellek içinde kurulur (`ParContext::fromDecompose`); processor dizinleri OKUNMAZ ve YAZILMAZ.
* Çözüm, rapor yazıcı ve `summary.json` değerleri küme kipiyle aynı dağıtık koddan geçer: **aynı N'de `--np` ≡ `--comm tcp` ≡ `--comm mpi`
  (varsayılan `--reduce tree`) BİT AYNIDIR** (alanlar, residuals.csv, postProcessing, summary.json — `elapsed_s` ve `files` hariç).
* Çıktı TEK PARÇA ve seri kiple aynı yerde: alanlar rank'lardan global sıraya toplanır, çözmeyen birleştirilmiş çözücü
  (`Solver(GatheredTag)`) ile seri yazıcılar `result.vtu`/`boundary.vtp` (seri varsayılanı), `<kök>/<N>/` (`output.foam`; küme
  çıktısının `--reconstruct`'ı ile bayt aynı) yazar. `--np 1` seri yolu kullanır (çıktı seriyle bayt aynı). Not: tek parçalı ayrıştırma
  bile iç yüzleri üst üçgen (sahip, komşu) sırasına dizer; ağ bu sırada değilse (ör. polyMesher çatal ağı) 1 rank'lık küme koşusu
  (`--decompose 1` + `--comm`) seriden yuvarlama düzeyinde ayrışır.
* Ek stdout: `Paralel: masaüstü --np (ThreadWorld), N rank (...)`, global ağ özeti.
* **Seriyle fark (D3).** N > 1'de toplama sırası ve rank'lar arası blok-Jacobi önkoşulu (U/T/k/ω doğrusal çözücü bağıl toleransı 0.1)
  nedeniyle ara iterasyonlar seriden farklıdır; yakınsamış çözümler tolerans düzeyinde uyar (varsayılan ayar ≤ 1e-4; sıkı ayar —
  tüm `control.tolerance` 1e-12, `p_rel_tol` 0 — laminer ≤ 1e-9, türbülanslı ≤ 1e-7). Yakınsamayan (salınımlı) vakalarda (ör. çatal
  SST) N > 1 yörüngesi seriden ayrışır; yalnız istatistiksel uyum beklenir. Doğrulama: `bash tests/surucu_testi.sh --catal <polyMesh>`.
  **Bant ortalaması kuralı (yakınsamayan vakalar; K1/K2'nin karşılığı).** Fark iterasyon sonu alanlarıyla değil, son N (ör. 500)
  iterasyonun bant ortalamasıyla ölçülür: |ort_paralel − ort_seri| ≤ 0.2·σ_bant (σ_bant: iki bandın örnek standart sapmalarının
  havuzlanmışı) ise vaka "istatistiksel eşdeğer" sayılır. Ölçütler: çıkış/geri akış debi oranı, giriş basıncı, viskoz (duvar) kuvvet.
  Araç: `python3 -B tests/catal_uzun_karsilastir.py`; çatal sonucu: `tests/referans/catal_seri_paralel.json`.

**Ön ayrıştırma (ek; İP-8d2, kaynak `src/decomp_tool.*`).** `oscar_private <vaka.json> --decompose N [--method rcb|graph] [--threads T]`
* Vakanın ağını (`mesh.type=polyMesh`: `mesh.path`; `box`: bellek içi kutu ağı; `mesh.scale` uygulanır) N parçaya böler ve
  `<vaka kökü>/processor<K>/constant/polyMesh/{points,faces,owner,neighbour}` (ikili, `LSB;label=32|64;scalar=64`, faceCompactList),
  `boundary` (ascii; özgün yamalar + `procBoundary<K>to<M>`), `{cell,face,point,boundary}ProcAddressing` yazar (kanonik sözleşme:
  `src/parallel/decomposition/decomp.hpp` başı; dosyalar bellek içi `decompose()+writeProcessorMeshes` ile aynı atamada **bayt aynı**). **Vaka kökü:**
  polyMesh dizini `…/constant/polyMesh` ise iki üstü; değilse ve kutu ağında vaka dosyasının dizini.
* Kökte en son `decomp.json` (şema `oscar-private-decomp/1`) yazılır: `nParts`, `method`, `tool`, `global` (`nCells`, `nFaces`,
  `nInternalFaces`, `nPoints`, `nPatches`), `source` (`path`, `bytes`, `mtime_utc`), `options`, `partStats` (dengesizlik, kesik yüz,
  parça başına hücre/işlemci yüzü/komşu/bileşen), `output`. Süre ve iş parçacığı sayısı içermez: çıktı T'den bağımsız, bayt aynı.
  `decomp.json` yoksa ayrıştırma yarım kalmıştır. Paralel çözücü (İP-8b1) `nParts`ı rank sayısıyla karşılaştırmak içindir (P≠nParts -> HATA beklenir).
* **Üzerine yazma yok:** kökte `processor<sayı>` dizini varsa `HATA: vaka kökünde önceki ayrıştırmaya ait processor dizinleri var ...`,
  çıkış 1 (araç hiçbir şey silmez; eski dizinleri kullanıcı siler/taşır). `--force` yoktur.
* Bölümleme varsayılanı RCB + sınır iyileştirme + bağlantı onarımı (`src/parallel/decomposition/partition.hpp`); hücre merkezi = yüz nokta ortalamalarının
  ortalaması. Bozuk ağ (kesik dosya, aralık dışı indis, üst üçgen dışı sıra, yama sırası) -> `HATA: <dosya>: ...`, çıkış 1.
  Geçersiz/eksik `N`, `--method`, `--threads` (1..1024), bilinmeyen bayrak, vaka yok -> `HATA: ...` + kullanım, çıkış 2.

### Paralel iletişim: toplu işlemler, determinizm ve etiketler (İP-8k1; kaynak `src/parallel/communication/comm.hpp`)
Tüm arka uçlar (bellek içi `ThreadWorld`, TCP `TcpComm`, MPI `MpiComm`) toplu işlemleri **aynı** `Comm` koduyla, `send`/`recv` üzerine
kurulu **sabit binomial ağaç** ile yapar (allreduce Sum/Max/Min — tek değer, vektör, işlem başına karışık vektör, `long long` —,
broadcast, broadcastVec, gather, gatherVec, barrier).
* **Ağaç biçimi.** Göreli rank `q = (rank − kök + P) mod P` (allreduce'ta kök 0). `ebeveyn(q) = q − (q & −q)`;
  `çocuklar(q) = q + 2^k` (`2^k < (q & −q)`, kök için `2^k < P`; `q + 2^k < P`), artan sırada. Derinlik (kökün ardışık adım sayısı)
  `⌈log2 P⌉`; bir allreduce `2⌈log2 P⌉` ileti adımıdır (eski rank 0 yıldızı: `2(P−1)` ileti kökte sıralı).
* **Birleştirme sırası (sabit).** Her düğüm: `acc = kendi değeri`; ardından her çocuğun alt ağaç sonucu **artan rank sırasıyla**
  `acc = op(acc, alt(çocuk))`. Örnek: P=4 `(v0+v1)+(v2+v3)`; P=5 `((v0+v1)+(v2+v3))+v4`; P=8 `((v0+v1)+(v2+v3))+((v4+v5)+(v6+v7))`.
  Max/Min: `acc = acc < x ? x : acc` / `acc = x < acc ? x : acc`. Sonuç kökten aynı ağaçla aşağı yayınlanır (tüm rank'larda aynı bitler).
  `Comm::referenceReduce(perRank, op)` bu sırayı seri olarak taklit eder; testler buna karşı bit düzeyinde karşılaştırır.
  P ≤ 3'te sıra eski rank 0 yıldızıyla (`((v0+v1)+v2)`) aynıdır; P ≥ 4'te toplama sırası değişmiştir (İP-8k1 öncesi paralel sonuçlarla
  P ≥ 4'te bit-aynılık beklenmez, yalnız tolerans).
* **gather/gatherVec** aynı ağaçla yapılır: her düğüm alt ağacını `[u64 uzunluk][veri]` kayıtları olarak göreli rank sırasıyla paketler
  (ara düğüm alt ağacının verisini taşır; tek ileti TCP `maxMsgBytes` sınırına — vars. 2 GiB — tabidir).
* **Determinizm sözleşmesi.**
  * **D1** Aynı ayrıştırma + aynı P + aynı iş parçacığı sayısı T + aynı ikili ile tekrarlanan koşular **bit düzeyinde aynıdır**
    (zamanlama, ağ gecikmesi, iş parçacığı sırası sonucu etkilemez). P=1 seri yol dahil.
  * **D2** Aynı P'de arka uçlar arası: ThreadWorld ≡ TCP ≡ MPI (varsayılan politika) **bit düzeyinde aynıdır** (aynı ağaç kodu).
  * **D3** Farklı P'ler arasında yalnız **tolerans** düzeyinde uyum garanti edilir (toplama sırası P'ye bağlıdır).
  * **D4** `CollectivePolicy::Native` (`--comm mpi --reduce mpi`): yerel MPI toplu işlemleri (`MPI_Allreduce`/`MPI_Bcast`/`MPI_Gatherv`)
    kullanılır. **Hiçbir bit-aynılık garantisi yoktur** (sabit P ve sabit kitaplık ayarında tekrar edilebilir olabilir ama ağaçla ve
    diğer arka uçlarla aynı olmayabilir; MPI kitaplığı/algoritma seçimi/hcoll/düğüm yerleşimi sonucu değiştirebilir). Native yalnız
    açıkça istenince etkinleşir; `--comm-check` bu kipte farkı hata değil `BİLGİ:` satırı olarak raporlar.
* **Etiketler.** Kullanıcı (noktadan noktaya) etiketleri `0 ≤ etiket ≤ 32767 − 4 = 32763` (`Comm::kMaxPortableUserTag`) olmalıdır:
  MPI standardı yalnız `MPI_TAG_UB ≥ 32767` garanti eder ve MPI arka ucu etiketleri +4 kaydırır. Negatif etiketler `−1..−4`
  (`kTagReduce`, `kTagBcast`, `kTagGather`, `kTagBarrier`) toplu işlemlere ayrılmıştır. Toplu işlemler tüm rank'larca aynı sırada ve
  aynı argüman boyutlarıyla çağrılmalıdır.
* **ThreadWorld alım gecikmesi (Hızlandırma 5, 2026-12-12).** Alıcı rank, ileti yoksa uyumadan önce en çok `OSCAR_COMM_SPIN_US`
  mikrosaniye (varsayılan 50; `0` kapatır) kilitsiz döner-bekler; gönderen yalnız uyuyan alıcı varsa uyandırır. Rank sayısı donanım iş
  parçacığı sayısını aşarsa dönme kendiliğinden kapanır. Ölçüm (4 çekirdek): 4 rank allreduce 51 → 5 µs, komşu halo 13 → 4 µs.
  Sonuçlar değişmez (yalnız zamanlama).
* **Krylov yakınsama denetimi (Hızlandırma 5).** PCG, PBiCGStab ve GAMG-FCG paralelde kalıntı normunu güncellemeden hemen sonra
  indirger (eskiden bir sonraki yinelemenin nokta çarpımıyla birleştirilip her çözümde bir önkoşul/Amul ya da bir V-döngüsü boşa
  harcanıyordu). Aritmetik ve toplama sırası aynı: sonuçlar ve yineleme sayıları bit düzeyinde değişmedi.
* **Aşama profili.** `OSCAR_PROFILE=1` ortam değişkeni koşu sonunda rank 0 ve rank'lar arası en büyük süreyle momentum (montaj +
  çözüm), basınç (montaj + çözüm), sınır güncelleme, süreklilik, türbülans ve enerji sürelerini stdout'a yazar (sonuçları değiştirmez).

---------------------------------------------------------------------------------------------------

## (d) VTK çıktıları (`result.vtu`, `boundary.vtp`; yalnız `output.vtu=true`)

Biçim: VTK XML, `byte_order="LittleEndian"`, `header_type="UInt64"`, veri `appended` + `encoding="raw"` (her blok: 8 bayt UInt64 bayt sayısı başlığı + ham veri). Tüm gerçek diziler Float64.

**result.vtu** (UnstructuredGrid): hücre tipi **42 (VTK_POLYHEDRON)**; `Cells` içinde `connectivity, offsets, types, faces, faceoffsets` (Int64). Yüzler hücre için dışa dönüktür.
- `PointData`: `p`, `U` (3 bileşen), `T` (yalnız `energy`). Hücre değerlerinin ters-uzaklık ortalaması; sınır noktalarında sınır yüz değerlerinin alan ağırlıklı ortalaması (`empty` yüzler hariç).
- `CellData`: `p`, `U`, `magU`, `T` (yalnız `energy`), `cellVolume`, `k`, `omega`, `nut`, `wallDistance` (yalnız `k-omega-sst`), `massImbalance`. (`nut` = mut/rho.)

**boundary.vtp** (PolyData, her sınır yüzü bir çokgen): **`empty` yamaların yüzleri yazılmaz.** `CellData` (sırayla): `patchId` (Int32, ağ yama sırası), `p`, `U` (3), `wallShearStress` (3; duvar dışında 0), `magWallShearStress`, `yPlus` (yalnız `k-omega-sst`), `T` ve `wallHeatFlux` (yalnız `energy`; W/m², akışkana doğru +).

---------------------------------------------------------------------------------------------------

## (e) OpenFOAM biçiminde alan çıktısı (`output.foam`, İP-F1; kaynak `src/io/output/foam_output.cpp`)

FoamStudio / ParaView'in OpenFOAM okuyucusu (`<vaka>.foam`) sonuçları vaka dizininden okusun diye yazılır.
OpenFOAM yalnız **dosya biçimi** olarak kullanılır (kod özgündür, bağımlılık yoktur).

- **Koşul:** vaka kökünde `0/` dizini **yoksa hiçbir şey yazılmaz** (stdout + summary `warnings`:
  `output.foam: vaka kökünde 0/ dizini yok (...)`). `0/`, `constant/`, `system/` ve `<vaka>.foam` dosyasına
  **hiç dokunulmaz** (Workbench/FoamStudio yazar). Yazılırsa stdout'a `OpenFOAM biçiminde alanlar: <dizin>` basılır.
- **Zaman dizini:** `<vaka kökü>/<N>/`, N = yapılan iterasyon sayısı (summary `iterations`). Yalnız çözüm sonunda
  yazılır (`write_interval` ara yazımı yok). `<N>/uniform/time` yazılmaz. Aynı N varsa dosyalar üzerine yazılır.
- **Dosyalar:** `U` (volVectorField), `p`; `k`, `omega`, `nut` (yalnız `k-omega-sst`); `T` (yalnız `energy`);
  `yPlus` (akış açıksa); `wallHeatFlux` (yalnız `energy`). `flow=false` ise `U`, `p`, `yPlus` yazılmaz.

| Alan | dimensions | Not |
|---|---|---|
| `U` | `[0 1 -1 0 0 0 0]` | |
| `p` | `[0 2 -2 0 0 0 0]` / `[1 -1 -2 0 0 0 0]` | kinematic: p/rho; absolute: p + operating_pressure |
| `k`, `omega`, `nut` | `[0 2 -2 …]`, `[0 0 -1 …]`, `[0 2 -1 …]` | nut = mut/rho |
| `T` | `[0 0 0 1 0 0 0]` | |
| `yPlus` | `[0 0 0 0 0 0 0]` | iç alan 0; yalnız duvar (`wall` koşullu) yüzlerde dolu: SST'de duvar fonksiyonu y+, laminerde y·sqrt(|τw|/ρ)/ν |
| `wallHeatFlux` | `[1 0 -3 0 0 0 0]` | W/m², duvardan akışkana +; iç alan ve duvar dışı yamalar 0 |

- **Başlık:** `FoamFile { version 2.0; format ascii|binary; [arch "LSB;label=32;scalar=64";] class vol…Field;
  location "N"; object <ad>; }` (`arch` yalnız binary). İç alan her zaman `nonuniform List<scalar|vector> n (...)`.
  ascii: 15 anlamlı basamak; binary: `n` + `(` + ham küçük-endian float64 + `)`. Boş liste her iki biçimde `0()`.
- **boundaryField:** yama adları ve sırası `polyMesh/boundary` ile aynı. Tip ağdaki yama tipine göre:
  `empty` → `type empty;`, `symmetry` → `type symmetry;`, `symmetryPlane` → `type symmetryPlane;`, `wedge` → `type wedge;`
  (değersiz); diğer tüm yamalar `type calculated; value nonuniform List<…> n (...)` gerçek yüz değerleriyle
  (`boundary.vtp` ile aynı: duvarda U = duvar hızı, girişte uygulanan değer, çıkışta ekstrapole).
- **Atomik yazım:** her dosya `<dosya>.oscar_tmp`'ye yazılıp yeniden adlandırılır (Windows: `MoveFileEx`, üzerine yazar).
- **Doğrulama:** `python3 -B tests/foam_cikti_testi.py <ikili> [calisma_dizini]` (bağımsız okuyucu ↔ result.vtu,
  pyvista/vtk OpenFOAMReader, varsa OpenFOAM `foamToVTK` / `foamFormatConvert`).

---------------------------------------------------------------------------------------------------

## (e3) Küme kipi çıktısı: parça başına yazım ve `--reconstruct` (İP-8o1; `src/io/output/foam_output.cpp`, `src/apps/utilities/reconstruct/reconstruct.cpp`, `src/io/output/output.cpp`)

- **Parça başına yazım:** ParContext'li ve P > 1 bir Solver için `writeFoamFields` TOPLU çalışır (tüm rank'lar çağırır); her rank
  `<kök>/processor<K>/<N>/` altına seri çıktıyla AYNI alan dosyalarını (U, p, T, k, omega, nut, yPlus, wallHeatFlux), aynı biçimde
  (`output.foam.format`, `pressure`) yazar. Kök = `output.foam.case_dir` / `mesh.path`'ten türetilen kök / (kutu ağı) vaka dizini.
  Kümede `format="binary"` önerilir (>= 1 M hücrede ascii için UYARI). `processor<K>` eksikse hiçbir rank yazmaz (toplu karar + UYARI);
  bir rank yazamazsa tüm rank'larda Error (kilitlenme yok). `0/` aranmaz.
- **Yamalar:** özgün yamalar özgün sırada (yüzü olmayan dahil): `calculated` + gerçek yüz değerleri; `empty/symmetry/symmetryPlane/wedge`
  değersiz. İşlemci yamaları `type processor; value nonuniform List<T> n(...)` ve değer = **YÜZ değeri** `w*sahip + (1-w)*komşu`
  (OpenFOAM `processorFvPatchField` değerlendirmesi; global yönde, iki rank'ta bit aynı; `w` = ağ ağırlığı). Komşu hücre değeri tek halo
  iletisiyle (`partag::kOutput`) alınır. OpenFOAM v1912 `reconstructPar` ve ParaView `decomposed` okuyucusu dosyaları kabul eder.
- **`output.foam.keep`:** bkz. (a) tablosu. Çözücünün kendi yazdığı çıktıyı döndürmesi çalışma zamanı davranışıdır; kullanıcı dosyaları silinmez.
- **VTU (küme):** varsayılan KAPALI; yalnız `output.vtu` vakada açıkça `true` ise (`CaseSpec::vtuExplicit && writeVtu`) sürücü
  `writeVtuParallel` çağırır: `result_<K>.vtu`, `result.pvtu` (ve `boundary_<K>.vtp`, `boundary.pvtp`; işlemci yüzleri hariç). Nokta verisi
  parça içi ağırlıklıdır (arayüzde süreksiz olabilir).
- **`--reconstruct [--time N] [--fields U,p]`:** `oscar_private <vaka.json | kök dizini> --reconstruct` (`src/apps/oscarPrivate/main.cpp` bağlantısı İP-8b7;
  `--version` önceliklidir). Tek düğümde `cellProcAddressing`,
  `boundaryProcAddressing` ve `faceProcAddressing` ile `<kök>/<N>/` altına birleştirir (kökte `constant/polyMesh/boundary` gerekir; global ağ
  okunmaz). `--time` yoksa processor0'daki en büyük (0 hariç) zaman. Bellek: tek alan + parça başına 32 bit hücre haritası; dosyalar akışlı yazılır.
  Çıktı seri tek parça çıktıyla BAYT AYNIDIR (aynı yazıcı; ascii `%.15g` gidiş-dönüşte kayıpsız). Eksik/çift hücre ya da yüz -> Error.
- **Doğrulama:** `bash tests/par_cikti_testi.sh` (`tests/par_cikti_main.cpp` + `tests/par_cikti_kontrol.py`).

## (e2) Rapor çıktısı (`output.reports`, İP-F2; kaynak `src/io/output/foam_reports.cpp`)

FoamStudio / Workbench rapor okuyucuları (`results_oscar.parse_dat_last`, `read_fo_header`, `collect_metrics`) OpenFOAM
işlev nesnesi çıktılarını okur; OSCAR Private aynı **dosya biçimini** yazar (kod özgündür).

**Tanım** (`output.reports[i]`; bilinmeyen anahtar UYARI):

| Anahtar | Tip | Açıklama |
|---|---|---|
| `name` | string | Zorunlu; dizin adı olur (`/ \ : * ? " < > \|` içeremez, `.`/`..` olamaz; büyük/küçük harf duyarsız tekil, aksi HATA). |
| `kind` | string | `surface` (varsayılan) \| `volume` \| `force`; başka -> HATA. |
| `operation` | string | surface: `area-weighted-average`, `mass-weighted-average`, `mass-flow-rate`, `volume-flow-rate`, `integral`, `sum`, `min`, `max`, `facet-average`, `uniformity-index`, `area`; volume: `volume-average`, `volume-integral`, `mass-weighted-average`, `min`, `max`; force: `force` (varsayılan). Başka -> HATA. |
| `field` | string | `p` \| `U` \| `T` \| `k` \| `omega` \| `nut` \| `phi` (phi yalnız surface). Debi işlemlerinde `phi` (başka değer UYARI, phi kullanılır); `area`/`force`'ta yok sayılır; diğer işlemlerde zorunlu (yoksa/tanınmazsa HATA). Alan bu fizikte yoksa (T enerji kapalı, k/omega/nut laminer, p/U/phi akış kapalı) UYARI ve rapor yazılmaz. |
| `patch` / `patches` | string / [string] | surface: tek yama (zorunlu); force: bir ya da daha çok yama (zorunlu); volume: yok sayılır (UYARI; tüm hacim). Ağda olmayan yama UYARI ile atlanır; geçerli yama kalmazsa rapor yazılmaz. Kuvvet raporunda duvar olmayan yama UYARI (katkısı 0). |

**Dizin:** `<kök>/postProcessing/<name>/0/` — kök: `output.foam` vaka kökü (`case_dir` ya da `mesh.path`'ten türetilir;
`output.foam` kapalı olsa da aynı kural), çözülemezse (kutu ağı, `case_dir` yok) `output.dir`. Dizinler yoksa oluşturulur.
Dosyalar **koşu başında yeniden oluşturulur** (eski içerik silinir; `postProcessing/<name>/` altındaki BAŞKA zaman dizinlerine
dokunulmaz — eski bir OpenFOAM koşusunun `<t>/` dizini kalmışsa okuyucular en büyük zamanı seçebilir). Her iterasyonun sonunda
(sınır değerleri güncel; `log_interval`'dan bağımsız) bir satır eklenir ve diske boşaltılır. `--check` dosya yazmaz.

**Biçim** (sekme `\t`; skaler `%.14e`; vektör `(x y z)`; zaman sütunu iterasyon, 16 karaktere sola yaslı):
```
surfaceFieldValue.dat                         volFieldValue.dat              force.dat
# Region type : patch <yama>                  # Region type : all            # Force
# Faces         : <n>                         # Cells         : <n>          # CofR          : (0 0 0)
# Area          : <alan>                      # Volume        : <hacim>      # Patches       : (<yama> ...)
# Scale factor  : 1.00000000000000e+00        # Scale factor  : 1.0...e+00   #
# Time          \t<sütun>                     # Time          \t<sütun>      # Time          \t(total_x total_y total_z)\t(pressure_x pressure_y pressure_z)\t(viscous_x viscous_y viscous_z)
1               \t<değer>                     1               \t<değer>      1               \t(Fx Fy Fz)\t(Px Py Pz)\t(Vx Vy Vz)
```

| İşlem | Sütun | Tanım (yama yüzleri f, alan A_f; hücreler c, hacim V_c) |
|---|---|---|
| area-weighted-average | `areaAverage(f)` | Σ φ A / Σ A |
| mass-weighted-average (surface) | `weightedAverage(f)` | Σ φ_f·φ / Σ φ_f (işaretli akı ağırlığı); \|Σ φ_f\| ≤ 1e-300 ise alan ortalaması (summary `T_avg_mass` ile aynı) |
| mass-flow-rate, volume-flow-rate, sum | `sum(f)` | Σ φ (debilerde f = phi) |
| integral | `areaIntegrate(f)` | Σ φ A |
| min / max | `min(f)` / `max(f)` | bileşen bazında |
| facet-average | `average(f)` | Σ φ / n |
| uniformity-index | `uniformity(f)` | γ = 1 − Σ\|φ − φ̄\|A / (2\|φ̄\| Σ A), φ̄ alan ortalaması; vektörde yüz normali bileşeni (U·n) |
| area | `area` | Σ A |
| volume-average / volume-integral | `volAverage(f)` / `volIntegrate(f)` | Σ φV/ΣV, Σ φV |
| mass-weighted-average (volume) | `weightedVolAverage(f)` | Σ ρφV/Σ ρV |
| min / max (volume) | `min(f)` / `max(f)` | hücre değerleri, bileşen bazında |
| force | 3 vektör | summary `patches[].force` ile aynı tanım, yamalar toplamı: basınç Σ p_gauge S_f + viskoz Σ (μ+μ_t) A/d ·(U_P − U_w)_teğet; yalnız duvar yamaları (diğerleri 0). total = pressure + viscous. Birim N (her iki kipte). |

**Birim ve işaret** (`output.foam.pressure`, blok kapalı olsa da okunur; varsayılan `kinematic`): yüz akısı `phi` dışarı
doğru **+** (giriş negatif). `kinematic`: phi hacimsel [m³/s] (= kütle akısı/ρ), `p` kinematik [m²/s²] (p_gauge/ρ) — simpleFoam
gibi; `absolute`: phi kütlesel [kg/s], `p` mutlak [Pa] (p_gauge + `operating_pressure`) — rhoSimpleFoam gibi. Diğer alanlar SI
(`nut` = μ_t/ρ). Son satır summary.json ile tutarlıdır: sum(phi)·(ρ | 1) = `mass_flow`, areaAverage(p)·ρ ya da − p_op =
`p_avg`, areaAverage(T) = `T_avg_area`, weightedAverage(T) = `T_avg_mass`, areaAverage(U) = `U_avg`, force total = `force`.
Workbench gösterimi (`results_oscar.display_value`): debi = −sum(phi)·(ρ sıkıştırılamazda), p = areaAverage·ρ ya da − p_op.
- **Doğrulama:** `python3 -B tests/rapor_testi.py <ikili> [calisma_dizini] [--workbench <kök>] [--catal <dizin>]`.

---------------------------------------------------------------------------------------------------

## (f) Bölgeli ön ayrıştırma — `--decompose N --regions` (OP-B1; kaynak `src/decomp_regions.*`) — sözleşme v1 (A1)

**Tek kaynak:** polyMesher deposunda `docs/bolgeli_ag_sozlesmesi.md` (v1, 2026-12-07): `.pmif` arayüz kaydı, `bolgeler.json` v1
(aşağıdaki OSCAR anahtarları + polyMesher ekleri), global numaralama ve 64 bit kuralları, arayüz yönü / nokta eşleme, bit-aynılık
sınıfları (özdeş dönüşüm: bit aynı; dönel/öteleme: `match_tolerance`), periyodik + arayüz kesişim kuralı. Bu bölüm OSCAR'ın o
sözleşmeden okuduğu kısmın özetidir; çelişki olursa ortak belge geçerlidir. v1 manifest uyumu (A1): `schema` tam olarak
`oscar-private-regions/1` olmalı (başka sürüm HATA); `contract`, `regions` (nesne), `instances[].region`,
`interfaces[].{kind (region|periodic), pmif, writer, n_faces, pmif_poly_sha256}` uyarısız kabul edilir, OSCAR'ca okunmaz
(`kind` başka değer HATA; `instances[].region` `regions`'ta yoksa UYARI).

`oscar_private [<vaka.json>] --decompose N --regions bolgeler.json [--root D] [--method rcb|graph] [--threads T]`
(`src/apps/oscarPrivate/main.cpp`, İP-8b7: `wantsDecompose && wantsRegions` -> `decomposeRegionsMain`; `--version` önceliklidir).
polyMesher'ın ayrı ikili polyMesh olarak ürettiği bölgelerden GLOBAL AĞ KURMADAN `<kök>/processor<K>/constant/polyMesh`
(+ `*ProcAddressing`, `decomp.json`) yazar. Dosya biçimi ve processor dizini sözleşmesi `--decompose` ile aynıdır (label=32
otomatik: tüm sayılar < 2^31 ise; OpenFOAM v1912 okur). Kök: `--root` > vaka dosyasının dizini > manifest `root` > manifest dizini.
Kökte `processor<sayı>` varsa HATA (üzerine yazmaz, silmez). Çıkış: 0 / 1 (`HATA: ...`) / 2 (kullanım).

**Manifest `bolgeler.json`** (şema `oscar-private-regions/1`; göreli yollar manifest dizinine göre; bilinmeyen anahtar UYARI):

| Anahtar | Tip | Açıklama |
|---|---|---|
| `schema` | string | `oscar-private-regions/` ile başlamalı (yoksa kabul) |
| `scale` | number > 0 | vars. 1; dönüşümden ÖNCE noktalara çarpılır |
| `root` | string | isteğe bağlı çıktı kökü |
| `match_tolerance` | number (0, 0.1] | vars. 1e-6; arayüz noktası eşleşmesi, yüz boyuna göre bağıl |
| `instances[]` | dizi (≥1) | `{name, path, transform, parts}` — sıra = global örnek sırası |
| `instances[].name` | string | vars. `i<k>`, tekil |
| `instances[].path` | string | bölge artefaktı: polyMesh dizini (ya da `constant/` / vaka dizini) |
| `instances[].transform` | object | `{"type":"identity"}` (vars.; bitler değişmez) \| `{"type":"rotation","axis":[x,y,z],"origin":[x,y,z],"angle_deg":a}` \| `{"type":"translation","vector":[x,y,z]}` |
| `instances[].parts` | int 1..65535 | isteğe bağlı sabit parça sayısı |
| `interfaces[]` | dizi | `{"id", "a": {"instance": ad\|indis, "patch": ad}, "b": {...}}` |

Dönme: n = eksen/|eksen|, θ = a·(π/180), R = cI + s[n]× + (1−c)nnᵀ; p' = o + ((R₀₀dx + R₀₁dy) + R₀₂dz) ... (bu işlem sırası
sözleşmedir; Python birleştiricisi `tests/bolge_uret.py` aynı sırayla bit aynı üretir). Aynı artefakt birden çok örnekte
kullanılabilir (dönel çoğaltma); (artefakt, N_r) bir kez bölümlenir (artefaktın yerel koordinatlarında).

**Arayüz sözleşmesi.** `a` ve `b` yamalarının yüz sayıları eşit; i. yüzler aynı fiziksel yüz, her taraf KENDİ hücresinden
dışarı bakar. Nokta eşlemesi B_i[k] = A_i[(s − k) mod n] (s yüz başına en yakın noktadan bulunur; kanonik s = 0:
B = [a0, a(n−1) … a1]); dönüşümden sonra sapma ≤ `match_tolerance`·yüz boyu olmalı (aynı yönlü yüzde açık HATA). Bir yama
en çok bir arayüzde. Arayüzde kullanılmayan yamalar (ör. açık halkanın uç `arayuz_*` yamaları) sıradan sınır yamasıdır.

**Global numaralama** (processor dosyaları bu birleştirilmiş ağın `decompose()+writeProcessorMesh` çıktısıyla BAYT AYNIDIR):
* hücre = örnek ofseti + yerel hücre;
* nokta: örnekler sırayla, her örneğin kalan noktaları yerel sırayla; arayüz noktaları birleşim-bul ile eşlenir, temsilci en
  küçük (örnek, yerel nokta) — düşük numaralı örnek tarafı; atılan noktalar temsilcinin numara ve koordinatını alır;
* iç yüzler: örnek i bloğu = i'nin bölge iç yüzleri ∪ global sahibi i'de olan arayüz yüzleri, (global sahip, global komşu)
  üst üçgen birleşimi; eşit anahtarda bölge yüzü önce, arayüz yüzleri (arayüz sırası, yüz sırası). Arayüz yüzünün nokta
  sırası global sahip tarafının yamasındaki gibidir;
* sınır: yamalar ADA göre birleşir (ilk görülme: örnek, yama sırası; tipler aynı olmalı), yüzler örnek sırasıyla;
* parçalar: N_r örnek başına (≥1; kalan parçalar en büyük hücre/parça yüküne tek tek), numaralar örnek sırasıyla ardışık.
  **N ≥ örnek sayısı** olmalıdır (bir parça tek örnekte kalır). Tek örnekli özdeş manifest = `--decompose` (bayt aynı).

**Bellek.** Aynı anda yalnız bir bölge (kompakt 32 bit indisli diziler) + arayüz tabloları + (artefakt, N_r) başına 2 bayt/hücre
parça önbelleği. Bölgeler iki kez okunur (bölümleme, yazım) ve bir sayım geçişi (owner/neighbour).

**`decomp.json`** `--decompose` anahtarlarına ek `regions`: `schema`, `manifest`, `scale`, `numbering`, `instances[]`
(`name, path, meshDir, transform, nCells, nFaces, nInternalFaces, nPoints, nPointsShared, cellOffset, pointOffset,
faceBlockStart, nParts, partOffset`), `interfaces[]` (`id, a, b, nFaces, nPointPairsNotBitIdentical, maxPointDistRel`),
`warnings`. `partStats` bölgeli sayımlardır (`nComponents` örnek içi bölümleme istatistiğinden).
- **Doğrulama:** `bash tests/decomp_regions_testi.sh [--catal <polyMesh>]` (`tests/decomp_regions_test_main.cpp`,
  üreteç/birleştirici `tests/bolge_uret.py`).

## (g) HDF5 kayıt dosyaları ve restart (Faz 0; kaynak `src/io/`, ayrıntı `docs/KAYIT_HDF5.md`)

Vaka anahtarları: `output.hdf5` (bkz. (a) output), `control.write_interval`, `restart.file` (göreli yol vaka dizinine göre;
komut satırında `--restart` üstündür), `mesh.type = "ocas"`. Anahtarlar yoksa davranış ve tüm çıktılar bayt aynıdır.

* `<output.dir>/<ad>.ocas.h5` koşu başında, `<ad>.odat.h5` her `write_interval` iterasyonda ve sonda (atomik değiştirme),
  `<ad>.xmf` her veri yazımında. `keep > 0`: ara kayıtlar `<ad>-<iterasyon 6 hane>.odat.h5`, bu koşunun en yeni `keep` tanesi.
* Diziler global sıradadır; kayıt yazıldığı rank sayısından bağımsız olarak her kipte ve her rank sayısıyla açılır.
* Restart: `control.iterations` EK iterasyon sayısıdır; iterasyon numarası, `residuals.csv` geçmişi ve summary
  `iterations` kayıttan sürer. Ağ boyutu / topoloji sağlaması ya da türbülans modeli uyuşmazsa, dosya bozuksa
  `HATA: restart: ...` (çözme kipindeki gibi summary.json `status=error`), çıkış 1.
* stdout ek satırları (yalnız anahtarlar varken): `HDF5 kayıt: <ocas> (vaka), <odat> (veri, ...; yazım: <kip>)` ve
  `Restart: <dosya> (iterasyon N; P rank'la yazılmış, commit C; bu koşu Q rank)`.

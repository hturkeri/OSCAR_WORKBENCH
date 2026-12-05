# OSCAR Private — Dosya Sözleşmesi (DONDURULDU)

Sürüm: vaka `oscar-private-case/1`, sonuç `oscar-private-result/1`, çözücü 0.1.0.
Kaynak: `src/case.cpp`, `src/mesh.cpp` (kutu ağı), `src/output.cpp` (`writeSummary`, `writeHistory`),
`src/solver.cpp` (`Solver::run`), `src/main.cpp`. Aşağıdakiler bu kaynaklardan birebir çıkarılmıştır.

> **DEĞİŞİKLİK KURALI.** Bu sözleşmedeki anahtar, tip, varsayılan, sütun, mesaj biçimi ve çıkış kodları
> yalnızca **mimar onayıyla** ve **şema sürümü artırılarak** (`.../2`) değiştirilir. Geriye dönük uyumlu
> ekleme (yeni isteğe bağlı anahtar) bile onay ister. Workbench (Python) tarafı bu belgeye göre yazılır;
> çözücü tarafı bu belgeyi bozan değişiklik yapamaz. `tests/regresyon.py` bu sözleşmenin bekçisidir.

Genel JSON kuralları (`src/json.cpp`): UTF-8 (BOM kabul), `//` satır yorumu kabul edilir, **bilinmeyen anahtarlar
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
| `mesh.type` | string | `"polyMesh"` | `polyMesh` veya `box`; başka değer HATA. |
| `mesh.scale` | number | `1.0` | Tüm nokta koordinatları bu çarpanla ölçeklenir (her iki tipte). |
| `mesh.path` | string | `"constant/polyMesh"` | (`polyMesh`) OpenFOAM polyMesh dizini; göreli ise vaka dosyası dizinine göredir. ascii/binary, label 32/64, scalar 32/64 desteklenir. |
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
| `physics.turbulence` | string | `"laminar"` | `laminar` veya `k-omega-sst`. Takma adlar `kOmegaSST`, `sst`, `k-omega` -> `k-omega-sst`. Başka değer HATA ("physics.turbulence: laminar \| k-omega-sst"). |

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
| `turbulent_intensity` (takma `turb_intensity_frac`) | number | `-1` | giriş/geri akış | Şiddet [-]; `<0`: `turbulence.intensity` kullanılır. |
| `turb_intensity` | number | – | giriş/geri akış | Şiddet **yüzde** olarak; varsa `/100` ile yukarıdakini ezer. |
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
| `numerics.non_orth_correctors` | int | `1` | Non-ortogonal düzeltici sayısı. |
| `numerics.pressure_solver` | string | `"GAMG"` | `GAMG` ise AMG; başka herhangi bir değer PCG kullanır (doğrulanmaz). |
| `numerics.p_rel_tol` | number | `0.05` | Basınç doğrusal çözücü bağıl toleransı. |
| `numerics.skew_correction` | object | `{"enabled": true, "limit": 0.5, "bound": "neighbours"}` | İP-3z2, isteğe bağlı anahtar. **DİKKAT — davranış değişikliği (mimar onaylı, 2026-12-05):** anahtar yokken varsayılan AÇIKTIR; bu nedenle çarpık ağlarda sonuçlar İP-3z öncesinden farklıdır (ör. zigzag_poiseuille: 479 it / dp 1.2745 Pa, `enabled:false` ile 370 it / dp 2.1461 Pa). Dik ağlarda (k = 0) sonuç değişmez. Eski davranış `{"enabled": false}` ile geri alınır. Rhie–Chow yüz akısında (HbyA)_f çarpıklık düzeltmesi δ = k·(∇U)_f, k = C_f − (C_P + (1−w)d) ve sınırlayıcısı. Alt anahtarlar (bilinmeyen alt anahtar UYARI): `enabled` (bool; `false` -> düzeltme yok, İP-3z öncesi davranış), `limit` (number, 0 < limit ≤ 10, aksi HATA; \|k\| > limit·\|d\| ise k yönü korunarak limit·\|d\|'ye kırpılır; 10 pratikte kırpmasız), `bound` (`none` \| `cell` \| `neighbours`, başka -> HATA; düzeltilmiş yüz hızı U_lin+δ bileşen bazında `cell`: [min,max](U_P,U_N), `neighbours`: P, N ve tüm yüz komşuları (sınır yüz değerleri dahil) üzerindeki [min,max] aralığına kıstırılır). Dik/çarpık olmayan ağlarda (k = 0) hiçbir ayar sonucu değiştirmez. `cell` önerilmez: zikzak ağda C_f, P–N doğrusunun dışında olduğundan doğru düzeltmeyi de siler (L1z dp/dx hatası %55/%73/%82). Varsayılanın seçim ölçümleri: `tests/regresyon.py` başlık belgesi (İP-3z2). |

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
| `control.write_interval` | int | `0` | **Ayrılmış, v0.1'de etkisiz** (okunur; sonuç yalnız sonda yazılır). |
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
`oscar_private <vaka.json> [--check] [--check-mesh] [--write-mesh <dizin>]`, `oscar_private --version` (`OSCAR Private 0.1.0`; argv'nin **herhangi bir yerinde** geçerli, çıkış 0), `--help`/`-h` (kullanım, çıkış 0).
`--check`: vaka + ağ + sınır koşulu eşlemesini doğrular, çözmez; başarıda `KONTROL TAMAM: ...` satırı ve çıkış 0, aksi halde `HATA:` ve 1 (summary.json yazılmaz).
`--check-mesh` yalnız ağı okuyup kalite raporu verir; `--write-mesh` ağı OpenFOAM polyMesh olarak yazar.
Bilinmeyen bayrak, `--write-mesh`'te eksik dizin, vaka dosyası yok ya da birden fazla vaka -> `HATA: <Türkçe ileti>` + kullanım, çıkış 2.
Tamsayı anahtarlarda aralık denetimi (aralık dışı/NaN -> HATA): `control.iterations` 1..1e8, `numerics.non_orth_correctors` 0..50, `control.write_interval` 0..1e9, `control.log_interval` (<1 ise 1'e kıstırılır; üst sınır 1e9), `mesh.n[i]` 1..1e6 (toplam hücre <= 3e8). Tamsayı olmayan değer kesilir ve UYARI verilir.
Bilinmeyen anahtar denetimi (iç içe bloklar dahil, `boundaries.<yama>` anahtarları dahil; `mesh.types` ve yama adları serbest): `UYARI: bilinmeyen anahtar 'control.itrations' (yok sayıldı)`.
Çalışma dizini serbesttir; göreli yollar vaka dosyasının dizinine göre çözülür.

---------------------------------------------------------------------------------------------------

## (d) VTK çıktıları (`result.vtu`, `boundary.vtp`; yalnız `output.vtu=true`)

Biçim: VTK XML, `byte_order="LittleEndian"`, `header_type="UInt64"`, veri `appended` + `encoding="raw"` (her blok: 8 bayt UInt64 bayt sayısı başlığı + ham veri). Tüm gerçek diziler Float64.

**result.vtu** (UnstructuredGrid): hücre tipi **42 (VTK_POLYHEDRON)**; `Cells` içinde `connectivity, offsets, types, faces, faceoffsets` (Int64). Yüzler hücre için dışa dönüktür.
- `PointData`: `p`, `U` (3 bileşen), `T` (yalnız `energy`). Hücre değerlerinin ters-uzaklık ortalaması; sınır noktalarında sınır yüz değerlerinin alan ağırlıklı ortalaması (`empty` yüzler hariç).
- `CellData`: `p`, `U`, `magU`, `T` (yalnız `energy`), `cellVolume`, `k`, `omega`, `nut`, `wallDistance` (yalnız `k-omega-sst`), `massImbalance`. (`nut` = mut/rho.)

**boundary.vtp** (PolyData, her sınır yüzü bir çokgen): **`empty` yamaların yüzleri yazılmaz.** `CellData` (sırayla): `patchId` (Int32, ağ yama sırası), `p`, `U` (3), `wallShearStress` (3; duvar dışında 0), `magWallShearStress`, `yPlus` (yalnız `k-omega-sst`), `T` ve `wallHeatFlux` (yalnız `energy`; W/m², akışkana doğru +).

---------------------------------------------------------------------------------------------------

## (e) OpenFOAM biçiminde alan çıktısı (`output.foam`, İP-F1; kaynak `src/foam_output.cpp`)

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

## (e2) Rapor çıktısı (`output.reports`, İP-F2; kaynak `src/foam_reports.cpp`)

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

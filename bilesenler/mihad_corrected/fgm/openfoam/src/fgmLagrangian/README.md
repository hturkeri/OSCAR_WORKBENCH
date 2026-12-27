# fgmLagrangian ve simpleSprayFGMFOAM

OpenCFD OpenFOAM v2412 için `simpleSprayFoam` / `simpleReactingParcelFoam`
tabanlı, kararlı SIMPLE sprey çözücüsü. Çalıştırılabilir dosya adı büyük/küçük
harf duyarlı olarak **simpleSprayFGMFOAM**, yeni kütüphane **libfgmLagrangian.so**.
Yerel OpenFOAM kaynakları esas alınmıştır; özgün SIMPLE döngüsü ve denklemleri
OpenFOAM Foundation / OpenCFD GPL-3.0-or-later lisanslıdır; [COPYING](../../COPYING).
Temel çözücünün kapsamı [OpenFOAM solver listesinde](https://www.openfoam.com/documentation/user-guide/a-reference/a.1-standard-solvers) açıklanır.

## Bileşenler

- `FGMSprayThermo`: `FGMThermo` ile tür termodinamiğini birleştirir. Gazın T, rho,
  Cp, Cv, mu ve lambda değerleri PDF tablosundan gelir. `SLGThermo` üzerinden
  yerel damlacık modellerine aynı alanlar verilir.
- Türlerin JANAF/NASA7 özellikleri mekanizmanın kendisinden aktarılır. Bunlar
  buharlaşma, gaz filmi ve tür entalpileri içindir; gaz karışımının tablo
  özelliklerinin yerine geçirilmez. Tür Y alanları her güncellemede tablodan
  alınır; ayrıca tür taşınım denklemleri çözülmez.
  Cantera ve OpenFOAM'ın evrensel gaz sabiti farkı NASA katsayıları yüklenirken
  hesaba katılır; böylece tür Cp ve entalpileri mekanizmanın referansını korur.
- `fgmSprayCloud`: OpenFOAM `basicSprayCloud` davranışını genişletir; yerel
  sürükleme, ısı aktarımı, enjeksiyon, parçalanma ve buharlaşma modellerini kullanır.
  FGM kaynak projeksiyonları bu sınıftadır.
- `simpleSprayFGMFOAM`: U, p, Zmean, Zvar, fiziksel C ve mutlak ha çözer.
  g, cNorm, eta normalizasyonu `FGMCombustion` içinde kalır.
- `rhoSimpleSprayFGMFOAM`: aynı kaynak dosyası, aynı döngü. Yoğunluk `rhoThermo`
  içinde saklanır (`FGMRhoThermo`) ve basınç çözümünden sonra
  `correctRho(psi*p - psip0)` ile güncellenir. Tablo tek basınçlı olduğundan
  (`psi = rhoTable/pRef`) sonuç yine `rho = psi*p` olur; iki çözücü aynı alanları verir.
  Tek işlevsel fark: `SIMPLE` içine `pMin` / `pMax` yazılırsa basınç bu aralıkta
  sınırlanır (`pressureControl`). Yazılmazsa sınırlama yoktur.

`*.carrier` tür alan adları, özellikle karbon türü C ile fiziksel ilerleme alanı
C'nin çakışmasını önler. Bu yardımcı alanlar yazılmaz; tablo türleri `fgm_Y_*`
olarak yazılır. FGM thermo ve yanma kütüphaneleri gaz fazı solver'ıyla ortaktır.

## Korunum ve kaynaklar

Her türün damlacıktan gaza kütle aktarım hızı S_i [kg/(m³ s)] için:

```text
S_mass = sum(S_i)
S_Z    = sum(z_i S_i)
S_C    = sum(w_i S_i)
S_ha   = S_hs + sum(hf_i S_i)
```

`z_i = (beta_i-beta_oxidizer)/(beta_fuel-beta_oxidizer)` Bilger ağırlığıdır;
`w_i` tablonun fiziksel ilerleme değişkenindeki tür katsayısıdır. Saf yakıtın
ilerleme katsayısı sıfırsa S_C sıfır olur; kaynak kod bunu bütün yakıtlar için
varsaymaz. Oluşum entalpileri 298.15 K referansında aynı mekanizmadan alınır.
Taşınan ha oluşum entalpilerini içerir, kinetik enerjiyi içermez. Enerji
denkleminde ayrıca kimyasal Qdot eklenmez. Buharlaşmanın gizli ısısı yerel
faz değişim modeli tarafından ele alınır; ikinci kez elle eklenmez.

S_Z ve S_C **konservatif** denklemlerin sağ tarafına eklenir. Kütle aktarımı
basınç/süreklilik denkleminde de bulunduğundan ayrıca `-Z*S_mass` veya
`-C*S_mass` eklemek kütle seyreltmesini iki kez sayar. Momentum kaynağı yerel
`parcels.SU(U)` üzerinden aktarılır.

Varyans için ek kapanış: hücredeki birleşik buharın Z değeri
`Z_inj=S_Z/S_mass` alınır; konservatif varyans kaynağı
`S_mass*(Z_inj-Zmean)^2` olur. Bu, buharın hücre içinde tek bir Z değerinde
eklendiği varsayımıdır. Farklı damlacık bileşimleri arasındaki alt-ölçek varyansı
ayrıca modellenmez. S_mass=0 için kaynak sıfırdır; yoğuşma desteklenmez.
Türbülans üretimi/yıkımı mevcut FGM varyans modeliyle aynıdır.

`massSource`, `ZSource`, `CSource`, `formationSource`, `varianceSource`
alanları yazılır. Yerel bulut kaynaklarının SIMPLE gevşetmesi uygulandıktan sonra
projeksiyon yapılır. Enerji kaynağının yarı örtük katsayısı, mevcut ha değerinde
doğru mutlak enerji aktarımını verecek şekilde korunur.

## Hazırlama ve çalıştırma

Projenin `openfoam` klasöründe WSL/Linux:

```bash
source /usr/lib/openfoam/openfoam2106/etc/bashrc
bash Allwmake
source env.sh
simpleSprayFGMFOAM -case tutorials/methanolSpray
```

Mevcut bir PDF tablosunu hazırlamak için proje kökünde:

```powershell
.venv\Scripts\python.exe openfoam/tools/prepare_table.py output/my_pdf myCase/constant
.venv\Scripts\python.exe openfoam/tools/prepare_spray_thermo.py myCase/constant
```

İkinci komut `fgmCarrierThermo` ve eşleme raporu `fgmCarrierThermo.json` yazar.
Girdi `tableMetadata.json`, mekanizma ve `table.npz` birbiriyle tutarlı olmalıdır.
Sıvı özellikleri `thermophysicalProperties/liquids` içinde OpenFOAM modeli olarak
ayrıca seçilir. `sprayCloudProperties` bulutun ayar dosyasıdır.

Gerekli bulut seçenekleri:

```text
solution
{
    active true;
    coupled true;
    transient no;
    cellValueSourceCorrection off;
    calcFrequency 1;
    maxTrackTime 0.02;
    // sourceTerms, interpolationSchemes ve integrationSchemes için tutorial'a bakın.
}
```

PDF alan adları nedeniyle interpolasyon sözlüğünde `fgm_cp_J_kg_K` ve
`fgm_lambda_W_m_K` bulunmalıdır. Kararlı enjeksiyonda `massFlowRate` kullanılır;
SIMPLE iterasyon sayısı fiziksel akış zamanı değildir. `maxTrackTime` ise
damlacıkların her iterasyondaki fiziksel izleme süresidir.

## Sınırlar

- Tablo yakıtı ile enjekte edilen sıvı aynı element bileşimi doğrusu üzerinde
  olmalıdır. Exporter uyumlu buharları hesaplar; çalışma sırasında uyumsuz sıvı
  reddedilir. Örneğin metan–hava tablosuyla metanol spreyi çalıştırılmaz.
  Genel çok bileşenli, farklı hızlarda buharlaşan yakıtlar ek manifold
  koordinatları gerektirebilir.
- Kimyasal mekanizma ve OpenFOAM sıvı özellikleri ayrı veri kaynaklarıdır.
  `enthalpyDifference` kullanırken sıvı/gaz entalpi referansları fiziksel olarak
  uyumlu olmalıdır. Kaynak projeksiyonu testi sıvı korelasyonlarını doğrulamaz.
- İki bölgeli NASA7 desteklenir. Tür viskozitesi 300 ve 1000 K'deki Cantera
  değerlerine Sutherland uyumudur; tür iletkenliği OpenFOAM Eucken bağıntısıdır.
  Bu gaz filmi yaklaşımı, tablonun toplu taşınım özelliklerini değiştirmez.
- Yüzey filmi ve yoğuşma için ek bağlantılar gerekir; bunlar etkinleştirilemez.
- Gaz ve damlacıkların iki yönlü P1 radyasyonu desteklenir. Ayarlar, korunum
  düzeltmesi ve doğrulamalar: [PARCEL_RADIATION.md](../../PARCEL_RADIATION.md).
- Standart, transonik olmayan SIMPLE; sabit ağ. Tablo basınç sınırı mevcut
  FGMThermo'daki varsayılan ±%5 sınırıdır. C kaynağı açıktır; güçlü reaksiyonda
  gevşetme ve yakınsama değerlendirmesi gerekir.
- [Metanol örneği](../../tutorials/methanolSpray/README.md) bir entegrasyon
  testidir; deneysel doğrulanmış bir sprey alevi değildir.

## Doğrulama

Sonuçlar [sprey doğrulama kaydındadır](../../SPRAY_VALIDATION.md).
`openfoam` klasöründe ortam ve derleme tamamlandıktan sonra:

```bash
fgmSpraySourceTest -case tutorials/methanolSpray
```

Kaynak yardımcısı yalnız bu testin CH3OH ve CO2 türleriyle kontrollü aktarım
oluşturur; solver çözüm alanlarını yeniden yazmaz. Her iki enerji kaynak
seçeneği (`h explicit` ve `h semiImplicit`) için kullanılabilir. Ürettiği
`carrier_checks.txt` tür özelliklerinin bağımsız Cantera kontrolüne girdidir.

Proje kökünde, case çalıştırıldıktan sonra:

```powershell
.venv\Scripts\python.exe openfoam/tests/check_spray.py openfoam/tutorials/methanolSpray openfoam/tests/spray_results.json
```

Bu kontrol 320 hücreli örneğe özeldir; keyfi case için genel doğrulayıcı değildir.

## Geçici çözücüyle ortak kullanım

Aynı kütüphane artık `sprayFGMFoam` tarafından da kullanılır. Bulut kurucusunun
son `transient` parametresi SIMPLE için false, PIMPLE için true olmalıdır;
`sprayCloudProperties/solution/transient` bununla eşleşmelidir. Geçici modda
cloud her fiziksel zaman adımında bir kez ilerler ve aktarım miktarları o
adımın deltaT değeriyle kaynak hızına dönüştürülür.
[Aachen örneği](../../tutorials/aachenBombFGM/README.md).

## OpenCFD v2412 transient injection

Build with the v2106 environment active using `bash Allwmake`, then source
`env.sh` in the same shell. The project builds local intermediate and spray
libraries under `platforms/$WM_OPTIONS`.

Transient injection uses the archived v2106 two-pass weighting law for all
injectors. Supply `massTotal` as a constant mass rate (kg/s). The first pass
samples diameters and sums their volumes across ranks. The second pass restores
those diameters and assigns a common multiplicity. The v2412 dictionary still
requires `parcelBasisType`.
For cone nozzles the radial velocity direction follows the projected
release position, falling back to the sampled azimuth on the nozzle axis.

## Single-component Law 2 mass transfer (v2412)

Build the project with `bash Allwmake` and source `env.sh`. In the
`subModels` block of `constant/sprayCloudProperties` select:

```foam
phaseChangeModel fgmLaw2Evaporation;
liquidEvaporationBoilCoeffs
{
    enthalpyTransfer enthalpyDifference;
    activeLiquids (C7H16);
}
```

This model uses the convection/diffusion mass-transfer equation in the
[Fluent Theory Guide, Law 2](https://ansyshelp.ansys.com/public/Views/Secured/corp/v252/en/flu_th/flu_th_sec_disp_law2.html).
It evaluates the Spalding mass number from equilibrium surface and local bulk
vapour mass fractions. Carrier density comes from the local gas cell and binary
diffusivity from the OpenFOAM liquid at cell pressure and film temperature.
The model requires a pure liquid and its matching carrier species. The usual
OpenFOAM parcel heat-transfer model, vaporization onset, enthalpy transfer,
boiling and critical-temperature treatment still apply. Selecting this option
does not reproduce Fluent's complete DPM heat-transfer or boiling laws.

## Wall film

Droplets on walls: see [WALL_FILM.md](WALL_FILM.md).

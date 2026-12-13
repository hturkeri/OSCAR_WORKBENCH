# reactingFGMFoam — OpenFOAM v2106

`reactingFoam` PIMPLE döngüsünden türetilmiş, sabit ağ ve düşük Mach akışı için
FGM çözücü. Solver `Zmean`, **normalize edilmemiş `C`**, `Zvar` ve **mutlak `ha`**
taşır. `g`, `c`, `eta` kütüphanede hesaplanır. `ha` oluşum entalpilerini içerir,
kinetik enerjiyi içermez. Enerji denkleminde ayrıca kimyasal Qdot yoktur.

## Bileşenler

Yeni sprey benchmarkı: [NIST metanol alevi](tutorials/NISTmethanolSpray/README.md).
Deney CSV'leri, metanol mekanizması, üç ağ seviyesi, native Windows case üretimi
ve profil karşılaştırmaları içerir. Kısa başlangıç testleri tamamlanmıştır;
yakınsamış deneysel doğrulama henüz yapılmamıştır.

- `src/fgmEnhancedWallTreatment`: standart ve realizable k–epsilon için iki katmanlı model, harmanlanmış hız ve
  ısıl duvar koşulları. [Model ve kullanım](src/fgmEnhancedWallTreatment/README.md),
  [ince/kaba ısıtılmış kanal tutorial'ı](tutorials/enhancedWallTreatment/README.md).
- `src/FGMTable`: schemaVersion=3 Favre PDF dictionary okuyucusu, dört boyutlu
  çok doğrusal interpolasyon, C ve entalpi normalizasyonu, T→h ters sorgusu.
- `src/FGMCombustion`: fiziksel C kaynağı; bütün tablo alanları için ortak sorgu.
  `omega_C_kg_m3_s` doğrudan konservatif C denklemine verilir. Yeniden rho ile çarpılmaz.
- `src/FGMThermo`: gerçek `psiThermo` alt sınıfı; turbulence/enerji arayüzlerini
  sağlar. T, Cp, Cv, viskozite, iletkenlik ve yoğunluk tabloya dayanır.
- `applications/reactingFGMFoam`: reactingFoam momentum/basınç yapısı; tür
  denklemleri yerine Zmean, Zvar, C ve ha denklemleri.

Bu kütüphaneler bu solver tarafından doğrudan oluşturulur. Stock reactingFoam'ın
`CombustionModel::New` seçicisine takılabilen bir finite-rate combustion eklentisi değildir.
OpenFOAM Foundation sürümleri için ayrıca API uyarlaması gerekir; hedef OpenCFD v2106'dir.

## Derleme (WSL/Linux)

```bash
source /usr/lib/openfoam/openfoam2106/etc/bashrc
cd openfoam  # depo kökünden
bash Allwmake
source env.sh
```

Çıktılar proje içindeki `platforms/$WM_OPTIONS/{lib,bin}` klasörlerine yazılır;
sistem OpenFOAM kurulumu değiştirilmez. Yeni terminalde OpenFOAM ortamından sonra
`source env.sh` çalıştırın.

## Sandia D

Hazırlanan case `tutorials/SandiaD` içindedir. Saf CH4–hava tablo koordinatı kullanılır:

| Giriş | U [m/s] | Hedef T [K] | Saf CH4 bazında Z |
|---|---:|---:|---:|
| %25 CH4 + %75 kuru hava | 49.6 | 294 | 0.15637226482558783 |
| Pilot yanmış gazı | 11.4 | 1880 | 0.042726023454730824 |
| Kuru hava coflow | 0.9 | 291 | 0 |

İki özel Z değeri PDF eksenine **tam düğüm** olarak eklenir. Sandia deneyindeki
yakıt akımına göre tanımlı mixture fraction ile tablonun Z'si aynı değildir.
Kuru iki-akım varsayımında deneysel koordinat yaklaşık `Z / Zjet` ile elde edilir;
deneydeki coflow nemi ve pilot element dengesi bu eşlemede ayrıca dikkate alınmalıdır.

Kaynak: [Barlow & Frank, Sandia Piloted Flames Release 2.1, 2007](https://tnfworkshop.org/wp-content/uploads/2019/02/SandiaPilotDoc21.pdf).
Boyutlar, toplu giriş hızları ve pilot bileşimi bu dokümana dayanır.

Tutorial 5° eksenel simetrik wedge, 0.72 m uzunluk, 0.108 m dış yarıçap ve iki
nozul dudağını içerir. k-epsilon RANS; giriş hızı uniformdur. Türbülans için %5
şiddet ve 1 mm uzunluk ölçeği **tutorial varsayımıdır**, ölçülmüş profil değildir.
Coflow kuru hava, duvarlar adyabatiktir; radyasyon ve sprey kapalıdır.

Pilotun belgelenmiş tür bileşimi normalize edilerek fiziksel C ve Cantera ha
hesaplanır. T bağımsız olarak dayatılmaz: tabloda aynı C/ha'nın verdiği sıcaklık
`inlet_report.json` içinde raporlanır. Kaba tabloda 1880 K hedefi için yaklaşık
1874 K elde edildi. Bu fark gizlenmez veya ha değiştirilerek sıfırlanmaz.

### Tabloyu yeniden hazırlama

Proje kökünde Python/Cantera ortamıyla (Windows örneği):

```powershell
.\.venv\Scripts\python.exe openfoam/tools/prepare_sandia.py --generate-config openfoam/tutorials/SandiaD/config.smoke.json --manifold output/sandiaD_pureCH4_manifold --pdf output/sandiaD_pureCH4_pdf --case openfoam/tutorials/SandiaD --mean-count 11 --nx 60 --overwrite
```

Mevcut manifold kullanılacaksa `--generate-config` seçeneğini kaldırın. Soğuk
girişler için tablonun en az 291 K'ye ulaşması gerekir. Buradaki saf CH4 ve hava
referans girişleri 300 K, minimum sıcaklık 291 K'dir; gerçek soğuk giriş ha'sı eta ile bulunur.
Basınç 0.993 atm'dir. `config.production.json` daha sık Z/c/eta ağı sağlar;
adı tek başına doğrulanmış üretim çözümü anlamına gelmez. Tablo ve CFD ağ bağımsızlığı gerekir.

`prepare_sandia.py` PDF'yi yeniden üretir, thermo yardımcı alanlarını ekler ve
case'in **0 alanlarını/ayarlarını yeniden yazar**. Devam eden bir case üzerinde kullanmayın.

```bash
cd tutorials/SandiaD
bash Allrun
```

Varsayılan bitiş zamanı 0.2 s'dir; istatistiksel yakınsama garantisi değildir.
İlk deneme için `system/controlDict` içindeki endTime azaltılabilir. Mevcut çalışma
sonuçlarıyla devam etmek için startFrom/latestTime kullanın ve yalnız solver'ı çalıştırın.

## Model ve tablo sözleşmesi

- `g=Zvar/[Zmean(1-Zmean)]`; uçlarda g=0.
- `c=(C-Cu)/(Cb-Cu)`; Cu/Cb PDF ortalaması alınmış alanlardır, c/eta boyunca
  sabitlikleri yüklemede kontrol edilir. Dejenere aralıkta c=0.
- `eta` ortalanmış hmin/had/hmax'tan parçalı doğrusal ters dönüşümle bulunur.
- Tablo dışı sorgu sınırlandırılır. Zmean, C ve ha sessizce değiştirilmez;
  `FGM_hResidual`, `FGM_CResidual` ve bounded-query sayısı yazılır. Büyük/sürekli
  sınır aşımı model veya çözünürlük sorunudur; tablo genişletilmeli veya zaman adımı azaltılmalıdır.
- Ters sıcaklık sorgusu aralık dışındaysa hata verir. Sabit T sınırında ha
  `calculated` olmalı; normal durumda ha prescribed, T `calculated` kullanılır.
- Le=1 moleküler skaler katsayısı lambda/Cp; türbülans katsayısı mut/Sct.
  Varyans üretimi `2 mut/Sct |grad Z|²`, yıkımı `Cvar rho epsilon/k Zvar`.
- C kaynağı açık değerlendirilir; akış Courant sınırı kimyasal kararlılığı tek
  başına garanti etmez. Gerekirse maxDeltaT düşürülmelidir.
- `prepare_table.py`, ortalama Y'den doğrusal R ve oluşum entalpisi; Cv=Cp-R
  alanlarını ekler. Kimya ortalama T'de yeniden hesaplanmaz.
- PDF yoğunluğu korunur. Basınç düzeltmesi `psi=rho_table/p_ref`, `rho=psi*p`;
  bu **dar basınç aralığında ideal-gaz yaklaşımıdır**. Varsayılan ±%5 dışına çıkılırsa
  solver durur. Tablo kimyası basınca göre ölçeklenmez. Transonik mod desteklenmez.
- Soğuk/sıcak entalpi seviyeleri sabit-bileşimli termodinamik uzatmadır; tam
  nonadiabatic flamelet kimyası değildir. Isı akısı için Le=1 entalpi difüzyonu kullanılır.

Tür alanları `fgm_Y_*`, kaynak `fgm_omega_C_kg_m3_s` olarak yazılır.

### Ertelenmiş tür sütunları (`deferSpecies`)

Her `correct()` çağrısında yalnızca denklemlerin, termonun ve tanılamanın okuduğu
tablo sütunları (T, rho, cp, cv, R, mu, lambda, omega_C, h sınırları, C_u/C_b, hc…;
GRI-3.0 tablosunda 70 sütunun 17'si) enterpole edilir. `Y_*` tür sütunları her
noktanın son girdileriyle (Z, Zvar, C, ha bit deseni) yalnızca yazma anında ya da
`property()` ile okunduğunda hesaplanır. Değerler eski yolla bit-bit aynıdır:
aynı stencil, sütun başına aynı köşe toplama sırası.

- Sprey çözücülerinde taşıyıcı türleri (`fgmCarrierThermo` → `tableFields`) damlacık
  buharlaşması her iterasyonda okuduğu için ertelenmez (`FGMSprayThermo` bunları
  `require()` ile bildirir). Arayüzün yazdığı tam mekanizma taşıyıcısında bu, sprey
  çözücülerinde bütün türlerin her iterasyon hesaplanması demektir.
- `controlDict` → `functions` içinde `fgm_Y` geçiyorsa (probes, fieldAverage…) bütün
  türler her iterasyon hesaplanır; fonksiyon nesneleri alanı doğrudan kayıttan okur.
- Eski davranış: `constant/fgmProperties` içinde `deferSpecies false;`.
- Stencil yalnızca sıfır olmayan ağırlıklı köşeleri tutar (c=0/eta=0 sınır sorgularında 16
  köşenin 12'si, g=0'da yarısı sıfırdır); ağırlıklar eksen başına çarpanlardan aynı çarpım
  sırasıyla kurulur. `enthalpyAtTemperature` T(eta) düğümlerini tek (Z,g,c) stencil'den okur.
  İkisi de bit-bit aynıdır.
- Ölçüm ve bit-bit denetim: `tests/deferredColumns/OKU_BENI.md`.
Tablo tüm işlemcilerde bir kez okunur. Her işlemciye ait hücre ve yüz sorguları yereldir.

## Kontroller

`tests/check_lookup.py` 174 fiziksel Z/variance/C/ha sorgusu üretir; `fgmQueryTable`
çıktılarını bağımsız SciPy interpolasyonuyla karşılaştırır. Saf uçlar, sıfır/tam
varyans, negatif/pozitif eta ve sınır dışı durumlar kapsanır.

```bash
python3 tests/check_lookup.py tutorials/SandiaD/constant/table.npz tests/lookup
fgmQueryTable tutorials/SandiaD/constant/fgmTable tests/lookup/queries.txt tests/lookup/actual.txt
python3 tests/check_lookup.py tutorials/SandiaD/constant/table.npz tests/lookup --check
```

Derleme, tablo testleri ve kısa CFD çalıştırması, deneysel Sandia D doğrulaması
değildir. Fiziksel doğrulama için yeterli süre, daha sık tablo/CFD ağı, giriş
profilleri, radyasyon duyarlılığı ve deneysel ortalamalarla karşılaştırma gerekir.

## Lisans

GPL-3.0-or-later; `COPYING` dosyasına bakın. `UEqn.H`, `pEqn.H` ve ana döngü
OpenFOAM OpenCFD v2412 reactingFoam kaynaklarından türetilmiştir; özgün reactingFoam
telif sahibi OpenFOAM Foundation (2011–2017). Kaynak kurulum yolu:
`applications/solvers/combustion/reactingFoam`.

## SIMPLE sprey FGM çözücüsü

`simpleSprayFGMFOAM` ve `libfgmLagrangian.so` eklendi.
Kurulum, kaynak denklemleri ve kapsam için [fgmLagrangian açıklamasına](src/fgmLagrangian/README.md),
çalıştırılabilir örnek için [metanol spreyi tutorial’ına](tutorials/methanolSpray/README.md) bakın.

## Geçici sprey FGM çözücüsü

`sprayFGMFoam`, sprayFoam tabanlı sabit ağlı PIMPLE seçeneğidir.
[Aachen bomb FGM case ve kullanım açıklaması](tutorials/aachenBombFGM/README.md),
[doğrulama kaydı](AACHEN_VALIDATION.md).


## Çok bölgeli CHT + FGM

`chtMultiRegionSimpleSprayFGMFoam` ve `chtMultiRegionReactingFGMFoam`, `src/fgmThermalCoupling` kütüphanesiyle eklendi. [Kullanım ve caseler](CHT_README.md), [benchmark ve doğrulama sonuçları](CHT_VALIDATION.md).


CHT radyasyon desteği ve benchmarklar: [CHT_RADIATION.md](CHT_RADIATION.md).

İki yönlü doğrudan damlacık radyasyonu, enerji korunumu ve testler: [PARCEL_RADIATION.md](PARCEL_RADIATION.md).

# Çok bölgeli FGM çözücüleri — OpenCFD v2412

İki yeni uygulama:

- `chtMultiRegionSimpleSprayFGMFoam`: kararlı SIMPLE gaz akışı, FGM, Lagrangian spray ve katı iletimi.
- `chtMultiRegionReactingFGMFoam`: geçici PIMPLE gaz akışı, FGM ve katı iletimi; damlacık bulutu içermez.

Ortak bölge yönetimi `applications/chtFGM` içindedir. Mevcut tek bölgeli
çözücüler korunmuştur. Her gaz bölgesinin kendi `Zmean`, `Zvar`, fiziksel `C`,
mutlak `ha`, FGM tablosu, thermo ve türbülans nesneleri vardır. Basınç,
OpenFOAM v2106 `chtMultiRegionFoam` / `chtMultiRegionSimpleFoam` ile aynı şekilde
`p_rgh` üzerinden çözülür (`phig`, `gh`/`ghf`, isteğe bağlı `constant/<gaz>/hRef`);
`p = p_rgh + rho*gh`. Her gaz bölgesinde `0/<gaz>/p_rgh` gerekir. Eski caseler
`tools/migrate_cht_p_rgh.py CASE` ile taşınır.
Kimyasal kaynak fiziksel C denklemindedir; mutlak entalpi denklemine ayrıca
kimyasal Qdot eklenmez. Spray kaynakları mevcut `fgmLagrangian` üzerinden gelir.

`constant/regionProperties` gaz ve katı adlarını belirler. Katılarda OpenFOAM
`solidThermo` entalpi denklemi çözülür. Geçici sürümde katı yoğunluğunun eski
zaman seviyesi saklanır; isteğe bağlı `betavSolid` desteklenir. Basınç-yoğunluk
adımları, kapalı hacim kütle düzeltmesi (`pRefCell`/`pRefValue`), `rhoMin`/`rhoMax`,
`pressureControl` (geçici) ve rho/p_rgh relaksasyonu orijinal solverlarla aynı
sıradadır. FGM tablosu psiThermo olduğundan `correctRho` etkisizdir; rho = psi*p.

## Derleme ve çalıştırma

WSL/Linux terminalinde:

```bash
source /usr/lib/openfoam/openfoam2412/etc/bashrc
cd /mnt/c/Users/hasret/Downloads/fgm/openfoam
bash Allwmake
source env.sh
cd tutorials/chtBenchmarks/steady_fgm
bash Allrun
```

`Allwmake`, `src/fgmThermalCoupling` kütüphanesini ve iki yeni uygulamayı derler.
Diğer hazır caselerde de kendi klasöründen `bash Allrun` kullanılır.
Çalıştırmadan önce OpenFOAM ortamı yüklenmiş olmalıdır.

## Termal arayüz

`system/controlDict`:

```foam
libs ("libfgmThermalCoupling.so");
```

`system/fvSolution` (üst düzey, chtMultiRegionFoam ile aynı):

```foam
PIMPLE { nOuterCorrectors 12; energyCoupling { iterations 0; } }   // geçici
SIMPLE { energyCoupling { iterations 2; } }                        // kararlı
```

`nCouplingCorrectors` artık kullanılmaz; controlDict'te bulunursa uyarı verilir.

Gaz ve katı arayüzleri karşılıklı `mappedWall` olmalıdır; `sampleRegion`,
`samplePatch` ve `sampleMode nearestPatchFace` tanımlanır.
Her iki bölgenin `T` arayüzünde:

```foam
interface
{
    type compressible::fgmCoupledTemperature;
    Tnbr T;
    kappaMethod fluidThermo; // Katı tarafında solidThermo
    value uniform 350;
}
```

Gazın `ha` arayüzünde:

```foam
interface
{
    type fgmCoupledEnthalpy;
    refValue uniform 350000;
    refGradient uniform 0;
    valueFraction uniform 0.5;
    value uniform 350000;
}
```

Başlangıç değerlerini kendi tablonuzdan alın; örnekteki 350000 J/kg yalnızca
sentetik benchmark içindir. Gazın duvarındaki Zmean/Zvar/C için geçirimsiz
`zeroGradient` kullanılır. Sabit giriş entalpisi veriliyorsa T `calculated`
olmalıdır. Sabit T ve bağımsız sabit ha aynı patch üzerinde kullanılmaz.

`FGMThermo::correct()` artık mixed sıcaklık koşulunu tablo değeriyle ezmez.
Sıcaklık koşulu mapped Robin eşleşmesini, entalpi koşulu tam `ha(Twall)`
dönüşümünü uygular. Değişken Cp için yalnız `kappa*grad(T)` kullanılması,
gaz denklemindeki `(kappa/Cp)*grad(ha)` ile aynı ayrık akıyı vermeyebilir.
Bu nedenle gaz tarafının arayüz iletkenliği tablodaki h(T) sekant eğimiyle
düzeltilir. Bu, hacimsel tablo kappa/Cp alanlarını değiştirmeden arayüzü
çözülen enerji operatörüyle eşleştirir. 1e-4 K'dan küçük farklarda tablonun
ters dönüşüm toleransı nedeniyle yerel Cp limiti kullanılır.

Bölge eşleşmesi ardışık iterasyonludur; monolitik matris birleştirmesi değildir.
Geçici sürümde `PIMPLE nOuterCorrectors`, kararlı sürümde `energyCoupling`
iterasyonları arttırılarak arayüz akısı yakınsatılır. Spray bulutu bir
global SIMPLE iterasyonunda yalnız bir kez ilerletilir; energyCoupling döngüleri
damlacık kütlesini tekrar enjekte etmez. `active false` sıfır spray kaynaklı
benchmark sınır durumudur. Geçici sürüm `adjustTimeStep`, `maxCo`, `maxDi` ve
`maxDeltaT` kontrollerini destekler; doğrulama caseleri sabit zaman adımı kullanır.

## Caseler

| Klasör | Amaç |
|---|---|
| `tutorials/chtBenchmarks/steady_fgm` | Yeni kararlı spray FGM çözücüsü, bulut kapalı |
| `tutorials/chtBenchmarks/steady_reference` | Aynı problem, `chtMultiRegionSimpleFoam` |
| `tutorials/chtBenchmarks/transient_fgm` | Yeni geçici FGM çözücüsü, reaksiyon kaynağı sıfır |
| `tutorials/chtBenchmarks/transient_reference` | Aynı problem, `chtMultiRegionFoam` |
| `tutorials/chtBenchmarksFine/*` | Bölge başına 16 hücre ve geçicide yarım zaman adımı |
| `tutorials/chtValidation/methanolSprayWall` | Gerçek metanol FGM tablosu, aktif buharlaşma ve soğuk katı |
| `tutorials/chtValidation/reactingGasWall` | Gerçek heptan FGM tablosu, pozitif kimyasal C kaynağı ve soğuk katı |

Benchmarkta her katman 0.01 m, kesit 0.002×0.002 m²; gaz kappa=0.1,
katı kappa=1 W/(m K), her iki Cp=1000 J/(kg K), katı rho=1000 kg/m³.
Gaz ideal gaz, mu=1e-5 Pa s, molWeight=28.0134 kg/kmol; basınç 101325 Pa,
yerçekimi sıfır, akış laminer. Sol dış sınır 400 K, sağ dış sınır 300 K,
başlangıç 350 K'dir. Sentetik FGM tablosu bu özellikleri taklit eder;
gerçek bir yanma manifoldu olarak kullanılmamalıdır. Sıcaklık ekseni 250–450 K,
yoğunluk tablodan interpolasyonla alınır. Referansta yoğunluk ideal gaz
bağıntısından doğrudan hesaplandığından küçük farklar beklenir.

Kaba ağ bölge başına 8 hücredir. Kararlı koşular 500 iterasyon;
geçici koşular 0.02 s, dt=0.001 s (ince ağda 0.0005 s).
Referans SIMPLE `energyCoupling { iterations 2; }` ile iki ek enerji çözümü
yapar; FGM'de üç CHT geçişi vardır. Geçicide 12 eşleşme iterasyonu kullanılır.
Bu sayılar tek başına yakınsama garantisi değildir; testler ayrıca sıcaklık ve
arayüz akısını denetler. Bunlar sayısal doğrulama benchmarklarıdır;
deneysel spray/alev validasyonu veya hız karşılaştırması değildir.

## Yeniden üretme ve kontrol

Proje kökünde Windows Python ortamıyla, henüz mesh üretilmemiş hedeflerde:

```powershell
.venv\Scripts\python.exe openfoam/tools/make_cht_benchmarks.py
.venv\Scripts\python.exe openfoam/tools/make_cht_benchmarks.py --output openfoam/tutorials/chtBenchmarksFine --cells 16 --time-step 0.0005
.venv\Scripts\python.exe openfoam/tools/make_cht_validation.py
```

Gerçek tablo case üreticisi, mevcut `methanolSpray` ve `aachenBombFGM`
case'lerinin hazırlanmış `constant/fgmTable`, `table.npz`, `fgmCarrierThermo`
dosyalarını kullanır. Caseler çalıştırıldıktan sonra proje kökünde:

```powershell
.venv\Scripts\python.exe openfoam/tests/check_cht.py
.venv\Scripts\python.exe openfoam/tests/check_cht.py --base openfoam/tutorials/chtBenchmarksFine --output openfoam/tests/cht_fine_results.json
.venv\Scripts\python.exe openfoam/tests/check_cht_validation.py
```

`tools/prepare_cht_execution_tests.py` kaba seri benchmarktan MPI ve yeniden
başlatma caselerini üretir. Her birinin Allrun dosyası çalıştırıldıktan sonra
`tests/check_cht_parallel_restart.py` karşılaştırmayı yapar. Üreticiler mevcut
çalıştırılmış caselerin üstüne sessizce yazmaz.

## Destek sınırları

Sabit ağ, standart non-transonic/non-consistent SIMPLE/PIMPLE ve izotropik
katılar desteklenir. FGM tablosu tek basınçlıdır; mevcut varsayılan ±%5 basınç
sınırı devam eder. Yüzey filmi, anizotropik katı iletimi ve monolitik
CHT bu sürümün kapsamı dışındadır. Doğrulanan katı sabit Cp/rho/kappa kullanır;
buoyancy ve uyarlamalı zaman adımı için ayrıca fiziksel problem testi gerekir.
Temas direnci ve eşleşmeyen yüzey ağları burada doğrulanmamıştır.


## Radyasyon

Gaz ve katı bölgelerinde radyasyon modeli seçilebilir. P1 doğrulaması, ayarlar ve sonuçlar: [CHT_RADIATION.md](CHT_RADIATION.md). Gaz–katı sınır koşulu `qr` ve `qrNbr` alanlarıyla ışınım akısını enerji dengesine ekler. CHT çözücülerinde normalize varyans çıktısı, radyasyonun `G` alanıyla Windows üzerinde çakışmaması için `Zseg` olarak yazılır.

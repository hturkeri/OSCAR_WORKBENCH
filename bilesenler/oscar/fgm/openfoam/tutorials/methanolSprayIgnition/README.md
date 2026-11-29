# Süreli FGM ateşleme — simpleSprayFGMFOAM

Steady FV + transient spray üzerinde, seçili hücrelerin bileşimini ve mutlak
entalpisini sınırlı bir süre boyunca tabloyla tutarlı durumda tutar. Bu bir
ateşleme çekirdeği zorlama örneğidir; fiziksel ateşleme gecikmesi veya kararlı
alev doğrulaması değildir. Gaz denklemlerinde zaman depolama terimi yoktur.

## Hazırlama ve çalıştırma

Önce [methanolSpray](../methanolSpray/README.md) yönergeleriyle tablosu dahil
temel case'i hazırlayın. Ateşleme için yanmış dalı çözülmüş bir tablo gerekir;
35 saniyelik smoke sınırı makinenizde yetersizse bu klasördeki
`config.json` dosyasını kullanın (alev çözümü başına 300 saniye).
Yalnız saf yakıt/hava uçlarından doldurulmuş, yanmış dalı olmayan tablo
ateşleme doğrulaması için uygun değildir.

Temel tutorial'ı değiştirmeden ayrı tablo/case hazırlamak için proje kökünde,
Cantera/NumPy yüklü Python ile:

```bash
python fgm.py --config openfoam/tutorials/methanolSprayIgnition/config.json --output output/ignition-manifold
python pdf_table.py output/ignition-manifold --output output/ignition-pdf --mean-count 11 --segregations 0,0.01,0.1,0.5,1
python openfoam/tools/prepare_table.py output/ignition-pdf output/ignition-source/constant
python openfoam/tools/make_spray_case.py output/ignition-source
```

OpenCFD v2412 ortamında `openfoam` dizininden:

```bash
bash Allwmake
source env.sh
python3 tutorials/methanolSprayIgnition/prepare.py \
    --source ../output/ignition-source \
    --region sphere --output ../output/ignition-sphere
bash ../output/ignition-sphere/Allrun
```

`prepare.py` yalnız yeni bir çıktı klasörü kabul eder. Kaynak case'i değiştirmez.
Başka hazırlanmış metanol case'i için `--source /path/to/case` kullanın.
`--source` verilmezse `tutorials/methanolSpray` kullanılır.
Üretilen koşu altı adımlıdır: `deltaT=1e-5`, `endTime=6e-5`.
`[2e-5,4e-5)` aralığında zorlama aktiftir. Son üç yazılan
adımda (`4e-5`, `5e-5`, `6e-5`) zorlama kapalıdır.
Bu süreler yalnız yazılım kontrolü içindir; fiziksel uygulamaya göre değiştirin.
Bu kısa koşuda gerçek parseller oluşması için örnek metanol debisi `1e-6 kg/s`
seçilir (`massTotal=1e-6 kg`, `duration=1 s`, `parcelsPerInjector=100000`).
Temel buharlaşma örneğinin `1e-7 kg/s` debisi ve aynı parsel sayısıyla parsel
başına kütle tek 20 µm damlacığın altına düşebilir; OpenFOAM enjeksiyonu atlayabilir.

Tüm bölge seçenekleri için tam sözlük örnekleri:

| `--region` | Dosya | Seçim |
|---|---|---|
| `box` | [regions/box](regions/box) | `min`, `max` arasında hücre merkezleri |
| `sphere` | [regions/sphere](regions/sphere) | `centre`, `radius` |
| `cylinder` | [regions/cylinder](regions/cylinder) | `point1`, `point2`, `radius`; kapaklar dahil |
| `cellZone` | [regions/cellZone](regions/cellZone) | `name ignitionZone` |

`cellZone` örneğinin bölgesi [topoSetDict](topoSetDict) ile üretilir.
`Allrun` tüm örneklerde `blockMesh` ardından `topoSet` çalıştırır. Paralelde
zone'u `decomposePar` öncesinde oluşturun. Seçim sabit ağ için başlangıçta yapılır.
Bölge hiçbir hücre merkezi içermiyorsa hata verilir; bazı MPI rank'larının boş
seçime sahip olması desteklenir. Patch sınır koşulları değiştirilmez.

## Ayarlar ve anlamları

Solver `constant/fgmIgnitionProperties` dosyasını başlangıçta okur. Dosya yoksa
veya `enabled false` ise eski çözüm davranışı korunur. Bu dosya çalışma sırasında
yeniden okunmaz; değişiklikler restart ile uygulanır.

- `startTime`, `duration`: saniye, solver zamanına göre `[startTime,startTime+duration)`.
  Aktiflik her SIMPLE adımının mevcut zamanında değerlendirilir. Başlangıç/bitişi
  sabit `deltaT` katları seçin; adımlar arasına tamamen düşen kısa pencere uygulanmaz.
- `mixtureFraction`: `Zmean` alt sınırı, `[0,1]`. Yalnız düşük değerler yükseltilir.
- `variance`: hedef `Zvar`, `[0,Zmean*(1-Zmean)]`. Homojen çekirdek için `0`.
- `normalizedProgress`: `[0,1]`; fiziksel `C` değildir. Tablo üzerinden
  `C=Cu+c*(Cb-Cu)` her hücrenin güncel `Zmean` ve uygulanan `Zvar`
  değerleriyle yeniden hesaplanır. Dejenere `Cu/Cb` kabul edilmez.
- `energy { mode adiabatic; }`: hedef `ha`, `eta=0` tablo durumundan alınır.
  Bu, mevcut yerel entalpiyi koruma seçeneği değildir.
- Alternatif: `energy { mode temperature; value 1800; }`. Sıcaklık hedef
  karışım/progress için tablonun erişilebilir sıcaklık aralığında olmalıdır;
  dışındaysa solver açıklayıcı hata verir.

`normalizedProgress 1` yanmış uç durumdur; mevcut FGM kimyasal kaynağı bu uçta
sıfırdır. Zorlama sıcak yanmış çekirdeği korur, çevrede ara progress durumları
oluşabilir. Alevin zorlamadan sonra sürmesi garanti edilmez.

Süreli ateşleme transient spray gerektirir. Hazırlayıcı `transient yes` ve
`allowSteadyCarrierTransient true` ayarlarını, birim bulut kaynak katsayılarını
ve transient enjeksiyon girdilerini kurar. Yerel uyumlu
`liblagrangianIntermediate` gereklidir; [hibrit mod](../../HYBRID_SPRAY.md).
`fvSchemes` steadyState olarak kalır. `SIMPLE/residualControl` doluysa solver
erken durdurmayı önlemek için hata verir; bu ayarı kaldırın ve `endTime` kullanın.
`endTime` değerini ateşleme bitişinden ileri seçerek serbest gelişimi inceleyin.

Aktif adımda önce Zmean alt sınırı, ardından Zvar/C/ha uygulanır, thermo ve
taşıyıcı türleri yenilenir, yoğunluk senkronize edilir, ardından spray ilerler.
Zmean denklemi sabitlenmez; çözümden sonra alt sınır tekrar uygulanır.
Zvar/C/ha denklemlerine `setValues` kısıtı uygulanır; C hedefi hücreye özeldir.
`fvOptions.correct` sonrasında ilgili hedefler tekrar uygulanır.
Sabit ha hedefi başlangıçtaki mixtureFraction üzerinden hesaplanmaya devam eder;
daha zengin hücrelerde aynı sıcaklık veya adyabatik durum garanti edilmez.
Zvar alanına ek kırpma uygulanmaz; C hesabındaki tablo koordinatı, FGMTable
ile aynı fiziksel varyans sınırını kullanır. Tablo dışı veya dejenere yerel
progress aralığında sessizce farklı cNorm uygulamak yerine hata verilir.
Basınç ve hız kendi denklemleriyle çözülür; kütle akısı basınç düzeltmesinden
gelir. Aynı hücre/alan üzerinde başka sabitleme seçenekleri kullanmayın.
Zorlama bitince alanlar sıfırlanmaz; yalnız kısıt kaldırılır.

Restart süresi pencere içindeyse kalan aralık uygulanır; pencere sonrasındaysa
yeniden ateşleme olmaz. Yazılan `ignitionMask` aktif seçili hücrelerde 1,
diğer hücrelerde ve aktif pencere dışında 0'dır. Log hücre sayısı, hacim,
hedef durum, ON/OFF geçişleri ve seçili hücrelerin tablo residual'larını verir.
Bu işlem harici bileşim/enerji zorlamasıdır; kaynakların korunum bütçesini
hesaplayan fiziksel bir ateşleyici modeli değildir.

## Kontrol

```bash
python3 tests/ignition/verify.py ../output/ignition-sphere
```

Kontrol 320 hücreli bu tutorial'a özeldir; aktif adımlarda hedef alanları,
öncesi/sonrasında maskeyi ve serbest bırakılan progress alanını doğrular.
Tam test matrisi ve sonuçlar `tests/ignition/README.md` içinde açıklanır.

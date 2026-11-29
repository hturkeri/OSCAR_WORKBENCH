# v2106 paralel enjeksiyon düzeltmesi

steadyCarrierTransient20 vakası dt=1e-5 s ile adım başına 20 parsel enjekte eder.
Windows üzerinde 1, 2 ve 4 MPI işlemiyle 10 adım tamamlandı, toplam 200 parsel
ve 1e-11 kg enjekte edilen kütle doğrulandı.

InjectionModel örnekleme aşamasında hazırlanan parseli yeniden kullanır.
setProperties artık aynı parsel için iki kez çağrılmaz. ConeInjection,
yerel nInjected sayaçlarını toplam olarak hesaplar. Böylece tüm işlemler
aynı yeni parsel sayısını hesaplayıp aynı toplu iletişim çağrılarına girer.
Kayan nokta yuvarlaması tam sayı adım sınırlarında fazladan parsel üretmez.
Uniform parsel ağırlığı, fiziksel adımın entegre hacim oranıyla hesaplanır.

Hibrit kaynak ayarlarında rhok explicit 1 girdisi de bulunmalıdır.
Regresyon kontrolü openfoam/tests/check_hybrid_injection.py içindedir.

Aşağıdaki v2412 bölümü önceki geliştirme kayıtlarıdır.

# Steady gaz ve transient spray (OpenCFD v2106)

`simpleSprayFGMFOAM` içinde süreli bölgesel ateşleme desteği:
[methanolSprayIgnition tutorial](tutorials/methanolSprayIgnition/README.md).
Box, sphere, cylinder ve cellZone örnekleri; fiziksel C dönüşümü ve entalpi
ayarları bu tutorial içinde bulunur.

`simpleSprayFGMFOAM` ve steady CHT spray çözücüsünde parçacıkları fiziksel
zamanda ilerletmek için `constant/sprayCloudProperties` içindeki `solution`:

```foam
active true;
coupled true;
transient yes;
allowSteadyCarrierTransient true;
cellValueSourceCorrection off;
maxCo 0.3;
sourceTerms
{
    resetOnStartup true;
    schemes
    {
        rho explicit 1;
        U semiImplicit 1;
        Yi explicit 1;
        h semiImplicit 1;
        radiation explicit 1;
    }
}
```

Mevcut interpolationSchemes, integrationSchemes ve fizik modellerini koruyun.
`system/controlDict` içinde `deltaT 1e-5; adjustTimeStep no;` kullanılabilir.
`fvSchemes/ddtSchemes/default steadyState` olarak kalır. Transient takipte
`maxTrackTime` yerine fiziksel `deltaT` kullanılır. Enjeksiyon modeli transient
girdilerle tanımlanmalıdır: örneğin coneInjection için `massTotal`, SOI,
duration ve yeterli `parcelsPerInjector`. Yerel InjectionModel, massTotal değerini kg/s olarak alır ve fiziksel zaman adımıyla çarpar.
Eski steady massFlowRate girdisini tek başına bırakmak yeterli değildir.

Her SIMPLE adımı bir spray zaman adımıdır. Parçacık konumu, hızı, sıcaklığı,
kütlesi ve yaşı sonraki adıma taşınır. Kaynaklar OpenFOAM tarafından
Delta_m/(V*deltaT), momentum ve enerji için karşılıkları şeklinde hesaplanır;
FGM projeksiyonunda ikinci kez deltaT'ye bölünmez. Transient kaynak katsayıları
aktarımı ölçeklediğinden hibrit modda 1 olmalıdır. Gaz denklemlerinin
fvSolution gevşetmesi bundan bağımsızdır.

Gaz denklemleri zamana bağlı depolama içermez. Bu, steady taşıyıcıyla transient
parçacık modelidir; tam transient gaz-spray çözümü değildir. Her parçacık adımı
öncesinde gazın ayrıca yakınsatılması uygulanmaz. SIMPLE residualControl erken
durdurması spray'in istenen bitiş zamanına ulaşmasını engelleyebilir; süreye
göre çalışma için residualControl kullanmayın. LTS desteklenmez.

## Derleme

OpenFOAM ortamını yükleyin, `bash openfoam/Allwmake` çalıştırın ve
`source openfoam/env.sh` ile yerel kütüphaneleri öne alın.
Allwmake, kurulu OpenFOAM kaynaklarından yerel bir liblagrangianIntermediate
derler. Yalnız cloudSolution steady kontrolüne açık izin eklenir; sistem
OpenFOAM kurulumu değiştirilmez. İzin yoksa eski davranış korunur.
Sadece libfgmLagrangian dosyasını taşımak yeterli değildir: uyumlu
liblagrangianIntermediate da aynı kütüphane arama yolunda olmalıdır.

## Test

`tests/spraySources/prepare_hybrid.py` ile mevcut methanol case'inden ayrı
test klasörü oluşturulur. `fgmSpraySourceTest -case <klasör> -transientTracking`
steady mesh üzerinde aynı parçacığın dört adım boyunca yaşını ve kütle kaynak
integralini doğrular. Normal fgmSpraySourceTest ayrıca Z, C, mutlak entalpi ve
konservatif seyrelme denetimlerini yapar. Bu kısa test fiziksel benchmark
yakınsaması yerine geçmez.

### Bu değişiklikte çalıştırılan kontroller

WSL / OpenCFD v2412 üzerinde yerel liblagrangianIntermediate ve
libfgmLagrangian derlendi. Yedi kontrol geçti: iki farklı deltaT ile takip ve
kaynak testleri, 0.5 kaynak katsayısının reddi, izin kapalıyken transient
talebinin reddi ve eski steady spray regresyonu. `deltaT=1e-5` testinin son
adımında toplam kütle dengesi farkı 1.15e-22 kg idi.

Gerçek simpleSprayFGMFOAM da steady FV şemalarıyla 1e-5 ve 2e-5 saniyeye
ilerleyip normal `End` ile tamamlandı; parçacık sayısı 143'ten 335'e yükseldi.
Rapor: `output/hybrid-spray-test/verification.json`; çözücü kaydı:
`output/hybrid-spray-test/log.solver`. Bunlar kısa yazılım doğrulamasıdır;
NIST deneysel sonuçlarıyla tam yakınsamış benchmark değildir. Bu turda
Windows DLL'leri yeniden üretilmedi; Windows derleme betiği uyumluluk
kütüphanesini de taşıyacak şekilde güncellendi.

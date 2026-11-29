# Boundary dosyasından sınır şartları ve otomatik ha

Uygulamayı `baslat.bat` ile açın. **OpenFOAM → Yapılandırma → Mesh ve sınır şartları** sekmesini kullanın.

1. PDF kaynak klasörünü ve hedef OpenFOAM case klasörünü seçin.
2. **Boundary dosyası oku…** ile `constant/polyMesh/boundary` seçin. CHT akışkanı için `constant/<bölge>/polyMesh/boundary` kullanın. Okuma otomatik patch seçeneğini etkinleştirir.
3. Patch listesinden bir yüzey seçin. İsimler değiştirilmez. Genel `patch` yüzeyleri için Giriş/Çıkış; `wall` için Duvar rolünü açıkça belirleyin. İsimlerden fiziksel koşul tahmin edilmez.
4. Girişte T, U, Zmean, gerçek Z varyansı ve **normalize edilmemiş fiziksel C** girin. Türbülans modeli etkinse k ve epsilon girin. Çıkışta p ile geri akışın T/Z/C değerleri kullanılır; U için pressureInletOutletVelocity yazılır.
5. Duvarda Adyabatik veya Sabit sıcaklık seçin. Sabit sıcaklıkta ha, başlangıç bileşimi ve sıcaklıktan hesaplanır; FGMThermo çözüm sırasında yerel bileşime göre günceller. Adyabatik duvarda ha zeroGradient olur.
6. **Başlangıç alanı · internalField** düğmesini açarak T/Z/C/U/p başlangıç değerlerini tanımlayın. Buradaki ha da tablo üzerinden hesaplanır.
7. **Sınır şartlarını ve ha değerlerini kontrol et** ile seçili patch'in ve başlangıç alanının entalpisini kontrol edin. Ardından genel **Doğrula ve dosya planını göster**, son olarak **OpenFOAM dosyalarını yaz** kullanın.

ha birimi J/kg'dır; oluşum entalpisi dahildir, kinetik enerji dahil değildir. Cp×T yaklaşımı kullanılmaz. Z varyansı normalize edilmiş g değildir. Ters sorgu C_u/C_b ile C'yi normalize eder ve T(eta) eğrisinden entalpi bulur. Tablo dışı T/C/Z/variance değerleri sessizce kırpılmaz.

`empty`, `wedge`, `symmetry`, `symmetryPlane`, `cyclic`, `cyclicAMI` türleri korunur. İşlem yalnızca ASCII/UTF-8 boundary okur; include/makro çalıştırmaz. Desteklenmeyen mesh türünde yazım engellenir. Boundary değişmişse yeniden okutun; hedefte farklı bir boundary varsa önce doğru mesh'i seçin.

**Mesh kopyalanmaz veya değiştirilmez.** Boundary tek başına mesh değildir; tam polyMesh'i hedefe ayrıca yerleştirin. GUI patch koşullarını, başlangıç alanlarını ve solver girdilerini yazar. Ayarlar proje içinde saklanır. Yeniden okunan aynı isim/türdeki patch'ler önceki değerlerini korur; yeni patch'lerin rolleri yeniden tanımlanır.

Otomatik patch seçeneği kapalıysa eski örnek alan üretimi korunur. Açıkken akışkan `0` alanları kullanıcı ayarlarından yeniden hazırlanır; mevcut dosyalar için **Mevcut çıktıyı değiştir** gerekir. **Değişmeden önce yedekle** varsayılan olarak mevcut dosyaları saklar. Mevcut system dosyaları korunur; solver/libs ayarları kontrol edilmelidir.

CHT seçeneği yalnızca CHT solver ve `mappedWall` patch için kullanılabilir. `sampleRegion` / `samplePatch` mesh'ten okunur. Hedef case'te karşılıklı mappedWall eşleşmesi ve katı `0/<bölge>/T` alanı bulunmalıdır. Eşleşen katı T koşulu güncellenir; diğer katı sınır koşulları korunur. Yeni katı mesh veya eşleştirme bu ekranda üretilmez.

Kontroller: parser, ters entalpi sorgusu, aralık hataları, özel patch'ler, eski mesh tespiti, hedef uyumu, dry-run/backup, CHT eşleşmesi, GUI proje kaydı ve worker dışa aktarımı `test_boundary_editor.py` içindedir. Gerçek 58.274 hücreli mesh ile iki iterasyonluk Windows OpenFOAM v2412 başlangıç testi yapılmıştır; bu fiziksel yakınsama/validasyon testi değildir.

## k ve epsilon sınır koşulları

Türbülans modeli açıkken patch düzenleyicisinde **k sınır koşulu** ve **epsilon sınır koşulu** alt sekmeleri görünür. Her patch ve her alan bağımsız seçilir. Seçimler, katsayılar ve gelişmiş sözlükler projeyle kaydedilir; aynı boundary yeniden okunduğunda korunur. Laminar modelde k/epsilon dosyası üretilmez.

- **Otomatik:** önceki davranışı korur. Giriş fixedValue, çıkış inletOutlet; kEpsilon duvarı kqRWallFunction/epsilonWallFunction, fgmEWTKEpsilon duvarı zeroGradient.
- **Ortak hazır koşullar:** fixedValue, zeroGradient, inletOutlet, outletInlet, fixedGradient, mixed, freestream, uniformFixedValue, uniformFixedGradient, uniformInletOutlet, fixedMean.
- **k:** turbulentIntensityKineticEnergyInlet, kqRWallFunction, kLowReWallFunction. Şiddet oran olarak girilir: **0.05 = %5**. kLowReWallFunction için Cmu/kappa/E ve Ceps2/Ck/Bk/C düzenlenebilir.
- **epsilon:** turbulentMixingLengthDissipationRateInlet ve epsilonWallFunction. Karışım uzunluğu metre cinsindedir. Cmu girişte türbülans modelinden alınır. Duvar fonksiyonunda Cmu, kappa, E, lowReCorrection ve stepwise/max/binomial/exponential/tanh harmanlamaları ile n üssü seçilebilir. lowReCorrection yalnız stepwise ile kullanılır.
- Patch k/epsilon değerleri koşulun `value` başlangıç girdisidir. fixedValue için fiziksel sınır değeridir; şiddet veya karışım uzunluğu koşulunda solver bunu günceller. Başlangıç internalField değerleri ayrı bölümde kalır. Sınırda sıfır değer desteklenir; iç alanda pozitif başlangıç gereklidir.

**Gelişmiş düzenleme:** fixedInternalValue, fixedProfile, fixedMeanOutletInlet, scaledFixedValue, uniformMixed, turbulentInlet, timeVaryingMappedFixedValue, mapped türevleri, outletMappedUniformInlet, advective, waveTransmissive, exprFixedValue/exprMixed ve codedFixedValue/codedMixed listelenir. Özel bir kütüphanedeki tip adı seçim kutusuna yazılabilir. Hazır bir koşul da sözlük moduna alınarak Function1 tablosu veya uzaysal tanım kullanılabilir. Örneğin uniformFixedValue için:

```text
uniformValue table ((0 0.01) (1 0.02));
value uniform 0.01;
```

`type` üstte ayrı seçilir. Gelişmiş modda zorunlu katsayıların ve gereken ek kütüphanelerin sorumluluğu kullanıcıdadır. GUI yalnız sözlük yapısını kontrol eder, ifadeleri/kodu çalıştırmaz; fiziksel uygunluğu veya keyfi eklenti koşullarının çalışma zamanını doğrulamaz. Include, dış makro ve dinamik sözlük direktifleri kabul edilmez; bağımsız katsayı tanımı kullanın. Kodlu koşullar OpenFOAM çalıştırıldığında derlenebilir/çalışabilir.

Kurulu simpleSprayFGMFOAM v2412'nin `-listScalarBCs` çıktısında 137 skaler tip vardır. Bunların tümü k/epsilon koşulu değildir: basınç, sıcaklık, radyasyon, nut ve omega'ya özgü tipler bu alanların hazır seçenekleri olarak sunulmaz. Geometrik özel koşullar boundary mesh'inden korunur. Hazır duvar fonksiyonları gerçek wall/mappedWall mesh ister; EWT modelinde standart k/epsilon duvar fonksiyonlarıyla iki farklı yaklaşımın karıştırılması engellenir.

Kaynak: kurulu OpenCFD v2412 başlıkları (`turbulentIntensityKineticEnergyInlet`, `turbulentMixingLengthDissipationRateInlet`, `kLowReWallFunction`, `epsilonWallFunction`, `wallFunctionBlenders`) ve [OpenCFD epsilonWallFunction açıklaması](https://doc.openfoam.com/2306/tools/processing/boundary-conditions/rtm/derived/wall/epsilonWallFunction/).

# NIST metanol sprey alevi — simpleSprayFGMFOAM

Bu tutorial, Widmann ve Presser'in (2002) deneyini temel alan **hazırlanmış bir doğrulama adayıdır**. Kısa başlangıç koşularının tamamlanması, deneysel doğrulama veya yakınsama anlamına gelmez. Hesaplanan ilk profillerde önemli farklar ve tablo sınırlandırmaları vardır.

## Kaynaklar ve veriler

- [NIST makalesi: A Benchmark Experimental Database for Multiphase Combustion Model Input and Validation](https://tsapps.nist.gov/publication/get_pdf.cfm?pub_id=916787), Combustion and Flame 129 (2002), 47–86; DOI: 10.1016/S0010-2180(01)00374-1.
- `reference/`: makalenin kopyası, A3–A9 tablolarından sayısal olarak çıkarılan CSV dosyaları, Tablo 2/3 sıcaklıkları ve kaynak özeti. Veriler grafikten tahmin edilmedi. A3/A4 ortalama ve RMS değerleri ayrı dosyalardır. Belirsizlik sütunları makaledeki değerleri korur.
- `mechanism/`: [Galway Üniversitesi](https://www.universityofgalway.ie/combustionchemistrycentre/mechanismdownloads/index.html) Burke ve arkadaşları (2016) metanol mekanizması; 173 tür, 1011 reaksiyon. CHEMKIN, thermo, transport ve dönüştürülmüş YAML birlikte verilmiştir. OHV/CHV için kaynak NASA polinomlarının 1000 K entalpi süreksizliği uyarıları korunmuştur; katsayılar değiştirilmemiştir. Dosya özetleri `provenance.json` içindedir.

## Kurulumun fiziksel tanımı

| Parametre | Değer |
|---|---|
| Yakıt | Saf sıvı CH3OH, 3 kg/h |
| Hava debisi | 56.7 m³/h |
| Giriş koşulları | 298 K, 101325 Pa; deneydeki ortam koşulları için kabul |
| Ana hazne | Şekil 3'e göre çap 0.8128 m, yükseklik 1.2446 m |
| Hava halkası | İç çap 0.0349 m, dış çap 0.1016 m |
| Nozul düzlemi | Hazne tabanından 0.114 m; hesap koordinatında z=0 |
| Türbülans | Standart k–epsilon, duvar fonksiyonları |
| Yanma | Counterflow premixed FGM, unity Lewis; beta–delta–delta PDF |
| Duvar sıcaklığı | Tablo 2 termokupl değerlerinden yükseklik boyunca interpolasyon |

![Hazne ve kaba ağ kesiti](geometry.png)

Model üç boyutludur; yan çıkışı içerir. `mesh.py` Kartezyen hücrelerle silindirleri basamaklı olarak temsil eder. İnce ağ geometri yaklaşımını da iyileştirir. Dirsek keskin silindir birleşimidir; çıkışın üst kotu hazne üst kotuyla eşit kabul edilmiştir. Bu ağ, deneyin tam CAD kopyası değildir.

Hava girişinde A3 (soğuk) veya A4 (reaksiyonlu) radyal hız/RMS profilleri kullanılır. Kesikli yüzey integrali tam hava debisini verecek şekilde ölçeklenir. Türbülans uzunluğu 7 mm bir model kabulüdür. Soğuk koşuda damlacık bulutu kapalıdır.

Sprey, z=5 mm'deki ölçümlerden halkalar halinde tanımlanır: A7 hacim akısı ile kütle payları, her halkada sabit D32, A8 ortalama radyal/eksenel hızları ve 12 azimut konumu. Ölçülmüş ortak çap–hız dağılımı mevcut olmadığından bu **momentlere dayalı bir giriş yaklaşımıdır**. Damlacık teğetsel hızı sıfırdır. İlk 5 mm'deki buharlaşma yeniden hesaplanmaz; bu düzlemde hâlâ 3 kg/h sıvı olduğu varsayılır. Kırılma, çarpışma ve stokastik dispersiyon başlangıç modelinde kapalıdır. Bunlar araştırma kısıtlarıdır; aşağı akım verileri girişi ayarlamak için kullanılmaz.

Reaksiyonlu başlangıçtaki sıcak çekirdek sayısal ateşlemedir; deneysel pilot değildir. Radyasyonsuz temel koşu ısıl doğrulama için yeterli değildir. P1 seçeneği sabit 1/m soğurma/yayım ve 0.8 duvar emissivitesiyle yalnızca duyarlılık koşusudur; ölçülmüş spektral özelliklerin yerine geçmez.

## Windows'ta çalıştırma

Aşağıdaki komutları proje kökünde çalıştırın. Yerel `runtime/windows` ve bağımlılıkları gerekir; çalışma sırasında WSL veya yönetici izni kullanılmaz. Küçük GUI kurulumuna OpenFOAM çalışma zamanı dahil değildir.

```powershell
# Tam manifold ve başlangıç PDF tablosu
.venv/Scripts/python.exe openfoam/tutorials/NISTmethanolSpray/build_tables.py

# 0, constant, system, ağ ve tüm carrier/FGM thermo dosyalarını yaz
.venv/Scripts/python.exe openfoam/tutorials/NISTmethanolSpray/prepare.py --pdf output/NISTmethanolSpray/pdf --case output/NISTmethanolSpray/reacting-coarse

# Ağ kontrolü ve çözücü; loglar case içinde tutulur
.venv/Scripts/python.exe openfoam/tutorials/NISTmethanolSpray/run.py output/NISTmethanolSpray/reacting-coarse

# Deney karşılaştırmaları ve sayısal rapor
.venv/Scripts/python.exe openfoam/tutorials/NISTmethanolSpray/report.py output/NISTmethanolSpray/reacting-coarse
```

Mevcut manifoldtan PDF üretmek için `build_tables.py --existing-manifold output/NISTmethanolSpray/manifold` kullanın. Üreticiler mevcut sonuçların üzerine sessizce yazmaz; yeni/boş hedef seçin.

`--smoke` ile tablo üretimi hızlı bağlantı testi içindir: yalnızca 3 Z alevi içerir, fiziksel araştırma için kullanılmaz. Araştırma manifoldunun 31 Z, 101 c, 21 eta düğümü vardır. İlk CFD tablosu boyut için 51 c ve 11 eta kullanır; 31 temel Zmean ve 5 normalize varyans düğümü içerir (stokiyometrik nokta ayrıca eklenebilir). Tam manifold korunur. Bu ilk PDF de tablo bağımsızlığı kanıtlanmış bir son ürün değildir.

Hazırlanan manifoldta 30 düğüm sayısal olarak çözüldü (saf akım uçları dahil). Z=0.22255817 noktası ilk ve yeniden denemede 600 saniye sınırına ulaştı; Z=0.18999382 ve 0.26589184 arasında Y/entalpi interpolasyonu ve HP geri hesabıyla dolduruldu. `flame_attempts.csv` bunu açıkça işaretler. Counterflow sıcak ürün sınırıyla sayısal yakınsama, kendi kendini sürdüren alev veya alevlenebilirlik kanıtı değildir.

`prepare.py` seçenekleri: `--cold`, `--radiation`, `--mesh coarse|medium|fine`, `--parcels 12`, `--iterations 2000`, `--platform windows|linux`. Linux için kaynak kütüphaneleri ve solver önceden derlenmelidir. 2000 iterasyon bir üst çalışma uzunluğudur, yakınsama garantisi değildir. İz dosyaları her 100 iterasyonda yazılır.

```powershell
# Üç ağ, iki ek parcel sayısı, soğuk akış ve P1 duyarlılık koşularını hazırla
.venv/Scripts/python.exe openfoam/tutorials/NISTmethanolSpray/study.py --pdf output/NISTmethanolSpray/pdf --output output/NISTmethanolSpray/study
```

`study.py --run` bu koşuları sırayla çalıştırır; maliyetlidir. Bu seçenek açıkça verilmezse yalnızca dosyalar hazırlanır.

## Karşılaştırma ve kabul değerlendirmesi

`report.py` son sayısal örneği kullanır, zaman ortalaması aldığını iddia etmez. Gaz hızları A5/A6, damlacıklar A7/A8'in 15–65 mm düzlemleri, çıkış mol kesirleri A9 ve sıcaklıklar Tablo 3 ile karşılaştırılır. CH3OH/CO/CO2 mol kesri hesaplanırken tüm mekanizma türlerinin molekül ağırlıkları kullanılır. Eksik örnekler gizlenmez.

Damlacık izleri düzlem kesişimlerinden interpolasyonla örneklenir. Mekânsal momentler nParticle/|Uz| ile ağırlıklandırılır; 1 saniyelik eşdeğer sürekli enjeksiyon kabul edilir. Seyrek parcel sayısıyla boş radyal aralıklar oluşabilir. Çıkış azimut sıfırı +x kabul edilmiştir; kesin çıkış karşılaştırmasından önce deney yönelimi doğrulanmalıdır. Soğuk koşu için reaksiyonlu deneyin çıkış sıcaklığı/türleri doğrulama hedefi değildir.

Önerilen değerlendirme: en az üç ağda profil değişimini, parcel sayısı ve tablo çözünürlüğü duyarlılığını, kararlı izleme değerlerini, toplam gaz/sıvı kütle ve enerji dengesini birlikte inceleyin. Gaz kütle bilançosu, giriş/çıkış entalpi akısı ve duvar ısı akısı raporlanır; enerji bilançosu için damlacık giriş/çıkış/duvar enerjileri de eklenmeden kapanma iddiasında bulunulmaz. İlk tarama için %1 kütle kapanması ve 1e-5 taşınım artık hedefleri kullanılabilir; bunlar doğrulanmış başarı kriterleri değildir.

Sabit duvar T'si için `ha` sınırı `fixedValue` tutulur; FGMThermo her düzeltmede tabloya göre entalpisini günceller. Böylece enerji denkleminin difüzyon sınır katsayıları tanımlıdır. Bu tutorial ile birlikte kaynak ve yerel Windows FGMThermo DLL'si bu davranış için düzeltilmiştir.

Test özeti `verification.json` dosyasındadır. **Henüz deneysel olarak doğrulanmış veya ağdan bağımsız sonuç yoktur.**

Veri ayrıştırma ve parçacık kesişim testleri:

```powershell
$env:PYTHONUTF8 = '1'
.venv/Scripts/python.exe openfoam/tutorials/NISTmethanolSpray/test_benchmark.py
.venv/Scripts/python.exe -m unittest test_solver_input_contract test_carrier_conservation
.venv/Scripts/python.exe openfoam/tutorials/NISTmethanolSpray/verify_outputs.py
```

Son komut bu çalışma sırasında üretilen `output/NISTmethanolSpray` test klasörlerini inceler; farklı bir çıktı kökü kullanıldıysa konumunu argüman olarak verin.

## Kaynak sürümündeki yeni sınır şartları ekranı

`baslat.bat` ile açılan GUI'de **OpenFOAM → Yapılandırma → Mesh ve sınır şartları**
üzerinden boundary dosyası okunur; patch bazında fiziksel değerler girilir ve ha
sıcaklıktan otomatik hesaplanır. [Kullanım ve kapsam](BOUNDARY_GUI.md).
Bu değişiklik için yeni setup EXE üretilmedi; aşağıdaki 4.2.1 paketi bu yeni ekranı içermez.

## Windows kurulumu — FGM PDF Generator 4.2.1

`release/FGMPDFGenerator-4.2.1-Setup-x64.exe` güncel tablo üretici arayüzünü kurar.
Kurulum yalnız mevcut kullanıcı içindir; yönetici izni, WSL, ayrı Python kurulumu veya
kurulum sırasında internet bağlantısı gerekmez. Varsayılan konum
`%LOCALAPPDATA%\Programs\FGM PDF Generator` olur. Masaüstü ve Başlat menüsü kısayolları oluşturulur.

Python, Cantera, NumPy, SciPy, Matplotlib, PySide6/Qt ve gerekli DLL’ler pakete dahildir.
OpenFOAM çözücüleri, bunların DLL’leri ve kaynak arşivleri bu kurulumda bulunmaz. Arayüz FGM/PDF üretimi ve OpenFOAM dosya
hazırlığı içindir; bir CFD iş koşturma penceresi içermez.

Proje oluşturduktan sonra **Mekanizma → Örnek SK54 mekanizmasını kullan** düğmesine basın.
YAML, `SK54.inp`, `therm.dat`, `therm_cantera.dat`, `tran.dat` ve kaynak bilgileri projenin
`mechanisms/SK54` klasörüne kopyalanır. Mevcut örnek dosyaları değiştirilmez.
SK54 yakıt türü `NC12H26`’dır; Sınır şartları sayfasında yakıt bileşimini `NC12H26:1`
olarak seçin. Mekanizma seçimi kayıtlı akım bileşimlerini otomatik değiştirmez.

Kaynak kodla çalıştırma için `baslat.bat` kullanılmaya devam eder.
Paket üretimi: `packaging/build_generator.ps1`. Eski FGM Studio paketinden ayrı kurulur.

# Laminer FGM ve beta–delta–delta PDF araçları

## Güncel uygulama: FGM PDF Generator 4.1

`baslat.bat` artık sıfırdan hazırlanmış bağımsız tablo üreticisini açar
(`generator_entry.py`). Bu arayüzde solver çalıştırma, ağ, case düzenleme veya
CFD/VTK sahnesi bulunmaz. OpenFOAM kurulumu gerektirmeden FGM verisi ve solver
dosyaları üretir. Yeni setup EXE'si oluşturulmamıştır.

Grafit–petrol arayüzünde yedi çalışma adımı, canlı manifold özeti ve açılıp
kapanan üretim günlüğü bulunur. Manifold ayarları **Alev modeli**
ve **Sayısal kontroller** sekmelerine ayrılır. Üretim düğmesi tüm manifold
sekmelerinden erişilebilir. Üretim başladığında ilerleme çubuğu ve Durdur
düğmesi görünür; günlük otomatik açılmaz. Alev denemeleri tamamlanan/toplam
sayısıyla izlenir; yeniden deneme ve dosya hazırlığında belirsiz ilerleme
gösterilir. Günlük gerekirse kullanıcı tarafından açılabilir.

Sol menü **Proje – FGM – OpenFOAM** çalışma alanlarından oluşur.
Üst alanda yalnız proje adı gösterilir. **Proje bilgisi** düğmesi klasör yolunu,
yüklü mekanizmayı ve tür sayısını açılır kartta gösterir. **Proje klasörünü aç**
Windows dosya gezginini açar; kart dışına tıklayarak, Escape veya Kapat ile
kapatılabilir. Proje seçilmeden bilgi düğmesi gösterilmez.
**Proje** sayfasında ortadaki büyük **Proje Oluştur** ve **Proje Aç** düğmeleri
kullanılır; üst çubukta bu eylemlerin tekrarı yoktur. Proje oluşturulduğunda
veya açıldığında Mekanizma sayfasına geçilir. İptal mevcut projeyi değiştirmez.
FGM içinde
üstte **Mekanizma – Sınır şartları – Laminar Flame – PDF tablosu – Grafikler**
sekmeleri bulunur. Tamamlanma tikleri ve çalışan iş göstergesi bu sekmelere
yansır; çalışma alanları arasında geçişte son FGM sekmesi korunur.
Arayüzde 15 px yarı kalın yazılar ve belirgin giriş sınırları kullanılır.
Sayı kutularının artırma/azaltma düğmeleri ve açılır liste okları 34 px genişliğinde
ayrı alandadır; `gui_assets` içindeki SVG okları ekran ölçeğine uygun çizilir.
Pasif kontroller ayrı renkte gösterilir. Uygulama `baslat.bat` ile başlatılır.

Görüntülemeler **07 Grafikler** altında toplanır: **Tablo grafikleri** içinde
projenin manifoldu, PDF tablosu veya başka bir NPZ seçilir; **HP denge
karşılaştırması** doğrudan laminar manifold raporunu kullanır. Eksik veya bozuk
veri seçilince önceki grafik temizlenir ve açıklama gösterilir.
**Ayarları uygula** düğmesi kaldırılmıştır; Kaydet ve üretim işlemleri güncel
form değerlerini kullanır, dışa aktarma güncel OpenFOAM seçeneklerini okur.

**06 OpenFOAM → Yapılandırma** alt sekmeleri: **Çözücü**, **Akışkan ve FGM**,
**Türbülans ve radyasyon**, **Sprey**, **CHT katı bölgeleri**. Sprey ve CHT
sekmeleri seçilen çözücüye göre etkinleşir. **Dosya planı / rapor** ayrı sekmedir.

**Counterflow K** Sayısal kontroller içindedir; varsayılanı **500 s⁻¹** ve giriş
pasiftir. **Değiştir** seçilince düzenlenir; seçim kaldırılınca 500'e döner.
Özel değer ve seçim proje dosyasında korunur. Eski projelerin 500'den farklı
K değerleri düzenleme açık olarak yüklenir. Alev çözümü zaman sınırı GUI'de
gösterilmez; hesaplama koruması yapılandırmada korunur (yeni projede 600 s).

Akış: **Proje → Mekanizma → Akımlar ve C → Laminar manifold → PDF tablosu →
OpenFOAM dosyaları**. Ayrı **Tablo grafikleri** adımında manifold/PDF dilimleri,
eta eğrileri ve denge karşılaştırmaları incelenir. Proje oluşturduktan sonra
YAML seçin veya CHEMKIN/thermo/transport içe aktarın. Mol/kütle kesirlerini ve C
ağırlıklarını tanımlayın, manifold ve PDF hesaplama düğmelerini kullanın.
PDF tamamlandığında dışa aktarma kaynağı, mekanizması ve basıncı güncellenir.
PDF sayfasında **Varyans düğüm sayısı** girilir (varsayılan 8, en az 2).
Normalize varyans noktaları `g_i=(i/(N−1))²` ile otomatik oluşturulur; 0 ve 1
dahildir ve düşük varyans bölgesinde daha sıktır. Noktalar kutucuğun ipucunda
görülebilir. Eski projelerin elle girilmiş varyans listeleri aynı düğüm sayısıyla
bu otomatik ağa dönüştürülür; sonraki üretimde yeni ağ kullanılır.

Proje açıldığında kayıtlı mekanizma doğrulanır ve türler otomatik yüklenir;
yeniden YAML seçimi gerekmez. Proje oluşturulmadan veya açılmadan diğer adımlara geçilemez. Proje oluştur/aç
düğmeleri yalnız **01 Proje** sayfasındadır. Soldaki renkli vurgu seçili sayfayı,
▶ devam eden hesaplamayı, ✓ tamamlanan adımı veya mevcut üretim çıktısını
gösterir. Sadece bir sayfayı ziyaret etmek tamamlanma sayılmaz; akımlar
doğrulandıktan, tablolar üretildikten ve dosyalar yazıldıktan sonra işaretlenir.
Yeni projede **Hazır YAML kullan** veya
**CHEMKIN’den oluştur** alternatiflerinden biri seçilir. **Akımlara devam et**
geçişinde tür listesi kontrol edilir; değişmemiş mekanizma tekrar yüklenmez,
tablodaki kullanıcı düzenlemeleri korunur. Dosya kayıpsa akımlara geçiş durur
ve **Dosyanın yerini göster** seçeneği sunulur. Mekanizma değişince uyumsuz
akım ve C türleri açıklanır; kullanıcı bunları düzeltmeden üretim başlamaz.

**OpenFOAM dosyaları** adımında hedef solver, Linux/Windows platformu ve hedef
case kökünü (constant klasörünün kendisini değil) seçin. **Doğrula ve dosya
planını göster** hedefe yazmadan gerçek verileri kontrol eder. **Dosyaları yaz**:

- Akışkan için `constant[/<region>]/fgmTable`, `table.npz`, `tableMetadata.json`,
  `thermophysicalProperties`, `fgmProperties`, `turbulenceProperties`,
  `radiationProperties`, `fgmControlDict.inc` ve kullanım/entegrasyon raporu üretir.
- Spray için mekanizmadan NASA7/Sutherland taşıyıcı verileri içeren
  `fgmCarrierThermo`, `sprayCloudProperties` ve `constant/g` eklenir.
- CHT için her katı bölgenin adı, rho, Cp, kappa, Hf ve molWeight değerleri
  girilebilir. `constant/<solid>/thermophysicalProperties` dosyaları
  `heSolidThermo/rhoConst/hConst/constIso` modeliyle yazılır. Alternatif olarak
  hedefteki mevcut katı thermo dosyaları korunabilir; varlıkları kontrol edilir.

GUI'deki **OpenFOAM dosyalarını yaz**, `constant` yanında `0` ve `system`
başlangıç dosyalarını da üretir. Başarıyla yazınca hedef case klasörü açılır;
dosya planı önizlemesinde açılmaz. `0` içinde Zmean, Zvar, C, ha, T, p, U,
alphat; seçime göre Ydefault.carrier, k, epsilon, nut ve G hazırlanır.
Başlangıç sıcaklığı, C ve mutlak ha tablonun Z=0, Zseg=0, c=0, eta=0
durumundan alınır. `controlDict`, `fvSchemes`, `fvSolution` ve
`decomposeParDict` seçilen solver için SIMPLE/PIMPLE ve platform kütüphaneleriyle
yazılır. CHT bölge dizinleri, `regionProperties` ve katı T alanları oluşturulur;
en az bir katı malzeme tanımlanmalı veya mevcut katı thermo dosyası bulunmalıdır.
Katı hacim radyasyonu yeni dosyalarda kapalıdır; gaz radyasyonu GUI seçimini izler.

Mevcut `0`, `system` ve `regionProperties` dosyaları korunur, yalnız eksikler
tamamlanır; mevcut solver/libs ayarlarının yeni seçime uyumu kullanıcı tarafından
kontrol edilmelidir. Korunan/oluşturulan dosyalar raporun `case_setup` alanındadır.
Mesh üretilmez. Başlangıç sınır koşulları genel şablondur; gerçek patch türleri,
giriş/çıkışlar, CHT arayüzleri, radyasyon ve duvar fonksiyonları çalışma öncesinde
düzenlenmelidir. `system/FGM_BOUNDARY_SETUP.txt` bu adımları açıklar.
Yeni `0` dosyaları `inlet`, `oxidizerInlet`, `fuelInlet`, `outlet`, `walls`,
`symmetryPlane`, `frontAndBack` örneklerini içerir. Yakıt/oksitleyici girişlerinin
C, ha ve T değerleri tablonun ilgili saf akım durumundan alınır. Örnek giriş
hızı (1 0 0) m/s'dir; kullanıcı gerçek hızını girmelidir. Duvarlarda U noSlip,
ha zeroGradient, T calculated; k–epsilon veya EWT seçimine uygun nut/alphat/k/
epsilon koşulları yazılır. Gaz radyasyonunda duvar G için emissivity=1 örnekli
MarshakRadiation kullanılır. CHT'de akışkan `to_<katı>` ve katı `to_<akışkan>`
T alanları bağlı sıcaklık, akışkan ha alanı bağlı entalpi koşulları içerir.
Bu isimler gerçek mesh'teki wall/mappedWall/symmetryPlane/empty patch'leriyle
eşleştirilmeli, kullanılmayan örnekler kaldırılmalıdır. Mevcut alan dosyaları
korunur; yeni örnekleri almak için yeni bir hedef case klasörü seçilebilir.
Python API'sinde aynı özellik `export_case(..., write_case_files=True)` ile açılır.
Her dışa aktarmada `solver_input_contract.py` zorunlu dosyaları ve solverların
okuduğu 16 thermo/FGM alanını kontrol eder; eksik çıktıda işlem durur.
`fgmCaseReport.json` içindeki `input_contract`, doğrulanan dosyalar ile case
tarafından sağlanması gereken girdileri ayrı listeler. Beş çözücünün dosya
üretimi ve kaynak kodundaki alan gereksinimleri `test_solver_input_contract.py`
ile sınanır. `FGM_NATIVE_AUDIT=1` ile Windows `foamDictionary` okuma kontrolü
de çalışır; bu kontrol tam CFD çözümü veya fiziksel validasyon değildir.
Gerekli derlenmiş solver kütüphaneleri `.so`/`.dll` listesi olarak raporlanır;
bu tablo üreticisi kütüphane derlemez ve controlDict'i değiştirmez. Sıvı türünün
mekanizma ile uyumluluğu ve tablo basıncı dışa aktarmada doğrulanır.

Spray taşıyıcı dışa aktarımında türlerden hesaplanan Bilger Z için mutlak hata
sınırı `5e-6`, her elementin kütle kesri için `1e-5` kullanılır. Bunlar 0–1
koordinatlarındaki küçük sayısal çözüm sapmaları içindir; sınır aşılırsa dışa
aktarma reddedilir. C kontrolü `rtol=1e-6, atol=2e-7` olarak korunur. Ölçülen
hatalar `fgmCarrierThermo.json`, dosya planı ve GUI raporunda gösterilir; kaynak
tablo bu kontrol sırasında değiştirilmez. İş sürerken yeniden hesaplama ve
dışa aktarma düğmeleri kapatılır. Otomatik sıvı seçimi açıksa dışa aktarma
öncesinde tablodaki yakıt tekrar okunur; baştaki tek N/n kaldırılır.

## Önceki GUI 3.0 (arşivlenen arayüz)

GUI **3.0**: Fluent referanslarındaki görev sırasına uygun **FGM modeli** ekranı
eklendi. **FGM → FGM modelini düzenle** veya üstteki **FGM tabloları** sekmesini
kullanın. Adımlar: **Kimya → Sınır koşulları → Kontrol → Flamelet → PDF tablo →
Özellikler**. Kimyada YAML seçilebilir, CHEMKIN içe aktarılabilir veya mevcut
manifold klasörü seçilebilir. Sınır koşullarında mekanizmadaki türler için yakıt
ve oksitleyici kesirleri girilir; mol/kütle kesri geçişi bileşimi dönüştürür.
Toplamı 1 olmayan bileşimler otomatik kabul edilmez; **Normalize et** düğmesi
kullanılır. **İlerleme değişkenini tanımla** penceresinde tür ekleme/silme ve
ağırlık düzenleme yapılır. **Uygula**, ekrandaki taslak ayarları projeye aktarır;
**Kaydedilmiş ayarlara dön** uygulanmamış değişiklikleri geri alır.

**Flamelet hesapla** ve **PDF tablo hesapla** gerçek iş kuyruğuna bağlıdır.
Göster düğmeleri üretilen NPZ dosyalarını grafik ekranında açar. Desteklenen
modeller serbest yayılan/counterflow premixed alev ve non-adiyabatik FGM'dir;
Fluent'e özgü desteklenmeyen G-equation, diffusion flamelet veya adaptif PDF
ağlandırma seçenekleri sunulmaz. PDF düğümleri kullanıcı tarafından belirlenir.
Bu sürüm BAT ile kaynak koddan çalışır; yeni setup EXE'si oluşturulmamıştır.

`baslat.bat` dosyasına çift tıklayın. Başlatıcı bu klasördeki `.venv` Python
ortamıyla güncel şeritli arayüzü açar. Yeni bir kurulum EXE'si üretilmemiştir;
mevcut 2.1.0 kurucusu aşağıdaki yeni proje/YAML özelliklerini içermez.

- **Dosya → Proje oluştur**: proje adını ve üst klasörü seçin. Proje adıyla yeni
  klasör ve içinde `.fgmproj` dosyası oluşturulur. Mevcut klasörün üzerine yazılmaz.
  Manifold/PDF çıktı yolları bu proje klasörüne bağlanır.
- **YAML → YAML oluştur** (veya FGM şeridindeki aynı düğme): CHEMKIN mekanizma,
  thermo ve transport dosyalarını seçin. Her seçim diğer seçim pencerelerinin
  açılacağı ortak klasörü günceller. Thermo/transport mekanizma içinde gömülüyse
  ayrı seçim isteğe bağlıdır.
- YAML dosyasının adını girip **YAML dosyası oluştur** düğmesine basın. Dosya
  doğrudan proje klasöründe oluşturulur. Cantera doğrulaması başarılı olunca
  alev üretimi ve case aktarımının mekanizma alanlarına otomatik bağlanır.
  Mevcut YAML'ı değiştirmek için üzerine yazma kutusunu işaretleyin; başarısız
  dönüşüm mevcut dosyayı korur. Seçimler projeyle birlikte kaydedilir.

Tekrar talimat verilene kadar setup EXE'si üretilmeyecektir.

## Windows masaüstü uygulaması — 2.1

Yeni arayüz `native_entry.py` ile açılır. `FGMStudio-2.1.0-Setup-x64.exe`
kurucusu kullanıcı hesabına kurulum yapar; yönetici yetkisi, WSL, sistem Python'u
veya ayrı OpenFOAM kurulumu istemez. Cantera, NumPy, SciPy, Matplotlib, PySide6,
VTK, OpenFOAM v2412 ve yerel Microsoft MPI çalışma zamanı birlikte paketlenir.
Derleme makinesinde kullanılan çapraz derleyici kurulum paketinin çalışma bağımlılığı değildir.

2.1 sürümü şeritli çalışma alanını kullanır: **Model hazırlama, FGM tabloları,
Çözüm, Sonuçlar**. Soldaki simülasyon ağacı fizik, radyasyon, damlacıklar ve
başlangıç alanlarına erişir. Sağ panel seçilen modülün ayarlarını gösterir;
case ayarları PDF'den dosya üretmek için kullanılan aktarım ayarlarıdır,
açılan case sözlüklerinin otomatik tersine okunmuş özeti değildir.
Mevcut sınır koşulları ve ağ tanımları ortadaki sözlük düzenleyicisinde düzenlenir.
Alt panelde yakınsama, canlı log, iş kuyruğu, geçmiş log ve ön kontroller bulunur.
Geçmiş logu incelemek canlı akışı değiştirmez. Paneller taşınabilir, ayrılabilir
ve kapatılabilir; **Görünüm** menüsünden tekrar açılabilir. Yerleşim kapanışta saklanır.

**Dosya → Proje kaydet** (`Ctrl+S`) case yolunu, FGM/PDF parametrelerini ve
çözüm ayarlarını `.fgmproj` dosyasına kaydeder; **Proje aç** (`Ctrl+O`) geri yükler.
Proje dosyası case veya tablo verilerinin bir arşivi değildir; bu klasörler yerinde
kalmalıdır. Görsel sonuçlarda ağ kenarları, otomatik/elle renk aralığı ve renk
ölçeğini gösterme seçenekleri sağ sahne panelindedir. **Uygula** ile çizim güncellenir.
Tablolardaki gerçek alan/eksen seçimi ve sabit Z'de eta karşılaştırmaları
**FGM grafikleri** sekmesinde yapılır.

- **FGM tabloları:** serbest ve counterflow premixed alevler, CPU sınırı,
  otomatik/elle minimum sıcaklık, eta −1…1 ve ısı kazancı; Favre PDF üretimi.
  Grafik sekmesinde manifold/PDF alanlarını ve sabit Z'de farklı eta eğrilerini
  açın. HP denge raporu laminar üretimin gerçek sonuçlarını kullanır.
- **Case hazırlama:** Sandia D, metanol spray, Aachen bomb ve iki CHT şablonu;
  PDF'den constant verisi üretme, Windows DLL listesi hazırlama ve controlDict'e
  ekleme. Sözlük düzenleyicisi sınır koşulları ve ağ ayarlarını yedekleyerek kaydeder.
  Model değiştirilince gerekli başlangıç alanlarını ve sınır koşullarını case'e
  uygun düzenleyin; örneğin P1 için G, RAS için k/epsilon/nut gerekir.
- **İşler ve loglar:** blockMesh, checkMesh, seçilen solver, isteğe bağlı MPI
  decompose/reconstruct zinciri; canlı log, artık grafikleri, kalıcı iş geçmişi,
  sonuç yazıp durma, işlem ağacını iptal etme ve son zamandan devam.
  MPI ile devam ederken aynı CPU sayısını kullanın ve yeniden ağ üretimini kapatın.
- **Sonuçlar:** VTK ile gerçek OpenFOAM zamanları, bölge/patch/cloud seçimi,
  alan renklendirmesi, düzlem kesiti, eş yüzey, U akım çizgileri, PNG ve CSV çıktısı.
  Kesit konumu metre, eş yüzey değeri seçilen alanın birimindedir.

Paketlenen çözücüler: `reactingFGMFoam`, `simpleSprayFGMFOAM`, `sprayFGMFoam`,
`chtMultiRegionSimpleSprayFGMFoam`, `chtMultiRegionReactingFGMFoam`.
Altı özel FGM kütüphanesi native x64 DLL olarak gelir. Çözücüler fiziksel C ve
oluşum entalpisini içeren mutlak ha kullanır. Tek bölgeli reactingFGMFoam'ın
radyasyon seçeneği yoktur; diğer ilgili çözücülerde mevcut P1 modelleri kullanılır.
Windows'ta spray interpolasyon anahtarı `thermo_mu` olarak yazılır.

Geliştirici kontrolleri: `packaging/check_native_ui.py`, `native_check.py`
(beş çözücü için kısa seri/MPI entegrasyon koşuları) ve `packaging_check.py`
(paketlenmiş Cantera/PDF/çok işlemli çalışma kontrolü). Kısa entegrasyon koşuları
tam Sandia/Aachen deneysel validasyonunun yerine geçmez. Kaynaklar ve lisanslar
paketle birlikte sağlanır. Mevcut bilimsel validasyonlar `openfoam/tests` altındadır.

## Önceki Tk arayüzü ve case dışa aktarım ayrıntıları

## Çalıştırma

GUI'deki **OpenFOAM case hazırlama** sekmesi, tamamlanmış `fgm-pdf-3` PDF
tablosunu bu projedeki beş OpenFOAM v2412 çözücüsüne uygun olarak dışa aktarır.
PDF klasörünü ve case klasörünü seçin, **PDF basıncını oku** düğmesine basın;
solver, türbülans ve radyasyon seçeneklerini ayarlayın. CHT için akışkan bölgesi
adını da girin. **Doğrula ve dosya planını göster** henüz case'e yazmaz;
**Case dosyalarını oluştur** doğrulanan dosyaları aktarır.

Çıktı `constant/`, CHT'de `constant/<akışkan bölgesi>/` altındadır:
`fgmTable`, termo yardımcı alanlarını içeren `table.npz`, `tableMetadata.json`,
`fgmProperties`, `thermophysicalProperties`, `turbulenceProperties`,
`radiationProperties`. Spray seçilirse ayrıca mekanizmadan NASA7/Sutherland
`fgmCarrierThermo` verileri ve `sprayCloudProperties` üretilir. Gerektiğinde ortak
`constant/g` yazılır. `FGM_CASE_README.txt`, `fgmCaseReport.json` ve
`fgmControlDict.inc`, gerekli kütüphaneleri ve kalan case ayarlarını açıklar.

- Basınç tablo basıncıyla aynı olmalıdır. Zmean/Zseg/c eksenleri 0–1, eta
  ekseni −1–+1 aralığını kapsamalı ve eta=0 içermelidir. C ve entalpi
  normalizasyonu, sonlu/pozitif thermo değerleri ve tür toplamları denetlenir.
- Spray sıvısının adı mekanizma türü/OpenFOAM liquidProperties adıyla eşleşmeli
  ve iki akımlı manifoldun element dengesiyle uyumlu olmalıdır. Örneğin saf
  metan tablosuna metanol püskürtülmesi kabul edilmez. Yerel OpenFOAM sıvı
  modeli seçicisi Windows'ta çalıştırılmaz; solver kurulumunda bulunmalıdır.
- Enjeksiyon varsayılan olarak kapalıdır. Açıldığında kullanıcı debi, süre,
  konum, yön, hız, çap ve sıcaklığı belirler. Standart coneInjection şablonu
  100 parcelsPerInjector ve 3 derece dış açı kullanır; geometriye uygunluğu
  kullanıcı kontrol eder. Termo/transport uyarlaması mevcut NASA7 iki bölgeli
  mekanizmalarla sınırlıdır; desteklenmeyen mekanizma aktarımı durdurur.
- Gaz radyasyonu P1'dir. İki yönlü damlacık radyasyonu gerekli cloud optik
  modelini, G cell örneklemesini ve h/radiation katsayılarını birlikte ayarlar.
  Mevcut tek bölgeli `reactingFGMFoam` radyasyon içermediğinden bu seçenek kapalıdır.
- Mevcut dosyalar varsayılan olarak korunur. Üzerine yazma seçilirse varsayılan
  yedekler `case/fgm-backups/<zaman-kimlik>/` altındadır. İlgisiz case dosyaları
  korunur; yakalanan yazma hatalarında önceki dosyalar geri yüklenir.

`.so` dosyaları `constant` içine kopyalanmaz: bunlar Linux/WSL OpenFOAM
ortamında `openfoam/Allwmake` ile derlenir ve `env.sh` ile bulunur. Üretilen
`fgmControlDict.inc` içindeki libs listesini mevcut controlDict listesiyle
birleştirin. `0`, `system`, mesh, katı thermo özellikleri ve CHT regionProperties
otomatik değiştirilmez; gereken alanlar, duvar koşulları ve solver ayarları
raporda gösterilir. Aktarım tek başına eksiksiz bir mesh/CFD case üretmez.

`baslat.bat` ile GUI'yi açın. Üretim, laminer grafik ve PDF grafik sekmeleri bulunur.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python gui.py
.venv\Scripts\python fgm.py --config config.hot_streams.json --output output/my_fgm
.venv\Scripts\python pdf_table.py output/my_fgm --output output/my_pdf --mean-count 51 --segregations 0,0.01,0.1,0.5,1
.venv\Scripts\python -m unittest test_enthalpy test_numerics test_plotting -v
```

GUI'de **Üzerine yaz** seçeneği hem manifold hem PDF üretiminde mevcut çıktıyı
yenilemenizi sağlar. Komut satırında `--overwrite` kullanın. Kapalıyken mevcut
çıktı korunur ve işlem reddedilir. Hesap geçici alt klasörde tamamlanır; başarılı
olunca üretilen dosyalar değiştirilir, eski fazla alev dosyaları temizlenir.
Hesap başarısızsa önceki tablo korunur. Yayınlama sırasında disk hatası olursa
metadata tamamlanma işareti bulunmayabilir; yeniden üretim gerekir. İlgisiz dosyalar
silinmez. Manifold girdisiyle PDF çıktısı ayrı klasörlerde olmalıdır.
`metadata.json` en son yazılan tamamlanma
işaretidir. `config.example.json` normal ayarlar; `config.quick.json` küçük iş akışı
örneği; `config.hot_streams.json` 350 K yakıt / 600 K oksitleyici örneğidir.

## Giriş sıcaklıkları ve Le=1 alev

GUI yakıt ve oksitleyici giriş sıcaklıklarını ayrı alır. Bileşim dizeleri mol
oranlarıdır. Z, yakıt akımının kütle payıdır. Ağ doğrudan [0,1] üzerinde oluşturulur;
stokiyometrik Zst, phi=1 karışımından Bilger tanımıyla hesaplanır.

h_ad(Z) = Z*h_fuel(T_fuel) + (1-Z)*h_oxidizer(T_oxidizer)

Karışım bileşimi, basıncı ve h_ad kullanılarak HP durumundan alev giriş sıcaklığı
hesaplanır. Sıcaklıkların doğrusal ortalaması kullanılmaz. Cantera FreeFlame ile
her iç Z için bir referans adyabatik alev çözümü denenir; taşınım `unity-Lewis-number` olur.

C = sum(w_i Y_i), c = (C-C_u)/(C_b-C_u). Varsayılan C=Y_CO2+Y_H2O+Y_CO.
C_u ve C_b başarılı referans alevin ilk/son noktalarıdır. Monoton olmayan C ve
sıcaklık artışı 200 K altında kalan alev denemeleri kabul edilmez; boşluklar
aşağıdaki entalpi interpolasyonuyla doldurulur. Normalizasyon Z'ye bağlıdır; c taşınımındaki koordinat
ve difüzyon terimleri solver'da ayrıca ele alınmalıdır.

## Normalize entalpi defekti: eta ∈ [-1,+1]

Fluent'in **Scaled Heat Loss/Gain** ısı kaybı işareti ve sınırları kullanılır:

eta <= 0: h = h_ad + eta*(h_ad-h_min)
eta > 0:  h = h_ad + eta*(h_max-h_ad)
Tmax(Z) = max_c(T_ad(Z,c)) + temperature_rise
h_max(Z,c) = h(Tmax(Z), Y_ad(Z,c))

- eta=0: adyabatik referans.
- eta=-1: minimum entalpi / minimum sıcaklık.
- eta=+1: Tmax(Z), her Z için adyabatik maksimum sıcaklık + kullanıcı artışı.
- `temperature_rise`: GUI’de ısı kazancı sıcaklık artışı [K]; varsayılan 500 K.
  Artış her düğümün sıcaklığına ayrı ayrı eklenmez: aynı Z’nin tüm c düğümleri
  +1 sınırında aynı Tmax(Z) sıcaklığına ulaşır. Saf akımda Tmax=T_akım+artış.
- `defect_number`: uçlar dahil nokta sayısı; en az 3. Varsayılan 11; −1, 0 ve +1 her zaman dahil.
- Örneğin 5 nokta: [-1, -0.5, 0, 0.5, 1]. Çift sayıda nokta istenirse fazladan
  aralık ısı kazancı tarafına ayrılır; girilen toplam nokta sayısı korunur.
- `minimum_temperature=0`: otomatik min(T_fuel,T_oxidizer).
- İstenirse 200 K ile min(T_fuel,T_oxidizer) arasında doğrudan Tmin girilebilir.
  Böylece iki akımın sıcaklığı eşitse bile yanmış gaz o sıcaklığa kadar soğutulur.

Bu uygulamadaki alt sınır **her (Z,c) düğümünün referans bileşiminden** hesaplanır:
h_min(Z,c) = h(Tmin,Y_ad(Z,c)). Minimum entalpi sabit bir J/kg sayısı değildir.
Her eta düğümünde Y korunur ve HP çözümüyle T bulunur. Ardından rho, cp, mu,
lambda, omega_C ve omega_c yeniden hesaplanır. Kaynaklar sıcaklık ve bileşime
göre Cantera'dan alınır; soğuk uçta zorla sıfırlanmaz. Saf akım uçlarında kaynak
sıfır kabul edilir. h_ad=h_min olduğunda negatif eta seviyeleri aynı fiziksel durumdur;
ters dönüşümde eta=0 seçilmelidir, sıfıra bölme yapılmamalıdır.

**Model kapsamı:** Fluent'te belgelenen sabit-bileşimli nonadyabatik tablo
uzantısı esas alınır. Bu, Fluent/Chemkin'in ısı kaybıyla bileşim değişimini de
çözen gelişmiş nonadyabatik alev üreticisinin eşdeğeri değildir. Büyük ısı kaybında
kimyasal sönme, tür relaksasyonu ve kirletici tahminleri için bu ayrım önemlidir.
Buradaki kaynakların düzeltilmiş T,Y üzerinden yeniden hesaplanması uygulamanın
kendi kapanışıdır; Fluent'in tüm iç algoritmalarının birebir kopyası iddia edilmez.

Adyabatik tablonun entalpisi önce h_ad değerine düzeltilir; sonra eta uzantısı
oluşturulur. Entalpi, oluşum entalpilerini içerir; düşük Mach varsayımıyla u²/2
kinetik enerji terimi hariçtir. YAML dosyaları ve alev hızı özgün referans çözümdür;
soğutulmuş tablo durumları yeni yakınsamış uzaysal alev çözümleri değildir.

## PDF integrasyonu

P_F = beta(Z; Zmean,g) delta(c-c_mean) delta(eta-eta_mean)
g = Z_variance/[Zmean*(1-Zmean)]
a = Zmean*(1/g-1), b = (1-Zmean)*(1/g-1)

PDF, ortalama ve varyans Favre ağırlıklıdır. Beta dağılımı parçalı doğrusal
integrandlar üzerinde eksik beta fonksiyonlarıyla entegre edilir. g=0 delta;
g=1 iki saf akımda Bernoulli limitidir. Zmean=0/1 için gerçek varyans sıfırdır.

- Genel skalerler: E_F[q].
- Ortalama yoğunluk: 1/E_F[1/rho].
- Hacimsel kaynak: rho_bar*E_F[omega/rho].
- c ve eta düğümleri korunur; bu eksenlerde integral alınmaz.
- Ortalama Z eksenine referans alev düğümleri eklenir.

**Delta dağılımı normalize eta üzerindedir.** h_min(Z,c) değiştiği için sabit eta,
sabit fiziksel h anlamına gelmez. CFD enerji denklemiyle bağlantı için tabloda
Favre ortalamalı `h_ad_J_kg`, `h_min_J_kg` ve `h_max_J_kg` alanları da saklanır:

eta <= 0: h_mean = h_ad_mean + eta*(h_ad_mean-h_min_mean)
eta > 0: h_mean = h_ad_mean + eta*(h_max_mean-h_ad_mean)

Aynı c ve Zmean/g kesitinde bu bağıntı ters çevrilerek eta bulunabilir.
Sıcaklık ve diğer alanlar doğrudan PDF kapanışıdır; ortalama türlerden hesaplanan
termodinamikle her zaman aynı değildir.

## Z ağı, çözüm denemeleri ve boşlukların tamamlanması

- `z_count`: 0, Zst ve 1 dahil toplam düğüm sayısı; en az 3, varsayılan 31.
- `z_cluster_power`: Zst çevresindeki sıklaşma kuvveti; 1–6, varsayılan 3.
- `flame_timeout`: her alev çözücüsü için süre eşiği, varsayılan 60 s.
  Cantera residual callback çağrılarında denetlenir; sert işletim sistemi zaman
  kesmesi değildir ve çağrılar arasındaki süre nedeniyle aşılabilir.

N−1 aralık iki tarafa yaklaşık eşit paylaştırılır. Solda
Z=Zst*(1−u^p), u:1→0; sağda Z=Zst+(1−Zst)*u^p, u:0→1 kullanılır.
Böylece hem fakir hem zengin tarafta Zst yakınındaki hücreler sıklaşır.
Z=0/1 saf akım sınırlarıdır, alev çözümü denenmez; N−2 iç düğümün **tamamında**
Zst'ye en yakından başlanarak çözüm denenir. Aradaki bir başarısızlık sonraki
noktaların denenmesini engellemez. Yakıt/oksitleyici tanımları geçersizse çalışma durur.

Cantera yakınsama hatası, süre aşımı, sıcaklık artışı <200 K veya monoton olmayan
ilerleme değişkeni başarısız deneme olarak kaydedilir. Bunlar **deneysel
alevlenebilirlik sınırı değildir**. Hiç kabul edilmiş alev yoksa tablo üretilmez;
mevcut çıktılar overwrite seçilmiş olsa bile korunur.

Başarısız Z noktalarında yalnız özgün başarılı çözümler ve saf akımlar ankrajdır:

- Fakir dış bölge: Z=0 ile en fakir başarılı alev.
- Zengin dış bölge: en zengin başarılı alev ile Z=1.
- İki başarılı alev arasındaki boşluk: iki komşu başarılı çözüm.

Her sabit **c ve eta** kesitinde, w=(Z−Z_left)/(Z_right−Z_left) ile Y ve fiziksel h
lineer interpole edilir; ardından T, rho, cp, mu ve lambda HP durumundan yeniden
hesaplanır. Sıcaklık doğrudan interpole edilmez. Hacimsel omega_C bir kapanış olarak
lineer interpole edilir; omega_c=omega_C/(C_b−C_u) yeniden normalize edilir.
C_u/C_b ile h_ad/h_min/h_max da interpole edilir. Bu nedenle interpolasyon
noktalarının +1 üst sıcaklığı, bağımsız olarak Tmax_ad+ΔT'ye sıfırlanmaz;
komşu çözümlerin **entalpi sınırlarından** belirlenir. Alt uç Tmin korunur.

Bu işlem sabit fiziksel h'de Z interpolasyonu değildir: sabit normalize eta'da
fiziksel entalpi de karıştırılır. İnterpole edilen noktalar yeni alev çözümü veya
söndürme modeli sayılmaz. PDF üretimi tüm tamamlanmış Z düğümlerini kullanır.

`flame_attempts.csv` ve metadata içindeki `flame_attempts` her Z için durum,
hata nedeni, süre ve interpolasyon ankrajlarını gösterir: solved, pure_stream,
interpolated. `accepted_Z_range` yalnız kabul edilen hesap aralığıdır. Denge
raporu yalnız gerçekten çözülmüş alevleri içerir; interpolasyon noktalarına
sahte denge kontrolü veya alev hızı atanmaz.

Üretim kullanımından önce Z kapsamı, süre eşiği, alan uzunluğu ve ağ yakınsaması
incelenmelidir. Küçük örnekler doğrulama içindir. Eski phi_min/phi_max/phi_count
ayarları yeni üretim için z_count ile değiştirilmelidir.

## Grafikler

**Adyabatik denge kontrolü** sekmesi, her çözülen Z için taze karışımın HP denge
sıcaklığını alev çıkışındaki ham ve entalpi-düzeltilmiş sıcaklıkla karşılaştırır.
Üst grafik sıcaklıkları, alt grafik işaretli farkları (T_çıkış−T_eq) gösterir;
yatay eksen Z veya phi seçilebilir. Referans yalnız eta=0'dır, saf akım kapanışları
karşılaştırmaya dahil edilmez. Tam yanmış gazın yeterince uzun adyabatik alanda
dengeye yaklaşması beklenir; kod sonucu dengeye zorlayarak farkı gizlemez.
Tolerans max(2 K, %0.1 T_eq) bir tanı eşiğidir; tam kimyasal denge kanıtı değildir.
Sıcaklık farkı varsa alan uzunluğu, ağ ve yavaş türlerin gevşemesi incelenmelidir.

Her manifold üretimi `equilibrium_comparison.csv`, `equilibrium_report.md` ve
`equilibrium_comparison.png` dosyalarını da oluşturur; metadata içinde aynı
sonuçlar bulunur. Eski sonuçlarda bu bilgiler yoksa yeniden üretmek gerekir.

Laminer/PDF grafik sekmesinde “Çıktı klasöründen yükle” veya “NPZ dosyası seç”
kullanın. Üç görünüm: tek eğri, renk haritası ve en fazla sekiz eğrili aile.
Alan ve eksenleri seçin; diğer koordinatları gerçek tablo düğümlerinde sabitleyin.
Eta varsayılan olarak 0'da açılır. Örneğin X=c, Y/aile=eta, Alan=T_K ile soğumayı
karşılaştırabilirsiniz. Araç çubuğu yakınlaştırma, kaydırma ve PNG/SVG/PDF kaydeder.
Renk haritası düğüm merkezli hücrelerdir, ek yumuşatma yoktur.

**Sabit mixture fraction için entalpi karşılaştırması:** Tabloyu yükleyin ve
“Sabit Z’de entalpi karşılaştır” düğmesine basın. Sabit eksenlerden Z (PDF için
Zmean) seçin. X=c, aile ekseni entalpi defekti olur; tüm defekt seviyeleri ayrı
eğrilerle çizilir. PDF için Zseg seçimi de sabit tutulur. Alan kutusundan T_K,
tür kütle kesri veya reaksiyon kaynağı seçebilirsiniz. “Tüm aile eğrileri”
işaretini kaldırırsanız en fazla sekiz eğri gösterilir. Eski J/kg defekt
tabloları da desteklenir; entalpi ekseni olmayan phi-c tablolarında düğme pasiftir.

## Dosya sözleşmesi ve OpenFOAM

Yeni manifold şeması: `fgm-manifold-4`.
`manifold.npz`: Z, c, eta, columns, values[nZ,nc,nEta,nField].
Ayrıca manifold.csv, metadata.json, flame_attempts.csv ve başarılı çözümler
için flame_z*_adiabatic.yaml üretilir.

Yeni PDF şeması: `fgm-pdf-3`.
`table.npz`: Zmean, Zseg, c, eta, columns, values[nZmean,nZseg,nc,nEta,nField].
Ayrıca table.csv, metadata.json ve genel `fgmTable` OpenFOAM sözlüğü üretilir.

- schemaVersion 3, pdfWeighting Favre.
- axisOrder (Zmean Zseg c eta), etaBounds (-1 1).
- eta boyutsuzdur; h_J_kg, h_ad_J_kg, h_min_J_kg ve h_max_J_kg J/kg'dır.
- Tür alanları `Y_` önekiyle seçilmelidir; son üç sütun entalpi referansı ve sınırlarıdır.
- fieldKeys (f000 ...) ile fieldNames aynı sırada eşlenir.
- fields alt sözlüğü her alanı ayrı scalarList olarak saklar.
- Düz indeks: (((iZ*nZseg+iG)*nc+iC)*nEta+iEta).
- En hızlı eksen eta'dır. DimensionSet değerleri okuyucuda atanmalıdır.
- Aralık dışı eta lookup için açık hata/uyarı politikası gerekir.

Bu genel bir sözleşmedir; simpleSprayFGMFoam okuyucusu buna göre geliştirilecektir.
Mevcut solver'a doğrudan uyumluluk iddiası yoktur.

Eski manifold-2 / J/kg defekt tabloları PDF üretici ve grafiklerde desteklenir;
şema 1 çıktısı olarak korunur ve normalize eta ile karıştırılmaz. Eski phi-c
tabloları yalnız grafiklerde açılır. Eski ayar dosyasındaki `enthalpy_defects`
listesi yeniden üretim için `defect_number` ile değiştirilmelidir; sessiz birim
dönüşümü yapılmaz. Eski `temperature` alanı iki giriş sıcaklığına uygulanabilir.

Sonuç dosyaları depoda tutulmaz; yukarıdaki komutlarla yeniden üretilebilir.

## Kaynaklar

- Fluent heat loss/gain tanımı: https://ansyshelp.ansys.com/public/Views/Secured/corp/v252/en/flu_ug/flu_ug_fvdefs.html
- Fluent sabit-bileşim uzantısı ve nonadyabatik alevler: https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_th/flu_th_sec_par_premix_theory.html
- Cantera termodinamik: https://www.cantera.org/stable/python/thermo.html
- OpenFOAM dictionary: https://www.openfoam.com/documentation/user-guide/2-openfoam-cases/2-2-basic-inputoutput-file-format

Eski [-1,0] eta tabloları (manifold-3) desteklenir; +1 tarafı için yeniden üretin.


## Counterflow premixed seçeneği

GUI'de **Alev tipi = counterflow-premixed** seçin. `free` mevcut serbest alev yöntemini korur.
Örnek ayarlar: `config.counterflow.json` (7 Z, K=500 s⁻¹).

```powershell
.\.venv\Scripts\python.exe fgm.py --config config.counterflow.json --output output/counterflow
```

Her Z için solda entalpi ile karıştırılmış taze gaz, sağda aynı taze gazın aynı basınçta
HP denge sıcaklığı ve tür kütle kesirleri uygulanır. Unity Lewis number kullanılır.
Önceki kullanıcı kodundaki bağıntı aynen korunmuştur (L = alan genişliği):

- K_b = 0.5 K sqrt(rho_u/rho_b)
- mdot_u = K L rho_u / 2
- mdot_b = K_b L rho_b / 2

K varsayılan 500 s⁻¹; mdot birimi kg/(m² s). Yoğunluklar ilgili giriş durumlarında hesaplanır.
K, bağıntının giriş parametresidir; çözülen akış alanının ölçülmüş maksimum gerinim hızı değildir.
Giriş hızı counterflow için alev hızı olarak raporlanmaz. İki mdot metadata ve denge CSV'sinde yer alır.

Z=0 ve Z=1 dahil her Z için counterflow çözümü denenir. Sıcaklık artışına göre 200 K elemesi
bu modda uygulanmaz. Sabit bileşimli ve ilerleme farkı sıfıra yakın çözümler için c yönünde
aynı termodinamik durum tekrarlanır ve kaynak sıfırlanır. Saf uçlarda c tanımsızsa taze saf
akım tabloya konur; çözülen uzaysal profil YAML içinde ayrıca korunur. Başarısız noktalar,
en yakın başarılı profil ile bir kez daha denenir (her denemenin kendi süre sınırı vardır). Yakınsama veya tek değerli ilerleme
koordinatı başarısızlığı gerçek çözüm olarak gösterilmez: iç noktalar önceki Y,h interpolasyonuyla,
başarısız saf uç noktalar saf akım durumu ile tamamlanır. Ayrıntılar `flame_attempts.csv` içindedir.
Her Z'de tablo bulunması, her Z'de yakınsamış veya kendi kendine yanan bir alev bulunduğu anlamına gelmez.

Sağdaki denge sıcaklığı sınır koşuludur. Denge grafiği ve raporu bu modda **dayatılmış ürün girişi
kontrolü** olarak okunmalıdır. Entalpi düzeltmesi ve η∈[-1,1] uzatması önceki yöntemle yapılır;
ısı kaybı/kazancı seviyelerinde ayrı counterflow çözümü yapılmaz.


## OpenFOAM reactingFGMFoam

Fluent EWT yaklaşımını temel alan iki katmanlı türbülans ve hız/ısıl duvar
uygulaması için [enhanced wall treatment kütüphanesi](openfoam/src/fgmEnhancedWallTreatment/README.md)
ve [ısıtılmış kanal tutorial'ı](openfoam/tutorials/enhancedWallTreatment/README.md) eklendi.

OpenFOAM v2412 için solver, yanma/thermo kütüphaneleri ve saf metan tablosu kullanan
Sandia D tutorial’ı `openfoam/` klasöründedir. Derleme, tablo hazırlığı, model
varsayımları ve çalıştırma adımları için [OpenFOAM açıklamasına](openfoam/README.md) bakın.

SIMPLE tabanlı sprey seçeneği: [simpleSprayFGMFOAM ve fgmLagrangian](openfoam/src/fgmLagrangian/README.md).

Geçici sprey seçeneği: [sprayFGMFoam / Aachen bomb FGM](openfoam/tutorials/aachenBombFGM/README.md).


## Paralel üretim ve CPU sınırı

GUI'deki **Kullanılacak CPU İşlemci Sayısı** hem laminer manifold hem PDF üretiminde kullanılır.
Varsayılan `10` değeridir; `1` tek çalışan, örneğin `8` en fazla sekiz çalışan kullanır.
Sayı, mevcut mantıksal CPU ve iş sayısıyla sınırlanır (Windows'ta ayrıca en fazla 61).
Ayar JSON dosyasındaki `max_cpu` alanıyla kaydedilir.

```powershell
.venv\Scripts\python.exe fgm.py --config config.counterflow.json --output output/parallel_fgm --max-cpu 8
.venv\Scripts\python.exe pdf_table.py output/parallel_fgm --output output/parallel_pdf --max-cpu 8
```

FGM ilk Z denemelerini paralel çözer. Komşu alev profilinden yeniden denemeler,
entalpi ile tamamlama ve dosya yazımı sıralıdır. PDF hesabı Zmean noktalarını
paralel işler; salt okunur integrand dizisini aynı süreçte iş parçacıkları paylaşır.
PDF hesabı Windows süreç kuyruğu kullanmaz; bekleyen blok sayısı çalışan sayısıyla sınırlıdır.
PDF toplamaları doğrudan NumPy indirgemesiyle yapılır ve iç içe BLAS iş parçacıkları açılmaz.
Alev işçilerinde sayısal kütüphane iş parçacıkları bire sınırlandırılır.
Alev çözücü başına bellek gerektiğinden büyük mekanizmalarda CPU sayısını RAM'e göre seçin.
Sonuçlar Z sırasıyla birleştirilir; süre sınırına çok yakın çözümler sistem yükünden etkilenebilir.
GUI'nin Durdur düğmesi alt işlemleri de kapatır. Zorla durdurma gizli geçici çalışma
klasörü bırakabilir; daha önce tamamlanmış tablolar korunur.
Python API'sini bir betikten çağırırken Windows spawn gereği çağrıları
`if __name__ == '__main__':` koruması içine alın.


## Python kurmadan Windows kurulumu

`release/FGMStudio-1.0.1-Setup-x64.exe` kurulum dosyasını çalıştırın.
Windows 10/11 x64 için hazırlanmıştır; yönetici parolası ve internet bağlantısı
istemez. Python ve bilimsel hesaplama/grafik bağımlılıkları pakete dahildir.
Masaüstü veya Başlat menüsündeki **FGM Studio** simgesi programı açar.
Sonuçlar varsayılan olarak `%LOCALAPPDATA%\FGM Studio\output` klasörüne yazılır.
Derleme ve paket ayrıntıları: [packaging/README.md](packaging/README.md).

GUI’de **Dosya seç…** ile Cantera YAML mekanizmasını seçebilirsiniz. Minimum sıcaklık otomatik modda iki giriş sıcaklığının küçüğünü gösterir ve girişler değiştiğinde güncellenir. **Manuel minimum sıcaklık** seçeneği alanı düzenlemeye açar. Otomatik mod JSON ayarlarında `minimum_temperature: 0` ile saklanır; eski ayar dosyaları desteklenir.


## MiChem: entalpiyi koruyan gerinimli premixed alev çözücüsü (`strained-premixed`)

Çözücünün adı 22 Aralık 2026 itibarıyla MiChem'dir. Dosya (`laminar_flame.py`), sınıf
(`StrainedPremixedFlame`) ve ayar anahtarı (`strained-premixed`) kayıtlı proje ve tablolar
açılabilsin diye değişmedi.

`laminar_flame.py` kendi 1B alev çözücümüzdür; Cantera yalnız termodinamik, kinetik ve
taşınım özelliklerini verir. `flame_type: "strained-premixed"` ile seçilir, gerinim hızı
`counterflow_k` alanından okunur (K = taze gazda −du/dx, eksenel simetrik durma noktası akışı).

- Taze karışım kendi HP denge ürünlerine karşı akar. Birim Lewis sayısı ve iki girişte eşit
  toplam entalpi ile entalpi denkleminin kesin çözümü h = h_giriş olduğundan sıcaklık her ağ
  noktasında h(T, Y) = h_giriş cebirsel koşulundan bulunur. Ayrıklaştırılmış bir sıcaklık
  denklemi çözülmediği için entalpi ağa bağlı olarak sapmaz.
- Alev x = 0 noktasına sabitlenir, o noktadaki kütle akısı özdeğerdir. Alev ağ üzerinde
  yürümez ve girişe yapışmaz.
- Girişler alevden / durma düzleminden 30 difüzyon uzunluğu ötededir. Ön ısıtılmış ve düşük
  sıcaklık kimyası olan karışımlarda taze gaz kendi kendine tepkidiğinden bu uzunluk tanımın
  parçasıdır (`inlet_peclet`).
- Newton yakınsamazsa sözde zaman adımına geçilir; yine olmazsa başlangıç profili ve tolerans
  değiştirilerek yeniden denenir. Çözülemeyen Z olursa tablo yazılmaz, komşu alevden doldurma yoktur.

Ölçüm (4 çekirdek): Yao2017 SK54, n-dodekan, hava 713 K, yakıt 300 K, 16,4 bar, K = 500 1/s,
50 Z düğümü: 48 iç alevin tamamı çözüldü, toplam 278 s, alev ızgarasında en büyük
|h − h_giriş| 1,7e-9 J/kg. CH4/hava 1 atm φ = 1, K = 20 1/s: tüketim hızı 0,2899 m/s, Cantera
birim Lewis serbest alev 0,2879 m/s; Cantera serbest alevinde entalpi sapması 3441 J/kg.

### Paralel çalışma

- Manifoldda her alev ayrı süreçte çözülür. Alev sayısı çekirdek sayısından azsa boşta kalan
  çekirdekler tek alevin içinde kullanılır (`StrainedPremixedFlame(..., workers=N)`): Jacobian
  sütunları ve nokta bazlı özellik hesabı işçi süreçlere dağıtılır. Cantera Python kilidini
  bırakmadığı için iş parçacığı değil süreç kullanılır; süreçler Windows'taki gibi `spawn` ile açılır.
- Her sütun ve her nokta hangi süreçte hesaplanırsa hesaplansın aynı işlemlerle hesaplandığından
  sonuç seri çözümle bit düzeyinde aynıdır.
- Ölçüm (bulut, 4 çekirdek, SK54 16,4 bar): stokiyometrik tek alev 1/2/4 işçi ile 19,2 / 15,5 / 12,2 s.
  Kalan süre bant LU ayrıştırması ve çözümüdür (LAPACK, seri). 50 düğümlü manifold 1/2/4 çekirdekte
  993 / 503 / 268 s, üç tablo birbirinin aynısı.

# MiHAD Studio 0.1

Yeni arayüz, aynı bilgisayardaki MiHAD Corrected, OpenFOAM v2106 ve Workbench bileşenlerini kullanır. Kaynakları, başlatıcıları ve testleri bu klasördedir. Mevcut Workbench için kurulum, kayıt defteri değişikliği veya kaynak dosyası güncellemesi gerektirmez.

## Açılış ve proje

1. **Workbench_Studio.bat** ile Workbench’i başlatın. Sol üstte **MiHAD Studio aç** ve menüde **Studio** görünür. Tek başına düzenleyici için **Studio.bat** kullanılabilir.
2. Araç kutusundaki **MiHAD Studio • Analiz** girişine çift tıklayın. Geometri, Ağ, Kurulum, Çözüm ve Sonuçlar hücreleri eklenir. Bir ağ zaten mevcutsa **MiHAD Studio • CFD** ile üç hücreli sistem kurabilirsiniz.
3. Ağı hazırladıktan sonra Studio sisteminin Kurulum hücresini açın. **Save for designLoop** ile vaka ayarlarını Workbench’e aktarın. Standart **MiHAD** öğesi kendi arayüzünü açar. Çözüm hücresinin işlemci seçimi Workbench tarafından iletilir. Ayrı editör oturumunda Çözüm sekmesindeki İşlemci ayarı kullanılır.
4. **Ctrl+K** ile sayfa veya komut arayın. **Panel** düğmesi sağdaki denetim panelini gizler ve açar. Sınırlar sekmesinde aynı tipte satırları seçip örneğin `2*15 g/s`, `25 °C` veya `1,2 bar` girin. Birim, ifadenin tamamına uygulanır. Önizleme SI birimindedir.
5. **Fizik** sekmesinde bir `table.npz` seçin. Tablo karşılaştırması ayrı bir incelemedir. Tabloyu vakaya kopyalamaz. Basınç ve mekanizma adı için tablonun yanındaki `tableMetadata.json` veya `metadata.json` kullanılır. Mekanizma içeriğinin aynı olduğu dosya adından doğrulanamaz.
6. **Ön kontrol** sonuçlarına çift tıklayarak ilgili sayfaya gidin. **Çözüm** sekmesi son kalıntıları ve son 12 sayısal uyarıyı gösterir. JSON raporunda model, kontroller, işlemci sayıları, son çözüm değerleri ve seçili tablo incelemesi bulunur. Bu dosya bir OpenFOAM yeniden başlatma dosyası değildir.

## Yalıtım

- Studio başlatıcısı yeni bir Workbench süreci oluşturur. Açık oturumlara veya özgün başlatıcıya ekleme yapmaz. Araç kutusu seçenekleri ve editör yönlendirmesi sadece yeni süreçte bellekte tanımlanır. Otomatik bileşen eşitlemesini ve MCP köprülerini bu süreçte başlatmaz. Tercihler ve geçici çıktılar yerel `var` klasöründedir.
- Standart analiz ve bileşen kimlikleri korunur. Projede Studio sistemlerinin kimlikleri `options.mihad_studio_systems_v1` listesinde tutulur. Özgün başlatıcı Studio yönlendirmesini kullanmaz. Ortak kullanılan hücrenin sahibi hangi sistemse editörü o sistem belirler.
- Python için ilk tercih Workbench .venv ortamıdır. Başlatılamazsa aynı Workbench kurulum paketindeki Python 3.11 ve son seçenek olarak yerel CFDCADPrep 0.5 çalışma zamanı denenir. Paketler Workbench .venv dizininden yüklenir. Bu bilgisayarda başlatıcı testinden geçen ortam Workbench kurulum paketindeki Python 3.11.18 oldu.
- Mevcut vaka açıldığında ana uygulamanın olağan kayıt, çözüm ve oturum davranışları geçerlidir. İlk denemede yeni bir proje önerilir. Aynı vakayı iki oturumda aynı anda kaydetmeyin.
- Ek ön kontroller Studio içinden yazma, başlatma ve hesaplama için uygulanır. Workbench’in bağımsız toplu iş motorunda ve dışarıdan çağrılan çözücüde bu ek kurallar çalışmaz.

## Geliştirme ve doğrulama planı

| Adım | Bu sürümde çalışan bölüm | Sonraki kabul ölçütü |
|---|---|---|
| GUI-001 | Ayrı Workbench araçları, beş ve üç hücreli sistemler | Eski projeler, çoğaltma ve paylaşım için kapsamlı sürüm uyumluluğu |
| GUI-002 | Mevcut vaka kontrolü, desteklenmeyen SIMPLEC/FGM ve aktarılmayan model engelleri | Çözücü ve model uyumluluğunun tüm yazılan sözlüklerle karşılaştırılması |
| GUI-003 | Standart vaka modeli, Workbench kaydetme ve okuma, JSON raporu | Şema sürüm geçişleri ve bağımsız çözücü bağdaştırıcısı |
| GUI-004 | Toplu sınır değişikliklerinde 50 adım geri alma ve atomik rapor yazımı | Tüm modelde işlem geçmişi ve yarım kalan kayıttan kurtarma |
| GUI-005 | Dört fiziksel boyutta birim dönüşümü ve basit aritmetik | Birim denetiminin tüm giriş alanlarına yayılması |
| GUI-006 | Türkçe komut arama, başlangıç sayfası ve ayrılabilir panel | Yüksek DPI, çok ekran, erişilebilirlik ve tam dil bütünlüğü |
| GUI-007 | Mesh vurgulama, VTK hücre verisi ve ağırlıklı nokta örnekleme | Büyük swirler ağında seçme, LOD, grafik belleği ve gecikme ölçümü |
| GUI-008 | Sınır filtreleme, aynı türde çoklu düzenleme ve SI önizleme | Çok bölgeli eşleme ve yeniden ağ üretimi sonrası eşleme denetimi |
| GUI-009 | Dört eksenli PDF tablosu denetimi, sprey kontrolü ve CHT bölge taraması | Gerçek n-dodecane SK54 tablosu, ayrı 5D biçimi, CHT arayüz eşleme ve çok bölgeli yazım |
| GUI-010 | Çözüm paneli, kalıntı ve hata takibi, işlemci bilgisi ve rapor | Gerçek MPI, kesinti sonrası bağlanma, HPC ve uzun süreli yük testleri |

## Tekrar üretilebilir testler

`verify.py --host` ve `verify.py` komutları Workbench ile uyumlu Python 3.11 altında ayrı ayrı çalışır. Testler geçici proje, sentetik tablo ve 160 hücreli laminer kanal kullanır. Kurulum, Çözüm ve izleme süreç çağrıları testte yakalanır. Kaydetme ve Workbench motoruyla geri okuma gerçek dosyalar üzerinden geçici klasörde sınanır. Gerçek blockMesh ve simpleFoam ayrı süreçlerde çalıştırılır. Üç iterasyonluk günlük arayüz ayrıştırıcısına aktarılır. Bu bir yazılım testi olup fiziksel yakınsama ölçütü değildir.

Her iki BAT dosyası da `QT_QPA_PLATFORM=offscreen` ortamında `--boot-check` ile ayrı ayrı sınanabilir. Pencereler denetimden sonra kapanır. Bu kipte Windows görev çubuğu simgesi için geçersiz pencere tutamacı uyarısı beklenebilir. Gerçek ekran sürücüsü, 3B fare etkileşimi ve Windows görev çubuğu bu testin kapsamı dışındadır.

Test listeleri, açılış sonuçları ve gerçek Qt pencere görüntüleri `evidence` altındadır. Başlangıç ve bitiş arasında içeriği farklı bulunan mevcut dosyalar `source-comparison.json` içinde listelenir. Özet karşılaştırması değişikliğin kime ait olduğunu belirlemez.

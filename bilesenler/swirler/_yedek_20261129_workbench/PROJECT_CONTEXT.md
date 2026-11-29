# Radial-Radial Swirler CAD — kalıcı proje bağlamı

## Referans ve amaç

- Kaynak: https://github.com/hturkeri/swirlerDesignWorkbench, dal: `radial-swirler-cad`.
- İncelenen başlangıç commit'i: `eb5c10e955928b79fe590fa9d10566fa5b434630`; bağlam tarihi: 2026-11-07.
- Aktif proje: `C:\Users\hasret\Downloads\CADDesign\radial-swirler-cad`. Üst klasörde ayrıca eski bir uygulama kopyası vardır; değişiklikler klonlanan projede yapılmalıdır.
- Amaç: gaz türbini yanma odası swirl cup / radial-radial swirler için literatür temelli ön boyutlandırma, parametrik katı CAD, teknik resim ve CFD geometrisi hazırlama.
- Masaüstü mühendislik aracı; Python, PyQt5, VTK, NumPy, Matplotlib ve cadquery-ocp/OpenCASCADE kullanır. Giriş noktası `app.py`.

## Mühendislik yöntemi ve değişmezler

- Uzunluk mm, açı derece; +X akış yönü, x=0 primer kanat ön yüzü. r=sqrt(y²+z²). Dönüş +1 aşağı akımdan bakışta CCW, -1 CW. Kanat çıkış açısı radyale göredir.
- `swirler/params.py`: ParamSpec, SPECS, GROUPS, varsayılanlar, sınırlar, birimler, ipuçları, JSON. Parametre paneli buradan otomatik üretilir; yeni parametreler aynı kaynağa eklenir.
- `swirler/design.py`: OCC'den bağımsız hesaplar, istasyonlar, ortak meridyen profilleri ve kontroller. 2B çizim ve 3B model aynı profil tanımını kullanır.
- Zarf dış meridyen profilin eksen etrafında döndürülmesiyle oluşur. İç akış venturi/sekonder kanal/kap/flare ve kanat halkalarının boşluklarından oluşur. Donanım = zarf − iç akış. Donanım ve iç akış tamamlayıcıdır; V_donanım + V_akış = V_zarf kontrolü korunur.
- CFD alanı plenum, iç akış ve yanma odasının birleşimi; donanım/nozul gibi engeller çıkarılır. Donanım, nozul, liner, iç akış ve CFD alanı ayrı gövdelerdir.
- Kanat türleri: düz, kavisli, dikdörtgen kanal, dairesel delik. Venturi çan ağzı/konik giriş, boğaz, diverjan ve dudak; kap/flare ve ayrı köşe yuvarlatmaları parametriktir.
- Ön boyutlandırma: düz/kavisli A=N*b*(2πRi/N*cosα−t); slot A=N*b*w; delik A=N*πd²/4. Debi m_dot=Cd*A*sqrt(2ρΔP). Lefebvre kayıp bağıntısıyla karşılaştırma sunulur.
- Geometrik swirl S=Ae*Ri*sinα/(A_boğaz*Re); kütle ağırlıklı mutlak toplam ve işaretli net açısal momentum ayrı değerlendirilir. Hesaplar sıkıştırılamaz yaklaşım ve ideal hız profili varsayımlarına dayanır.
- Literatür ön ayarları yaklaşık yeniden kurgulanmış başlangıç geometrileridir. Kaynaklar `literature.py`, hazır tasarımlar `presets.py` içinde tutulur.
- Geometrik hatalar, uyarılar ve bilgi mesajları ayrıdır. Geometrik hata varken yeni 3B model oluşturulmaz. Geçerli katı, hacim, katı sayısı ve oluşturma süresi raporlanır.
- Uygulama hacim ağı üretmez; harici ağ üreticisine CAD veya yamalara ayrılmış yüzey verir.

## GUI stili ve düzeni

- Türkçe, yoğun ama işlev odaklı yerel masaüstü arayüz. Qt Fusion stili, yüksek DPI desteği; özel web arayüzü veya kapsamlı özel tema yoktur.
- Başlangıç pencere boyutu 1600×960. Yatay, yeniden boyutlandırılabilir üç panel: sol parametreler (~390), orta görünümler (~760), sağ sonuçlar (~470). Sol minimum 360, sağ minimum 430 piksel.
- Sol üst: literatür ön ayarı, Uygula, açıklama; altında dokuz QToolBox grubu ve kaydırılabilir formlar. Altında kalın 3B modeli oluştur (F5) düğmesi ve varsayılan açık otomatik güncelleme.
- Gruplar: primer, sekonder, venturi, gövde/flare, köşe yuvarlatmaları, yakıt nozulu, çalışma koşulları, CFD alanı/çıktı, yanma odası jetleri.
- Girişler veri tipine göre checkbox, combobox, integer/decimal spinbox; birimler alan üzerinde, aralık ve literatür açıklamaları tooltip içinde. Seçime bağlı ilgisiz alanlar devre dışıdır.
- Orta sekmelerin sırası: 3B model, Teknik resim, Meridyen kesit, Kanat kaskadı, Yanma odası, Literatür.
- Sağ: Büyüklük/Değer/Birim sütunlu gruplu ağaç; altında Kontroller. Hata kırmızı #b3261e, uyarı turuncu #b06000, bilgi mavi #2b5fa8, başarı yeşil. Grup açılma durumları korunur.
- Sabit görünüm araç çubuğu, gövde görünürlükleri, yarım kesit, kenarlar ve standart kamera görünümleri; alt durum çubuğunda ilerleme ve model bilgisi.
- VTK trackball kamera ve eksen işaretçisi. Arka plan gradyanı RGB (0.80,0.84,0.90) → (0.97,0.97,0.98).
- Donanım gri metal (0.72,0.74,0.78), nozul bronz (0.85,0.52,0.18), liner sıcak metal (0.78,0.66,0.50); iç akış ve CFD mavi (0.25,0.55,0.95), opaklıkları 0.35/0.18. Başlangıç görünürlüğü donanım ve nozul. Kenar çizgileri açıktır.

## İş akışı ve etkileşim davranışı

1. Ön ayar seç/Uygula, varsayılanlarla başla veya JSON tasarım aç.
2. Gruplu parametreleri düzenle; hesap, sonuç ve 2B görünümler 120 ms zamanlayıcıyla güncellenir.
3. Otomatik güncelleme açıksa 700 ms bekleme sonrası CAD üretimi tetiklenir; kullanıcı F5 ile de başlatabilir. İlk model açılıştan 200 ms sonra istenir.
4. CAD ve görüntü üçgenleme BuildWorker/QThread içinde çalışır; arayüz ilerleme sinyalleriyle güncellenir. Çalışma sürerken en son bekleyen iş tutulur.
5. Parametre değişimi modeli kirli işaretler; eski modelin bilgileri güncelmiş gibi sunulmaz. Yarım kesit mümkünse mevcut modelden yeniden üçgenlenir. Kamera ilk yüklemede ayarlanır; sonraki güncellemelerde kullanıcı görünümü korunur.
6. Sonuçlar ve kontroller incelenir; 3B/2B/teknik resim üzerinden tasarım değerlendirilir ve yinelenir.
7. Parametre JSON, metin raporu, ekran görüntüsü, 2B çizimler veya seçili gövdelerin CAD dosyaları dışa aktarılır. Dışa aktarım öncesi güncel model sağlanır.

## Çıktılar ve modül haritası

- `geometry.py`: OCC katı üretim, boolean, kesit, üçgenleme, yüzey sınıflandırma. `occ_compat.py`: OCP sürüm uyumluluğu.
- `export.py`: isimli STEP AP214, IGES, STL, BREP; OpenFOAM yüzey paketi ve README/locationInMesh bilgileri.
- OpenFOAM yamaları: inlet/outlet/wall_swirler/wall_plenum/wall_chamber/wall_nozzle; yapılandırmaya göre inlet_primary/inlet_secondary.
- `drawing.py` + `gui/drawing_tab.py`: üç sayfalık A3 teknik resim; kesitler, ölçüler, toleranslar, notlar, antet. PDF, sayfa başına DXF R12, SVG/PNG. Mevcut tolerans ve imalat notları ön boyutlandırma önerileridir.
- `jets.py`: yanma odası jet geometrisi, momentum oranı J, penetrasyon Y_max, Holdeman C ve kontroller.
- `gui/main_window.py`: akış ve işçi yönetimi; `param_panel.py`: veri tanımlı giriş; `viewer3d.py`/`vtk_utils.py`: görünüm; `plots2d.py`: ortak tasarımdan çizimler; `results_panel.py`: rapor.
- `tools/build_cli.py`: GUI'siz ön ayar/JSON/parametre değiştirme, CAD/OpenFOAM/çizim çıktıları ve parametre taraması CSV.
- `tests/test_core.py`: geometri geçerliliği, tamamlayıcı hacimler, Pappus, STEP gidiş-dönüş vb.; `tests/test_drawing.py`: çizim ve çıktı kontrolleri. Değişen davranışa uygun kontroller seçilir.

## Yerel çalıştırma bağlamı

- 2026-11-07 tarihinde üst klasördeki mevcut `.venv` ortamında PyQt5, VTK, OCP, NumPy ve Matplotlib importları doğrulandı; klonlanan uygulama bu ortamla başlatıldı.
- Kullanılan yorumlayıcı: `C:\Users\hasret\Downloads\CADDesign\.venv\Scripts\pythonw.exe`; çalışma klasörü klonlanan proje, argüman `app.py`.
- Klonun kendi `.venv` ortamı henüz kurulmadı. `run_windows.bat` normalde yerel ortam kurar ve ardından açar. Mevcut ortam Microsoft Store Python 3.11.9 tabanlıdır; kısıtlı işlem erişiminde çalıştırma başarısız görünürken normal masaüstü erişiminde başarılı oldu.
- Bu belge kaynak kodu incelemesinden hazırlanmıştır; tüm GUI ekranlarının görsel denetimi veya testlerin çalıştırılması yapıldığı anlamına gelmez. Ayrıntılar için README ve kaynak dosyaları referans alınır.

## Sonraki geliştirmelerde temel tercih

Kullanıcı farklı bir yön istemedikçe mühendislik modeli, birimler/yönler, tek parametre kaynağı, ortak 2B/3B profil, Türkçe Fusion arayüz, üç panelli düzen, gövde renkleri, ön ayar → parametre → hesap/kontrol → CAD → çıktı akışı ve arka planda üretim yaklaşımı korunur. Yeni istek bunlarla çelişirse kapsam kullanıcı isteğine göre belirlenir ve değişen bağlam buraya işlenir.

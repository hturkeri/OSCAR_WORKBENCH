# MiHAD (Milli Hesaplamalı Akışkanlar Dinamiği Yazılımı): Kullanım Kılavuzu

MiHAD Workbench, ANSYS Workbench'teki proje şemasına benzer bir arayüzle analiz zincirini yönetir. Zincir şöyledir: persistCAD ile geometri, MiHAD Mesher ile ağ, MiHAD (Corrected) / OpenFOAM ile çözüm. Her adım bir **hücre** olarak şemada görünür. Hücreler **sistem** adı verilen bloklarda toplanır ve **bağlantılarla** birbirine bağlanır. Bağlantı yöntemlerinin ayrıntısı için [BAGLANTI_YONTEMLERI.md](BAGLANTI_YONTEMLERI.md) belgesine bakın.

![Ana pencere](shots/01_ana_pencere.png)

Ana pencerede dört bölge vardır:

- **Araç Kutusu** (sol): Sistem şablonları. Şemaya sürükleyerek ya da çift tıklayarak sistem eklersiniz.
- **Proje Şeması** (orta): Sistemler, hücreler ve bağlantılar. Ayrıca **Parametre Kümesi** ve DOE / Optimizasyon sekmeleri burada açılır.
- **Özellikler** (sağ): Seçili hücrenin, sistemin veya bağlantının ayarları ve çıktıları.
- **Mesajlar / İlerleme** (alt): Güncelleme günlüğü ve hücre bazında ilerleme.

---

## 1. Kurulum

**Gereksinimler**

- Windows 10 (hedef platform).
- Python 3.11 veya üzeri.
- PySide6 6.5 veya üzeri.
- Bileşen yazılımları Workbench klasörünün içindeki `bilesenler\` klasöründe gelir (bkz. 1.1 Gömülü bileşenler).
  Ayrıca kurulması gereken tek şey persistCAD'in çalışma zamanıdır: MSYS2 CLANG64 (`%USERPROFILE%\msys64\clang64\bin`,
  Qt6 ve OpenCASCADE DLL'leri).

**Kurulum adımları**

1. Proje klasöründeki `install_windows.bat` dosyasını çalıştırın. Gerekli Python paketlerini (PySide6 dahil) kurar.
   MiHAD Mesher arayüzünün ihtiyaç duyduğu PyQt5 ve vtk de aynı ortama kurulur.
2. Uygulamayı `run_windows.bat` ile başlatın.

Elle kurmak isterseniz:

```
python -m pip install PySide6
python run_workbench.py
```

### 1.1 Gömülü bileşenler

Bileşen yazılımları Workbench klasörünün içindedir:

```
bilesenler\persistcad\bin\       persistcad.exe, persistcad_runner.exe, pc_mkapp.exe, ... (share\ klasörüne göreli bakar)
bilesenler\polymesher\           polyMesher.exe, gmsh-5.0.dll, polymesher_gui.py, pmgui\, scdoc_cad\ ...
bilesenler\mihad_corrected\      GUI\run_foamstudio.py, openfoam\ ... (etkin CFD çözücüsü)
bilesenler\oscar\                emekli MiHAD CFD: eski projeler ve ortak dosyalar
```

**Etkin tek CFD çözücüsü MiHAD Corrected'dır**; Araç Kutusu'nda "MiHAD" ve "Akış Analizi (MiHAD)" olarak görünür. MiHAD CFD
(OSCAR) ve OSCAR Private emeklidir: yeni sistem olarak sunulmaz, MCP `add_system` bunları reddeder. Bu çözücülerle
yapılmış projeler açılır, düzenlenir ve güncellenir; şemada başlıkları "Emekli" ile başlar.

- Seçenekler'deki varsayılan dizinler bu klasörlerdir. Eski sürümlerin varsayılan dış yolları
  (`Downloads\designLoop\components\persistcad`, `Downloads\Claude_Mesher_BL`, `Downloads\designLoop\components\solver`)
  ya da boş değerler kayıtlıysa açılışta otomatik olarak gömülü klasörlere çevrilir. Bilerek seçtiğiniz başka bir yol
  korunur. **Varsayılana dön** düğmesi gömülü klasörleri yeniden seçer.
- persistCAD exe'leri MSYS2 CLANG64 DLL'lerine bağlıdır. Workbench çalıştırırken `%USERPROFILE%\msys64\clang64\bin`
  klasörünü PATH'e ekler. Bu klasör yoksa anlaşılır bir hata verir. Farklı bir konum için Ek seçenekler'e
  `{"msys_dir": "D:\\msys64"}` yazın.
- MiHAD Mesher arayüzü varsayılan olarak Workbench'in kendi Python ortamında açılır (PyQt5 ve vtk kuruluysa). Bunlar
  yoksa sırasıyla `bilesenler\polymesher\.venv` ve `Downloads\Claude_Mesher_BL\.venv` denenir. Hiçbiri yoksa
  `install_windows.bat` dosyasını çalıştırın.
- MiHAD CFD arayüzü, kendi Python ortamı yoksa Workbench ortamında açılır (PySide6, vtk ve pyvista kuruluysa).
- Bileşenleri özgün klasörlerinden yenilemek için `bilesenler\bilesenleri_guncelle.bat` dosyasını kullanın (bkz.
  `bilesenler\OKUBENI.md`).
- **persistCAD'i depodaki kaynaktan derlemek** (ör. yeni bir persistCAD özelliği geldiğinde): **Araçlar > Bileşenleri
  Derle ve Güncelle**. Dış eşitleme kapalıyken (varsayılan) gömülü kaynak `bilesenler\persistcad` MSYS2 CLANG64 ile
  `bilesenler\persistcad\build-clang64\` içine derlenir, exe'ler (ve değişen DLL'ler) `bin\`'e kurulur; kaynak
  değişmedikçe yeniden derlenmez (`bin\.pc_build_stamp.json`). Aynı iş Workbench dışından:
  `bilesenler\persistcad\scripts\windows\derle_ve_kur.bat` (çift tık). MSYS2 yoksa önce aynı klasördeki
  `1_kurulum.bat`. İlk derleme 10-30 dk sürer; persistCAD pencereleri kapalı olmalıdır.

---

## 2. Seçenekler

**Araçlar ▸ Seçenekler…** menüsünde bileşen araçlarının yollarını ve çalışma seçeneklerini ayarlarsınız. **Varsayılana dön** düğmesi bu alanları ilk değerlerine (gömülü bileşen klasörlerine) döndürür.

| Alan | Varsayılan | Açıklama |
|---|---|---|
| persistCAD dizini | `bilesenler\persistcad` | Exe'ler önce `bin\`, sonra eski düzendeki `build-clang64\bin\` altında aranır. |
| MiHAD Mesher dizini | `bilesenler\polymesher` | `polyMesher.exe` ve `polymesher_gui.py` bu dizindedir. |
| MiHAD CFD dizini (emekli; eski projeler) | `bilesenler\oscar` | Yalnız emekli MiHAD CFD hücreleri kullanır. MiHAD Corrected her zaman `bilesenler\mihad_corrected` klasöründen çalışır. |
| MiHAD Mesher arayüzü Python | Boş (otomatik) | Boşsa Workbench ortamı (PyQt5 ve vtk), sonra `.venv` klasörleri denenir. |
| MiHAD CFD Python | `python` | MiHAD CFD'yi çalıştıran Python. |
| İşlemci sayısı | 1 | Çözücü için paralel işlemci sayısı. |
| Tasarım noktası dosyalarını sakla | Açık | Kapalıyken, saklanmayan tasarım noktalarının dosyaları silinir. |
| `foam_root` | Boş | Boşsa sırasıyla `<solver_dir>\openfoam`, `<solver_dir>\runtime\windows` ve `<solver_dir>\..\openfoam` aranır. Ortam değişkeni `FOAMSTUDIO_FOAM_ROOT` de kullanılır. |
| `paraview_exe` | Boş | Boşsa PATH'teki `paraview` aranır. |
| Ek seçenekler (JSON) | `{}` | Motorlara özgü ek ayarlar. |

Dikkat: `foam_root` ve `paraview_exe` alanları etiketsiz, anahtar adlarıyla görünür.

**Ayar dosyası.** Windows'ta `%APPDATA%\MTAGWorkbench\settings.json` kullanılır. `MTAGWB_SETTINGS` ortam değişkeni başka bir dosya gösterebilir. Dosya okunamazsa varsayılanlar kullanılır.

**Birimler menüsü.** SI, SI-mm (varsayılan), Metrik ve ABD birimleri yalnızca görüntü tercihidir. Hesaplar ve kayıtlı değerler değişmez.

---

## 3. İlk proje: adım adım

Bu örnek bir boru akışı analizini baştan sona anlatır.

1. **Dosya ▸ Yeni** (Ctrl+N) ile yeni proje açın.
2. Araç Kutusu'nda **Analiz Sistemleri ▸ Akış Analizi (MiHAD)** öğesini şemaya sürükleyin. Sistem A oluşur: A1 Geometri, A2 Ağ, A3 Kurulum, A4 Çözüm, A5 Sonuçlar.
3. **Geometri (A1)** hücresine çift tıklayın. Hücrenin henüz belgesi yoksa hücre dizininde boş bir `geometri.pcad` oluşturulur ve persistCAD onunla açılır. Elinizdeki bir `.pcad` dosyasını kullanmak için A1'e sağ tıklayıp **Geometri İçe Aktar (.pcad)…** seçin (bkz. 3.1).
4. Modeli persistCAD'de oluşturun ya da düzenleyin ve **Ctrl+S** (ya da **designLoop için kaydet**) ile kaydedin. Ardından pencereyi kapatın. Kaydettiyseniz Geometri hücresi arka planda otomatik güncellenir. Yeni STEP ve adlandırılmış seçimler Ağ hücresine geçer.
5. Geometride tanımlı **adlandırılmış seçimler** (yüzler) ağ aşamasında yama olarak kullanılır. Yüz adları birbirinin alt dizesi olmamalıdır. Örneğin `inlet` ve `inlet2` çakışır. Eşleşme alt dizeyle yapılır ve çakışmada günlüğe uyarı düşer.
6. **Ağ (A2)** hücresine çift tıklayın (ya da sağ tıklayıp **Düzenle…** seçin). Geometri güncel değilse önce o güncellenir. Ardından gömülü MiHAD Mesher arayüzü geometri, yamalar ve hücre ayarlarıyla dolu olarak açılır. Yama tiplerini ve ağ ayarlarını yapın. Kapatmadan önce mutlaka **Projeyi kaydet** düğmesine basın. Kayıt yapılmadan kapatılırsa ayarlar alınmaz.
   MiHAD Mesher'da hacim ağını üretip **Kaydet**'e bastığınızda Workbench bu ağı **benimser** (ANSYS Meshing gibi): ağ
   geçerliyse, kaydedilen ayarlar ağı üreten ayarlarla aynıysa ve geometri ağın üretildiği geometriyle aynıysa Ağ
   hücresi hemen **Güncel** olur, MiHAD Mesher yeniden çalıştırılmaz; Mesajlar panelinde "MiHAD Mesher'da üretilen ağ
   benimsendi (N hücre, geçerli) — A2 güncel; alt hücreler güncelleme bekliyor" görünür. Kayıt pencere açıkken de
   alınır (kapatmanız gerekmez). Ağ geçersizse (MESH INVALID), ayarları ağı ürettikten sonra değiştirdiyseniz, ağ hiç
   üretilmediyse ya da MiHAD Mesher açıkken geometri değiştiyse ağ benimsenmez: hücre "güncelleme gerekli" olur ve nedeni
   Mesajlar panelinde yazar. Uzun ağ üretimi **kendiliğinden başlatılmaz**; **Güncelle** ile siz başlatırsınız.
   Hiçbir şeyi değiştirmeden açıp kapatır ya da aynen kaydederseniz hücre ve alt hücrelerin durumu değişmez.
7. **Kurulum (A3)** hücresine sağ tıklayıp **Düzenle…** seçin. MiHAD CFD açılır. Sınır koşullarını ve çözücü ayarlarını girin, kaydedin ve pencereyi kapatın.
8. **Araçlar ▸ Proje Güncelle** (F5) ile güncel olmayan tüm hücreleri çalıştırın. İlerleme panelinden ve Mesajlar sekmesinden takip edebilirsiniz.
9. Çözüm bittikten sonra **Sonuçlar (A5)** hücresine çift tıklayın ya da sağ tık ▸ **Sonuçları Görüntüle** seçin.
10. **Dosya ▸ Kaydet** (Ctrl+S) ile projeyi kaydedin.

### 3.1 Geometri hücresi

ANSYS Workbench'te olduğu gibi geometri projeye aittir:

- **Çift tık, belge yok:** hücre dizininde (`<proje>_files\dp0\<SİSTEM>\geometry\geometri.pcad`) boş bir persistCAD
  belgesi oluşturulur ve persistCAD bu dosyayla açılır. Dosya seçme penceresi açılmaz.
- **Geometri İçe Aktar (.pcad)… (sağ tık):** seçtiğiniz dosya hücre dizinine **kopyalanır** ve hücrenin belgesi olur.
  Özgün dosyanız hiçbir zaman değiştirilmez.
- **STEP İçe Aktar (persistCAD)… (sağ tık):** seçtiğiniz STEP hücre dizinine **kopyalanır** ve hücrenin belgesi, bu
  STEP'i persistCAD'in **STEP İçe Aktar** (`ImportStep`) özelliğiyle okuyan yeni bir `geometri.pcad` olur (yol belgeye
  göre göreli; önceki belge `geometri_<zaman>.pcad.bak` olarak saklanır). Çift tık persistCAD'i bu belgeyle açar: ölçek,
  öteleme, birim, gövde seçenekleri özellik ağacında düzenlenir, üzerine sketch / Extrude eklenebilir. STEP'teki yüz
  adları (`ADVANCED_FACE('inlet', …)`) adlandırılmış seçim olur; **Güncelle** STEP'i ve bu adları (MiHAD Mesher yamaları)
  aşağı akışa verir. Swirler Tasarımı bağlıysa öğe devre dışıdır (geometri swirler'dan gelir). Yeni özellik için
  persistCAD exe'lerinin bu sürümün kaynağından derlenmiş olması gerekir (bkz. 1.1, **Bileşenleri Derle ve Güncelle**);
  eski exe ile güncelleme "pc_mkapp başarısız … ImportStep" iletisi verir.
- **Dosya Konumunu Aç (sağ tık):** belgenin bulunduğu klasörü Gezgin'de açar.
- **Kaydetme algılama:** persistCAD'de kaydettiğinizde (pencere açıkken de) `.pcad` belgesinin **içeriğine** bakılır.
  **designLoop için kaydet** de algılanır. İçerik değişmediyse (yalnız Ctrl+S) hiçbir şey yeniden üretilmez ve
  durumlar değişmez. İçerik değiştiyse parametre listesi yenilenir. Açığa çıkarılmış parametrelerin
  değeri belgedeki yeni değere eşitlenir. Geometri hücresi otomatik güncellenir (persistCAD ile STEP ve
  adlandırılmış seçimler üretilir). Mesajlar panelinde "otomatik güncelleniyor" satırı görünür. Ağ hücresi "güncelleme
  gerekli" olur ve sonraki açılışta yeni geometriyi alır. Kaydetmeden kapatırsanız hiçbir şey değişmez.
- persistCAD açıkken ikinci çift tık yeni pencere açmaz ("zaten açık"). Bir güncelleme sürerken persistCAD'i
  kapatırsanız sonuç güncelleme bitince alınır.
- Belge yolu projede `@files/...` biçiminde, yani proje klasörüne göreli saklanır. Belge **Arşivle** (.wbpz) ile
  oluşturulan arşive girer. **Sıfırla** hücre dizinini ve belgeyi siler.
- Geometri hücresi bir Dış Veri hücresinden besleniyorsa (STEP / SCDOC) çift tık kaynağı ilişkili uygulamada açar.

Sonuçlar hücresinin **viewer** ayarı görüntüleyiciyi belirler. Varsayılan `foamstudio`dur. `paraview` yazılırsa ParaView açılır. ParaView bulunamazsa MiHAD CFD açılır.

### 3.2 Tasarım Araçları: Swirler Designer

Araç Kutusu'ndaki **Tasarım Araçları** bölümü bileşen tasarım yazılımlarını içerir. İlki **Swirler Designer**'dır
(radyal–radyal swirler; `bilesenler\swirler`). Swirler Designer şemaya sürüklenmezse Workbench her zamanki gibi
çalışır. Sürüklenip bir Geometri hücresine bağlanırsa geometri ve parametreler Swirler Designer'dan gelir.

![Swirler Designer bırakma](shots/swirler_designer_birakma.png)

**Bağlama yolları**

- Swirler Designer'ı bir Akış Analizi sisteminin **Geometri** hücresinin üzerine bırakın. Hücre yeşil
  "Swirler'dan al" bölgesiyle vurgulanır. Swirler sistemi solda oluşur ve Geometri hücresine veri aktarımı okuyla
  bağlanır.
- Boş alana bırakırsanız (ya da çift tıklarsanız) bağımsız bir Swirler sistemi oluşur. Swirler Tasarımı hücresine
  sağ tıklayıp **Yeni Sisteme Veri Aktar ▸ Akış Analizi (MiHAD)** seçerseniz zincir kurulur.
- Geometri hücresinde sağ tık ▸ **Yeniden Veri Al ▸ Swirler Designer** da aynı bağlantıyı kurar.
- Swirler Tasarımı yalnız Geometri hücrelerine bağlanır. Bağlantıyı silerseniz Geometri hücresi eski davranışına
  döner (kendi `.pcad` belgesi varsa onu kullanır, yoksa "?").

![Swirler Designer şeması](shots/swirler_designer_sema.png)

**Swirler Tasarımı hücresi**

- Hücre oluşturulunca dizininde `swirler.json` (ön ayar 0) yazılır. **Yayınlanan parametreler** Parametre
  Kümesi'ne otomatik açılır: başlıca tasarım değişkenleri, çalışma noktası ve tüm **isterler** (geometrik zarf:
  en büyük dış çap/uzunluk, en küçük boğaz çapı, cidar, geçit; çalışma zarfı: tasarım debisi ± tolerans, en büyük
  basınç düşümü, swirl sayısı aralığı, primer hava payı). İsterlerin adı **"İster: "** ile başlar. Ölçülen değerler
  (`D_max`, `m_t`, `S_mw`…) ve ister **payları** (`req_*_margin`, sağlanıyorsa ≥ 0) çıktı parametresidir. Paylar DX'te
  kısıt olarak kullanılabilir.
- Başka parametreleri yayınlamak/kaldırmak için sağ tık ▸ **Parametreleri Yönet…**. Kaldırdıklarınızı geri almak
  için sağ tık ▸ **Varsayılan Parametreleri Yayınla**. Ön ayar değiştirmek için sağ tık ▸ **Ön Ayar Uygula**.
- **Swirler Tasarımı hücresine çift tık** Swirler Designer'ı açar. Pencere başlığında
  "— Workbench: <hücre>" görünür. **Workbench'e Kaydet (Ctrl+S)** ile kaydettiğinizde Workbench değişikliği
  pencere açıkken bile alır. Hücre ayarları yenilenir, yayınlanan girdilerin geçerli (DP0) değerleri eşitlenir.
  Swirler hücresi "güncelleme gerekli" (⚡), Geometri ve aşağısı "yenileme gerekli" (↻) olur. **Proje Güncelle**
  hepsini çalıştırır.
- Swirler bir Akış Analizi (MiHAD CFD) sistemine bağlıysa **akış alanı** (`swirler_cfd.step`) Geometri hücresine
  geometri olarak gönderilir. **Geometri hücresine çift tık** bu akış alanını persistCAD'de açar (güncel değilse
  önce Swirler ve Geometri güncellenir). Geometri persistCAD'de yalnızca görüntülenir; tasarımı değiştirmek için
  Swirler Designer'ı kullanın (Geometri'de sağ tık ▸ **Swirler Designer'ı Aç**).
- Güncelleme `wb_bridge.py build` çalıştırır (Parametre Kümesi değerleri `--set` ile). Çıktı:
  `<hücre>\build\swirler_cfd.step` (CFD akış alanı; yüz adları OpenFOAM yama adları `inlet`, `outlet`,
  `wall_swirler`, `wall_plenum`, `wall_chamber`, `wall_nozzle`…), `swirler_hardware.step`, `results.json`.
  **Geometrik hata** varsa CAD üretilmez ve hücre ✗ olur (ileti = ilk hata). **İster ihlali** hata değildir: hücre
  güncel olur, iletide ve Mesajlar'da "UYARI: ister sağlanmadı" yazar.
- **Özellikler** panelinde ön ayar, belge, yayınlanan parametreler (isterler turuncu) ve **Son build özeti**
  (hatalar, uyarılar, her ister için değer / sınır / pay ✓✗) görünür.

**Geometri hücresi (Swirler'a bağlıyken)**

- Kendi `.pcad` belgesini üretmez. Swirler'in CFD STEP'ini olduğu gibi alır. persistCAD gerekmez.
- İsimli seçimler STEP yüz adlarından gelir. Ağ hücresi yamaları bunlardan kurar. STEP adlarıyla eşlenemeyen
  (analitik olmayan venturi/kanat yüzleri) yüzler `wall_swirler` yamasına katılır.
- Sağ tık ▸ **persistCAD'de Görüntüle**: STEP salt görüntüleme için persistCAD'de açılır ("bağlı gövde" olarak).

**Tasarım noktaları:** Her DP kendi dizininde (`dpN\SWRL\swirler_design\build`) ayrı build çalıştırır. Swirler
parametreleri DOE ve Doğrudan Optimizasyon'da diğer parametreler gibi kullanılır.

![Swirler parametreleri](shots/swirler_designer_parametreler.png)

**Kurulum:** `install_windows.bat` `requirements-swirler.txt`'i (cadquery-ocp, matplotlib, PyQt5, vtk, numpy)
Workbench ortamına kurar. Kurulum başarısız olsa da Workbench açılır. Yalnız Swirler hücresi "bileşen eksik" (!)
uyarısı verir. Yorumlayıcı sırası: Seçenekler ▸ Swirler Designer Python > Workbench ortamı (OCP varsa) >
`bilesenler\swirler\.venv`. Örnek betik: `ornekler\swirler_designer\olustur.py`.

### 3.3 Tasarım Araçları: İsterler

Tasarım isterleri (en büyük dış çap, tasarım debisi aralığı, swirl sayısı aralığı …) Workbench'te ayrı bir
**İsterler** hücresinde tutulur. Her isterin kimliği (`IST-001` …), kaynağı ve gerekçesi kayıtlıdır. Bağlı tasarım
aracı (şimdilik Swirler Designer) isterleri buradan alır, araç içinde salt okunur gösterir ve canlı kontrol eder;
optimizasyon kısıtları isterlerden kurulur. İsterler hücresi yoksa her şey önceki gibidir (isterler Swirler
Designer'dan / Parametre Kümesi'nden girilir). Sözleşme: [ISTERLER.md](ISTERLER.md).

![İsterler şeması](shots/isterler_sema.png)

**Bağlama**

- Araç Kutusu ▸ **Tasarım Araçları ▸ İsterler**'i bir **Swirler Tasarımı** hücresinin üzerine sürükleyip bırakın
  (hücrede "İsterleri bağla" bölgesi). Boş alana bırakırsanız bağımsız bir İsterler sistemi olur; sonra İsterler
  hücresinden Swirler hücresine sürükleyerek bağlayabilirsiniz.
- Ya da Swirler Tasarımı'nda sağ tık ▸ **İsterler Bağla ▸ Yeni İsterler** / var olan bir İsterler hücresi.
- Bağlantı **kesik turuncu** çizgidir (veri değil ister akışı). Bir İsterler hücresi birden çok aracı besleyebilir;
  bir araç en çok bir İsterler hücresinden beslenir.
- Yeni İsterler hücresi bağlandığı aracın mevcut ister değerleriyle dolar (Swirler'da 9 ister). Swirler'ın kendi
  `İster: …` girdi parametreleri Parametre Kümesi'nden kalkar; ölçüm, pay (`req_*_margin`) ve `_ok` çıktıları
  aynen kalır. Bağlantıyı silerseniz Swirler'ın ister girdileri geri yayınlanır (aracın kendi değerleriyle).

**İster sınırları = parametreler.** Her etkin isterin sınırı İsterler hücresine ait bir girdi parametresidir:
`IST-001 En büyük dış çap ≤`, `IST-003 En küçük cidar ≥`, aralıkta `… alt` ve `… üst`. Bu yüzden DP'ye özgü ister
değeri verebilirsiniz (ör. DP2'de dış çap ≤ 35 mm). İster sınırları tasarım değişkeni değildir: DOE ve optimizasyon
değişken listelerinde varsayılan gizlidir, **İster sınırlarını da göster** ile görünür. Güncellemede geçerli DP'nin
sınırları Swirler build'ine `--set req_*=…`, `req_*_on=…` ile gider. Tasarım debisi tabloda aralık
[alt, üst] olarak tutulur ve araca `req_mdot = (alt+üst)/2`, `req_mdot_tol = (üst−alt)/(alt+üst)·100` olarak verilir.
İsterler değişince bağlı araç "güncelleme gerekiyor" (⚡) olur.

**Düzenleyici (çift tık İsterler)** — merkezde "İsterler (Cn)" sekmesi:

![İsterler düzenleyici](shots/isterler_duzenleyici.png)

- Sütunlar: Kimlik, Tanım, **Nicelik** (bağlı araçların ister kataloğundan açılır liste; serbest giriş de olur),
  Tür (≤ en çok / ≥ en az / aralık), Sınır, Alt, Üst, Birim, Etkin, Kaynak, Gerekçe, Not | Durum, Değer, Pay.
- **Satır Ekle / Sil / Çoğalt**, **Geri Al / İleri Al** (projenin geri al yığını; her düzenleme bir adım).
- **İçe Aktar / Dışa Aktar**: CSV (`;` ayraçlı, Excel uyumlu) ve Excel `.xlsx` (openpyxl kuruluysa; değilse
  yalnız CSV). Başlıklar tablodakilerle aynıdır.
- Katalogda olmayan nicelik (ör. henüz olmayan bir aracın ölçeceği "Donanım kütlesi") tutulur ama gri/italik
  "bu araçta ölçülmüyor" olarak işaretlenir ve araca gönderilmez.
- Durum sütunu son güncellemeden: ✓ yeşil (pay ≥ 0), ✗ turuncu (sağlanmıyor), — gri (ölçülmedi).

**Sağlanma durumu.** Her güncellemede (bağlı araç güncellenince de) İsterler hücresi her ister için ölçülen değeri,
sınırı, payı ve ✓/✗/— durumunu toplar. Tümü sağlanıyorsa hücre güncel ✓; ihlal varsa yine güncel ✓ ama iletide
"UYARI: 1/9 ister sağlanmadı (IST-001)" yazar ve şemada turuncu `1/9 ✗` rozeti görünür (ihlal hücreyi başarısız
yapmaz). Çıktı parametreleri: **İsterler sağlanan**, **İsterler ihlal**. Sağ tık ▸ **Uygunluk Raporu…** hücre
dizinine `uygunluk.html` ve `uygunluk.csv` yazar (kimlik, tanım, kaynak, gerekçe, sınır, değer, pay, durum, araç,
DP, tarih; DP0 ve güncellenmiş diğer DP'ler).

**Optimizasyon.** Proje İsterler hücresi içeriyorsa Doğrudan Optimizasyon ayarlarında **İsterleri kısıt olarak
ekle** (varsayılan açık) görünür. Çalışma başında her etkin ve ölçülen ister için `pay ≥ 0` kısıtı (Swirler'ın
`<ister>_margin` çıktısı; gerekirse otomatik yayınlanır) kurulur. Elle eklediğiniz kısıtlar korunur, aynı
parametre/işleçteki kısıtlar birleşir. İzleme ekranının problem kartında "İsterler: 9 kısıt (IST-001, …)" ve her
kısıt satırında ister kimliği görünür; isteri ihlal eden değerlendirmeler "uygunsuz" sayılır.

![İsterler optimizasyon kartı](shots/isterler_opt_kart.png)

**Swirler Designer'da (çift tık Swirler Tasarımı).** İsterler bağlıysa araç `--wb-requirements <hücre>\wb_requirements.json`
ile açılır: İsterler grubu salt okunurdur, başlığında "Workbench'ten — İsterler (C1)", ipuçlarında ister kimliği
yazar; canlı kontrol çalışır. "Workbench'e Kaydet" isterleri değiştirmez (kaydedilen dosyadaki `req_*` değerleri
yok sayılır).

**Betik.** `wb.set_requirement('C1', 'IST-001', sinir=48.0, kaynak='rev B')`, `wb.add_requirement('C1', ...)`,
`wb.remove_requirement('C1', 'IST-004')`, `wb.set_requirements('C1', [...])`, `wb.requirements('C1')`,
`wb.requirements_report('C1')`. Kaydet / aç / `.wbpz` arşivi isterleri, kataloğu ve durumları taşır.

---

## 4. Hücre durum simgeleri

Her hücrenin satırında bir simge bulunur. Durum, hücre ile üst hücreler arasındaki bağımlılığa göre değişir.

| Simge | Durum (arayüzdeki metin) | Anlamı | Ne yapılmalı |
|---|---|---|---|
| Yeşil onay | Güncel | Hücre girdileriyle tutarlı ve hesaplanmış. | Bir şey yapmanız gerekmez. |
| Sarı şimşek | Güncelleme gerekiyor | Hücrenin ayarı ya da girdisi değişti. Yeniden hesap gerekir. | Proje Güncelle (F5) ya da hücrenin **Güncelle** komutu. |
| Mavi iki ok | Yenileme gerekiyor | Üst hücrenin verisi değişti. Yalnız veri aktarımı gerekir. | Projeyi Yenile (F6) ya da **Yenile**. |
| Mavi soru işareti | Giriş verisi yok | Hücrenin girdisi yok. Üst hücre bağlı değil ya da kök hücrede dosya seçilmemiş. | Üst hücreyi bağlayın ya da kök hücreye dosya seçin. |
| Sarı üçgen, siyah ünlem | Dikkat gerekiyor | Motor eksik bir ayar bildirdi. | Hücreyi **Düzenle…** ile tamamlayın. Mesajlar'daki açıklamaya bakın. |
| Kırmızı daire, beyaz çarpı | Güncelleme başarısız | Son güncelleme hata verdi. Varsa önceki çıktı korunur. | Mesajlar'daki hatayı okuyun, düzeltip güncelleyin. |
| Gri daire, turuncu duraklatma | Kesildi | Güncelleme durduruldu ya da uygulama kapanırken yarıda kaldı. | Güncelle. |
| Sarı kum saati | Kuyrukta / çalışıyor | Hücre sırada bekliyor ya da şu anda çalışıyor. | Bekleyin. Gerekirse **Durdur**. |

Tasarım noktası tablosundaki durumlar: **Güncel**, **Güncellenmeli**, **Başarısız**, **Çalışıyor**, **Kesildi**.

Dikkat: Uygulama yeniden açıldığında yarıda kalmış hücreler **Kesildi** olur.

---

## 5. Parametreler ve tasarım noktaları

Parametre açmanın, türetilmiş parametre eklemenin ve tasarım noktası tablosunu kullanmanın adımları [BAGLANTI_YONTEMLERI.md](BAGLANTI_YONTEMLERI.md) belgesinde Yöntem 7 ve 8'de anlatılmıştır. Kısa özet:

- Parametreler hücre sağ tık menüsündeki **Parametreleri Yönet…** ile açılır. Açılan parametreler P1, P2... numarasını alır.
- Girdi parametreleri değiştirilebilir. Değişiklik geçerli nokta DP0'ı etkiler.
- Tasarım noktaları (DP1, DP2...) farklı değerlerle aynı şemayı çalıştırır. Her noktanın dosyaları `proje_files\dpN\` altında tutulur.
- **Tüm Tasarım Noktalarını Güncelle** tüm noktaları hesaplar. Proje Güncelle bunları hesaplamaz.

---

## 5a. Çalıştırma konumu: seri, paralel, HPC (SSH)

Ağ (polyMesher) ve Çözüm (OSCAR) hücrelerinde sağ tık ▸ **Çalıştırma Konumu…** (STAR-CCM+'taki gibi):

1. **Bu bilgisayarda seri**: 1 işlemci (polyMesher `threads 1`, OSCAR tek süreç).
2. **Bu bilgisayarda paralel**: N işlemci. polyMesher'da N OpenMP iş parçacığı (`threads N`, 0 = tüm çekirdekler;
   eski projelerin varsayılanı); OSCAR'da `decomposePar` + `mpiexec -n N` + `reconstructPar -latestTime`.
3. **HPC kümesinde (SSH)**: IP / ad, kullanıcı adı ve parola (ya da SSH anahtarı). Vaka kümeye `.tar.gz` olarak
   yüklenir, iş betiği (`wb_run.sh`) Slurm'da `sbatch` ile gönderilir (PBS: `qsub`; zamanlayıcı yoksa doğrudan
   `mpirun`), günlük canlı olarak Mesajlar/İlerleme'ye akar, bitince sonuçlar indirilir. "İptal" kümedeki işi
   `scancel` ile durdurur. SSH bağlantısı koparsa iş kümede sürer, Workbench yeniden bağlanıp izlemeye devam eder.

Bağlantı bilgileri bütün hücreler için ortaktır (pencerenin alt kısmı, "Bağlantıyı Sına" ile denenir):

| Sekme | Alan | Not |
|---|---|---|
| Bağlantı | Adres, port, kullanıcı, parola / anahtar, çalışma kökü | her hücre `<kök>/<proje>/<hücre>` dizininde çalışır |
| Zamanlayıcı | Otomatik / Slurm / PBS / yok, partition, hesap (-A), süre, düğüm, ek `#SBATCH` satırları | |
| Yazılım | Ortam hazırlığı (ör. `module load openmpi`, `source /opt/OpenFOAM-v2106/etc/bashrc`), MPI başlatıcı (`mpirun` / `srun`), kümedeki polyMesher yolu, PM_MPI, OpenFOAM sürümü | |

Güvenlik: parola proje dosyasına ya da `settings.json`'a **yazılmaz**; "Parolayı hatırla" seçiliyse Windows Kimlik
Bilgisi Yöneticisi'nde (`keyring`), değilse yalnız açık oturumun belleğinde tutulur. Sunucu anahtarı ilk bağlantıda
`%APPDATA%\MTAGWorkbench\known_hosts` dosyasına kaydedilir; sonradan değişirse bağlantı reddedilir.

Kümede gerekenler: Linux polyMesher derlemesi (Ağ hücresi için; yüz listesi `--list` yine bu bilgisayarda alınır) ve
OSCAR çözücüleri (FGM kitaplıkları dahil) derlenmiş OpenFOAM. Önceki sonuçtan başlatma (bkz. 5c) bu bilgisayarda,
vaka kümeye yüklenmeden önce yapılır ve yerel OpenFOAM gerektirmez. İşlemci sayısı tasarım noktası parametresi
(`nprocs`) olarak da verilebilir.

## 5b. Yerel Güncelleme (tasarım yinelemesi)

Ana araç çubuğundaki **Yerel Güncelleme** düğmesi (Araçlar menüsünde de) ağ ve çözüm hücrelerinin tek anahtarıdır:

| Düğme | Ağ (MiHAD Mesher) | Çözüm (MiHAD CFD) |
|---|---|---|
| Basılı (açık) | Geometri değişince yalnız değişen bölge yeniden ağlanır, önceki ağın kalanı korunur (`yerel_yeniden_ag = otomatik`) | Başlangıç alanı önceki sonuçtan yeni ağa aktarılır, taşınan delik / duvar izlenir (`init_source = auto`) |
| Basılı değil (kapalı, varsayılan) | Her güncellemede tam ağ (`yerel_yeniden_ag = kapali`) | Varsayılan başlangıç değerleri (`init_source = none`) |

- Düğme projedeki tüm Ağ ve Çözüm hücrelerini birlikte çevirir; açıkken eklenen yeni sistemler de açık başlar.
- Tek hücre için: hücrede sağ tık ▸ **Yalnız Değişen Bölgeyi Yeniden Ağla** (Ağ) ya da **Önceki Sonuçtan Başlat** (Çözüm).
  Hücrelerin bir kısmı açıksa düğme "Yerel Güncelleme (kısmi)" yazar; tıklanınca hepsinde açılır.
- Kipteki hücrelerin şemadaki satırında durum simgesinin solunda küçük bir simge görünür.
- Düğme hücreleri "güncelleme gerekiyor" durumuna düşürmez (kip girdiyi değiştirmez, sonraki güncellemenin nasıl
  yapılacağını belirler) ve Ctrl+Z ile geri alınır.
- Betik / MCP: `wb.set_local_update(True)` ya da `set_local_update` eylemi (`on`, isteğe bağlı `cells`).
  `describe_project` çıktısında `local_update` = `on` | `off` | `mixed`.
- Ayrıntılı ayarlar aşağıdaki iki bölümdedir (sabit tasarım bölgesi, başlangıç alanı kaynağı, geometri takibi).

## 5c. Çözüm hücresi: başlangıç alanı (önceki sonuçtan başlatma)

Başlangıç alanı kaynağı seçilmişse (Yerel Güncelleme açıkken `auto`) geometri ya da ağ değişip Çözüm (MiHAD CFD)
hücresi yeniden güncellendiğinde çözüm sıfırdan değil, önceki sonucun yeni ağa aktarılmış alanlarından başlar. Değişmeyen hücreler olduğu gibi kopyalanır, değişen bölge enterpolasyonla
doldurulur. Aktarım Workbench'in kendi aracıyla yapılır (OpenFOAM `mapFields` gerekmez), `decomposePar` ve HPC
yüklemesinden önce çalışır.

Kaynak, Çözüm hücresinde sağ tık ▸ **Başlangıç Alanı** ile (ya da Özellikler ▸ Ayarlar'da `init_source` anahtarıyla)
seçilir:

| Seçenek | `init_source` | Davranış |
|---|---|---|
| Otomatik (önceki sonuç varsa ondan) | `auto` (Yerel Güncelleme açıkken) | Çözüm → Çözüm bağıyla bağlı hücrenin sonucu varsa o; yoksa bu hücrenin önceki sonucu; o da yoksa varsayılan başlangıç değerleri |
| Bu hücrenin önceki sonucu | `self` | Bağlı hücre olsa da bu hücrenin önceki sonucu |
| Bağlı çözüm hücresi | `linked` | Yalnız bağlı Çözüm hücresinin sonucu |
| Varsayılan başlangıç değerleri | `none` | Aktarım yapılmaz (Kurulum'daki başlangıç değerleri) |

Eski projelerdeki `init_from_previous = false` ayarı, `init_source` verilmemişse `none` gibi davranır.

Nasıl çalışır:

- Hücre yeniden güncellenirken eski vaka silinmeden önce son zaman dizini ve `constant/polyMesh`, hücre dizinindeki
  `onceki_sonuc/` klasörüne **taşınır** (kopyalanmaz; ek disk yeri gerekmez). Yanına `bilgi.json` (zaman, hücre sayısı,
  çözücü, tarih) yazılır.
- Yeni koşu başarıyla bitince `onceki_sonuc/` silinir (yeni sonuç artık vakadadır). Koşu hata verir ya da iptal
  edilirse `onceki_sonuc/` yerinde kalır ve sonraki denemede yine kullanılır. Hatayla biten bir koşunun yarım sonucu
  başlangıç alanı olarak kullanılmaz; nazikçe durdurulan (iptal) koşunun yazdığı son adım kullanılır.
- Paralel koşunun sonucu birleştirilmemişse (`reconstructPar` çalışmamış, son zaman yalnız `processor*/` altında)
  saklanmaz; Mesajlar'da NOT görülür.
- Aktarım başarısız olursa (ör. alan dosyası okunamadı) Mesajlar'a UYARI yazılır ve çözüm varsayılan başlangıç
  değerleriyle sürer. Kaynak bağlı Çözüm hücresiyse ve kurulumda `mapFields` varsa o denenir.
- Hücreyi **Sıfırla** hücre dizinini, dolayısıyla `onceki_sonuc/` klasörünü de siler.

Çözüm hücresinin çıktıları: `init_source_used` (`self` / `linked` / `none`), `init_report` (aktarım raporu
`alan_aktarim.json`; kopyalanan, enterpolasyonla doldurulan ve eski ağın dışında kalan hücre sayıları, alan listesi)
ve çıktı parametresi `init_mapped` (1 / 0).

**Geometri takibi** (`init_geometry_follow` = `auto` (varsayılan) | `off`; sağ tık ▸ Başlangıç Alanı ▸ *Geometriyi
Takip Et*): bir geometri parçası yer değiştirdiğinde (ör. gömlek üzerindeki jet deliği eksenel olarak kaydırıldı)
aynı konumdan aktarım eski jeti eski yerinde, artık duvar olan bölgede bırakır; yeni delik ise durgun değerlerle
dolar. Takip açıkken iki ağın sınır yüzleri karşılaştırılır:

- Yer değiştiren parça (delik çeperi, çıkıntı, giriş yaması) eski yeriyle eşlenir ve kopyalanmayan hücreler eski
  alanı ötelenmiş konumda örnekler; öteleme parçanın yakınında tam, etki yarıçapına doğru düzgünce sıfıra iner.
  Böylece jet ve izi delikle birlikte taşınır.
- Kendi normali boyunca kayan duvarlarda (çap, yükseklik değişimi) duvar yakınındaki hücreler eski alanı **aynı
  duvar uzaklığında** örnekler; sınır tabaka profili duvarla birlikte gelir.
- Hiçbir şey saptanmazsa (yalnız ağ yenilendi, geometri aynı) sonuç takip kapalıyken olduğu gibidir.

Değişmeyen (kopyalanan) hücreler her durumda bire bir kopyadır; yerel yeniden ağlamada öteleme yalnız yeniden
ağlanan bölgede uygulanır. Vektör alanları ötelenir, döndürülmez. Saptanan bölgeler raporda `tasinan` listesinde
(eski merkez, yeni merkez, öteleme, etki yarıçapı), etkilenen hücre sayıları `n_tasinan_hucre` ve `n_duvar_duzeltme`
alanlarındadır; Mesajlar'da her taşınan bölge için bir satır görülür.

Bu ayardan bağımsız olarak enterpolasyon **duvarın öte yanından değer almaz**: örnekleme noktasıyla arasına eski
ağın bir duvar yüzü giren komşu hücreler ağırlık dışı kalır (hücre boyutundan ince gömlek sacında yanma odası
değerinin halka kanala sızmasını önler; rapor `n_duvar_ayrilan`).

## 5d. Yerel yeniden ağlama (Ağ hücresi)

Tasarım yinelemesinde (CAD'de bir ölçü değişir, geometri yeniden yazılır) ağın tamamını yeniden üretmek yerine yalnız
değişen bölge yeniden ağlanabilir; önceki ağın kalanı aynen korunur. Ağ hücresini seçip **Özellikler ▸ Ayarlar**'a şu
anahtarları ekleyin (sağ tık ▸ Anahtar ekle):

| Ayar | Değer | Anlam |
|---|---|---|
| `yerel_yeniden_ag` | `kapali` (varsayılan) ya da `otomatik` | `otomatik`: değişen bölge önceki geometriyle karşılaştırılarak bulunur. `kapali`: her güncellemede tam ağ (eski davranış). |
| `yerel_bolge_eksen` | `x`, `y` ya da `z` (isteğe bağlı) | Tasarım bölgesini kendiniz sabitlemek için kesim ekseni. |
| `yerel_bolge_konumlar` | `[15, 36]` gibi bir ya da iki konum (isteğe bağlı) | Kesim düzlemlerinin konumları, geometri biriminde. İki düzlem arası (ya da değişikliği içeren taraf) tasarım bölgesidir. |

Nasıl çalışır: ilk güncelleme tam ağdır. Geometri ilk kez yerel olarak değiştiğinde ağ bir kereliğine bölgeli kurulur
(bütün bölgeler ağlanır). Sonraki değişikliklerde yalnız değişen bölge ağlanır. Hücre mesajı ve Mesajlar paneli kipi
(`tam`, `bolgeli_ilk`, `yerel`, `ayni`), korunan ve yeniden ağlanan hücre sayılarını, kesim düzlemlerini ve tam ağa
dönüldüyse nedenini yazar. Özellikler panelindeki **Yerel yeniden ağlama** bölümü son sonucu gösterir.

Ağ klasöründe (`foamCase`) çözüm tarafı için şu dosyalar bulunur: `constant/polyMesh/hucreEslesme` (yeni hücre → önceki
ağdaki hücre, yeniden ağlananlarda `-1`), `constant/polyMesh/cellZones` (`yenidenAglanan` bölgesi),
`constant/polyMesh.onceki` (önceki ağ) ve `yerel_yeniden_ag.json` (özet). Hücre çıktısı `yerel_ag` bu yolları verir.

Sınırlar: yalnız bu bilgisayarda (seri ya da paralel) çalışır, HPC'de tam ağ üretilir. Fluent `.msh` bu kipte yazılmaz.
polyMesher'ın `--faces-json` ve `--split` kiplerini içeren güncel derlemesi gerekir; eski `polyMesher.exe` ile ayar açık
olsa da tam ağ üretilir ve neden Mesajlar'da yazar. Hücrenin durum önbelleği hücre klasöründeki `yerel_durum`
dizinindedir (disk: yaklaşık ağ kadar). Ayrıntı: `bilesenler\polymesher\docs\yerel_yeniden_ag.md`.

**Boyut sürekliliği (bölgeden bağımsız boyut alanı).** Kesilmiş bir bölge yalnız kendi parçasını gördüğünde aynı CAD yüzünün
parçaları bölgeden bölgeye farklı boy alabilir (`faceSizing auto` / `uniform`). Bunu önlemek için yerel yeniden ağlama, tek
parça modelin boyut alanını bir kez kaydedip bölgelere taşır. Aşağıdaki polyMesher cfg anahtarlarını `pmyerel` kendisi yazar;
elle eklemeniz gerekmez, bölge cfg'lerinde ve günlükte görürsünüz:

| Anahtar / değişken | Değer | Anlam |
|---|---|---|
| `sizeRecordWrite` | `<dosya>` (ör. `boyut_tam.pmb`) | Tek seferlik bölgeli kuruluşta tek parça modelin yüzey geçiş-1 boyut alanını yazar: her CAD yüzünün boyu ve `auto` kipinde kademeli alanın kaynakları. `faceSizing auto` ya da `uniform` ister. |
| `sizeRecordOnly` | `on` | `sizeRecordWrite` ile birlikte: yalnız geçiş-1 yapılır, kayıt yazılır, ağ üretilmez (ölçülen süre 0.12 s). |
| `sizeRecordRead` | `<dosya>` (ör. `boyut.pmb`) | Bölge cfg'sine yazılır: kayıttaki yüz boyları aynen kullanılır, bölgenin dışındaki kaynaklar kademeli alana eklenir. Kayıtta olmayan yüzler (arayüz yüzleri, yeni yüzler) eskisi gibi hesaplanır. |
| `interfaceSizing` | `off` (varsayılan), `on` ya da `buffer` | Okuyan bölge, dondurulmuş arayüzün gerçek kenar boylarını boyut kaynağı yapar. `on`: üst sınır. `buffer`: ayrıca alt sınır (tampon halka). `pmyerel`de `--arayuz-boyut` / `calistir(..., arayuz_boyut=...)`; ortam `PM_ARAYUZ_BOYUT=0` her zaman kapatır. |
| ortam `PMYEREL_BOYUT` | `0` = kapalı | Boyut kaydını kapatır: kayıt üretilmez, bölge cfg'leri kayıtsız haliyle aynıdır (`pmyerel`de `--boyut-kapali` / `calistir(..., boyut=False)` ile aynı). polyMesher tarafında `PM_BOYUT_KAYDI=0` `sizeRecordRead` satırını yok sayar. |

Ölçüm (eksenel swirler sektörü, `mesher mimesh`, 3 katman): kayıt yokken bölünmüş ağ tek parça ağın 0.583 katı hücre içeriyor
ve arayüzün iki yanındaki hücrelerin hacim oranı ortancası 1.54 oluyordu; kayıtla 1.032 kat ve 1.09 / 1.08. Tek eğri yüzü
tümüyle tasarım bölgesinde kalan vakada (delikli kutu) kayıt ağı değiştirmez. `graded` / `local` kiplerinde kayıt üretilmez;
`sizeRecord*` anahtarlarını bilmeyen eski polyMesher ile uyarı verilip kayıtsız davranışa dönülür. `interfaceSizing` aynı
ölçümde kayıt varken ölçülebilir ek kazanç vermedi; `buffer` kayıtsız koşuda ortancayı 1.54'ten 1.19–1.23'e indirdi ama dar
katmanlı bir tasarım bölgesinde bölgeyi geçersiz yapıp tam ağa dönüşe yol açtı. Bu yüzden varsayılanı kapalıdır.

İlk değişikliğin maliyeti: önceki ağ tek parçaysa ilk yerel değişiklik bütün bölgeleri bir kez ağlar (`bolgeli_ilk`) ve tek
parça ağdan uzun sürebilir (ölçüm: 99 804 hücreli delikli kutuda tek parça 10.7 s, `bolgeli_ilk` toplam 16.7 s). Tasarım
bölgesini baştan biliyorsanız `yerel_bolge_eksen` + `yerel_bolge_konumlar` ile ilk ağı bölgeli kurun: kuruluş maliyeti ilk ağa
taşınır ve ilk değişiklik doğrudan `yerel` olur (aynı vakada 4.8 s). Ayrıntı ve bütün ölçümler:
`bilesenler\polymesher\docs\yerel_yeniden_ag.md` bölüm 2.7, 4b, 4c.

## 5e. Ağ tanı çıktıları (kötü hücreler nerede?)

polyMesher, sınır dışı hücre / yüz ya da ortogonal kalitesi 0,1 altında hücre olan her koşunun sonunda ağın yanına tanı
dosyaları yazar. Ağ dosyaları (`points`, `faces`, `owner`, `neighbour`, `boundary`) bundan etkilenmez.

| Çıktı | Yer | İçerik |
|---|---|---|
| Kümeler | `<vaka>\constant\polyMesh\sets\` | `cellSet`: `kotuHucreler` (günlükteki "cells below the limits"), `nonOrthoHucreler`, `carpikHucreler`, `gecersizHucreler`, `dusukOQHucreler`. `faceSet`: `nonOrthoYuzler`, `carpikYuzler`, `gecersizYuzler`. Boş küme dosyası yazılmaz. |
| Özet | `<vaka>\polymesher_tani.json` | Sayılar, küme başına sınırlayıcı kutu, tür sayıları (`katman` / `gecis` / `cekirdek`) ve en kötü 10 kayıt (merkez, değer, tür, katman, sütun). |
| Alanlar (isteğe bağlı) | `<vaka>\0\katmanNo`, `sutunNo`, `taniKodu` | Hücre başına katman numarası (0 = çekirdek), katman sütunu kimliği ve bit toplamı tanı kodu (1 non-ortogonal, 2 çarpık, 4 geçersiz, 8 ortogonal kalite < 0,1). |

cfg anahtarları (MiHAD Mesher arayüzü bunları yazmaz; arka uç varsayılanı geçerlidir, elle cfg'de ya da MCP ile verilebilir):

| Anahtar | Değer | Anlam |
|---|---|---|
| `diagSets` | `auto` (varsayılan), `on`, `off` | `auto`: kümeler ve özet yalnız sınır dışı bir şey varsa yazılır (temiz ağda hiçbir dosya yazılmaz). `on`: özet her zaman. `off`: hiçbir şey. |
| `diagFields` | `off` (varsayılan), `on` | `0\` altındaki üç alanı yazar; `katmanNo` / `sutunNo` yalnız katmanlı ağda. |
| ortam `PM_TANI` | `off`, `auto`, `on`, `alan` | İki anahtarı da ezer; `alan` = `on` + alanlar. |

Nerede görülür:

- **MiHAD Mesher arayüzü**: Hacim Ağı panelindeki **Kötü hücreler (tanı)** bölümü sayıları, seçilen kümenin en kötü
  hücrelerini (tür, katman, sütun, değer, merkez) listeler; **Kümeyi 3B görünümde göster** kutusu kümeyi görünümde vurgular
  (tablodan bir satır seçilirse yalnız o hücre). İçte kalan hücreler için Saydam gösterimi ya da Kesit Düzlemi'ni kullanın.
  Vaka klasöründe özet dosyası yoksa bölüm görünmez.
- **MCP**: `polymesher_get_mesh_result` sonucundaki `tani` bloğu; `polymesher_check_mesh_quality` özet dosyası varsa kötü
  hücre / yüz yerlerini ağı yeniden okumadan oradan verir (sonuçtaki `source` alanı hangi yolun kullanıldığını söyler).
- **ParaView / OpenFOAM**: `foamToVTK -cellSet kotuHucreler`, `paraFoam` "Include Sets", `subsetMesh kotuHucreler`. ParaView'ın
  yerleşik OpenFOAM okuyucusu kümeleri göstermez; orada `diagFields on` ile yazılan `taniKodu` alanını kullanın (Threshold > 0).

Ayrıntı: `bilesenler\polymesher\docs\tani_ciktilari.md`.

## 5f. Çok bölgeli (CHT) ağ: gaz ve metal birlikte

Metalin içindeki ısı iletimi gazla birlikte çözülecekse ağ iki (ya da daha çok) bölgeli üretilir. Geometride gaz ve metal ayrı
katılar olmalı ve birbirine değmelidir.

1. Ağ hücresini açın (MiHAD Mesher) ve geometriyi içe aktarın. Katılar birbirine değiyorsa program çok bölgeli ağı önerir;
   kullanmak için **Çok bölgeli ağ (akışkan + katı, CHT)** kutusunu işaretleyin (kendiliğinden işaretlenmez).
2. Program her katı için bölge adını ve türünü (akışkan / katı) nedeniyle birlikte önerir. Emin olmadıklarını belirtir.
   CAD'de katılara `gaz`, `metal` gibi adlar verirseniz ya da giriş / çıkış bölgelerini tanımlarsanız öneri kesinleşir.
   Gerekirse tabloyu değiştirin ve **Öneriyi Onayla**'ya basın; onaydan önce hacim ağı üretilmez. İsterseniz bölgeye özel boy
   ve metal kalınlığı boyunca hücre sayısı girin.
3. Ortak duvarlar kendiliğinden bulunup listelenir ve bölgeler değişince yenilenir. Listedeki adları sınır tabakası
   yamalarında kullanabilirsiniz.
4. Hacim ağını üretin. Bölgeler 3B görünümde ayrı ayrı gösterilip gizlenebilir.

Her bölgenin ağı `constant\<bölge>\polyMesh` altına, bölge listesi `constant\regionProperties` dosyasına yazılır. Ortak
duvarın iki tarafındaki yüzler birebir aynıdır. Aynı ayarlar `region` cfg satırlarıyla ya da polymesher MCP araçlarıyla da
verilebilir.

Çözüm için ağ hücresini MiHAD Corrected Kurulum hücresine bağlayın (5g). Yerel yeniden ağlama ve Fluent `.msh` bu kipte yoktur. Güncel `polyMesher.exe` gerekir. Ayrıntı:
`bilesenler\polymesher\docs\cht_cok_bolge.md`.

## 5g. Gaz ve metali birlikte çözme (CHT)

MiHAD Corrected Kurulum hücresi çok bölgeli ağı (5f) kendisi tanır. MiHAD penceresinde **File > Import > Mesh** ile de alınabilir;
`constant\regionProperties` dosyası olan vaka klasörünü seçin. Çözücü ayarlardan seçilir:

| Zaman | Yanma modeli | Çözücü |
|---|---|---|
| Durağan | yok | `chtMultiRegionSimpleFoam` (OpenFOAM v2106) |
| Zamana bağlı | yok | `chtMultiRegionFoam` (OpenFOAM v2106) |
| Durağan | FGM, istenirse damlacıklı | `chtMultiRegionSimpleSprayFGMFoam` |
| Zamana bağlı | FGM, damlacıksız | `chtMultiRegionReactingFGMFoam` |

1. **Cell Zone Conditions**: her metal bölge ayrı bir katı bölgedir. Malzemesini seçin ve başlangıç sıcaklığını girin.
   Malzeme seçilene kadar çelik **varsayılır** ve bu bir uyarı olarak gösterilir. Malzemenin yanındaki **Edit...** düğmesi
   yoğunluk, Cp ve ısı iletim katsayısını açar. **Fixed Values** bölgenin tamamını verilen sıcaklıkta tutar, **Source Terms**
   hacimsel ısı kaynağı verir.
   - Cp ve iletkenlik *constant*, *piecewise-linear* (sıcaklık tablosu) ya da *polynomial* olabilir. Çözücüde katılar için
     tablo yoktur: tablo en çok 3. dereceden polinoma çevrilir ve noktalardan sapması pencerede yazılır.
   - Durağan sonuç Cp'ye bağlı değildir, bu yüzden durağan vakada başlangıç sıcaklığındaki Cp yazılır. Zamana bağlı vakada
     değişken Cp, OpenFOAM'un duvar koşulu yüzünden ısı akısında hata yapar; Check Case üst sınırını yazar.
2. **Boundary Conditions**: duvar penceresi Fluent düzenindedir. *Adjacent Cell Zone* komşu bölgeyi, *Shadow Face Zone* ortak
   duvarın öbür yüzünü gösterir. Ortak duvarlar kendiliğinden *Coupled* olur; sıcaklık ve ısı akısı iki tarafta eşittir.
   Bir tarafı *Heat Flux* ya da *Temperature* yaparsanız duvar ayrılır ve öbür taraf adyabatik olur; ısı artık geçmez.
   Dış duvarlarda *Heat Flux*, *Temperature*, *Convection*, *Radiation* (dışarıya ışınım) ve *Mixed* (ikisi birlikte) vardır.
   - *Material Name*, *Wall Thickness* ve *Heat Generation Rate* ağda olmayan ince bir katman tanımlar. Ortak duvarda katman iki
     taraf için ortaktır ve ısı üretimi yoktur. *Radiation* ve *Mixed* ile katman birlikte kullanılamaz.
   - Bir duvara *Temperature* verilip kalınlık da girilirse sıcaklık katmanın dış yüzüne uygulanır.
   - FGM ile gaz tarafındaki dış duvarlar yalnız adyabatik ya da sabit sıcaklıkta olabilir. Metal duvarlarda sınır yoktur.
3. Aynı ad iki bölgede varsa ad `bölge:yama` olarak görünür (ör. `metal:yanlar`).
4. **Solution Controls > CHT Coupling Sweeps**: bir iterasyonda ya da zaman adımında gaz ile metal arasındaki tekrar sayısı.
5. Hesap, bütün bölgeler yakınsayınca durur. Raporlar, konturlar ve Patch metal bölgelerde de çalışır.

FGM ile ateşleme: Combustion (FGM) > Spark Ignition... ayarı iki FGM çözücüsünde de çalışır ve yalnız gaz bölgesine uygulanır
(`constant/<gaz bölgesi>/fgmIgnitionProperties`). Durağan çözücüde her iterasyon bir parçacık zaman adımıdır; başlangıç ve süre bu
adımla sayılır, ateşleme açıkken artık ölçütüyle durdurma kapalıdır. Zamana bağlı çözücüde süreler gerçek zamandır. Orada çekirdek
"Rise Time" boyunca kademeli ısınır (0 = sürenin yarısı), çünkü ısınan gazın genleşmeye zamanı olmalıdır. Süre çok kısaysa Check Case uyarır.

Sınırlar: Fluent'teki Shell Conduction, yöne bağlı iletkenlik ve hareketli katı bölge yoktur. Önceki sonuçtan başlatma ve iterasyon ortalaması çok bölgeli vakada yoktur. Bölge içi ışınım çözülmez. FGM'de duvar ısı
akısı yalnız metal tarafında raporlanır. Zamana bağlı CHT çözücüsünde damlacık yoktur. Standart iki çözücünün `.exe`
dosyaları kurulumda yoksa pencere bunu bildirir.

## 5h. Sıvı ve gazı birlikte çözme (VOF, simpleks enjektör)

MiHAD penceresinde **Setup > Models > Multiphase > Volume of Fluid** sıvı ile gazın ayrıldığı yüzeyi izler ve zamana bağlı
`interFoam` çözücüsünü (OpenFOAM v2106) seçer. Yalnız MiHAD Corrected'dadır.

1. **Materials**: sıvıyı ve gazı sabit yoğunluk ve viskoziteyle tanımlayın.
2. **Models > Multiphase**: *Liquid* ve *Gas* malzemelerini ve yüzey gerilimini seçin. *Wall Adhesion* açılırsa her duvarın
   *Multiphase* sekmesindeki temas açısı kullanılır; kapalıyken 90 derecedir. *Apply the recommended transient solution
   settings* işaretliyse simpleks enjektör doğrulamasının ayarları yazılır: PISO, 3 basınç düzeltmesi, ikinci derece momentum,
   Courant sınırı 1, en büyük zaman adımı 1e-4 s.
3. **Boundary Conditions > Multiphase**: girişte sıvı hacim oranı (1 = yalnız sıvı), çıkışta geri dönen akışın oranı.
   *Mass-Flow Inlet* debisi, girilen karışımın yoğunluğuyla hacimsel debiye çevrilir.
4. **Initialization**: başlangıçtaki sıvı hacim oranı. Giriş kanalını sıvıyla doldurmak için **Patch...** içinde
   *Volume Fraction (liquid)* seçin.
5. **Run Calculation**: *Max Interface Courant Number* yalnız ara yüzey hücrelerini sınırlar.
6. **Results**: *Phases > Volume Fraction (liquid)* ve *Density (VOF mixture)*. Basınçlar göreli (gauge) ve Pa'dır.

Enjektör için öneriler: türbülans modeli olarak **Realizable k-epsilon** seçin. SST k-omega hava çekirdeğini yok etti. Giriş
kanalında ağın dik olmama açısını 55 derece dolayında tutun; 78 dereceye çıkan ağda Cd %8 düşük çıktı. Ortalamayı ancak akış
oturduktan sonra (doğrulama vakasında yaklaşık 200 ms) alın.

Sınırlar: Energy, FGM, damlacık, çok bölgeli (CHT) ağ ve yoğunluk tabanlı çözücüyle birlikte kullanılamaz. Buharlaşma, faz
değişimi ve sıkıştırılabilirlik yoktur. `interFoam.exe` kurulumun `openfoam\bin` klasöründe yoksa Calculate bunu bildirir.

## 5i. Gaz ışınımı (WSGG)

MiHAD penceresinde **Setup > Models > Radiation > WSGG, CO2 + H2O (P1)** alev gazının ışınımla ısı kaybını hesaplar. Yalnız
MiHAD Corrected'dadır ve FGM tablosu ister; çözücü `simpleSprayFGMFOAM`,
`rhoSimpleSprayFGMFOAM` ya da `sprayFGMFoam` olmalıdır.

1. **Models > Radiation**: *Minimum Absorption Coefficient* CO2 ve H2O bulunmayan havada denklemi çözülebilir tutar
   (0,001 1/m bırakın). İkinci seçenek gazın net kaybını (W) her iterasyonda çözücü günlüğüne yazar.
2. **Boundary Conditions > Radiation**: her yüzeyin iç yayıcılığı (*Internal Emissivity*, varsayılan 1). Giriş ve çıkışta ayrıca
   açıklıktan görünen ortamın sıcaklığı (*Radiation Temperature*); 0 bırakılırsa *Thermal* sekmesindeki sıcaklık kullanılır.
3. Duvarlara sıcaklık verin. Isı akısı 0 olan duvar yanındaki gazın sıcaklığında yayar ve aldığı net ışınımı geri vermez, yani
   gaz bu duvardan ısı kaybeder. Hiç ısı kaybetmeyen duvar için yayıcılığı 0 yapın. *Check Case* bu duvarları listeler.
4. **Results**: *Radiation > Incident Radiation*, *Absorption Coefficient* ve *Wall Fluxes > Radiation Heat Flux*. Residual
   grafiğindeki `p1`, dört ışınım denkleminin en büyüğüdür.

Işınım koşunun ortasında açılabilir: Calculate son sonuca `G` alanını ekler. Sonuç işlemcilere bölünmüşse önce **Results >
Reconstruct Case** gerekir. Kurulumda `libfgmRadiation.dll` yoksa Check Case ve Calculate bunu bildirir.

Sınırlar: katı bölgeli (CHT) ağ, `reactingFGMFoam` ve FGM'siz vakalarda kullanılamaz. İs, is modeli (5j) açıksa ışınıma katılır; CO, yakıt buharı ve
damlacıklar katılmaz. Doğrulama ve hata payları: `bilesenler/mihad_corrected/fgm/openfoam/src/fgmRadiation/README.md`.

## 5j. İs (Moss-Brookes)

MiHAD penceresinde **Setup > Models > Soot > Moss-Brookes** isin kütlesini ve parçacık sayısını hesaplar: asetilenden
çekirdeklenme ve büyüme, parçacıkların birleşmesi, OH ile yanma. Yalnız MiHAD Corrected'dadır; içinde C2H2, OH ve O2 bulunan
bir FGM tablosu ister. Yanma tablosunu yeniden üretmek gerekmez.

1. **Options**: *Soot radiates* isi WSGG ışınımına katar (5i açık olmalı). İkinci seçenek toplam isi, en büyük hacim oranını ve
   çıkıştan giden isi her iterasyonda çözücü günlüğüne yazar.
2. **Model Constants**: varsayılanlar 1 atm metan alevine aittir. 3-4 atm için *Surface Growth Constant* 30,7 ve *Surface Growth
   C2H2 Exponent* 0,4 yazın; varsayılanlar 3 atm alevinde isi yaklaşık 5 kat fazla verdi.
3. **Results**: *Soot Volume Fraction*, *Soot Mass Fraction* ve *Mean Soot Diameter*.

İs koşunun ortasında açılabilir; alanlar sıfırdan başlar. Kurulumda `libfgmSoot.dll` yoksa Check Case ve Calculate bunu bildirir.

Sınırlar: sabitler metan alevlerine uydurulmuştur. Gazyağında sonucu tasarımları karşılaştırmak için kullanın, mutlak miktar
olarak değil. Gaz is için karbon kaybetmez. Katı bölgeli (CHT) ağda kullanılamaz. Denklemler, doğrulama ve hata payları:
`bilesenler/mihad_corrected/fgm/openfoam/src/fgmSoot/README.md`.

## 5k. NOx ve CO emisyonu

MiHAD penceresinde **Setup > Models > Emissions** hazır alev üzerinde NO ve CO için ayrı taşınım denklemi çözer. Yalnız MiHAD
Corrected'dadır ve FGM tablosu ister; katı bölgeli (CHT) ağda kullanılamaz. Alev çözümü değişmez.

1. **NOx** ve **CO** kutularını işaretleyin. *Prompt NO Rate* için GRI-Mech 2.11 önerilir.
2. Kararlı çözümde emisyon her kayıtta ve koşunun sonunda hesaplanır. Zamana bağlı çözümde her adımda ilerler ve gazın odada
   kalma süresi geçmeden çıkış değeri anlamlı olmaz.
3. Sonuç aynı pencerede, her çıkış için: EINOx ve EICO (g/kg yakıt), NO ve CO (ppm, kuru, %15 O2). Alanlar **Results** içinde
   *Emissions* başlığındadır.

FGM tablosundaki CO (`Y_CO`) alevin zengin tarafında 1,5-3 kat yüksektir; emisyon için *Mass Fraction of CO (transported)*
alanını kullanın. Isıl NO sıcaklığa çok duyarlıdır, ışınımı açık tutun (5i). Kurulumda `libfgmEmissions.dll` yoksa Check Case ve
Calculate bunu bildirir. Doğrulama ve hata payları: `bilesenler/mihad_corrected/fgm/openfoam/src/fgmEmissions/README.md`.

## 5l. Sprey duvar filmi

Duvara çarpan yakıt damlaları varsayılan olarak seker. İstenen duvarda damlaların yapışmasını, yayılmasını, sıçramasını ve
kalan sıvının film olarak akıp buharlaşmasını açabilirsiniz. Yalnız MiHAD Corrected'ın sprey FGM çözücülerindedir.

1. **Boundary Conditions > (duvar) > DPM** sekmesinde *Boundary Cond. Type* için **wall-film** seçin. Her duvar için ayrıdır.
2. Seçenekler **Models > Discrete Phase > Wall Film** sekmesindedir:
   - *Splashing*: sıçrama açık/kapalı. *Max. Splashed Fraction*: tek çarpmada sıçrayan en büyük pay (varsayılan 0,75).
   - *Film Thickness Hinders Splashing*: damla kadar kalın bir film sıçramayı zorlaştırır. Yüksek basınçlı sprey ince ya da kuru
     duvara çarpıyorsa kapatın.
   - *Film Time Scale (steady)*: kararlı çözümde film gazdan yavaş dengelenir. 10-20 gibi bir değer filmi daha az iterasyonda
     dengeye getirir; denge sonucu değişmez.
3. Kararlı çözücüde *Unsteady Particle Tracking* açık olmalıdır (varsayılan). Check Case eksikleri bildirir.
4. **Results** içinde *Wall Film* başlığı: kalınlık, sıcaklık ve buharlaşma hızı. Çözücü günlüğündeki `Wall film` satırları çarpan,
   sıçrayan, filmde kalan ve buharlaşan yakıtı kg olarak verir.

Duvar sıcaklığı, duvarın Thermal sekmesinden gelir (sıfır ısı akısı = yalıtılmış duvar).

Sınırlar: tek bileşenli sıvı. Film keskin kenardan kopup damlaya dönmez, ışınım soğurmaz. Metalle eşlenmiş (CHT) duvarda metal,
filmin soğutmasını görmez. Yüksek basınçlı spreyde duvarda kalan yakıt ölçümden fazla çıkar. Denklemler, doğrulama ve hata
payları: `bilesenler/mihad_corrected/fgm/openfoam/src/fgmLagrangian/WALL_FILM.md`.

## 5m. Çapraz akımda sıvı jeti (Madabhushi parçalanması)

Düz delikten hava akımına dik püskürtülen dolu yakıt jeti içindir. Jet önce bütün bir sütun gibi eğilir, sonra damlalara ayrılır.

1. **Models > Discrete Phase > Physical Models** sekmesinde **Breakup** işaretleyin, modeli **Madabhushi (liquid jet in crossflow)** seçin.
2. **Unsteady Particle Tracking** açık olmalı. Steady ve transient sprey çözücülerinde çalışır.
3. Enjeksiyonda çapı **uniform** seçip **delik çapını** yazın (damla çapını değil). Hız ve debi bu delikle tutarlı olmalı.
4. Jetin çevresinde hücre boyunu delik çapından küçük tutun. Kaba ağda jet erken eğilir, sprey duvara yaklaşır.

Sürükleme yasasını model kendisi yazar. Katsayılar aynı sekmededir: `ligamentFactor` sütundan ayrılan ilk damlaların boy
çarpanıdır (0,4; özgün modelde 1), `B1 = 0` sütun yüzeyinden kopan küçük damlaları kapatır.

İçi boş koni (simpleks) enjektörde denenmedi, Check Case bunun için uyarır. Kurulumda `libmadabhushiBreakup.dll` yoksa Check Case hata
verir. Denklemler ve deneyle karşılaştırma: `bilesenler/mihad_corrected/fgm/openfoam/src/madabhushiBreakup/README.md`.

## 6. DOE ve Doğrudan Optimizasyon

Bu iki hücre Araç Kutusu'nun **Tasarım Keşfi** grubundadır. Parametre Kümesi'ne otomatik bağlanır. Ayrıntılar için Yöntem 11'e bakın.

**Deney Tasarımı (DOE)**

1. Hücreye çift tıklayın. DOE sekmesi açılır.
2. Hangi girdi parametrelerinin aralıkta değişeceğini **Dahil** kutusuyla seçin. Alt ve üst sınırları ve seviyeyi girin.
3. Yöntemi seçin: **Tam faktöriyel**, **Latin hiperküp (LHS)** ya da **Merkez-kompozit (CCD)**.
4. Örnek sayısı (LHS), seviye (tam faktöriyel) ve tohum alanlarını doldurun.
5. **Ayarları Uygula**, ardından **Noktaları Üret** ile tasarım noktalarını oluşturun. Üretilen nokta sayısı alanda görünür.
6. **DOE'yi Güncelle** ile noktaları hesaplayın. Sonuçlar tabloda çıktı sütunlarında görünür.

**Doğrudan Optimizasyon**

1. Hücreye çift tıklayın. Optimizasyon sekmesi açılır.
2. **Amaç** parametresini ve **Hedef**i (En küçükle / En büyükle) seçin.
3. Yöntemi seçin: **Nelder–Mead**, **Nelder–Mead (yerleşik)** ya da **Tarama (ızgara)**.
4. **En çok değerlendirme** (varsayılan 60), **Tolerans** (varsayılan 0,0001) ve **Tarama seviyesi** alanlarını ayarlayın.
5. Tasarım değişkenlerini **Dahil** kutusuyla seçin ve sınırlarını, başlangıç değerlerini girin. Gerekirse **Kısıt Ekle** ile kısıt tanımlayın. İşleç `<=`, `>=` ya da `==` olabilir.
6. **Ayarları Uygula**, ardından **Çalıştır** ile başlatın. **Durdur** çalışmayı keser.

Değerlendirmeler geçici olarak hesaplanır ve saklanmaz. **En iyi noktayı DP tablosuna ekle** kutusu işaretliyse en iyi nokta tasarım noktası olarak eklenir. Yakınsama grafiği ve değerlendirme geçmişi aynı sekmededir.

---

## 7. Betik ve batch çalıştırma

Şemada yapılan her işlem bir Python satırı olarak günlüğe yazılır. Bu günlük betik olarak yeniden çalıştırılabilir.

**Arayüzden**

- **Araçlar ▸ Günlüğü Kaydet…**: Günlüğü `.py` dosyasına kaydeder.
- **Araçlar ▸ Betik Çalıştır…**: Bir betiği arayüz içinde çalıştırır.
- Proje kaydedildiğinde günlük `<proje>_files\journal.py` olarak da yazılır.

**Komut satırından (GUI'siz)**

```
python run_workbench.py -B -R betik.py proje.wbpj
```

- `-B` batch kipidir. `-R betik.py` zorunludur. Eksikse program çıkış kodu 2 ile sonlanır.
- `proje.wbpj` isteğe bağlıdır. Verilmezse boş proje ile çalışılır.
- Çıkış kodu 0 başarı, 1 hata demektir.
- `--fake` eklenirse sahte motorlar kullanılır (Bölüm 10).

**Betik ad alanı.** Betikte şu adlar tanımlıdır: `wb` (proje), `project`, `updater`, `update_project()`, `update_cell(uid)`, `update_system(sid)`, `refresh_project()`, `update_design_points(names)`, `set_parameter(pid, value)`, `save(path)`, `archive(path)`, `run_doe(uid)`, `run_optimization(uid)`, `CellType`, `CellState`.

**Örnek betik** (`ornek.py`): Boru akışında çap taraması için bir DOE.

```python
# ornek.py: boru akışında çap taraması
wb.add_system('fluid_flow_corrected', pos=(40, 40))       # A1..A5
wb.set_cell_settings('A1', {'mitcad': r'D:\modeller\boru.mitcad'})
wb.expose_parameter('A1', 'D', 'Çap D', 50, 'mm')         # P1; 'D' MitCad modelindeki parametre adıdır
wb.add_system('doe', pos=(40, 400))                       # B1: DOE, Parametre Kümesi'ne dx bağlı
wb.set_cell_settings('B1', {
    'method': 'lhs', 'ranges': {'P1': [40, 60]}, 'samples': 5,
    'seed': 0, 'replace': True, 'run': True})
update_project()                                          # A sistemi (DOE hariç)
run_doe('B1')                                             # DOE'yi çalıştır
save(r'D:\calismalar\boru_doe.wbpj')
```

Anahtar adları (`D`, `P1`) örnektir. Gerçek adlar kullandığınız MitCad modeline göre değişir. Betik `--fake` ile önce sahte motorlarda denenebilir.

---

## 8. Proje dosya düzeni

Bir proje iki parçadan oluşur:

```
boru.wbpj                  proje dosyası (JSON, "format": "mtag-workbench/1")
boru_files\
  dp0\                     geçerli tasarım noktasının hücre dizinleri
    FFF\geometry\          sistem dizini (FFF) ve hücre tipi
    FFF\mesh\
    FFF-1\setup\           aynı şablondan ikinci sistem: FFF-1
  dp1\ ...                 tasarım noktaları (saklanıyorsa)
  user_files\              kullanıcı dosyaları
  journal.py               işlem günlüğü
```

- Proje dosyası ve `_files` klasörü birlikte taşınmalıdır. Yalnızca `.wbpj` taşınırsa hücre sonuçları eksik kalır.
- **Farklı Kaydet** `_files` klasörünü yeni konuma kopyalar.
- Kaydedilmemiş proje geçici bir klasörde çalışır. Kaydettiğinizde bu dosyalar proje klasörüne kopyalanır.
- Büyük veriler (STEP, ağ, vaka dizini) ilgili hücre klasöründe tutulur. Proje dosyası yalnızca ayarları ve bağlantıları içerir.
- **Dosya ▸ Arşivle…** projeyi `.wbpz` (zip: `.wbpj` ve `_files`) olarak paketler.

---

## 9. Sorun giderme

| Belirti | Olası neden ve çözüm |
|---|---|
| Geometri düzenlemesi sonuca yansımadı. | persistCAD'de **designLoop için kaydet** yapılmadan pencere kapatılmıştır. Kaydedip yeniden kapatın. |
| Ağ ayarları alınmadı. | MiHAD Mesher'de **Projeyi kaydet** yapılmamıştır. Kaydedip GUI'yi kapatın. |
| MiHAD Mesher'da ağ ürettim ama Ağ hücresi güncel görünmüyor. | Mesajlar panelindeki nedene bakın: ağ geçersiz, ayarlar ağdan sonra değişti, geometri değişti ya da proje kaydedilmedi. Geçerli ağı üretip MiHAD Mesher'da **Kaydet**'e basın ya da Workbench'te **Güncelle** ile ağı ürettirin. |
| Yerel yeniden ağlama açık ama her güncellemede tam ağ üretiliyor. | Mesajlar'daki `yerel yeniden ağ yapılamıyor` ya da `neden:` satırına bakın: `polyMesher.exe` eski (`--faces-json` / `--split` yok; güncel kaynaktan yeniden derleyin), çalıştırma konumu HPC, değişiklik alanın büyük kısmını kaplıyor ya da yamalar yüz numarasına çözülemedi. |
| Yama (patch) beklenenden farklı eşleşti. | Yüz adları birbirinin alt dizesidir. Yüz adlarını benzersiz yapın. Mesajlar'daki uyarıya bakın. |
| `.pcad` geometrisinde adlandırılmış seçimler eksik görünüyor. | Arayüz `.pcad` dosyasını persistCAD çalıştırıcısının kabul ettiği `.pcapp` biçimine dönüştürür. Adlandırılmış seçimlerin bu dönüşümde taşındığı ilk kullanımda tam doğrulanmamıştır. Geometri çıktısında adlandırılmış seçimleri ve Ağ yamalarını kontrol edin. |
| Çözüm "tamam" ama Mesajlar'da uyarı var. | `reconstructPar` ve başlangıç alanı aktarımı (bkz. 5c) hataları uyarı olarak geçilir. Çözümün günlük dosyasını (Çözüm hücresinin çıktısı `log`) kontrol edin. |
| Alan görüntüleri beklenenden farklı. | MiHAD CFD yama alanlarını pyvista yerine `pmgui.foam_binary` modülüyle okur. Görüntü farkı fark ederseniz not edin. |
| Hücre "motor bulunamadı" ya da araç bulunamadı diyor. | Seçenekler'deki dizinleri ve Python yollarını kontrol edin. `foam_root` boşsa OpenFOAM çalışma zamanı üç klasörde aranır. |
| Güncelleme sürerken şema değiştirilemiyor. | Güncelleme bitene kadar bekleyin ya da **Durdur** kullanın. |
| Hücre "Kesildi" durumunda. | Önceki oturumda yarıda kalmıştır. **Güncelle** ile yeniden çalıştırın. |
| DOE ya da Optimizasyon Proje Güncelle ile çalışmıyor. | Bu hücreler Proje Güncelle'ye dahil değildir. Kendi **DOE'yi Güncelle** ya da **Çalıştır** düğmesini kullanın. |
| Hata ayrıntısı nerede? | Mesajlar paneli: her satırın **Kaynak** sütunu hücreyi gösterir. Yalnız uyarı/hata filtresi ve **Mesajları Kaydet…** (Araçlar menüsü) kullanılabilir. |

---

## 10. Sahte motor kipi ile deneme

Bileşen araçları kurulu değilse ya da uygulamayı denemek istiyorsanız sahte motor kipini kullanın. Bu kipte persistCAD, MiHAD Mesher ve MiHAD CFD yerine kısa formüllerle hesap yapan sahte motorlar çalışır (ör. hacim, hücre sayısı, basınç düşümü). Şemadaki bağlantılar, durumlar, parametreler ve tasarım noktaları gerçek kipteki gibi davranır.

- GUI ile: `python run_workbench.py --fake`
- Ortam değişkeniyle: `MTAGWB_FAKE_ENGINES=1`
- Batch ile: `python run_workbench.py -B -R ornek.py --fake`
- Her güncellemeye gecikme eklemek için: `MTAGWB_FAKE_DELAY=<saniye>` (gecikme iptal edilebilir)
- Sahte motorlarda hata üretmek için `workbench\engines\fake.py` içindeki `fail` ayarına bakın.

Geliştiriciler için: Test paketi Linux'ta `QT_QPA_PLATFORM=offscreen` ile çalışır.


---

## 11. OSCAR Private ile akış analizi (emekli)

> OSCAR Private emeklidir; yeni sistem eklenemez. Bu bölüm eski projeler içindir. Yeni işlerde MiHAD (Corrected) kullanın.

OSCAR Private, TEI'nin özgün C++ sonlu hacim çözücüsüdür; OpenFOAM kurulumu gerektirmez. Workbench'te iki şablonla kullanılır: **Akış Analizi (OSCAR Private)** (`fluid_flow_private`: Geometri, Ağ, Kurulum, Çözüm, Sonuçlar) ve bileşen olarak **OSCAR Private Çözücü** (`oscar_private`: Kurulum, Çözüm, Sonuçlar). Kurulum ve sonuç arayüzü OSCAR Private'a ait MiHAD CFD kopyasıdır (`bilesenler\oscar_private\GUI`, pencere başlığı "OSCAR Private CFD"); MiHAD CFD'deki MiHAD CFD ile aynı görünür.

### 11.1 Akış

1. **Kurulum**: Hücreye çift tıklayın; MiHAD CFD kopyası açılır. Modeli kurup kaydedin (`foamstudio.json`). **Güncelle** ile `workbench\engines\oscar_private_foamstudio.py` bu modeli OSCAR Private vakasına (`case.json`) çevirir ve `oscar_private --check` ile denetler. Desteklenmeyen bir seçim hata olarak Mesajlar'a düşer (aşağıdaki tablo).
2. **Çözüm**: Kurulum vakasını kopyalar, modeli yeniden çevirir ve OSCAR Private çözücüsünü koşar. Sonuçlar OpenFOAM biçimli `<N>/` alan dizinleri, `postProcessing` raporları ve `foamstudio_residuals.json` (MiHAD CFD kalıntı grafiği) olarak yazılır.
3. **Sonuçlar**: Hücreye çift tıklayınca MiHAD CFD kopyası (ya da hücre ayarına göre ParaView) açılır. Rapor tanımları (kütle debisi, ortalama basınç vb.) parametre olarak dışarı verilebilir.

Sınır koşulu, malzeme, iterasyon sayısı gibi değerleri parametre yapmak MiHAD CFD akışındakiyle aynıdır (`boundaries.<ad>.velocity` vb.). Örnek: `ornekler\catal\olustur_private.py` (çatallanma örneğinin OSCAR Private sürümü).

### 11.2 MiHAD CFD kopyasında desteklenenler ve desteklenmeyenler

Desteklenmeyen seçenekler kopyada gri ve seçilemezdir (ipucu: "OSCAR Private bu seçeneği desteklemiyor"). Tablonun kaynağı `bilesenler\oscar_private\GUI\foamstudio\core\capabilities.py` ile çevirici `oscar_private_foamstudio.py`dir; ikisi birebir eşleşir.

| Konu | Desteklenen | Desteklenmeyen (çeviride hata) |
|---|---|---|
| Çözücü / zaman | Basınç tabanlı, sürekli rejim, SIMPLE | Yoğunluk tabanlı çözücü, zamana bağlı çözüm |
| Yerçekimi | Enerji kapalıyken | Enerji açıkken yerçekimi (kaldırma) |
| Türbülans | Laminer, k-ω SST | k-ε türleri, Spalart-Allmaras, LES (SAS/DES, RSM, geçiş, inviscid), standart k-ω |
| Duvar yaklaşımı | standard, spalding, low-re | Enhanced Wall Treatment |
| Enerji | Açık/kapalı (sabit özellikli akışkan), tek bölgeye ısı kaynağı (tüm alana uygulanır) | Birden çok bölgede ısı kaynağı |
| Malzeme | Sabit yoğunluk ve viskozite, tek akışkan | İdeal gaz, Boussinesq, Sutherland; birden çok malzemeli bölge |
| Fizik modelleri | - | Tür / FGM yanma, ayrık faz (sprey/DPM), ateşleme |
| Sınırlar | velocity-inlet, mass-flow-inlet, pressure-outlet, symmetry, empty; duvar no-slip / hareketli | pressure-inlet (toplam basınç), cyclic, wedge, constraint; kaymalı (zero-shear) duvar |
| Isıl duvar koşulu | heat-flux, temperature, convection | - |
| Giriş türbülansı | intensity + length-scale / hydraulic-diameter / viscosity-ratio, k-ω değerleri | - |
| Yöntemler | Momentum birinci / ikinci mertebe upwind; kalıntı ölçütleri | quick, bounded-central, central |
| Başlatma | Standart | Hibrit (potentialFoam), bölgesel başlatma (Patch / setFields) |
| Raporlar | Yüzey, hacim, kuvvet raporları | - |
| Ağ | Hazır polyMesh klasörü, MiHAD Mesher çıktısı | Fluent `.msh` doğrudan içe aktarma ve OpenFOAM aracı gerektiren menüler (Check, Quality, Scale, Transform, Renumber, Box Mesh, Reconstruct Case, VTK, decomposePar) |
| Workbench ayarları | - | Serbest akım (`freestream`), kuvvet katsayısı (`forceCoeffs`) ayarları |

### 11.3 Uyarılar

- **Her çözüm baştan başlar.** OSCAR Private her koşuda başlangıç değerlerinden başlar; önceki çözümden devam (restart) yoktur. Workbench Çözüm hücresi de eski sonuçları temizleyip yeniden çevirir.
- **Seri çözücü.** Çekirdek sayısı 1'den büyük istenirse çeviri "seri çalışır" uyarısı verir; paralel (decomposePar) yoktur. Yakınsama sonrası ortalama (`average_iterations`) da desteklenmez.
- **Isıl duvar fonksiyonu.** OSCAR Private ısıl duvar fonksiyonu Jayatilleke (P-fonksiyonlu) kullanır; FoamStudio/OpenFOAM `alphatWallFunction` kullanır. Enerji açık, türbülanslı ve ısı geçişli duvarlarda (low-re hariç) duvar ısı geçişi OpenFOAM sonuçlarından farklı çıkabilir; çeviri bunu bilgi olarak bildirir. Isı geçişi karşılaştırmalarında bu farkı hesaba katın.
- **Çarpık / dik olmayan ağlarda karşılaştırma.** OSCAR Private gradyanı ağırlıklı en küçük karelerdir; OpenFOAM varsayılanı Gauss linear'dır. k-ω konveksiyonu her zaman birinci mertebe upwind'dir. Yüksek çarpıklık ya da dik olmama olan ağlarda OpenFOAM (Gauss linear) ile sonuçlar birebir örtüşmez; kıyaslarken ağ kalitesini (max non-orthogonality, skewness) kontrol edin ve farkı çözücü farkı olarak yorumlamadan önce ağı iyileştirin.
- **Hız ölçütleri.** U bileşenleri ve k/omega için ayrı ölçütler verilse de OSCAR Private tek ölçüt olarak en büyüğünü kullanır.

### 11.4 MiHAD CFD'deki Calculate ile Workbench Çözüm hücresi

| | MiHAD CFD kopyasında **Calculate** | Workbench **Çözüm** hücresi |
|---|---|---|
| Nerede koşar | Kurulum vakası dizininde (Kurulum hücresinin vakası) | Kurulum vakasının kopyasında (hücrenin kendi çalışma dizini) |
| Eski sonuçlar | Vaka dizinindeki eski `<N>/` ve `postProcessing` silinir | Kopyada eski sonuçlar temizlenir; Kurulum vakası değişmez |
| Parametreler | Modeldeki değerler | Parametre kümesi / DOE / optimizasyon değerleri (ör. iterasyon sayısı) uygulanarak yeniden çevrilir |
| Hücre durumu / çıktılar | Workbench hücre durumunu ve çıktı parametrelerini güncellemez | Durum, yakınsama, kalıntılar ve çıktı parametreleri hücreye işlenir; DOE ve optimizasyon yalnız bunu kullanır |
| Kullanım | Kurulumu denemek, kalıntıları canlı izlemek | Kayıtlı sonuç ve tasarım noktası hesabı |

Calculate sonuçları Workbench parametrelerine yansımaz; tasarım noktası ve optimizasyon için Çözüm hücresini güncelleyin.

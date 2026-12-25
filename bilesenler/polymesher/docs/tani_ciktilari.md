# Tanı çıktıları: kötü hücre kümeleri, katman / sütun alanları, `polymesher_tani.json`

Amaç: sınır dışı kalan hücrelerin nerede ve hangi türde olduğunu, ağ açılınca doğrudan görmek. Kod: `pm_tani.hpp`
(saf kurallar ve dosya metinleri; birim testi `tests/cpp/tani_tests.cpp`), `pm_tanihost.hpp` (son ağdan girdi
toplayan yapıştırıcı), çağrı `polyMesher.cpp` WRITE aşamasında, ağ dosyalarından sonra. Uçtan uca test:
`tests/test_tani.py`.

Ağ dosyaları (`points`, `faces`, `owner`, `neighbour`, `boundary`) bu özellikten etkilenmez: tanı yalnız okur,
ayrı dosyalara yazar. Tüm döngüler seridir; çıktı iş parçacığı sayısından bağımsızdır.

## Anahtarlar

| cfg | değerler | varsayılan | ne yazar |
|---|---|---|---|
| `diagSets` | `auto` \| `on` \| `off` | `auto` | `constant/polyMesh/sets/*` kümeleri ve `<çıktı>/polymesher_tani.json` |
| `diagFields` | `on` \| `off` | `off` | `<çıktı>/0/katmanNo`, `0/sutunNo`, `0/taniKodu` (`volScalarField`, ASCII) |

- `auto`: kümeler ve JSON yalnız sınır dışı bir şey varsa yazılır: "cells below the limits" > 0, ya da
  `maxNonOrtho` / `maxSkewness` üstü yüz var, ya da ortogonal kalitesi 0,1 altında hücre var (`[POLYQ] esik_alti`).
  Temiz ağda hiçbir dosya yazılmaz ve günlüğe satır eklenmez.
- `on`: JSON her zaman yazılır; boş küme dosyası hiçbir kipte yazılmaz.
- `off`: hiçbir şey yazılmaz, hiçbir dosyaya dokunulmaz.
- Ortam değişkeni `PM_TANI=off|auto|on|alan` iki anahtarı da ezer (`off` / `0`: kapatma anahtarı; `alan` / `full`:
  `on` + alanlar). Tanınmayan değer yok sayılır.
- Yalnız OpenFOAM çıktısında (`output openfoam <vaka>`) çalışır; yalnız Fluent çıktısı isteniyorsa yazılmaz.
- Eski koşudan kalan dosya: bu koşunun yazmadığı küme / alan / JSON, başlığında `polyMesher tani` notu taşıyorsa
  silinir (başka araçların, ör. `topoSet`'in yazdığı kümelere dokunulmaz). Böylece klasörde ağla tutmayan küme kalmaz.

## Kümeler (`constant/polyMesh/sets/`, OpenFOAM `cellSet` / `faceSet`, ASCII)

| ad | tür | içerik |
|---|---|---|
| `kotuHucreler` | cellSet | günlükteki "cells below the limits" hücreleri (`Quality::bad`); sayısı o satırla aynıdır |
| `nonOrthoHucreler` | cellSet | bir iç yüzü `maxNonOrtho` (varsayılan 70°) üstünde olan hücreler (yüzün iki hücresi de) |
| `carpikHucreler` | cellSet | bir yüzü `maxSkewness` (varsayılan 4) üstünde olan hücreler |
| `gecersizHucreler` | cellSet | sınır dışı sayılan ama yukarıdaki iki kümede olmayanlar: ters yüz piramidi, V ≤ 0, 4'ten az yüz |
| `dusukOQHucreler` | cellSet | ortogonal kalitesi 0,1 altındaki hücreler (`[POLYQ] esik_alti` sayısı) |
| `nonOrthoYuzler` | faceSet | `maxNonOrtho` üstü iç yüzler ("faces above 70 deg" sayısı) |
| `carpikYuzler` | faceSet | `maxSkewness` üstü yüzler ("above skewness" sayısı) |
| `gecersizYuzler` | faceSet | yüz piramidi ters olan yüzler |

`kotuHucreler` = `nonOrthoHucreler` ∪ `carpikHucreler` ∪ `gecersizHucreler` (birleşik küme). Kimlikler artan
sıradadır ve yazılan ağın (yeniden numaralamadan sonraki) hücre / yüz numaralarıdır. Ölçüm, yazılan ağ üzerinde
`checkQuality` ile yeniden yapılır (CHECK'teki aynı işlev, aynı sınırlar); sayılar günlükle tutmazsa `[TANI] note`
satırı ve JSON `notlar` girdisi yazılır.

Kullanım: `foamToVTK -cellSet kotuHucreler`, `paraFoam` "Include Sets", `topoSet` / `subsetMesh kotuHucreler`,
`checkMesh`'in kendi kümeleriyle (`nonOrthoFaces`, `skewFaces`) yan yana.

## Alanlar (`diagFields on`): neden `0/` altında `volScalarField`

Seçenekler kod okunarak karşılaştırıldı:

- ParaView'ın yerleşik OpenFOAM okuyucusu (`vtkOpenFOAMReader`, VTK 9.3 kaynağı) hücre dizilerini yalnız zaman
  klasörlerindeki alan dosyalarından (`volScalarField`, `volScalarField::Internal` ...) kurar; `constant/polyMesh`
  içinden yalnız ağ dosyalarını ve `cellZones` / `faceZones` / `pointZones` okur. `sets/` klasörünü ve
  `constant/polyMesh` altındaki serbest `labelList` dosyalarını (ör. `hucreEslesme` biçimi) okumaz.
- FoamStudio (`GUI/foamstudio/ui/graphics.py`) aynı okuyucuyu `pyvista.OpenFOAMReader` ile kullanır; alan listesi
  `internalMesh` bloğunun `cell_data` anahtarlarıdır. Yani FoamStudio'da da yalnız zaman klasöründeki alan görünür.

Bu yüzden katman / sütun kimlikleri `labelList` olarak değil, `0/` altında `volScalarField` olarak yazılır: iki
arayüzde de ek adım olmadan hücre dizisi olarak görünür. `volScalarField::Internal` yerine tam `volScalarField`
seçildi: eski ParaView sürümleri de okur ve sınır yüzleri sahibi olan hücrenin değerini taşır (`calculated`), yani
duvar yaması `katmanNo` ile boyanınca katmanlı (1) ve katmansız (0) duvar yüzleri doğrudan ayrılır. `cyclic` /
`symmetry` yamalarında yalnız `type` yazılır.

| dosya | değer |
|---|---|
| `0/katmanNo` | 0 = çekirdek, 1..n = duvardan itibaren katman numarası (`BlJoin::cellLayer`) |
| `0/sutunNo` | katman sütununun kimliği (`BlJoin::cellColumn`: bir duvar düğümünün / çokgen duvar yüzünün sütunu), çekirdekte -1 |
| `0/taniKodu` | bit toplamı: 1 non-ortogonal, 2 çarpık, 4 geçersiz / diğer, 8 ortogonal kalite < 0,1; temiz hücre 0 |

`katmanNo` / `sutunNo` yalnız katmanlı (BL-first) ağda yazılır; `taniKodu` her ağda. Kümeler yerleşik ParaView
okuyucusunda görünmediği için kötü hücreleri orada görmenin yolu `taniKodu` alanıdır (Threshold > 0).
Not: `0/` klasörü ParaView'da "0" zaman adımı olarak görünür; çözücü bu dosyaları okumaz.

Tutarlılık (JSON `katman` bloğu): her sütunda katmanlar 1..n birer kez bulunur (`tutarli`), dolayısıyla
`sutun_yukseklikleri_toplami` = `katman_hucre`; tüm sütunlar tam ise `katman_hucre` = katman sayısı × `sutun`.

## `polymesher_tani.json` (şema `polymesher-tani/1`)

- `sinirlar`: `maxNonOrtho`, `maxSkewness`, `oq_esik`.
- `sayilar`: hücre / yüz sayıları ve her kümenin eleman sayısı (boş olanlar 0).
- `gunluk`: CHECK satırlarındaki sayılar (`sinir_disi_hucre`, `nonortho_yuz`, `carpik_yuz`, `oq_esik_alti`).
- `katman`: `var`, `katman_hucre`, `sutun`, `en_buyuk_katman`, `katman_basina_hucre`, `tutarli`.
- `alanlar`: yazılan alan dosyaları. `notlar`: uyarılar.
- `kumeler`: boş olmayan her küme için `ad`, `tur`, `dosya`, `olcut`, `sayi`, `tur_sayilari`, `kutu` (`min`, `max`:
  kümenin hücre / yüz noktalarının sınırlayıcı kutusu) ve `en_kotu` (en çok 10 kayıt, en kötü başta, eşitlikte
  küçük kimlik önce).
  - hücre kaydı: `hucre`, `merkez`, `deger` (kümenin ölçütü), `nonortho_derece`, `carpiklik`, `oq`, `tur`,
    `katman`, `sutun`.
  - yüz kaydı: `yuz`, `merkez`, `deger`, `tur`, `sahip`, `komsu`.
- Tür: hücrede `katman` (katman içi), `gecis` (bir katman hücresiyle yüz paylaşan çekirdek hücresi),
  `cekirdek`; yüzde `katman` (iki yanı katman), `gecis` (katman - çekirdek), `cekirdek`, `sinir`.
- `merkez` ve `kutu` yazılan `points` dosyasının birimindedir (`scale` uygulanmış).

Günlük satırı: `[TANI] kume=<n> <ad>=<sayı> ... ; kotuHucreler: katman .., gecis .., cekirdek ..; ozet <json>`.

## Arayüzde ve MCP sunucusunda kullanım

**polyMesher arayüzü** (`pmgui/tani.py`, `pmgui/ayar_widgets.py` `TaniSummary`, `polymesher_gui.py` `_tani_refresh` /
`_tani_overlay`; test `tests/test_tani_gui.py`). Gösterilen hacim ağının vaka klasöründe `polymesher_tani.json` varsa
Hacim Ağı panelinde, "Hacim geçişi" özetinin altında **Kötü hücreler (tanı)** bölümü açılır:

- üst satır: sınır dışı hücre sayısı (katman / geçiş / çekirdek dağılımıyla), sınır üstü yüz sayıları, ortogonal kalitesi
  eşiğin altındaki hücre sayısı;
- küme listesi: boş olmayan kümeler (`Sınır dışı hücreler (kotuHucreler): n` ...); seçilen kümenin tür sayıları ve kutusu;
- tablo: kümenin en kötü kayıtları (en çok 10). Hücre kümesinde Hücre, Tür, Katman, Sütun, Değer, Merkez; yüz kümesinde
  Yüz, Tür, Sahip, Komşu, Değer, Merkez. Çekirdek hücresinde katman / sütun `-` yazılır. Merkez ve kutu ağ dosyasının
  (`points`) birimindedir;
- **Kümeyi 3B görünümde göster**: seçili kümenin hücrelerini (kümenin dış yüzleriyle: bir yanı kümede, öbür yanı dışında olan
  iç yüzler ve kümedeki hücrelerin sınır yüzleri) ya da yüz kümesinin yüzlerini görüntüleyicinin katman (overlay)
  düzeneğiyle vurgular; kimlikler `constant/polyMesh/sets/<ad>` dosyasından okunur. Tablodan bir satır seçilirse yalnız o
  hücre / yüz vurgulanır. Küme dosyası yoksa JSON'daki `en_kotu` kayıtları gösterilir. İçte kalan hücreler için Saydam
  gösterimi ya da Kesit Düzlemi kullanılır. Periyodik çift önizlemesi aynı katmanı kullanır; önizleme gösterilirken onun
  önceliği vardır, bitince küme geri gelir.

Dosya yoksa, bozuksa ya da hücre / yüz sayısı gösterilen ağla tutmuyorsa bölüm görünmez; arayüz eskisi gibi çalışır. Arayüzün
kendi koşusunda `polymesher_tani.json` ağla birlikte vaka klasörüne taşınır (kümeler `constant/polyMesh` ile birlikte gelir); bu
koşu dosyayı yazmadıysa eski kopya silinir. Arayüz `diagSets` / `diagFields` satırlarını cfg'ye yazmaz (arka uç varsayılanı
`auto` / `off` geçerlidir); iki anahtar `pmgui/rev_deps.py` içinde "hiçbir çıktıyı eskitmez" sınıfındadır ve ipuçları
`pmgui/run_settings.py` `TIPS` içindedir. `diagFields on` ile yazılan `0/` alanlarını arayüz taşımaz ve göstermez.

**MCP sunucusu** (`mcp_servers/polymesher/polymesher_mcp/tani.py`; `mcp_servers/polymesher/README.md` "Tanı çıktıları"):
`get_mesh_result` sonuca kısa `tani` bloğunu ekler (sayılar; küme başına ad, sayı, kutu, tür sayıları, en kötü 3 kayıt);
`check_mesh_quality` dosya varsa kötü hücre / yüz yerlerini ağı yeniden okumadan oradan verir (`source: tani_json`), yoksa
ölçütleri hesaplar (`source: computed`).

## Maliyet

Kümeler yazılacaksa son ağda bir ek `checkQuality` geçişi ve hücre → yüz listesi kurulur (WRITE içinde
`WRITE: tani` zamanlayıcısı). Temiz ağda `auto` kipinde hiçbir hesap yapılmaz; katmanlı ağda yeniden numaralama
permütasyonu (hücre başına 4 bayt) WRITE sonuna kadar tutulur.

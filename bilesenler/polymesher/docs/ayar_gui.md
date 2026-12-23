# Çalıştırma ayarları (GUI)

Bu belge, polyMesher GUI'sindeki yüzey / hacim / düzlemsellik / dual temizliği seçeneklerini ve sonuç özetlerini anlatır.
Kod: `pmgui/run_settings.py` (varsayılanlar, cfg satırları, gri kalma kuralları), `pmgui/run_log.py` (günlük ayrıştırma),
`pmgui/ayar_widgets.py` (özet bileşenleri). Hepsi Qt'den bağımsız test edilir (`tests/test_run_settings.py`,
`tests/test_run_log.py`); pencere testi `tests/test_ayar_gui.py`, uçtan uca betik `bench/e2e_ayarlar.py`.

## Temel ilke

- Hiçbir şeye dokunulmamış proje, eski GUI ile **aynı cfg**'yi yazar (altın dosyalar: `tests/data/ayar/gui_varsayilan_*.cfg`).
  Bir satır yalnız değer arka uç varsayılanından farklıysa yazılır; arka uç iki projede de aynı ağı üretir (bayt düzeyinde doğrulandı).
- Arka ucun yok saydığı bir kombinasyonda seçenek **gri** olur, ipucu nedenini söyler ("Kullanılamıyor: ...") ve cfg'ye yazılmaz.
- Eski proje dosyaları yüklenir; eksik anahtarlar varsayılan alır.
- Seyrek kullanılan seçenekler kapalı (daraltılmış) gruplardadır.

## Üç ayrı büyüme denetimi

| Denetim | Yer | cfg | Varsayılan | Sınır |
|---|---|---|---|---|
| Uzunluk büyüme oranı | Yüzey paneli (Hacim panelinde aynı değerin yansıması) | `growthRate g` | 1.2 | g ≥ 1 (1 = sabit boyut) |
| Komşu hacim oranı sınırı | Hacim Ağı paneli | `maxVolumeRatio τ` | kapalı (0) | τ > 1; en küçük kutu değeri "kapalı" |
| Katman kalınlık büyümesi | Sınır Tabakası paneli | `layers n N growth r ...` | 1.2 | r ≥ 1 |

Üçü birbirinden bağımsızdır. Uzunluk oranı g bir hacim oranı değildir (izotrop ölçekte hacim g³; 1.2 → 1.728) ve komşu hücrelerde
zorlanmaz. τ yalnız hacim ağında, ortak yüz paylaşan hücre çiftleri için R = max(Vi/Vj, Vj/Vi) sınırıdır. Uzunluk büyüme oranı
iki panelde aynı durumu paylaşır (biri değişince diğeri eşlenir).

## Yüzey paneli

Yüz boyutlandırma `auto | uniform | graded | local`. `local` seçilince yüz başına yerel boyut kullanılır; `faceSizeRatio` kullanılmaz
(gri) ve eğrilik boyutlaması dolaylı olarak açıktır.

Gelişmiş (kapalı grup):

| Denetim | cfg | Varsayılan | Not |
|---|---|---|---|
| Eğrilik boyutlaması | `surfaceCurvature on` | kapalı | `local` iken zaten açık (gri) |
| Yüzey içi büyüme | `surfaceGrowth g` / `surfaceGrowth off` | arka uç (1.2) | yalnız bir yüzey boyut isteği varken etkili |
| Boşluk hücre sayısı | `gapCells N [patches a b ...]` | 0 (kapalı) | yamalar listesi ve açı yalnız N > 0 iken |
| Boşluk açısı | `gapAngle derece` | 45 | 0-90 |
| Dar yüz hücre sayısı | `narrowFaceCells N` | 0 | |
| Özellik kenarı | `featureEdges wall` / `featureEdges union` (v29) | cap | yalnız BL-önce + katman; yalnız hacim çalıştırmasında yazılır |
| CAD yüz sınırı özellik kenarı | `cadFeatures off` (v33.2) | açık | yalnız kapatılınca cfg'ye yazılır (`off` = v33.1 davranışı); her yöntemde geçerli (BL-önce, legacy, katmansız), gri olmaz; yalnız hacim çalıştırmasında yazılır |
| Yüzey iyileştirme | `surfaceImprove on` | kapalı | yüzey çalıştırmasına da uygulanır |

Sonrasında "Yüzey özeti" `[SURF]` satırlarından okunur (eğrilik, yakınlık, dar yüz, yüz içi büyüme, alan, iyileştirme). Dar yüzde
düğümler istenen boyuta ulaşamıyorsa (minSize) uyarı gösterilir.

## Hacim Ağı paneli

- **Gelişmiş: hacim boyut alanı** (kapalı grup): `sizeSources wall|cap`, `capStart on`, `capThicknessRatio` (3), `capGapCells` (2),
  `sizeGrowth envelope|graph|source`, `sizeFieldMode geometric|field`, `volumeSizeScale` ((0, 1], 1).
  `capStart` ve `sizeSources cap` "deneysel öneri"dir (yalnız swirler üzerinde ölçüldü). `capStart` açıkken `sizeSources cap` kendiliğinden
  gelir, ayrıca yazılmaz. Kapak seçenekleri yalnız BL-önce ve etkin katman varken, ve zarf yalnız `faceSizing auto/local` iken
  yenilenir; aksi halde gri. `sizeFieldMode`, zarf (`envelope`) ile etkisizdir (gri).
- **Yüz düzleştirme**: `planarFaces off` (varsayılan açık), `facePlanarTol` (0.05, > 0), `planarSplit off`, `planarStrict on`.
  `planarStrict` kalite sınırlarının önüne geçer; seçilince uyarı görünür. Kapalıyken öteki üçü gri ve yazılmaz.
- **Dual temizliği**: `edgeMerge`, `smallFace`, `smoothTarget`, `smoothPerturb` (hepsi varsayılan açık; kapatınca `<anahtar> off`).

## Sonuç özetleri

- **Aşama listesi** "Yüz düzleştirme" (PLANAR) aşamasını POLYQUALITY ile CHECK arasında gösterir; `planarFaces off` ise "atlandı (kapalı)".
- **Yüz düzleştirme sonucu** `[PLANAR]` satırından: başlangıç/sonra tolerans üstü yüz, taşınan nokta, kesilen/eklenen yüz, en kötü W
  (önce → sonra). Hâlâ tolerans üstü yüz kalırsa "⚠" ve nedeni (kalite sınırı / alan-köşegen) gösterilir.
- **Hacim geçişi** `[VOLRATIO]` ve `[IFACE]` satırlarından. R (yüz başına) ve SC (hücre başına) iki ayrı tablodur;
  R için tümü / core–core / BL–core / BL–BL, SC için tümü / core / BL. Sınır girilmişse "τ üstü" sütunu (⚠) eklenir ve yalnız o hücre renklenir;
  sınır yoksa renk/uyarı yoktur ("yalnız rapor"). BL–çekirdek arayüzü için d_n / t_N ve d_t / h_kap gösterilir. Eski arka uç günlüğünde
  bu bölümler gizlidir.
- **Kötü hücreler (tanı)** vaka klasöründeki `polymesher_tani.json` dosyasından (günlükten değil): sayılar, küme seçimi, kümenin
  en kötü hücreleri / yüzleri (tür, katman, sütun, değer, merkez) ve "Kümeyi 3B görünümde göster" kutusu. Dosya yoksa (eski arka uç,
  temiz ağ) bölüm gizlidir. Ayrıntı: `docs/tani_ciktilari.md` "Arayüzde ve MCP sunucusunda kullanım".
- Proje kaydı, etiket satırlarını saklar; yüklenince özetler yeniden dolar.

## Eskime (stale) kuralları

- Yüzey anahtarları (growthRate, faceSizing, surfaceCurvature, surfaceGrowth, gapCells/Patches/Angle, narrowFaceCells,
  surfaceImprove): yüzey ve sonrası eskir.
- Hacim anahtarları (maxVolumeRatio, boyut alanı, düzleştirme, dual, **featureEdges**, **cadFeatures**): yalnız hacim eskir.
  featureEdges ve cadFeatures kontrolleri yüzey panelindedir ama hacim durumunda saklanır ve yalnız hacim cfg'sine yazılır.
  cadFeatures varsayılan açıktır ve açıkken cfg'ye satır yazılmaz (v33.2 öncesi projelerin cfg'si bayt eşit kalır);
  eski proje dosyalarında anahtar yoksa açık okunur.

## Ekran görüntüleri (`docs/ayar_gui/`)

01-03 yüzey (gelişmiş kapalı/açık, özet); 10 hacim grupları kapalı; 11-13 üç büyüme denetiminin ipuçları; 14, 18 boyut alanı (capStart);
15, 17, 24 düzleştirme (açık, sıkı uyarı, tol 0.02); 16 dual; 20 aşama listesi; 21 düzleştirme sonucu; 22-23 hacim geçişi (sınırsız / sınırlı).
Yeniden üretmek için: `xvfb-run -a -s "-screen 0 1600x1300x24" python3 bench/e2e_ayarlar.py`.

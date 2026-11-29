# Arayüz: BL-önce sınır tabakası denetimleri, aşama listesi ve BL sonuç tablosu

Arka uçtaki BL-önce akışının (yüzey → BL prizmaları → çekirdek tet → dual poly → BL/çekirdek birleşimi → kalite →
denetim → yazma, bkz. `bl_once_mimari.md`) arayüzdeki karşılığı. Kod: `pmgui/bl_settings.py` (ayarlar ve cfg
satırları), `pmgui/bl_log.py` (günlük ayrıştırıcı, Qt'siz), `pmgui/bl_widgets.py` (aşama listesi, sonuç özeti),
`polymesher_gui.py` (`_panel_layers`, `_bl_method_changed`, `_volume_done`). Ekran görüntüleri: `docs/bl_gui/`.

## 1. Sınır Tabakaları Ekle paneli

| Denetim | Seçenekler (varsayılan kalın) | cfg satırı |
|---|---|---|
| Yöntem | **BL-önce (önerilen)** / eski yöntem (poly ağından sonra) | `layerMethod first` / `layerMethod legacy` |
| Kalınlık modu | **geçiş oranı** / en-boy oranı / ilk yükseklik | `layers ... transition <t>` / `aspectRatio <A1>` / `firstHeight <h1>` |
| Katman sayısı, Büyüme oranı | **4**, **1.2** | `layers n <N> growth <r> ...` |
| Mod değeri (seçili moda göre tek alan) | geçiş oranı **0.272**, en-boy oranı A1 **5**, ilk yükseklik **0.1** (geometri birimi) | aynı satırda |
| Taban ölçüsü | **yerel (düğüm başına)** / yüz başına | `layerThickness local` / `face` |
| Büyütülecek bölgeler | işaretli duvar bölgeleri; hiçbiri işaretli değilse tüm duvarlar | `... patches <adlar>` |
| Gelişmiş (kapalı açılır bölüm) | İlk yüksekliği koru (**kapalı**), Mesafe düzeltmesi (**kapalı**), Sonlandırma **tam** / basamak, BL kayıt dosyası yaz (**açık**) | `layerKeepFirstHeight on/off`, `layerOffsetCorrection on/off`, `layerTermination full/stair`, kapalıysa `blRecord off` |

- Mod anlamları: geçiş oranı → son katman = oran × L_b; en-boy oranı → h1 = L_b / A1; ilk yükseklik → h1 her yerde
  aynı. L_b: duvar düğümünün komşu düğümlerine ortalama uzaklığı (yerel taban ölçüsü). İlk yükseklik modunda
  taban ölçüsü kullanılmadığı için "Taban ölçüsü" pasiftir.
- Eski yöntem seçilince: "en-boy oranı" seçeneği pasif olur (arka uçta yok), Gelişmiş bölümü pasif olur ve bu
  anahtarlar cfg'ye yazılmaz (eski yöntem kullanmaz). Panelde sarı bir not, sıranın BL-önce olmadığını söyler.
- Periyodik çift tanımlı ve katman açıksa panelde sarı uyarı çıkar: ağ **eski yöntemle** üretilir ve arayüz
  `layerMethod legacy` satırını açıkça yazar (arka uç da `layerMethod` satırı yoksa aynı geri dönüşü yapar ve NOTE basar).
- Periyodik çift + en-boy oranı veya eski yöntem + en-boy oranı: kırmızı uyarı; "Hacim Ağını Üret" iletişim kutusuyla
  durur (arka uç bu birleşimi reddeder).
- Katman kapalıysa veya duvar seçilmemişse hiçbir katman satırı yazılmaz; arka uç BL aşamasını atlar.

Proje dosyası (`layers` sözlüğü) yeni anahtarlar: `layerMethod`, `mode`, `aspectRatio`, `keepFirstHeight`,
`offsetCorrection`, `termination`, `blRecord`. Eski `method` anahtarı eski sürümler için moddan türetilerek yazılmaya
devam eder. Eski proje dosyaları açılır: eksik anahtarlar varsayılan alır; `method: uniform` olan eski proje
"ilk yükseklik" moduna, `smooth-transition` olan "geçiş oranı" moduna çevrilir. Yeni anahtarlar mevcut katman
anahtarları gibi yalnız hacim ağını "güncel değil" yapar (`layers.*` kuralı; cfg tarafında `rev_deps.CFG_RULES`).
Not: eski bir projede kaydedilmiş hacim ağı, ayar parmak izine yeni anahtarlar girdiği için yeniden açılışta
"güncel değil" görünür (arka uç yöntemi de değiştiği için bilinçli olarak güvenli taraf).

## 2. Aşama listesi (Hacim Ağını Üret paneli)

İş çalışırken `[STAGE]` satırlarından doldurulur. Durumlar simge + metinle gösterilir: bekliyor (boş daire),
çalışıyor (dönen ok, kalın ad), bitti + süre (onay işareti), atlandı + neden (atlayan ok), hata (kırmızı çarpı;
nedeni listenin altında ve ipucunda), iptal (uyarı üçgeni; İptal düğmesiyle durdurulan iş).

| Ad | Arka uç | Anlamı |
|---|---|---|
| Yüzey | SURFACE | CAD okunur, boyut alanı kurulur, üçgensel yüzey ağı üretilir |
| Bölgeler | REGIONS | Yüzey ağı denetlenir (kapalılık, manifold, yönlendirme); katman duvarları seçilir |
| Sınır tabakası | BL | Duvarlarda prizma sütunları üretilir; BL kaydı yazılır |
| Çekirdek tet | TET | Katmanların bıraktığı hacim tetlerle örülür |
| Tet iyileştirme | TETREFINE | Tetler doğrulanır, tet kalitesi ölçülür |
| Poly dönüşüm | POLY | Çekirdek tetlerinden dual çokyüzlü hücreler |
| BL birleşimi | BLJOIN | Prizma katmanları çekirdek poly ağıyla nokta nokta birleştirilir |
| Poly kalite | POLYQUALITY | Birleşik ağın kalite iyileştirmesi |
| Denetim | CHECK | Topoloji / hacim / kalite / katman denetimleri, katmanların nihai ölçümü |
| Yazma | WRITE | OpenFOAM / Fluent dosyaları ve kayıtlar |

- Katman yoksa "Sınır tabakası" ve "BL birleşimi" *atlandı* görünür. Eski yöntemde BL aşaması POLY'den sonra çalışır,
  BL birleşimi atlanır; liste sabit sırada kalır ve altına "Eski yöntem: ... SONRA eklendi" notu düşer.
- `[STAGE]` satırı vermeyen eski bir arka uçta liste "bekliyor"da kalır, iş bitince gizlenir ve not çıkar; ilerleme
  çubuğu her zamanki gibi `[1]..[7]` başlıklarından ilerler. İptal düğmesi ve ilerleme çubuğu değişmedi.

## 3. Sınır tabakası sonucu

İş bitince `[BL] final` satırlarından yama başına bir sütunlu tablo: Yüz, Tam (istenen katmanın tamamı), Geçiş
(katmanı eksik/kenarı çökmüş; "BL yok" demek değildir), Katmansız, d1, T (geometri biriminde), Büyüme (r21, r32 ...
eşitse tek değer), İzdüşüm ≤ 0 (`pozitif_olmayan_izdusum`), Sıra ihlali. Sıfır olmayan izdüşüm / sıra ihlali hücresi
"⚠" ve uyarı zemini ile işaretlenir; altındaki "Uyarılar" satırı aynı bilgiyi metin olarak verir.

- Tet kalitesi (`[TETQ]`, çekirdek tetleri) ve poly kalitesi (`[POLYQ]`, nihai ağın orthogonal quality'si) ayrı
  satırlardır; eşik altı hücre sayısı sıfır değilse satır "⚠" ile uyarı rengindedir.
- Kayıt dosyaları: BL kaydı (`bl_kayit.json`) ve çalışma kaydı (`polyMesher_kayit.json`) etkinleşen ağın yanına,
  `<çalışma klasörü>/<OpenFOAM klasörü>/` içine taşınır; "Aç" dosyayı, "Klasörü göster" klasörü açar. Başarısız işte
  çalışma kaydı `<OpenFOAM klasörü>_basarisiz_kayit/` içine alınır (önceki geçerli ağın yanına konmaz).
- Tablo ve aşama durumları projeyle kaydedilir (`workflow.blLog`); proje yeniden açılıp hacim ağı geri
  yüklenirse yeniden gösterilir.

## 4. Sınırlar

- Eski yöntemde `[BL] final` satırı yoktur, tablo çıkmaz (yalnız tet/poly kalitesi gösterilir).
- Başarısız işte arka uç çalışma kaydını yazar ama `[RECORD]` satırı basmaz; arayüz dosyayı bilinen yerinden alır.
- Kalite raporu metni (`[7] final mesh` sonrası) başarısız işte önceki geçerli ağın raporu olarak kalır.
- Yalnız açık tema var; renkler `pmgui/theme.py` belirteçlerinden gelir, durum hiçbir yerde yalnız renkle verilmez.
- Doğrulama: `tests/test_bl_log.py` (gerçek günlük parçaları + gerçek arka uçla cfg satırları),
  `tests/test_bl_gui.py` (panel, eski proje, güncel-değil kuralı), `bench/e2e_bl.py` (gerçek arayüz + arka uç, Xvfb).

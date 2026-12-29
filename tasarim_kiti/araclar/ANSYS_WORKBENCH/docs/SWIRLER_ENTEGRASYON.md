# Swirler Designer — Workbench entegrasyon sözleşmesi

Kullanıcı isteği (2026-11-29): Workbench'e bileşen tasarım araçları eklenecek. İlki radial–radial
swirler tasarım aracı (`C:\Users\ogrenci\Downloads\designLoop\components\cad`, bulutta kopyası
`/home/claude/swirler_src/cad`). Sol araç kutusunda yeni "Tasarım Araçları" bölümü ve altında
"Swirler Designer". Swirler Designer Geometri hücresine bağlanır, ürettiği geometriyi aktarır. Araçta
geometrik ve çalışma zarfı isterleri bulunur; isterler Parametre Kümesi'ne aktarılır. Swirler Designer
şemaya sürüklenmezse Workbench bugünkü gibi çalışır; sürüklenip bağlanırsa geometri ve parametreler
Swirler Designer'dan gelir.

## 1. Paketleme
- Araç `bilesenler/swirler/` altına kopyalanır (`.venv`, `__pycache__` hariç). Kaynağın korunması
  kuralları `bilesenler/swirler/AGENTS.md` ve `PROJECT_CONTEXT.md` içindedir: mühendislik modeli,
  birimler, tek parametre kaynağı (`swirler/params.py`), Türkçe PyQt5 Fusion arayüz ve üç panel düzeni
  korunur; yeni parametreler `params.py`'ye eklenir; değişen bağlam `PROJECT_CONTEXT.md`'ye işlenir.
- Python bağımlılıkları: `cadquery-ocp`, `matplotlib`, `PyQt5`, `vtk`, `numpy`.
  `requirements-swirler.txt` eklenir; `install_windows.bat` bunu Workbench ortamına kurar (kurulum
  başarısız olursa Workbench yine açılır, yalnız swirler hücresi "bileşen eksik" uyarısı verir).
- Bileşen eşitleme (`components_sync.py`): `designLoop\components\cad` → `bilesenler\swirler` daha yeni
  dosyaları aynalar (persistCAD/polyMesher/OSCAR'daki gibi).

## 2. Köprü komut satırı: `bilesenler/swirler/tools/wb_bridge.py`
Hepsi JSON yazar; çıkış kodu 0 = başarılı, 2 = tasarım hatası (geometrik hata), 1 = beklenmeyen hata.

```
python wb_bridge.py describe --out spec.json
python wb_bridge.py build --params in.json [--set key=value ...] --out-dir DIR [--no-cad]
python wb_bridge.py init --preset N --out params.json
```

`describe` → `spec.json`:
```json
{"schema": "swirler-wb/1",
 "params": [{"key","label","group","unit","default","min","max","kind": "float|int|bool|choice",
             "choices": [[value,label],...]|null, "publish": true|false, "requirement": true|false}],
 "outputs": [{"key","label","unit","publish": true|false}],
 "groups": ["..."]}
```
- `requirement: true` → "İsterler" grubu (yeni; aşağıda). `publish: true` → Workbench'te varsayılan
  olarak parametre kümesine yayınlanan girdi/çıktı (isterlerin tümü + başlıca tasarım değişkenleri +
  başlıca sonuçlar). Kullanıcı Workbench'te diğer parametreleri de yayınlayabilir.

`build` → `DIR/` içine:
- `params.json` (birleşik tam parametre seti, `save_json` biçimi),
- `swirler_cfd.step` — CFD akış alanı (`fluid_cfd`) tek katı; yüzey adları OpenFOAM yama adları
  (inlet / inlet_primary / inlet_secondary / outlet / wall_swirler / wall_plenum / wall_chamber /
  wall_nozzle). Workbench'in polyMesher hattı bu adları geometrik eşleştirme ile yamalara çevirir.
- `swirler_hardware.step` — donanım (+ nozul, liner) isimli gövdeler (bilgi/imalat için),
- `results.json`:
```json
{"schema":"swirler-wb/1","ok":true,
 "errors":[...],"warnings":[...],"infos":[...],
 "outputs":{"key":{"value":..,"unit":"..","label":".."}},
 "requirements":{"key":{"label":"..","value":..,"limit":..,"kind":"max|min|range","ok":true,"margin":..}},
 "files":{"cfd_step":"swirler_cfd.step","hardware_step":"swirler_hardware.step","params":"params.json"},
 "volumes":{...},"elapsed_s":..}
```
- `--no-cad`: yalnız hesap (results.json, params.json); CAD yok.
- Geometrik hata varsa (`DesignReport.has_errors`) CAD üretilmez, `ok:false`, çıkış kodu 2.

## 3. İsterler (yeni parametre grubu, `params.py` içinde `G_REQ = "İsterler"`)
Geometrik zarf: en büyük dış çap `req_max_od` (mm), en büyük eksenel uzunluk `req_max_len` (mm),
en küçük boğaz çapı/akış kesiti, en küçük cidar kalınlığı vb. — mevcut hesaplarla ölçülebilenler.
Çalışma zarfı: tasarım hava debisi `req_mdot` (kg/s) ve tolerans `req_mdot_tol` (%), en büyük
basınç düşümü `req_dp_max` (% veya Pa — mevcut çalışma koşulları grubuyla tutarlı), geometrik swirl
sayısı aralığı `req_swirl_min`/`req_swirl_max`, vb. Kesin liste swirler ajanınca, mevcut `compute()`
çıktılarına dayanarak belirlenir ve `describe`'da `requirement:true` ile işaretlenir. Çalışma koşulları
(P, T, ΔP) zaten mevcut gruptadır; isterler bunlara karşı **sınırlar**dır.
- `compute()` isterleri kontrol eder: ihlal = uyarı (kırmızı değil turuncu; geometrik hata değildir),
  sonuçlar panelinde "İsterler" bölümü (değer / sınır / pay / ✓✗). results.json `requirements`.
- Workbench tarafında her ister girdi parametresi olur; her isterin karşılığı ölçülen değer ve
  pay çıktısı (ör. `od_actual`, `req_max_od_margin`) çıktı parametresi olur → DX'te kısıt olarak
  kullanılabilir.

## 4. GUI düzenleme kipi (Workbench'ten çift tık)
`python app.py --params <proje>/…/swirler.json --wb-save <aynı yol>` (ya da ortam değişkeni
`SWIRLER_WB_SAVE`). Bu kipte:
- Pencere başlığında "— Workbench: <hücre>" ve araç çubuğunda/menüde **"Workbench'e Kaydet" (Ctrl+S)**.
- Kaydetme: parametre JSON'u `--wb-save` yoluna atomik yazılır; yanına `swirler.wb_stamp.json`
  (`{"saved_at":..., "sha":...}`) yazılır. Workbench bu damga ile değişikliği algılar.
- Pencere kapanırken kaydedilmemiş değişiklik varsa sorar.

## 5. Workbench tarafı
- Yeni hücre türü `CellType.SWIRLER_DESIGN` ("Swirler Tasarımı"), yeni sistem şablonu
  `swirler_designer` ("Swirler Designer", grup **"Tasarım Araçları"**; araç kutusunda Analiz/Bileşen
  Sistemleri'nden önce/sonra ayrı başlık). Sistem hücreleri: `Swirler Tasarımı` (ve isteğe bağlı
  `Parametreler` satırı ANSYS'teki gibi).
- Bağlantılar: Swirler Tasarımı → Geometri (persistCAD) hücresi (transfer); sürükleyip bir sistemin
  Geometri hücresine bırakma ya da sağ tık "Yeni sisteme aktar ▸ Akış Analizi (OSCAR)" ile
  zincir kurulur. Swirler sistemi Geometri hücresi olmayan hücrelere bağlanmaz.
- Motor `workbench/engines/swirler_design.py`:
  - create: proje-sahipli `swirler.json` (varsayılan ön ayar 0) hücre dizinine yazılır.
  - parameters: `describe` sonucundan; `publish:true` girdiler `P#` girdi parametresi, `publish:true`
    çıktılar çıktı parametresi olarak yayınlanır (ad = etiket, birim = birim). Hücre özelliklerinden
    başka parametreleri yayınlama/kaldırma.
  - update: Workbench parametre değerleri `--set` ile `wb_bridge.py build`'e verilir; çıktılar
    `outputs` (cfd_step, hardware_step, params, results) ve çıktı parametreleri. `ok:false` →
    hücre FAILED, mesaj = ilk geometrik hata; isterlerin ihlali uyarı mesajıdır (hücre güncel olur).
  - edit: §4'teki GUI kipini açar; damga değişince hücre girdileri `swirler.json`'dan yeniden
    okunur, yayınlanan parametrelerin geçerli DP değerleri güncellenir, hücre ve aşağı akış
    "güncelleme gerekiyor" olur.
  - Python yorumlayıcısı: `cadquery-ocp` içeren ortam (Workbench venv; yoksa
    `bilesenler/swirler/.venv`; ayarlarda `swirler_python`).
- Geometri hücresi (persistCAD motoru), üst akışında Swirler Tasarımı varsa: kendi .pcad'ini
  üretmez; üst akıştan `cfd_step`'i girdi olarak alır (External Data STEP geçişindeki yol), isimli
  seçimleri STEP yüz adlarından raporlar. Çift tık bu durumda STEP'i persistCAD'de (salt görüntüleme /
  içe aktarma) ya da Swirler Designer'ı açar (karar: Swirler Designer'ı açar; menüde "persistCAD'de
  görüntüle"). Üst akış yoksa bugünkü davranış aynen kalır.
- Ağ hücresi değişmez: yama adları STEP'ten gelir (inlet/outlet/wall_*).
- DP/DX: yayınlanan swirler parametreleri diğer parametreler gibi DP tablosunda ve
  optimizasyonda kullanılır; her DP kendi dizininde `wb_bridge build` çalıştırır.
- Kaydet/aç, .wbpz arşivi, journal (`set_parameter`, `update_cell`) bu hücreyle çalışır.

## Notlar — swirler (2026-11-29, swirler ajanı; §1–§4 uygulandı)

Kaynak `bilesenler/swirler/` altına kopyalandı ve tüm değişiklikler orada yapıldı (`/home/claude/swirler_src`
değişmedi). **Bu değişiklikler `designLoop\components\cad` kaynağına taşınmalıdır**: bileşen eşitleme kaynaktan
"daha yeni" dosyaları aynalar; kaynakta `params.py` vb. sonradan düzenlenirse isterler/köprü kaybolur.
`workbench/core/components_sync.py`'ye swirler girişi eklenmedi (Workbench çekirdek kodu; §5 ajanına bırakıldı).
`requirements-swirler.txt` eklendi; `install_windows.bat` FoamStudio adımından sonra onu kurar, başarısızlıkta yalnız
uyarı verir.

### İsterler (`params.py`, grup `İsterler`, `requirement:true`)
Her isterin bir `…_on` (bool, `publish:false`) etkinlik anahtarı vardır; sınırlar `publish:true`.

| İster | Sınır anahtar(lar)ı (birim) | Varsayılan | Tür | Ölçülen değer (çıktı anahtarı) | Pay çıktısı |
|---|---|---|---|---|---|
| En büyük dış çap | `req_max_od` (mm) | 50 | max | `D_max` = 2·max(R plakalar, R kap dış, R flare dış) | `req_max_od_margin` |
| En büyük eksenel uzunluk | `req_max_len` (mm) | 30 | max | `L_tot` = x_flare ucu − x_ön plaka ön yüzü | `req_max_len_margin` |
| En küçük venturi boğaz çapı | `req_min_dt` (mm) | 10 | min | `D_t` = 2R_t | `req_min_dt_margin` |
| En küçük cidar kalınlığı | `req_min_wall` (mm) | 0.5 | min | `wall_min` = min(ön/ayırıcı/arka plaka, venturi duvarı, kap, flare, kap–flare yuvarlatma eti, kanat t veya R_i'de kanallar arası et p·cos α − w/d, jetliyse liner); venturi dudağı hariç | `req_min_wall_margin` |
| En küçük geçit genişliği | `req_min_gap` (mm) | 1.0 | min | `gap_min` = min(`sw_p`, `sw_s`) | `req_min_gap_margin` |
| Tasarım hava debisi | `req_mdot` (**g/s**), `req_mdot_tol` (%) | 21 g/s ± %10 | range | `m_t` (P3, T3, ΔP/P3'te) | `req_mdot_margin` |
| En büyük basınç düşümü | `req_dp_max` (% P3) | 5 | max | `dp_req` = `op_dp`·(ṁ_tasarım/ṁ)² (debi isteri kapalıysa `op_dp`) | `req_dp_margin` |
| Geometrik swirl sayısı | `req_swirl_min`, `req_swirl_max` | 0.6 – 2.0 | range | `S_mw` (kütle ağırlıklı) | `req_swirl_margin` |
| Primer hava payı | `req_split_min`, `req_split_max` (%) | 20 – 60 | range | `split_p` | `req_split_margin` |

Pay değerin birimindedir, sağlanıyorsa ≥ 0 (max: sınır − değer; min: değer − sınır; range: min(değer − lo, hi − değer)).
Özet çıktılar: `req_all_ok` (1/0), `req_n_viol`. Varsayılanlar 5 ön ayarın hepsini sağlar (ön ayarlar gerekirse
kendi isterini taşır: ODTÜ `req_mdot` 12.9; Wang `req_mdot` 880, `req_min_wall` 0.2; DLR `req_swirl_min` 0.5).

### Yayın listeleri (`tools/wb_bridge.py` `PUBLISH_INPUTS` / `PUBLISH_OUTPUTS`)
- Girdiler: tüm ister sınırları (yukarıdaki 12 anahtar) + `prim_n, prim_angle, prim_r_in, prim_r_out, prim_b, sec_n,
  sec_angle, sec_r_in, sec_r_out, sec_b, ven_r_throat, ven_div_angle, ven_l_div, cup_r, flare_angle, flare_l, op_p3,
  op_t3, op_dp`.
- Çıktılar: `m_t, m_p, m_s, split_p, ACd, A_p, A_s, dP, U_c, Sp_e, Ss, S_mw, S_net, D_max, L_tot, D_t, D_fe,
  wall_min, gap_min, dp_req, req_all_ok, req_n_viol` + 9 `req_*_margin`. `describe` 73 çıktı listeler (tüm ön
  ayarlardaki sayısal sonuçların birleşimi); diğerleri `publish:false`.

### Komut örnekleri ve gerçek çıktı
```
python bilesenler/swirler/tools/wb_bridge.py describe --out spec.json                      # ~0.2 s
python bilesenler/swirler/tools/wb_bridge.py init --preset 0 --out cell/swirler.json
python bilesenler/swirler/tools/wb_bridge.py build --params cell/swirler.json --set sec_angle=62 --out-dir dp0
python bilesenler/swirler/tools/wb_bridge.py build --params cell/swirler.json --out-dir dp0 --no-cad    # ~0.14 s
python bilesenler/swirler/app.py --params cell/swirler.json --wb-save cell/swirler.json --wb-cell "Swirler Tasarımı"
```
Ön ayar 0 `results.json` (kısaltılmış):
```json
{"schema":"swirler-wb/1","ok":true,"errors":[],"warnings":[],"infos":["Köşe C3 ... 0.40 mm kullanıldı.","…"],
 "outputs":{"m_t":{"value":21.3591,"unit":"g/s","label":"Toplam debi ṁ"},
            "S_mw":{"value":1.0967,"unit":"","label":"Toplam S, kütle ağırlıklı (Halpin)"},
            "D_max":{"value":39.2426,"unit":"mm","label":"En büyük dış çap"},
            "req_max_od_margin":{"value":10.7574,"unit":"mm","label":"İster payı — En büyük dış çap"},
            "req_all_ok":{"value":1,"unit":"","label":"Tüm isterler sağlanıyor (1/0)"}, "…":"(57 çıktı)"},
 "requirements":{"req_mdot":{"label":"Tasarım hava debisi","unit":"g/s","value":21.3591,"limit":[18.9,23.1],
                 "kind":"range","enabled":true,"ok":true,"margin":1.7409,"value_key":"m_t",
                 "margin_key":"req_mdot_margin","note":"21 g/s ± %10"}, "…":"(9 ister)"},
 "requirements_ok":true,
 "files":{"params":"params.json","cfd_step":"swirler_cfd.step","hardware_step":"swirler_hardware.step",
          "results":"results.json"},
 "patches":{"wall_chamber":5,"wall_swirler":91,"outlet":1,"wall_plenum":2,"inlet":1,"wall_nozzle":2},
 "volumes":{"V_hardware":8576.41,"V_cfd":1056602.0,"valid_cfd":1.0,"…":"…"},"cad":true,"elapsed_s":2.03}
```
`swirler_cfd.step`: `PRODUCT('fluid_cfd')`, 102 yüzün hepsi adlı: `ADVANCED_FACE('inlet')`×1 (x = x_in düzlemi),
`'outlet'`×1 (x = x_out), `'wall_plenum'`×2, `'wall_chamber'`×5, `'wall_nozzle'`×2, `'wall_swirler'`×91.
`swirler_hardware.step`: `PRODUCT('swirler_hardware')`, `PRODUCT('fuel_nozzle_tip')` (+ jetliyse `combustor_liner`).
Build süresi (Linux bulut, OCP 8.0.1, süreç dahil duvar saati): ön ayar 0–4 için 2.0–2.7 s (CAD 0.8–1.5 s);
`--no-cad` ~0.14 s.

### Sözleşmeden sapmalar / eklemeler
1. `req_mdot` birimi **g/s** (sözleşmede kg/s önerisi): sonuçlardaki `m_t`, `m_p`, `m_s` ve sonuç paneli g/s; laboratuvar
   ölçeğinde (~10–20 g/s) kg/s okunaksız olurdu. `req_dp_max` `op_dp` ile aynı birimde (% P3).
2. Sözleşmedekilere ek isterler: `req_min_dt`, `req_min_wall`, `req_min_gap`, `req_split_min/max`; her ister için
   `…_on` bool anahtarı (`requirement:true`, `publish:false`). `describe` ayrıca `requirement_flags` (bayrak → sınır
   anahtarları), `version`, `presets`, her parametrede `tip`, her çıktıda `group` verir.
3. `results.json` ek alanlar: `requirements_ok`, `patches` (yama → yüz sayısı; STEP'teki adlarla doğrulanır, uyuşmazsa
   çıkış 1), `cad`, `cad_timings`; ister kayıtlarında `enabled`, `unit`, `value_key`, `margin_key`, `note`. `range`
   türünde `limit` = `[lo, hi]`. **Devre dışı ister**: `enabled:false`, `ok:true` (değer ve pay yine hesaplanır).
   `outputs` yalnız sayısal değerleri içerir (metin sonuçlar, ör. dönüş düzeni, yok); aynı etiketli çıktılara grup
   öneki eklenir (ör. "Primer kademe — Boğaz (minimum geçit) alanı A") → etiketler tekil.
4. Yama adları sözleşme listesine ek olarak jetli tasarımlarda `inlet_jet1`, `inlet_jet2`, `wall_jet`, `wall_liner`
   içerebilir. Plenum ve oda kapalıysa CFD STEP iç akış hacmidir (yine `fluid_cfd` adıyla; `inlet_primary` /
   `inlet_secondary` / `outlet`; `infos`'ta not).
5. Analitik olmayan yüzler yalnız `wall_swirler`'dadır: venturi çan ağzı (`SURFACE_OF_REVOLUTION`, elips konverjanlı
   her tasarımda 1 yüz) ve kavisli kanatlar (`SURFACE_OF_LINEAR_EXTRUSION`). Workbench `step_faces.py` bunları atladığı
   için polyMesher hattında **eşleşmeyen yüzler `wall_swirler` sayılmalıdır** (inlet/outlet/diğer yamalar daima
   düzlem/silindir/koni/torus).
6. Çıkış kodları: argparse kullanım hataları da **1** (argparse'ın varsayılan 2'si tasarım hatasıyla karışmasın);
   bilinmeyen `--set` anahtarı / geçersiz değer / okunamayan JSON → 1 (mümkünse `results.json` `ok:false`,
   `exception`). Geometrik hatada (2) çıkış klasöründeki eski `swirler_*.step` dosyaları silinir. `--set` değerleri
   parametre türüne göre ayrıştırılır (bool: true/false/1/0/evet/hayır; seçenek: değer metni).
7. Damga adı `<json adı>.wb_stamp.json` (`swirler.json` → `swirler.wb_stamp.json`); içerik
   `{"saved_at", "sha" (kaydedilen JSON'un SHA-256'sı), "file", "app"}`. Kaydedilen JSON `meta.workbench`
   (`cell`, `saved_at`, `design_errors`, `requirements_ok`) taşır. Geometrik hatalı tasarım kaydedilirken
   "Yine de kaydet / Vazgeç" sorulur.
8. Başlık `… — Workbench: <hücre>[*]` (değişiklikte `*`); hücre adı `--wb-cell` / `SWIRLER_WB_CELL`, yoksa kayıt
   dosyasının klasör adı. `--params` verilmezse `--wb-save` dosyası (varsa) açılır. Workbench kipinde "Parametre
   kaydet (.json)…" kısayolsuzdur (Ctrl+S "Workbench'e Kaydet"e ait). Kapanış sorusu: Kaydet / Kaydetme / Vazgeç.
9. İsterlerden önceki JSON'lar (`req_` anahtarı yok) tüm isterler **devre dışı** açılır; Workbench `init` ile
   yazılan dosyalar tam ister setini taşır.
10. Ek: OpenFOAM yüzey paketindeki `swirler_fluid.step` de artık yama adlı yüzlerle yazılır.

### Testler (`bilesenler/swirler/tests`, `QT_QPA_PLATFORM=offscreen python -m pytest -q tests`)
40 test geçti (~2 dk): mevcut `test_core.py` (16) ve `test_drawing.py` (4) + yeni `test_requirements.py` (8),
`test_wb_bridge.py` (8: describe şeması, init, `--no-cad`/`--set`, ister ihlali = uyarı, çıkış kodu 2 ve 1, CAD +
STEP yüz adları/geri okuma, jetli ve iç-akış-yalnız yamalar), `test_wb_gui.py` (4: Workbench kipi kaydet/damga/kapanış,
ortam değişkeni, normal kip değişmedi, İsterler paneli). Workbench `tests/test_bundled_components.py` ve
`test_components_sync.py` de geçiyor.

## Notlar — Workbench (2026-11-29, §1 Workbench tarafı + §5)

### Uygulama
- **Kayıt defteri:** `CellType.SWIRLER_DESIGN` ("Swirler Tasarımı"), şablon `swirler_designer` ("Swirler Designer",
  grup `GROUP_TOOLS = "Tasarım Araçları"`, dizin `SWRL`), araç kutusunda Bileşen Sistemleri ile Tasarım Keşfi
  arasında ayrı renkli başlık; simge `icons.paint_swirler` (bakır halka, eğik kanat aralıkları, mavi venturi, sarmal).
  `CONNECTION_RULES[SWIRLER_DESIGN] = {GEOMETRY}`; hiçbir tip ona akmaz; paylaşılamaz. `CellTypeInfo.self_contained`
  (yeni): üst kaynak/ayar olmadan karşılanmış sayılır. Parametreler satırı ayrı hücre değil; şemadaki mevcut
  "Parametreler" satırı (yayınlanan parametre olunca) kullanılır.
- **Bırakma:** `SystemTemplate.feeds_on_drop` (yeni) → `Project.valid_drop_targets()` ek `"feed"` anahtarı (yalnız bu
  şablonlarda; diğer şablonların sözlüğü değişmedi). Geometri hücresinin üzerine bırakma = `transfer_from_new(uid,
  "swirler_designer", pos=<solda>)`. Boş alan = bağımsız sistem. Sağ tık ▸ Yeni Sisteme Veri Aktar ▸ Akış Analizi
  mevcut `transfer_to_new` ile.
- **Hücre kancası:** `Project.add_system` yeni hücreler için motorun isteğe bağlı `init_cell(project, cell)`'ini çağırır
  (hata yalnız uyarı iletisi). `Project.settings` (yeni, isteğe bağlı WorkbenchSettings; Updater/denetleyici doldurur).
  `journal.run_script` betik öncesi motor kaydını bağlar (betikteki `add_system` de yayın yapsın).
- **Motor** `engines/swirler_design.py` (`SwirlerDesignEngine`; sahte `fake.FakeSwirlerDesign` aynı akış, analitik model):
  hücre belgesi dp0 `swirler.json`; ayar `design` aynı içeriğin kopyasıdır ve yetkilidir (dosya yoksa/farklıysa ve
  araç açık değilse dosya ondan yazılır → Çoğalt, geri al, arşiv güvenli). `describe` bellekte + `%TEMP%/mtagwb_cache`
  önbellekli (köprü ve `swirler/params.py` damgasıyla). Yayın: `publish:true` girdiler (ad = etiket; isterlerde
  "İster: " öneki + açıklama "İster (…)"; aynı etiket farklı gruplarda ise "Primer — …"), `publish:true` çıktılar.
  Güncelleme: `build --params <dp0 swirler.json> --set <DP değerleri> --out-dir <dpN hücre>/build`. Çıktılar
  `cfd_step, hardware_step, params, results, swirler_json, summary, metrics, volumes`; out_params = `outputs`
  değerleri + her etkin ister için (yoksa) `value_key`, `margin_key`, `<ister>_ok` (1/0). `ok:false`/kod 2 →
  FAILED "Geometrik tasarım hatası: <ilk hata>"; ister ihlali → güncel + ileti/günlükte uyarı.
- **Yorumlayıcı:** `swirler_python` (Seçenekler) > Workbench ortamı (`OCP` içe aktarılabiliyorsa; pythonw → python)
  > `<swirler_dir>/.venv` > Workbench ortamı. `swirler_dir` gömülü `bilesenler/swirler` (settings `BUNDLED`; eski
  `Downloads\designLoop\components\cad` değeri gömülüye çevrilir). Köprü yoksa hücre ATTENTION "bileşen eksik".
- **Düzenle:** `app.py --params P --wb-save P --wb-cell "<uid> <sistem>"`, ortam `SWIRLER_WB_SAVE`, `SWIRLER_WB_CELL`.
  Açılıştan önce DP0'daki yayınlanan değerler belgeye yazılır. Workbench `.swirler_edit_stamp.json`'a belgenin
  mtime/boyutu + `swirler.wb_stamp.json` içeriğini kaydeder; denetleyici `live_collect` motorlarda damgayı araç
  **açıkken** de yoklar (her "Workbench'e Kaydet" hemen alınır), kapanınca son kez alır ve kaydı siler (`end_edit`).
  Alınca: `set_cell_settings({design, saved_at})` + yayınlanan girdilerin DP0 değerleri (`_sync_parameters`).
  Geometri hücresine çift tık / Düzenle de Swirler Designer'ı açar (`ProjectController.edit_cell` yönlendirmesi).
- **Geometri hücresi** (persistCAD ve sahte motor): doğrudan girdisi Swirler Tasarımı ise `geometry_from_swirler`:
  `cfd_step` → `geometry.step` kopyası, `named_selections` = STEP `ADVANCED_FACE('ad')` tekil adları, `metrics`
  (`volume_mm3` = `V_cfd`, `n_named_selections`), `default_patch: "wall_swirler"` ipucu, `source: "swirler"`.
  persistCAD araçları gerekmez. Sağ tık ▸ **persistCAD'de Görüntüle**: tek "Bağlı gövde" (External) özellikli
  `gorunum/swirler_gorunum.pcad` (üretici `python -m workbench.engines.step_passthrough <step>`). Bağlantı yoksa
  motorun her yolu öncekiyle aynı (mevcut persistCAD testleri değişmeden geçiyor).
- **Ağ hücresi (ek):** `mesh_polymesher._apply_default_patch`: üst geometri `default_patch` verirse eşleşmeyen yüzler
  o yamaya katılır (swirler STEP'inde 102 yüzden 101'i step_faces ile eşleşti; kalan SURFACE_OF_REVOLUTION →
  `wall_swirler`). İpucu yoksa davranış aynı (`walls`).
- **Eşitleme:** `components_sync`: `designLoop\components\cad` → `bilesenler\swirler`, `mirror_with_manifest`
  (`.wb_sync_manifest.json`, SHA-256): pakette yoksa ya da kaynak değişmiş ve paket kopyası son eşitlemede kaynakla
  aynı ve değişmemişse kopyalanır; içerik iki tarafta aynıysa "eşit"; aksi halde kopyalanmaz, uyarı (aynı kaynak sürümü
  için bir kez). `.venv`, `__pycache__`, `*.pyc` hariç. Manifest 2026-11-29'da paketten oluşturuldu (kaynak = paket).
  `bilesenleri_guncelle.bat` swirler'a dokunmaz. `install_windows.bat`'teki swirler adımı swirler ajanınca eklendi
  (değiştirilmedi).

### Sözleşmeden sapmalar / kararlar
1. Düzenleme sonrası aşağı akış standart yayılımla **↻ Yenileme gerekli** olur (Swirler hücresi ⚡); Proje Güncelle
   ikisini de işler. Otomatik build yapılmaz (`auto_update_after_edit=False`).
2. Ayarlar `design` kopyasını taşır (yukarıda); `param_values` hücre ayarına yazılmaz (`settings_exclude`).
3. Ek `_ok` çıktıları (`req_max_od_ok` …) — DX kısıtları için.
4. `persistCAD'de görüntüle` STEP'i doğrudan açmaz (persistcad.exe yalnız .pcad açar); External özellikli görüntüleme
   belgesi yazılır. Gerçek persistCAD ile Windows'ta denenmedi.
5. `pytest` kökten çalışınca `bilesenler/swirler/tests` de toplanıyor (swirler'in 40 testi); bilinçli bırakıldı.

### Doğrulama
- `tests/test_swirler_integration.py` (28 test): şablon/araç kutusu/bırakma, kurallar, yayın, sahte motorla tam zincir,
  ister ihlali/geometrik hata, DP (her DP kendi build'i), bağlantı silme, swirler yokken geometri aynı, kaydet/aç/
  arşiv, çoğaltma, journal + `-B`, damga akışı (çekirdek ve arayüz, pencere açıkken kayıt), sahte köprü betiğiyle gerçek
  motorun alt süreç yolu (`tests/fake_wb_bridge.py`), bileşen eksik, yorumlayıcı, manifestli eşitleme, görüntüleme
  belgesi, varsayılan yama ipucu; **gerçek köprü** (`real_swirler`, OCP 8.0.1): init/describe/build, B1 geometri,
  isimli yüzler, OCP üçgenlemesi + `step_faces.match_named_faces` ile inlet/outlet/wall_* eşleşmesi, DP1'de
  `req_max_od_margin < 0`.
- Örnek: `ornekler/swirler_designer/olustur.py` gerçek köprüyle çalıştırıldı (62 parametre, 9 isterin tümü sağlandı,
  6 yama adı). Ekran görüntüleri: `docs/shots/swirler_designer_{birakma,sema,parametreler}.png`
  (`tests/shots_swirler.py`).

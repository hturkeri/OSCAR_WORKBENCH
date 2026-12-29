# İsterler sistemi — sözleşme

Kullanıcı kararı (2026-11-29): isterlerin asıl yeri Workbench'te ayrı bir **İsterler** hücresi olacak.
Tasarım araçları (ilk: Swirler Designer) isterleri buradan alır; araç içinde salt okunur gösterilir ve canlı
kontrol edilir. Optimizasyon kısıtları isterlerden otomatik kurulur. İzlenebilirlik için her isterin kimliği,
kaynağı ve gerekçesi tutulur. İsterler sistemi bağlı değilse bugünkü davranış aynen sürer (isterler Swirler
Designer içinden / Parametre Kümesi'nden girilir).

## 1. Şablon ve bağlantı
- `CellType.REQUIREMENTS` ("İsterler"), şablon `requirements` ("İsterler", grup **Tasarım Araçları**, Swirler
  Designer'ın üstünde; özgün ikon). Sistem tek hücre: **İsterler** (+ ANSYS'teki gibi "Parametreler" satırı).
- Bağlantı türü: İsterler → bir tasarım aracı hücresi (şimdilik Swirler Tasarımı). Bir İsterler hücresi birden
  çok tasarım aracını besleyebilir; bir araç en çok bir İsterler hücresinden beslenir. Sürükle-bırak: İsterler'i
  Swirler Tasarımı hücresi üzerine bırakınca bağlanır; boş alana bırakınca bağımsız sistem. Bağlantı çizgisi
  kesik ve turuncu (veri değil ister akışı olduğu belli olsun).
- Swirler Designer sistemi şemadayken araç kutusundan İsterler'i doğrudan Swirler'ın üstüne sürüklemek tek
  adımdır; sağ tık (Swirler Tasarımı) ▸ "İsterler Bağla ▸ Yeni İsterler / mevcut İsterler hücresi".

## 2. İster kaydı (hücre ayarı `requirements`, liste)
```json
{"id": "IST-001", "tanim": "En büyük dış çap", "nicelik": "D_max", "tur": "max|min|aralik",
 "sinir": 50.0, "alt": null, "ust": null, "birim": "mm", "etkin": true,
 "kaynak": "Yanma odası tasarım raporu rev B §3.2", "gerekce": "Liner kubbe açıklığı", "not": ""}
```
- `nicelik`: tüketici aracın ölçtüğü büyüklüğün anahtarı (Swirler için describe'daki ister tanımlarının
  `value_key` alanı: `D_max`, `L_tot`, `D_t`, `wall_min`, `gap_min`, `m_t`, `dp_req`, `S_mw`, `split_p`).
  Hücre, bağlı araçların describe bilgisinden **ister kataloğu** kurar (nicelik, etiket, birim, desteklenen
  tür, araç ister anahtarları: ör. `req_max_od`/`req_max_od_on`; aralık için `req_swirl_min`/`req_swirl_max`;
  debi için `req_mdot` + `req_mdot_tol` → aralık [alt, üst] olarak gösterilir, araca dönüştürülerek verilir).
- Yeni İsterler hücresi bağlandığı aracın mevcut ister değerleriyle (varsayılan/ön ayar) dolar; kimlikler
  IST-001… sırayla.
- Katalogda olmayan nicelikler tabloda tutulabilir ama "bu araçta ölçülmüyor" olarak işaretlenir (gelecekteki
  araçlar için).

## 3. Parametreler
- Her etkin isterin sınırı İsterler hücresine ait **girdi parametresi** olur: ad `IST-001 En büyük dış çap ≤`
  (aralıkta iki parametre: `… alt`, `… üst`), birim. Parametre üzerinde `role: "requirement"` işareti:
  DOE/optimizasyon değişken seçim listelerinde varsayılan gizlenir (ister sınırları tasarım değişkeni değil);
  "İster sınırlarını da göster" seçeneğiyle görünür. DP'ye özgü ister değerleri mümkündür.
- İsterler bağlıyken Swirler hücresi kendi `req_*` girdi parametrelerini **yayınlamaz** (varsa kaldırılır;
  bağlantı silinince geri yayınlanır). Swirler'ın ölçüm/pay/`_ok` çıktı parametreleri aynen kalır.
- Güncellemede İsterler hücresinin sınır değerleri (geçerli DP'ninkiler) Swirler build'ine `--set req_*=` ve
  `req_*_on=` ile verilir. İsterler değişince bağlı araçlar "güncelleme gerekiyor" olur.

## 4. Sağlanma durumu ve izlenebilirlik
- İsterler hücresi her güncellemede (ve tüketici güncellenince) her ister için durum toplar: ölçülen değer,
  sınır, pay, ✓/✗/— (ölçülmedi), hangi araç/hücre, hangi DP. Hücre durumu: tümü sağlanıyorsa güncel ✓; ihlal
  varsa güncel + uyarı iletisi ("2/9 ister sağlanmadı"); hücre kendisi hiçbir zaman ihlal yüzünden FAILED olmaz.
- Çıktı parametreleri: `İsterler sağlanan`, `İsterler ihlal` (sayılar).
- Dışa aktarım: ister–sonuç uygunluk tablosu (HTML ve CSV; kimlik, tanım, kaynak, gerekçe, sınır, değer, pay,
  durum, DP, tarih) — sağ tık ▸ "Uygunluk Raporu…".

## 5. Düzenleyici (çift tık)
- İsterler hücresine çift tık: merkez alanda yeni sekme "İsterler (Cn)" — tablo (Kimlik, Tanım, Nicelik
  [katalogdan açılır liste], Tür, Sınır/Alt/Üst, Birim, Etkin, Kaynak, Gerekçe, Durum, Değer, Pay). Satır ekle /
  sil / çoğalt, geri al/ileri al (projenin undo yığını), CSV ve Excel (.xlsx; openpyxl yoksa yalnız CSV)
  içe/dışa aktarım. Durum sütunu son güncellemeden renkli (yeşil/turuncu/gri).

## 6. Swirler Designer (araç tarafı, `bilesenler/swirler`)
- `app.py --wb-requirements <json>` (ya da `SWIRLER_WB_REQUIREMENTS`): Workbench İsterler hücresinden gelen
  sınırlar `{"source": "İsterler (C1)", "values": {"req_max_od": 50, "req_max_od_on": true, ...},
  "ids": {"req_max_od": "IST-001", ...}}`. Bu kipte İsterler grubu **salt okunur**: alanlar devre dışı, grup
  başlığında "Workbench'ten — İsterler (C1)", ipuçlarında ister kimliği. Değerler açılışta bu dosyadan
  uygulanır; sonuçlar panelinin İsterler tablosu kimlik sütunu gösterir; canlı kontrol aynen çalışır.
  "Workbench'e Kaydet" isterleri değiştirmez (kaydedilen JSON'daki req_* değerleri Workbench'te yok sayılır).
- Bu dosya yoksa davranış bugünkü gibi.
- `wb_bridge.py describe` ister tanımlarında (zaten varsa) `value_key`, `kind`, `limit_keys`, `enable_key`,
  `unit`, `label` alanlarını açıkça verir; aralık/tolerans biçimi (debi) belgelenir.

## 7. Optimizasyon
- Optimizasyon ayarlarında "İsterleri kısıt olarak ekle" (varsayılan açık, projede İsterler hücresi varsa).
  Çalışma başında her etkin ve ölçülen ister için kısıt `pay ≥ 0` (tüketicinin `<ister>_margin` çıktısı) kurulur;
  izleme ekranındaki problem kartında "İsterler: 9 kısıt (IST-001…)" ve kısıt satırlarında ister kimliği görünür.
  Kullanıcının elle eklediği kısıtlar korunur, yinelenenler birleşir. DOE değişken listesinde ister sınırları
  gizli (§3).
- Swirler'ın kendi `req_*` girdileri yayınlanmıyorken kısıtlar yine çıktı paylarından kurulur.

## 8. Uyumluluk
- İsterler hücresi yoksa her şey bugünkü gibi. Eski projeler açılır. Kaydet/aç, .wbpz, journal
  (`set_requirement(uid, id, **alanlar)`, `update_cell`) çalışır.

## Notlar — Workbench (2026-11-29, §1–§5, §7, §8 uygulandı)

### Uygulama
- **Kayıt defteri:** `CellType.REQUIREMENTS` ("İsterler"), şablon `requirements` (grup Tasarım Araçları, araç
  kutusunda Swirler Designer'ın üstünde, dizin `REQ`, `feeds_on_drop`), simge `icons.paint_requirements` (turuncu
  pano, iki ✓ bir ≤ satırı). `CONNECTION_RULES[REQUIREMENTS] = {SWIRLER_DESIGN}`, `registry.REQUIREMENT_CONSUMERS`.
  Swirler motoru `accepts()` yalnız İsterler hücresini kabul eder (Swirler tek kaynaklı → en çok bir İsterler).
- **Çekirdek:** `workbench/core/requirements.py` (Qt'siz): kayıt normalleştirme, katalog (`settings.catalog =
  {tüketici cid: [girdi]}`), araç değerleri (`tool_values`), durum (`evaluate`, `after_run`), parametre eşitleme,
  bağlantı eşitleme (`sync_links`: `_after_structure` sonunda), otomatik kısıtlar, CSV/XLSX, uygunluk raporu, GUI
  kilit dosyası. `Project.set_requirement(uid, id, **alanlar)` (journal), `add_requirement`, `remove_requirement`,
  `set_requirements`, `requirements(uid)`, `requirements_report(uid, out_dir=None)`. Motor:
  `engines/requirements_engine.py` (gerçek ve sahte kayıtta aynı).
- **Durum:** Updater `_run` sonunda güncel İsterler hücrelerinde `after_run` (tüketicinin `last_out_params[nicelik]`;
  yalnız güncel tüketiciler). `outputs.status`, `outputs.by_dp[<DP>]` (DP tablosundaki DP'ler; DP0 geri yüklendikten
  sonra saklanır), dp0 dizininde `durum.json`, ileti, `n_ok` / `n_viol` çıktıları.
- **Arayüz:** `ui/requirements_view.py` (düzenleyici sekmesi), şemada kesik turuncu bağ + `k/n ✗` rozeti,
  bırakma bölgesi "İsterleri bağla", Swirler menüsü "İsterler Bağla ▸", İsterler menüsü "Uygunluk Raporu…",
  Özellikler'de İsterler bölümü, DOE/Optimizasyon'da "İster sınırlarını da göster" ve "İsterleri kısıt olarak ekle",
  izleme kartında "İsterler: n kısıt (…)" ve kısıt satırlarında `[IST-…]`.

### Sözleşmeden sapmalar / kararlar
1. **Bağlantı türü** yeni bir `kind` değil, `transfer`'dir (İsterler → araç); yalnız çizimi kesik turuncudur
   (`LinkItem.req`). Böylece İsterler her güncellemede aracın üst hücresidir, değişince araç güncelleme gerektirir,
   eski projeler/journal/arşiv değişmeden çalışır. "Yeniden Veri Al ▸ İsterler" de aynı bağı kurar.
2. **Parametre anahtarları** `IST-001:sinir`, `IST-001:alt`, `IST-001:ust` (`role="requirement"`); çıktılar `n_ok`
   ("İsterler sağlanan"), `n_viol` ("İsterler ihlal"). Kayıttaki sınır **DP0'ın aynasıdır**: Parametre Kümesi'nde
   DP0 değeri değişince kayıt güncellenir; diğer DP'lerin değerleri yalnız parametre tablosundadır. Kimlik
   değiştirilince sınır parametreleri yeniden kurulur (DP'ye özgü değerleri kaybolur). Devre dışı isterin
   parametresi yoktur. `Parameter.role` kayıtta yalnız doluysa yazılır (eski dosya biçimi aynı).
3. **İlk doldurma** yalnız İsterler listesi boşsa yapılır (yeniden bağlamada kayıtlar korunur). Aracın daha önce
   yayınlanmış `req_*` parametrelerinin DP'ye özgü değerleri yeni ister parametrelerine taşınır. Kaynak alanı
   "B1 Swirler Tasarımı varsayılanı" olarak dolar. Bağ silinince araç ister girdilerini **kendi belgesindeki**
   değerlerle yeniden yayınlar (İsterler'deki son değerler araca yazılmaz).
4. **Araca verme:** katalogdaki her ister için `_on` anahtarı True/False verilir (eşleşen etkin kayıt yoksa False).
   Aynı niceliğe birden çok kayıt: en kısıtlayıcısı (max → en küçük sınır, min → en büyük, aralık → kesişim).
   Aracın desteklemediği tür (ör. `D_max` için "en az") ya da katalogda olmayan nicelik araca gitmez; durumu
   Workbench ölçülen değerden denetler; optimizasyon kısıtı pay yerine ölçülen değer üzerinde (`≤/≥ sınır`) kurulur.
   Debi (`format: tolerance`): `req_mdot = (alt+üst)/2`, `req_mdot_tol = 100·(üst−alt)/(alt+üst)`.
5. **Katalog**: describe `requirements` listesi (§6) kullanılır; yoksa `requirement_flags` / `requirement:true`
   parametrelerinden türetilir (ölçülen değer anahtarı `<ister>_value`; Swirler motoru bu çıktıyı zaten üretir).
6. **Geçersiz kayıt** (etkin ama nicelik/sınır eksik, alt > üst, yinelenen kimlik) İsterler hücresini ATTENTION yapar
   (bağlı araç güncellenmez); ister **ihlali** ise hiçbir zaman hücreyi başarısız yapmaz. `n_total` ölçülmeyen
   isterleri de sayar (ileti "UYARI: 1/10 ister sağlanmadı (IST-001); 1 ölçülmedi").
7. **Optimizasyon:** ayar anahtarı `requirements_as_constraints` (varsayılan True). Eksik pay çıktıları kısıt
   kurulurken otomatik yayınlanır (journal'a yazılmaz). Kısıt sözlüklerinde `req_id`; `start` olayı ve status.json
   `requirements: {n, ids}` taşır; rapor.html kısıt satırında "— ister IST-…". DOE'de otomatik kısıt yok (yalnız
   gizleme).
8. **GUI kilidi:** `wb_requirements.json` Swirler hücresinin dp0 dizinine düzenleme başlarken yazılır (`--wb-requirements`
   + `SWIRLER_WB_REQUIREMENTS`; içerikte ek `cell`, `written_at`); bağ yoksa silinir ve argüman verilmez.
   Kaydetmede (İsterler bağlıysa ya da JSON `meta.requirements_locked`) belgedeki `req_*` değerleri önceki tasarımın
   değerleriyle değiştirilir.
9. **Uygunluk Raporu** dp0 İsterler hücre dizinine `uygunluk.html` + `uygunluk.csv` (`;`, UTF-8 BOM) yazar; DP0 ve
   `by_dp`'deki DP satırlarını içerir. Optimizasyonun geçici değerlendirmeleri (`opt<N>`) saklanmaz.
10. Düzenleyicide Nicelik açılır listesi anahtarı gösterir (etiket/birim ipucunda); tür değişiminde sınırlar
    dönüştürülür (≤ → aralık: [0, sınır]; ≥ → aralık: [sınır, 2·sınır]; aralık → ≤ üst / ≥ alt).

### Doğrulama
- `tests/test_requirements_system.py` (18 test; biri `real_swirler`): şablon/kurallar/bırakma, katalog ve ilk doldurma
  (tolerans dönüşümü, türetilmiş katalog), parametre rolleri ve Swirler `req_*` girdilerinin kalkması, DOE/opt
  listelerinde gizleme, `--set` akışı, bağ silme/yeniden bağlama/sistem silme, durum toplama ve ihlal iletisi,
  DP'ye özgü ister, rapor dosyaları, düzenleyici (offscreen: ekle/sil/çoğalt/hücre düzenleme/undo-redo, CSV ve XLSX
  gidiş-dönüş), ana pencere çift tık/menüler/kesik bağ, araç kutusundan bırakma, sahte motorlarla İsterler → Swirler →
  Akış + optimizasyon (ihlal eden noktalar uygunsuz, kısıt birleştirme, kapatma), izleme kartı, kaydet/aç/.wbpz,
  journal yeniden oynatma, eski projeler, GUI kilit dosyası ve `req_*` yok sayma; gerçek köprüyle 9 isterlik katalog,
  build `params.json`'da `req_max_od=35`, `req_mdot=21`, `req_mdot_tol=10`, D_max ihlali.
- Değişen eski testler: araç kutusu sırası (`test_core_registry_params`, `test_swirler_integration` ×2,
  `qa_scenarios` şablon sayısı 10). Örnek: `ornekler/swirler_designer/olustur.py` İsterler ile (gerçek köprü: 9/9
  sağlandı). Ekran görüntüleri: `docs/shots/isterler_{sema,duzenleyici,opt_kart}.png` (`tests/shots_requirements.py`).

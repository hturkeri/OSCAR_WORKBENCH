# MiHAD Workbench — opencode talimatı

Bu depo MiHAD Workbench'tir (ANSYS Workbench benzeri proje şeması): CAD (MitCad / persistCAD) → ağ (polyMesher)
→ çözüm (MiHAD Corrected, OpenFOAM v2106 tabanlı; FoamStudio arayüzü). opencode bu bileşenlerle üç MCP sunucusu üzerinden
konuşur (`opencode.json` → `mcp.servers`). Kabuk ya da Python ile bu araçların işini taklit etme; önce MCP aracını kullan.

## MCP sunucuları

| sunucu | araç öneki | ne için | not |
|---|---|---|---|
| workbench | `workbench_*` | proje şeması: sistem ekle/bağla, hücre ayarı, parametre, tasarım noktası, isterler, `update` (geometri → ağ → çözüm zincirini koşturur), `cancel_update`, kaydet | Kabuk komutu çalıştırmaz. Canlı kip: proje açık MiHAD penceresindeyse değişiklik pencerede görünür, Ctrl+Z ile geri alınır |
| polymesher | `polymesher_*` | ağ: geometri inceleme, yama önerisi, cfg üretme/doğrulama, arka planda ağ işi, kalite ölçümü, karşılaştırma | Örnekler (`bilesenler\polymesher\ornek`) salt okunur: önce `prepare_case`; yazma alanı `calisma_mcp\` |
| mitcad | `mitcad_*` | CAD: belge aç/kaydet, model komutları, sorgu, dışa aktarma (STEP), ekran görüntüsü | Varsayılan `connect` kipi: açık MitCad penceresine bağlanır, kullanıcı değişiklikleri canlı izler. Pencere kapalıysa önce MitCad'i açın (Workbench Geometri hücresine çift tık ya da `bilesenler\mitcad\mitcad_g1_ac.bat`) |
| mihad-canli | `mihad-canli_*` | Açık MiHAD Workbench penceresini canlı sürme: durum, ekran görüntüsü, kullanıcı değişikliklerini izleme (`ui_watch`), her düğme / menü / sağ tık / iletişim kutusu / alan, hücrenin tüm ayarları (`settings_catalog`, `settings_set`), çalıştırma konumu, program seçenekleri, şema araçları, güncelleme | Pencere içi dinleyici + stdio köprüsü (`mcp_servers\mihad_canli`, kayıt: `mihad_canli_mcp_kaydet.bat`). Değişiklikler pencerede anında görünür, Ctrl+Z ile geri alınır. Pencere kapalıyken araçlar "MiHAD açık değil" der |
| mihad-cfd-canli | `mihad-cfd-canli_*` | Açık MiHAD CFD (FoamStudio, OSCAR kurulum) penceresini canlı sürme: durum, ekran görüntüsü, `ui_watch`, şerit düğmeleri, iletişim kutuları, tüm kurulum ayarları (`settings_set` yol sözdizimi), `case_write`, `initialize`, `calculate`, `job_wait` | Pencere içi dinleyici (`bilesenler\oscar\GUI\foamstudio\ui\mcp_live.py`) + köprü (`mcp_servers\mihad_cfd_canli`, kayıt: `mihad_cfd_canli_mcp_kaydet.bat`). Pencere kapalıyken "MiHAD CFD açık değil" |

**Etkin tek CFD çözücüsü MiHAD Corrected'dır** (`bilesenler\mihad_corrected`; şablonlar `mihad_corrected`,
`fluid_flow_corrected`). MiHAD CFD / OSCAR (`oscar`, `fluid_flow`) ve OSCAR Private (`oscar_private`,
`fluid_flow_private`) emeklidir: yeni işte kullanma, önerme, geliştirme; kodlarını silme (eski projeler açılır,
bazı dosyalar ortaktır). `mihad-cfd-canli` yalnız emekli MiHAD CFD penceresinde vardır, Corrected penceresini sürmez.

Çözüm `workbench_add_system(template_id="mihad_corrected", transfer_from=<ağ hücresi>)`
ile kurulur, `workbench_update` ile koşar, `workbench_get_update_status(wait_sec=40)` ile izlenir,
`workbench_tail_cell_log(source="tool")` ile çözücü logu okunur, `workbench_watch_cell` FoamStudio'da izleme açar.

## Uzun işler (ağ ve çözüm)

- Ağ: `polymesher_start_mesh_job` → `polymesher_wait_job` (finished=true olana dek, her çağrı ≤ 50 s) →
  `polymesher_get_mesh_result`. Hacim ağında otomatik ayar iyileştirmesi varsayılan açıktır (tek koşu: `auto_tune=false`).
- Aynı anda tek ağ işi (`max_jobs 1`). İşler arayüzden bağımsız koşar; arayüzü kapatmak işi durdurmaz.
- Workbench güncellemesi: `workbench_update` → `workbench_get_update_status(update_id, wait_sec=40)` döngüsü.
- Sonucu beklerken başka iş başlatma; `cancel_*` yalnız kullanıcı isterse.

## Kurallar

1. Önce oku: `workbench_server_info`, `polymesher_server_info`, `workbench_read_doc("KULLANIM")`,
   `polymesher_list_docs` / `polymesher_read_doc`. cfg anahtarı için `polymesher_cfg_key_reference`.
2. Toplu şema değişikliği `workbench_apply_operations` ile ve önce `dry_run=true`.
3. Tekrarlanabilir ağ karşılaştırmasında cfg'de `tetThreads 1` (çok iş parçacıklı HXT koşudan koşuya farklı ağ verir).
4. Ağ kalitesi sınırları cfg'deki `maxNonOrtho` (70) ve `maxSkewness` (4); sonuç "MESH INVALID" ise önce
   `polymesher_tail_job_log(filter="errors")`, sonra kötü yüzlerin yerini `polymesher_check_mesh_quality` ile bul.
5. Kullanıcının dosyalarını silme; örnekleri ve `bilesenler\` kaynaklarını değiştirme (geliştirme görevi açıkça
   istenmedikçe).
6. Yanıt dili Türkçe; sayıları birimiyle ver.

## Ayrıntı

- Workbench MCP: `mcp_servers\workbench\README.md`; polyMesher MCP: `mcp_servers\polymesher\README.md`;
  MitCad MCP: `bilesenler\mitcad\OKUBENI.md`, `bilesenler\mitcad\kaynak\core\mcp\guide\mitcad-modeling\SKILL.md`.
- Sunucu kaydı yenilemek: `mcp_servers\workbench\kur_windows.bat opencode`, `mcp_servers\polymesher\kur_windows.bat opencode`
  (ikisi de `opencode.json`'daki diğer girdileri korur; MitCad girdisi elle eklenmiştir).
- polyMesher'i sıfırdan geliştirme kiti ayrı bir opencode projesidir: `polymesher_opencode\` (kendi AGENTS.md'si var).


## Depo düzeni (kısa)

- `workbench/` — ana Qt uygulaması (proje şeması, motorlar). Testler: `python -m pytest -q tests`.
- `bilesenler/swirler` — Swirler Designer (radyal-radyal swirler parametrik model ve analitik hesap).
- `bilesenler/mitcad` — MitCad CAD (mitcad-cli JSON betikleri, adlı yüzeyler → STEP).
- `bilesenler/polymesher` — polyMesher ağ üretici.
- `bilesenler/mihad_corrected` — MiHAD Corrected: etkin tek CFD çözücüsü ve FoamStudio arayüzü (`GUI/foamstudio`).
- `bilesenler/oscar`, `bilesenler/oscar_private` — emekli çözücüler (yalnız eski projeler ve ortak dosyalar).
- `rrs_ajan/` — radyal-radyal swirler tasarım ajanının Python araçları (`python -m rrs ...`).
- `.claude/skills/` — ajan skill'leri (Claude Code ve OpenCode ikisi de buradan okur).

## Radyal swirler tasarım ajanı

Kullanıcı swirler / döndürücü tasarımı, CFD değerlendirmesi ya da optimizasyonu istediğinde önce
`.claude/skills/rrs-swirler-tasarim/SKILL.md` dosyasını oku ve oradaki adımları izle. Skill aracın yoksa
dosyayı doğrudan oku; adlar: `rrs-swirler-tasarim`, `rrs-isterler`, `rrs-on-tasarim`, `rrs-mitcad-cizim`,
`rrs-ag`, `rrs-cfd`, `rrs-degerlendirme`, `rrs-optimizasyon`.

### Değişmez kurallar

1. **Sayı uydurma.** Her sayı isterler dosyasından, `rrs_ajan/rrs/veri/kurallar.json`'dan, bir
   `python -m rrs` komutunun JSON çıktısından, bir `defter.json` kaydından ya da çözücü / ağ günlüğünden gelir.
   "Tipik", "yaklaşık", "genelde" diye sayı yazma; hesap gerekiyorsa komutu çalıştır.
2. **Eksik bilgiyi sor.** İster eksikse `isterler-dogrula` çıktısındaki `eksik` listesini kullanıcıya sor.
3. **Parametre seçme.** Tasarım parametresini yalnızca kullanıcının verdiği değerle (`--set`) değiştir;
   arama gerekiyorsa `optimize` komutu seçer.
4. **Kuralları kendin değiştirme.** `kurallar.json` değerleri yalnızca kullanıcı onayıyla ve `kaynak` alanı
   güncellenerek değişir.
5. **Denetle.** Kullanıcıya sayı içeren özet vermeden önce metni dosyaya yaz ve
   `python -m rrs denetle --calisma <c> --metin <dosya>` çalıştır; `kaynaksiz` boş olmalı.
6. **Durum kodlarına uy.** Komut `durum: tamam` dışında dönerse (çıkış kodu 2) dur ve mesajı kullanıcıya aktar.

### Komutlar

`rrs_ajan/` klasöründen: `python -m rrs --help`. Her komut stdout'a JSON yazar.
Testler: `cd rrs_ajan && python -m pytest -q tests`.

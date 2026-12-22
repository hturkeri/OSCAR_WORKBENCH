# MiHAD (Workbench) MCP sunucusu

Bu MCP sunucusu, MiHAD proje şemasını (Workbench) Claude Code, Codex ve opencode gibi yapay zekâ istemcilerinden
yönetmeyi sağlar: sistem ekleme, hücre bağlama/ayırma, silme/çoğaltma/adlandırma/taşıma, Değiştir (dış veri),
hücre ayarları, parametreler, tasarım noktaları, isterler, güncelleme (uzun iş), doğrulama, otomatik yerleşim,
atomik toplu işlem, kaydetme/arşiv/günlük ve açık MiHAD penceresinde geri al / ekran görüntüsü.

Sunucu yalnız standart kütüphane, `mcp` SDK'sı ve MiHAD çekirdeğini (`workbench.core`, Qt'siz) kullanır. Kabuk
komutu, Python betiği ya da günlük (journal) ÇALIŞTIRMAZ. polyMesher MCP sunucusundan (`mcp_servers\polymesher`)
bağımsızdır; ikisi aynı istemcide yan yana kullanılabilir.

## Gereksinimler

- Depo kökünde `.venv` (önce `install_windows.bat` çalıştırılmış olmalı). Python 3.11 ya da üstü.
- `mcp>=2.3,<3` (kurulum betiği kurar). İnternet ya da proxy yoksa `mcp_servers\workbench\wheels\` klasörüne
  önceden indirilmiş wheel dosyaları konabilir.
- Canlı kip için MiHAD (`run_workbench.py`) aynı depodan çalıştırılmalıdır (köprü varsayılan olarak açıktır).

## Kurulum

Depo kökünden (ör. `C:\Users\hasret\Downloads\ANSYS_WORKBENCH`):

```bat
mcp_servers\workbench\kur_windows.bat hepsi
```

Bu komut sırayla:

1. `.venv\Scripts\python.exe` ile `requirements.txt` bağımlılığını kurar (`wheels\` varsa çevrimdışı).
2. `--selftest` çalıştırır: Python sürümü, depo kökü, `workbench.core` + `remote_ops`/`remote_channel` içe aktarma,
   `API_VERSION` uyumu, Qt modülünün YÜKLENMEDİĞİ, `mcp` sürümü, çalışma/durum klasörlerinin yazılabilirliği, motor
   kaydı ve açık MiHAD pencere sayısı. Hata varsa kurulum durur.
3. İstenen istemcilerin yapılandırmasını yazar ya da günceller.

| Komut | Ne yapar |
|---|---|
| `kur_windows.bat` | Yalnız bağımlılık kurar ve selftest çalıştırır. |
| `kur_windows.bat claude` | `<repo>\.mcp.json` içine `workbench` girdisini ekler (var olan `polymesher` girdisi korunur). |
| `kur_windows.bat claude-desktop` | `%APPDATA%\Claude\claude_desktop_config.json` dosyasına ekler (uygulamayı tepsiden Quit ile kapatıp açın). |
| `kur_windows.bat codex` | `<repo>\.codex\config.toml` içine `[mcp_servers.workbench]` ekler. |
| `kur_windows.bat codex-global` | `%USERPROFILE%\.codex\config.toml` (tüm Codex projelerini etkiler). |
| `kur_windows.bat opencode` | `<repo>\opencode.json` (opencode sürümüne göre v1/v2 biçimi). |
| `kur_windows.bat hepsi` | `claude` + `codex` + `opencode`. `claude-desktop` ve `codex-global` dahil değildir. |

Çıkış kodları: `0` başarılı, `1` `.venv` yok, `2` pip hatası, `3` selftest hatası, `4` istemci kaydı hatası,
`5` kullanım hatası. Yapılandırma dosyaları birleştirilir: diğer sunucu girdileri (ör. `polymesher`) ve ayarlar
korunur; değiştirilen dosyanın önce `<dosya>.bak` yedeği alınır; komut ikinci kez çalıştırılırsa dosya değişmez.
Yorum içeren `opencode.json` yeniden yazılmaz (şablon: `istemci_ornekleri\opencode_v2.jsonc`).

Elle kurulum için `istemci_ornekleri\` altındaki şablonlarda `{PYTHON}`, `{SCRIPT}`, `{REPO}` yer tutucularını
doldurun. Komut her istemcide aynıdır:

```bat
C:\Users\hasret\Downloads\ANSYS_WORKBENCH\.venv\Scripts\python.exe -I ^
  C:\Users\hasret\Downloads\ANSYS_WORKBENCH\mcp_servers\workbench\run_workbench_mcp.py ^
  --repo C:\Users\hasret\Downloads\ANSYS_WORKBENCH
```

Codex notu: Codex yalnız güvenilir projelerde proje `config.toml`'unu okur ve sunucuya ortam değişkenlerini yalnız
`env_vars` listesindekilerle aktarır (liste `WB_MCP_*`, `MTAGWB_*` ve `APPDATA`'yı içerir).

## Kipler: canlı ve dosya

| | Canlı kip | Dosya kipi |
|---|---|---|
| Ne zaman | Proje bir MiHAD penceresinde açık | Pencere yok (ya da başka proje) |
| İşlem nerede | Pencerenin GUI iş parçacığında (dosya kanalı ile) | Sunucu `.wbpj`'yi yükler, uygular |
| Kullanıcı görür mü | Evet, anında; Mesajlar panelinde `MCP: ...` satırı | Hayır (dosya değişir) |
| Geri al | Ctrl+Z (toplu işlem tek adım) | Yok |
| Diske yazma | Hayır (`saved: false`, başlıkta `*`); `save_project` ile | Her çağrıda (`saved: true`) |
| Güncelleme | GUI'de arka planda | Ayrık işçi süreç (`--job`), iş klasörü `.wb_mcp\jobs\` |

Hedef seçimi (her proje aracında `project` ve `session` argümanları):

1. `session` (MiHAD pencere pid'i) verilirse o pencere.
2. `project` (.wbpj yolu; göreli yol çalışma klasörüne göredir) verilirse: bir pencerede açıksa canlı kip, değilse
   dosya kipi.
3. İkisi de verilmezse: tek pencere açıksa o; hiç yoksa hata (`project` verin ya da `open_workbench`); birden çoksa
   `ambiguous` (+ pencere listesi).

Açık bir pencerede duran projeye dosya kipinde asla yazılmaz. Pencereler: `list_sessions`. MiHAD'i açmak:
`open_workbench(project=...)` (proje zaten açıksa o pencere kullanılır).

## Araçlar (38)

Salt okunur:

| Araç | Ne yapar |
|---|---|
| `server_info` | Sürüm, klasörler, izinli kökler, sınırlar, açık pencereler, çalışan işler, motor kipi, uyarılar |
| `list_templates` | Sistem şablonları ve bağlantı kuralları |
| `list_sessions` | Açık MiHAD pencereleri (pid, proje, dirty, busy, stale) |
| `list_projects` | Köklerde `.wbpj` arama |
| `describe_project` | Şema: sistemler, hücreler, bağlar, durumlar (`detail`: brief/normal/full) |
| `get_cell` | Tek hücre: ayarlar, çıktılar, parametreler, bağlar, açılabilir parametreler, doğrulama |
| `connection_options` | Bir hücrenin bağlanabileceği hücreler ve bağ türleri; bir şablonun bırakılabileceği yerler |
| `validate_project` | Şema denetimi (`deep=true`: motor doğrulaması da) |
| `get_update_status` | Güncelleme durumu; `wait_sec` ile bekler; `cell_jobs`: süren ayrık hücre işleri |
| `get_journal` | Proje günlüğü satırları |
| `read_doc` | KULLANIM, BAGLANTI_YONTEMLERI, ISTERLER, DX_IZLEME, SWIRLER_ENTEGRASYON, SPEC, README_MCP |
| `plan_update` | Güncellemede hangi hücreler koşacak (çalıştırmaz) |
| `list_design_data` | Parametreler / tasarım noktaları / isterler / açılabilir motor parametreleri |
| `tail_cell_log` | Hücrenin ayrık işinin log kuyruğu (`source`: tool = polyMesher/çözücü logu, engine = olay günlüğü) |

Değiştirici:

| Araç | Ne yapar |
|---|---|
| `open_workbench` | MiHAD penceresini açar, köprü oturumunu bekler |
| `create_project` | Boş `.wbpj` oluşturur (`open_in_gui` ile açar) |
| `add_system` | Şablondan sistem (`share_from` / `transfer_from` / `feed_to` ile bağlı) |
| `connect_cells` | Hücre bağla (`kind`: auto, transfer, share, dx; `src="PARAMS"` DX bağı) |
| `disconnect` | Bağı kaldır (`link` ya da `src`+`dst`) |
| `delete_system` | Sistemi sil (harfler kayar: yanıttaki `relettered`) |
| `modify_system` | Başlık / konum |
| `duplicate_system` | Çoğalt |
| `replace_cell_source` | Değiştir: hücre girdisini dış veri sistemiyle değiştir |
| `set_cell_settings` | Hücre ayarları (birleştirme ya da `replace`). MiHAD CFD Çözüm hücresi: `init_source` = `auto` \| `self` \| `linked` \| `none` (başlangıç alanını önceki sonuçtan yeni ağa aktarma) |
| `reset_cell` | Hücreyi sıfırla |
| `parameters` | `op`: expose, unexpose, set, add_derived, set_expression, rename |
| `design_points` | `op`: add, remove, duplicate, set_value, set_retain, set_current |
| `requirements` | `op`: set, add, remove, replace_all, report |
| `apply_operations` | Atomik toplu işlem (en çok 200), takma adlar, `dry_run` |
| `auto_layout` | Otomatik yerleşim |
| `update` | Güncelleme başlat (`scope`: project, system, cell, design_points) |
| `cancel_update` | Güncellemeyi durdur: önce nazik (çözücü yazıp durur); `force`: süreç ağacı / işçi ve hücre işleri sonlandırılır |
| `save_project` | Kaydet / farklı kaydet, `.wbpz` arşivi, günlük dışa aktarma |
| `gui_command` | Yalnız canlı: status, undo, redo, fit_view, screenshot, open_project, new_project, log_message, open_cell_tool |
| `watch_cell` | Süren ayrık hücre işini (Ağ/Çözüm) polyMesher/FoamStudio'da izleme kipinde açar (canlı ve dosya kipi) |
| `gui_sessions` | Canlı yayın yapan MiHAD pencereleri (salt okunur) |
| `gui_snapshot` | Bir pencerenin anlık durumu: proje, kirli, meşgul, sekme, seçim, iletişim kutusu, hücre durumları ve ayarları, parametreler, tasarım noktaları, Mesajlar'ın sonu |
| `gui_watch` | Kullanıcının arayüzde yaptığı değişiklikler (olaylar, `since_seq` + `wait_sec`): ayar, sema, hucre_durumu, parametre, tasarim_noktasi, secim, sekme, iletisim, is_basladi/is_bitti, mesaj, hata, kaydedildi |

Canlı yayın: her MiHAD penceresi `%LOCALAPPDATA%\MiHAD\Workbench\canli\<pid>\` altına yazar (`workbench/core/live_feed.py`,
`MIHAD_GUI_CANLI=0` kapatır). Komut satırı izleyicisi: `python -m workbench.core.live_feed --takip`. Açık pencereyi
düğme / iletişim kutusu / alan düzeyinde sürmek için ayrı **mihad-canli** sunucusu: `mcp_servers\mihad_canli\README.md`.

Kaynaklar: `workbench://templates`, `workbench://connection-rules`, `workbench://actions` (toplu işlem eylem
şeması), `workbench://sessions`, `workbench://docs/{ad}`.
İstemler: `build_cfd_workflow`, `diagnose_project`, `parametric_study`, `connect_systems`.

### Başvurular ve harf kayması

- Sistem: harf (`A`), `sid` (8 onaltılık) ya da toplu işlemde `$takma`.
- Hücre: `A2` (küçük harf de olur), `cid` (`1a2b3c4d:2`), `A:mesh` (A'daki ağ hücresi), `A#2` (A'nın 2. hücresi),
  toplu işlemde `$geo:mesh`.
- Bir sistem silinince sonraki harfler kayar. Her değiştirici yanıt `relettered` eşlemesi (`{"B": "A"}`) taşır;
  `describe_project` her sistem/hücre için kalıcı `sid`/`cid` verir.

## Tipik akışlar

**Geometri → Ağ → MiHAD Corrected kurmak (tek atomik çağrı):**

```json
apply_operations(project="calisma/akis.wbpj", operations=[
  {"action": "add_system", "args": {"template_id": "mesh", "title": "Ağ", "as": "m"}},
  {"action": "replace_cell_source", "args": {"cell": "$m:geometry", "template_id": "external_data",
     "settings": {"file": "C:/veri/kanal.step"}, "as": "ext"}},
  {"action": "add_system", "args": {"template_id": "mihad_corrected", "transfer_from": "$m:mesh", "as": "cfd"}}
])
```

Önce `dry_run=true` ile önizleyin. Hepsi tek sistemde isteniyorsa `add_system(template_id="fluid_flow_corrected")`.
Emekli çözücü şablonları (`fluid_flow`, `oscar`, `fluid_flow_private`, `oscar_private`) `rule` hatasıyla reddedilir;
`list_templates` bunları `retired: true` ve `replaced_by` ile gösterir.

**Hücre bağlamak:**

1. `connection_options(cell="A2")` → `as_source` listesinde hedef ve bağ türleri (`kinds`, `auto`).
2. `connect_cells(src="A2", dst="B1", kind="auto")` (aynı tip Geometri/Ağ/Kurulum önce paylaşım, diğerleri aktarım).
3. Parametre → DX: `connect_cells(src="PARAMS", dst="C1", kind="dx")`.

**Güncelleme:**

```
update(scope="project")                      -> {"update_id": "20261205-101500-ab12", "finished": false}
get_update_status(update_id=..., wait_sec=40) -> finished=true olana dek yineleyin
```

Canlı kipte `update_id` `live:<pid>:<no>` biçimindedir; güncelleme MiHAD penceresinde koşar ve kullanıcı izler.
Dosya kipinde güncelleme süresince proje kilitlidir (`locked`); `describe_project` yanıtı `job_running` taşır.

**Parametrik çalışma:** `parameters(op="expose", cell="A1", key="D", name="cap")` →
`design_points(op="add", name="DP1", values={"P1": 45})` → `update(scope="design_points")` →
`list_design_data(what="design_points")`.

**Canlı pencerede çalışma:** `open_workbench(project="calisma/akis.wbpj")` → değiştirici araçlar (kullanıcı anında
görür) → `gui_command(command="screenshot")` → `save_project()`. Yanlış bir adımı kullanıcı Ctrl+Z ile ya da ajan
`gui_command(command="undo")` ile geri alır.

## Ayarlar ve ortam değişkenleri

| Ayar | CLI | Ortam | Varsayılan |
|---|---|---|---|
| Depo kökü | `--repo` | `WB_MCP_REPO` | `workbench\` ve `run_workbench.py` içeren üst klasör |
| Durum klasörü | `--state-dir` | `WB_MCP_STATE_DIR` | `<repo>\.wb_mcp` |
| Çalışma klasörü (göreli yolların tabanı) | `--work-dir` | `WB_MCP_WORK_DIR` | `<repo>\calisma_mcp\workbench` |
| Ek kökler | `--allow-root YOL[:rw\|:ro]` | `WB_MCP_ROOTS` (`;` ayrımlı, `YOL*` = yazılabilir) | yok |
| Eşzamanlı güncelleme işi | | `WB_MCP_MAX_JOBS` | 1 |
| Bekleme üst sınırı (sn) | | `WB_MCP_MAX_WAIT` | 50 |
| GUI istek zaman aşımı (sn) | | `WB_MCP_GUI_TIMEOUT` | 15 |
| İş saklama (gün) | | `WB_MCP_KEEP_DAYS` | 30 |

MiHAD çekirdeğinin okuduğu `MTAGWB_FAKE_ENGINES` (sahte motorlar), `MTAGWB_SETTINGS`, `MTAGWB_APP_ROOT`,
`MTAGWB_ENGINE_FACTORY` sunucu ve işçi süreçlerinde de geçerlidir. GUI tarafında `MTAGWB_MCP_BRIDGE=0` köprüyü kapatır.
`.gitignore`'a `.wb_mcp/` ve `calisma_mcp/` ekleyin (`gitignore_ekleri.txt`).

## Güvenlik modeli

- Araçlar yalnız MiHAD çekirdeğinin beyaz listedeki şema eylemlerini (`remote_ops.ACTIONS`) ve köprü komutlarını
  çağırır. Kabuk komutu, Python betiği ve günlük çalıştırma aracı yoktur; `save_project(journal_path=...)` günlüğü
  yalnız dışa YAZAR.
- Bütün yol argümanları (`project`, `create_project.path`, `save_project` yolları, ekran görüntüsü, ister raporu
  klasörü, `open_workbench.project`) sanal alandan geçer: NUL, aygıt adları (`CON`, `NUL`, `COM1`...), `\\?\`
  önekleri, NTFS alternatif veri akışları (`a.wbpj:gizli`) ve (UNC kök tanımlı değilse) ağ yolları reddedilir;
  sembolik bağ/junction çözülür ve köklerle karşılaştırılır.
- Kökler: depo (yazılabilir), çalışma klasörü (yazılabilir), ek kökler. Depoda `bilesenler`, `workbench`,
  `mcp_servers`, `.venv`, `.git`, `docs`, `tests`, `kurulum`, `scripts` ve durum klasörü yazmaya her zaman kapalıdır.
- Canlı kip istisnası: kullanıcının GUI'de kendisinin açtığı proje köklerin dışında olabilir; şema işlemleri o
  pencerede yapılır, ama yol alan argümanlar yine sanal alandan geçer.
- `set_cell_settings` içindeki dosya yolu DEĞERLERİ denetlenmez (motor girdi yoludur, yalnız okunur). Ajanın
  verdiği yolları onaylarken buna dikkat edin.
- Kanal klasörü (`.wb_mcp\gui\kanal\<pid>`) yerel kullanıcıya açıktır; köprü yalnız beyaz liste eylemlerini yürütür.
  Aynı Windows kullanıcısı güven sınırı kabul edilir.
- Codex'te `default_tools_approval_mode = "writes"`: değiştirici araçlar onay ister.
- Depo kökündeki var olan dosyalar (`run_workbench.py`, `.mcp.json`, `CLAUDE.md`, `*.bat` ...) ezilemez; yalnız `.wbpj`/`.wbpz`/`.png` çıktıları yeniden yazılabilir. `journal_path` yalnız `.py` ya da `.txt` olabilir.

## Hata kodları

İletiler Türkçedir ve sonunda `[kod]` bulunur: `invalid`, `not_found`, `rule` (bağlantı/model kuralı; ileti
çekirdeğin gerekçesidir), `conflict`, `unsupported`, `io_error`, `internal`, `busy` (MiHAD güncelleme yapıyor),
`gui_modal` (pencerede açık iletişim kutusu), `gui_timeout` (`claimed:false` → işlem uygulanmadı, güvenle yeniden
deneyin; `claimed:true` → uygulanmış olabilir, `describe_project` ile doğrulayın), `expired`, `no_session`,
`ambiguous`, `locked`, `path_denied`, `path_readonly`.

## Sorun giderme

| Belirti | Çözüm |
|---|---|
| Araçlar istemcide görünmüyor | `kur_windows.bat` çıktısında selftest hatası var mı? Claude Code'da `/mcp`; Codex'te proje güvenilir mi? Claude masaüstü uygulamasını tepsiden Quit ile kapatıp açın. |
| `[invalid] ... project verin ya da open_workbench` | Açık pencere yok ve `project` verilmemiş. |
| `[ambiguous]` | Birden çok MiHAD penceresi: `list_sessions` → `session=<pid>`. |
| `[busy]` | MiHAD güncelleme yapıyor ya da açılışta bileşen eşitlemesi sürüyor; biraz sonra yeniden deneyin. |
| `[gui_modal]` | Pencerede açık bir iletişim kutusu (Seçenekler, dosya seçimi...) var; kapatın. |
| `[gui_timeout]` | Pencere yanıt vermiyor (`list_sessions` → `stale`). `claimed:false` ise yeniden deneyin. |
| `[locked]` | Dosya kipinde güncelleme işi sürüyor (`get_update_status`) ya da başka bir istemci yazıyor. |
| `[conflict] ... MiHAD penceresinde açık` | Proje açık pencerede; işlemi canlı kipte yapın (`project` aynı yol ya da `session`). |
| `[path_readonly]` | Korumalı klasöre yazma; projeyi çalışma klasörüne ya da depo altında başka bir klasöre kaydedin. |
| Güncelleme `lost` | İşçi süreç öldü (bilgisayar uyku/kapanma). `cancel_update` kilidi bırakır; `worker.err` ve `log.txt`: `.wb_mcp\jobs\<iş>\`. |
| İş sürerken proje GUI'de açıldı | İş bitince dosyayı yazar ve GUI'deki değişiklikler ezilebilir; işin bitmesini bekleyin ya da iptal edin. |
| Ayrıntılı günlük | `.wb_mcp\server.log`; GUI açma çıktısı `.wb_mcp\gui\gui_*.log`. |

Elle sınama: `.venv\Scripts\python.exe -I mcp_servers\workbench\run_workbench_mcp.py --selftest --repo .`

## Dosyalar

| Dosya | İçerik |
|---|---|
| `run_workbench_mcp.py` | Giriş betiği (`--selftest`, `--job`, `--version`) |
| `workbench_mcp\server.py` | 38 araç, kaynaklar, istemler |
| `workbench_mcp\target.py`, `filemode.py`, `livemode.py` | Hedef çözümleme, dosya kipi (kilit), canlı kip (kanal) |
| `workbench_mcp\jobs.py`, `worker.py` | Dosya kipi güncelleme işleri ve işçi |
| `workbench_mcp\sandbox.py`, `config.py` | Yol sanal alanı ve yapılandırma |
| `istemci_kaydet.py`, `kur_windows.bat`, `istemci_ornekleri\` | İstemci kaydı |
| `docs\MIMARI_PLAN.md` | Mimari plan |
| `tests\` | Testler (`wbmcp_support.py` ortak donanım) |

Testler (Linux/Windows): `QT_QPA_PLATFORM=offscreen MTAGWB_NO_SYNC=1 python -m pytest -q mcp_servers/workbench/tests`
(polymesher testleriyle aynı oturumda koşmayın). `gui_real` işaretli test gerçek MiHAD penceresi açar
(`-m "not gui_real"` ile atlanır).

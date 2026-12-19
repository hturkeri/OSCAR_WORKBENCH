# MiHAD canlı MCP (`mihad-canli`)

Açık MiHAD Workbench penceresini yapay zekâ istemcisinden (Claude masaüstü, Claude Code, Codex, opencode) **canlı**
süren MCP sunucusu. Mimari MitCad'in "Connect to the open desktop document" düzeni ve polyMesher canlı MCP'siyle
aynıdır: her değişiklik pencerede anında görünür, şema ve ayar değişiklikleri MiHAD'in geri al yığınına girer
(kullanıcı Ctrl+Z ile, ajan `undo` ile geri alır).

| Parça | Dosya | Görev |
|---|---|---|
| Dinleyici | `workbench/ui/mcp_live.py` | Her MiHAD penceresi 127.0.0.1'de (port işletim sisteminden) dinler; ilk satır `{"mihadAuth": jeton}`, sonra satır başına bir MCP JSON-RPC iletisi; araçlar Qt (GUI) iş parçacığında |
| Canlı yayın | `workbench/core/live_feed.py`, `workbench/ui/live_watch.py` | Kullanıcının arayüzde yaptığı her şey olay olarak: `ui_watch` (pencere içi), Workbench MCP'de `gui_watch` (dosyadan), komut satırı `python -m workbench.core.live_feed --takip` |
| Katalog / keşif | `workbench/core/mcp_live_catalog.py` | Araç listesi, yönergeler, keşif klasörü (Qt'siz) |
| Köprü | `mcp_servers/mihad_canli/mihad_mcp_kopru.py` | Canlı kayıtları yoklar, jetonla doğrular, en son etkinleşen pencereyi seçer, iletileri aynen iletir. Pencere yokken initialize / tools/list'i kendisi yanıtlar, araçlara "MiHAD açık değil" der; 2 sn'de bir yeniden arar |
| Kayıt | `mihad_canli_mcp_kaydet.bat`, `istemci_kaydet.py` | Köprüyü sınar, istemcilere `mihad-canli` adıyla ekler (diğer girdiler korunur, `.bak` yedeği) |

## Kurulum

```bat
mcp_servers\mihad_canli\mihad_canli_mcp_kaydet.bat                 rem Claude masaüstü (varsayılan)
mcp_servers\mihad_canli\mihad_canli_mcp_kaydet.bat claude codex    rem depo .mcp.json + .codex\config.toml
mcp_servers\mihad_canli\mihad_canli_mcp_kaydet.bat hepsi           rem claude + claude-desktop + codex + opencode
```

Claude masaüstünü kayıttan sonra tepsiden **Quit** ile tamamen kapatıp açın. MiHAD'i her zamanki gibi açın
(`run_windows.bat`, kısayol); dinleyici kendiliğinden açılır ve Mesajlar'a `Canlı MCP dinleyicisi açık` yazar.
Kaydedilen komut: `<repo>\.venv\Scripts\python.exe -I <repo>\mcp_servers\mihad_canli\mihad_mcp_kopru.py --repo <repo>`.
Açık pencereler: `python mcp_servers\mihad_canli\mihad_mcp_kopru.py --list-instances` (jeton yazılmaz).

## Araçlar (75)

**Gözlem ve izleme**

| Araç | Ne yapar |
|---|---|
| `ui_state` | Başlık, proje, kirli, meşgul / süren iş, genel ilerleme, sekme, seçim, açık iletişim kutusu, geri al / ileri al derinliği, yakınlaştırma, birimler, yuvalar, ayrık hücre işleri, son güncelleme, son hata, Mesajlar'ın sonu, yayın seq'i |
| `ui_log` | Mesajlar paneli (level / grep süzgeci) ve İlerleme tablosu |
| `ui_screenshot` | window, schematic, tab, properties, messages, progress, toolbox, dialog ya da herhangi bir `object_name` (PNG/JPEG) |
| `ui_watch` | Kullanıcının yaptığı değişiklikler: `since_seq`'ten sonraki olaylar (bekleyerek). Türler: proje, kaydedildi, sekme, secim, iletisim, sema, hucre_durumu, ayar (`A2.maxSize` eski → yeni), parametre, tasarim_noktasi, is_basladi, is_bitti, mesaj, hata, mcp |

**Görünüm ve rehberlik**: `ui_select` (hücre / sistem / bağ / Parametre Kümesi seç; Özellikler gösterir), `ui_open`
(şema, Parametre Kümesi, İsterler, DOE / optimizasyon sekmeleri, yuvaları aç / gizle), `view_camera` (sığdır,
yakınlaştır, %100, ortala), `ui_highlight` (hücreyi / sistemi çerçeveleyip ortalar, durum çubuğunda ve Mesajlar'da
rehber notu).

**Her düğme, menü ve alan**

| Araç | Ne yapar |
|---|---|
| `controls_list` | Menü çubuğu (objectName, kısayol, işaretli), şerit (`toolbar` kapsamı: şeritteki tüm düğmeler), pencere / sekme / iletişim kutusu düğmeleri, sağ tık menüleri (`cell_menu`, `system_menu`, `link_menu`, `params_menu`, `background_menu`) |
| `control_click` | Düğme / menü / sağ tık öğesine basar; olay döngüsünde çalışır, `wait_ms` sonra durum + yeni Mesajlar satırları + açılan iletişim kutusu döner. Çıkış reddedilir |
| `cell_action` | Hücre sağ tık menüsü (Düzenle, Güncelle, Sıfırla, Çalıştırma Konumu, Parametreleri Yönet, Canlı İzle, Ön Ayar Uygula, ...) |
| `ui_dialog` | Açık iletişim kutusunu okur (başlık, metin, alanlar, düğmeler), alanları doldurur, düğmeye basar (Tamam / İptal / Evet / Hayır ya da yazısı) |
| `widgets_list` / `widget_set` | Satır / sayı kutusu, açılır liste, onay, radyo, metin alanı, tablo hücresi: değeri okur ve arayüzden girilmiş gibi değiştirir |
| `ui_type` | Odaktaki alana metin, tuş ya da kısayol (`Ctrl+Z`, `F5`, `Escape`) |

**Proje ve tüm ayarlar**

| Araç | Ne yapar |
|---|---|
| `project_get` | Sistemler, hücreler (durum, ayarlar), bağlar, parametreler, tasarım noktaları |
| `settings_catalog` | Bir hücrenin arayüzdeki tüm ayarları: Özellikler'deki her yol (tür, değer), motorun açılabilir parametreleri, açılmış parametreler, çalıştırma konumu, hücreye özgü düzenleyiciler (OSCAR Private kurulum varsayılanları, Swirler ön ayarları, isterler, Ağ hücresinde yerel yeniden ağlama: `yerel_yeniden_ag` = `kapali` / `otomatik`, `yerel_bolge_eksen`, `yerel_bolge_konumlar`, son sonuç), sağ tık menüsü. Hücresiz: program ayarları |
| `settings_set` | Hücre ayarı: `values={"boundaries.inlet.velocity": 12}` (nokta ile iç içe), `unset`, `replace`. Tek geri al adımı |
| `run_location_set` | Ağ / Çözüm: seri, paralel (N işlemci), HPC |
| `settings_set` ile `init_source` | MiHAD CFD Çözüm hücresinin başlangıç alanı: `auto` (bağlı çözüm hücresi varsa o, yoksa hücrenin önceki sonucu), `self`, `linked`, `none`. `settings_catalog` yanıtında `editors.init_source` (değer, seçenekler); sağ tık karşılığı `cell_action(cell, "Başlangıç Alanı > …")` |
| `app_options_get` / `app_options_set` / `app_options_undo` | Araçlar > Seçenekler (bileşen dizinleri, Python yolları, işlemci sayısı, dosya saklama, ek seçenekler), Birimler menüsü, "değerleri proje birimlerinde göster", HPC profili (parola hariç); settings.json'a yazılır |
| şema araçları (40) | Workbench MCP'nin dosya kipindeki eylemlerin aynısı, canlı: `add_system`, `connect`, `disconnect`, `delete_system`, `duplicate_system`, `modify_system`, `replace_cell_source`, `auto_layout`, `set_cell_settings`, `reset_cell`, `expose_parameter`, `unexpose_parameter`, `set_parameter`, `add_derived_parameter`, `set_parameter_expression`, `rename_parameter`, `add_design_point`, `remove_design_point`, `duplicate_design_point`, `set_design_point_value`, `set_design_point_retain`, `set_current_design_point`, `set_requirement`, `add_requirement`, `remove_requirement`, `set_requirements`, `describe`, `describe_cell`, `list_templates`, `connection_options`, `validate`, `list_parameters`, `available_parameters`, `list_design_points`, `list_requirements`, `journal`, `plan_update`, `archive`, `export_journal`, `requirements_report` |
| `apply_operations` | Atomik toplu işlem (tek geri al adımı, `dry_run`) |

**Güncelleme, işler, dosya**: `update` → `job_wait` (finished=true olana dek) → `job_cancel` (nazik / `force`),
`cell_log` (polyMesher / çözücü logu), `open_cell_tool` (polyMesher / FoamStudio'da izle ya da Düzenle),
`debug_report` (polyMesher_debug.json, OSCAR_debug.json: özet, tanı, rapor metni), `undo`, `redo`, `project_save`,
`project_open`, `project_new`, `log_message`.

## Kurallar

- Güncelleme sürerken ya da iletişim kutusu açıkken şema / ayar değiştirilmez (`busy`, `gui_modal`); iletişim kutusu
  `ui_dialog` ile yanıtlanabilir.
- Proje diske yalnız `project_save` ile yazılır (başlıkta `*`). Program ayarları (`app_options_set`) hemen kaydedilir.
- Parola hiçbir araçla yazılmaz / okunmaz. Çıkış MCP'den yapılamaz.
- Windows'un yerel dosya seçme kutuları Qt penceresi değildir; dosya yolu gereken yerde `replace_cell_source` /
  `settings_set(values={"file": ...})` kullanın.

## Güvenlik ve ortam

Yalnız 127.0.0.1; jeton SHA-256 özetleriyle sabit zamanda karşılaştırılır; en çok 8 doğrulanmış istemci, 4 bekleyen
bağlantı, doğrulama 5 sn / 4 KiB. Keşif kaydı kullanıcıya özel klasörde (Windows `%LOCALAPPDATA%\cache\MiHAD\mcp`,
dosya izni 0600), pencere kapanınca silinir; ölü süreçlerinkini köprü ve pencere temizler.

| Ortam değişkeni | Etkisi |
|---|---|
| `MIHAD_NO_MCP=1` ya da `--no-mcp` | Dinleyiciyi kapatır (yayın sürer) |
| `MIHAD_GUI_CANLI=0` | Yayının dosyaya yazılmasını kapatır (`ui_watch` bellekten çalışır) |
| `MIHAD_MCP_DISCOVERY_DIR` | Keşif klasörü |
| `MIHAD_CANLI_DIR` | Yayın kökü (varsayılan `%LOCALAPPDATA%\MiHAD\Workbench\canli\<pid>\`: oturum.json, durum.json, olaylar.jsonl, mesajlar.log) |

Testler: `QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_ui_mcp_live.py` (gerçek TCP soketi, stdio köprüsü
alt süreci, iletişim kutusunun exec() iç döngüsünde yanıtlanması dahil).

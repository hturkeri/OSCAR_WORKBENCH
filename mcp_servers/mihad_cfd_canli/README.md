# MiHAD CFD canlı MCP (`mihad-cfd-canli`)

> MiHAD CFD (OSCAR) emekli çözücüdür. Bu köprü yalnız onun penceresini sürer; etkin çözücü MiHAD Corrected'ın
> penceresinde canlı dinleyici henüz yoktur.

Açık **MiHAD CFD (FoamStudio)** penceresini, yani OSCAR çözücü kurulum penceresini (Workbench'te çözüm kurulum
hücresi, ör. C1, sağ tık > **Düzenle**), yapay zekâ istemcisinden canlı süren MCP sunucusu. Mimari `mihad-canli` (MiHAD
Workbench) ve polyMesher canlı MCP'siyle aynıdır: her değişiklik pencerede anında görünür, kullanıcının arayüzde yaptığı
her değişiklik olay olarak izlenir.

| Parça | Dosya | Görev |
|---|---|---|
| Dinleyici | `bilesenler/oscar/GUI/foamstudio/ui/mcp_live.py` | Her MiHAD CFD penceresi 127.0.0.1'de (port işletim sisteminden) dinler; ilk satır `{"mihadCfdAuth": jeton}`, sonra satır başına bir MCP JSON-RPC iletisi; araçlar Qt (GUI) iş parçacığında |
| Canlı yayın | aynı dosya (`LiveFeed`) | 1 sn'de bir anlık görüntü; fark olay olur: model ayarı (`boundaries[inlet].vel_mag` eski → yeni), sayfa, sekme, iletişim kutusu, iş başladı / bitti, çözücü, başlatma durumu, konsol satırı, hata. `%LOCALAPPDATA%\MiHAD\CFD\canli\<pid>\` (oturum.json, durum.json, olaylar.jsonl) |
| Katalog / keşif | `bilesenler/oscar/GUI/foamstudio/core/live_catalog.py` | Araç listesi, yönergeler, keşif klasörü (yalnız standart kütüphane) |
| Köprü | `mcp_servers/mihad_cfd_canli/cfd_mcp_kopru.py` | `mihad-canli` köprüsünün mantığı, CFD kataloğu ve ayrı keşif klasörüyle (`%LOCALAPPDATA%\cache\MiHAD\cfd_mcp`). Pencere yokken initialize / tools/list'i kendisi yanıtlar, araçlara "MiHAD CFD açık değil" der; 2 sn'de bir yeniden arar |
| Kayıt | `mihad_cfd_canli_mcp_kaydet.bat`, `istemci_kaydet.py` | Köprüyü sınar, istemcilere `mihad-cfd-canli` adıyla ekler (diğer girdiler korunur, `.bak` yedeği) |

## Kurulum

```bat
mcp_servers\mihad_cfd_canli\mihad_cfd_canli_mcp_kaydet.bat                 rem Claude masaüstü (varsayılan)
mcp_servers\mihad_cfd_canli\mihad_cfd_canli_mcp_kaydet.bat claude codex    rem depo .mcp.json + .codex\config.toml
mcp_servers\mihad_cfd_canli\mihad_cfd_canli_mcp_kaydet.bat hepsi           rem claude + claude-desktop + codex + opencode
```

Claude masaüstünü kayıttan sonra tepsiden **Quit** ile tamamen kapatıp açın. MiHAD CFD'yi her zamanki gibi açın
(Workbench hücresi > Düzenle, `FoamStudio.bat`); dinleyici kendiliğinden açılır ve konsola
`Live MCP listener (mihad-cfd-canli) on 127.0.0.1:<port>` yazar. Açık pencereler:
`python mcp_servers\mihad_cfd_canli\cfd_mcp_kopru.py --list-instances` (jeton yazılmaz).

## Araçlar (30)

| Grup | Araçlar |
|---|---|
| Gözlem | `ui_state` (vaka, ağ, çözücü uygulaması, kirli, iş, sayfa, iletişim kutusu, başlatma durumu, son zaman, işlemci klasörleri), `ui_log` (konsol), `ui_screenshot` (window, graphics, page, console, ribbon, outline, residuals, tab, dialog, widget), `ui_watch` (kullanıcı değişiklikleri, `since_seq`) |
| Görünüm | `ui_open` (görev sayfası, şerit sekmesi, grafik sekmesi), `outline_open` (model ağacı öğesi; `edit=true` Viscous / Species / sınır koşulu ... iletişim kutusunu açar) |
| Her düğme ve alan | `controls_list` / `control_click` (tüm şerit düğmeleri `Solution > Initialization > Initialize`, File menüsü, sayfa, iletişim kutusu), `ui_dialog` (oku / doldur / bas), `widgets_list` / `widget_set`, `ui_type` |
| Kurulum | `case_get`, `settings_catalog` (modelden üretilen başvuru), `settings_get`, `settings_set` (yol sözdizimi OSCAR MCP'nin `edit_setup`'ıyla aynı: `general.time`, `models.viscous.model`, `boundaries[inlet].vel_mag`, `run.cores`; hepsi ya da hiçbiri), `settings_add_item`, `settings_remove_item`, `undo`, `redo`, `check_case` |
| Eylem | `case_write`, `case_open`, `initialize` (`method`, `discard_solution`; FGM tablosu hazırlığı / potentialFoam bitene dek bekler), `calculate`, `interrupt`, `job_wait`, `solver_log`, `console_command`, `log_message` |

## Kurallar

- `initialize` mevcut çözümü (zaman klasörleri > 0) siler; `calculate` çözücüyü başlatır. Kullanıcı onayı olmadan
  çağırmayın. Soru kutuları (`Initialize`, `Calculate`, işlemci sayısı) `ui_dialog` ile yanıtlanır.
- İletişim kutusu açıkken ayar değiştirilmez (`settings_set` reddeder); önce `ui_dialog` ile kapatın.
- `undo` / `redo` yalnız canlı MCP'nin ayar değişikliklerini kapsar (FoamStudio'nun kendi geri al yığını yoktur).
- Exit MCP'den yapılamaz.

## Ortam değişkenleri

| Değişken | Etkisi |
|---|---|
| `MIHAD_CFD_NO_MCP=1` ya da `--no-mcp` | Dinleyiciyi kapatır (yayın bellekte sürer) |
| `MIHAD_CFD_CANLI=0` | Yayının dosyaya yazılmasını kapatır |
| `MIHAD_CFD_MCP_DISCOVERY_DIR` | Keşif klasörü |
| `MIHAD_CFD_CANLI_DIR` | Yayın kökü |
| `MIHAD_CFD_MODELREF` | `modelref.py` yolu (varsayılan: depo kökünde `mcp_servers/oscar/oscar_mcp/modelref.py`) |
| `MIHAD_CFD_GUI_DIR` | Köprünün kataloğu okuduğu GUI klasörü (varsayılan `bilesenler/oscar/GUI`) |

Testler: `QT_QPA_PLATFORM=offscreen python -m pytest -q bilesenler/oscar/GUI/tests/test_mcp_live.py` (gerçek pencere,
gerçek TCP soketi, stdio köprüsü alt süreci, sahte OpenFOAM ve kutu ağı; Initialize sorusu `ui_dialog` ile ve
`discard_solution=true` ile yanıtlanır).

Not: Bir modal soru kutusu açıkken basılacak düğme her seferinde yeniden bulunur. PySide6'da `QMessageBox.question`
yığında kurulduğu için düğme sarmalayıcısı olay döngüsü turları arasında geçersizleşebiliyor.

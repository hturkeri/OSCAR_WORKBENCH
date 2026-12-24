# polyMesher canlı MCP (MitCad mimarisi)

Açık her polyMesher penceresi (MiHAD Workbench hücresinden ya da doğrudan açılmış) kendiliğinden bir MCP dinleyicisi
açar; yapay zekâ istemcisi stdio köprüsüyle bu pencereye bağlanır ve değişiklikler pencerede anında görünür.
Tasarım bire bir MitCad'inkidir (`bilesenler/mitcad/docs/mcp.md`, "Connect to the open desktop document").

| Parça | Dosya | Görev |
|---|---|---|
| Dinleyici | `pmgui/mcp_live.py` | 127.0.0.1, port işletim sisteminden; ilk satır `{"pmAuth": jeton}`; sonra satır başına bir MCP JSON-RPC iletisi; araçlar Qt ana iş parçacığında |
| Katalog / keşif | `pmgui/mcp_live_araclar.py` | araç listesi, yönergeler, keşif klasörü, süreç denetimi (Qt'siz) |
| Köprü | `polymesher_mcp_kopru.py --connect` | canlı kayıtları yoklar, jetonla doğrular, en son etkinleşen pencereyi seçer, iletileri aynen iletir; pencere yokken initialize / tools/list'i kendisi yanıtlar, araçlara "polyMesher açık değil" der, 2 sn'de bir yeniden arar |
| Kayıt | `polymesher_canli_mcp_kaydet.bat` | köprüyü sınar, Claude masaüstü ayarına `polymesher-canli` adıyla ekler (ayarın yedeği alınır) |

Keşif klasörü: Windows `%LOCALAPPDATA%\cache\polyMesher\mcp` (macOS `~/Library/Caches/polyMesher/mcp`, Linux
`~/.cache/polyMesher/mcp`); `POLYMESHER_MCP_DISCOVERY_DIR` değiştirir. Kayıt: `{instance, pid, host, port, token,
activated_ms, title, project, geometry, clients}`; pencere kapanınca silinir, ölü süreçlerinkini köprü ve pencere temizler.
Güvenlik: yalnız 127.0.0.1; jeton SHA-256 özetleriyle sabit zamanda karşılaştırılır; en çok 8 doğrulanmış istemci, en çok
4 bekleyen bağlantı, doğrulama 5 sn / 4 KiB ile sınırlı. `--no-mcp` ya da `POLYMESHER_NO_MCP=1` dinleyiciyi kapatır.

Araçlar: `ui_state`, `project_get`, `settings_set` (canlı; geri alma adımı), `settings_undo`, `task_select`,
`controls_list`, `control_click`, `generate` (surface | volume), `job_wait`, `job_cancel`, `project_save`,
`ui_screenshot` (window | view), `view_camera`, `display_mode`.

Köprü listesi: `python polymesher_mcp_kopru.py --list-instances` (jeton yazılmaz).

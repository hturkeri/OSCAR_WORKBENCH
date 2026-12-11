# MiHAD MCP Sunucusu — Mimari Plan

Hedef dosya: `mcp_servers/workbench/docs/MIMARI_PLAN.md`. Bağlayıcı sözleşme `docs/SPEC.md`'dir; bu plan yalnız EKLEME yapar.

## 0. Amaç ve kapsam

Claude Code, Codex ve opencode'dan MiHAD proje şemasını yönetmek: sistem ekleme, hücre bağlama/ayırma, silme/çoğaltma/adlandırma/taşıma, Değiştir, hücre ayarları, parametreler, tasarım noktaları, isterler, güncelleme (uzun iş), doğrulama, otomatik yerleşim, atomik toplu işlem, kaydet/arşiv/günlük, canlı GUI'de geri al/ekran görüntüsü.

İki çalışma kipi, tek işlem kodu:
- **Canlı kip**: açık MiHAD penceresine dosya kanalı üzerinden komut; işlem GUI iş parçacığında yürür, kullanıcı anında görür, Ctrl+Z ile geri alır. Diske yazılmaz (başlıkta `*`), `save_project` kaydeder.
- **Dosya kipi**: GUI yok; sunucu `.wbpj`'yi yükler, işlemi uygular, hemen kaydeder.

Kapsam dışı (bilinçli): MCP'den Python betiği/günlük çalıştırma, bileşen arayüzü açma (Düzenle), Seçenekler/araç yolları değiştirme, GUI'yi kapatma.

## 1. Katmanlar ve ajan sahipliği

```
İstemci (Claude Code / Codex / opencode)
   | stdio JSON-RPC
workbench_mcp.server            (C)  araçlar, hedef çözümleme, sanal alan, kilit, işler
   |-- dosya kipi --> workbench.core.remote_ops.execute(Project, ...)          (A)
   |-- canlı kip  --> workbench.core.remote_channel.request(...)               (A)
                          | dosyalar: <durum>/gui/kanal/<pid>/istek|yanit
                      workbench.ui.mcp_bridge.McpBridge (QTimer)               (B)
                          --> remote_channel.ChannelServer.poll_once(handler)  (A)
                          --> remote_ops.execute(controller.project, ...)      (A)
```

| Ajan | Dosyalar | Bağımlılık |
|---|---|---|
| A | `workbench/core/remote_ops.py`, `workbench/core/remote_channel.py`, `tests/test_remote_ops.py`, `tests/test_remote_channel.py`, `docs/SPEC_NOTES.md` eki, `.gitignore` eki | yalnız çekirdek |
| B | `workbench/ui/mcp_bridge.py`, `workbench/ui/mainwindow.py` içinde `main()` kancası, `tests/test_ui_mcp_bridge.py` | A'nın arayüzü (§3, §4) |
| C | `mcp_servers/workbench/**` | A'nın arayüzü (§3, §4) |

Sıralama: A ilk iş olarak iki modülün İSKELETİNİ (bu plandaki imzalar, `ACTIONS` tablosu, `RemoteOpError`, `ChannelServer`/`request` gövdeleri `NotImplementedError` olabilir) teslim eder; B ve C buna karşı yazar. `SPEC_NOTES.md` ve `.gitignore` yalnız A'nındır (çakışma olmasın).

## 2. Kesin dosya listesi

### 2.1 Çekirdek (A)
- `workbench/core/remote_ops.py` — Qt'siz işlem katmanı: başvuru çözümleme, `describe_*`, `connection_options`, `validate`, `auto_layout`, `execute`, `apply_operations`, `run_update`, `ACTIONS`.
- `workbench/core/remote_channel.py` — Qt'siz, yalnız standart kütüphane: durum klasörü, oturum kaydı, istek/yanıt dosya protokolü (istemci `request`, sunucu ucu `ChannelServer`), `pid_alive`.
- `tests/test_remote_ops.py`, `tests/test_remote_channel.py`.
- `docs/SPEC_NOTES.md` — yeni bölüm "MCP uzaktan işlem katmanı (2026-12)": iki yeni çekirdek modül, `ui/mcp_bridge.py`, `main()` kancası, ortam değişkenleri, `.wb_mcp/` düzeni, `project_loaded` olayına eklenen `remote=True` alanı.
- `.gitignore` — `.wb_mcp/` satırı (`calisma_mcp/` zaten var).

### 2.2 GUI köprüsü (B)
- `workbench/ui/mcp_bridge.py` — `McpBridge(QObject)` + `install(win)`.
- `workbench/ui/mainwindow.py` — yalnız `main()` içinde, `win = MainWindow()` ve `apply_taskbar_identity(win)` satırlarından sonra:
  ```python
  if os.environ.get("MTAGWB_MCP_BRIDGE", "1") != "0":
      try:
          from .mcp_bridge import install as _install_mcp_bridge
          _install_mcp_bridge(win)
      except Exception:  # noqa: BLE001 - köprü hatası uygulamayı durdurmasın
          pass
  ```
  `MainWindow.__init__` ve `closeEvent` DEĞİŞMEZ.
- `tests/test_ui_mcp_bridge.py`.

### 2.3 MCP sunucusu (C) — `mcp_servers/workbench/`
| Dosya | Sorumluluk |
|---|---|
| `run_workbench_mcp.py` | Giriş betiği (`-I` ile çalışır; kendi klasörünü `sys.path`'e ekler) |
| `workbench_mcp/__init__.py` | `__version__` |
| `workbench_mcp/__main__.py` | Kipler: stdio sunucu (varsayılan), `--selftest`, `--job <iş klasörü>`, `--version`; günlükleme (stderr + `state_dir/server.log`) |
| `workbench_mcp/config.py` | `ServerConfig`, `load_config(argv, env)`; `--repo --state-dir --work-dir --allow-root`; `WB_MCP_*` |
| `workbench_mcp/errors.py` | `WbMcpError(message_tr, *, code, details)` (polymesher `PmMcpError` eşi) |
| `workbench_mcp/sandbox.py` | Yol sanal alanı (polymesher `sandbox.py` uyarlaması) |
| `workbench_mcp/wbcore.py` | Depo kökünü `sys.path`'e ekleme, `workbench.core` tembel içe aktarma, motor kaydı önbelleği, `load_project(path)`, Qt modülü yüklenmedi denetimi |
| `workbench_mcp/target.py` | Hedef çözümleme (`resolve_target`), oturum listesi |
| `workbench_mcp/filemode.py` | Proje kilidi, yükle → `remote_ops` → kaydet |
| `workbench_mcp/livemode.py` | `remote_channel.request` sarmalayıcısı, hata çevirisi, meşgul bekleme |
| `workbench_mcp/jobs.py` | Güncelleme işleri: iş klasörü, başlatma, durum, iptal, temizleme |
| `workbench_mcp/worker.py` | `--job` işçisi (çekirdek `Updater` ile güncelleme) |
| `workbench_mcp/procutil.py` | polymesher `procutil.py`'den kırpılmış kopya: `spawn_detached`, `pid_alive`, `process_ctime`, `kill_tree` |
| `workbench_mcp/gui_launch.py` | `open_workbench`: GUI'yi ayrık süreçte başlatma, oturumu bekleme |
| `workbench_mcp/prompts_tr.py` | `INSTRUCTIONS_TR`, `TOOL_DESC`, istem metinleri |
| `workbench_mcp/server.py` | `build_server(cfg) -> MCPServer`, `TOOL_NAMES`, `clip`, `_guard`, `_quiet`; `from __future__ import annotations` YOK |
| `istemci_kaydet.py` | İstemci kaydı (`SERVER_NAME = "workbench"`) |
| `kur_windows.bat` | pip + selftest + kayıt (`hepsi` = claude codex opencode) |
| `istemci_ornekleri/` | `claude_mcp.json`, `codex_config.toml`, `opencode_v1.json`, `opencode_v2.jsonc` |
| `requirements.txt` | `mcp>=2.3,<3` |
| `gitignore_ekleri.txt` | `.wb_mcp/`, `calisma_mcp/` |
| `README.md` | Kurulum, araç listesi, kipler, güvenlik, sorun giderme |
| `docs/MIMARI_PLAN.md` | Bu belge |
| `tests/` | `wbmcp_support.py` (ortak donanım; `conftest.py` yalnız bunu `sys.path`'e ekler), `test_config.py`, `test_sandbox.py`, `test_target.py`, `test_filemode.py`, `test_jobs.py`, `test_livemode.py`, `test_protocol_inproc.py`, `test_protocol_stdio.py`, `test_istemci_kaydet.py` |

`workbench_mcp`, `polymesher_mcp`'yi içe AKTARMAZ (bağımsız paket; gerekenler kopyalanır).

## 3. `remote_ops` — KESİN kamu arayüzü (A yazar; B ve C buna güvenir)

### 3.1 Sabitler ve hata türü
```python
API_VERSION = 1

class RemoteOpError(Exception):
    def __init__(self, message_tr: str, code: str = "invalid", details: dict | None = None): ...
    message_tr: str; code: str; details: dict
    def to_dict(self) -> dict      # {"code", "message_tr", "details"}
    @classmethod
    def from_dict(cls, d: dict) -> "RemoteOpError"
```
Hata kodları (kapalı küme):

| Kod | Anlam |
|---|---|
| `invalid` | Eksik/bilinmeyen/yanlış tipte argüman, bilinmeyen eylem |
| `not_found` | Sistem/hücre/bağlantı/parametre/DP/şablon yok (çekirdek `KeyError`) |
| `rule` | Bağlantı ya da model kuralı ihlali (çekirdek `ValueError`, `ExpressionError`); ileti çekirdeğin Türkçe gerekçesidir |
| `conflict` | Belirsiz başvuru (birden çok eşleşme) |
| `unsupported` | Bu bağlamda izinli değil (ör. toplu işlemde `reset_cell`) |
| `io_error` | Dosya sistemi (`OSError`, `fsutil.FileLockedError`) |
| `internal` | Beklenmeyen hata (ileti: tür adı; ayrıntı çağıranın günlüğüne) |

Köprü/sunucu katmanında eklenen kodlar (remote_ops üretmez): `busy`, `gui_modal`, `gui_timeout`, `expired`, `no_session`, `ambiguous`, `locked`, `path_denied`, `path_readonly`.

### 3.2 Başvuru sözdizimi
Sistem başvurusu: harf (`"A"`, büyük/küçük duyarsız) | `sid` (8 onaltılık) | `"$takma"`.
Hücre başvurusu (sırayla denenir):
1. `uid` (`"A2"`, büyük/küçük duyarsız) ya da `cid` (`"1a2b3c4d:2"`) — `Project.find_cell`.
2. `"<sistem-başvurusu>:<hücre-tipi>"` (`"A:mesh"`, `"$geo:mesh"`): o sistemde GÖRÜNEN (paylaşılan dahil) o tipteki hücre; tipten birden çok varsa `conflict`.
3. `"<sistem-başvurusu>#<n>"` (`"$geo#2"`): sistemin n'inci (1 tabanlı) görünen hücresi.
4. `"PARAMS"` yalnız `connect.src` ve `disconnect.src` için.

```python
def resolve_system(project, ref: str, aliases: dict[str, str] | None = None) -> System
def resolve_cell(project, ref: str, aliases: dict[str, str] | None = None) -> Cell
```
`aliases`: takma ad → `sid`. Çözümlenen her başvuru çekirdeğe KALICI kimlikle (`sid`/`cid`) geçirilir; böylece silme sonrası yeniden harflemeden etkilenmez.

### 3.3 Betimleme sözlükleri (dönüş biçimleri)
```
SystemInfo = {"letter","sid","template_id","title","group","pos":[x,y],"cells":[CellBrief]}
CellBrief  = {"uid","cid","type","title","engine_id","state","state_symbol","state_title","message",
              "owned":bool,          # bu sistem hücrenin sahibi mi (False = paylaşılan; uid sahibin harfini taşır)
              "owner":"A","shared_by":["B"],"inputs":["C1"],"n_params":int}
LinkInfo   = {"id","kind","src","dst","src_ref","dst_ref"}     # share: dst = sistem harfi, dst_ref = "sys:<sid>"
ParamInfo  = {"id","name","value","unit","direction","owner","owner_cid","key","expression","role"}
DpInfo     = {"name","state","retain","values":{pid:değer}}    # values yalnız detail="full" ya da list_design_points
```
```python
def describe_project(project, detail: str = "normal") -> dict
```
`detail`: `"brief" | "normal" | "full"`.
```
{"api_version":1,"name","path":str|None,"files_dir","counts":{"systems","cells","links","parameters","design_points"},
 "systems":[SystemInfo],"links":[LinkInfo],"state_summary":{"uptodate":3,"update":4,...},
 "text": project.summary(),
 # normal ve full:
 "parameters":[ParamInfo],"design_points":[DpInfo],
 # yalnız full:
 "cells_detail":{uid:{"settings","outputs","last_out_params","dirname"}},"journal_tail":[son 30 satır]}
```
`brief`'te `CellBrief` yalnız `uid, cid, type, state, owned` taşır.
```python
def describe_cell(project, ref: str, *, engines=None,
                  include: tuple[str, ...] = ("settings", "outputs", "parameters", "links", "upstream")) -> dict
```
```
{"cell":CellBrief,"system":{"letter","sid","title","template_id"},"dir":str,
 "settings":{...},"outputs":{...},"parameters":[ParamInfo],"links":[LinkInfo],
 "upstream":[uid],"downstream":[uid],
 "requirements":[kayıt]            # yalnız İsterler hücresi
 "available_parameters":[{"key","name","value","unit","direction"}]   # include'da varsa ve engines verilmişse
 "validation":[str]}               # include'da varsa ve engines verilmişse: motor validate(ctx)
```
```python
def list_templates() -> dict
# {"groups":[{"group","templates":[{"id","title","group","description","cells":[tip],
#   "engine_ids":{tip:id},"is_dx":bool,"feeds_on_drop":bool}]}], "cell_types":{tip:{"title","multi_input","root_capable","root_keys","dx","self_contained"}}}
def connection_rules() -> dict
# {"rules":{kaynak_tip:[hedef_tip]},"multi_input":[tip],"link_kinds":{"transfer":"...","share":"...","dx":"...","param":"..."},
#  "auto_kind_tr":"Aynı tip Geometri/Ağ/Kurulum: önce paylaşım; diğerleri: önce veri aktarımı"}
def connection_options(project, cell: str | None = None, template_id: str | None = None,
                       include_blocked: bool = False) -> dict
```
`cell` verilirse:
```
{"cell":CellBrief,
 "as_source":[{"cell":uid,"kinds":["share","transfer"],"auto":"share"}],     # bu hücreden bağlanabilecek hedefler
 "as_target":[{"cell":uid,"kinds":[...],"auto":...}],                         # bu hücreye bağlanabilecek kaynaklar
 "new_downstream_templates":[id],   # Project.transfer_to_new_templates
 "new_upstream_templates":[id],     # Project.transfer_from_new_templates
 "existing_links":[LinkInfo],
 "blocked":[{"other":uid,"direction":"to"|"from","kind","reason_tr"}]}       # yalnız include_blocked
```
`template_id` verilirse: `{"template":{...},"drop_targets":{"share":[uid],"transfer":[uid],"feed":[uid]}}` (`Project.valid_drop_targets`; `feed` yoksa boş liste). İkisi de verilirse ikisi de döner; hiçbiri verilmezse `invalid`.

```python
def auto_kind_order(project, src: str, dst: str) -> list[str]
```
`ProjectController._kind_order`'ın çekirdek eşi: `src == "PARAMS"` → `["dx"]`; aynı tip ve tip ∈ {geometry, mesh, setup} → `["share","transfer"]`; aynı tip diğer → `["transfer","share"]`; farklı tip → `["transfer"]`.

```python
def validate(project, *, engines=None, settings=None, deep: bool = False) -> dict
# {"ok":bool (hata yoksa),"counts":{"error","warning","info"},
#  "issues":[{"severity","code","cell":uid|None,"system":harf|None,"message_tr","hint_tr"}],"states":{uid:durum}}
```
Yapısal denetimler (kod): `empty_project` (info), `unfulfilled` (error; ipucunda `connection_options` önerisi ve kök hücre için `root_keys`), `failed` (error; hücre iletisi), `attention`/`interrupted` (warning), `needs_update`/`needs_refresh` (info), `dx_unlinked` (error; DX hücresi PARAMS'a bağlı değil), `dx_no_inputs` (warning; giriş parametresi yok), `derived_error` (error; türetilmiş ifade değerlendirilemiyor), `overlap` (info; iki sistem aynı konumda), `dp_stale` (info). `deep=True` ve `engines` verilmişse hücre başına `engine.validate(ctx)` çağrılır (`Updater(project, engines, settings=settings).make_context`), her uyarı `engine_validate` (warning); motor hatası yakalanıp `engine_error` (warning) olur.

### 3.4 Yerleşim
```python
LAYOUT = {"block_w": 196.0, "header_h": 24.0, "row_h": 22.0, "col_gap": 110.0, "row_gap": 56.0,
          "x0": 40.0, "y0": 40.0, "param_bar_h": 26.0}        # ui/schematic.py değerlerinin kopyası
def system_height(project, system) -> float
def next_free_pos(project, near: tuple[float, float] | None = None) -> tuple[float, float]
def auto_layout(project, systems: list[str] | None = None, apply: bool = True) -> dict   # {"positions":{harf:[x,y]},"moved":int}
```
`auto_layout`, `SchematicScene.auto_layout` ile aynı algoritmadır (sütun = sistemler arası bağlantı derinliği; DX sistemleri alt satırda); testte iki sonuç karşılaştırılır. `next_free_pos`: `near` verilmezse en sağdaki sistemin 300 px sağı, en üst y; var olan sistem dikdörtgenleriyle çakışma varsa aşağı kaydırır.

### 3.5 `execute`
```python
@dataclass
class OpContext:
    engines: Any = None            # EngineRegistry; None ise project.engines
    settings: Any = None           # WorkbenchSettings (deep doğrulama / available_parameters için)
    aliases: dict[str, str] = field(default_factory=dict)    # takma ad -> sid

@dataclass(frozen=True)
class ActionSpec:
    name: str; summary_tr: str
    mutating: bool                 # proje modelini değiştirir (geri al adımı gerekir)
    file_io: bool = False          # diske proje dışı yazar ya da geri alınamaz dosya etkisi var
    batchable: bool = True         # apply_operations içinde kullanılabilir
    args: dict = ...               # JSON-Schema benzeri: {"properties":{ad:{"type","description"}},"required":[...]}

ACTIONS: dict[str, ActionSpec]
def action_schema() -> dict        # {"api_version":1,"actions":{ad:{"summary_tr","mutating","file_io","batchable","args"}}}

def execute(project, action: str, args: dict | None = None, *, ctx: OpContext | None = None) -> dict
```
Dönüş zarfı (her eylem):
```
{"action":str,"changed":bool,"result":{...eyleme özgü...},
 "relettered":{"systems":{"B":"A"},"cells":{"B1":"A1"}},     # yoksa boş sözlükler
 "warnings_tr":[str]}                                         # işlem sırasında yayılan warning/error iletileri
```
Kurallar:
- Bütün eylem `project.lock` altında çalışır. Argümanlar katı doğrulanır (bilinmeyen anahtar → `invalid`).
- `relettered` ve `warnings_tr`, eylem süresince projeye geçici dinleyici eklenerek (`renamed` + `relettered=True`, `message`) toplanır.
- Çekirdek hataları §3.1'e göre çevrilir; `KeyError` iletisi `exc.args[0]`'dır.
- MEŞGULİYET DENETİMİ YAPMAZ: güncelleme sürerken çağırmamak çağıranın (köprü: `controller.busy`; dosya kipi: proje kilidi) sorumluluğudur.
- Her değiştirici eylem çekirdeğin `@journaled` yöntemini çağırdığı için günlüğe kendiliğinden yazılır.

### 3.6 Eylem tablosu
`ref` = §3.2 başvurusu. `as` (takma ad) yalnız sistem üreten eylemlerde. `pos` = `[x, y]`.

Değiştirici — yapı:

| Eylem | Argümanlar (`*` zorunlu) | Çekirdek çağrısı | `result` |
|---|---|---|---|
| `add_system` | `template_id*`, `title`, `pos`, `share_from` ref, `transfer_from` ref, `feed_to` ref, `as` | en çok biri: `share_from`/`transfer_from` → `add_system(...)`; `feed_to` → `transfer_from_new(feed_to, template_id, pos)` (+ `title` varsa `rename_system`); `pos` yoksa `next_free_pos` (bağlıysa kaynak sistemin ±260 px yanı yakınında) | `{"system":SystemInfo,"links_added":[LinkInfo]}` |
| `connect` | `src*` ref veya `"PARAMS"`, `dst*` ref, `kind` (`auto` varsayılan, `transfer`, `share`, `dx`) | `auto`: `auto_kind_order` sırasıyla ilk başarılı `connect` | `{"link":LinkInfo,"kind":kullanılan}` |
| `disconnect` | `link` (`"L3"`) YA DA `src`+`dst` (+`kind`); share bağında `dst` sistem başvurusu | `delete_link`; `src`+`dst` birden çok bağa uyarsa `conflict` | `{"removed":[LinkInfo]}` |
| `delete_system` | `system*` | `delete_system` | `{"deleted":{"sid","letter","title"}}` |
| `duplicate_system` | `system*`, `pos`, `title`, `as` | `duplicate_system` (+ `rename_system`) | `{"system":SystemInfo}` |
| `modify_system` | `system*`, `title`, `pos` (en az biri) | `rename_system`, `move_system` | `{"system":SystemInfo}` |
| `replace_cell_source` | `cell*`, `template_id` (`external_data`), `settings` (yeni sistemin besleyen hücresine uygulanır, ör. `{"file": yol}`), `as` | `replace_cell_source` (+ `set_cell_settings`) | `{"system":SystemInfo,"links_added":[LinkInfo]}` |
| `auto_layout` | `systems` [ref] | §3.4 | `{"positions":{harf:[x,y]},"moved":n}` |

Değiştirici — hücre, parametre, tasarım noktası, ister:

| Eylem | Argümanlar | `result` |
|---|---|---|
| `set_cell_settings` | `cell*`, `settings*` dict, `replace` (False) | `{"cell":CellBrief,"settings":{...}}` |
| `reset_cell` (`file_io`, `batchable=False`) | `cell*` | `{"cell":CellBrief}` |
| `expose_parameter` | `cell*`, `key*`, `name` (varsayılan `key`), `value`, `unit`, `direction` (`input`) | `{"parameter":ParamInfo}`; `value` verilmezse ve motor `available_parameters` değeri bulunamazsa `invalid` |
| `unexpose_parameter` | `parameter*` (P-id ya da ad) | `{"removed":pid}` |
| `set_parameter` | `parameter*`, `value*` | `{"parameter":ParamInfo}` |
| `add_derived_parameter` | `name*`, `expression*`, `unit` | `{"parameter":ParamInfo}` |
| `set_parameter_expression` | `parameter*`, `expression*` | `{"parameter":ParamInfo}` |
| `rename_parameter` | `parameter*`, `name*` | `{"parameter":ParamInfo}` |
| `add_design_point` | `values` `{P-id\|ad: değer}`, `name`, `retain` | `{"design_point":DpInfo}` |
| `remove_design_point` | `name*` | `{"removed":ad}` |
| `duplicate_design_point` | `name*` | `{"design_point":DpInfo}` |
| `set_design_point_value` | `name*`, `parameter*`, `value*` | `{"design_point":DpInfo}` |
| `set_design_point_retain` | `name*`, `retain*` | `{"design_point":DpInfo}` |
| `set_current_design_point` | `name*` | `{"design_point":DpInfo}` |
| `set_requirement` | `cell*`, `id*`, `fields*` (`requirements.FIELDS` alt kümesi) | `{"requirement":kayıt}` |
| `add_requirement` | `cell*`, `fields*` (`id` isteğe bağlı) | `{"requirement":kayıt}` |
| `remove_requirement` | `cell*`, `id*` | `{"removed":id}` |
| `set_requirements` | `cell*`, `records*` | `{"requirements":[kayıt]}` |

Salt okunur (`mutating=False`):

| Eylem | Argümanlar | `result` |
|---|---|---|
| `describe` | `detail` | `describe_project` çıktısı |
| `describe_cell` | `cell*`, `include` | `describe_cell` çıktısı |
| `list_templates` | — | §3.3 |
| `connection_options` | `cell`, `template_id`, `include_blocked` | §3.3 |
| `validate` | `deep` | §3.3 |
| `list_parameters` | — | `{"parameters":[ParamInfo]}` |
| `available_parameters` | `cell*` | `{"parameters":[...]}` (motor yoksa boş + uyarı) |
| `list_design_points` | — | `{"design_points":[DpInfo, values dahil]}` |
| `list_requirements` | `cell*` | `{"requirements":[kayıt]}` |
| `journal` | `tail` (varsayılan 50; 0 = tümü) | `{"lines":[...],"n_lines":int}` |
| `plan_update` | güncelleme isteği (§3.8) | `{"order":[uid],"will_run":[uid],"skipped":[{"cell","reason_tr"}]}` |

Dosya eylemleri (`file_io=True`, `batchable=False`; yol denetimi ÇAĞIRANIN işidir):

| Eylem | Argümanlar | `result` |
|---|---|---|
| `save` | `path` | `{"path":str}` |
| `archive` | `path*` | `{"path":str}` |
| `export_journal` | `path*` | `{"path":str,"n_lines":int}` |
| `requirements_report` | `cell*`, `out_dir` | `{"html":str,"csv":str}` |

### 3.7 `apply_operations` (atomik toplu işlem)
```python
def apply_operations(project, operations: list[dict], *, atomic: bool = True, dry_run: bool = False,
                     ctx: OpContext | None = None) -> dict
```
Her öge: `{"action": str, "args": {...}}`; sistem üreten eylemde `args.as` takma adı sonraki ögelerde `"$ad"` ile kullanılır. En çok 200 öge. `batchable=False` eylem → `unsupported` (hiçbir şey uygulanmadan).

Başarı:
```
{"ok":True,"atomic":bool,"dry_run":bool,"applied":n,
 "results":[{"index","action","ok":True,"result":{...}}],
 "aliases":{"geo":{"sid","letter"}},"relettered":{bileşik eşleme},"warnings_tr":[...],"rolled_back":bool,
 "preview": describe_project(brief)}       # yalnız dry_run
```
Hata:
- `atomic=True`: ilk hatada geri sarılır ve özgün koduyla `RemoteOpError` fırlatılır; `details = {"index","action","results":[kısmi],"rolled_back":True}`.
- `atomic=False`: ilk hatada durur, `{"ok":False,"applied":k,"results":[..., {"index","action","ok":False,"error":{...}}],"rolled_back":False}` döner (istisna yok).

Geri sarma yordamı (tek yerde, `_rollback`):
1. Başta: `snap = json.loads(json.dumps(project.to_dict(), ensure_ascii=False, default=str))`, `n_journal = len(project.journal.lines)`, `dirs0 = set(project._used_dirnames)`.
2. Geri sarmada, kilit altında: `project._load_dict(snap)`; `del project.journal.lines[n_journal:]`; işlem sırasında eklenen dizin adları (`_used_dirnames - dirs0`, `_load_dict`'ten ÖNCE okunur) için `<project.dir>/dp0/<ad>` silinir (`fsutil.rmtree`, hata yutulur; motor `init_cell` kancasının yazdığı belgeler artık kalmasın diye).
3. `project.emit("project_loaded", path=str(project.path or ""), undo=True, remote=True)` — GUI şemayı baştan kurar (denetleyicinin geri al yolu ile aynı olay).

`dry_run=True`: işlemler `project._quiet` sayacı artırılmış halde (olay yayılmadan) yürütülür, `preview` alınır, 1–2. adımlar uygulanır, olay YAYILMAZ; GUI hiçbir şey görmez. Gerçek koşuda olaylar olağan akar (şema kurulumu zaten ertelemeli).

Bilinen sınır: geri sarma model + günlük + yeni dizinleri kapsar; var olan hücre dizinlerindeki dosya değişiklikleri geri alınmaz (bu yüzden `reset_cell` toplu işlemde yasak).

### 3.8 Güncelleme yardımcıları
Güncelleme isteği (`UpdateRequest`), her iki kipte aynı:
```
{"scope":"project"|"system"|"cell"|"design_points",
 "target": ref            # system / cell için zorunlu
 "design_points":[ad]     # design_points için; boş/None = tümü
 "include_dx": bool}      # yalnız scope=project
```
```python
def normalize_update_request(project, req: dict) -> dict      # doğrular; target'ı sid/cid'e çevirir; "label_tr" ekler
def plan_update(project, req: dict) -> dict
def run_update(project, updater, req: dict, cancel: threading.Event | None = None) -> dict
# {"ok":bool,"cancelled":bool,"scope","label_tr","cells":{uid:durum},
#  "failed":[{"cell","state","message"}],"design_points":{ad:bool}|None,"elapsed_s":float}
```
`run_update` eşzamanlı ve Qt'sizdir; `Updater.update_project/update_system/update_cell/update_design_points` çağırır. Dosya kipinde işçi süreç, canlı kipte `controller.run_background(label, lambda c: bool(remote_ops.run_update(project, updater, req, c)["ok"]))` kullanır (tek kod yolu).

## 4. `remote_channel` — köprü protokolü (A yazar)

### 4.1 Durum klasörü
```python
def state_dir(override: str | os.PathLike | None = None) -> Path
```
Öncelik: `override` > `WB_MCP_STATE_DIR` > `workbench.core.settings.app_root() / ".wb_mcp"`. Sunucu aynı işlevi kullanır (`--state-dir`/`WB_MCP_STATE_DIR` yoksa `<repo>/.wb_mcp`); GUI ile sunucu aynı depodan çalıştığında kendiliğinden anlaşır.
```
.wb_mcp/
  gui/oturumlar/<pid>.json
  gui/kanal/<pid>/istek/<id>.json      istemci yazar (tmp + os.replace)
  gui/kanal/<pid>/islenen/<id>.json    köprü sahiplenir (os.replace ile taşır)
  gui/kanal/<pid>/yanit/<id>.json      köprü yazar; istemci okuyup siler
  gui/kanal/<pid>/shots/               ekran görüntüleri
  jobs/<iş kimliği>/                   dosya kipi güncelleme işleri (C)
  server.log
```

### 4.2 Oturum kaydı `gui/oturumlar/<pid>.json`
```
{"api":1,"pid":int,"ctime":float|None,"kanal":"<mutlak yol>","project_path":str|None,"project_name":str,
 "dirty":bool,"busy":bool,"busy_label":str,"title":str,"app_root":str,"fake_engines":bool,
 "started_ts":float,"heartbeat_ts":float}
```
Köprü yazar: başlangıçta, her 2 sn'de (kalp atışı), `projectReplaced`, kaydetme, `busyChanged` anında. Çıkışta siler.
```python
def pid_alive(pid: int) -> bool                 # Windows: ctypes OpenProcess/GetExitCodeProcess; POSIX: os.kill(pid, 0)
def list_sessions(sd: Path | None = None) -> list[dict]    # yalnız süreci yaşayanlar; ek alanlar "alive":True,"stale":bool
def find_session(sd, pid: int | None = None, project_path: str | None = None) -> dict | None
def same_path(a, b) -> bool                     # normcase(realpath) karşılaştırması
```
`stale`: `heartbeat_ts` 15 sn'den eski (GUI yaşıyor ama olay döngüsü yanıt vermiyor). Süreci ölmüş oturum dosyaları `list_sessions` tarafından sessizce silinir.

### 4.3 İstek / yanıt
```
İstek:  {"api":1,"id":"<32 hex>","action":str,"args":{...},"created_ts":float,"deadline_ts":float,
         "client":{"pid":int,"name":str}}
Yanıt:  {"api":1,"id":str,"ok":bool,"result":{...}|None,"error":{"code","message_tr","details"}|None,
         "elapsed_ms":int,"project_path":str|None,"busy":bool}
```
Bütün JSON dosyaları UTF-8, `ensure_ascii=False`; yazma tmp + `os.replace`; okuma/taşımada `PermissionError` için `fsutil.retry_on_lock` (Windows virüs tarayıcı kilitleri).

İstemci ucu:
```python
def request(session: dict, action: str, args: dict | None = None, *, timeout: float = 15.0,
            grace: float = 10.0, client_name: str = "workbench_mcp") -> dict
```
Davranış: isteği yazar (`deadline_ts = now + timeout`), `yanit/<id>.json`'u 50 ms aralıkla yoklar. Yanıt `ok` ise `result`'ı döndürür; değilse `RemoteOpError.from_dict(error)` fırlatır. Zaman aşımında `istek/<id>.json`'u silmeyi dener:
- silebildiyse (köprü hiç almamış): `RemoteOpError(code="gui_timeout", details={"claimed": False})` — işlem KESİNLİKLE uygulanmadı;
- silemediyse (köprü sahiplenmiş): `grace` kadar daha bekler; yine yanıt yoksa `gui_timeout`, `details={"claimed": True}`, ileti "işlem uygulanmış olabilir; describe_project ile doğrulayın".
Oturum süreci beklerken ölürse `no_session`.

Sunucu ucu (köprünün Qt'siz çekirdeği; C testlerinde sahte köprü olarak da kullanılır):
```python
class ChannelServer:
    def __init__(self, sd: Path | None = None, pid: int | None = None): ...
    def register(self, info: dict) -> None          # oturum dosyasını yazar (pid, ctime, kanal, started_ts eklenir)
    def heartbeat(self, **changes) -> None          # alanları günceller + heartbeat_ts; 10 dk'dan eski yanıt dosyalarını siler
    def poll_once(self, handler: Callable[[str, dict], dict], max_requests: int = 5) -> int
    def close(self) -> None                         # oturum dosyasını ve kanal klasörünü siler
    def cleanup_stale(self) -> int                  # ölü süreçlerin oturum/kanal kalıntıları
```
`poll_once`: `istek/` içindeki dosyaları `created_ts` (yoksa mtime) sırasıyla ele alır; her birini `islenen/`'e `os.replace` ile taşıyarak SAHİPLENİR (taşıma başarısızsa atlar); `deadline_ts` geçmişse `expired` hatası yazar ve `handler`'ı ÇAĞIRMAZ; `api` uyuşmuyorsa `invalid`; aksi halde `handler(action, args)` çağırır: dönen sözlük `result` olur, `RemoteOpError` `error` olur, başka istisna `internal` olur. Yanıtı yazar, `islenen/` dosyasını siler, işlenen istek sayısını döndürür.

### 4.4 Zamanlama ve eşzamanlılık
- Köprü yoklama aralığı 100 ms; tik başına en çok 5 istek; istekler SIRAYLA GUI iş parçacığında yürür.
- İstemci varsayılan zaman aşımı 15 sn (`WB_MCP_GUI_TIMEOUT`); `open_project`, `screenshot`, `save` için 30 sn.
- Birden çok MCP sunucusu (Claude + Codex aynı anda) aynı GUI'ye yazabilir: istek başına dosya + atomik sahiplenme çakışmayı önler; sıra `created_ts`'dir.
- `deadline_ts` sayesinde süresi dolmuş istek geç de olsa uygulanmaz; yeniden deneme çifte işlem üretmez.

## 5. GUI köprüsü `workbench/ui/mcp_bridge.py` (B)

```python
class McpBridge(QObject):
    def __init__(self, window, state_dir: str | os.PathLike | None = None, poll_ms: int = 100, parent=None)
    def start(self) -> None
    def stop(self) -> None
    def handle(self, action: str, args: dict) -> dict      # GUI iş parçacığında; testler doğrudan çağırabilir
    server: remote_channel.ChannelServer
def install(window) -> McpBridge | None                    # window._mcp_bridge'e saklar; hata olursa None
```
- `start`: `server.cleanup_stale()`, `server.register(...)`, yoklama `QTimer`'ı (100 ms → `server.poll_once(self.handle)`), kalp atışı `QTimer`'ı (2 sn), sinyaller: `controller.projectReplaced`, `busyChanged`, `updateFinished`, `logMessage` (son 500 satırlık halka arabellek), `QApplication.aboutToQuit` → `stop`.
- `handle` sırası:
  1. Köprü eylemi mi (§5.1) → kendi işleyicisi.
  2. `remote_ops.ACTIONS`'ta mı; değilse `invalid`.
  3. Salt okunur → doğrudan `remote_ops.execute(controller.project, action, args, ctx)`.
  4. Değiştirici: `controller.busy` → `busy` (ayrıntıda `busy_label`); `QApplication.activeModalWidget()` ya da `activePopupWidget()` doluysa → `gui_modal` ("MiHAD'de açık bir iletişim kutusu var"); aksi halde `controller._op(etiket, fn)` içinde yürütülür. `fn` sonucu ve istisnayı kapanış değişkenine yazar ve istisnayı yeniden fırlatır: `_op` hatayı Mesajlar paneline yazar ve geri al kaydı EKLEMEZ; başarıda tek geri al adımı ekler ve `dirty=True` yapar. Köprü yakalanan `RemoteOpError`'ı yanıta taşır. (`_op`, `ui/parameters_view.py` ve `ui/dx_views.py` tarafından da dışarıdan kullanılıyor; emsal var.)
  5. `apply_operations` da tek `_op` içindedir → toplu işlem tek Ctrl+Z ile geri alınır. `dry_run` ise `_op` kullanılmaz (geri al kaydı oluşmaz).
  6. `remote_ops` dosya eylemlerinden `save` köprüde EZİLİR (§5.1); `archive`, `export_journal`, `requirements_report` doğrudan `execute` ile.
- `ctx = OpContext(engines=controller.engines, settings=controller.settings)`.
- Her başarılı değiştirici işlemden sonra Mesajlar paneline `info` satırı: `MCP: <eylem> — <kısa özet>` ve durum çubuğu iletisi (kullanıcı ajanın ne yaptığını görür).

### 5.1 Köprüye özgü eylemler
| Eylem | Argümanlar | Davranış / `result` |
|---|---|---|
| `status` | `log_lines` (0–200) | `{"pid","project_path","project_name","dirty","busy","busy_label","can_undo","can_redo","modal":bool,"open_edits":[uid],"last_update":{...}\|None,"log":[satır],"counts":{...},"state_summary":{...}}` |
| `open_project` | `path*`, `discard_changes` (False) | `dirty` ve sistem varsa ve `discard_changes` değilse `conflict`; `busy`/modal reddi; `window.open_project(path)` ÇAĞRILMAZ (hata iletişim yolu var), `controller.open_project(path)` + `window._add_recent(path)` + `view.zoom_fit`; `.wbpz` ise `controller.restore_archive(path, <arşiv adı klasörü>)` |
| `new_project` | `discard_changes` | aynı koruma; `controller.new_project()` |
| `save` | `path` | yol yoksa ve proje adsızsa `invalid`; `controller.save(path)`, `window._add_recent`, `window._update_title()` |
| `undo` / `redo` | — | `controller.undo()/redo()`; yapılamıyorsa `rule`; `{"done":True,"can_undo","can_redo"}` |
| `fit_view` | — | `window.tabs.setCurrentIndex(0)`, `window.view.zoom_fit()` |
| `screenshot` | `path`, `target` (`window` varsayılan, `schematic`) | `QWidget.grab()` → PNG; `path` yoksa `<kanal>/shots/<zaman>.png`; `{"path","width","height"}` |
| `update` | `UpdateRequest` (§3.8) | `busy` ise `busy`; `normalize_update_request`; `controller.run_background(label, ...)`; `{"update_no":int,"label_tr":str,"started":True}` |
| `stop_update` | `force` (False) | `controller.stop()` (ilk çağrı nazik, meşgulken ikincisi zorla) ya da `force=true` → `controller.stop(force=True)`; `{"stopping":bool,"force":bool}` |
| `open_cell_tool` | `cell*`, `mode` (`auto`) | Meşguliyet denetimi YOK. `watch`: hücrede etkin ayrık iş yoksa `not_found`, varsa `controller.watch_cell`; `edit`: iş sürüyorsa `conflict`, yoksa `edit_cell`; `auto`: iş varsa izle, yoksa Düzenle. `{"cell","mode","opened","waiting_ready","pending_update","job"?}`; açılamazsa `rule` |
| `log_message` | `text*`, `level` (`info`) | Mesajlar paneline satır |

`last_update`: `{"update_no","label_tr","request","running":bool,"ok":bool|None,"cancelled":bool,"started_ts","ended_ts","result": run_update çıktısı|None}`; `updateFinished` sinyalinde doldurulur.

Not: `main()` açılıştan 800 ms sonra `sync_components` başlatır (`MTAGWB_NO_SYNC=1` değilse); bu sürede `controller.busy` True'dur ve değiştirici istekler `busy` alır. `status.busy_label` nedenini söyler; sunucu `wait_idle_sec` ile bekleyebilir (§6.4).

### 5.2 Ortam değişkenleri
`MTAGWB_MCP_BRIDGE=0` köprüyü kapatır (varsayılan açık). `WB_MCP_STATE_DIR` durum klasörünü değiştirir. Testlerde köprü `main()` üzerinden değil, açıkça `McpBridge(win, state_dir=tmp_path)` ile kurulur.

## 6. MCP sunucusu (C)

### 6.1 Yapılandırma
Komut: `<repo>\.venv\Scripts\python.exe -I <repo>\mcp_servers\workbench\run_workbench_mcp.py --repo <repo>`

| Ayar | CLI | Ortam | Varsayılan |
|---|---|---|---|
| Depo kökü | `--repo` | `WB_MCP_REPO` | `workbench/` ve `run_workbench.py` içeren üst klasör |
| Durum klasörü | `--state-dir` | `WB_MCP_STATE_DIR` | `<repo>/.wb_mcp` |
| Çalışma klasörü (göreli yolların tabanı) | `--work-dir` | `WB_MCP_WORK_DIR` | `<repo>/calisma_mcp/workbench` |
| Ek kökler | `--allow-root YOL[:rw\|:ro]` | `WB_MCP_ROOTS` (`os.pathsep` ayrımlı; `YOL*` = yazılabilir) | yok |
| Eşzamanlı güncelleme işi | | `WB_MCP_MAX_JOBS` | 1 |
| Bekleme üst sınırı (sn) | | `WB_MCP_MAX_WAIT` | 50 |
| GUI istek zaman aşımı (sn) | | `WB_MCP_GUI_TIMEOUT` | 15 |
| İş saklama (gün) | | `WB_MCP_KEEP_DAYS` | 30 |

`-I` kipinde `PYTHON*` değişkenleri yok sayılır; `MTAGWB_FAKE_ENGINES`, `MTAGWB_SETTINGS`, `MTAGWB_APP_ROOT`, `MTAGWB_ENGINE_FACTORY` çekirdek tarafından okunmaya devam eder ve işçi sürece aktarılır. `wbcore.py` depo kökünü `sys.path`'e ekler ve `MTAGWB_APP_ROOT` tanımsızsa depo köküne ayarlar.

### 6.2 Güvenlik modeli
- Araçlar yalnız `remote_ops.ACTIONS` beyaz listesindeki eylemleri ve köprü eylemlerini çağırır. Kabuk komutu, Python betiği ve günlük ÇALIŞTIRMA aracı yoktur (`export_journal` yalnız yazar).
- Yol sanal alanı (polymesher `Sandbox` kuralları: NUL, aygıt adları, `\\?\`, ADS, UNC, `realpath` + `normcase` + `commonpath`). Kökler: depo (yazılabilir, aşağıdaki yasaklar dışında), çalışma klasörü (yazılabilir), ek kökler.
- Yazmaya her zaman kapalı: `<repo>/bilesenler`, `workbench`, `mcp_servers`, `.venv`, `.git`, `docs`, `tests`, `kurulum`, `scripts` ve durum klasörü (sunucunun kendi yazdıkları hariç).
- Sanal alandan geçen yollar: `project`, `create_project.path`, `save_project.path`, `archive_project.path`, `export_journal.path`, `screenshot.path`, `requirements report out_dir`, `open_workbench.project`.
- Canlı kip istisnası: kullanıcının GUI'de açtığı proje köklerin dışında olabilir; şema işlemlerine izin verilir (kullanıcı kendisi açmıştır), ama yol alan argümanlar yine sanal alandan geçer.
- `set_cell_settings` içindeki dosya yolu DEĞERLERİ denetlenmez (motor girdi yoludur; yalnız okunur). README'de belirtilir.
- Kanal klasörü yerel kullanıcıya açıktır; köprü yalnız beyaz liste eylemleri yürütür. Aynı kullanıcı güven sınırı kabul edilir.
- stdout koruması: araç gövdeleri `_quiet()` içinde (stdout → stderr); dosya kipinde motorların `update`'i sunucu sürecinde hiç çağrılmaz (işçi süreçte, çıktısı `log.txt`'ye). Tek motor kancası `init_cell`'dir; stdio testinde `swirler_designer` ekleme ile sınanır.
- Yanıt boyutu: `clip()` (55 000 karakter üst sınırı, `truncated: true`).

### 6.3 Hedef çözümleme (`target.py`)
Her proje aracı `project: Optional[str]` ve `session: Optional[int]` (GUI pid) alır.
```python
def resolve_target(cfg, sandbox, project, session, *, need_write: bool, must_exist: bool = True) -> Target
# Target(mode="live"|"file", session: dict|None, path: Path|None)
```
1. `session` verildi → o canlı oturum; yaşamıyorsa `no_session`. `project` de verilmiş ve oturumun projesiyle `same_path` değilse `conflict`.
2. `project` verildi → sanal alandan çözülür; bir canlı oturumun `project_path`'iyle eşleşiyorsa canlı kip (iki oturum eşleşirse `ambiguous`); eşleşmiyorsa dosya kipi.
3. İkisi de yok → tam bir canlı oturum varsa o; hiç yoksa `invalid` ("project verin ya da open_workbench ile MiHAD'i açın"); birden çoksa `ambiguous` + oturum listesi.
Canlı oturum `stale` ise yine canlı kip seçilir (istek `gui_timeout` alabilir); o projeye dosya kipinde yazmak HER DURUMDA reddedilir.

### 6.4 Dosya kipi (`filemode.py`)
- Okuma: kilitsiz `Project.load` (kayıt atomik `os.replace` ile yazıldığı için tutarlı). Çalışan iş varsa yanıtta `job_running: <iş kimliği>` (diskteki durum güncelleme öncesidir).
- Yazma: `acquire_lock(path)` → canlı oturum denetimi yinelenir → `Project.load` → `project.engines = <motor kaydı>`, `project.settings = WorkbenchSettings.load()` (GUI ile aynı `accepts()`/`init_cell` davranışı) → `remote_ops.execute`/`apply_operations` → `project.save()` → kilit bırakılır. Hata olursa kaydedilmez.
- Kilit dosyası `<proje>.wbpj.mcp.lock` (`O_CREAT|O_EXCL`): `{"pid","ctime","purpose":"write"|"job","job_id":str|None,"ts"}`. Bayatlık: `purpose="write"` → sahibi süreç ölü ya da 120 sn'den eski; `purpose="job"` → işin `exit.json`'u var ya da işçi süreci ölü. Bayat kilit devralınır. Edinme 10 sn denenir; olmazsa `locked` (ayrıntıda sahibi ve iş kimliği).
- Sunucu süreci projeyi bellekte TUTMAZ (her çağrı yükler); birden çok istemci güvenle çalışır.
- Canlı kipte meşgul bekleme: değiştirici araçlar `busy` alırsa hata döner; `open_workbench(wait_idle=True)` ve `update` öncesi için `livemode.wait_idle(session, sec)` yardımcı.

### 6.5 Güncelleme işleri (`jobs.py`, `worker.py`)
Taslaktaki `run_workbench.py -B -R betik.py` yerine sunucunun kendi işçisi (gerekçe: işbirlikçi iptal, ilerleme, kalp atışı, kilit yönetimi; üretilmiş betik gerekmez).
```
.wb_mcp/jobs/<YYYYMMDD-HHMMSS-xxxx>/
  job.json        {"job_id","project_path","request":UpdateRequest,"created_ts","server_pid","fake_engines":bool}
  launch.json     {"worker_pid","worker_ctime","survives_client_exit","launched_ts"}
  durum.json      {"state":"running","heartbeat_ts","started_ts","current_cell","cells":{uid:durum},"done":n,"total":n}
  log.txt         Updater günlüğü ("[düzey] metin") + motor çıktıları
  cancel.request  iptal bayrağı
  sonuc.json      run_update çıktısı + describe_project(brief)
  exit.json       {"state":"done"|"error"|"cancelled","reason","ended_ts","elapsed_s"}
  worker.err      işçinin kendi stderr'i
```
- Başlatma: genel sınır `WB_MCP_MAX_JOBS`; proje kilidi `purpose="job"` ile alınır; `spawn_detached([sys.executable, "-I", RUN_SCRIPT, "--job", <klasör>, "--repo", <repo>])`.
- İşçi: `Project.load`; `make_engine_registry()`; `Updater(project, engines, log=→log.txt, settings=WorkbenchSettings.load())`; proje dinleyicisi `cell_state` olaylarında `durum.json`'u (en çok 0,5 sn'de bir) yazar; `run_update` ayrı iş parçacığında; ana döngü 1 sn'de bir kalp atışı yazar ve `cancel.request` görürse `cancel.set()`; bitince `project.save()`, `sonuc.json`, `exit.json`; `finally` içinde kilidi bırakır.
- Durum: `exit.json` varsa ondan; yoksa işçi ölü ya da kalp atışı 30 sn'den eskiyse `lost`; aksi halde `running`.
- İptal: `cancel.request` yazılır; motorlar `ctx.cancel` ile kendi çocuk süreçlerini sonlandırır. `force=True` ve 30 sn sonra hâlâ çalışıyorsa `kill_tree(worker_pid)` + `exit.json` (`cancelled`, "zorla sonlandırıldı") + kilit temizliği.
- Güncelleme kimliği (`update_id`): dosya kipinde iş kimliği; canlı kipte `"live:<pid>:<update_no>"`. `get_update_status` ve `cancel_update` öneke göre yönlendirir.

### 6.6 Araç listesi (35)
Ortak argümanlar: `project`, `session` (§6.3). RO = `readOnlyHint`. Değiştirici araçların ortak dönüşü:
```
{"ok":True,"mode":"live"|"file","project_path":str|None,"session":pid|None,"saved":bool,
 "result":{...remote_ops result...},"relettered":{...},"warnings_tr":[...],
 "schematic":[{"letter","title","cells":"A1:geometry:update, ..."}],      # kısa özet
 "hint_tr":str}
```

| # | Araç | RO | Argümanlar | Özet / eşleme |
|---|---|---|---|---|
| 1 | `server_info` | evet | — | Sürüm, depo, kökler, sınırlar, canlı oturumlar, çalışan işler, motor kipi (sahte/gerçek), uyarılar |
| 2 | `list_templates` | evet | — | `list_templates()` + `connection_rules()` |
| 3 | `list_sessions` | evet | — | Canlı MiHAD pencereleri (pid, proje, dirty, busy, stale) |
| 4 | `list_projects` | evet | `directory`, `limit` | Köklerde `.wbpj` arama (ad, yol, mtime, canlıda açık mı, çalışan iş) |
| 5 | `describe_project` | evet | `detail` (`brief`,`normal`,`full`) | `describe` |
| 6 | `get_cell` | evet | `cell`, `include` | `describe_cell` |
| 7 | `connection_options` | evet | `cell`, `template_id`, `include_blocked` | `connection_options` |
| 8 | `validate_project` | evet | `deep` | `validate` |
| 9 | `get_update_status` | evet | `update_id` (yoksa hedefin son güncellemesi), `wait_sec` (≤ `WB_MCP_MAX_WAIT`), `log_lines` | Durum, ilerleme, hücre durumları, günlük kuyruğu, `finished` |
| 10 | `get_journal` | evet | `tail` | `journal` |
| 11 | `read_doc` | evet | `name` | `docs/` beyaz listesi: KULLANIM, BAGLANTI_YONTEMLERI, ISTERLER, DX_IZLEME, SWIRLER_ENTEGRASYON, SPEC, README_MCP |
| 12 | `plan_update` | evet | `scope`, `target`, `design_points`, `include_dx` | `plan_update` (hangi hücreler koşacak) |
| 13 | `list_design_data` | evet | `what` (`parameters`,`design_points`,`requirements`,`available_parameters`), `cell` | İlgili `list_*` eylemi |
| 14 | `open_workbench` | hayır | `project`, `wait_sec` (30), `wait_idle` (True) | GUI'yi ayrık süreçte başlatır (Windows'ta `pythonw.exe` varsa o), oturumu bekler; proje zaten canlıysa o oturumu döndürür |
| 15 | `create_project` | hayır | `path`, `overwrite` (False), `open_in_gui` (False) | Boş proje kaydeder; `overwrite` yoksa var olan dosyada `conflict` |
| 16 | `add_system` | hayır | `template_id`, `title`, `pos`, `share_from`, `transfer_from`, `feed_to` | `add_system` |
| 17 | `connect_cells` | hayır | `src` (hücre ya da `PARAMS`), `dst`, `kind` (`auto`,`transfer`,`share`,`dx`) | `connect` |
| 18 | `disconnect` | hayır (yıkıcı) | `link` ya da `src`+`dst`+`kind` | `disconnect` |
| 19 | `delete_system` | hayır (yıkıcı) | `system` | `delete_system` |
| 20 | `modify_system` | hayır (idempotent) | `system`, `title`, `pos` | `modify_system` |
| 21 | `duplicate_system` | hayır | `system`, `title`, `pos` | `duplicate_system` |
| 22 | `replace_cell_source` | hayır (yıkıcı) | `cell`, `template_id`, `settings` | `replace_cell_source` |
| 23 | `set_cell_settings` | hayır (idempotent) | `cell`, `settings`, `replace` | `set_cell_settings` |
| 24 | `reset_cell` | hayır (yıkıcı) | `cell` | `reset_cell` |
| 25 | `parameters` | hayır | `op` (`expose`,`unexpose`,`set`,`add_derived`,`set_expression`,`rename`), `cell`, `key`, `parameter`, `name`, `value`, `unit`, `direction`, `expression` | İlgili parametre eylemi |
| 26 | `design_points` | hayır | `op` (`add`,`remove`,`duplicate`,`set_value`,`set_retain`,`set_current`), `name`, `values`, `parameter`, `value`, `retain` | İlgili DP eylemi |
| 27 | `requirements` | hayır | `op` (`set`,`add`,`remove`,`replace_all`,`report`), `cell`, `id`, `fields`, `records`, `out_dir` | İlgili ister eylemi |
| 28 | `apply_operations` | hayır | `operations`, `atomic` (True), `dry_run` (False) | `apply_operations`; canlıda tek geri al adımı |
| 29 | `auto_layout` | hayır (idempotent) | `systems` | `auto_layout` |
| 30 | `update` | hayır | `scope` (`project`,`system`,`cell`,`design_points`), `target`, `design_points`, `include_dx`, `wait_sec` (0) | Canlı: köprü `update`; dosya: iş başlatır. `{"update_id","mode","label_tr","finished":bool,...}` |
| 31 | `cancel_update` | hayır | `update_id`, `force` | Canlı: `stop_update`; dosya: `cancel.request` |
| 32 | `save_project` | hayır | `path`, `archive_path`, `journal_path` | Canlı: köprü `save`; dosya: zaten kayıtlı (`path` verilirse farklı kaydet). İsteğe bağlı `.wbpz` arşivi ve günlük dışa aktarma |
| 33 | `gui_command` | hayır | `command` (`status`,`undo`,`redo`,`fit_view`,`screenshot`,`open_project`,`new_project`,`log_message`,`open_cell_tool`), `path`, `target`, `text`, `discard_changes`, `cell`, `mode` | Yalnız canlı kip; oturum yoksa `no_session` |
| 34 | `tail_cell_log` | evet | `cell`, `lines` (80, ≤400), `source` (`tool`,`engine`) | Hücrenin ayrık işinin log kuyruğu (CANLI_IZLEME §7) |
| 35 | `watch_cell` | hayır | `cell` | Süren ayrık işi bileşen arayüzünde izleme kipinde açar (canlı: köprü `open_cell_tool(mode=watch)`; dosya: `engine.watch`) |

Notlar: taslaktaki `archive_project` ve `export_journal`, `save_project`'e katıldı (araç sayısı sınırlı kalsın); `get_update_status` uzun bekleme için `wait_sec` döngüsüyle kullanılır (`INSTRUCTIONS_TR` bunu anlatır). Eşzamanlı olmayan araçlar SDK tarafından iş parçacığında çalışır.

### 6.7 Kaynaklar ve istemler
Kaynaklar: `workbench://templates`, `workbench://connection-rules`, `workbench://actions` (`action_schema()`; `apply_operations` için başvuru), `workbench://sessions`, `workbench://docs/{ad}`.
İstemler (Türkçe): `build_cfd_workflow(geometri_dosyasi, cozucu)` — geometri → ağ → OSCAR akışını `apply_operations` ile kurma adımları; `diagnose_project(project)` — `validate_project(deep)` + `get_cell` + günlük; `parametric_study(parametreler)` — parametre açma, DP ekleme, `update(scope="design_points")`; `connect_systems(kaynak, hedef)` — `connection_options` ile doğru bağ türünü seçme.
`INSTRUCTIONS_TR` ana kuralları: önce `describe_project`; harfler silmede kayar, kalıcı kimlik `sid`/`cid`; çok adımlı kurulumda `apply_operations` + takma ad; canlı kipte kaydetme ayrıdır; güncelleme uzun iştir (`update` → `get_update_status(wait_sec)` döngüsü).

### 6.8 İstemci kaydı ve kurulum
- `istemci_kaydet.py`: polymesher sürümünden uyarlanır, `SERVER_NAME = "workbench"`. DİKKAT: polymesher sürümünde sunucu adı gömülü yerler var — `_CODEX_HDR` düzenli ifadesi (`"?polymesher"?`), `_without_polymesher`, ileti metinleri, `PM_MCP_CLAUDE_DESKTOP_CONFIG`. Hepsi `SERVER_NAME`'den türetilmeli (`re.escape(SERVER_NAME)`, `WB_MCP_CLAUDE_DESKTOP_CONFIG`). Aynı `.mcp.json`, `.codex/config.toml`, `opencode.json` dosyalarında `polymesher` girdisi KORUNMALI (test edilir).
- Girdiler: Claude `{"type":"stdio","command":PY,"args":["-I",SCRIPT,"--repo",REPO],"env":{},"timeout":600000}`; Codex `startup_timeout_sec=30`, `tool_timeout_sec=300`, `default_tools_approval_mode="writes"`, `env_vars = ["WB_MCP_STATE_DIR","WB_MCP_WORK_DIR","WB_MCP_ROOTS","WB_MCP_MAX_JOBS","WB_MCP_MAX_WAIT","WB_MCP_GUI_TIMEOUT","MTAGWB_FAKE_ENGINES","MTAGWB_SETTINGS","MTAGWB_APP_ROOT","MTAGWB_ENGINE_FACTORY","APPDATA"]` (Codex ortamı beyaz listeyle aktarır; `APPDATA` ayar dosyası için gerekir); opencode v1/v2 biçimleri polymesher ile aynı.
- `kur_windows.bat [claude] [claude-desktop] [codex] [codex-global] [opencode] [hepsi]`: pip (`wheels\` varsa çevrimdışı) → `--selftest` → kayıt; çıkış kodları polymesher ile aynı (0–5). `hepsi` = claude + codex + opencode.
- `--selftest`: Python ≥ 3.11, depo kökü, `workbench.core` ve `remote_ops`/`remote_channel` içe aktarılabilir, `remote_ops.API_VERSION` uyumu, Qt modülü YÜKLENMEDİ, `mcp` sürümü (≥ 2.3, < 3), durum/çalışma klasörü yazılabilir, motor kaydı kurulabiliyor, canlı oturum sayısı.

## 7. Hata, kilit ve eşzamanlılık kuralları (özet)
1. `RemoteOpError` (çekirdek/köprü) ve `WbMcpError` (sunucu) → `ToolError(message_tr)`; ileti sonuna `[kod]` eklenir. Beklenmeyen hata → genel Türkçe ileti + traceback `server.log`'a.
2. Canlı kipte değiştirici istek: güncelleme sürüyorsa `busy`, modal pencere açıksa `gui_modal`; salt okunur istekler her zaman yanıtlanır.
3. Dosya kipinde yazma: proje canlı GUI'de açıksa (sunucu zaten canlı kipe yönlendirir; yarış durumunda kilit sonrası ikinci denetim) reddedilir; iş çalışıyorsa `locked`.
4. Bir proje için aynı anda tek yazar: kilit dosyası. Okuma kilitsizdir.
5. Canlı kipte sıra: istekler `created_ts` sırasıyla, GUI iş parçacığında, tek tek.
6. Zaman aşımı: `claimed=False` ise güvenle yeniden denenir; `claimed=True` ise önce `describe_project` ile doğrulanır.
7. Harf kayması: her değiştirici yanıt `relettered` taşır; kalıcı kimlikler `sid`/`cid` her betimlemede vardır.
8. Canlı kipte değişiklik diske yazılmaz (`saved: false`); dosya kipinde her çağrı kaydeder (`saved: true`).

## 8. Test planı ve kabul ölçütleri
Ortak: `cd /home/claude/wb && QT_QPA_PLATFORM=offscreen MTAGWB_NO_SYNC=1 /home/claude/venv/bin/python -m pytest -q tests` önceki sonuçla aynı geçmeli (mevcut testler değişmez). C testleri ayrı koşulur: `... -m pytest -q mcp_servers/workbench/tests` (polymesher testleriyle aynı oturumda koşulmaz; `pytest.ini` `testpaths` değişmez).

### A — `tests/test_remote_ops.py`, `tests/test_remote_channel.py` (Qt'siz; `core_support` donanımları, `FakeRegistry`)
- Başvuru çözümleme: uid, küçük harf, cid, `"A:mesh"`, `"A#2"`, `"$takma"`, paylaşılan hücre; bulunamayan → `not_found`; belirsiz → `conflict`.
- Her `ACTIONS` eylemi için en az bir başarı ve bir hata testi; hata kodları §3.1 ile uyumlu; bilinmeyen argüman → `invalid`.
- `connect kind=auto`: Geometri→Geometri paylaşım, Sonuçlar→Sonuçlar aktarım, `PARAMS`→DOE dx (denetleyicinin `_kind_order` davranışıyla aynı).
- `add_system`: bağımsız, `share_from`, `transfer_from`, `feed_to` (swirler_designer → Geometri; requirements → swirler); `pos` verilmeyince çakışmayan konum.
- `delete_system` sonrası `relettered` doğru; takma adla kurulan sonraki başvurular etkilenmez.
- `apply_operations`: 6 adımlı akış (fluid_flow + external_data Değiştir + results karşılaştırma + parametre) tek çağrıda; 4. adımı hatalı toplu işlemde proje `to_dict` olarak başlangıçla AYNI, günlük satır sayısı aynı, yeni hücre dizini kalmamış; `dry_run` sonrası durum aynı ve hiç olay yayılmamış; `atomic=False` kısmi sonuç; `reset_cell` toplu işlemde `unsupported`.
- `describe_project` üç ayrıntı düzeyi JSON'a serileşir; `validate` her kod için bir örnek; `deep=True` sahte motor uyarısını taşır.
- `auto_layout` konumları `SchematicScene.auto_layout` ile eşit (bu tek karşılaştırma `tests/test_ui_mcp_bridge.py`'de, B ile ortak).
- `run_update`: sahte motorlarla proje/sistem/hücre/DP kapsamları; iptal olayı → `cancelled`.
- Kanal: `ChannelServer` + `request` iş parçacığıyla gidiş-dönüş; hata taşınması (`RemoteOpError` kodu korunur); süresi dolmuş istek `handler`'ı çağırmaz; zaman aşımında `claimed` False/True ayrımı; iki eşzamanlı istemci, 50 istek, kayıp/çift yok; ölü pid oturumu temizlenir; Türkçe karakterli yol.
- Kabul: iki modül `PySide6` içe aktarmaz (`sys.modules` denetimi); `remote_channel` yalnız standart kütüphane + `core.fsutil`/`core.settings`.

### B — `tests/test_ui_mcp_bridge.py` (offscreen, `MainWindow(engines=default_registry(fake=True))`, `McpBridge(win, state_dir=tmp_path)`)
- `handle("add_system", ...)` sonrası `win.scene.system_items` güncel, `controller.can_undo()` True; `handle("undo")` sistemi kaldırır; `redo` geri getirir.
- `apply_operations` (4 adım) tek geri al adımı; hatalı toplu işlem geri al yığınını değiştirmez ve şema başlangıçla aynı.
- Güncelleme sürerken değiştirici istek `busy`, `describe` çalışır; `update` → `controller.wait()` → `status.last_update.ok` True ve hücreler `uptodate`; `stop_update` iptal eder.
- Modal pencere açıkken (`QDialog.open()` ile) değiştirici istek `gui_modal`.
- `open_project`: kaydedilmemiş değişiklik varken `conflict`, `discard_changes=True` ile açılır; `save` yolu ile kaydeder, oturum dosyasında `project_path` ve `dirty=False`.
- `screenshot`: PNG oluşur, boyut > 0; `fit_view`, `log_message` (Mesajlar panelinde satır).
- Uçtan uca: ayrı iş parçacığında `remote_channel.request(...)`, ana iş parçacığında `QApplication.processEvents()` döngüsü; yanıt 2 sn içinde.
- Oturum dosyası: `start` ile oluşur, kalp atışı ilerler, `stop` ile silinir. `MTAGWB_MCP_BRIDGE=0` iken `main()` kancası köprü kurmaz (kanca işlevi birim testi).
- Kabul: `MainWindow()` tek başına oluşturulduğunda durum klasörüne hiçbir şey yazılmaz (mevcut UI testleri etkilenmez); köprü istisnası uygulamayı düşürmez.

### C — `mcp_servers/workbench/tests/`
- `test_config.py`, `test_sandbox.py`: öncelik sırası, kökler, yasaklı klasörlere yazma reddi, Windows yol sözdizimi denetimleri (Linux'ta `windows=True` ile).
- `test_target.py`: §6.3'ün üç dalı; iki oturum → `ambiguous`; ölü oturum yok sayılır.
- `test_filemode.py`: kilit edinme/bayat devralma/`locked`; yükle-işle-kaydet; hata durumunda dosya değişmez; canlıda açık projeye yazma reddi.
- `test_livemode.py`: Qt'siz sahte köprü (iş parçacığında `ChannelServer.poll_once` + `remote_ops.execute` bellek içi `Project`) ile canlı kip araçları; `gui_timeout`.
- `test_protocol_inproc.py` (`from mcp import Client; async with Client(build_server(cfg))`): 33 araç adı, şemalar, RO öznitelikleri; kaynaklar ve istemler; dosya kipinde tam akış: `create_project` → `apply_operations` (fluid_flow + oscar aktarım) → `connect_cells` → `connection_options` → `parameters` → `design_points` → `validate_project` → `describe_project`; hata yolları (`rule` iletisi Türkçe ve çekirdek gerekçesini içerir); `clip` kırpması.
- `test_jobs.py` + uçtan uca (`MTAGWB_FAKE_ENGINES=1`): `set_cell_settings(A1, {"pcad": ...})` → `update(scope="project")` → `get_update_status(wait_sec)` döngüsü → `finished`, bütün hücreler `uptodate`, `.wbpj` diskte güncel, kilit bırakılmış; iş sürerken yazma `locked`; `cancel_update` → `cancelled`; işçi öldürülünce `lost` ve kilit devralınabilir.
- `test_protocol_stdio.py`: `python -I run_workbench_mcp.py --repo` alt süreci; başlatma < 3 sn; stdout bozulmadan akış (`swirler_designer` ekleme dahil); sahte motorlarla güncelleme işi < 30 sn; isteğe bağlı (işaretli) gerçek GUI testi: `open_workbench` (offscreen, `MTAGWB_NO_SYNC=1`) → canlı `add_system` → `gui_command(screenshot)` → süreç sonlandırma.
- `test_istemci_kaydet.py`: dört istemci biçimi; var olan `polymesher` girdisi korunur; ikinci koşuda dosya değişmez; `.bak` yedeği; JSONC reddi.
- Kabul: sunucu süreci Qt modülü yüklemez; `--selftest` 0 döner; testlerde ortak yardımcı modül `wbmcp_support` adını taşır (`from conftest import` YOK).

## 9. Taslağa göre kararlar, riskler ve eksikler
| # | Konu | Karar |
|---|---|---|
| 1 | Protokol kodunun B ve C'de ayrı ayrı yazılması uyumsuzluk riski | Protokolün iki ucu `core/remote_channel.py`'de (A). B yalnız `QTimer` + işleyici, C yalnız `request` |
| 2 | polymesher'ın tek yuvalı `istek.json`/`yanit.json` kanalı eşzamanlı istemcide istek ezer | İstek başına dosya + atomik sahiplenme + `deadline_ts` |
| 3 | Zaman aşımından sonra GUI'nin isteği geç uygulaması (çifte işlem) | Süresi dolan istek uygulanmaz; istemci `claimed` bilgisini raporlar |
| 4 | "project yoksa en son canlı oturum" yanlış pencereye yazabilir | Tek oturum varsa o; birden çoksa `ambiguous` |
| 5 | Kancanın `MainWindow.__init__`'e konması mevcut UI testlerinde durum klasörü kirletir | Kanca `main()` içinde |
| 6 | `controller.checkpoint()` başarısız işlemde boş geri al adımı bırakır | `controller._op` + istisna yakalama kapanışı (başarısızlıkta kayıt yok, hata Mesajlar'da) |
| 7 | Modal iletişim kutusu açıkken `QTimer` iç içe olay döngüsünde çalışır; şema kullanıcının haberi olmadan değişir | `activeModalWidget`/`activePopupWidget` varken değiştirici istek `gui_modal` |
| 8 | `window.open_project`/`new_project` onay kutusu açar ve kanalı kilitler | Köprü denetleyici düzeyini çağırır; `discard_changes` bayrağı zorunlu |
| 9 | `_load_dict` geri sarması günlüğü ve dosya sistemini kapsamaz | Günlük kırpılır, yeni dizinler silinir; `reset_cell`/`save`/`archive` toplu işlemde yasak |
| 10 | Açılıştaki `sync_components` sırasında GUI `busy` | `status.busy_label`; `open_workbench(wait_idle)` |
| 11 | Dosya kipi güncellemesi için `-B -R` betiği: iptal ancak süreç öldürerek, ilerleme yok | Kendi `--job` işçisi, işbirlikçi iptal, `durum.json` |
| 12 | İş sürerken kullanıcı aynı projeyi GUI'de açabilir (iş bitince dosyayı ezer) | Köprü, proje açıldığında etkin `.mcp.lock` görürse Mesajlar'a uyarı yazar (B, küçük ek); README'de belirtilir. Tam çözüm (GUI tarafı kilit) kapsam dışı |
| 13 | `-I` kipinde depo `sys.path`'te değil, `PYTHON*` yok sayılır | `wbcore.py` yolu ekler; `MTAGWB_*` aktarılır; Codex `env_vars` listesi |
| 14 | `istemci_kaydet.py` kopyasında gömülü "polymesher" kalıntıları başka sunucunun girdisini bozabilir | `SERVER_NAME`'den türetme + "polymesher girdisi korunur" testi |
| 15 | İki MCP test klasöründe `conftest` modül adı çakışması | Yardımcı modül `wbmcp_support.py` |
| 16 | Motor `init_cell` kancası sunucu sürecinde alt süreç çalıştırıp stdout'a yazabilir | `_quiet()` + stdio testinde `swirler_designer`; sorun çıkarsa fd düzeyinde yönlendirme eklenir |
| 17 | Canlı GUI'de açık bileşen düzenlemesi (`controller._edits`) varken sistem silme | GUI'nin kendi davranışıyla aynı bırakıldı; `status.open_edits` raporlar, sunucu `delete_system`/`replace_cell_source` yanıtına uyarı ekler |
| 18 | Yeniden harfleme ajanı yanıltır | `relettered`, kalıcı kimlikler, takma adlar, `INSTRUCTIONS_TR` |
| 19 | MCP'den betik/günlük çalıştırma istenebilir | Bilinçli olarak yok (keyfi kod yürütme); yalnız dışa aktarma |
| 20 | `set_cell_settings` yol değerleri sanal alan dışı dosya gösterebilir | Denetlenmiyor (yalnız okuma, motor girdisi); README'de açık not; gerekirse sonraki sürümde uyarı |

Açık varsayımlar (doğrulanmadı): Windows'ta yerel dosya iletişim kutusu açıkken Qt zamanlayıcılarının çalışıp çalışmadığı (çalışmazsa istek `gui_timeout` alır, zarar yok); `pythonw.exe` ile başlatılan GUI'nin `CREATE_BREAKAWAY_FROM_JOB` altında istemci kapanınca yaşaması (polymesher `spawn_detached` davranışı devralınır, `survives_client_exit` raporlanır).

### Critical Files for Implementation
- /home/claude/wb/workbench/core/project.py
- /home/claude/wb/workbench/ui/controller.py
- /home/claude/wb/workbench/ui/mainwindow.py
- /home/claude/wb/mcp_servers/polymesher/polymesher_mcp/server.py
- /home/claude/wb/mcp_servers/polymesher/istemci_kaydet.py

Başvuru için okunan diğer dosyalar: /home/claude/wb/docs/SPEC.md, /home/claude/wb/docs/SPEC_NOTES.md, /home/claude/wb/workbench/core/registry.py, /home/claude/wb/workbench/core/journal.py, /home/claude/wb/workbench/core/update.py, /home/claude/wb/workbench/core/fsutil.py, /home/claude/wb/workbench/ui/schematic.py (auto_layout, satır 1034), /home/claude/wb/mcp_servers/polymesher/polymesher_mcp/{config.py,sandbox.py,errors.py,guikanal.py,gui_launcher.py,jobs.py,runner.py,procutil.py,__main__.py}, /home/claude/wb/mcp_servers/polymesher/kur_windows.bat, /home/claude/wb/mcp_servers/polymesher/tests/{conftest.py,test_protocol_inproc.py,test_protocol_stdio.py}, /home/claude/wb/pytest.ini.
## A sapmaları
Kamu imzalarında DEĞİŞİKLİK YOK. Aşağıdakiler yalnız ekleme/yorum kararıdır (B ve C için):
1. Argümanlarda değeri `None` olan anahtarlar YOK SAYILIR (eksik sayılır); sunucu `Optional` alanları olduğu gibi geçirebilir. Bilinmeyen anahtar yine `invalid`.
2. Bazı işlevlere yalnız anahtar sözcüklü, `_` önekli isteğe bağlı parametreler eklendi (`describe_cell(..., _settings, _aliases)`, `connection_options(..., _aliases)`, `auto_layout(..., _aliases)`, `normalize_update_request(..., _aliases)`, `plan_update(..., _aliases)`); `execute` takma adları bunlarla geçirir. Dışarıdan çağırmak gerekmez.
3. Ek dönüş alanları: `plan_update` → `"label_tr"`, `"request"` (normalize edilmiş istek); `run_update` → `"error"` (Updater istisnası, yoksa `None`; `run_update` normalize hatası dışında istisna fırlatmaz); `DpInfo` → `"message"`.
4. `apply_operations` `relettered`: her adımın eşlemesinin BİLEŞİMİ (toplu işlemde oluşturulup sonra harfi kayan sistemler de görünür). `aliases` yalnız bu çağrıda tanımlananlar. Başarılı gerçek (dry_run olmayan) koşuda takma adlar çağıranın `ctx.aliases`'ına da yazılır.
5. `auto_layout(systems=[...])`: yerleşim bütün projeye göre hesaplanır, yalnız listelenenler taşınır; yalnız konumu değişenler `move_system` ile taşınır (`moved` = değişen sayısı; `execute` zarfında `changed = moved > 0`).
6. `disconnect`: `src=<hücre>, dst="PARAMS"` (+`kind="param"`) parametre bağını da siler; `kind` enum'u `transfer|share|dx|param`.
7. `RemoteOpError` atomik toplu işlem iletisi "İşlem <i> (<eylem>) başarısız, tüm işlemler geri alındı: <özgün ileti>" biçimindedir; kod özgün koddur, `details` özgün ayrıntıları da içerir.
8. Ek kamu adları: `remote_ops.ERROR_CODES`, `remote_ops.MAX_OPERATIONS` (200); `remote_channel.API` (1), `STALE_SEC`, `RESPONSE_TTL_SEC`, `process_ctime(pid)`, `sessions_dir(sd)`, `channel_dir(sd, pid)`. Oturum kaydında `ctime` `process_ctime` ile doldurulur; `list_sessions` pid yeniden kullanımını `ctime` farkıyla (>2 sn) ölü sayar.
9. `remote_channel` `RemoteOpError`'ı işlev içinde tembel içe aktarır (modül düzeyi içe aktarmalar yalnız stdlib + `fsutil`/`settings`; test edilir).
10. `auto_layout` sonuçları gerçek `SchematicScene.auto_layout` ile karşılaştırıldı (fluid_flow + oscar aktarım + mesh paylaşım + results + parametre + doe + direct_opt): eşit.

## Denetim düzeltmeleri (2026-12-05)
1. `wbcore.core()/engines()` Qt denetimi artık içe aktarma ÖNCESİ/SONRASI farkına bakar (aynı süreçte önceden yüklü Qt, ör. birleşik pytest oturumu, hata sayılmaz).
2. Sanal alan: depo KÖKÜNDEKİ var olan dosyalar (`.wbpj/.wbpz/.png` dışı) ezilemez (`path_readonly`); `save_project.journal_path` yalnız `.py`/`.txt` (uzantısızsa `.py` eklenir).
3. `remote_channel`: Windows `pid_alive`/`process_ctime` için `WinDLL(use_last_error)` + `HANDLE` imzaları; kalp atışı yazımı en çok 3 deneme (GUI iş parçacığı bloklanmaz), başarısız yazımda geçici dosya silinir; yanıt dosya adı istek dosyasının adından türetilir (içerikteki `id` kullanılmaz).
4. `jobs.read_json` `PermissionError`'da yeniden dener (Windows'ta `durum.json` yenilenirken yanlış `lost` durumu ve buna bağlı kilit bırakma önlenir).
5. `plan_update` (project/design_points): kapsam dışı kalan girdisiz hücreler `skipped` içinde "Giriş verisi yok" gerekçesiyle listelenir; `update`/`get_update_status` biten güncellemede girdisiz hücre kaldıysa `hint_tr` verir.
6. `INSTRUCTIONS_TR`: paylaşılan hücre kimliği, kök hücre girdisi, share/transfer anlamı ve DX bağının kendiliğinden kurulması eklendi.

## Canlı izleme ekleri (docs/CANLI_IZLEME_PLAN.md §6–§7, D)
1. Araç sayısı 35: `tail_cell_log` (RO; `TOOL_NAMES`'te `list_design_data`'dan sonra, `RO_TOOLS = TOOL_NAMES[:14]`) ve `watch_cell` (sonda).
2. Köprü `status` yanıtına `open_watchers: [uid]` ve `cell_jobs: [{cell, tool, state, phase, job_dir, log, elapsed_s, stalled, cancel_requested}]` (yalnız etkin işler) eklendi; `get_update_status` (canlı ve dosya) `cell_jobs` döndürür.
3. Dosya kipi işçisi `Updater.on_cell_job` ile `durum.json`'a `cell_jobs: {uid: iş klasörü}` yazar; `cancel.request` `{"ts","force","by"}`; `force=true` görülünce `Updater.force_stop()`. `JobStore.cancel(force=True)`: işçi bitince/öldürülünce `durum.cell_jobs`'taki etkin işler `detjob.cancel(force=True)` + `wait` (+ gerekirse `reap`) — yetim motor süreci kalmaz. Önceden nazik iptal yazılmışsa `force` isteği dosyayı `force:true` ile yeniler.
4. `wbcore.core()` ad alanında `detjob`, `celljobs` (eski çekirdekte `None`); `wbcore.detjob()` yoksa `internal`.
5. `tail_cell_log` canlı kipte hücreyi köprüdeki `describe_cell` ile çözer, işi önce `status.cell_jobs`'ta, yoksa diskteki projede (`Updater.cell_job`) arar; araç logu yoksa olay günlüğüne düşer (`note_tr`).

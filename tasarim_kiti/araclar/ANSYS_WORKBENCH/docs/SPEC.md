# MiHAD Workbench — Mimari Sözleşme (SPEC)

ANSYS Workbench'in proje şeması (Project Schematic) kavramını MTAG'ın kendi araçlarıyla kuran masaüstü uygulaması.
Bu belge ajanlar arası **bağlayıcı sözleşmedir**: paket düzeni, sınıf/işlev imzaları ve bağlantı kuralları burada
sabittir. Değişiklik gerekiyorsa sözleşmeyi bozmayacak şekilde *ekleme* yapın ve `docs/SPEC_NOTES.md`'ye yazın.

Uygulama adı: **MiHAD Workbench** (Milli Hesaplamalı Akışkanlar Dinamiği Yazılımı; önceki adı MTAG Workbench; bileşen adları: ağ üretici polyMesher → **MiHAD Mesher**, çözücü/arayüz OSCAR/FoamStudio → **MiHAD CFD**; OSCAR Private adı değişmedi) (ANSYS adı/logosu arayüzde kullanılmaz; terimler ANSYS'e tanıdık gelecek biçimde).
Dil: arayüz metinleri Türkçe, kod/tanımlayıcılar İngilizce. Python ≥ 3.11, PySide6 ≥ 6.5. Windows 10 hedef; Linux'ta
`QT_QPA_PLATFORM=offscreen` ile test edilir.

## 1. Bileşenler (gerçek araçlar)

| Rol | Araç | Konum (varsayılan, Seçenekler'den değişir) | Arayüz |
|---|---|---|---|
| Geometri | persistCAD (C++/Qt) | `C:\Users\ogrenci\Downloads\designLoop\components\persistcad` | Düzenle: `build-clang64/bin/persistcad.exe <dosya.pcad>` + `DESIGNLOOP_SAVE_TO=<json>` ("designLoop için kaydet" parametreleri json'a yazar). Güncelle (başsız): `persistcad_runner.exe <dosya> --set AD=DEĞER ... --export-step out.step` (yüz adları = adlandırılmış seçimler), `--named-selections` (JSON). |
| Ağ | polyMesher v30 (C++ exe + PyQt5 arayüz) | `C:\Users\ogrenci\Downloads\Claude_Mesher_BL` | Düzenle: `.venv\Scripts\python.exe polymesher_gui.py` + `DESIGNLOOP_SAVE_TO`. Güncelle: `polyMesher.exe case.cfg`; cfg'de `geometry`, `patch <ad> type <tip> label <STEP-yüz-adı>`, `output openfoam <dir>`, `output fluent <x.msh>`. Stdout'ta `[STAGE] [BL] [TETQ] [POLYQ] RESULT ...` satırları. `--list model.step` yüz/hacim listesi. |
| Çözücü | OSCAR / FoamStudio (PySide6) + OpenFOAM v2106 Windows çalışma zamanı | `C:\Users\ogrenci\Downloads\designLoop\components\solver` | Düzenle: `GUI/run_foamstudio.py` + `DESIGNLOOP_SAVE_TO` (json: `{"format":"oscar-case-model/1","case_dir","solver","model":{CaseModel}}`). Güncelle (Qt'siz): `GUI/foamstudio/core` → `CaseModel`, `CaseWriter`; çözücüler `openfoam/bin/*.exe`, ortam `core/foamenv.py`. |

Başvuru kopyaları (yalnız okunur, bulut oturumunda): `/home/claude/ref/` (`Claude_Mesher_BL/`, `components/...`).

## 2. Paket düzeni

```
ANSYS_WORKBENCH/
  run_workbench.py            # giriş: python run_workbench.py [proje.wbpj] [-B] [-R betik.py]
  run_windows.bat, install_windows.bat, requirements.txt
  workbench/
    __init__.py  __main__.py  app.py
    core/            # Qt'siz — her şey burada test edilebilir
      states.py      # CellState enum
      registry.py    # CellType, SystemTemplate, TOOLBOX, CONNECTION_RULES
      project.py     # Project, System, Cell, Link, Parameter, DesignPoint; kaydet/aç; arşiv
      params.py      # ParameterSet, ifade değerlendirme (türetilmiş parametreler), DesignPoint tablosu
      update.py      # Updater: bağımlılık sırası, durum yayılımı, iptal, tasarım noktası döngüsü
      journal.py     # komut günlüğü (Python betiği) + betik çalıştırma API'si
      dx.py          # Design Exploration: DOE (tam faktöriyel, LHS), Direct Optimization (Nelder–Mead/tarama)
      settings.py    # araç yolları (QSettings yerine json: %APPDATA%/MTAGWorkbench/settings.json)
    engines/         # bileşen adaptörleri (Qt'siz; alt süreç)
      base.py        # CellEngine, EngineContext, EngineResult  (SÖZLEŞME — aşağıda)
      geometry_persistcad.py  mesh_polymesher.py  setup_oscar.py  solution_oscar.py
      results_oscar.py  external_data.py  fake.py   # fake: testler için sahte motorlar
    ui/              # PySide6
      mainwindow.py  schematic.py (QGraphicsScene/View)  toolbox.py  properties.py
      parameters_view.py  design_points.py  messages.py  progress.py  options_dialog.py  dx_views.py  icons.py
  tests/             # pytest; Qt testleri offscreen
  docs/  SPEC.md  KULLANIM.md  BAGLANTI_YONTEMLERI.md
```

## 3. Hücre durumları (`core/states.py`)

```python
class CellState(str, Enum):
    UNFULFILLED = "unfulfilled"        # ? giriş verisi yok (üst hücre bağlı değil/boş)
    ATTENTION = "attention"            # ! eksik ayar (motor validate() uyarısı)
    REFRESH_REQUIRED = "refresh"       # ↻ üst veri değişti, yalnız aktarım gerekir
    UPDATE_REQUIRED = "update"         # ⚡ yeniden hesap gerekir
    UP_TO_DATE = "uptodate"            # ✓
    FAILED = "failed"                  # ✗ (son güncelleme hatalı; bir önceki çıktı varsa korunur)
    INTERRUPTED = "interrupted"        # ⏸ iptal edildi
    PENDING = "pending"                # ⧗ kuyrukta/çalışıyor
```
Yayılım: bir hücrenin girdisi/ayarı değişince kendisi `UPDATE_REQUIRED`, akış aşağısındaki (share + transfer
bağlantıları üzerinden) her hücre en az `REFRESH_REQUIRED` olur. Parametre değişimi sahibi hücreyi `UPDATE_REQUIRED` yapar.

## 4. Kayıt defteri (`core/registry.py`)

Hücre tipleri (`CellType` str Enum): `GEOMETRY, MESH, SETUP, SOLUTION, RESULTS, EXTERNAL_DATA, PARAMETERS(DX),
DOE, OPTIMIZATION`.

> Güncel durum: etkin tek CFD çözücüsü MiHAD Corrected (`fluid_flow_corrected`, `mihad_corrected`). `fluid_flow`, `oscar`,
> `fluid_flow_private`, `oscar_private` emeklidir (`registry.RETIRED_SOLVER_TEMPLATES`), yalnız eski projelerde kullanılır.

Sistem şablonları (`SystemTemplate(id, title, group, cells: list[CellType], engine_ids: dict[CellType,str])`):

| Grup | id | Başlık | Hücreler |
|---|---|---|---|
| Analiz Sistemleri | `fluid_flow` | Akış Analizi (OSCAR) | Geometry, Mesh, Setup, Solution, Results |
| Bileşen Sistemleri | `geometry` | Geometri (persistCAD) | Geometry |
| Bileşen Sistemleri | `mesh` | Ağ (polyMesher) | Geometry, Mesh |
| Bileşen Sistemleri | `oscar` | OSCAR Çözücü | Setup, Solution, Results |
| Bileşen Sistemleri | `results` | Sonuçlar | Results |
| Bileşen Sistemleri | `external_data` | Dış Veri | External Data (STEP / .msh / polyMesh / .pcad dosyası) |
| Tasarım Keşfi | `doe` | Deney Tasarımı (DOE) | DOE (Parametre Kümesi'ne bağlanır) |
| Tasarım Keşfi | `direct_opt` | Doğrudan Optimizasyon | Optimization (Parametre Kümesi'ne bağlanır) |

`CONNECTION_RULES: dict[CellType, set[CellType]]` — kaynak hücre çıktısının hangi hedef hücre tiplerine akabileceği:
```
GEOMETRY      -> {GEOMETRY, MESH}
EXTERNAL_DATA -> {GEOMETRY, MESH, SETUP}     # dosya türüne göre motor daraltır (accepts())
MESH          -> {MESH, SETUP}
SETUP         -> {SETUP, SOLUTION}
SOLUTION      -> {SOLUTION, RESULTS}         # SOLUTION->SOLUTION: "başlangıç koşulu olarak önceki çözüm"
RESULTS       -> {RESULTS}                    # karşılaştırma
```
Aynı sistem içindeki ardışık hücreler örtük bağlıdır (iç bağlantı).

## 5. Bağlantı yöntemleri (ANSYS'in hepsi) — `Link.kind`

| # | Yöntem | Model karşılığı |
|---|---|---|
| 1 | Araç kutusundan boş alana sürükle-bırak / çift tık → bağımsız sistem | `Project.add_system(template_id, pos)` |
| 2 | Sistemi başka sistemin hücresinin **üzerine** bırak → **paylaşılan hücre** (kare uçlu çizgi). Hedef sistemde o hücre ve üstündeki hücreler paylaşılır | `add_system(..., share_from=cell)`; `Link(kind="share")` |
| 3 | Sistemi bir hücrenin **altındaki/sağındaki bırakma bölgesine** bırak → **veri aktarımı** (yuvarlak uçlu ok). Yeni sistemin uygun hücresi kaynak hücreden veri alır | `add_system(..., transfer_from=cell)`; `Link(kind="transfer")` |
| 4 | Var olan iki sistem arasında hücreden hücreye sürükleme (geçerli hedefler yeşil vurgulanır) | `Project.connect(src_cell, dst_cell, kind)` |
| 5 | Sağ tık → "Yeni Sisteme Veri Aktar ▸" / "Yeniden Veri Al ▸" (Transfer Data To New / From New) | `transfer_to_new(cell, template_id)`, `transfer_from_new(cell, template_id)` |
| 6 | Sistemi Çoğalt (Duplicate): bağımsız kopya; paylaşılan üst hücreler paylaşılmaya devam eder | `duplicate_system(sys)` |
| 7 | Parametre bağlantısı: hücre giriş/çıkış parametreleri Parametre Kümesi çubuğuna oklarla bağlanır | `Link(kind="param")`, `Parameter` |
| 8 | Tasarım noktaları tablosu (DP0 = geçerli; DP1..n): toplu güncelleme, "veriyi sakla" | `DesignPoint`, `Updater.update_design_points()` |
| 9 | Dış Veri / dosya içe aktarma (STEP, .pcad, Fluent .msh, polyMesh dizini) üst hücre olarak | `external_data` sistemi, `Link(kind="transfer")` |
| 10 | Bir üst hücreden çok sayıda alt sisteme dallanma (fan-out) ve bir hücreye birden çok kaynak (ör. Results karşılaştırma) | çoklu `Link` |
| 11 | Tasarım Keşfi sistemlerinin Parametre Kümesi'ne bağlanması (DOE, Doğrudan Optimizasyon) | `Link(kind="dx")` |
| 12 | Bağlantı/sistem silme, "Değiştir" (Replace With: ör. Geometri hücresini Dış Veri ile değiştir), Sıfırla, Yeniden Adlandır | `delete_link`, `delete_system`, `replace_cell_source`, `reset_cell`, `rename_system` |
| 13 | Güncelle / Yenile: hücre, sistem, Proje Güncelle, Tüm Tasarım Noktalarını Güncelle; iptal | `Updater` |
| 14 | Betik/Günlük: her şema işlemi Python günlüğüne yazılır; `-B -R betik.py` ile başsız (batch) çalışma | `journal.py` |
| 15 | Arşivle (.wbpz zip) / arşivden aç | `Project.archive(path)`, `Project.restore(path, dir)` |

## 6. Çekirdek API (`core/project.py`) — GUI ve motorlar buna göre yazılır

```python
@dataclass
class Parameter:
    id: str            # "P1", "P2"... proje genelinde benzersiz, yeniden kullanılmaz
    name: str          # görünen ad (ör. "D_out", "Hücre sayısı")
    value: float | str
    unit: str = ""
    direction: str = "input"   # "input" | "output" | "derived" (derived: expression ile)
    expression: str = ""       # derived için: "P3*2+P1"
    owner: str = ""            # cell uid ("" = kullanıcı tanımlı)
    key: str = ""              # motorun iç anahtarı (persistCAD parametre adı, mesher cfg anahtarı vb.)

@dataclass
class Cell:
    uid: str           # "A2", "B3" — sistem harfi + sıra (ANSYS gibi). Yeniden harflenmede yeniden hesaplanır
    type: CellType
    system: str        # sahibi sistem id
    engine_id: str
    state: CellState
    settings: dict     # motorun kalıcı ayarları (json-serileşebilir)
    outputs: dict      # son başarılı güncellemenin çıktıları (dosya yolları, yama listesi ...)
    shared_by: list[str]   # bu hücreyi paylaşan diğer sistem id'leri
    message: str = ""

@dataclass
class System:
    id: str            # "A","B",... (görünen harf); iç kimlik için `sid` uuid
    sid: str
    template_id: str
    title: str         # kullanıcı yeniden adlandırabilir
    pos: tuple[float, float]
    cells: list[str]   # hücre uid'leri — paylaşılanlar dahil (paylaşılan hücre başka sistemindir)

@dataclass
class Link:
    id: str
    kind: str          # "share" | "transfer" | "param" | "dx"
    src: str           # hücre uid (param/dx için "PARAMS" de olabilir)
    dst: str

@dataclass
class DesignPoint:
    name: str          # "DP0" geçerli
    values: dict[str, float|str]   # parametre id -> değer (girdiler; çıktılar güncellemeden sonra dolar)
    state: str         # "uptodate" | "update" | "failed"
    retain: bool = False

class Project:                      # olay bildirimi: Project.listeners: list[Callable[[str, dict], None]]
    path: Path | None; dir: Path    # proje.wbpj + proje_files/dp0/<SİSTEM>/<hücre>/
    systems: dict[str, System]; cells: dict[str, Cell]; links: dict[str, Link]
    parameters: dict[str, Parameter]; design_points: list[DesignPoint]
    def add_system(self, template_id, pos=(0,0), share_from: str|None=None,
                   transfer_from: str|None=None) -> System
    def connect(self, src_uid, dst_uid, kind="transfer") -> Link      # kural ihlalinde ValueError
    def can_connect(self, src_uid, dst_uid) -> tuple[bool, str]       # GUI vurgu için
    def valid_drop_targets(self, template_id) -> dict[str, list[str]] # {"share":[uid..],"transfer":[uid..]}
    def transfer_to_new(self, cell_uid, template_id) -> System
    def transfer_from_new(self, cell_uid, template_id) -> System
    def duplicate_system(self, sys_id) -> System
    def replace_cell_source(self, cell_uid, template_id="external_data") -> System
    def delete_system(self, sys_id); def delete_link(self, link_id); def rename_system(self, sys_id, title)
    def reset_cell(self, cell_uid)
    def upstream(self, cell_uid) -> list[Cell]; def downstream(self, cell_uid) -> list[Cell]
    def mark_changed(self, cell_uid)          # durum yayılımı
    def set_cell_settings(self, cell_uid, settings: dict)
    def expose_parameter(self, cell_uid, key, name, value, unit="", direction="input") -> Parameter
    def unexpose_parameter(self, pid); def set_parameter(self, pid, value)
    def add_derived_parameter(self, name, expression, unit="") -> Parameter
    def cell_dir(self, cell_uid, dp="dp0") -> Path
    def save(self, path=None); @classmethod def load(cls, path) -> "Project"
    def archive(self, zip_path); @classmethod def restore(cls, zip_path, target_dir) -> "Project"
```
Olay adları: `"system_added","system_removed","link_added","link_removed","cell_state","parameters","design_points",
"message","renamed","project_loaded"`.

`core/update.py`:
```python
class Updater:
    def __init__(self, project, engines: EngineRegistry, log: Callable[[str,str],None] = print)
    def update_cell(self, uid, dp="dp0", cancel: threading.Event|None=None) -> bool   # önce üst hücreler
    def update_system(self, sys_id, ...) -> bool
    def update_project(self, ...) -> bool
    def refresh_project(self)                     # yalnız aktarım (REFRESH_REQUIRED -> ilgili durum)
    def update_design_points(self, names: list[str], ...) -> dict[str,bool]   # her DP için kendi dizininde
```
GUI güncellemeyi `QThread`/`QThreadPool` içinde çağırır; çekirdek Qt'siz kalır.

## 7. Motor sözleşmesi (`engines/base.py`)

```python
@dataclass
class EngineContext:
    project: "Project"; cell: "Cell"; workdir: Path          # cell_dir(uid, dp)
    inputs: list["Cell"]          # bağlı üst hücreler (share+transfer), çıktıları .outputs içinde
    params: dict[str, float|str]  # bu hücreye ait giriş parametreleri: key -> değer (DP değerleriyle)
    log: Callable[[str], None]; cancel: threading.Event
    settings: "WorkbenchSettings" # araç yolları

@dataclass
class EngineResult:
    ok: bool
    outputs: dict = field(default_factory=dict)       # aşağıdaki standart anahtarlar
    out_params: dict[str, float|str] = field(default_factory=dict)  # key -> değer (çıkış parametreleri)
    message: str = ""

class CellEngine:
    engine_id: str; cell_type: CellType; title: str
    def accepts(self, src: "Cell") -> bool                        # üst hücre çıktısı uygun mu
    def validate(self, ctx) -> list[str]                          # boş = tamam; doluysa ATTENTION
    def available_parameters(self, ctx) -> list[dict]             # [{"key","name","value","unit","direction"}]
    def update(self, ctx) -> EngineResult                         # başsız hesap
    def edit(self, ctx) -> "subprocess.Popen | None"              # bileşenin kendi arayüzünü aç
    def collect_edit(self, ctx) -> dict | None                    # edit kapanınca DESIGNLOOP_SAVE_TO dosyasından yeni settings
    def open_results(self, ctx) -> None                           # (Results) görüntüleyici
```
Standart çıktı anahtarları (hücreler arası veri aktarımı bu sözlükle olur):
- Geometry: `{"step": "<yol.step>", "pcad": "<yol>", "named_selections": [{"name","kind","status"}], "bodies":[...]}`
- Mesh: `{"foam_case": "<dizin; constant/polyMesh içerir>", "fluent_msh": "<yol>|None", "patches": [{"name","type"}], "cells": int}`
- Setup: `{"case_dir": "<dizin>", "solver": "<exe adı>", "model": "<foamstudio.json yolu>"}`
- Solution: `{"case_dir": "...", "log": "<yol>", "latest_time": "...", "converged": bool}`
- External Data: dosya türüne göre `step` | `pcad` | `fluent_msh` | `foam_case` anahtarlarından biri.
Motor kaydı: `engines/__init__.py` → `def default_registry(fake: bool=False) -> EngineRegistry` (`get(engine_id)`).
`fake=True` (ya da ortam `MTAGWB_FAKE_ENGINES=1`) tüm bileşenler için gerçek araç gerektirmeyen sahte motorları verir.

## 8. Dosya biçimi

`<ad>.wbpj` (JSON, `"format": "mtag-workbench/1"`) + `<ad>_files/` (dp0/, dp1/..., journal.py, user_files/).
Hücre ayarları json içinde; büyük veriler (STEP, ağ, vaka) hücre dizininde. Arşiv `.wbpz` = zip(wbpj + _files).

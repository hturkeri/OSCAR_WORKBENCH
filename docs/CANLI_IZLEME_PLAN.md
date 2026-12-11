# CANLI İZLEME PLANI — ayrık işler + arayüzden bağlanma (polyMesher GUI, FoamStudio, MiHAD, MCP)

Bağlayıcı sözleşme. Mimar: Fable. Sapmalar her ajanın kendi "## <Ajan> sapmaları" bölümünde dosya sonuna eklenir.

## 0. Keşif bulguları
1. Bugün hiçbir koşu arayüzden bağımsız değil: `workbench/engines/base.py::run_process` çocuğu `stdout=PIPE` ile başlatıyor (MiHAD ölürse boru kopar, log yazımı durur). polyMesher GUI `run_backend` (`polymesher_gui.py:4830`) ve FoamStudio `core/runner.py::FoamRunner` `QProcess` kullanıyor; her ikisinin `closeEvent`'i işi öldürüyor (`polymesher_gui.py:2515`, `ui/mainwindow.py:2652`).
2. Ayrık koşucu örneği var: `mcp_servers/polymesher/polymesher_mcp/{jobs,runner,procutil}.py`. Ortak model bunun genellemesi; dosya adları aynı (`job.json`, `launch.json`, `runner.json`, `cancel.request`, `exit.json`, `log.txt`, `runner.err`).
3. Ağır motorlar `ctx.project` kullanmıyor: `mesh_polymesher`, `solution_oscar`, `solution_oscar_private` yalnız `ctx.cell.settings/outputs`, `ctx.inputs[*].type/outputs/uid`, `ctx.params`, `ctx.workdir`, `ctx.settings`, `ctx.log`, `ctx.cancel` okuyor; bağlam JSON'a dökülebilir.
4. `solution_oscar.update` çok adımlı: `_copy_case` (rmtree+copytree) → mapFields → decomposePar → renumberMesh → mpiexec çözücü → reconstructPar → yüzey raporları → çıktılar.
5. polyMesher GUI çıktıyı `self._out`'ta biriktirir; `_proc_output` → `BLLog.feed` + `stage_list.update_from` + `log`; bitişte `on_done(ok,out)` (`_volume_done`, `_surface_done`) sahneyi (`.pm_stage`) yerine taşır. MCP başlatıcısı (`polymesher_mcp/gui_launcher.py::kosu_izle`) `win.proc`, `win._job`, `win._out` alanlarına bakar — korunmalı.
6. MiHAD "Düzenle" yan etkili: `PolyMesherEngine.edit` `geometry.step`'i yeniden kopyalar ve `mesher_project.json` yazar; GUI çalışma dizini `<hücre>/gui`, motor koşusu `<hücre>/.pm_stage`. Koşu sürerken edit çağrılamaz.
7. FoamStudio durdurma altyapısı hazır: `casewriter.py:1147` her vakaya `foamstudioStop` abort fonksiyon objesi (`$FOAM_CASE/foamstudio.stop`, `writeNow`) yazar; motor bunu kullanmıyor, ağaç öldürüyor.
8. `Project` yüklemede PENDING → INTERRUPTED yapıyor (`core/project.py:1390`). `MainWindow.closeEvent` güncelleme sürerken "durdurup çık" diyor.
9. Bulutta `vtk`, `pyvista`, `pyqtgraph` YOK (PyQt5, PySide6, numpy var): gerçek polymesher_gui.MainWindow ve FoamStudio MainWindow kurulamaz. İzleme mantığı vtk/pyqtgraph'sız sınıflara; ana pencere kancaları ince.
10. Bileşen kaynaklarının tek yeri depo; `bilesenler/polymesher` ve `bilesenler/oscar/GUI/foamstudio` doğrudan düzenlenir. OSCAR Private FoamStudio kopyası depoda yok.

## 1. Mimari kararlar
- **K1 — Tek dosyalık ortak kitaplık `detjob.py`**: yalnız standart kütüphane, Qt'siz, Python ≥ 3.9. Kanonik `workbench/core/detjob.py`; birebir kopyalar `bilesenler/polymesher/pmgui/detjob.py`, `bilesenler/oscar/GUI/foamstudio/core/detjob.py` (arayüzler kendi ortamlarında/dondurulmuş exe'de `workbench`'i içe aktaramaz). Aynılık `tests/test_detjob_vendored.py` (bayt eşitliği) + `scripts/sync_detjob.py`. Betik olarak da çalışır: `python -I detjob.py --run <job_dir>`; dondurulmuş FoamStudio için `app.main` içinde `--detjob-run <dir>` kancası (`--fluent-h5-worker` örneği gibi).
- **K2 — İki iş türü, tek kayıt biçimi**: `chain` (detjob koşucusu adımları sırayla çalıştırır; çocuğun stdout'u DOĞRUDAN log dosyasına; boru yok) — polyMesher GUI'nin kendi yüzey/hacim koşuları, FoamStudio "Calculate", polymesher MCP start_mesh_job. `engine` (ayrık hücre işçisi motorun `update(ctx)`'ini BÜTÜNÜYLE ayrık süreçte çalıştırır, `result.json` yazar) — MiHAD Updater; workbench MCP dosya kipi işçisi de Updater kullandığından kendiliğinden.
- **K3 — start/collect bölmesi yerine hücre işçisi**: update() bölünmez; zincir ve sahne→yerine taşıma MiHAD kapalıyken de tamamlanır; exit.json yazıldığında sonuç yerindedir; motor kodu neredeyse değişmez, motor testleri aynen geçer; MiHAD yeniden açılınca yalnız result.json'u Updater'ın normal sonuç uygulama yolundan geçirir. Bedel: hücre başına bir Python süreci (~0,5–1 sn). `MTAGWB_DETACH=0` kapatır.
- **K4 — İş hücreye/hücre dizinine bağlı; küresel dizin yok**: çapa = motor işi için hücre çalışma dizini (`project.cell_dir(cid, dp)`); arayüzün kendi koşusu için arayüzün çalışma dizini (polyMesher `workdir()`, FoamStudio `case_dir`). Bulma: `detjob.find_active(dir, parents=1)` (FoamStudio: case_dir sonra üstü `<hücre>/case`→`<hücre>`; polyMesher GUI: workdir() sonra proje dosyası klasörü). `DETJOB_WATCH=<job_dir>` önceliklidir. İş klasörü çözüm vakasının içine konmaz (`_copy_case` siliyor).
- **K5 — Durdurma yalnız açık eylemle, iki kademeli**: `cancel.request {"force": false}` nazik (OpenFOAM: `foamstudio.stop` yazılır, `grace_s` beklenir, sonra ağaç; polyMesher: doğrudan ağaç); `{"force": true}` hemen ağaç. Arayüz/MiHAD/MCP sunucusu kapanışı iptal DEĞİL.
- **K6 — Arayüzler izleyici; işin sahibi sonucu işler**: Dış iş (MiHAD/MCP motor işi ya da MCP start_mesh_job): arayüz salt izler, bitince yalnız görüntüleme için yükler, dosya taşımaz. Kendi işi (arayüzden başlatılan chain): arayüz açıksa bitişte, kapalıysa yeniden açılışta mevcut `on_done` yolunu (`_volume_done`, `_solver_done`) log dosyasından okunan tam çıktıyla çalıştırır; bir kez (`collected.json`).

## 2. detjob sözleşmesi (bağlayıcı; A teslim eder)
### 2.1 Disk düzeni
```
<anchor>/.detjob/
  active.json      {"schema":"detjob/1","job_id","job_dir"}   # son iş; job_dir çapa dışında olabilir (polymesher MCP)
  lock             # başlatma kilidi (msvcrt.locking / fcntl.flock; polymesher_mcp.jobs.file_lock gibi)
  <YYYYMMDD-HHMMSS-xxxx>/
    job.json       # değişmez tanım
    launch.json    {"runner_pid","runner_ctime","survives_parent_exit","launched_ts"}
    runner.json    {"runner_pid","runner_ctime","child_pid","child_ctime","child_image","step","step_count",
                    "phase","watch":{...},"started_ts","heartbeat_ts"}      # 2 sn'de bir atomik
    log.txt        # olay/üst günlük (engine: ctx.log satırları; chain: adım başlıkları). Eklemeli, UTF-8
    runner.err     # koşucunun kendi stderr'i
    cancel.request {"ts","force":bool,"by"}
    exit.json      {"state":"done|error|cancelled","rc","reason","step","ended_ts","elapsed_s"}
    result.json    # yalnız engine: {"ok","outputs","out_params","message"}
    ctx.json       # yalnız engine: bağlam anlık görüntüsü
    collected.json {"by","ts"}   # yalnız arayüz sahipli chain işleri
```
`job.json`:
```
{"schema":"detjob/1","job_id","kind":"chain|engine","tool":"polymesher|openfoam|oscar_private",
 "title","anchor","owner":{"app":"mihad|polymesher_gui|foamstudio|polymesher_mcp|workbench_mcp","pid"},
 "created_ts","input_key":"",
 "steps":[{"name","role":"pre|main|post","argv":[...],"cwd","log":"<yol>","log_mode":"w|a",
           "env_set":{},"env_unset":[],"path_prepend":[],"allow_fail":false,
           "stop_file":null,"stop_content":"stop\n","grace_s":0}],
 "max_runtime_s":null,
 "meta":{...}}       # arayüze özgü yeniden bağlanma verisi
```
Ortam başlatanınkine göre FARK (`env_set`/`env_unset`); koşucu başlatanın ortamını devralır. `watch` (izleyicinin takip edeceği): chain'de koşucu etkin adımdan `{"role","name","log"}`; engine'de motor `ctx.publish(...)` ile `{"phase":"prepare|pre|solver|mesh|post","gui_ready":bool,"log","solver","start_iteration","transient","case_dir","result_dir"}`.

### 2.2 Durumlar
| Durum | Koşul |
|---|---|
| starting | launch.json yok ve iş 20 sn'den genç |
| running | exit.json yok, koşucu kimliği (pid + oluşturma zamanı, 1 sn tolerans) canlı |
| stopping | running + cancel.request var |
| done / error / cancelled | exit.json |
| lost | exit.json yok ve koşucu kimliği ölü |
Kalp atışı 30 sn'den eski ama süreç canlıysa `stalled=True` (lost değil). lost görülünce `detjob.reap(job)`: çocuk canlıysa ağacı öldürür, `exit.json {"state":"error","reason":"koşucu kayboldu"}`.

### 2.3 Kamu API (imzalar sabit)
```python
SCHEMA, DIRNAME = "detjob/1", ".detjob"
ACTIVE = ("starting", "running", "stopping"); FINISHED = ("done", "error", "cancelled", "lost")

class JobBusy(Exception): job: "JobInfo"
@dataclass
class Step: name; argv; cwd; log=None; role="main"; log_mode="w"; env_set=...; env_unset=...; path_prepend=...
            allow_fail=False; stop_file=None; stop_content="stop\n"; grace_s=0.0
@dataclass
class JobInfo: job_id; job_dir; anchor; kind; tool; title; owner; state; stalled; phase; step; step_count
               watch; meta; input_key; created_ts; started_ts; ended_ts; rc; reason; cancel_requested
               cancel_force; collected; runner_pid; child_pid; survives_parent_exit
               def active(self) -> bool; def to_dict(self) -> dict

def start_chain(anchor, steps, *, tool, title, owner, meta=None, max_runtime_s=None, python=None) -> JobInfo
def start_custom(anchor, runner_argv, *, kind="engine", tool, title, owner, meta=None, input_key="",
                 files=None) -> JobInfo          # runner_argv içinde "{job_dir}"; files: {ad: json} iş klasörüne yazılır
def get(job_dir) -> JobInfo
def find_active(*dirs, parents=0, include_uncollected=False) -> JobInfo | None
def latest(anchor) -> JobInfo | None
def cancel(job, *, force=False, by="") -> JobInfo
def wait(job, timeout=None, poll=0.2) -> JobInfo
def mark_collected(job, by) -> None
def reap(job) -> JobInfo
def prune(anchor, keep=5) -> int
def env_delta(env: dict) -> tuple[dict, list]

class LogFollower:           # paylaşımlı okuma; her poll'da aç-oku-kapat
    def __init__(self, path, from_start=True, max_bytes=4 << 20)
    def poll(self) -> list[str]        # yalnız tamamlanmış satırlar; utf-8 → yerel ANSI/cp1254 → replace
    reset: bool                        # dosya küçüldü/yenilendi → baştan
class JobFollower:           # Qt'siz olay üreticisi; arayüzler QTimer ile yoklar
    def __init__(self, job_dir, from_start=True)
    def poll(self) -> list[tuple]      # ("line", role, text) | ("step", idx, name, role) | ("watch", dict)
                                       # | ("state", state) | ("finished", JobInfo)
class RunnerSession:         # koşucu tarafı (chain koşucusu ve hücre işçisi ortak kullanır)
    def __init__(self, job_dir); __enter__/__exit__      # runner.json + kalp atışı iş parçacığı
    def cancel_requested(self) -> str | None             # None | "soft" | "force"
    def publish(self, **watch); def set_child(self, pid, image=None); def set_step(self, i, name, role)
    def log(self, text); def finish(self, state, rc=None, reason="")
def runner_main(job_dir) -> int                          # chain koşucusu
```
- Kilit: `start_*` `<anchor>/.detjob/lock` altında active.json'daki iş etkinse `JobBusy`. Çapa başına tek etkin iş.
- polymesher MCP uyumu: `get()` job.json'da `schema` yoksa polymesher_mcp düzenini aynı adlardan okur (`cmd` → tek adım, `log.txt` → adım logu).

### 2.4 Windows süreç kuralları (detjob içinde; polymesher_mcp/procutil.py'den uyarlanır)
- Koşucu: `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB`; breakaway reddedilirse onsuz yeniden dene ve `survives_parent_exit=false` yaz (arayüzler uyarı gösterir). `DETACHED_PROCESS` KULLANMA. stdin=DEVNULL, stdout/stderr → runner.err, close_fds=True.
- Koşucu Python'u: pythonw.exe ise yanındaki python.exe yeğlenir (gizli konsol çocuklara miras). Dondurulmuş exe ise `[sys.executable, "--detjob-run", dir]`.
- Çocuklar: `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP`; POSIX'te `start_new_session=True`.
- Ağaç sonlandırma: `taskkill /PID <pid> /T /F` + pid/ctime/imaj doğrulaması. mpiexec için önce nazik; ağaçtan sonra hâlâ yaşayan child_image adlı ve komut satırında vaka yolu geçen süreçler için ikinci tur (yalnız doğrulanmış eşleşme).
- Dosya paylaşımı: yazar Python open() ya da devralınan tutamaç (okuma/yazma paylaşımlı). Okur tutamacı açık tutmaz. JSON os.replace + PermissionError geri çekilmeli yeniden deneme; okuma 6 deneme.
- Kodlama: kayıtlar UTF-8 (ensure_ascii=False); araç logları ham bayt, LogFollower satır satır çözer.

## 3. MiHAD çekirdeği
### 3.1 Motor sözleşmesi (yalnız ekleme; SPEC_NOTES'a yazılır)
- `CellEngine.detached_update: bool = False`; True: PolyMesherEngine, OscarSolutionEngine, OscarPrivateSolutionEngine. Sahte motorlar False.
- `EngineContext.publish: Callable[[dict], None] | None = None` (son alan, varsayılanlı). `base.publish(ctx, **kv)` yardımcı; None ise no-op.
- `CellEngine.watch(ctx, job) -> Popen | None`: bileşen arayüzünü girdilere dokunmadan izleme kipinde açar; varsayılan None.
- `run_process`: log_file satır başına ya da 0,2 sn'de bir flush; canlı Popen'lar modül düzeyi `_LIVE` kümesinde; `base.kill_live_processes()` zorla iptal için.
- `launch_gui`: Windows'ta CREATE_BREAKAWAY_FROM_JOB denenir.

### 3.2 Motor değişiklikleri (küçük)
- `mesh_polymesher.py`: update'te --list öncesi `publish(phase="prepare")`; run_process öncesi `publish(phase="mesh", gui_ready=True, log=wd/"polyMesher.log", result_dir=wd/"foamCase")`. `watch(ctx, job)`: mesher_project.json yoksa `mc.state_from_cfg` ile asgari durum (STEP kopyalamadan; geometry = wd/geometry.step); GUI'yi `DETJOB_WATCH=<job_dir>`, `QT_API=pyqt5`, PATH, POLYMESHER ile açar; DESIGNLOOP_SAVE_TO verilmez.
- `solution_oscar.py`: `_copy_case` sonrası `publish(phase="prepare", gui_ready=True, case_dir=...)`; çözücü öncesi `publish(phase="solver", log=logfile, solver=..., start_iteration=0, transient=not w.steady)`; reconstructPar'da `phase="post"`. Nazik durdurma (solution_oscar_private'taki izleyici kalıbı): ctx.cancel → case/foamstudio.stop yaz → `stop_grace_s` (hücre ayarı, vars. 120 sn) bekle → kill. Nazik durdurmada reconstructPar yine çalışır (120 sn sınır); sonuç yine "İptal edildi". `watch`: foamstudio_command(case) + DETJOB_WATCH.
- `solution_oscar_private.py`: publish (log, phase="solver"), watch.

### 3.3 Yeni `workbench/core/celljobs.py` (Qt'siz)
```python
DETACHED = object()
def enabled(engine, dp="dp0") -> bool                 # engine.detached_update and MTAGWB_DETACH != "0" and sahte motor değil
def input_key(engine, ctx) -> str                     # sha256(engine_id, ayarlar (settings_exclude hariç), params,
                                                      #   [(üst.cid, json(üst.outputs), çıktılardaki yolların damgaları)])
def snapshot(engine, ctx, dp) -> dict                 # ctx.json
def start(engine, ctx, dp, owner) -> detjob.JobInfo   # detjob.start_custom(ctx.workdir, worker_cmd(), kind="engine", ...)
def find(project, cell, dp="dp0") -> detjob.JobInfo | None
def wait_result(job, ctx, *, log, cancel, detach, force=None, from_start=True) -> EngineResult | DETACHED
def run(engine, ctx, dp, *, log, cancel, detach, force=None, owner=None, on_job=None) -> EngineResult | DETACHED
def scan_project(project, engines) -> list[tuple[Cell, detjob.JobInfo]]    # dp0, detached_update motorlu hücreler
def worker_cmd() -> list[str]   # [python, "-I", <app_root>/run_workbench.py, "--cell-job", "{job_dir}"] (dondurulmuşsa exe)
```
- run: çapada etkin motor işi varsa ve input_key eşitse yeniden başlatmaz, BAĞLANIR; farklıysa `EngineError("Bu hücrede farklı girdilerle başlatılmış bir iş sürüyor; önce durdurun")`.
- wait_result: log.txt'yi LogFollower ile izler → log; cancel kurulunca cancel(force=False); force olayı kurulursa force=True; detach kurulunca DETACHED. Bitişte result.json → EngineResult; cancelled → EngineResult(False, message="İptal edildi"); lost → reap + EngineResult(False, "İşçi süreci kayboldu …").

### 3.4 Yeni `workbench/core/cellworker.py`
Giriş: `workbench/__main__.py::main` içinde `--cell-job <dir>` (Qt içe aktarılmadan önce). Akış: RunnerSession(dir); ctx.json → Cell nesneleri, ayarlar (WorkbenchSettings.from_dict ya da düz sözlük), motor (`journal.make_engine_registry()`; MTAGWB_ENGINE_FACTORY/MTAGWB_FAKE_ENGINES anlık görüntüden ortama); `EngineContext(project=None, …, log=session.log, cancel=Event, publish=session.publish)`; `engine.update(ctx)` ayrı iş parçacığında; ana döngü 0,25 sn: cancel_requested() "soft" → cancel.set(); "force" → ayrıca base.kill_live_processes(); result.json (atomik), finish(done|error|cancelled). İstisnalar log.txt + runner.err.

### 3.5 Updater (ekleme/yeniden düzenleme; sahte motorlarda davranış aynı)
- `_update_one` → `_prepare_one` (validate, PENDING), `_execute(eng, ctx, cell, dp)`, `_apply_result(cell, ctx, res, values, cancel, is_dp0)` (bugünkü kuyruk kodu aynen).
- `_execute`: celljobs.enabled ise celljobs.run, değilse eng.update.
- Yeni: `detach_event`, `detach()`, `force_event`, `force_stop()`, `on_cell_job: Callable[[str, dict], None] | None`.
- DETACHED dönerse hücre PENDING kalır, "[uid] iş arka planda sürüyor" günlüğe, `_run` iptaldeki gibi False ile çıkar. dp0 dışı DP/DX'te detach iptal gibi.
- `adopt_running(uids=None, cancel=None) -> dict[str, bool]`: celljobs.find; etkin+anahtar eşit → PENDING, wait_result, _apply_result; bitmiş (done)+anahtar eşit+hücre UP_TO_DATE değil → result.json doğrudan _apply_result; anahtar farklı → uyarı, durum değişmez.
- `cell_job(uid, dp="dp0") -> JobInfo | None`.

### 3.6 Mevcut testler
Depo köküne `conftest.py`: `os.environ.setdefault("MTAGWB_DETACH", "0")`; yeni testler açıkça "1". Sahte motorlar detached_update=False. EngineContext'e alan ekleme son ve varsayılanlı; update.py'deki yedek EngineContext kopyasına da eklenir.

## 4. polyMesher GUI (`bilesenler/polymesher`)
### 4.1 Yeni `pmgui/job_watch.py` (PyQt5; vtk'sız)
- `DetachedProc(QObject)` — QProcess yerine: sinyaller `readyReadStandardOutput`, `finished(int, object)`; yöntemler `readAllStandardOutput() -> bytes`, `kill()` (= detjob.cancel(force=True)), `detach()`, `waitForFinished(ms)`, `deleteLater()`, `state()`. İçte JobFollower + 200 ms QTimer.
- `find_job(workdir, project_path)` → `(JobInfo, own: bool)`; DETJOB_WATCH önce; own = owner.app == "polymesher_gui" ve çapa = workdir.
- `build_steps(backend, args, workdir, log_path, env)` → Step listesi.
- `JobScanner(QObject)`: 1,5 sn'de bir aday dizinlerde yeni etkin iş arar, `jobFound(JobInfo, own)`.
### 4.2 polymesher_gui.py kancaları (ince)
- `run_backend(..., detach=False, role=None)`: generate_surface/generate_volume `detach=True, role="surface"|"volume"`. Kısa işler (içe aktarma, --tessellate, BOI) QProcess'te kalır. detach=True: `detjob.start_chain(anchor=workdir(), steps=[backend+args], tool="polymesher", owner={"app":"polymesher_gui"}, meta={"role","task","label","rev","fingerprint": self._fingerprint(kind),"stage": STAGE_DIR}, log=<workdir>/polyMesher_gui.log)`; `self.proc = DetachedProc(job)`; `_proc_output`, `_proc_finished`, `cancel_job`, `busy()`, `_job`, `_out` aynen çalışır; gui_launcher.kosu_izle uyumu korunur.
- `_attach_job(job, own)` (yeni): açılışta load_project sonrası ve JobScanner.jobFound'da. own+etkin: `_job` meta'dan, `_bl_log = BLLog()`, `stage_list.reset(active=True)`, `self.proc = DetachedProc(job, from_start=True)`; bitişte meta.role'e göre `_surface_done`/`_volume_done`. own+bitmiş+collected değil: tam logu okuyup aynı on_done bir kez, mark_collected; meta.fingerprint güncelden farklıysa sonuç yine alınır ama iş akışı kaydına İŞİN parmak izi yazılır. Dış iş+etkin: salt izleme; şerit "İzleniyor: <title> (MiHAD / MCP işi)"; log/BLLog/stage_list/ilerleme beslenir; busy() True; üretim düğmeleri kapalı; "İzlemeyi bırak" düğmesi; iptal onay sorar → cancel(force=True). Dış iş bitince: `_volume_done`'dan ayrılan `_present_volume(out)`; `watch.result_dir/constant/polyMesh` varsa `_load_polymesh` ile yalnız GÖRÜNTÜLEME; status/workflow/sahne dokunulmaz.
- `closeEvent`: proc DetachedProc ise soru yok; proc.detach(), durum "İş arka planda sürüyor", kapanır. QProcess işleri için mevcut soru kalır.
- MCP: gui_command status çıktısına `watching: {job_id, own, state}` (başlatıcı `win._watch_info` okur). `open_gui(watch_job=…)` → DETJOB_WATCH.

## 5. FoamStudio (`bilesenler/oscar/GUI/foamstudio`)
### 5.1 core/runner.py — FoamRunner ayrık kip
- `submit_detached(jobs: list[FoamJob], meta: dict) -> JobInfo`: FoamJob → Step (program/argüman bugünkü _next/_start_external mantığı; ortam detjob.env_delta(inst.environment()); log case/log.<app>). Çözücü adımına stop_file=case/"foamstudio.stop", grace_s=120. anchor=case, tool="openfoam", owner={"app":"foamstudio"}.
- `attach(job, from_start=True)`: JobFollower + 200 ms QTimer; aynı sinyaller: line, job_started(app), job_finished(app, code), queue_finished(ok), busy_changed. `current` adımdan kurulmuş FoamJob kabuğu (.app); on_done'lar `set_step_handler(role_or_app, fn)`.
- `detach()`; `kill()` ayrık kipte cancel(force=True); yeni `request_stop()` cancel(force=False). `busy`: QProcess kuyruğu ya da bağlı etkin ayrık iş.
### 5.2 Yeni core/replay.py (Qt'siz)
`replay(lines, parser, on_event)`; `ReplayPump(follower, slice_ms=30, max_lines=5000)` büyük logu parça parça. Kalıntı geçmişi ve rapor değerleri (surfaceFieldValue, forces, forceCoeffs) yalnız logdan; foamstudio_residuals.json'da meta.start_iteration'dan büyük kayıtlar atılıp yeniden çizilir.
### 5.3 ui/mainwindow.py kancaları
- `_start_solver`: `runner.submit(jobs)` yerine `runner.submit_detached(jobs, meta={"solver","start_iteration": model.iteration_count,"transient","cores","run_target","end_time","pause_file","memory_pause"})`; decomposePar/renumberMesh aynı zincirin pre adımları.
- `_attach_job(job, own)`: open_case sonunda ve 1,5 sn'lik tarayıcıda. `parser = SolverLogParser(start_iteration=…, transient=…)`, solver_running=True, `_prepare_report_plots(self.writer())`, kalıntı grafiği temizlenip yeniden çizilir; `self._replaying=True` iken konsola yalnız son ~200 satır, grafik toplu; sonra canlı. own: bitişte `_solver_done(code, solver)`; kapalıyken bitmişse açılışta bir kez (collected.json). Dış: watch.phase != "solver" iken "Hazırlanıyor: <phase>"; solver olunca watch.log izlenir; işin TAMAMI bitince (exit.json) `_save_residual_history()` + `reload_graphics()`; model.save ve vaka yazımı yok; Calculate kapalı; Interrupt onayla cancel(force=False), ikinci basış force=True.
- `stop_calculation`: kendi işinde bugünkü davranış + runner.request_stop(); ikinci basış runner.kill().
- Duraklatma (oscarPauseFile) dosya tabanlı, ayrık kipte de çalışır; meta.pause_file ile yeniden bağlanmada belirteç geri yüklenir; anlık görüntü grafiği yüklenmez.
- `closeEvent`: ayrık iş bağlıysa soru yok; runner.detach(). QProcess kuyruğu için mevcut soru.
- `app.py`: `--detjob-run <dir>` kancası; DETJOB_WATCH desteği (open_case sonrası _attach_job).

## 6. MiHAD arayüzü (`workbench/ui`)
- controller.py: `edit_cell(uid)` en başta `job = self.updater.cell_job(uid)`; etkinse `watch_cell(uid)` (güncelleme-sürüyor hatası ve üst güncelleme atlanır). `watch_cell(uid) -> bool`: iş yoksa normal edit_cell; varsa job.watch.gui_ready beklenir (500 ms QTimer, en çok 60 sn, "vaka hazırlanıyor"); sonra eng.watch(ctx, job); Popen `_watchers[uid]` (`_edits`'e girmez; kapanınca toplama yok); zaten açıksa "izleme penceresi zaten açık". `stop()`: ilk çağrı nazik, meşgulken ikinci `updater.force_stop()` ("Durduruluyor… (yeniden Durdur: zorla sonlandır)"). `detach()`: updater.detach(). `_adopt_running_jobs()`: set_project sonunda QTimer.singleShot(0,…); celljobs.scan_project boş değilse `_run("Çalışan işler izleniyor (A3, …)", lambda c: up.adopt_running(uids, cancel=c))`; MTAGWB_DETACH=0 iken no-op. `cell_jobs() -> list[dict]`.
- mainwindow.py::closeEvent: meşgulken ve ayrık hücre işi varken üç seçenek: "Arka planda sürdür ve çık" (vars.; controller.detach() + wait), "Durdur ve çık", "Vazgeç". confirm=False (testler) ve ayrık iş yokken bugünkü davranış.
- schematic.py: PENDING hücre menüsüne "Canlı İzle" (act_watch) → controller.watch_cell(uid).
- mcp_bridge.py: yeni eylem `open_cell_tool {"cell","mode":"auto|watch|edit"}` (meşguliyet denetimi yok; watch'ta iş yoksa not_found); status'a `cell_jobs: [{cell, tool, state, phase, job_dir, log, elapsed_s}]`; `stop_update {"force": bool}`.

## 7. MCP sunucuları
- workbench MCP: wbcore.core() ad alanına detjob, celljobs. worker.py: updater.on_cell_job ile durum.json'a `cell_jobs: {uid: job_dir}`. jobs.py::cancel(force=True): işçi öldürüldükten sonra durum.json'daki hücre işlerine detjob.cancel(force=True). status()'a cell_jobs. server.py: get_update_status yanıtında cell_jobs (canlıda köprü status'tan); yeni araç `watch_cell(cell, project=None, session=None)` (canlıda köprü open_cell_tool(mode="watch"); dosya kipinde proje salt okunur yüklenip Updater.make_context + engine.watch(ctx, job)); yeni salt okunur `tail_cell_log(cell, lines=80, source="tool|engine")`; gui_command'e `open_cell_tool` (cell, mode); cancel_update(force) canlıda stop_update{force}. prompts_tr.py ve docs/MIMARI_PLAN.md'ye ek.
- polymesher MCP: jobs.py::start kind=="mesh" işlerinde job.json'a schema, tool, title, owner, steps; `<cwd>/.detjob/active.json` işaretçisi iş klasörünü gösterir. runner.py: runner.json'a `watch: {"role":"main","log": log.txt}`. server.py: `open_gui(..., watch_job: Optional[str])` → DETJOB_WATCH; start_mesh_job ipucuna "open_gui(path=<cfg klasörü>, watch_job=…) ile canlı izleyin". gui_launcher.py: durum()'a watching. tune_mesh kapsam dışı.

## 8. Dosya listesi ve ajan bölümü
Aşama 1: A — detjob (§2 imzaları sabit; B/C/D beklemeden kodlayabilir).
Aşama 2 (paralel; kümeler kesişmez):
| Ajan | Dosyalar |
|---|---|
| A — ortak + MiHAD çekirdeği | Yeni: workbench/core/detjob.py, celljobs.py, cellworker.py, scripts/sync_detjob.py, conftest.py (kök), tests/detjob_fakes/fake_tool.py, tests/test_detjob.py, tests/test_detjob_vendored.py, tests/test_celljobs.py. Değişen: workbench/core/update.py, workbench/__main__.py, workbench/engines/base.py, mesh_polymesher.py, solution_oscar.py, solution_oscar_private.py, docs/SPEC_NOTES.md. Kopyalar (yalnız eşitleme betiğiyle): bilesenler/polymesher/pmgui/detjob.py, bilesenler/oscar/GUI/foamstudio/core/detjob.py |
| B — polyMesher GUI | Yeni: bilesenler/polymesher/pmgui/job_watch.py, bilesenler/polymesher/tests/test_job_watch.py, tests/pmgui_gercek_izleme.py (vtk yoksa atlanır). Değişen: bilesenler/polymesher/polymesher_gui.py |
| C — FoamStudio | Yeni: foamstudio/core/replay.py, bilesenler/oscar/GUI/tests/test_detached_runner.py, test_replay.py, gui_watch.py (pyqtgraph/pyvista yoksa atlanır). Değişen: foamstudio/core/runner.py, foamstudio/ui/mainwindow.py, foamstudio/app.py, gerekiyorsa foamstudio/ui/plots.py |
| D — MiHAD arayüzü + MCP | Değişen: workbench/ui/controller.py, mainwindow.py, schematic.py, mcp_bridge.py; mcp_servers/workbench/workbench_mcp/{server,jobs,worker,wbcore,livemode,prompts_tr}.py, mcp_servers/workbench/docs/MIMARI_PLAN.md; mcp_servers/polymesher/polymesher_mcp/{jobs,runner,server,gui_launcher}.py. Yeni testler: tests/test_ui_watch.py, mcp_servers/workbench/tests/test_cell_jobs.py, mcp_servers/polymesher/tests/test_detjob_pointer.py |
B ve C yalnız detjob API'sine (§2.3) bağlı; D, A'nın §3.1/§3.3/§3.5 imzalarına; A gelene dek sahte nesnelerle test eder.
Aşama 3 (A + D): uçtan uca tests/test_canli_izleme_e2e.py ve tam takım.

## 9. Kabul testleri (sahte süreçlerle)
`tests/detjob_fakes/fake_tool.py` (A; herkes kullanır): `--mesh <cfg>` gecikmeli [1]..[7], [STAGE], [BL], [TETQ], [POLYQ], RESULT: satırları; asgari foamCase/constant/polyMesh; --delay, --fail. `--solver -case <dir>`: OpenFOAM benzeri Time =, Solving for …, forceCoeffs … write:, ExecutionTime; foamstudio.stop görünce writeNow yazıp 0 ile çıkar; --ignore-stop; zaman dizinleri yazar. `--spawn-child`: torun süreç.
**A**: 1) start_chain → başlatan os._exit ile ölür → iş sürer, exit.json done, log tam. 2) LogFollower: eşzamanlı yazma; yarım satır yok; cp1254 baytları; kırpılınca reset. 3) cancel(force=False)+stop_file: sahte çözücü 0 ile çıkar, cancelled; --ignore-stop + grace_s=1: ağaç ölür; cancel(force=True): torun dahil ≤ 5 sn. 4) Koşucu öldürülür → lost; reap çocuğu öldürür, exit.json yazar; pid yeniden kullanımı ctime ile reddedilir. 5) Aynı çapada ikinci start → JobBusy; find_active(parents=1); prune. 6) polymesher_mcp düzeni get() ile okunur. 7) Kopya aynılığı. 8) celljobs (MTAGWB_DETACH=1, sahte exe'li gerçek PolyMesherEngine ve OscarSolutionEngine): update_cell sonucu süreç içi eng.update ile aynı; iptal → INTERRUPTED; detach() → PENDING, iş sürüyor; yeni Project.load + adopt_running → PENDING → UP_TO_DATE; MiHAD kapalıyken biten iş doğrudan uygulanır; input_key farklıysa uygulanmaz. 9) Mevcut takım değişmeden geçer.
**B** (QT_API=pyqt5, offscreen; job_watch + sahte ev sahibi): 1) kendi işi: başlat → satırlar BLLog/aşama listesine → detach() → iş sürüyor → yeni DetachedProc(from_start=True) → geçmiş+canlı → finished(0) → on_done("volume") tam çıktıyla bir kez; ikinci açılışta yeniden çağrılmaz. 2) kapalıyken biten kendi işi: açılışta on_done bir kez; fingerprint farkında "güncel değil". 3) dış iş: salt izleme; on_done ÇAĞRILMAZ; result_dir görüntüleme çağrısı. 4) kill() → cancel.request force=true; detach() → cancel.request YOK. 5) JobScanner sonradan başlayan işi ≤ 3 sn'de bildirir. 6) vtk varsa gerçek pencere. 7) mevcut test_bl_log.py, test_run_log.py, test_revisions.py geçer.
**C** (PySide6, offscreen): 1) submit_detached (sahte decomposePar + sahte çözücü): sinyal sırası QProcess kipiyle aynı; detach() sonrası iş sürer; yeni attach(from_start=True) tüm satırları baştan verir, sonra canlı. 2) replay: yarıda kesilip yeniden okunan logdan kurulan kalıntı ve rapor/forceCoeffs değerleri kesintisiz okunanla birebir; start_iteration kayması doğru. 3) request_stop() → foamstudio.stop, çözücü 0 ile çıkar; ikinci kill() → ağaç ölür. 4) Dış iş (watch.phase prepare → solver → post): solver gelmeden satır ayrıştırılmaz; bitiş yalnız exit.json'da. 5) pyqtgraph/pyvista varsa gerçek pencere. 6) mevcut test_parallel_jobs.py, test_completion_notice.py, test_convergence_stop.py geçer.
**D**: 1) edit_cell: etkin iş varken eng.edit ÇAĞRILMAZ, eng.watch çağrılır; gui_ready beklenir; iş yokken eski davranış (test_ui_edit_launch.py aynen geçer). 2) Meşgulken closeEvent "arka planda sürdür" → iş canlı, hücre PENDING; yeni MainWindow + open_project → kendiliğinden benimseme, bitişte UP_TO_DATE. 3) stop() iki kademe. 4) Köprü: open_cell_tool; status.cell_jobs; test_ui_mcp_bridge.py aynen geçer. 5) workbench MCP: dosya kipi update → get_update_status.cell_jobs dolu; cancel_update(force=true) sonrası yetim yok; watch_cell iki kipte; tail_cell_log. 6) polymesher MCP: start_mesh_job sonrası <cfg_dir>/.detjob/active.json var ve find_active(cfg_dir) running görür; test_jobs.py aynen geçer.
**Uçtan uca (Aşama 3)**: sahte exe'lerle MiHAD (offscreen) → Ağ hücresi güncelle → watch sahte "GUI" betiğini açar (DETJOB_WATCH ile JobFollower çalıştırıp satırları dosyaya yazar) → kapat → iş sürer → yeniden aç → geçmiş+canlı satır sayısı = log satır sayısı → bitiş → UP_TO_DATE. Aynısı Çözüm hücresi için.

## 10. Riskler, kapsam dışı, Windows doğrulaması
Riskler: MS-MPI ağaç sonlandırma (önce foamstudio.stop, sonra ağaç, sonra doğrulanmış imaj+vaka yolu ikinci tur); breakaway reddi (survives_parent_exit=false uyarısı); büyük log yeniden oynatma (dilimli pompa); bayat sonuç benimseme (input_key yol damgaları); benimseme sonrası kaydetmeden çıkış (idempotent yeniden uygulama); iki izleyici aynı anda durdurma (idempotent; collected.json kilit altında); duraklatma geri yükleme sınırlı; bulutta vtk/pyqtgraph yok; arşiv/sıfırlama: .detjob/ klasörlerinin .wbpz'ye girmesi A tarafından denetlenmeli, reset_cell etkin işte önce durdurma sorulmalı.
Kapsam dışı: Geometri/Kurulum/Sonuç hücreleri, Swirler, persistCAD; MiHAD ölünce zincirin kalan hücrelerinin sürmesi; dp0 dışı DP ve DX benimsenmesi; tune_mesh izleme; OSCAR Private FoamStudio kopyası; oturum kapatma; HPC kuyruğu; izleme penceresinden ayar kaydetme.
Windows doğrulama: (1) Ağ hücresi güncelle → çift tıkla → izleme kipi → kapat → polyMesher.exe sürüyor → yeniden aç → geçmiş+canlı → bitince ağ görüntülenir, hücre yeşil. (2) Aynısı MCP'den update + watch_cell; MiHAD kapalıyken dosya kipinde. (3) Koşu sırasında MiHAD'i "Arka planda sürdür ve çık" → aç → ⧗ → ✓. (4) polyMesher GUI tek başına "Hacim Ağını Üret" → kapat/aç → bitişte yerine alınır; kapalıyken biten koşu açılışta işlenir. (5) Çözüm hücresi paralel: çift tıkla → FoamStudio kalıntı/rapor/forceCoeffs baştan dolu ve canlı; kapat/aç; Interrupt ≤ 1 iterasyonda durur, mpiexec ve çözücüler kapanır; ikinci basış zorla. (6) FoamStudio Calculate (seri/paralel) → kapat → mpiexec sürüyor → aç → devam → sonuç zamanı yüklenir. (7) MCP sunucusu kapanınca iş sürüyor mu (survives_parent_exit), konsol penceresi çıkmıyor mu. (8) Türkçe yol, cp1254 çıktı. (9) polymesher MCP start_mesh_job → open_gui(path=<cfg klasörü>) → GUI kendiliğinden izliyor. (10) Uzun koşuda log takibinde PermissionError yok.

## B sapmaları
- import_geometry, kendi ayrık işi etkin ya da toplanmamışken `.pm_stage` yerine `.pm_stage_import` kullanır (`self._stage_name`; `job_watch.stage_in_use`): yeniden açılışta load_project → içe aktarma işin sahnesini silmesin. İçe aktarma bitince STAGE_DIR'e döner.
- Açılıştaki bağlanma load_project içinde değil, JobScanner üzerinden (pencere boşken: içe aktarma + _restore_results bittikten sonra; ilk tarama singleShot(0), sonra 1,5 sn).
- `win._watch_info` = {job_id, own, state, title, owner, job_dir}; iş bitince son durumla kalır, "İzlemeyi bırak" ile None. İzleme şeridi yalnız dış işlerde görünür.
- Kendi işinin iptali onaysız (eski davranış); dış işte onay → cancel(force=True). Dışarıdan iptal edilen kendi işi iptal yolundan geçer (on_done yok, sahne temizlenir).
- Kapatışta survives_parent_exit=false ise kapatma onayı sorulur. `POLYMESHER_DETACH=0` ayrık koşuyu kapatır (QProcess); başlatma hatasında QProcess'e düşülür.

## C sapmaları
- FoamRunner ek sinyaller: `note(str)` (dış engine işinin log.txt satırları; çözücü ayrıştırıcısına girmez), `watch_changed(dict)`, `state_changed(str)`, `replay_finished()`; ek özellikler `detached`, `replaying`, `det_job`, `last_detached`, `poll_detached()`. `attach(job, from_start=True, *, jobs=None, collect_by=None, replay=None)`: `collect_by` verilirse bitişte işleyiciler çalıştıktan sonra `mark_collected` (kendi işi; bir kez).
- Dış engine işinde çözücü logu (watch.log, phase=solver) runner içindeki ayrı bir `LogFollower` ile izlenir (detjob JobFollower engine işinde yalnız log.txt'yi veriyor); faz değişiminde önceki çözücü logu önce boşaltılır.
- Adım çıkış kodu: ara adımlar 0 (sonraki adım başladıysa), son adım exit.json `rc`; error/lost'ta rc yoksa -1.
- `_start_solver` → `_submit_solver_jobs`: varsayılan ayrık; `FOAMSTUDIO_DETACH=0` ya da detjob içe aktarılamazsa QProcess. JobBusy'de çözücü başlatılmaz, tarayıcı mevcut işi izlemeye alır. Diğer başlatıcılar başarısız olursa uyarı + QProcess yedeği.
- Dış işte faz iletileri: "Preparing: <phase>", post için "Finishing: post", çözücüde "Solver running: <solver>". İzleme sırasında Calculate kapalı; Interrupt onay sorar → request_stop; ikinci basış kill(force).
- closeEvent kabulünde 1,5 sn'lik iş tarayıcısı durdurulur (kapalı pencerelerin yeniden bağlanmasını önler). Duraklatılmış ayrık iş kapatılırken de yalnız ayrılır (çözücü duraklı kalır); yeniden bağlanmada logdaki OSCAR_PAUSED/RESUMED işaretleri duraklama durumunu geri yükler.
- app.py: `DETJOB_WATCH` varsa başlatıcı penceresi atlanır; vaka açıldıktan sonra `MainWindow.watch_job_dir(dir)` (vaka açık değilse watch.case_dir açılır).
- plots.py değişmedi (grafikler zaten 400 ms'de toplu çiziliyor).
- Ortam: bulut venv'ine pyqtgraph, pyvista, pyvistaqt, h5py kuruldu (FoamStudio taban çizgisi 107 test bunlarla toplanabiliyor; gui_watch.py gerçek pencere testi bunlarla çalıştı).

## D sapmaları
- `ProjectController.stop(*_, force=False)`: sinyal argümanı yok sayılır; `force=True` doğrudan zorla. Ek yardımcılar: `cell_job`, `active_cell_job`, `open_watchers`, `cell_jobs(include_finished=False)` (+ `stalled`, `cancel_requested` alanları).
- `_adopt_running_jobs` yalnız etkin işleri ya da bitmiş (done/error) + hücre güncel değil + girdi anahtarı eşit işleri benimsetir (her açılışta boş "izleniyor" koşusu olmasın).
- Köprü `status`'a `open_watchers` da eklendi; `open_cell_tool` yanıtı `{cell, mode, opened, waiting_ready, pending_update, job?}`, açılamazsa `rule`.
- `tail_cell_log` RO araç listesinde `list_design_data`'dan sonra (`RO_TOOLS = TOOL_NAMES[:14]`); `watch_cell` sonda. Toplam 35 araç.
- polymesher MCP: işaretçi `<cfg klasörü>/.detjob/lock` altında yazılır; çapada başka uygulamanın etkin işi varsa `lock_conflict`. `open_gui(path=<klasör>)` klasördeki active.json'u izler; `watch_job` iş kimliği ya da iş klasörü.
- Not (risk): "Arka planda sürdür ve çık"tan sonra proje KAYDEDİLMEZSE üst hücre çıktıları diskte eski kalır, girdi anahtarı tutmaz ve iş yeniden açılışta benimsenmez (uyarı günlüğe düşer). Uçtan uca test kaydederek kapatır.

## Denetim düzeltmeleri (mimar-denetçi)
- detjob: nazik iptalden SONRA başlayan `post` adımı aynı nazik istekle öldürülmez (`_run_step(after_soft=True)`; yalnız zorla iptal durdurur). İkinci tur temizlik (`kill_matching`): tam imaj adı + tam vaka yolu (yol sınırı: `case1` ↔ `case10` eşleşmez) + başlangıç zamanı doğrulanmış süreç; PowerShell süreç listesi UTF-8.
- MiHAD kapanış: "Arka planda sürdür ve çık" projeyi kendiliğinden kaydeder (kayıt başarısızsa kapanmaz); Adsız projede seçenek sunulmaz (nedeni iletişimde). Ayrık iş yokken çıkış zorla durdurur (süreç içi araç yetim kalmasın). `controller.detach()` sıradaki güncellemeleri temizler.
- `Project.reset_cell`: hücre dizininde etkin ayrık iş varken reddedilir. `Project.save` (Farklı Kaydet) `.detjob/` kopyalamaz.
- `OscarSolutionEngine.update`: vakada FoamStudio'nun kendi ayrık hesabı sürüyorsa reddedilir (`_copy_case` silmesin).
- `Updater.adopt_running` başında `reset_events()`. Hücre işçisi: MiHAD kullanıcı site-packages kullanıyorsa işçiye taşınır (`ctx.json: site_dirs`).
- FoamStudio: kendi çözücü adımının nazik durdurma süresi 120 → 1800 sn (`FoamRunner.STOP_GRACE_S`; QProcess kipi sınırsız bekliyordu); `meta.pause_file` yalnız düz `oscar-pause-*` adı. polyMesher GUI: `meta.stage` yalnız bilinen iki ad; `--detjob-run` kancası. workbench MCP `tail_cell_log`: araç logu yalnız hücre dizini altından.

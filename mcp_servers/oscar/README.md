# OSCAR (MiHAD çözücü) MCP sunucusu

Bu sunucu, MiHAD CFD / FoamStudio arayüzündeki menü işlevlerini ve modelleri Claude Code, Codex ve opencode gibi yapay zekâ istemcilerine açar. Vaka kurma, ağ içe aktarma, model ve sınır koşulu düzenleme, FGM tablosu üretme, çözücüyü arka planda çalıştırma, sonuçları okuma ve **koşan işlerin loglarından debug raporu çıkarma** bu sunucudan yapılabilir.

Sunucu FoamStudio'nun Qt'siz çekirdeğini (varsayılan etkin çözücü MiHAD Corrected: `bilesenler/mihad_corrected/GUI/foamstudio/core`) doğrudan kullanır. Bu yüzden MCP ile yazılan vaka, GUI'nin yazdığıyla aynıdır ve GUI'de açılabilir.

## Kurulum

Depo kökünden:

```bat
mcp_servers\oscar\kur_windows.bat hepsi
```

Komutlar polyMesher sunucusuyla aynıdır: `kur_windows.bat` (yalnız bağımlılık + selftest), `claude`, `codex`, `codex-global`, `opencode`, `hepsi`. Yapılandırma dosyaları birleştirilir ve önce `.bak` yedeği alınır.

Elle başlatma:

```
<repo>\.venv\Scripts\python.exe -I <repo>\mcp_servers\oscar\run_oscar_mcp.py --repo <repo>
```

Sınamak için `--selftest` ekleyin. Selftest; depo, foamstudio importu, OpenFOAM çalışma zamanı (sürüm, uygulama sayısı, MPI, FGM çözücüleri), mcp sürümü ve çalışma klasörünü kontrol eder.

Kök `.gitignore` dosyasına `gitignore_ekleri.txt` içindeki satırlar eklenmiştir (`.oscar_mcp/`, `.oscar_debug/`).

## Ayarlar

| Argüman | Ortam değişkeni | Varsayılan |
|---|---|---|
| `--repo` | `OSCAR_MCP_REPO` | betiğin bulunduğu depo |
| `--gui-dir` | `OSCAR_MCP_GUI_DIR` | `bilesenler/mihad_corrected/GUI` (emekli çözücülerin kopyası da verilebilir) |
| `--foam-root` | `OSCAR_MCP_FOAM_ROOT`, `FOAMSTUDIO_FOAM_ROOT` | `bilesenler/mihad_corrected/openfoam` |
| `--fgm-python` | `OSCAR_MCP_FGM_PYTHON` | Cantera'lı Python, otomatik aranır |
| `--work-dir` | `OSCAR_MCP_WORK_DIR` | `<repo>/calisma_mcp/oscar` |
| `--state-dir` | `OSCAR_MCP_STATE_DIR` | `<repo>/.oscar_mcp` |
| `--allow-root PATH[:rw]` | `OSCAR_MCP_ROOTS` | ek klasörler (varsayılan salt okunur) |
| | `OSCAR_MCP_MAX_WAIT` | `wait_job` tek çağrı bekleme sınırı, 50 s |

## Güvenlik

- Depo salt okunurdur. Yazma yalnızca çalışma klasöründe ve `:rw` ile açılan köklerde yapılır. `bilesenler/` ve durum klasörü her zaman yazmaya kapalıdır.
- Kabuk komutu çalıştırılmaz. `run_utility` yalnızca izin listesindeki OpenFOAM araçlarını çalıştırır (checkMesh, renumberMesh, decomposePar, reconstructPar, foamToVTK, setFields, topoSet, transformPoints, ...).
- `initialize` ve sonuç silen işlemler `discard_results=true` ister.
- Her araç çağrısı `.oscar_mcp/trace.jsonl` dosyasına yazılır (araç, kısaltılmış argümanlar, süre, hata).

## Araçlar

| Grup | Araçlar |
|---|---|
| Bilgi | `server_info`, `list_models`, `list_docs`, `read_doc` |
| Vaka | `list_cases`, `open_case`, `create_case`, `copy_case`, `import_mesh` (OpenFOAM, Fluent .msh 2B/3B, Gmsh, I-DEAS, STAR, blockMesh) |
| Kurulum | `read_setup`, `edit_setup`, `apply_recommended_controls`, `check_case`, `preview_files`, `write_case`, `initialize`, `patch_region` |
| FGM | `fgm_status`, `fgm_table_job` (fgm / pdf / both / prepare) |
| Çalıştırma | `start_solver_job` (seri ya da paralel, restart), `run_utility`, `get_job`, `wait_job`, `tail_job_log`, `cancel_job`, `list_jobs` |
| Sonuç | `get_residuals`, `get_reports`, `field_stats`, `list_times` |
| Debug | `set_debug_mode`, `diagnose_debug`, `read_debug_report`, `debug_bundle` |
| GUI | `open_gui` |

`edit_setup` yol sözdizimi: `models.energy`, `boundaries[inlet].vel_mag`, `models.dpm.injections[j1].x`, `solution.under_relaxation.p`. Seçenekler `list_models` ile ve `oscar://models` kaynağından okunur. Geçersiz seçenek reddedilir (`force=true` ile geçilebilir).

İşler FoamStudio'nun ayrık iş altyapısıyla (`<vaka>/.detjob/`) çalışır. Sunucu ya da istemci kapansa da iş sürer ve GUI aynı işi görür. Durdurma önce `foamstudio.stop` dosyasıyla nazikçe yapılır (çözücü son zamanı yazar).

İstemciler için iki hazır istem vardır: `diagnose_solver` (koşan/biten işi debug eder) ve `new_fgm_case` (FGM vakasını uçtan uca kurar).

## Debug modu

GUI'de **Solution → Autosave → Debug** grubundan, MCP'de `set_debug_mode` ile seçilir. Ayar `run.debug_level` olarak vakaya kaydedilir.

| Seviye | Ne ekler |
|---|---|
| `off` | Hiçbir şey. Rapor yalnızca çöken işlerde yazılır. |
| `on` | `FOAM_SIGFPE`, `FOAM_ABORT` (kayan nokta hatasında yığın izi), `fieldMinMax` (konumlu), `solverInfo`, geçici çözümde `CourantNo` fonksiyon nesneleri. |
| `full` | `on` + `FOAM_SETNAN` (başlatılmamış bellek NaN olur), `DebugSwitches { FGMThermo 1; }`, her N iterasyonda anlık görüntü yazma (son K tanesi tutulur). |

İş bittiğinde (MCP'de `collect`, GUI'de çözücü bitince) rapor yazılır:

- `<vaka>/OSCAR_debug.json` (şema `oscar.debug/1`) ve `<vaka>/OSCAR_debug.md`
- arşiv: `<vaka>/.oscar_debug/` (son 20 rapor)

Rapor bölümleri: `ozet`, `durum` (calisiyor, bitti, yakinsadi, coktu, iraksadi, takildi, iptal), `bulgular` (öncelik sırasıyla; kanıt satırı ve öneriyle), `plan` (en çok 3 değişiklik), `artiklar`, `alanlar` (min/max ve konum), `hatalar`, `uyarilar`, `cokme` (sinyal, yığın izi, çıkış kodu), `is` (adımlar), `kurulum`, `log` (ilk hata çevresi ve son satırlar).

Tanınan hatalar arasında: FGM basınç toleransı ve tablo dışı sorgular, duvar sıcaklığı ters çevirme, NaN, sıvı/püskürtme hataları, tutuşma yok, doğrusal çözücü maxIter, eksik dosya, bilinmeyen tip, Windows NTSTATUS çıkış kodları (erişim ihlali, yığın taşması, DLL bulunamadı), ıraksama, durağanlaşma, sınırlama (bounding), Courant ve süreklilik hataları bulunur. Kurulum kontrolleri; önerilenden yüksek gevşetme katsayıları, hibrit püskürtmede adım başına 1'den az parsel ve `c=0` ile tutuşmasız başlangıç gibi durumları da işaretler.

Komut satırından da üretilebilir:

```
python -m foamstudio.core.debugreport <vaka_klasoru>
```

## Testler

```
cd mcp_servers/oscar && python -m pytest -q tests
cd bilesenler/oscar/GUI && QT_QPA_PLATFORM=offscreen python -m pytest -q tests/test_debug_report.py
```

Testler gerçek OpenFOAM gerektirmez: `tests/fake_foam.py` sahte çözücü ve araçlar sağlar (normal, ıraksayan, FGM hatası veren ve yavaş modlar). Gerçek Windows çalışma zamanı ile deneme henüz yapılmamıştır.

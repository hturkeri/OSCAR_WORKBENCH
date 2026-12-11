"""Türkçe metinler: sunucu talimatı, araç açıklamaları ve istemler. `mcp` içe aktarmaz."""

INSTRUCTIONS_TR = """\
OSCAR (MiHAD çözücü, arayüz adı MiHAD CFD / FoamStudio) MCP sunucusu: OpenFOAM v2106 tabanlı OSCAR çözücülerini \
(simpleFoam, pimpleFoam, buoyant*, rho*, FGM yanma çözücüleri simpleSprayFGMFOAM, sprayFGMFoam, reactingFGMFoam, \
chtMultiRegion*FGM*) arayüzün tüm menü işlevleriyle sürer ve koşan/biten işleri log üzerinden debug eder. \
Araç adları İngilizce, açıklamalar ve çıktılar Türkçedir.

TEMEL İŞ AKIŞI
1. server_info (çalışma zamanı, FGM çözücüleri, MPI, izinli kökler). list_models ile tüm model/alan/seçenekleri görün.
2. Vaka: create_case (yeni ya da şablondan) veya copy_case (örnekler salt okunur) -> import_mesh (iş) -> open_case.
3. Kurulum (arayüzdeki Physics/Solution menüleri): read_setup -> edit_setup (yol tabanlı; dry_run ile önizleme) -> \
check_case -> preview_files. FGM: fgm_status, fgm_table_job(kind=both) ile Cantera flamelet + PDF tablo.
4. Hesaplama UZUN sürer ve ayrık iştir: start_solver_job hemen job_id döner; İŞ BİTENE KADAR wait_job çağırın \
(her çağrı en çok max_wait_sec bekler, finished=false ise yeniden çağırın). İş MiHAD CFD arayüzünde de izlenebilir \
(vaka açılınca "Watching ...").
5. Sonuç: get_residuals, get_reports, field_stats, list_times; paralel koşuda run_utility(app=reconstructPar).

DEBUG
- set_debug_mode(level=on|full) bir sonraki koşuda çözücüye debug kipini açar: her iterasyonda alan min/max değerleri ve \
YERLERİ (fieldMinMax), FOAM_SIGFPE/FOAM_ABORT yığın izi; full ayrıca FOAM_SETNAN, FGMThermo debug ve ıraksamadan önceki \
son K ara sonucu tutan halka (snapshot_every/snapshot_keep). start_solver_job(debug=...) aynı şeyi o koşu için yapar.
- diagnose_debug: koşan ya da biten işin (arayüzden başlatılmış olsa da) loglarını, iş kaydını ve kurulumu tarar; \
öncelikli bulgular (oncelik 1 kritik, 2 önemli, 3 bilgi), kanıt satırları, olası nedenler ve araç+argümanlı öneriler \
ile bir plan döndürür; <vaka>/OSCAR_debug.json ve OSCAR_debug.md yazar. read_debug_report kaydedilmiş raporun bir \
bölümünü okur. debug_bundle paylaşmak için zip üretir.
- Önerileri uygulamadan önce kullanıcıya özetleyin; aynı anda 1-3 değişiklik yapın, sonra yeniden koşup diagnose_debug \
ile karşılaştırın.

KURALLAR
- Yollar mutlak ya da çalışma klasörüne göredir; izinli köklerin dışına çıkılamaz. bilesenler/ salt okunurdur.
- Bir vakada aynı anda tek iş çalışır (arayüzün işleri dahil). cancel_job nazik durdurur (çözücü yazar ve durur); \
force=true süreç ağacını öldürür.
- initialize mevcut sonuçları siler: discard_results=true ile açıkça onaylanmalıdır.
- Hiçbir araç kullanıcı dosyası silmez (initialize'ın sonuç temizliği hariç, onayla).
"""

TOOL_DESC = {
    "server_info": "Sunucu, foamstudio ve OSCAR/OpenFOAM çalışma zamanı durumu: sürüm, FGM çözücüleri, MPI, uygulamalar, "
                   "izinli kökler, Cantera'lı Python, uyarılar. Oturum başında bir kez çağırın.",
    "list_models": "Tüm kurulum bölümleri, alanları, türleri, varsayılanları ve geçerli seçenekleri (arayüzün General, Models "
                   "(Viscous, Energy, Species/FGM, Discrete Phase, Spark Ignition), Materials, Cell Zones, Boundary "
                   "Conditions, Methods, Controls, Residuals, Report Definitions, Initialization, Run Calculation, "
                   "Surfaces menüleri), FGM çözücü tablosu ve edit_setup yol sözdizimi. section ile daraltın.",
    "list_cases": "Örnek ve çalışma vakalarını listeler (OSCAR eğitim vakaları, ornekler/, çalışma klasörü): foamstudio.json, "
                  "ağ, son zaman ve son iş durumu.",
    "open_case": "Vakayı açar ve özetler (File > Open): ağ (hücre, yamalar), türetilmiş çözücü, alanlar, zamanlar, "
                 "debug kipi. foamstudio.json yoksa ağdan varsayılan kurulum gösterilir (kaydedilmez).",
    "create_case": "Yeni vaka klasörü (File > New Case). template_case ile başka vakanın kurulumunu, mesh_dir ile bir "
                   "polyMesh'i kopyalar; sınırlar ağdan türetilir. Yalnız yazılabilir köklerde.",
    "copy_case": "Vakayı (örneği) yazılabilir bir klasöre kopyalar; varsayılan olarak sonuçlar (zaman>0, processor*, "
                 "postProcessing) kopyalanmaz.",
    "import_mesh": "Ağ içe aktarır (File > Import > Mesh): kind=openfoam (polyMesh kopyası), fluent (.msh; 2B ise "
                   "thickness), gmsh, ideas, star, blockmesh. scale (ör. 0.001 mm->m) transformPoints ekler; ardından "
                   "renumberMesh ve checkMesh. İştir: wait_job; bitince sınırlar foamstudio.json'a işlenir.",
    "read_setup": "Kurulumu okur (section: general, models, models.viscous, models.fgm, models.dpm, models.ignition, "
                  "materials, cell_zones, boundaries, boundaries[inlet], methods, controls, residuals, reports, init, run, "
                  "surfaces). Türetilmiş çözücü ve alanlar da döner.",
    "edit_setup": "Kurulumu değiştirir. changes={yol: değer} ve/veya ops=[{op:set|add|remove, path, value|name}]. Yol "
                  "örnekleri: 'models.viscous.model', 'boundaries[inlet].vel_mag', 'models.dpm.injections[j1].mass_flow'. "
                  "Tür ve seçenek doğrulanır (force=true ile seçenek dışı). dry_run=true kaydetmeden sonucu, çözücü "
                  "değişimini ve denetim mesajlarını gösterir. foamstudio.json.bak yedeği alınır.",
    "apply_recommended_controls": "Seçili çözücü için önerilen gevşetme katsayılarını uygular (FGM kararlı: p .3, U/k/h/Z "
                                  ".5, rho .7).",
    "check_case": "Check Case: kurulum hataları/uyarıları, FGM denetimi, çalışma zamanı (çözücü kurulu mu, MPI), ve debug "
                  "bilgi tabanından kurulum önerileri (gevşetme, parsel sayısı, tutuşma, non-ortho).",
    "preview_files": "Preview Case Files: yazılacak system/constant/0 sözlüklerinin metni (diske yazmadan). files ile "
                     "daraltın (ör. ['controlDict','fvSolution']).",
    "write_case": "Kurulumu vakaya yazar (system/, constant/, başlatılmamışsa 0/).",
    "initialize": "Initialize: başlangıç alanlarını yazar (standart; hibrit seçiliyse potentialFoam işi başlatır). Mevcut "
                  "sonuçları siler: discard_results=true gerekir.",
    "patch_region": "Patch: bir bölgeye (box/sphere/cylinder) alan değeri yazar (setFields işi). FGM'de C=1 ile tutuşturma.",
    "fgm_status": "FGM manifold/PDF tablo durumu, tablo basıncı, T aralığı, türler, çözücü için hazırlık gerekip gerekmediği.",
    "fgm_table_job": "FGM motoru işi (Species > FGM): kind=fgm (Cantera flamelet), pdf (PDF tablo), both, prepare "
                     "(constant/fgmTable). Dakikalar sürebilir: wait_job.",
    "start_solver_job": "Calculate: kurulumu yazar, gerekirse başlatır ve FGM tablosunu hazırlar, çözücüyü (paralelde "
                        "decomposePar + mpiexec) ayrık iş olarak başlatır. iterations / time_steps / cores / debug "
                        "(off|on|full) bu koşu için kurulumu değiştirir. Hemen job_id döner; wait_job ile bekleyin.",
    "run_utility": "İzinli OpenFOAM yardımcılarını çalıştırır (checkMesh, decomposePar, reconstructPar, renumberMesh, "
                   "transformPoints, foamToVTK, potentialFoam, setFields, postProcess, topoSet, createPatch, ...). İştir.",
    "get_job": "İşin durumu ve hızlı ilerleme (aşama, son zaman/iterasyon, son artıklar, Courant, ölümcül hata). Bitmiş "
               "sunucu işinin son işlemleri (sınırlar, iterasyon sayısı, debug raporu) burada bir kez yapılır.",
    "wait_job": "İş bitene kadar en çok max_wait_sec bekler; finished=false ise yeniden çağırın. include_diagnosis=true "
                "bittiğinde debug özetini de ekler.",
    "tail_job_log": "İş adımı logunun son satırları (step: ad ya da sıra; grep: düzenli ifade, ör. 'FATAL|bounding|Courant').",
    "cancel_job": "İşi durdurur: nazik (çözücü yazar ve durur) ya da force=true (süreç ağacı öldürülür). Arayüzün işi de "
                  "durdurulabilir; önce kullanıcıya sorun.",
    "list_jobs": "Sunucunun ya da bir vakanın (case_dir) işleri.",
    "get_residuals": "Solver logundan artık geçmişi (seyreltilmiş), Courant ve yakınsama bilgisi.",
    "get_reports": "Rapor tanımlarının (function object) postProcessing çıktılarının son değerleri.",
    "field_stats": "Bir zaman klasöründeki ascii alanların min/max/ortalama ve sonlu olmayan değer sayısı.",
    "list_times": "Zaman klasörleri ve işlemci klasörleri.",
    "set_debug_mode": "Debug kipini kaydeder: off | on | full (+ full için snapshot_every, snapshot_keep). Bir sonraki "
                      "start_solver_job ve arayüzün Calculate'i uygular.",
    "diagnose_debug": "Koşan ya da biten işin debug raporunu üretir: durum, özet, bulgular (oncelik, kod, kanıt, olası "
                      "nedenler, araçlı öneriler), plan, artık eğilimleri, alan uç değerleri ve yerleri, çökme yığını, "
                      "hata çevresi. OSCAR_debug.json/.md yazar. job ya da case_dir (son iş) ya da log_paths.",
    "read_debug_report": "Kaydedilmiş OSCAR_debug.json raporunun bir bölümü: summary, findings, plan, residuals, fields, "
                         "errors, warnings, crash, job, setup, log, raw_json. Rapor yoksa ya da eskiyse refresh=true.",
    "debug_bundle": "Paylaşım/inceleme paketi (zip): kurulum sözlükleri, foamstudio.json, logların sonu, iş kayıtları, "
                    "debug raporu, ortam özeti. Çalışma klasörüne yazılır.",
    "list_docs": "OSCAR / FGM belgeleri (README, VALIDATION, HYBRID_SPRAY, C_EQUATION_AUDIT, ...).",
    "read_doc": "Bir belgeyi (ya da bir bölümünü) okur.",
    "open_gui": "MiHAD CFD (FoamStudio) arayüzünü bilgisayarda ayrı süreç olarak açar; isteğe bağlı vaka ile. Koşan iş "
                "arayüzde izlenir.",
}

DIAGNOSE_PROMPT = """\
OSCAR vakası {case_dir} için debug:
1. diagnose_debug(case_dir="{case_dir}") çağır; durum ve öncelik 1-2 bulguları oku.
2. Kanıt yetersizse tail_job_log(grep="FATAL|Floating|bounding|Courant|min\\\\(|max\\\\(") ve get_residuals ile ayrıntıya bak.
3. Debug kipi kapalıysa ve sorun çözücü içindeyse set_debug_mode(level="on") öner (alan min/max yerleri, yığın izi).
4. Planı kullanıcıya en çok 3 değişiklik olarak özetle; onaylanınca edit_setup / apply_recommended_controls uygula,
   start_solver_job ile kısa (ör. 50 iterasyon) bir deneme koş, diagnose_debug ile önce/sonra karşılaştır.
"""

NEW_FGM_CASE_PROMPT = """\
Yeni FGM yanma vakası ({case_dir}):
1. server_info: FGM çözücüleri ve Cantera'lı Python var mı?
2. create_case + import_mesh; open_case ile yamaları gör.
3. edit_setup: models.energy=true, models.species=fgm, models.fgm.* (mechanism, fuel, oxidizer, sıcaklıklar), sınırlar
   (mixture_fraction, temperature), gerekiyorsa models.dpm ve enjeksiyonlar. list_models(section="models.fgm") seçenekleri verir.
4. fgm_table_job(kind="both") -> wait_job; fgm_status ile tablo basıncını ve T aralığını kontrol et.
5. apply_recommended_controls, check_case, start_solver_job(debug="on", iterations=50) -> wait_job -> diagnose_debug.
"""

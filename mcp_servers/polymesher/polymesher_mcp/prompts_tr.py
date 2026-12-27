"""Türkçe metinler: sunucu talimatı, araç açıklamaları ve 3 istem (prompt) gövdesi. `mcp` içe aktarmaz."""

INSTRUCTIONS_TR = """\
polyMesher MCP sunucusu: STEP geometrisinden OpenFOAM/Fluent poligonal (poly) hacim ağı üretir, cfg dosyalarını doğrular/düzenler, \
çalışan işleri izler ve sonuç kalitesini yorumlar. Araç adları İngilizce, açıklamalar ve çıktı metinleri Türkçedir.
Hacim ağı üretimi varsayılan olarak OTOMATİK AYAR İYİLEŞTİRME ile yapılır (start_mesh_job auto_tune=true ya da tune_mesh): polyMesher koşar, log okunur, kalite ayarları tur tur iyileştirilir; arayüz açıksa (open_gui) turlar arayüzde eş zamanlı koşar ve konsola yazılır. Arayüzde tek bir adımı elle tetiklemek için gui_command kullanın.

TEMEL İŞ AKIŞI
1. server_info: yolları, sınırları ve polyMesher sürümünü görün. list_cases / prepare_case ile hazır örneği çalışma klasörüne kopyalayabilirsiniz \
(örnekler ve bilesenler/ klasörü salt okunurdur; ağlamadan önce mutlaka kopyalayın).
2. Yeni vaka: inspect_geometry(step_path) -> suggest_patches -> create_cfg -> validate_cfg. Mevcut cfg: read_cfg / edit_cfg / validate_cfg. \
Bir cfg anahtarının anlamı için cfg_key_reference, ayrıntılı belge için list_docs / read_doc.
3. Ağ üretimi UZUN sürer (dakikalar-saatler) ve arka plan işidir: start_mesh_job hemen döner ve bir job_id verir. Sonra İŞ BİTENE KADAR \
wait_job(job_id) çağırmaya devam edin: her çağrı en çok max_wait_sec (varsayılan 50 sn) bekler ve `finished` alanı false ise yeniden çağrılmalıdır. \
Kısa aralıklarla get_job ile sorgulamayın; wait_job ilerleme bildirimi gönderir. Ayrıntı için tail_job_log (filter="stages"|"errors"), \
iptal için cancel_job, geçmiş için list_jobs.
4. İş bitince: get_mesh_result (karar, aşamalar, kalite, sınır tabakası; kötü hücre varsa yerlerini veren `tani` bloğu), gerekirse \
check_mesh_quality (tanı dosyası varsa kötü hücre / yüz yerleri hemen döner; ayrıntılı ölçütler bir iştir, beklenirse get_job_result ile \
alınır), iki koşuyu karşılaştırmak için compare_runs.
5. Başarısızlık/kalite sorununda: önce hatayı (tail_job_log filter="errors") ve başarısız aşamayı okuyun, cfg_key_reference ile ilgili anahtarı bulun, \
edit_cfg ile en çok 1-3 değişiklik yapın, diff_cfg ile yüzey ağını geçersiz kılıp kılmadığına bakın, yeniden başlatın.

TAM DEBUG RAPORU (ağ sorunlarını okumak ve çözüm planı yapmak için)
- polyMesher `debug on|full` açıkken her hesaplama adımını raporlar: ekrana yazılan her satır geçen süre ve aşama adıyla polyMesher_debug.log'a, aşama zaman çizelgesi / hatalar / uyarılar / etiket sayıları / zamanlayıcılar polyMesher_debug.json'a yazılır. Ağ değişmez.
- Açmak için: start_mesh_job(..., debug="full") (tek koşu, otomatik ayar kapalı) ya da arayüzde Hacim Ağı > "Debug raporu" (gui_command action="set_debug", target="full"). Komut satırında `polyMesher --debug case.cfg` ya da ortamda PM_DEBUG=full.
- Okumak için: diagnose_debug(job_id | case_dir | path) önce (bulgular + sıralı plan), sonra kanıt için read_debug_report(section="log", stage=..., tag=..., grep=...). Arayüz koşularının raporu <çalışma klasörü>/debug/polyMesher_debug_{yuzey,hacim}.json içindedir; gui_snapshot alanı `debug_raporu` yolu verir.

ARAYÜZÜ CANLI İZLEME
- Açık her polyMesher arayüzü (elle ya da open_gui ile açılmış) yaptığı değişiklikleri saniyede bir yayınlar: ayar değişikliği (yol, eski, yeni), görev geçişi, görev durumu, iş başladı/bitti (RESULT ve debug raporu), hata, konsol satırları. gui_sessions ile açık arayüzleri, gui_snapshot ile anlık durumu (bütün ayarlar + bir sonraki koşunun cfg önizlemesi), gui_watch(since_seq=..., wait_sec=...) ile yeni olayları alın; dönen `next_seq` değerini sonraki çağrıya verin. Claude Code'da sürekli izlemek için arka planda: `python mcp_servers/polymesher/run_polymesher_mcp.py --canli --takip`.

KURALLAR
- Aynı anda en fazla max_jobs iş çalışır (genelde 1); fazlası reddedilir. Çıktı klasörü çalışan başka bir işle çakışamaz.
- Yollar mutlak ya da çalışma klasörüne göreli olabilir; izin verilen köklerin dışına çıkılamaz. Yazma yalnız çalışma klasöründe (ve ek yazılabilir köklerde) yapılır.
- Hiçbir araç kullanıcı dosyası silmez. cancel_job yalnız sunucunun başlattığı işi durdurur.
- start_mesh_job iş parçacığı sayısını sunucu sınırına çeker (ağı değiştirmez); kullanılan cfg `cfg_used` alanında görünür.
- Hata mesajları Türkçedir ve ne yapılacağını söyler; aynı çağrıyı değiştirmeden tekrarlamayın.
- Büyük çıktılar kırpılır (`truncated: true`); daha az öğe isteyin (limit, max_faces, lines) ya da bölüm/filtre kullanın.
"""

# ----------------------------------------------------------------------------------------------- araç açıklamaları
TOOL_DESC = {
    "server_info": (
        "Sunucunun ve polyMesher'in durumunu verir: sürümler, depo/çalışma/durum klasörleri, izinli kökler (yazılabilir mi), sınırlar "
        "(max_jobs, max_threads, max_wait_sec, sync_budget_sec), çalışan iş sayısı ve uyarılar. Oturumun başında bir kez çağırın; "
        "yol hatası ya da 'exe bulunamadı' durumlarında da bakın."),
    "inspect_geometry": (
        "STEP geometrisini polyMesher ile yüzlerine ayırıp özetler: sınır kutusu, hacimler, yüz listesi (tür, alan, merkez, STEP adı), "
        "önerilen minSize/maxSize. Birbirine değen katılar varsa `region_suggestion` her katının akışkan mı "
        "katı mı olduğunu nedeniyle önerir; `region` satırlarını kullanıcı onaylamadan yazmayın. Sonuç önbelleğe alınır (aynı dosya için ikinci çağrı anında döner). Yeni bir vakaya başlarken ilk adım; "
        "ardından suggest_patches. face_identities_path verirseniz yüz adları eşleştirilir. Tesselasyon wait_sec içinde bitmezse "
        "`pending_job_id` döner: wait_job(pending_job_id) ile bekleyip aynı aracı yeniden çağırın."),
    "suggest_patches": (
        "inspect_geometry sonucundan cfg için `patch` satırları önerir: 'label' kipinde STEP yüz adlarına, 'faces' kipinde yüz "
        "numaralarına göre. Çıktıdaki `patches` listesini doğrudan create_cfg(patches=...) içine verin. Önce inspect_geometry "
        "çalıştırılmış olmalıdır. Atanmayan yüzler varsayılan 'walls' yamasına düşer."),
    "cfg_key_reference": (
        "polyMesher cfg anahtarlarının kataloğu: sözdizimi, varsayılan, geçerli değerler, kategori ve etkisi (yüzey+hacim / hacim), "
        "Türkçe ipucu ve belge metni. Bir anahtarın ne yaptığını ya da bir sorunu çözecek anahtarı bulmak için kullanın "
        "(query='non-ortho', keys=['maxNonOrtho'], category='layers'). Metinler ~600 karaktere kırpılır; tamamı için full_text=true."),
    "read_cfg": (
        "Bir cfg dosyasını okur ve yapılandırılmış döndürür: ham metin, satırlar, anahtar-değer özeti, yamalar, katman profili, "
        "periyodikler ve cfg'nin işaret ettiği dosyalar (geometry, output vb.; var mı, izinli mi). Düzenlemeden önce çağırın."),
    "validate_cfg": (
        "cfg'yi polyMesher'in readConfig kurallarına göre doğrular (cfg_path VEYA cfg_text verin): hatalar, uyarılar, notlar ve iş "
        "başlatılırken uygulanacak iş parçacığı sınırı değişiklikleri. `ok=false` ise start_mesh_job reddeder. Eksik geometri dosyası "
        "'input_missing' hatasıdır."),
    "create_cfg": (
        "Sıfırdan cfg dosyası yazar (varsayılan Workbench şablonu): geometri, yamalar (suggest_patches çıktısı), katman/boyut parametreleri "
        "(params: minSize, maxSize, layers_n, layers_growth, ...), çıktı klasörü. Var olan dosyanın üzerine yazmaz (overwrite=true gerekir). "
        "Yalnız çalışma klasörüne yazar. Sonucu otomatik doğrular; ardından start_mesh_job."),
    "edit_cfg": (
        "Var olan cfg'de anahtar değiştirir/ekler/siler (set, remove, append); yorumlar ve sıra korunur, eski dosya <cfg>.bak olarak "
        "yedeklenir. Önce dry_run=true ile değişikliği görebilirsiniz. `layers_n/layers_growth/...` anahtarları layers satırına işlenir. "
        "Salt okunur örnekleri düzenleyemezsiniz; önce prepare_case."),
    "diff_cfg": (
        "İki cfg'yi karşılaştırır (a, b: cfg yolu, job_id ya da çalıştırma kaydı polyMesher_kayit.json yolu). Eklenen/kaldırılan/değişen "
        "anahtarları ve hangilerinin yüzey ağını ya da hacim ağını geçersiz kıldığını söyler (`surface_reusable`). İki koşuyu karşılaştırırken "
        "ya da bir düzenlemenin maliyetini görmek için kullanın."),
    "start_mesh_job": (
        "cfg ile ağ üretimini ARKA PLANDA başlatır ve hemen job_id döndürür (iş dakikalar-saatler sürebilir). Bu çağrıdan sonra iş bitene "
        "kadar wait_job(job_id) çağırmayı sürdürün; bitince get_mesh_result. Başlatmadan önce cfg doğrulanır (hata varsa reddedilir), "
        "dosya yolları denetlenir, iş parçacığı sayısı sunucu sınırına çekilir, çıktı yolları çalışan işlerle çakışmıyor mu bakılır. "
        "mode='surface' yalnız yüzey ağını üretir (hızlı ön kontrol); surface_reuse ile kayıtlı yüzey ağı yeniden kullanılabilir. "
        "Aynı anda en fazla max_jobs iş çalışır. HACİM AĞINDA VARSAYILAN OLARAK OTOMATİK AYAR İYİLEŞTİRME AÇIKTIR (auto_tune): temel "
        "koşu yapılır, logdaki teşhise göre yalnız ağ kalitesi ayarları (maxVolumeRatio, volumeSizeScale, faceTetPolish, smoothTarget, "
        "smoothPerturb) tur tur denenir, iyileşmeyen geri alınır; en iyi ayarlar <ad>.ayarli.cfg olarak yazılır ve en iyi ağ cfg'nin "
        "çıktı yollarına konur. Arayüz açıksa turlar arayüzde eş zamanlı koşar. Tek koşu için auto_tune=false. "
        "debug='on'|'full' TAM DEBUG RAPORUNU açar (PM_DEBUG; tek koşu, otomatik ayar kapalı): bitince diagnose_debug(job_id) ile okuyun."),
    "get_job": (
        "Bir işin anlık durumu: state (running/done/error/cancelled/lost), karar (verdict), güncel aşama, ilerleme (0-1), aşama tablosu, "
        "hatalar, uyarılar ve logun son satırları. Bekleme için wait_job'u tercih edin; get_job tek seferlik anlık görüntüdür."),
    "wait_job": (
        "Bir işin bitmesini bekler (en çok timeout_sec; sunucu bunu max_wait_sec ile sınırlar) ve durumunu döndürür. `finished=false` ise "
        "iş sürüyordur: AYNI job_id ile yeniden çağırın; `finished=true` olunca get_mesh_result / get_job_result ile devam edin. Bekleme sırasında "
        "aşama ve ilerleme bildirimi gönderir. start_mesh_job -> wait_job döngüsü ağ üretiminin standart yoludur."),
    "tail_job_log": (
        "İşin ham logundan satır döndürür. filter: all | stages ([STAGE] satırları) | tags (makine etiketli satırlar) | errors | warnings; "
        "contains: düz metin arama (regex değil). from_line ile ileri doğru sayfalanır (`next_from_line`). Başarısız bir işte önce "
        "filter='errors', sonra filter='stages' ile bakın."),
    "cancel_job": (
        "Çalışan bir işi iptal eder (süreç ağacı sonlandırılır; ara çıktılar silinmez). Biten işlerde etkisizdir. Yalnız bu sunucunun "
        "başlattığı işler iptal edilir."),
    "list_jobs": (
        "Bilinen işleri (en yeniden eskiye) listeler: job_id, tür, durum, karar, süre, cfg. state/kind ile süzülür. Unutulan bir job_id'yi "
        "bulmak ya da çalışan işi görmek için kullanın."),
    "get_mesh_result": (
        "Bitmiş (ya da süren) bir ağ işinin ayrıntılı sonucu: karar, aşama süreleri, ağ boyutu, kalite (non-ortho, skewness, OQ, ihlaller), "
        "sınır tabakası özeti, uyarılar/hatalar, çalıştırma kaydı. job_id verin; sunucunun başlatmadığı bir koşu için case_dir (+ log_path) verin. "
        "include ile bölüm seçilir (stages, quality, bl, records, warnings, planar, volratio, surface, polymesh_check). Vaka klasöründe "
        "polyMesher'in yazdığı polymesher_tani.json varsa (sınır dışı hücre / yüz ya da OQ < 0,1 hücre olan koşu) sonuçta kısa bir "
        "`tani` bloğu da gelir: `sayilar` (küme başına eleman sayısı), `kumeler[]` (ad, sayi, kutu min/max, tur_sayilari "
        "katman / gecis / cekirdek, en kötü 3 kayıt: hücre no, merkez, değer, tür, katman, sütun). Kötü hücrelerin YERİ için "
        "önce buna bakın; blok yoksa (eski polyMesher, temiz ağ, diagSets off) anahtar hiç gelmez."),
    "run_check_mesh": (
        "OpenFOAM checkMesh'i (MiHAD CFD / OSCAR çalışma zamanı) bir vakada çalıştırır ve özetler: ağ boyutu, temel ölçütler "
        "(non-ortho, skewness, determinant, interpolasyon ağırlığı, içbükey açı, en kısa kenar), hata (***) ve uyarı (*) satırları, "
        "başarısız denetim sayısı, yazılan hücre/yüz kümeleri ve 'mesh_ok'. case_path system/controlDict ve constant/polyMesh içeren "
        "bir OpenFOAM vakası olmalı (polyMesher foamCase ya da MiHAD CFD kurulum vakası). Vakaya log.checkMesh ve "
        "constant/polyMesh/sets yazar (ağın kendisi değişmez). Varsayılan argümanlar: -allGeometry -allTopology. Ayrı bir iştir: "
        "wait_sec içinde bitmezse pending_job_id döner; wait_job + get_job_result ile alın."),
    "check_mesh_quality": (
        "Bir OpenFOAM polyMesh'in kötü hücre / yüz yerlerini ve kalite ölçütlerini verir. Sonuçtaki `source` hangi yolun kullanıldığını "
        "söyler. source='auto' (varsayılan): vaka klasöründe polyMesher'in yazdığı polymesher_tani.json varsa ve metrics / patches / "
        "bl_patch / independent_audit verilmediyse sonuç doğrudan o dosyadan gelir (`source: tani_json`; ağ yeniden okunmaz, hemen "
        "döner): `tani.sayilar`, `tani.kumeler[]` (kotuHucreler, nonOrthoHucreler, carpikHucreler, gecersizHucreler, dusukOQHucreler, "
        "nonOrthoYuzler, carpikYuzler, gecersizYuzler; her biri sayi, kutu, tur_sayilari ve en kötü worst_n ≤ 10 kayıt: merkez, değer, "
        "tür katman / gecis / cekirdek, katman, sütun). Dosya yoksa ya da hesap gerektiren bir parametre verildiyse ölçütler hesaplanır "
        "(`source: computed`; özet, histogram, en kötü hücreler; isteğe bağlı bağımsız denetim): ayrı bir worker işi olarak çalışır, "
        "wait_sec içinde bitmezse `pending_job_id` döner; wait_job ile bekleyip sonucu get_job_result(job_id) ile alın (numpy gerekir). "
        "source='compute' hesabı zorlar, source='tani' yalnız dosyayı okur (yoksa hata)."),
    "check_yplus": (
        "Enhanced wall treatment (EWT) için ilk hücre yüksekliği h1 ve y+. İki kullanım: (1) ağdan önce tahmin: speed_m_s + length_m "
        "(duct: hidrolik çap, plate: hücum kenarından uzaklık) ve gaz (temperature_K + pressure_Pa = hava, ya da rho_kg_m3 + mu_Pa_s) "
        "verilir; hedef y+ için h1 ve katman sayısı hemen döner. (2) case_path verilirse biten ağda duvar duvar gerçek h1 dağılımı "
        "ölçülür; vakada çözüm varsa y+ çözücünün yPlus alanından okunur, Re_y < 200 bölgesindeki hücre sayısı ve bir sonraki ağ "
        "için h1 (h1_next_um) verilir. y+ hücre merkezine aittir: h1 = 2 y+ nu / u_tau. Uzun sürerse pending_job_id döner "
        "(wait_job + get_job_result). Vakaya hiçbir şey yazmaz."),
    "get_job_result": (
        "Biten bir işin sonucu: ağ işi için MeshResult, check_mesh_quality/compare_runs(deep) için worker sonucu, geometri işi için özet. "
        "İş sürüyorsa hata verir; önce wait_job."),
    "compare_runs": (
        "İki koşuyu karşılaştırır (a, b: job_id ya da vaka klasörü): karar, hücre sayısı, süre, aşama süreleri, kalite farkları, "
        "sınır tabakası farkları ve cfg farkı; aynı geometri mi (sha256). deep=true ayrıca ayrıntılı ölçüt karşılaştırması için worker "
        "işi başlatır (deep_job_id; wait_job + get_job_result)."),
    "list_cases": (
        "Hazır vakaları listeler: örnekler (ornek/), kabul vakaları ve çalışma klasöründeki vakalar; cfg'ler, geometri var mı, "
        "son sonuç. Başlangıç noktası seçmek için. Örnekler salt okunurdur: prepare_case ile kopyalayın."),
    "prepare_case": (
        "Bir cfg'yi (yol ya da list_cases vaka adı) ve okuduğu dosyaları (geometri, boiBody, surfaceLoad, face_identities...) çalışma "
        "klasöründe <dest_name> altına kopyalar. Hedef varsa reddeder. Kopyalanamayanlar `missing` içinde döner. Ağlamadan önce "
        "örnekler için zorunlu adımdır."),
    "list_docs": (
        "polyMesher belgelerini listeler (docs/*.md, DERLEME.txt, SURUM_NOTLARI_v*.txt): ad, başlık, boyut. Adı read_doc'a verin."),
    "read_doc": (
        "Bir belgeyi okur (name: list_docs adı). section='...' ile başlığı bu metni içeren bölüm döner; max_chars ile kırpılır. "
        "Sürüm notları için name='latest'."),
    "open_gui": (
        "polyMesher masaüstü arayüzünü (PyQt5, polymesher_gui.py) kullanıcının bilgisayarında ayrı bir süreç olarak açar. "
        "İsteğe bağlı `path`: açılacak .step / .stp / .scdoc geometri ya da polyMesher proje .json dosyası (izin verilen köklerde). "
        "`task` verilirse açılıştan sonra o iş akışı görevi seçilir (import, zones, periodic, local, surface, layers, volume). "
        "Kullanıcı arayüzü görmek ya da ağı GUI'de incelemek istediğinde kullanın; ağ üretimi için start_mesh_job kullanın."),
    "tune_mesh": (
        "Logdan otomatik ayar iyileştirme işini başlatır (arka planda iş; wait_job ile izleyin). Temel koşu + en çok "
        "max_iterations-1 tur; her turda logdaki teşhise göre TEK bir ağ kalitesi ayarı denenir (hacim geçişi: maxVolumeRatio, "
        "volumeSizeScale; non-ortho/çarpıklık/OQ: faceTetPolish, smoothTarget, smoothPerturb), puan iyileşmezse geri alınır. "
        "Geometri, yamalar, periyodik ve katman tanımı değiştirilmez. backend: auto (arayüz açıksa arayüzde, değilse arka planda) | "
        "gui | headless. Bitince get_mesh_result(job_id) en iyi turu, get_job_result(job_id) bütün turları ve ayarlı cfg yolunu verir."),
    "gui_command": (
        "open_gui ile açılmış polyMesher arayüzünü uzaktan sürer; yapılanlar arayüzde EŞ ZAMANLI görünür. Eylemler: "
        "status (seçili görev, görev durumları, meşgul mü, konsol logunun sonu `log_tail`, son koşular `runs` ve log dosyaları, son hata); "
        "select_task + task (ör. surface = 'Yüzey Ağını Üret'); list_controls (+task: o görevin düğmeleri, etkin mi, ipucu); "
        "click + target (+task): düğmeye basar (yazısı ya da erişilebilir adıyla, ör. target='Ayarları Güncelle', task='layers'; "
        "pasifse nedeni döner; dönüşte konsola düşen yeni satırlar `console_new`); load_project + path; load_cfg + cfg_path (cfg'deki geometri, yamalar, periyodik, boyutlar, "
        "katmanlar arayüz projesine yüklenir; geometri içe aktarılır); generate_surface / generate_volume (arayüzün kendi düğmesiyle aynı "
        "iş: konsol, görev durumu ve 3B görünüm güncellenir); cancel; wait (iş bitene kadar bekler). wait_sec>0 ile eylemden sonra iş "
        "bitene kadar (en çok max_wait_sec) beklenir. Arayüz açıkken ağ üretimini bu yoldan yapın ki kullanıcı ilerlemeyi arayüzde görsün: "
        "load_cfg -> (wait) -> generate_surface/generate_volume -> wait döngüsü -> get_mesh_result(log_path=runs[-1].log_path, "
        "case_dir=runs[-1].workdir). set_debug + target ('off'|'on'|'full'): Hacim Ağı panelindeki 'Debug raporu' seçimini değiştirir "
        "(sonraki yüzey/hacim koşuları debug raporu yazar)."),
    "read_debug_report": (
        "polyMesher TAM DEBUG raporunu okur (polyMesher_debug.json + .log). Kaynak: job_id (debug ile başlatılmış iş), case_dir (altında "
        "polyMesher_debug*.json aranır; en yenisi) ya da path (.json/.log). section: summary (durum, aşama tablosu, en yavaş aşamalar, tepe bellek, "
        "gruplanmış hata/uyarılar, etiket sayıları) | stages | errors | warnings (stage ile süzülür) | tags (+tag: o etiketin son satırları) | "
        "timers (öz süreye göre) | log (ham satırlar; stage / tag / grep(regex) / lines / start_line ile süzülür) | cfg | raw_json. "
        "Önce diagnose_debug, kanıt için section='log'."),
    "diagnose_debug": (
        "Debug raporundan kural tabanlı TEŞHİS ve ÇÖZÜM PLANI üretir: başarısız/çöken aşama, hata desenleri (yüz yok, kesişim, bellek, "
        "geçersiz eleman, sınır kurtarma), kalite sınırı ihlalleri (logdan non-ortho/skewness), geçersiz ağ, yavaş aşama, tepe bellek, "
        "otomatik onarımlar. Her bulgu: öncelik (1 kritik), aşama, kanıt satırları, öneriler; `plan` sıralı adımlardır. Kaynak read_debug_report "
        "ile aynı (job_id | case_dir | path). Planı kullanıcıya sunun; cfg değişikliğini onaysız yazmayın."),
    "gui_sessions": (
        "Bilgisayarda açık polyMesher arayüzlerini listeler (canlı yayını olanlar; elle açılmış olanlar da): pid, görev, meşgul mü, proje, "
        "geometri, son olay numarası. include_closed=true kapanmış oturumları da verir."),
    "gui_snapshot": (
        "Bir polyMesher arayüzünün anlık durumu (pid verilmezse en son güncellenen): seçili görev, görev durumları, çalışan iş, proje, "
        "geometri ve yüz sayısı, seçili yüzler, BÜTÜN proje ayarları (zones, sizing, layers, volume, periodics, local), bir sonraki hacim "
        "koşusunun cfg önizlemesi (cfg_onizleme), son RESULT, son hata, debug raporu yolları, konsolun son satırları ve şu anki `seq`. "
        "Kullanıcının arayüzde ne yaptığını anlamak için önce bunu, sonra gui_watch'u kullanın."),
    "gui_watch": (
        "Arayüzde kullanıcının yaptığı değişiklikleri CANLI izler: since_seq'ten sonraki olayları döndürür; yoksa en çok wait_sec "
        "(sunucu sınırı max_wait_sec) yeni olay bekler. Olay türleri: ayar (değişen ayar yolları eski->yeni), gorev, gorev_durumu, "
        "is_basladi, is_bitti (RESULT, ok, debug raporu), proje, geometri, secim, konsol (yeni satırlar; önemli olanlar ayrı), hata, "
        "oturum_kapandi. Dönen next_seq'i sonraki çağrıda since_seq olarak verin. types ile süzün. Her olayın tek satırlık Türkçe "
        "açıklaması `ozet` listesindedir."),
}

# ----------------------------------------------------------------------------------------------- istemler
def plan_from_debug_text(source: str) -> str:
    return f"""\
polyMesher koşusunun TAM DEBUG raporundan sorunu bulun ve çözüm planı yapın. Kaynak: {source}
(job_id ise job_id=..., klasörse case_dir=..., dosyaysa path=... olarak verin.)

1. diagnose_debug(...) çağırın: `bulgular` (öncelik 1 = kritik) ve `plan` alanlarını okuyun.
2. Her kritik bulgunun kanıtını ham satırlarla doğrulayın: read_debug_report(section="log", stage=<aşama>, grep=<anahtar kelime>) \
ve gerekirse section="tags", tag=<etiket> (ör. BL, TETQ, POLYQ, PLANAR, DUAL, TANI, AUTO-BL).
3. Kök nedeni tek cümleyle yazın (hangi aşama, hangi geometri bölgesi/yama, hangi ayar). cfg anahtarlarını cfg_key_reference ile doğrulayın.
4. En çok 3 cfg değişikliği içeren SIRALI bir plan sunun: her adımın nedeni, beklenen etkisi ve diff_cfg ile yüzey ağını geçersiz kılıp \
kılmadığı. Kullanıcı onaylamadan edit_cfg yazmayın.
5. Onay gelirse: edit_cfg -> start_mesh_job(debug="full", auto_tune=false) -> wait_job döngüsü -> diagnose_debug -> compare_runs.
"""


def diagnose_failed_mesh_text(job_id: str) -> str:
    return f"""\
polyMesher ağ işi '{job_id}' başarısız oldu ya da geçersiz ağ üretti. Nedenini bulun ve düzeltme önerin. Sırayla:

1. get_mesh_result(job_id="{job_id}") çağırın: `verdict`, `result_line`, `errors`, başarısız aşama (`stages` içinde state=failed) ve \
`write_failure_tr` alanlarını okuyun.
2. tail_job_log(job_id="{job_id}", filter="errors") ve tail_job_log(job_id="{job_id}", filter="stages") çağırın; hata satırının hangi aşamada \
çıktığını doğrulayın.
3. Başarısız aşamayı cfg anahtarlarına eşleyin: SURFACE/REGIONS -> boyutlandırma ve geometri temizliği (minSize, maxSize, surfaceCleanup, \
cadFeatures); BL -> katman anahtarları (layers, layerMethod, layerTerminateAngle, layerJunctionThinning); TET/TETREFINE -> tetAlgorithm, \
volumeSizeScale; POLYQUALITY/CHECK -> maxNonOrtho, maxSkewness, kalite iyileştirme anahtarları. Anahtarın anlamını cfg_key_reference(keys=[...]) ile, \
gerekirse read_doc ile doğrulayın.
4. EN ÇOK 3 edit_cfg değişikliği önerin (önce dry_run=true). Her biri için neden ve beklenen etkiyi yazın. Önerilen cfg ile mevcut cfg arasında \
diff_cfg çalıştırın ve hangi değişikliğin yüzey ağını geçersiz kıldığını (yeniden üretim maliyeti) belirtin.
5. Kullanıcı onaylamadan edit_cfg ile gerçek değişiklik yazmayın ve yeni işi başlatmayın; onay gelirse start_mesh_job -> wait_job döngüsünü izleyin \
ve compare_runs ile eski/yeni sonucu karşılaştırın.
"""


def improve_mesh_quality_text(job_id: str, target: str = "") -> str:
    hedef = target.strip() or "polyMesher kalite sınırlarının (maxNonOrtho, maxSkewness) altında, ihlalsiz ağ"
    return f"""\
polyMesher ağ işi '{job_id}' çalıştı ama kalite hedefi sağlanmadı. Hedef: {hedef}. Sırayla:

1. get_mesh_result(job_id="{job_id}", include=["quality","bl","stages","warnings","volratio","planar"]) ile ihlalleri okuyun: \
quality.violations (faces_above_non_ortho, faces_above_skewness, cells_below_limits), non_ortho_max, skewness_max, oq_min ve sınır tabakası \
(`bl.patches`: full/transition/no_layer, order_violations). Sonuçta `tani` bloğu varsa kötü hücrelerin yeri oradadır: \
`tani.kumeler[]` içinde kotuHucreler'in `kutu`su, `tur_sayilari` (katman / gecis / cekirdek) ve en kötü kayıtların merkez, katman, sütunu.
2. Daha çok kayıt için check_mesh_quality(case_path=<foam_case>) (tanı dosyası varsa hemen döner, küme başına en kötü 10 kayıt); ölçüt \
dağılımı gerekiyorsa check_mesh_quality(case_path=<foam_case>, metrics=["of_non_orthogonality","of_skewness","fluent_orthogonal_quality"]) \
çalıştırın; wait_job ile bekleyip get_job_result ile en kötü hücrelerin nerede toplandığına (yama, BL) bakın.
3. İhlal kaynağına göre aday anahtarları cfg_key_reference ile doğrulayıp (belge başvurusuyla) önerin: maxNonOrtho / maxSkewness (sınırlar), \
layerJunctionThinning (BL kavşak inceltmesi), volumeSizeScale (çekirdek boyutu), cadFeatures (keskin kenar koruması), katman sayısı/büyüme \
(layers_n, layers_growth). Her öneri için beklenen yönü ve riski (hücre sayısı, süre) belirtin.
4. Önerileri edit_cfg(dry_run=true) ile gösterin, diff_cfg ile yüzey ağını geçersiz kılıp kılmadıklarını söyleyin (surface_reuse='auto' kullanılabilir mi).
5. Onay sonrası yeni işi başlatın ve compare_runs(a="{job_id}", b=<yeni job_id>) ile iyileşmeyi sayısal olarak raporlayın.
"""


def new_case_from_step_text(step_path: str) -> str:
    return f"""\
'{step_path}' STEP dosyasından yeni bir polyMesher vakası kurun. Sırayla:

1. inspect_geometry(step_path="{step_path}") çağırın; sınır kutusu, hacim sayısı, yüz sayısı ve STEP yüz adlarının var olup olmadığına bakın. \
Zaman aşımı olursa `pending_job_id` ile wait_job çağırıp aracı yeniden çalıştırın.
2. suggest_patches(step_path="{step_path}") çağırın (yüz adı yoksa mode="faces"); önerilen yamaları ve `unmatched_names`/`unassigned_faces` \
uyarılarını kullanıcıya gösterin; yama türlerinden emin değilseniz sorun (inlet/outlet/wall).
3. create_cfg(path=<çalışma klasöründe .cfg>, geometry="{step_path}", patches=<öneriler>, params={{minSize, maxSize ...}}) çağırın; \
inspect_geometry'nin önerdiği boyutlardan başlayın. Dönen `validation` içindeki hata/uyarıları düzeltin (validate_cfg).
4. Önce hızlı ön kontrol: start_mesh_job(cfg_path=..., mode="surface") ve wait_job döngüsü; yüzey ağı sonucunu get_mesh_result ile kontrol edin.
5. Sorun yoksa start_mesh_job(cfg_path=..., mode="volume", surface_reuse="auto") ile hacim ağını başlatın, bitene kadar wait_job çağırın, \
sonra get_mesh_result ve gerekirse check_mesh_quality ile özetleyin.
"""

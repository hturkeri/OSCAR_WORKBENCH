"""Türkçe sunucu yönergesi, araç açıklamaları ve istem metinleri."""

INSTRUCTIONS_TR = """\
MiHAD (MTAG Workbench) proje şeması sunucusu. Sistem ekleme, hücre bağlama, ayarlar, parametreler, tasarım noktaları,
isterler, güncelleme ve kaydetme işlerini yapar.

Kipler:
- Canlı kip: MiHAD penceresi açıksa işlem o pencerede (GUI iş parçacığında) yürür; kullanıcı anında görür ve Ctrl+Z
  ile geri alır. Değişiklik diske YAZILMAZ (saved=false); kaydetmek için save_project.
- Dosya kipi: pencere yoksa sunucu .wbpj'yi yükler, işlemi uygular ve hemen kaydeder (saved=true).
- Hedef: project (.wbpj yolu; göreli yollar çalışma klasörüne göredir) ya da session (GUI pid). İkisi de verilmezse
  tek açık pencere kullanılır. Pencereler: list_sessions; açmak için open_workbench.

Kurallar:
1. Önce describe_project (detail="brief" ya da "normal") ile şemayı okuyun; şablonlar için list_templates.
2. Sistem harfleri (A, B, ...) silmede kayar. Kalıcı kimlikler: sistem sid (8 onaltılık), hücre cid ("sid:n").
   Her değiştirici yanıt `relettered` eşlemesi taşır; sonraki çağrılarda yeni harfleri ya da sid/cid kullanın.
3. Hücre başvurusu: "A2", "a2", cid, "A:mesh" (A sistemindeki ağ hücresi), "A#2" (A'nın 2. hücresi).
   Paylaşılan hücre sahibinin kimliğini taşır: A1, B ile paylaşılırsa B'de "A1(paylaşılan)" görünür ve "B:geometry"
   A1'e çözülür. Yeni sistemin kök hücresi (ör. Geometri) girdisizdir (unfulfilled): set_cell_settings ile dosya
   verin ya da bir kaynak bağlayın; validate_project ipucu gereken anahtarları söyler. Girdisiz hücreler update'te
   koşmaz.
4. Bağlamadan önce connection_options(cell=...) ile geçerli hedefleri ve bağ türünü (share/transfer/dx) görün;
   connect_cells kind="auto" GUI ile aynı sırayı dener. Paylaşım (share): hedef SİSTEM kaynağın hücresini ortak
   kullanır (aynı tip Geometri/Ağ/Kurulum); aktarım (transfer): kaynağın çıktısı hedef hücrenin girdisi olur.
   Yeni sistemi bağlı eklemek için add_system(share_from|transfer_from|feed_to). PARAMS -> DX hücresi bağı kind="dx"
   (DX şablonu eklenince kendiliğinden kurulur).
5. Çok adımlı kurulumda apply_operations kullanın: tek çağrı, atomik (hata olursa hiçbiri uygulanmaz), canlıda tek
   Ctrl+Z. Sistem üreten adımda args.as="geo" verip sonraki adımlarda "$geo" ve "$geo:mesh" yazın. Önce dry_run=true
   ile deneyebilirsiniz. Eylem listesi ve argümanları: workbench://actions kaynağı.
6. Güncelleme uzun iştir: update(...) bir update_id döndürür; get_update_status(update_id, wait_sec=40) çağrısını
   finished=true olana dek yineleyin. Durdurmak için cancel_update. Önce plan_update ile hangi hücrelerin koşacağını
   görebilirsiniz.
7. Sorun gidermede validate_project(deep=true), get_cell ve get_journal kullanın.
8. Hatalar Türkçe ileti + [kod] ile döner: busy (GUI meşgul, bekleyip yeniden deneyin), gui_modal (pencerede açık
   iletişim kutusu var; kullanıcıdan kapatmasını isteyin), gui_timeout (claimed=false ise güvenle yeniden deneyin;
   claimed=true ise önce describe_project ile doğrulayın), locked (proje başka işlemde/işte), rule (bağlantı/model
   kuralı; ileti gerekçeyi söyler), not_found, conflict, ambiguous, path_denied, path_readonly.
9. Python betiği/günlük çalıştırma aracı yoktur (bilinçli). Bileşen arayüzlerini (Düzenle) kullanıcı GUI'den açar.
10. Ağ ve Çözüm hücreleri ayrık işte koşar: MiHAD/MCP kapansa da iş sürer, yeniden açılınca sonuç hücreye alınır.
   Süren hücre işini izlemek için tail_cell_log(cell) (araç logu; source="engine" olay günlüğü) ya da watch_cell(cell)
   (polyMesher/FoamStudio izleme kipinde açılır, girdilere dokunmaz). get_update_status yanıtındaki cell_jobs süren
   hücre işlerini listeler. cancel_update önce nazik durdurur (çözücü yazıp durur); yanıt yoksa force=true.
"""

TOOL_DESC = {
    "server_info": "Sunucu sürümü, depo/çalışma/durum klasörleri, izinli kökler, sınırlar, açık MiHAD pencereleri, "
                   "çalışan güncelleme işleri, motor kipi (sahte/gerçek) ve uyarılar.",
    "list_templates": "Sistem şablonları (id, başlık, grup, hücre tipleri) ve bağlantı kuralları (hangi hücre tipi "
                      "hangisine veri aktarabilir, paylaşım/aktarım/dx bağ türleri). Etkin CFD çözücüsü MiHAD "
                      "Corrected'dır (fluid_flow_corrected, mihad_corrected); retired=true şablonlar yalnız eski "
                      "projelerde bulunur, add_system bunları reddeder.",
    "list_sessions": "Açık MiHAD pencereleri (canlı oturumlar): pid, proje yolu, kaydedilmemiş değişiklik (dirty), "
                     "meşgul (busy) ve yanıt vermiyor (stale) bilgisi.",
    "list_projects": "İzinli köklerde (ya da verilen klasörde) .wbpj projelerini arar: ad, yol, değişiklik zamanı, "
                     "canlı pencerede açık mı, çalışan güncelleme işi.",
    "describe_project": "Proje şeması: sistemler (harf, sid, şablon, başlık, konum, hücreler ve durumları), bağlar, "
                        "durum özeti; normal/full'de parametreler ve tasarım noktaları; full'de hücre ayrıntıları ve "
                        "günlük kuyruğu. Her işten önce çağırın.",
    "get_cell": "Tek hücre ayrıntısı: durum, ayarlar, çıktılar, parametreler, bağlar, üst/alt akış hücreleri; "
                "motorun açılabilir parametreleri (available_parameters) ve doğrulama uyarıları (validation).",
    "connection_options": "Bir hücrenin bağlanabileceği hedefler/kaynaklar ve bağ türleri (share/transfer, auto "
                          "seçimi), yeni sistem önerileri; ya da bir şablonun bırakılabileceği hücreler.",
    "validate_project": "Şema denetimi: eksik girdiler, başarısız hücreler, bağlanmamış DX, türetilmiş parametre "
                        "hataları vb. (kod, hücre, Türkçe ileti, ipucu). deep=true motor doğrulamasını da çalıştırır.",
    "get_update_status": "Güncelleme durumu: running/done/error/cancelled/lost, ilerleme, hücre durumları, günlük "
                         "kuyruğu, finished, cell_jobs (süren ayrık hücre işleri: hücre, araç, aşama, log). wait_sec "
                         "ile bitişi bekler (üst sınır WB_MCP_MAX_WAIT); finished=true olana dek yineleyin.",
    "get_journal": "Proje günlüğü (journal.py satırları): yapılan şema işlemlerinin Python karşılığı. tail=0 tümü.",
    "read_doc": "MiHAD belgeleri: KULLANIM, BAGLANTI_YONTEMLERI, ISTERLER, DX_IZLEME, SWIRLER_ENTEGRASYON, SPEC, "
                "README_MCP. name verilmezse liste.",
    "plan_update": "Bir güncellemenin hangi hücreleri hangi sırayla koşacağını ve hangilerinin neden atlanacağını "
                   "gösterir (hiçbir şey çalıştırmaz).",
    "list_design_data": "Parametreler, tasarım noktaları (değerleriyle), bir İsterler hücresinin kayıtları ya da bir "
                        "hücrenin açılabilir motor parametreleri.",
    "tail_cell_log": "Bir hücrenin ayrık işinin (Ağ: polyMesher, Çözüm: OpenFOAM/OSCAR) logunun son satırları; "
                     "source=tool araç logu (polyMesher.log, log.<çözücü>), source=engine motor/olay günlüğü. İş "
                     "durumu, aşaması ve log yolu da döner. Salt okunur; iş sürerken yineleyerek izleyin.",
    "open_workbench": "MiHAD penceresini açar (isteğe bağlı proje ile) ve köprü oturumunu bekler; proje zaten "
                      "açıksa o oturumu döndürür. Sonraki araçlar canlı kipte çalışır.",
    "create_project": "Boş .wbpj projesi oluşturup kaydeder (dosya kipi). open_in_gui=true ise MiHAD'de açar.",
    "add_system": "Şablondan sistem ekler. share_from (hücre: paylaşımlı yeni sistem), transfer_from (hücre: veri "
                  "aktarımlı yeni sistem) ya da feed_to (hücre: yeni sistem bu hücreyi besler, ör. swirler_designer "
                  "-> Geometri) en çok biri. pos verilmezse boş konum seçilir.",
    "connect_cells": "İki hücreyi bağlar. kind=auto GUI sırasını dener (aynı tip Geometri/Ağ/Kurulum önce paylaşım, "
                     "diğerleri aktarım); src='PARAMS' ile DX hücresine parametre bağı (kind=dx).",
    "disconnect": "Bağı kaldırır: link ('L3') ya da src+dst(+kind). Paylaşım bağında dst sistem başvurusudur; "
                  "parametre bağı için dst='PARAMS', kind='param'.",
    "delete_system": "Sistemi siler (hücre dizinleri dahil; geri al yalnız canlı kipte). Sonraki sistemlerin harfleri "
                     "kayar: yanıttaki relettered eşlemesine bakın.",
    "modify_system": "Sistem başlığını ve/veya konumunu değiştirir.",
    "duplicate_system": "Sistemi (ayarlarıyla) çoğaltır; isteğe bağlı başlık ve konum.",
    "replace_cell_source": "Değiştir: hücrenin girdisini dış veri sistemiyle değiştirir (ör. Geometri yerine STEP "
                           "dosyası). settings yeni sistemin hücresine uygulanır, ör. {\"file\": \"C:/.../x.step\"}.",
    "set_cell_settings": "Hücre ayarlarını günceller (birleştirerek; replace=true ise tümüyle değiştirir). Yol "
                         "değerleri denetlenmez (motor girdisidir). MiHAD CFD Çözüm hücresi: init_source = auto | self "
                         "| linked | none (başlangıç alanı: auto = bağlı çözüm hücresi varsa onun, yoksa bu hücrenin "
                         "önceki sonucu yeni ağa aktarılır; none = varsayılan başlangıç değerleri).",
    "reset_cell": "Hücreyi sıfırlar: çıktılar ve hücre dizini temizlenir, durum güncelleme gerekli olur.",
    "parameters": "Parametre işlemleri: op=expose (cell+key[+name,value,unit,direction]), unexpose (parameter), set "
                  "(parameter+value), add_derived (name+expression[+unit]), set_expression (parameter+expression), "
                  "rename (parameter+name). parameter: P-id ya da ad.",
    "design_points": "Tasarım noktası işlemleri: op=add (values{P-id|ad: değer}, name, retain), remove (name), "
                     "duplicate (name), set_value (name+parameter+value), set_retain (name+retain), set_current (name).",
    "requirements": "İsterler hücresi işlemleri: op=set (cell+id+fields), add (cell+fields), remove (cell+id), "
                    "replace_all (cell+records), report (cell[+out_dir]: HTML+CSV rapor).",
    "apply_operations": "Atomik toplu işlem: operations=[{\"action\": ..., \"args\": {...}}] (en çok 200; eylemler "
                        "workbench://actions). args.as takma adı sonraki adımlarda \"$ad\" ile kullanılır. Hata olursa "
                        "hiçbir şey uygulanmaz (atomic=true). dry_run=true önizler. Canlıda tek Ctrl+Z.",
    "auto_layout": "Sistemleri bağlantı derinliğine göre sütunlara dizer (GUI 'Otomatik yerleşim' ile aynı).",
    "update": "Güncelleme başlatır: scope=project|system|cell|design_points, target (system/cell için), "
              "design_points (adlar), include_dx. Uzun iştir: update_id döner; get_update_status ile izleyin. "
              "Canlıda GUI'de, dosya kipinde ayrık işçi süreçte koşar.",
    "cancel_update": "Güncellemeyi durdurur (update_id; yoksa hedefin son güncellemesi). Önce nazik: çözücü sonucu "
                     "yazıp durur. force=true: canlıda süreç ağacı hemen öldürülür; dosya kipinde 30 sn içinde "
                     "durmazsa işçi ve ayrık hücre işleri sonlandırılır.",
    "save_project": "Kaydet: canlıda pencerenin projesini (path verilirse farklı kaydet); dosya kipinde proje zaten "
                    "kayıtlıdır, path ile farklı kaydedilir (hedef varsa overwrite=true gerekir). archive_path ile .wbpz arşivi, journal_path (.py/.txt) "
                    "ile günlük dışa aktarılır.",
    "gui_command": "Yalnız canlı kip: status (cell_jobs dahil), undo, redo, fit_view, screenshot (path, "
                   "target=window|schematic), open_project (path, discard_changes), new_project (discard_changes), "
                   "log_message (text, level), open_cell_tool (cell, mode=auto|watch|edit: hücrenin bileşen "
                   "arayüzünü açar; iş sürüyorsa izleme kipinde).",
    "watch_cell": "Hücrede arka planda süren ayrık işi (Ağ/Çözüm) bileşen arayüzünde izleme kipinde açar: polyMesher "
                  "ya da FoamStudio logu, aşamaları, kalıntıları baştan ve canlı gösterir; girdilere dokunmaz. Canlı "
                  "kipte MiHAD penceresi açar; dosya kipinde sunucu açar. İş yoksa not_found; vaka hazırlanıyorsa "
                  "waiting_ready=true (yeniden çağırın).",
    "gui_sessions": "Canlı yayın yapan MiHAD pencereleri (pid, proje, kirli, meşgul, açık sekme, son seq). Her MiHAD "
                    "penceresi kullanıcının yaptığı değişiklikleri %LOCALAPPDATA%\\MiHAD\\Workbench\\canli altına yazar "
                    "(MIHAD_GUI_CANLI=0 kapatır).",
    "gui_snapshot": "Bir MiHAD penceresinin anlık durumu: proje, kirli, meşgul / süren iş, sekme, seçim, açık "
                    "iletişim kutusu, sistemler, bağlar, hücre durumları ve ayarları, parametreler, tasarım noktaları, "
                    "birimler, Mesajlar'ın sonu. Yanıttaki seq'i gui_watch'a verin.",
    "gui_watch": "Kullanıcının MiHAD arayüzünde yaptığı değişiklikleri olay olarak bekler ve verir (since_seq'ten "
                 "sonrası; en çok wait_sec): ayar (yol 'A2.maxSize', eski -> yeni), sema, hucre_durumu, parametre, "
                 "tasarim_noktasi, secim, sekme, iletisim, is_basladi / is_bitti, mesaj, hata, kaydedildi, mcp. "
                 "Pencereyi sürmek (tıklama, ayar, iletişim kutusu) için mihad-canli MCP sunucusu.",
}

DOCS = {
    "KULLANIM": "docs/KULLANIM.md",
    "BAGLANTI_YONTEMLERI": "docs/BAGLANTI_YONTEMLERI.md",
    "ISTERLER": "docs/ISTERLER.md",
    "DX_IZLEME": "docs/DX_IZLEME.md",
    "SWIRLER_ENTEGRASYON": "docs/SWIRLER_ENTEGRASYON.md",
    "SPEC": "docs/SPEC.md",
    "README_MCP": "mcp_servers/workbench/README.md",
}


def build_cfd_workflow_text(geometri_dosyasi: str, cozucu: str) -> str:
    tmpl = "mihad_corrected"       # etkin tek CFD çözücüsü
    solver = (cozucu or "").strip().lower()
    note = "" if solver in ("", tmpl, "mihad", "corrected") else \
        f"\nNot: '{cozucu}' istendi; etkin tek CFD çözücüsü MiHAD Corrected olduğundan akış onunla kurulur.\n"
    return f"""\
Amaç: '{geometri_dosyasi or '<geometri dosyası>'}' geometrisinden Geometri -> Ağ -> {tmpl} çözücü akışını kurmak.
{note}
1. describe_project(detail="brief") ile mevcut şemayı okuyun (boş değilse kullanıcıya sorun: yeni sistemler sağa
   eklenecek).
2. apply_operations ile tek atomik çağrıda kurun (önce dry_run=true deneyin):
   [
     {{"action": "add_system", "args": {{"template_id": "mesh", "title": "Ağ", "as": "mesh"}}}},
     {{"action": "add_system", "args": {{"template_id": "{tmpl}", "transfer_from": "$mesh:mesh", "as": "cfd"}}}}
   ]
   Geometri bir dosyaysa Geometri hücresini dış veriyle değiştirin:
     {{"action": "replace_cell_source", "args": {{"cell": "$mesh:geometry", "template_id": "external_data",
       "settings": {{"file": "{geometri_dosyasi or '<yol>'}"}}, "as": "ext"}}}}
   Tam akış tek sistemde isteniyorsa template_id="fluid_flow_corrected" yeterlidir.
3. validate_project ile eksikleri görün (unfulfilled hücreler için ipucundaki connection_options önerisini izleyin).
4. Gerekirse set_cell_settings ile ağ/kurulum ayarlarını verin (get_cell ile mevcut ayarları okuyun).
5. update(scope="project") -> get_update_status(update_id, wait_sec=40) döngüsü finished=true olana dek.
6. Canlı kipte save_project ile kaydedin; sonuçları get_cell(<Sonuçlar hücresi>) ile özetleyin.
"""


def diagnose_project_text(project: str) -> str:
    return f"""\
Amaç: '{project or '<proje>'}' projesindeki sorunları teşhis etmek.

1. describe_project(project, detail="normal") ve validate_project(project, deep=true).
2. Her error/warning için get_cell(cell, include=["settings","outputs","links","upstream"]) ile hücreye bakın;
   failed hücrelerde 'message' alanı motorun hata iletisidir.
3. get_journal(tail=40) ile son işlemleri ve get_update_status ile son güncellemenin günlüğünü okuyun.
4. Kullanıcıya en olası nedenleri ve en çok 3 düzeltme adımını (araç çağrılarıyla) önerin; onay almadan değiştirici
   araç çağırmayın.
"""


def parametric_study_text(parametreler: str) -> str:
    return f"""\
Amaç: parametrik çalışma — parametreler: {parametreler or '<ad=değerler>'}.

1. describe_project(detail="normal") ile mevcut parametreleri görün; yoksa list_design_data(what="available_parameters",
   cell=<hücre>) ile açılabilir motor parametrelerini bulun.
2. parameters(op="expose", cell=..., key=..., name=...) ile giriş/çıkış parametrelerini açın.
3. Her değer kümesi için design_points(op="add", values={{"P1": ...}}, name="DP1", retain=true).
4. plan_update(scope="design_points") ile kapsamı doğrulayın; update(scope="design_points") ->
   get_update_status(update_id, wait_sec=40) döngüsü.
5. list_design_data(what="design_points") ile sonuç tablosunu kullanıcıya sunun.
"""


def connect_systems_text(kaynak: str, hedef: str) -> str:
    return f"""\
Amaç: '{kaynak or '<kaynak hücre>'}' ile '{hedef or '<hedef hücre>'}' arasında doğru bağı kurmak.

1. connection_options(cell="{kaynak or '<kaynak>'}") -> as_source listesinde hedef var mı, hangi kinds ve auto?
   Yoksa 'blocked' gerekçesi için include_blocked=true.
2. Aynı tip Geometri/Ağ/Kurulum hücrelerinde paylaşım (share) veriyi ortak kullanır; aktarım (transfer) kopyalar.
   Kullanıcının amacına göre seçin; emin değilseniz kind="auto".
3. connect_cells(src, dst, kind) ve yanıttaki schematic/relettered alanlarını doğrulayın.
"""

"""Enable / disable rules of every command, in one place.

compute(ctx) maps each command key to (enabled, reason). The reason is shown in the tooltip / status tip of a
disabled control, so no control is disabled without an explanation and no control is enabled without a real
action behind it. ctx is a RuleContext snapshot filled by the main window."""
from dataclasses import dataclass

GEO = "Önce geometriyi içe aktarın (Geometriyi İçe Aktar görevi)."
BUSY = "Bir arka uç (backend) işi çalışıyor; bitmesini bekleyin veya İptal edin."
NO_JOB = "Çalışan bir iş yok."
NO_MODEL = "3B görünümde gösterilen bir model yok."
NO_SEL = "Önce 3B görünümde yüz seçin (tıklama; Ctrl+tıklama seçime ekler)."
NEXT_SLICE = "Bir sonraki dilimde etkinleşecek: kalite ölçümü ve ağ revizyonları (Dilim 2-3) henüz bağlanmadı."
FAULT_TOLERANT = ("Hataya dayanıklı ağ (Fault-tolerant Meshing) bu üründe desteklenmiyor: gerekli sarma (wrapping) "
                  "motoru yok. Yalnız Su Geçirmez Geometri (Watertight Geometry) akışı çalışır.")


@dataclass
class RuleContext:
    busy: bool = False
    has_geometry: bool = False
    geometry_path_set: bool = False
    backend_ok: bool = True
    selection_n: int = 0
    zone_row: bool = False
    per_zones_ok: bool = False
    per_row: bool = False
    loc_row: bool = False
    sizes_ok: bool = False
    has_surface: bool = False
    has_mesh: bool = False
    display_mode: int = 0
    viewer_has_model: bool = False
    edges_allowed: bool = False
    clip_on: bool = False
    cam_back: bool = False
    cam_fwd: bool = False
    vis_target: bool = False
    hidden_any: bool = False
    face_view: bool = False        # CAD / surface shown (faces have their CAD tag)
    hidden_faces_any: bool = False
    has_report: bool = False
    task_update_rule: str = ""     # rule key of the main action of the task selected in the workflow tree
    task_chain_n: int = 0          # backend tasks "update up to here" would run for the selected task
    task_revert_ok: bool = False   # the selected task has a result / state to revert


def _all(*conds):
    """First failing (condition, reason) -> (False, reason); all true -> (True, "")."""
    for ok, why in conds:
        if not ok:
            return False, why
    return True, ""


def compute(c: RuleContext):
    r = {}
    idle = (not c.busy, BUSY)
    geo = (c.has_geometry, GEO)
    backend = (c.backend_ok, "MiHAD Mesher arka uç programı bulunamadı: Dosya > Arka uç programını seç.")
    sizes = (c.sizes_ok, "Minimum ve maksimum boyut pozitif olmalı (Yüzey Ağını Üret görevi).")
    model = (c.viewer_has_model, NO_MODEL)
    sel = (c.selection_n > 0, NO_SEL)

    # file / project
    r["file.new"] = _all(idle)
    r["file.open"] = _all(idle)
    r["file.save"] = (True, "")
    r["file.saveas"] = (True, "")
    r["file.import"] = _all(idle, (c.geometry_path_set, "Önce bir geometri dosyası seçin (Dosya alanı veya Gözat)."),
                            backend)
    r["file.browse"] = _all(idle)
    r["file.convert"] = (True, "")
    r["file.backend"] = _all(idle)
    r["file.screenshot"] = _all(model)
    r["file.exit"] = (True, "")
    r["job.cancel"] = (c.busy, NO_JOB)
    # tasks
    r["zones.assign"] = _all(geo, sel)
    r["zones.delete"] = _all(geo, (c.zone_row, "Önce tablodan bir bölge seçin."))
    r["sel.clear"] = (c.selection_n > 0, "Seçili yüz yok.")
    r["per.use"] = _all(geo, sel)
    two = (c.per_zones_ok, "Bölge 1 ve Bölge 2 için iki farklı adlandırılmış bölge seçin.")
    r["per.detect"] = _all(geo, two)
    r["per.add"] = _all(geo, two)
    r["per.remove"] = _all((c.per_row, "Önce listeden bir periyodik çift seçin."))
    r["loc.add"] = _all(geo)
    r["loc.remove"] = _all((c.loc_row, "Önce listeden bir yerel boyut girdisi seçin."))
    r["surface.run"] = _all(geo, idle, sizes, backend)
    r["layers.apply"] = _all(geo)
    r["volume.run"] = _all(geo, idle, sizes, backend)
    # view
    for k in ("view.fit", "view.iso", "view.axis", "view.projection", "mouse.box", "disp.wire", "disp.transparent"):
        r[k] = _all(model)
    r["view.prev"] = _all(model, (c.cam_back, "Önceki kamera görünümü yok."))
    r["view.next"] = _all(model, (c.cam_fwd, "Sonraki kamera görünümü yok (önce Önceki görünüm'e dönün)."))
    r["view.axes"] = (True, "")
    r["view.prefs"] = (True, "")
    r["mouse.select"] = (True, "")
    r["disp.mode"] = (True, "")
    r["disp.boi"] = (True, "")
    r["disp.planar"] = (True, "")
    r["disp.edges"] = (c.edges_allowed, "Ağ kenarları yalnız yüzey ağı veya hacim ağı gösterilirken çizilir.")
    r["vis.hide"] = _all(model, (c.vis_target, "Önce bir yüz veya bölge seçin (3B görünüm ya da Ağaç sekmesi)."))
    r["vis.isolate"] = r["vis.hide"]
    r["vis.showall"] = (c.hidden_any, "Gizlenmiş bölge yok.")
    face_view = (c.face_view, "Tek tek yüz gizleme geometri veya yüzey ağı gösteriminde çalışır (hacim ağında bölge gizleyin).")
    r["vis.hideface"] = _all(model, face_view, sel)
    r["vis.isolateface"] = r["vis.hideface"]
    r["vis.showfaces"] = (c.hidden_faces_any, "Gizlenmiş yüz yok.")
    if not c.has_mesh:
        clip = (False, "Kesit düzlemi hacim ağını keser: önce hacim ağını üretin.")
    elif c.display_mode != 2:
        clip = (False, "Kesit düzlemi için gösterimi 'Hacim ağı' yapın (Gösterim grubu).")
    else:
        clip = (True, "")
    r["clip.enable"] = clip
    r["clip.controls"] = clip if not clip[0] else (c.clip_on, "Önce 'Kesit düzlemi' kutusunu işaretleyin.")
    # next slices (integration points) and unsupported flows
    for k in ("mesh.check", "mesh.quality", "mesh.undo", "mesh.revisions", "report.quality", "bounds.ranges"):
        r[k] = (False, NEXT_SLICE)
    r["workflow.fault_tolerant"] = (False, FAULT_TOLERANT)
    r["report.mesh"] = (c.has_report, "Henüz hacim ağı raporu yok: önce hacim ağını üretin.")
    r["report.console"] = (True, "")
    r["help"] = (True, "")
    r["task.goto"] = (True, "")
    r["view.panels"] = (True, "")
    # commands of the task selected in the workflow tree
    r["task.entries"] = (False, "Bu görev bir şey çalıştırmaz: girdileri görev panelinden ekleyin ya da kaldırın.")
    r["task.update"] = r[c.task_update_rule] if c.task_update_rule in r else (False, "Önce iş akışında bir görev seçin.")
    r["task.update_to"] = _all(idle, backend, (c.task_chain_n > 0,
                                              "Seçili göreve kadar çalıştırılacak görev yok: üretim görevleri güncel."),
                            sizes if c.has_geometry else (True, ""))
    r["task.revert"] = _all(idle, (c.task_revert_ok, "Geri alınacak bir şey yok: görev henüz tamamlanmadı "
                                                     "(geometri için yeniden içe aktarın)."))
    return r

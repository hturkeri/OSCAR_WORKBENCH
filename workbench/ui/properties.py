"""Özellikler paneli: seçili hücre / sistem / bağlantı için ayrıntı ve düzenlenebilir ayarlar ağacı."""
from __future__ import annotations

import json
from copy import deepcopy

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QHeaderView, QInputDialog, QLabel, QMenu, QTreeWidget, QTreeWidgetItem, QVBoxLayout,
                               QWidget)

from workbench.core import yerel_guncelleme as yg

from . import model
from .icons import STATE_TEXT, cell_type_icon, norm_state, norm_type, state_icon

ROLE_PATH = Qt.UserRole + 1
ROLE_ORIG = Qt.UserRole + 2


def _to_text(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (list, tuple)):
        return json.dumps(v, ensure_ascii=False)
    return model.fmt_value(v)


def _from_text(text: str, orig):
    t = text.strip()
    if isinstance(orig, bool):
        return t.lower() in ("1", "true", "evet", "yes", "on")
    if isinstance(orig, int) and not isinstance(orig, bool):
        try:
            return int(t)
        except ValueError:
            return model.parse_value(t)
    if isinstance(orig, float):
        try:
            return float(t.replace(",", "."))
        except ValueError:
            return t
    if isinstance(orig, (list, tuple)):
        try:
            return json.loads(t)
        except ValueError:
            return orig
    if orig is None:
        return model.parse_value(t) if t else None
    return text


class PropertiesPanel(QWidget):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.controller = controller
        self.kind = ""
        self.key = ""
        lay = QVBoxLayout(self)
        lay.setContentsMargins(2, 2, 2, 2)
        self.title = QLabel("Seçim yok")
        f = QFont(self.title.font())
        f.setBold(True)
        self.title.setFont(f)
        self.title.setStyleSheet("padding:3px; background:#e9edf3; border:1px solid #c9ced6;")
        self.tree = QTreeWidget()
        self.tree.setObjectName("propertiesTree")
        self.tree.setColumnCount(2)
        self.tree.setHeaderLabels(["Özellik", "Değer"])
        self.tree.header().setSectionResizeMode(0, QHeaderView.Interactive)
        self.tree.header().resizeSection(0, 150)
        self.tree.setAlternatingRowColors(True)
        self.tree.setEditTriggers(QTreeWidget.DoubleClicked | QTreeWidget.EditKeyPressed |
                                  QTreeWidget.SelectedClicked)
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        self.tree.itemChanged.connect(self._changed)
        lay.addWidget(self.title)
        lay.addWidget(self.tree)
        self._loading = False
        controller.projectEvent.connect(self._on_event)
        controller.projectReplaced.connect(lambda: self.show_item("", ""))

    def _on_event(self, ev, data):
        if self.kind and ev in ("cell_state", "system_added", "system_removed", "renamed", "link_added",
                                "link_removed", "parameters", "cell_changed", "project_loaded"):
            if self.tree.state() != QTreeWidget.EditingState:
                self.show_item(self.kind, self.key)

    # ------------------------------------------------------------------ doldurma
    def _section(self, title):
        it = QTreeWidgetItem([title])
        f = QFont(self.tree.font())
        f.setBold(True)
        it.setFont(0, f)
        it.setBackground(0, QColor("#eef1f6"))
        it.setBackground(1, QColor("#eef1f6"))
        it.setFirstColumnSpanned(False)
        self.tree.addTopLevelItem(it)
        it.setExpanded(True)
        return it

    def _row(self, parent, name, value, icon=None):
        it = QTreeWidgetItem([name, _to_text(value)])
        if icon is not None:
            it.setIcon(1, icon)
        it.setToolTip(1, _to_text(value))
        parent.addChild(it)
        return it

    def show_item(self, kind: str, key: str):
        self._loading = True
        try:
            self.kind, self.key = kind, key
            self.tree.clear()
            p = self.controller.project
            if kind == "cell" and key in p.cells:
                self._fill_cell(p, p.cells[key])
            elif kind == "system" and key in p.systems:
                self._fill_system(p, p.systems[key])
            elif kind == "link" and key in p.links:
                self._fill_link(p, p.links[key])
            elif kind == "params":
                self._fill_params(p)
            else:
                self.kind = ""
                self.title.setText("Seçim yok")
        finally:
            self._loading = False

    def _fill_cell(self, p, cell):
        self.title.setText(f"Hücre {cell.uid} — {model.cell_label(cell)}")
        g = self._section("Genel")
        self._row(g, "Hücre", cell.uid, cell_type_icon(norm_type(cell.type)))
        self._row(g, "Tip", model.cell_label(cell))
        sys_ = p.systems.get(cell.system)
        self._row(g, "Sistem", f"{cell.system} — {sys_.title if sys_ else ''}")
        self._row(g, "Motor", cell.engine_id)
        st = norm_state(cell.state)
        self._row(g, "Durum", STATE_TEXT.get(st, st), state_icon(st))
        if cell.message:
            self._row(g, "Mesaj", cell.message)
        if getattr(cell, "shared_by", None):
            self._row(g, "Paylaşan sistemler", ", ".join(cell.shared_by))
        try:
            ups = [c.uid for c in p.upstream(cell.uid)]
        except Exception:  # noqa: BLE001
            ups = []
        if ups:
            self._row(g, "Girdiler", ", ".join(ups))
        t = norm_type(cell.type)
        if t in ("mesh", "solution"):
            from workbench.core import hpc
            mode, n = hpc.run_location(cell.settings, None, *(("parallel", 0) if t == "mesh" else ("serial", 1)))
            prof = hpc.load_profile(getattr(self.controller, "settings", None)) if mode == "hpc" else None
            self._row(g, "Çalıştırma konumu", hpc.describe(mode, n, prof) + "  (sağ tık ▸ Çalıştırma Konumu…)")
        if t == "solution" and yg.is_solution(cell):
            from workbench.engines.solution_oscar import (INIT_GEOMETRY_FOLLOW_LABELS, INIT_SOURCE_LABELS,
                                                          init_geometry_follow_of, init_source_of)
            self._row(g, "Başlangıç alanı", INIT_SOURCE_LABELS[init_source_of(cell.settings)]
                      + "  (sağ tık ▸ Başlangıç Alanı; ayar: init_source = auto / self / linked / none)")
            self._row(g, "Geometri takibi", INIT_GEOMETRY_FOLLOW_LABELS[init_geometry_follow_of(cell.settings)]
                      + "  (ayar: init_geometry_follow = auto / off)")
        if t == "requirements":
            self._fill_requirements(p, cell)
        if t == "swirler_design":
            src = self.controller.requirements_source(cell.uid) if hasattr(self.controller, "requirements_source") \
                else None
            if src:
                gr = self._section("İsterler")
                self._row(gr, "Kaynak", f"{src} İsterler — ister sınırları buradan gelir (araçta salt okunur)",
                          cell_type_icon("requirements"))
            self._fill_swirler(p, cell)
        elif t == "geometry":
            sw = [c for c in p.inputs(cell.uid) if norm_type(c.type) == "swirler_design"]
            if sw:
                gs = self._section("Geometri kaynağı")
                self._row(gs, "Swirler Designer", f"{sw[-1].uid} — CFD akış alanı STEP'i olduğu gibi alınır",
                          cell_type_icon("swirler_design"))
                self._row(gs, "Düzenle", "çift tık akış alanını " + ("MitCad" if cell.engine_id == "mitcad" else "persistCAD") +
                          "'de açar; sağ tık ▸ Swirler Designer'ı Aç")
                ns = [x.get("name") for x in (cell.outputs or {}).get("named_selections", []) or []]
                self._row(gs, "İsimli yüzler (STEP)", ", ".join(n for n in ns if n) or "(güncellemeden sonra)")
            elif cell.engine_id == "mitcad":
                gm = self._section("MitCad")
                self._row(gm, "Düzenle", "çift tık MitCad'i açar; Kaydet (Ctrl+S) ya da MitCad'de başka bir tasarım "
                                         "açmak hücre belgesine alınır, geometri güncellenir ve ağ hücresine aktarılır")
                auto = bool((cell.settings or {}).get("auto_mesh_after_edit"))
                self._row(gm, "Kaydedince ağı da üret", ("açık" if auto else "kapalı") +
                          "  (ayar: auto_mesh_after_edit = true / false)")
        if t == "mesh" and cell.engine_id == "polymesher":
            from workbench.engines.mesh_polymesher import YEREL_AXIS_KEY, YEREL_KEY, YEREL_PLANES_KEY, yerel_setting
            ymode, yplanes, _w = yerel_setting(cell.settings)
            gy = self._section("Yerel yeniden ağlama")
            self._row(gy, "Yerel yeniden ağlama", ("otomatik" if ymode != "kapali" else "kapalı") +
                      f"  (ayar: {YEREL_KEY} = kapali / otomatik)")
            if ymode != "kapali":
                self._row(gy, "Tasarım bölgesi", ("sabit: %s = %s" % (yplanes["eksen"], ", ".join(
                    "%g" % x for x in yplanes["konumlar"])) if yplanes else "otomatik (değişen bölgeden)") +
                    f"  (ayar: {YEREL_AXIS_KEY} = x / y / z, {YEREL_PLANES_KEY} = [konum1, konum2])")
            ya = (cell.outputs or {}).get("yerel_ag")
            if isinstance(ya, dict):
                hc = ya.get("hucre") or {}
                txt = str(ya.get("kip") or "")
                if ya.get("kip") == "yerel":
                    txt += f": {hc.get('korunan', 0)} hücre korundu, {hc.get('yeni', 0)} hücre yeniden ağlandı"
                if ya.get("kesim"):
                    txt += f"; kesim {ya['kesim']}"
                if ya.get("neden") and ya.get("kip") != "yerel":
                    txt += " — " + " | ".join(str(x) for x in ya["neden"])
                self._row(gy, "Son güncelleme", txt)
        s = self._section("Ayarlar (düzenlenebilir)")
        s.setData(0, ROLE_PATH, ("__settings__",))
        self._fill_dict(s, cell.settings or {}, ())
        if not cell.settings:
            self._row(s, "(boş)", "sağ tık → Anahtar ekle")
        o = self._section("Çıktılar")
        for k, v in (cell.outputs or {}).items():
            self._add_readonly(o, k, v)
        if not cell.outputs:
            self._row(o, "(yok)", "")
        pars = [par for par in p.parameters.values() if par.owner == cell.uid]
        if pars:
            ps = self._section("Parametreler")
            for par in pars:
                self._row(ps, f"{par.id} {par.name}", f"{model.fmt_value(par.value)} {par.unit} ({par.direction})")
        self.tree.resizeColumnToContents(0)
        if self.tree.columnWidth(0) > 230:          # uzun parametre adları değer sütununu gizlemesin
            self.tree.setColumnWidth(0, 230)

    def _fill_requirements(self, p, cell):
        """İsterler hücresi: bağlı araçlar, ister sayısı ve son sağlanma durumu."""
        from workbench.core import requirements as rq
        g = self._section("İsterler")
        cons = rq.consumers(p, cell)
        self._row(g, "Bağlı araçlar", ", ".join(f"{c.uid} {model.cell_label(c)}" for c in cons) or "yok")
        recs = rq.records(cell)
        self._row(g, "İster sayısı", f"{len(recs)} ({sum(1 for r in recs if r['etkin'])} etkin)")
        st = (cell.outputs or {}).get("status") or {}
        for r in st.get("rows", []):
            ok = r.get("ok")
            icon = state_icon("uptodate" if ok else ("attention" if ok is False else "refresh"))
            self._row(g, f"{r['id']} {r.get('tanim') or r.get('nicelik')}",
                      f"{r.get('durum')} değer {model.fmt_value(r.get('value'))} / {rq.limit_text(r)} — pay "
                      f"{model.fmt_value(r.get('margin'))}", icon)
        self._row(g, "Düzenle", "çift tık: İsterler sekmesi · sağ tık ▸ Uygunluk Raporu…")

    def _fill_swirler(self, p, cell):
        """Swirler Tasarımı: ön ayar, belge, yayınlanan parametreler, son build özeti (hatalar/uyarılar/isterler)."""
        st = cell.settings or {}
        g = self._section("Swirler Designer")
        names = []
        try:
            names = self.controller.swirler_presets(cell.uid)
        except Exception:  # noqa: BLE001
            pass
        pre = st.get("preset", 0)
        try:
            pname = names[int(pre)]
        except (ValueError, TypeError, IndexError):
            pname = ""
        self._row(g, "Ön ayar", f"{pre}" + (f" — {pname}" if pname else "") + "  (sağ tık ▸ Ön Ayar Uygula)")
        try:
            doc = p.cell_dir(cell.cid, "dp0", create=False) / "swirler.json"
            self._row(g, "Belge", str(doc) + ("" if doc.is_file() else "  (henüz yok)"))
        except Exception:  # noqa: BLE001
            pass
        if st.get("saved_at"):
            self._row(g, "Son kayıt (Swirler Designer)", st.get("saved_at"))
        pars = [par for par in p.parameters.values() if par.owner == cell.uid]
        pub = self._section(f"Yayınlanan parametreler ({len(pars)})")
        for par in pars:
            ister = par.name.startswith("İster:") or "İster" in (getattr(par, "description", "") or "")
            it = self._row(pub, f"{par.id} {par.name}",
                           f"{model.fmt_value(par.value)} {par.unit} ({'girdi' if par.direction == 'input' else 'çıktı'})")
            if ister:
                it.setForeground(0, QColor("#7a3d0a"))
        self._row(pub, "Ek parametre yayınla / kaldır", "sağ tık ▸ Parametreleri Yönet…")
        if len(pars) > 12:
            pub.setExpanded(False)     # uzun liste, aşağıdaki build özetini (isterler) ekran dışına itmesin
        summ = (cell.outputs or {}).get("summary") or {}
        b = self._section("Son build özeti")
        if not summ:
            self._row(b, "(yok)", "hücre henüz güncellenmedi")
            return
        self._row(b, "Sonuç", "başarılı" if summ.get("ok") else "geometrik hata — CAD üretilmedi",
                  state_icon("uptodate" if summ.get("ok") else "failed"))
        if summ.get("built_at"):
            self._row(b, "Zaman", summ.get("built_at"))
        for title, key, icon in (("Hatalar", "errors", "failed"), ("Uyarılar", "warnings", "attention")):
            items = summ.get(key) or []
            sec = QTreeWidgetItem([f"{title} ({len(items)})", ""])
            b.addChild(sec)
            for i, e in enumerate(items[:100]):
                self._row(sec, str(i + 1), e, state_icon(icon))
            sec.setExpanded(bool(items) and len(items) <= 10)
        reqs = summ.get("requirements") or {}
        if reqs:
            n_bad = sum(1 for r in reqs.values() if isinstance(r, dict) and r.get("ok") is False)
            rs = QTreeWidgetItem([f"İsterler ({len(reqs) - n_bad}/{len(reqs)} sağlandı)", ""])
            b.addChild(rs)
            for k, r in reqs.items():
                if not isinstance(r, dict):
                    continue
                ok = r.get("ok", True)
                txt = (f"değer {model.fmt_value(r.get('value'))} / sınır "
                       f"{_to_text(r.get('limit'))} ({r.get('kind', '')}) — pay {model.fmt_value(r.get('margin'))}")
                self._row(rs, r.get("label") or k, txt, state_icon("uptodate" if ok else "attention"))
            rs.setExpanded(True)

    def _add_readonly(self, parent, k, v):
        if isinstance(v, dict):
            it = QTreeWidgetItem([str(k), ""])
            parent.addChild(it)
            for kk, vv in v.items():
                self._add_readonly(it, kk, vv)
        elif isinstance(v, list) and v and isinstance(v[0], dict):
            it = QTreeWidgetItem([str(k), f"[{len(v)}]"])
            parent.addChild(it)
            for i, vv in enumerate(v[:200]):
                self._add_readonly(it, str(i), vv)
        else:
            self._row(parent, str(k), v)

    def _fill_dict(self, parent, d: dict, path: tuple):
        for k, v in d.items():
            pth = path + (k,)
            if isinstance(v, dict):
                it = QTreeWidgetItem([str(k), ""])
                it.setData(0, ROLE_PATH, pth)
                parent.addChild(it)
                self._fill_dict(it, v, pth)
                it.setExpanded(len(path) < 1 and k != "design")       # swirler tasarımı: ~100 anahtar, kapalı
            else:
                it = QTreeWidgetItem([str(k), _to_text(v)])
                it.setData(0, ROLE_PATH, pth)
                it.setData(0, ROLE_ORIG, json.dumps(v, default=str))
                it.setFlags(it.flags() | Qt.ItemIsEditable)
                it.setToolTip(1, "Çift tıklayıp düzenleyin")
                parent.addChild(it)

    def _fill_system(self, p, s):
        self.title.setText(f"Sistem {s.id} — {s.title}")
        g = self._section("Sistem")
        self._row(g, "Harf", s.id)
        t = self._row(g, "Ad", s.title)
        t.setData(0, ROLE_PATH, ("__title__",))
        t.setFlags(t.flags() | Qt.ItemIsEditable)
        self._row(g, "Şablon", model.template_title(s.template_id))
        self._row(g, "Konum", f"{s.pos[0]:.0f}, {s.pos[1]:.0f}")
        c = self._section("Hücreler")
        for uid in s.cells:
            cell = p.cells.get(uid)
            if cell is None:
                continue
            st = norm_state(cell.state)
            extra = " (paylaşılan)" if cell.system != s.id else ""
            self._row(c, uid, f"{model.cell_label(cell)}{extra} — {STATE_TEXT.get(st, st)}", state_icon(st))

    def _fill_link(self, p, l):
        names = {"share": "Paylaşım (share)", "transfer": "Veri aktarımı (transfer)", "param": "Parametre",
                 "dx": "Tasarım keşfi (dx)"}
        self.title.setText(f"Bağlantı {l.id}")
        g = self._section("Bağlantı")
        self._row(g, "Tür", names.get(l.kind, l.kind))
        self._row(g, "Kaynak", l.src)
        self._row(g, "Hedef", l.dst)

    def _fill_params(self, p):
        self.title.setText("Parametre Kümesi")
        g = self._section("Özet")
        ins = [x for x in p.parameters.values() if x.direction == "input"]
        outs = [x for x in p.parameters.values() if x.direction == "output"]
        der = [x for x in p.parameters.values() if x.direction == "derived"]
        self._row(g, "Girdi parametreleri", len(ins))
        self._row(g, "Çıktı parametreleri", len(outs))
        self._row(g, "Türetilmiş", len(der))
        self._row(g, "Tasarım noktaları", len(p.design_points))

    # ------------------------------------------------------------------ düzenleme
    def _changed(self, item, col):
        if self._loading or col != 1:
            return
        path = item.data(0, ROLE_PATH)
        if not path:
            return
        if path == ("__title__",):
            self.controller.rename_system(self.key, item.text(1))
            return
        if self.kind != "cell":
            return
        cell = self.controller.project.cells.get(self.key)
        if cell is None:
            return
        orig = json.loads(item.data(0, ROLE_ORIG) or "null")
        new_settings = deepcopy(cell.settings or {})
        d = new_settings
        for k in path[:-1]:
            d = d.setdefault(k, {})
        d[path[-1]] = _from_text(item.text(1), orig)
        self.controller.set_cell_settings(self.key, new_settings)

    def _menu(self, pos):
        if self.kind != "cell":
            return
        it = self.tree.itemAt(pos)
        m = QMenu(self)
        add = m.addAction("Anahtar ekle…")
        rem = m.addAction("Anahtarı sil")
        rem.setEnabled(bool(it and it.data(0, ROLE_PATH) and it.data(0, ROLE_PATH)[0] != "__settings__"))
        a = m.exec(self.tree.viewport().mapToGlobal(pos))
        cell = self.controller.project.cells.get(self.key)
        if a is None or cell is None:
            return
        new_settings = deepcopy(cell.settings or {})
        if a is add:
            name, ok = QInputDialog.getText(self, "Ayar ekle", "Anahtar=değer:")
            if ok and "=" in name:
                k, v = name.split("=", 1)
                new_settings[k.strip()] = model.parse_value(v)
                self.controller.set_cell_settings(self.key, new_settings)
        elif a is rem:
            path = it.data(0, ROLE_PATH)
            d = new_settings
            for k in path[:-1]:
                d = d.get(k, {})
            d.pop(path[-1], None)
            self.controller.set_cell_settings(self.key, new_settings)

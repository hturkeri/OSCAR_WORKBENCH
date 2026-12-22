"""Proje şeması modeli: sistemler, hücreler, bağlantılar, parametreler, tasarım noktaları (SPEC §5–§6, §8).

Kimlik modeli
-------------
* ``System.sid`` (uuid) ve ``Cell.cid`` ("<sid>:<şablon-indeksi>") kalıcıdır; bağlantılar ve parametreler
  bunlara (``Link.src_ref/dst_ref``, ``Parameter.owner_cid``) dayanır.
* ``System.id`` (A, B, …) ve ``Cell.uid`` (A1, A2, …) görüntü kimlikleridir ve her yapısal değişiklikten sonra
  yeniden hesaplanır (silmede ANSYS gibi yeniden harfleme). Kamu API'si hem uid/harf hem cid/sid kabul eder.
"""
from __future__ import annotations

import copy
import json
import os
import shutil
import tempfile
import threading
import uuid
import zipfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from . import fsutil
from .journal import Journal, journaled
from .params import (DesignPoint, ExpressionError, Parameter, ParameterSet, Value, dp_dirname,
                     expression_refs, next_dp_name, safe_eval, to_value)
from .registry import (CELL_INFO, CONNECTION_RULES, CellType, SystemTemplate, can_flow, get_template, is_retired_engine,
                       multi_input)
from .states import CellState

__all__ = ["Project", "System", "Cell", "Link", "Parameter", "DesignPoint", "PARAMS", "FORMAT"]

FORMAT = "mtag-workbench/1"
PARAMS = "PARAMS"
FILES_TOKEN = "@files/"
EVENTS = ("system_added", "system_removed", "link_added", "link_removed", "cell_state", "parameters",
          "design_points", "message", "renamed", "project_loaded", "cell_changed", "system_moved")


# --------------------------------------------------------------------------- veri sınıfları

@dataclass
class Cell:
    """Şema hücresi. uid görüntü kimliği; cid kalıcı kimlik."""

    uid: str
    type: CellType
    system: str                 # sahibi sistemin harfi
    engine_id: str
    state: CellState = CellState.UNFULFILLED
    settings: dict = field(default_factory=dict)
    outputs: dict = field(default_factory=dict)
    shared_by: list[str] = field(default_factory=list)   # paylaşan sistem harfleri
    message: str = ""
    cid: str = ""
    system_sid: str = ""
    shared_sids: list[str] = field(default_factory=list)
    last_out_params: dict = field(default_factory=dict)  # son güncellemenin tüm out_params'ı
    dirname: str = ""           # dpN/ altındaki kalıcı göreli dizin ("FFF/mesh")
    title: str = ""

    @property
    def is_shared(self) -> bool:
        return bool(self.shared_sids)


@dataclass
class System:
    """Şema sistemi."""

    id: str
    sid: str
    template_id: str
    title: str
    pos: tuple[float, float]
    cells: list[str] = field(default_factory=list)       # hücre uid'leri (paylaşılanlar dahil)
    cell_ids: list[str] = field(default_factory=list)    # kalıcı cid listesi
    dirname: str = ""


@dataclass
class Link:
    """Bağlantı. share: src=en alttaki paylaşılan hücre uid, dst=paylaşan sistem harfi."""

    id: str
    kind: str                   # "share" | "transfer" | "param" | "dx"
    src: str
    dst: str
    src_ref: str = ""           # cid | "PARAMS"
    dst_ref: str = ""           # cid | "sys:<sid>" | "PARAMS"


def _letters(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, r = divmod(i - 1, 26)
        s = chr(65 + r) + s
    return s


# --------------------------------------------------------------------------- proje

class Project:
    """Proje şeması. Tüm değiştiriciler `_lock` (RLock) altında çalışır ve günlüğe yazılır."""

    def __init__(self, path: str | os.PathLike | None = None):
        self._lock = threading.RLock()
        self.journal = Journal()
        self.listeners: list[Callable[[str, dict], None]] = []
        self.engines: Any = None            # isteğe bağlı EngineRegistry (accepts() kontrolü için)
        self.settings: Any = None           # isteğe bağlı WorkbenchSettings (motor init_cell kancaları için)
        self.path: Path | None = Path(path).resolve() if path else None
        if self.path is not None:
            self.dir = self.files_dir_for(self.path)
        else:
            self.dir = Path(tempfile.mkdtemp(prefix="mtagwb_")) / "Unsaved_files"
        self.systems: dict[str, System] = {}
        self.cells: dict[str, Cell] = {}
        self.links: dict[str, Link] = {}
        self.parameters: dict[str, Parameter] = {}
        self.design_points: list[DesignPoint] = [DesignPoint("DP0", state="uptodate", retain=True)]
        self._sys: dict[str, System] = {}
        self._cells: dict[str, Cell] = {}
        self._next_pid = 1
        self._next_link = 1
        self._used_dirnames: set[str] = set()
        self._quiet = 0
        self._req_sync = False
        self.options: dict[str, Any] = {}   # proje düzeyi seçenekler (ör. yerel_guncelleme: yeni sistemlerin kipi)

    # ------------------------------------------------------------------ yardımcılar
    @staticmethod
    def files_dir_for(path: str | os.PathLike) -> Path:
        p = Path(path)
        return p.with_name(p.stem + "_files")

    @property
    def name(self) -> str:
        return self.path.stem if self.path else "Adsız"

    @property
    def lock(self) -> threading.RLock:
        return self._lock

    def emit(self, event: str, **data: Any) -> None:
        """Dinleyicilere olay gönder (dinleyici hataları yutulur)."""
        if self._quiet:
            return
        for cb in list(self.listeners):
            try:
                cb(event, data)
            except Exception:  # noqa: BLE001
                pass

    def message(self, text: str, level: str = "info") -> None:
        self.emit("message", level=level, text=text)

    def get_system(self, ref: "str | System") -> System:
        """Harf ("A") ya da sid ile sistem."""
        if isinstance(ref, System):
            return ref
        s = self.systems.get(ref) or self._sys.get(ref)
        if s is None:
            raise KeyError(f"Sistem bulunamadı: {ref!r}")
        return s

    def get_cell(self, ref: "str | Cell") -> Cell:
        """uid ("A2") ya da cid ile hücre."""
        if isinstance(ref, Cell):
            return ref
        c = self.cells.get(ref) or self._cells.get(ref)
        if c is None:
            raise KeyError(f"Hücre bulunamadı: {ref!r}")
        return c

    def find_cell(self, ref: str) -> Cell | None:
        try:
            return self.get_cell(ref)
        except KeyError:
            return None

    def owner_system(self, cell: "str | Cell") -> System:
        return self._sys[self.get_cell(cell).system_sid]

    def system_cells(self, sys_ref: "str | System") -> list[Cell]:
        """Sistemde görünen hücreler (paylaşılanlar dahil), sırayla."""
        s = self.get_system(sys_ref)
        return [self._cells[c] for c in s.cell_ids]

    def is_owned_by(self, cell: "str | Cell", sys_ref: "str | System") -> bool:
        return self.get_cell(cell).system_sid == self.get_system(sys_ref).sid

    def systems_showing(self, cell: "str | Cell") -> list[System]:
        """Hücreyi gösteren sistemler (sahibi + paylaşanlar)."""
        c = self.get_cell(cell)
        return [s for s in self._sys.values() if c.cid in s.cell_ids]

    def template_of(self, sys_ref: "str | System") -> SystemTemplate:
        return get_template(self.get_system(sys_ref).template_id)

    def _ref_display(self, ref: str) -> str:
        if ref == PARAMS:
            return PARAMS
        if ref.startswith("sys:"):
            s = self._sys.get(ref[4:])
            return s.id if s else ref
        c = self._cells.get(ref)
        return c.uid if c else ref

    def _set_state(self, cell: Cell, state: CellState, message: str | None = None) -> None:
        state = CellState(state)
        changed = cell.state != state or (message is not None and message != cell.message)
        cell.state = state
        if message is not None:
            cell.message = message
        if changed:
            self.emit("cell_state", cell=cell.uid, cid=cell.cid, state=state.value, message=cell.message)

    def _engine(self, engine_id: str) -> Any:
        reg = self.engines
        if reg is None:
            return None
        try:
            return reg.get(engine_id)
        except Exception:  # noqa: BLE001
            return None

    @staticmethod
    def _engine_family_clash(engine_a: str, engine_b: str) -> bool:
        """OSCAR (OpenFOAM) ile OSCAR Private motorları paylaşım bağıyla karışamaz. Yalnız bu iki aile denetlenir;
        diğer tüm motorların paylaşım davranışı değişmez."""
        from .registry import is_private_engine
        a, b = str(engine_a or ""), str(engine_b or "")
        if not (a.startswith("oscar") and b.startswith("oscar")):
            return False
        return is_private_engine(a) != is_private_engine(b)

    def _engine_accepts(self, engine_id: str, src: Cell) -> bool:
        eng = self._engine(engine_id)
        if eng is None or not hasattr(eng, "accepts"):
            return True
        try:
            return bool(eng.accepts(src))
        except Exception:  # noqa: BLE001
            return True

    # ------------------------------------------------------------------ yapı / indeks
    def _reindex(self) -> None:
        """Harfleri ve uid'leri yeniden hesapla; görüntü alanlarını güncelle."""
        old = {cid: c.uid for cid, c in self._cells.items()}
        old_sys = {sid: s.id for sid, s in self._sys.items()}
        for i, s in enumerate(self._sys.values()):
            s.id = _letters(i)
        for c in self._cells.values():
            o = self._sys[c.system_sid]
            c.system = o.id
            c.uid = f"{o.id}{o.cell_ids.index(c.cid) + 1}"
            c.shared_by = [self._sys[x].id for x in c.shared_sids if x in self._sys]
        self.systems = {s.id: s for s in self._sys.values()}
        cells: dict[str, Cell] = {}
        for s in self._sys.values():
            s.cells = [self._cells[x].uid for x in s.cell_ids]
            for x in s.cell_ids:
                c = self._cells[x]
                if c.system_sid == s.sid:
                    cells[c.uid] = c
        self.cells = cells
        for l in self.links.values():
            l.src, l.dst = self._ref_display(l.src_ref), self._ref_display(l.dst_ref)
        for p in self.parameters.values():
            oc = self._cells.get(p.owner_cid)
            p.owner = oc.uid if oc else ""
        mapping = {old[cid]: c.uid for cid, c in self._cells.items() if cid in old and old[cid] != c.uid}
        smap = {old_sys[sid]: s.id for sid, s in self._sys.items() if sid in old_sys and old_sys[sid] != s.id}
        if mapping or smap:
            self.emit("renamed", relettered=True, mapping=mapping, systems=smap)

    def _new_link_id(self) -> str:
        lid = f"L{self._next_link}"
        self._next_link += 1
        return lid

    def _add_link(self, kind: str, src_ref: str, dst_ref: str) -> Link:
        l = Link(self._new_link_id(), kind, self._ref_display(src_ref), self._ref_display(dst_ref), src_ref, dst_ref)
        self.links[l.id] = l
        self.emit("link_added", link=l.id, kind=kind)
        return l

    def _remove_link(self, lid: str) -> None:
        if self.links.pop(lid, None) is not None:
            self.emit("link_removed", link=lid)

    def _rebuild_derived_links(self) -> None:
        """share ve param bağlantılarını veriden yeniden kur (kimlikler korunur)."""
        want: dict[tuple[str, str, str], str] = {}   # (kind, key1, key2) -> src_ref
        for s in self._sys.values():
            last_by_owner: dict[str, str] = {}
            for cid in s.cell_ids:
                c = self._cells[cid]
                if c.system_sid != s.sid:
                    last_by_owner[c.system_sid] = cid
            for owner, cid in last_by_owner.items():
                want[("share", owner, s.sid)] = cid
        for p in self.parameters.values():
            if p.owner_cid and p.owner_cid in self._cells:
                want[("param", p.owner_cid, PARAMS)] = p.owner_cid
        have: dict[tuple[str, str, str], Link] = {}
        for l in list(self.links.values()):
            if l.kind == "share":
                src = self._cells.get(l.src_ref)
                key = ("share", src.system_sid if src else "?", l.dst_ref[4:])
            elif l.kind == "param":
                key = ("param", l.src_ref, PARAMS)
            else:
                continue
            if key in want and key not in have:
                have[key] = l
            else:
                self._remove_link(l.id)
        for key, src_ref in want.items():
            if key in have:
                have[key].src_ref = src_ref
            elif key[0] == "share":
                self._add_link("share", src_ref, "sys:" + key[2])
            else:
                self._add_link("param", src_ref, PARAMS)

    def _graph(self) -> dict[str, list[str]]:
        """cid -> doğrudan girdi cid'leri (iç bağlantı + transfer)."""
        g: dict[str, list[str]] = {cid: [] for cid in self._cells}
        for cid, c in self._cells.items():
            o = self._sys[c.system_sid]
            i = o.cell_ids.index(cid)
            if i > 0:
                g[cid].append(o.cell_ids[i - 1])
        for l in self.links.values():
            if l.kind == "transfer" and l.dst_ref in g and l.src_ref in self._cells:
                g[l.dst_ref].append(l.src_ref)
        return g

    def _input_cids(self, cell: Cell) -> list[str]:
        return self._graph()[cell.cid]

    def _topo(self, cids: Iterable[str] | None = None) -> list[str]:
        g = self._graph()
        nodes = list(g) if cids is None else [c for c in cids if c in g]
        nodeset = set(nodes)
        order: list[str] = []
        seen: set[str] = set()

        def visit(n: str) -> None:
            if n in seen:
                return
            seen.add(n)
            for m in g[n]:
                if m in nodeset:
                    visit(m)
            order.append(n)

        for n in nodes:
            visit(n)
        return order

    def _ancestors(self, cid: str) -> set[str]:
        g = self._graph()
        out: set[str] = set()
        stack = list(g.get(cid, []))
        while stack:
            n = stack.pop()
            if n not in out:
                out.add(n)
                stack.extend(g[n])
        return out

    def _descendants(self, cid: str) -> set[str]:
        g = self._graph()
        rev: dict[str, list[str]] = {k: [] for k in g}
        for k, ins in g.items():
            for i in ins:
                rev[i].append(k)
        out: set[str] = set()
        stack = list(rev.get(cid, []))
        while stack:
            n = stack.pop()
            if n not in out:
                out.add(n)
                stack.extend(rev[n])
        return out

    def inputs(self, cell_uid: "str | Cell") -> list[Cell]:
        """Doğrudan bağlı üst hücreler (iç bağlantı + transfer)."""
        return [self._cells[x] for x in self._input_cids(self.get_cell(cell_uid))]

    def upstream(self, cell_uid: "str | Cell") -> list[Cell]:
        """Tüm üst hücreler (geçişli), bağımlılık sırasıyla."""
        c = self.get_cell(cell_uid)
        anc = self._ancestors(c.cid)
        return [self._cells[x] for x in self._topo(anc)]

    def downstream(self, cell_uid: "str | Cell") -> list[Cell]:
        """Tüm alt hücreler (geçişli), bağımlılık sırasıyla."""
        c = self.get_cell(cell_uid)
        return [self._cells[x] for x in self._topo(self._descendants(c.cid))]

    def topological_cells(self) -> list[Cell]:
        return [self._cells[x] for x in self._topo()]

    def _is_fulfilled_root(self, cell: Cell) -> bool:
        info = CELL_INFO[cell.type]
        return info.root_capable and (info.self_contained or any(cell.settings.get(k) for k in info.root_keys))

    def _refresh_fulfillment(self) -> None:
        """UNFULFILLED durumlarını yeniden değerlendir."""
        g = self._graph()
        dx_targets = {l.dst_ref for l in self.links.values() if l.kind == "dx"}
        for cid in self._topo():
            c = self._cells[cid]
            ins = g[cid]
            if CELL_INFO[c.type].dx:
                ok = cid in dx_targets
            elif ins:
                ok = all(self._cells[i].state != CellState.UNFULFILLED for i in ins)
            else:
                ok = self._is_fulfilled_root(c)
            if not ok:
                if c.state != CellState.UNFULFILLED:
                    self._set_state(c, CellState.UNFULFILLED, "Giriş verisi yok")
            elif c.state == CellState.UNFULFILLED:
                self._set_state(c, CellState.UPDATE_REQUIRED, "")

    def _after_structure(self) -> None:
        self._reindex()
        self._rebuild_derived_links()
        self._refresh_fulfillment()
        for dp in self.design_points:
            dp.state = "update"
        self._sync_requirements()
        self.emit("design_points")

    def _sync_requirements(self) -> None:
        """İsterler bağlantılarını eşitle (bağlanan araç katılır, bağı kopan geri döner; docs/ISTERLER.md)."""
        if self._req_sync:
            return
        from . import requirements as rq
        self._req_sync = True
        try:
            rq.sync_links(self)
        except Exception as exc:  # noqa: BLE001 - ister eşitlemesi yapısal işlemi bozmasın
            self.message(f"İsterler eşitlenemedi: {exc}", level="warning")
        finally:
            self._req_sync = False

    def _requirement_consumers_changed(self, cell: Cell) -> None:
        """İsterler değişince bağlı tasarım araçları 'güncelleme gerekiyor' olur (yalnız yenileme değil)."""
        if cell.type != CellType.REQUIREMENTS:
            return
        from . import requirements as rq
        for d in rq.consumers(self, cell):
            if d.state != CellState.UNFULFILLED:
                self._set_state(d, CellState.UPDATE_REQUIRED)

    def _unique_dirname(self, base: str) -> str:
        name, k = base, 0
        while name in self._used_dirnames:
            k += 1
            name = f"{base}-{k}"
        self._used_dirnames.add(name)
        return name

    def _new_cell(self, system: System, tindex: int, ctype: CellType, engine_id: str,
                  settings: dict | None = None) -> Cell:
        cid = f"{system.sid}:{tindex + 1}"
        k = 1
        while cid in self._cells:
            k += 1
            cid = f"{system.sid}:{tindex + 1}.{k}"
        t = get_template(system.template_id)
        sub = ctype.value if k == 1 else f"{ctype.value}-{k}"
        c = Cell(uid="", type=ctype, system=system.id, engine_id=engine_id, state=CellState.UPDATE_REQUIRED,
                 settings=copy.deepcopy(settings) if settings else {}, cid=cid, system_sid=system.sid,
                 dirname=f"{system.dirname}/{sub}", title=t.cell_title(ctype))
        self._cells[cid] = c
        return c

    def _delete_cell(self, cell: Cell) -> None:
        for p in [p for p in self.parameters.values() if p.owner_cid == cell.cid]:
            self._remove_parameter(p.id)
        for l in [l for l in self.links.values() if cell.cid in (l.src_ref, l.dst_ref)]:
            self._remove_link(l.id)
        for s in self._sys.values():
            if cell.cid in s.cell_ids:
                s.cell_ids.remove(cell.cid)
        self._cells.pop(cell.cid, None)

    def _release_cell(self, cell: Cell, system: System) -> None:
        """Hücreyi sistemden çıkar: paylaşılıyorsa sahiplik ilk paylaşana geçer, değilse silinir."""
        if cell.system_sid == system.sid:
            if cell.shared_sids:
                cell.system_sid = cell.shared_sids.pop(0)
                if cell.cid in system.cell_ids:
                    system.cell_ids.remove(cell.cid)
            else:
                self._delete_cell(cell)
        else:
            if system.sid in cell.shared_sids:
                cell.shared_sids.remove(system.sid)
            if cell.cid in system.cell_ids:
                system.cell_ids.remove(cell.cid)

    # ------------------------------------------------------------------ bağlantı planlama
    def _share_plan(self, t: SystemTemplate, src: Cell) -> tuple[dict[int, Cell], int]:
        """Paylaşım planı: şablon indeksi -> paylaşılacak hücre; ve paylaşım noktası indeksi."""
        if t.is_dx or src.type in (CellType.EXTERNAL_DATA, CellType.PARAMETERS) or CELL_INFO[src.type].dx or \
                CELL_INFO[src.type].self_contained:
            raise ValueError("Bu hücre paylaşılamaz")
        if src.type not in t.cells:
            raise ValueError(f"{t.title} şablonunda {src.type.value} hücresi yok")
        k = t.cells.index(src.type)
        if k == len(t.cells) - 1:
            raise ValueError("Paylaşımdan sonra yeni sistemin kendi hücresi kalmaz")
        owner = self._sys[src.system_sid]
        upto = owner.cell_ids[: owner.cell_ids.index(src.cid) + 1]
        avail = [self._cells[x] for x in upto]
        plan: dict[int, Cell] = {}
        for i in range(k + 1):
            match = [c for c in avail if c.type == t.cells[i]]
            if match:
                plan[i] = match[-1]
        for i, c in plan.items():
            if self._engine_family_clash(c.engine_id, t.engine_ids[t.cells[i]]):
                raise ValueError("MiHAD CFD (OpenFOAM) ve OSCAR Private hücreleri birbirine paylaşılamaz")
        return plan, k

    def _transfer_receiver_index(self, t: SystemTemplate, src: Cell) -> int | None:
        """transfer_from alıcısı: kaynak tipinin akabildiği ilk hücre (farklı tip öncelikli)."""
        if t.is_dx:
            return None
        allowed = CONNECTION_RULES.get(src.type, set())
        cands = [i for i, ct in enumerate(t.cells) if ct in allowed]
        ordered = [i for i in cands if t.cells[i] != src.type] + [i for i in cands if t.cells[i] == src.type]
        for i in ordered:
            if self._engine_accepts(t.engine_ids[t.cells[i]], src):
                return i
        return None

    def valid_drop_targets(self, template_id: str) -> dict[str, list[str]]:
        """GUI için: şablon bırakılabilecek hücreler {"share":[uid], "transfer":[uid]}.

        ``feeds_on_drop`` şablonlarında (Tasarım Araçları) ek anahtar ``"feed"``: yeni sistemin o hücreye veri
        VERECEĞİ (üst sistem olacağı) hücreler — `transfer_from_new(uid, template_id)` ile bağlanır."""
        t = get_template(template_id)
        out: dict[str, list[str]] = {"share": [], "transfer": []}
        if t.is_dx:
            return out
        for c in self.cells.values():
            try:
                self._share_plan(t, c)
                out["share"].append(c.uid)
            except ValueError:
                pass
            if self._transfer_receiver_index(t, c) is not None:
                out["transfer"].append(c.uid)
        if getattr(t, "feeds_on_drop", False):
            out["feed"] = [c.uid for c in self.cells.values() if self._feed_source_index(t, c) is not None]
        return out

    def _feed_source_index(self, t: SystemTemplate, dst: Cell) -> int | None:
        """transfer_from_new için: şablonun dst'ye veri verebilen son hücresinin indeksi (yoksa None)."""
        if t.is_dx:
            return None
        idx = [i for i, ct in enumerate(t.cells) if can_flow(ct, dst.type)]
        if not idx:
            return None
        if not multi_input(dst.type) and self._input_cids(dst):
            return None
        probe = Cell(uid="", type=t.cells[idx[-1]], system="", engine_id=t.engine_ids[t.cells[idx[-1]]])
        if not self._engine_accepts(dst.engine_id, probe):
            return None
        return idx[-1]

    def can_connect(self, src_uid: str, dst_uid: str, kind: str = "transfer") -> tuple[bool, str]:
        """Bağlantı geçerli mi; (sonuç, Türkçe gerekçe)."""
        try:
            if kind == "dx":
                d = self.get_cell(dst_uid)
                if src_uid != PARAMS or not CELL_INFO[d.type].dx:
                    return False, "dx bağı yalnız Parametre Kümesi → DOE/Optimizasyon"
                if any(l.kind == "dx" and l.dst_ref == d.cid for l in self.links.values()):
                    return False, "Zaten bağlı"
                return True, ""
            s, d = self.get_cell(src_uid), self.get_cell(dst_uid)
        except KeyError as exc:
            return False, str(exc)
        if s.cid == d.cid:
            return False, "Hücre kendisine bağlanamaz"
        if {x.sid for x in self.systems_showing(s)} & {x.sid for x in self.systems_showing(d)}:
            return False, "Aynı sistem içinde bağlantı kurulamaz"
        if s.cid in self._descendants(d.cid):
            return False, "Döngü oluşur"
        if kind == "share":
            if s.type != d.type or s.type in (CellType.EXTERNAL_DATA,) or CELL_INFO[s.type].dx or \
                    CELL_INFO[s.type].self_contained:
                return False, "Paylaşım yalnız aynı tipteki hücreler arasında"
            if d.shared_sids:
                return False, "Hedef hücre başka sistemlerce paylaşılıyor"
            if self._engine_family_clash(s.engine_id, d.engine_id):
                return False, "MiHAD CFD (OpenFOAM) ve OSCAR Private hücreleri birbirine paylaşılamaz"
            if s.cid in self._ancestors(d.cid):
                return False, "Kaynak zaten hedefin üstünde"
            return True, ""
        if kind != "transfer":
            return False, f"Bilinmeyen bağlantı türü: {kind}"
        if not can_flow(s.type, d.type):
            return False, f"{s.type.value} → {d.type.value} bağlantı kuralı yok"
        if any(l.kind == "transfer" and l.src_ref == s.cid and l.dst_ref == d.cid for l in self.links.values()):
            return False, "Zaten bağlı"
        if not multi_input(d.type) and self._input_cids(d):
            return False, "Hedef hücre tek kaynaklıdır ve zaten bağlı"
        if not self._engine_accepts(d.engine_id, s):
            return False, "Hedef motor bu veriyi kabul etmiyor"
        return True, ""

    def connection_targets(self, src_uid: str, kind: str = "transfer") -> list[str]:
        """GUI vurgusu için: src'den bağlanabilecek tüm hücre uid'leri."""
        return [c.uid for c in self.cells.values() if self.can_connect(src_uid, c.uid, kind)[0]]

    def transfer_to_new_templates(self, cell_uid: str) -> list[str]:
        """'Yeni Sisteme Veri Aktar' menüsü için uygun şablonlar."""
        c = self.get_cell(cell_uid)
        out = []
        from .registry import toolbox_templates
        for t in toolbox_templates():
            ok = self._transfer_receiver_index(t, c) is not None
            if not ok:
                try:
                    self._share_plan(t, c)
                    ok = True
                except ValueError:
                    pass
            if ok:
                out.append(t.id)
        return out

    def transfer_from_new_templates(self, cell_uid: str) -> list[str]:
        """'Yeniden Veri Al' menüsü için uygun şablonlar."""
        c = self.get_cell(cell_uid)
        if not multi_input(c.type) and self._input_cids(c):
            return []
        from .registry import toolbox_templates
        return [t.id for t in toolbox_templates() if not t.is_dx and any(can_flow(ct, c.type) for ct in t.cells)]

    # ------------------------------------------------------------------ sistem işlemleri
    @journaled
    def add_system(self, template_id: str, pos: tuple[float, float] = (0, 0), share_from: str | None = None,
                   transfer_from: str | None = None, title: str | None = None) -> System:
        """Sistem ekle (#1), paylaşımla (#2) ya da veri aktarımıyla (#3)."""
        t = get_template(template_id)
        if share_from and transfer_from:
            raise ValueError("share_from ve transfer_from birlikte verilemez")
        plan: dict[int, Cell] = {}
        k = -1
        recv = 0
        src: Cell | None = None
        if share_from:
            src = self.get_cell(share_from)
            plan, k = self._share_plan(t, src)
        if transfer_from:
            src = self.get_cell(transfer_from)
            r = self._transfer_receiver_index(t, src)
            if r is None:
                raise ValueError(f"{src.uid} verisi {t.title} sistemine aktarılamaz")
            recv = r
        s = System(id="", sid=uuid.uuid4().hex[:8], template_id=t.id, title=title or t.title,
                   pos=(float(pos[0]), float(pos[1])), dirname=self._unique_dirname(t.dirname))
        self._sys[s.sid] = s
        recv_cell: Cell | None = None
        for i, ct in enumerate(t.cells):
            if transfer_from and i < recv:
                continue
            if share_from and i <= k:
                if i in plan:
                    c = plan[i]
                    s.cell_ids.append(c.cid)
                    c.shared_sids.append(s.sid)
                continue
            c = self._new_cell(s, i, ct, t.engine_ids[ct])
            s.cell_ids.append(c.cid)
            if transfer_from and i == recv:
                recv_cell = c
        self._reindex()
        if recv_cell is not None and src is not None:
            self._add_link("transfer", src.cid, recv_cell.cid)
        if t.is_dx:
            self._add_link("dx", PARAMS, s.cell_ids[0])
        self._after_structure()
        self._init_new_cells([self._cells[c] for c in s.cell_ids if self._cells[c].system_sid == s.sid])
        self._apply_local_update_default([self._cells[c] for c in s.cell_ids if self._cells[c].system_sid == s.sid])
        self.emit("system_added", system=s.id, sid=s.sid)
        return s

    def _apply_local_update_default(self, cells: list[Cell]) -> None:
        """Yeni hücreler: proje Yerel Güncelleme kipindeyse uygun hücreler o kiple başlar."""
        from . import yerel_guncelleme as yg
        if not self.options.get(yg.PROJECT_KEY):
            return
        for c in cells:
            patch = yg.settings_for(c, True)
            if patch:
                c.settings.update(patch)

    def _init_new_cells(self, cells: list[Cell]) -> None:
        """Yeni hücreler için motorun isteğe bağlı ``init_cell(project, cell)`` kancası (ör. Swirler Designer:
        hücre dizinine proje-sahipli belge yazar ve varsayılan parametreleri yayınlar). Hata yeni sistemi bozmaz."""
        for c in cells:
            eng = self._engine(c.engine_id)
            fn = getattr(eng, "init_cell", None) if eng is not None else None
            if not callable(fn):
                continue
            try:
                fn(self, c)
            except Exception as exc:  # noqa: BLE001
                self.message(f"{c.uid}: hücre hazırlanamadı: {exc}", level="warning")

    @journaled
    def connect(self, src_uid: str, dst_uid: str, kind: str = "transfer") -> Link:
        """Var olan iki hücreyi bağla (#4); kural ihlalinde ValueError."""
        ok, why = self.can_connect(src_uid, dst_uid, kind)
        if not ok:
            raise ValueError(why)
        if kind == "dx":
            d = self.get_cell(dst_uid)
            l = self._add_link("dx", PARAMS, d.cid)
            self._after_structure()
            self._mark_changed(d)
            return l
        s, d = self.get_cell(src_uid), self.get_cell(dst_uid)
        if kind == "transfer":
            l = self._add_link("transfer", s.cid, d.cid)
            self._after_structure()
            self._mark_changed(d)
            return l
        # share: hedef sistemde d ve üstündeki aynı tipli kendi hücreleri s zinciriyle değiştir
        host = self._sys[d.system_sid]
        src_owner = self._sys[s.system_sid]
        avail = [self._cells[x] for x in src_owner.cell_ids[: src_owner.cell_ids.index(s.cid) + 1]]
        upto = host.cell_ids[: host.cell_ids.index(d.cid) + 1]
        for cid in upto:
            old = self._cells[cid]
            if old.system_sid != host.sid:
                continue
            match = [c for c in avail if c.type == old.type]
            if not match:
                continue
            new = match[-1]
            if old.shared_sids:
                raise ValueError(f"{old.uid} başka sistemlerce paylaşılıyor")
            for l in list(self.links.values()):
                if l.kind == "transfer" and l.src_ref == old.cid:
                    l.src_ref = new.cid
            host.cell_ids[host.cell_ids.index(cid)] = new.cid
            new.shared_sids.append(host.sid)
            self._delete_cell(old)
        self._after_structure()
        for c in self.system_cells(host):
            if c.system_sid == host.sid:
                self._mark_changed(c)
        lk = [l for l in self.links.values() if l.kind == "share" and l.dst_ref == "sys:" + host.sid
              and self._cells[l.src_ref].system_sid == s.system_sid]
        return lk[0]

    @journaled
    def transfer_to_new(self, cell_uid: str, template_id: str, pos: tuple[float, float] | None = None) -> System:
        """Sağ tık → Yeni Sisteme Veri Aktar (#5): transfer mümkünse transfer, değilse paylaşım."""
        c = self.get_cell(cell_uid)
        o = self._sys[c.system_sid]
        t = get_template(template_id)
        pos = pos or (o.pos[0] + 260.0, o.pos[1])
        if self._transfer_receiver_index(t, c) is not None:
            return self.add_system(template_id, pos, transfer_from=c.cid)
        return self.add_system(template_id, pos, share_from=c.cid)

    @journaled
    def transfer_from_new(self, cell_uid: str, template_id: str, pos: tuple[float, float] | None = None) -> System:
        """Sağ tık → Yeniden Veri Al (#5): yeni üst sistem kur ve hücreye bağla."""
        d = self.get_cell(cell_uid)
        t = get_template(template_id)
        idx = [i for i, ct in enumerate(t.cells) if can_flow(ct, d.type)]
        if not idx or t.is_dx:
            raise ValueError(f"{t.title} sistemi {d.uid} hücresine veri veremez")
        if not multi_input(d.type) and self._input_cids(d):
            raise ValueError(f"{d.uid} tek kaynaklıdır ve zaten bağlı")
        o = self._sys[d.system_sid]
        s = self.add_system(template_id, pos or (o.pos[0] - 260.0, o.pos[1]))
        src = self._cells[s.cell_ids[idx[-1]]]
        self._add_link("transfer", src.cid, d.cid)
        self._after_structure()
        self._mark_changed(d)
        return s

    @journaled
    def duplicate_system(self, sys_id: str, pos: tuple[float, float] | None = None) -> System:
        """Sistemi çoğalt (#6): paylaşılan üst hücreler paylaşımda kalır; kendi hücreleri kopyalanır."""
        src = self.get_system(sys_id)
        t = get_template(src.template_id)
        s = System(id="", sid=uuid.uuid4().hex[:8], template_id=t.id, title=f"Kopya - {src.title}",
                   pos=pos or (src.pos[0], src.pos[1] + 220.0), dirname=self._unique_dirname(t.dirname))
        self._sys[s.sid] = s
        cmap: dict[str, str] = {}
        for cid in src.cell_ids:
            c = self._cells[cid]
            if c.system_sid != src.sid:
                s.cell_ids.append(cid)
                c.shared_sids.append(s.sid)
                continue
            ti = t.cells.index(c.type) if c.type in t.cells else len(s.cell_ids)
            nc = self._new_cell(s, ti, c.type, c.engine_id, c.settings)
            s.cell_ids.append(nc.cid)
            cmap[cid] = nc.cid
        for old, new in cmap.items():
            for p in [p for p in self.parameters.values() if p.owner_cid == old]:
                np_ = Parameter(id=self._new_pid(), name=p.name, value=p.value, unit=p.unit,
                                direction=p.direction, key=p.key, owner_cid=new, description=p.description,
                                role=p.role)
                self.parameters[np_.id] = np_
                for dp in self.design_points:
                    dp.values[np_.id] = dp.values.get(p.id) if p.direction == "input" else None
            for l in list(self.links.values()):
                if l.kind == "transfer" and l.dst_ref == old and l.src_ref not in cmap:
                    self._add_link("transfer", l.src_ref, new)
        self._reindex()
        if t.is_dx:
            self._add_link("dx", PARAMS, s.cell_ids[0])
        self._after_structure()
        for new in cmap.values():
            nc = self._cells[new]
            if nc.state != CellState.UNFULFILLED:
                self._set_state(nc, CellState.UPDATE_REQUIRED, "")
        self.emit("parameters")
        self.emit("system_added", system=s.id, sid=s.sid)
        return s

    @journaled
    def replace_cell_source(self, cell_uid: str, template_id: str = "external_data") -> System:
        """'Değiştir' (#12): hücrenin üst kaynağını yeni bir (Dış Veri) sistemiyle değiştir.

        Hücrenin sistemindeki üst hücreler sistemden çıkarılır (paylaşılıyorsa sahiplik devredilir),
        gelen transfer bağlantıları silinir, yeni sistemin son uygun hücresi transfer ile bağlanır.
        """
        x = self.get_cell(cell_uid)
        t = get_template(template_id)
        idx = [i for i, ct in enumerate(t.cells) if can_flow(ct, x.type)]
        if not idx or t.is_dx:
            raise ValueError(f"{t.title} sistemi {x.uid} hücresine veri veremez")
        host = self._sys[x.system_sid]
        for cid in list(host.cell_ids[: host.cell_ids.index(x.cid)]):
            self._release_cell(self._cells[cid], host)
        for l in [l for l in self.links.values() if l.kind == "transfer" and l.dst_ref == x.cid]:
            self._remove_link(l.id)
        s = self.add_system(template_id, (host.pos[0] - 260.0, host.pos[1]))
        self._add_link("transfer", s.cell_ids[idx[-1]], x.cid)
        self._after_structure()
        self._mark_changed(x)
        return s

    @journaled
    def delete_system(self, sys_id: str) -> None:
        """Sistemi sil. Paylaşılan hücrelerin sahipliği ilk paylaşan sisteme geçer (ANSYS gibi)."""
        s = self.get_system(sys_id)
        letter, sid = s.id, s.sid
        affected: set[str] = set()
        for cid in list(s.cell_ids):
            affected |= self._descendants(cid)
        for cid in list(s.cell_ids):
            if cid in self._cells:
                self._release_cell(self._cells[cid], s)
        for l in [l for l in self.links.values() if l.dst_ref == "sys:" + sid]:
            self._remove_link(l.id)
        del self._sys[sid]
        self._after_structure()
        for cid in affected:
            if cid in self._cells:
                self._mark_changed(self._cells[cid])
        self.emit("system_removed", system=letter, sid=sid)

    @journaled
    def delete_link(self, link_id: str) -> None:
        """Bağlantıyı sil. share: alt sistem kendi hücresini (ayarlar kopyalanarak) geri alır."""
        l = self.links.get(link_id)
        if l is None:
            raise KeyError(f"Bağlantı bulunamadı: {link_id!r}")
        if l.kind == "transfer":
            dst = self._cells.get(l.dst_ref)
            self._remove_link(l.id)
            self._after_structure()
            if dst:
                self._mark_changed(dst)
        elif l.kind == "dx":
            self._remove_link(l.id)
            self._after_structure()
        elif l.kind == "param":
            for p in [p for p in self.parameters.values() if p.owner_cid == l.src_ref]:
                self._remove_parameter(p.id)
            self._after_structure()
            self.emit("parameters")
        elif l.kind == "share":
            host = self._sys[l.dst_ref[4:]]
            owner_sid = self._cells[l.src_ref].system_sid
            t = get_template(host.template_id)
            for i, cid in enumerate(list(host.cell_ids)):
                c = self._cells[cid]
                if c.system_sid != owner_sid:
                    continue
                ti = t.cells.index(c.type) if c.type in t.cells else i
                eid = t.engine_ids.get(c.type, c.engine_id)
                if t.id == "results" and is_retired_engine(c.engine_id):
                    eid = c.engine_id              # eski proje: Sonuçlar sistemi kendi (emekli) çözücüsünde kalır
                nc = self._new_cell(host, ti, c.type, eid, c.settings)
                host.cell_ids[i] = nc.cid
                c.shared_sids.remove(host.sid)
            self._after_structure()
            for c in self.system_cells(host):
                if c.system_sid == host.sid:
                    self._mark_changed(c)
        else:
            raise ValueError(f"Bilinmeyen bağlantı türü {l.kind}")

    @journaled
    def rename_system(self, sys_id: str, title: str) -> None:
        s = self.get_system(sys_id)
        s.title = str(title)
        self.emit("renamed", system=s.id, sid=s.sid, title=s.title)

    @journaled
    def move_system(self, sys_id: str, pos: tuple[float, float]) -> None:
        s = self.get_system(sys_id)
        s.pos = (float(pos[0]), float(pos[1]))
        self.emit("system_moved", system=s.id, sid=s.sid, pos=s.pos)

    @journaled
    def reset_cell(self, cell_uid: str) -> None:
        """Sıfırla: ayarlar, çıktılar ve dp0 hücre dizini temizlenir."""
        c = self.get_cell(cell_uid)
        d = self.dir / "dp0" / c.dirname
        if (d / ".detjob").is_dir():
            # hücre dizininde arka planda süren (ayrık) iş: dizin silinirse iş ve aracı yetim kalır
            from . import detjob
            try:
                job = detjob.find_active(d)
            except Exception:  # noqa: BLE001
                job = None
            if job is not None:
                raise ValueError(f"{c.uid} hücresinde arka planda bir iş sürüyor ({job.title or job.job_id}); "
                                 "sıfırlamadan önce işi durdurun")
        c.settings, c.outputs, c.last_out_params = {}, {}, {}
        if d.exists():
            shutil.rmtree(d, ignore_errors=True)
        self._set_state(c, CellState.UPDATE_REQUIRED, "")
        self._refresh_fulfillment()
        self._mark_changed(c)
        self.emit("cell_changed", cell=c.uid, cid=c.cid)

    # ------------------------------------------------------------------ durum
    def _mark_changed(self, cell: Cell) -> None:
        if cell.state != CellState.UNFULFILLED:
            self._set_state(cell, CellState.UPDATE_REQUIRED)
        for d in self.downstream(cell):
            if d.state in (CellState.UP_TO_DATE, CellState.INTERRUPTED):
                self._set_state(d, CellState.REFRESH_REQUIRED)
        self._requirement_consumers_changed(cell)
        changed = False
        for dp in self.design_points:
            if dp.state != "update":
                dp.state, changed = "update", True
        if changed:
            self.emit("design_points")

    @journaled
    def mark_changed(self, cell_uid: str) -> None:
        """Hücre girdisi/ayarı değişti: kendisi UPDATE_REQUIRED, alt hücreler ≥ REFRESH_REQUIRED."""
        self._mark_changed(self.get_cell(cell_uid))

    @journaled
    def set_cell_settings(self, cell_uid: str, settings: dict, replace: bool = False) -> None:
        """Hücre ayarlarını birleştir (replace=True: tamamen değiştir) ve değişiklik yay."""
        c = self.get_cell(cell_uid)
        if replace:
            c.settings = copy.deepcopy(dict(settings))
        else:
            c.settings.update(copy.deepcopy(dict(settings)))
        self._refresh_fulfillment()
        self._mark_changed(c)
        self.emit("cell_changed", cell=c.uid, cid=c.cid)

    @journaled
    def set_local_update(self, on: bool, cells: list[str] | None = None) -> list[str]:
        """Yerel güncelleme kipi (core/yerel_guncelleme.py): açıkken Ağ yalnız değişen bölgeyi yeniden ağlar, Çözüm
        önceki sonuçtan başlar; kapalıyken olağan davranış.

        `cells` verilmezse projedeki tüm uygun hücreler (polyMesher Ağ, MiHAD CFD Çözüm) değişir ve kip sonradan
        eklenen sistemlerin varsayılanı olur. Hücreler güncel olmayan duruma düşmez (kip girdiyi değiştirmez).
        Değişen hücrelerin uid listesini döndürür."""
        from . import yerel_guncelleme as yg
        on = bool(on)
        if cells is None:
            self.options[yg.PROJECT_KEY] = on
            targets = list(self._cells.values())
        else:
            targets = [self.get_cell(u) for u in cells]
            bad = [c.uid for c in targets if not yg.eligible(c)]
            if bad:
                raise ValueError("Yerel güncelleme yalnız polyMesher Ağ ve MiHAD CFD / MiHAD Corrected Çözüm hücrelerinde: "
                                 + ", ".join(bad))
        changed: list[str] = []
        for c in targets:
            patch = yg.settings_for(c, on)
            if patch and any(c.settings.get(k) != v for k, v in patch.items()):
                c.settings.update(patch)
                changed.append(c.uid)
                self.emit("cell_changed", cell=c.uid, cid=c.cid)
        self.emit("local_update", on=on, cells=changed)
        return changed

    def local_update_state(self) -> str:
        """"on" | "off" | "mixed" (uygun hücre yoksa yeni sistemlerin varsayılanı)."""
        from . import yerel_guncelleme as yg
        return yg.state(self._cells.values(), bool(self.options.get(yg.PROJECT_KEY)))

    @journaled
    def adopt_cell_result(self, cell_uid: str, settings: dict | None, outputs: dict, out_params: dict | None = None,
                          message: str = "") -> None:
        """Bileşen arayüzünde (GUI) üretilip kaydedilen sonucu hücre çıktısı olarak benimse (ANSYS: Meshing'de
        üretilen ağ). Yalnız geçerli tasarım noktası (DP0) için: hücre ayarları birleştirilir, çıktılar yazılır ve
        hücre GÜNCEL olur (motor çalıştırılmaz); alt hücreler ≥ YENİLEME GEREKİYOR, diğer DP'ler 'update'."""
        c = self.get_cell(cell_uid)
        if c.state == CellState.UNFULFILLED:
            raise ValueError(f"{c.uid}: giriş verisi yok, sonuç benimsenemez")
        if settings:
            c.settings.update(copy.deepcopy(dict(settings)))
        c.outputs = copy.deepcopy(dict(outputs or {}))
        outp = copy.deepcopy(dict(out_params or {}))
        c.last_out_params = copy.deepcopy(outp)
        dp0 = self.dp0()
        for p in self.parameters.values():
            if p.owner_cid == c.cid and p.direction == "output" and (p.key or p.name) in outp:
                p.value = outp[p.key or p.name]
                dp0.values[p.id] = p.value
        self._recompute_derived()
        self._set_state(c, CellState.UP_TO_DATE, message or "")
        for d in self.downstream(c):
            if d.state in (CellState.UP_TO_DATE, CellState.INTERRUPTED):
                self._set_state(d, CellState.REFRESH_REQUIRED)
        self._requirement_consumers_changed(c)
        for dp in self.design_points:
            if dp is not dp0:
                dp.state = "update"
        dp0.state = "uptodate" if all(x.state == CellState.UP_TO_DATE for x in self._cells.values()
                                      if not CELL_INFO[x.type].dx and x.state != CellState.UNFULFILLED) else "update"
        self.emit("cell_changed", cell=c.uid, cid=c.cid)
        self.emit("parameters")
        self.emit("design_points")

    # ------------------------------------------------------------------ parametreler
    def _new_pid(self) -> str:
        pid = f"P{self._next_pid}"
        self._next_pid += 1
        return pid

    @property
    def parameter_set(self) -> ParameterSet:
        return ParameterSet(self.parameters)

    def dp0(self) -> DesignPoint:
        return self.design_points[0]

    def get_design_point(self, name: str) -> DesignPoint:
        for dp in self.design_points:
            if dp.name.upper() == str(name).upper():
                return dp
        raise KeyError(f"Tasarım noktası yok: {name!r}")

    def find_parameter(self, ref: str) -> Parameter:
        """P-id ya da ad ile parametre."""
        if ref in self.parameters:
            return self.parameters[ref]
        for p in self.parameters.values():
            if p.name == ref:
                return p
        raise KeyError(f"Parametre bulunamadı: {ref!r}")

    def cell_parameters(self, cell_uid: str, direction: str | None = None) -> list[Parameter]:
        c = self.get_cell(cell_uid)
        return [p for p in self.parameters.values()
                if p.owner_cid == c.cid and (direction is None or p.direction == direction)]

    def _recompute_derived(self) -> None:
        ps = self.parameter_set
        for dp in self.design_points:
            dp.values = ps.evaluate_derived(dp.values)
        dp0 = self.dp0()
        for p in ps.derived():
            p.value = dp0.values.get(p.id)

    def _remove_parameter(self, pid: str) -> None:
        self.parameters.pop(pid, None)
        for dp in self.design_points:
            dp.values.pop(pid, None)
        self._recompute_derived()

    @journaled
    def expose_parameter(self, cell_uid: str, key: str, name: str, value: Value, unit: str = "",
                         direction: str = "input") -> Parameter:
        """Hücre parametresini Parametre Kümesi'ne aç (#7). Aynı hücre+anahtar varsa onu döndürür."""
        if direction not in ("input", "output"):
            raise ValueError("direction 'input' ya da 'output' olmalı")
        c = self.get_cell(cell_uid)
        for p in self.parameters.values():
            if p.owner_cid == c.cid and p.key == key and p.direction == direction:
                return p
        v = to_value(value)
        p = Parameter(id=self._new_pid(), name=name, value=v, unit=unit, direction=direction,
                      owner=c.uid, key=key, owner_cid=c.cid)
        self.parameters[p.id] = p
        for i, dp in enumerate(self.design_points):
            dp.values[p.id] = v if (direction == "input" or i == 0) else None
        self._rebuild_derived_links()
        self._recompute_derived()
        self.emit("parameters")
        self.emit("design_points")
        return p

    @journaled
    def unexpose_parameter(self, pid: str) -> None:
        if pid not in self.parameters:
            raise KeyError(f"Parametre yok: {pid!r}")
        self._remove_parameter(pid)
        self._rebuild_derived_links()
        self.emit("parameters")
        self.emit("design_points")

    @journaled
    def set_parameter(self, pid: str, value: Value) -> None:
        """Giriş parametresinin geçerli (DP0) değerini değiştir; sahibi hücre UPDATE_REQUIRED olur."""
        p = self.find_parameter(pid)
        if p.direction != "input":
            raise ValueError(f"{p.id} giriş parametresi değil")
        p.value = to_value(value)
        dp0 = self.dp0()
        dp0.values[p.id] = p.value
        self._recompute_derived()
        dp0.state = "update"
        if p.owner_cid in self._cells:
            c = self._cells[p.owner_cid]
            if c.state != CellState.UNFULFILLED:
                self._set_state(c, CellState.UPDATE_REQUIRED)
            for d in self.downstream(c):
                if d.state in (CellState.UP_TO_DATE, CellState.INTERRUPTED):
                    self._set_state(d, CellState.REFRESH_REQUIRED)
            if c.type == CellType.REQUIREMENTS:
                from . import requirements as rq
                rq.mirror_parameter(self, c, p)
                self._requirement_consumers_changed(c)
        self.emit("parameters")
        self.emit("design_points")

    # ------------------------------------------------------------------ isterler (docs/ISTERLER.md)
    def _req_cell(self, cell_uid: str) -> Cell:
        c = self.get_cell(cell_uid)
        if c.type != CellType.REQUIREMENTS:
            raise ValueError(f"{c.uid} bir İsterler hücresi değil")
        return c

    def requirements(self, cell_uid: str) -> list[dict]:
        """İster kayıtları (DP0 sınırları; kopya)."""
        from . import requirements as rq
        return rq.effective_records(self, self._req_cell(cell_uid))

    def _store_requirements(self, c: Cell, lst: list[dict], limits: dict[str, dict] | None = None) -> None:
        from . import requirements as rq
        ids = [r["id"] for r in lst]
        dup = {i for i in ids if ids.count(i) > 1}
        if dup or any(not i for i in ids):
            raise ValueError("İster kimlikleri boş olamaz ve tekil olmalı: " + ", ".join(sorted(dup)))
        c.settings["requirements"] = lst
        for rid, f in (limits or {}).items():
            rq.set_record_limits_from_dp0(self, c, rid, f)
        rq.sync_parameters(self, c)
        self._recompute_derived()
        self._mark_changed(c)
        self.emit("cell_changed", cell=c.uid, cid=c.cid)
        self.emit("design_points")

    @journaled
    def set_requirement(self, cell_uid: str, rid: str, **fields: Any) -> dict:
        """İsteri ekle/değiştir (journal: ``wb.set_requirement('C1', 'IST-001', sinir=48.0)``). Kaydı döndürür."""
        from . import requirements as rq
        c = self._req_cell(cell_uid)
        lst = rq.records(c)
        bad = set(fields) - set(rq.FIELDS)
        if bad:
            raise ValueError("Bilinmeyen ister alanı: " + ", ".join(sorted(bad)))
        i = next((k for k, r in enumerate(lst) if r["id"] == rid), None)
        if i is None:
            lst.append(rq.normalize({"id": rid, **fields}))
            i = len(lst) - 1
        else:
            lst[i] = rq.normalize({**lst[i], **fields})
        lim = {k: lst[i].get(k) for k in ("sinir", "alt", "ust") if k in fields}
        self._store_requirements(c, lst, {lst[i]["id"]: lim} if lim else None)
        return dict(lst[i])

    @journaled
    def add_requirement(self, cell_uid: str, **fields: Any) -> dict:
        """Yeni ister (kimlik verilmezse sıradaki IST-nnn)."""
        from . import requirements as rq
        c = self._req_cell(cell_uid)
        rid = fields.pop("id", None) or rq.next_id(rq.records(c))
        with self.journal.suspended():
            return self.set_requirement(c.uid, rid, **fields)

    @journaled
    def remove_requirement(self, cell_uid: str, rid: str) -> None:
        from . import requirements as rq
        c = self._req_cell(cell_uid)
        lst = [r for r in rq.records(c) if r["id"] != rid]
        self._store_requirements(c, lst)

    @journaled
    def set_requirements(self, cell_uid: str, records: list[dict]) -> None:
        """Tüm ister listesini değiştir (düzenleyici, içe aktarım). Sınırlar DP0 değeri olur."""
        from . import requirements as rq
        c = self._req_cell(cell_uid)
        lst = [rq.normalize(r) for r in records]
        for r in lst:
            if not r["id"]:
                r["id"] = rq.next_id(lst)
        self._store_requirements(c, lst, {r["id"]: {k: r.get(k) for k in rq.slots(r)} for r in lst})

    def requirements_report(self, cell_uid: str, out_dir: str | os.PathLike | None = None) -> tuple[Path, Path]:
        """Uygunluk Raporu (HTML + CSV) yollarını döndür."""
        from . import requirements as rq
        return rq.write_report(self, self._req_cell(cell_uid), out_dir)

    @journaled
    def add_derived_parameter(self, name: str, expression: str, unit: str = "") -> Parameter:
        """Türetilmiş parametre (ifade yalnız P-id, sayı, + - * / ** ( ), math)."""
        refs = expression_refs(expression)
        missing = refs - set(self.parameters)
        if missing:
            raise ExpressionError(f"Tanımsız parametre(ler): {', '.join(sorted(missing))}")
        p = Parameter(id=self._new_pid(), name=name, value=None, unit=unit, direction="derived",
                      expression=expression)
        self.parameters[p.id] = p
        try:
            self.parameter_set.derived_order()
        except ExpressionError:
            del self.parameters[p.id]
            raise
        self._recompute_derived()
        self.emit("parameters")
        self.emit("design_points")
        return p

    @journaled
    def set_parameter_expression(self, pid: str, expression: str) -> None:
        p = self.find_parameter(pid)
        if p.direction != "derived":
            raise ValueError(f"{p.id} türetilmiş değil")
        missing = expression_refs(expression) - set(self.parameters)
        if missing or p.id in expression_refs(expression):
            raise ExpressionError("Geçersiz başvuru: " + ", ".join(sorted(missing or {p.id})))
        old, p.expression = p.expression, expression
        try:
            self.parameter_set.derived_order()
        except ExpressionError:
            p.expression = old
            raise
        self._recompute_derived()
        self.emit("parameters")

    @journaled
    def rename_parameter(self, pid: str, name: str) -> None:
        self.find_parameter(pid).name = str(name)
        self.emit("parameters")

    def evaluate(self, expression: str, dp: str = "DP0") -> float:
        """İfadeyi bir DP'nin değerleriyle değerlendir (GUI ifade kutusu için)."""
        return safe_eval(expression, self.dp_values(dp))

    # ------------------------------------------------------------------ tasarım noktaları
    def dp_values(self, name: str = "DP0") -> dict[str, Value]:
        """DP değerleri (türetilmişler dahil)."""
        dp = self.get_design_point(name)
        return self.parameter_set.evaluate_derived(dp.values)

    @journaled
    def add_design_point(self, values: dict[str, Value] | None = None, name: str | None = None,
                         retain: bool = False, source: str = "") -> DesignPoint:
        """DP ekle: DP0 girişleri kopyalanır, values (P-id ya da ad -> değer) üstüne yazılır."""
        name = name or next_dp_name(d.name for d in self.design_points)
        if any(d.name.upper() == name.upper() for d in self.design_points):
            raise ValueError(f"{name} zaten var")
        base = {pid: (v if self.parameters[pid].direction == "input" else None)
                for pid, v in self.dp0().values.items() if pid in self.parameters}
        for k, v in (values or {}).items():
            p = self.find_parameter(k)
            if p.direction != "input":
                raise ValueError(f"{p.id} giriş parametresi değil")
            base[p.id] = to_value(v)
        dp = DesignPoint(name=name, values=self.parameter_set.evaluate_derived(base), state="update",
                         retain=retain, source=source)
        self.design_points.append(dp)
        self.emit("design_points")
        return dp

    @journaled
    def remove_design_point(self, name: str) -> None:
        dp = self.get_design_point(name)
        if dp is self.dp0():
            raise ValueError("DP0 silinemez")
        self.design_points.remove(dp)
        self.emit("design_points")

    @journaled
    def duplicate_design_point(self, name: str) -> DesignPoint:
        dp = self.get_design_point(name)
        vals = {k: v for k, v in dp.values.items()
                if k in self.parameters and self.parameters[k].direction == "input"}
        return self.add_design_point(vals, retain=dp.retain)

    @journaled
    def set_dp_value(self, name: str, pid: str, value: Value) -> None:
        dp = self.get_design_point(name)
        if dp is self.dp0():
            self.set_parameter(pid, value)
            return
        p = self.find_parameter(pid)
        if p.direction != "input":
            raise ValueError(f"{p.id} giriş parametresi değil")
        dp.values[p.id] = to_value(value)
        dp.values = self.parameter_set.evaluate_derived(dp.values)
        dp.state = "update"
        self.emit("design_points")

    @journaled
    def set_dp_retain(self, name: str, retain: bool) -> None:
        self.get_design_point(name).retain = bool(retain)
        self.emit("design_points")

    @journaled
    def set_current_design_point(self, name: str) -> None:
        """Bir DP'nin girişlerini DP0'a (geçerli) kopyala ('Geçerli Yap')."""
        dp = self.get_design_point(name)
        for pid, v in dp.values.items():
            p = self.parameters.get(pid)
            if p is not None and p.direction == "input" and v != p.value:
                self.set_parameter(pid, v)

    # ------------------------------------------------------------------ dizinler
    def cell_dir(self, cell_uid: str, dp: str = "dp0", create: bool = True) -> Path:
        """Hücre çalışma dizini: <proje>_files/<dp>/<SİSTEM-DİZİNİ>/<hücre-tipi>/ (paylaşımda sahibinin)."""
        c = self.get_cell(cell_uid)
        d = self.dir / dp_dirname(dp) / Path(*c.dirname.split("/"))
        if create:
            d.mkdir(parents=True, exist_ok=True)
        return d

    def user_files_dir(self) -> Path:
        d = self.dir / "user_files"
        d.mkdir(parents=True, exist_ok=True)
        return d

    # ------------------------------------------------------------------ kaydet / aç
    def _map_strings(self, obj: Any, fn: Callable[[str], str]) -> Any:
        if isinstance(obj, str):
            return fn(obj)
        if isinstance(obj, dict):
            return {k: self._map_strings(v, fn) for k, v in obj.items()}
        if isinstance(obj, (list, tuple)):
            return [self._map_strings(v, fn) for v in obj]
        return obj

    @staticmethod
    def _relativizer(base: Path) -> Callable[[str], str]:
        def norm(x: str) -> str:
            x = x.replace("\\", "/")
            # Windows yolları (sürücü harfi) büyük/küçük harfe duyarsız karşılaştırılır; Qt iletişim kutuları '/' döndürür
            return x.casefold() if (len(x) > 1 and x[1] == ":") or x.startswith("//") else x

        bases = []
        for b in {str(base), str(base.resolve()) if base.exists() else str(base)}:
            bases.append((b.replace("\\", "/").rstrip("/"), norm(b).rstrip("/")))

        def fn(s: str) -> str:
            ns, nn = s.replace("\\", "/"), norm(s)
            for b, nb in bases:
                if nn == nb:
                    return FILES_TOKEN.rstrip("/")
                if nn.startswith(nb + "/"):
                    return FILES_TOKEN + ns[len(b) + 1:]
            return s
        return fn

    @staticmethod
    def _absolutizer(base: Path) -> Callable[[str], str]:
        def fn(s: str) -> str:
            if s == FILES_TOKEN.rstrip("/"):
                return str(base)
            if s.startswith(FILES_TOKEN):
                return str(base.joinpath(*s[len(FILES_TOKEN):].split("/")))
            return s
        return fn

    def to_dict(self) -> dict:
        """JSON gösterimi (hücre dizini altındaki yollar '@files/...' biçiminde göreli)."""
        rel = self._relativizer(self.dir)
        return {
            "format": FORMAT,
            "app": "MiHAD Workbench",
            "counters": {"next_pid": self._next_pid, "next_link": self._next_link},
            "used_dirnames": sorted(self._used_dirnames),
            "systems": [{"sid": s.sid, "template_id": s.template_id, "title": s.title, "pos": list(s.pos),
                         "cell_ids": list(s.cell_ids), "dirname": s.dirname} for s in self._sys.values()],
            "cells": [{"cid": c.cid, "type": c.type.value, "system_sid": c.system_sid, "engine_id": c.engine_id,
                       "state": c.state.value, "settings": self._map_strings(c.settings, rel),
                       "outputs": self._map_strings(c.outputs, rel),
                       "last_out_params": self._map_strings(c.last_out_params, rel),
                       "shared_sids": list(c.shared_sids), "message": c.message, "dirname": c.dirname,
                       "title": c.title} for c in self._cells.values()],
            "links": [{"id": l.id, "kind": l.kind, "src_ref": l.src_ref, "dst_ref": l.dst_ref}
                      for l in self.links.values()],
            "parameters": [p.to_dict() for p in self.parameters.values()],
            "design_points": [d.to_dict() for d in self.design_points],
            "options": copy.deepcopy(self.options),
        }

    def _load_dict(self, data: dict) -> None:
        if data.get("format") != FORMAT:
            raise ValueError(f"Desteklenmeyen proje biçimi: {data.get('format')!r}")
        ab = self._absolutizer(self.dir)
        self._next_pid = int(data.get("counters", {}).get("next_pid", 1))
        self._next_link = int(data.get("counters", {}).get("next_link", 1))
        self._used_dirnames = set(data.get("used_dirnames", []))
        self._sys = {}
        for s in data.get("systems", []):
            self._sys[s["sid"]] = System(id="", sid=s["sid"], template_id=s["template_id"], title=s["title"],
                                         pos=tuple(s.get("pos", (0, 0))), cell_ids=list(s["cell_ids"]),
                                         dirname=s.get("dirname", ""))
        self._cells = {}
        for c in data.get("cells", []):
            self._cells[c["cid"]] = Cell(
                uid="", type=CellType(c["type"]), system="", engine_id=c["engine_id"],
                state=CellState(c.get("state", "update")), settings=self._map_strings(c.get("settings", {}), ab),
                outputs=self._map_strings(c.get("outputs", {}), ab), message=c.get("message", ""),
                cid=c["cid"], system_sid=c["system_sid"], shared_sids=list(c.get("shared_sids", [])),
                last_out_params=self._map_strings(c.get("last_out_params", {}), ab),
                dirname=c.get("dirname", ""), title=c.get("title", ""))
        self.links = {l["id"]: Link(l["id"], l["kind"], "", "", l["src_ref"], l["dst_ref"])
                      for l in data.get("links", [])}
        self.parameters = {p["id"]: Parameter.from_dict(p) for p in data.get("parameters", [])}
        dps = [DesignPoint.from_dict(d) for d in data.get("design_points", [])]
        self.design_points = dps or [DesignPoint("DP0", state="update", retain=True)]
        self.options = dict(data.get("options") or {})
        for c in self._cells.values():   # yarıda kalmış güncellemeler
            if c.state == CellState.PENDING:
                c.state = CellState.INTERRUPTED
        self._quiet += 1
        try:
            self._reindex()
        finally:
            self._quiet -= 1

    @journaled
    def save(self, path: str | os.PathLike | None = None) -> Path:
        """Projeyi .wbpj olarak kaydet; farklı konuma kayıtta _files dizini kopyalanır."""
        if path is None and self.path is None:
            raise ValueError("Proje yolu yok: save(path) kullanın")
        new_path = Path(path).resolve() if path else self.path
        assert new_path is not None
        if new_path.suffix.lower() != ".wbpj":
            new_path = new_path.with_suffix(".wbpj")
        new_dir = self.files_dir_for(new_path)
        data = self.to_dict()
        if new_dir.resolve() != self.dir.resolve():
            if self.dir.exists():
                # .detjob/: ayrık iş kayıtları eski konuma bağlıdır (çapa); kopyalanmaz
                shutil.copytree(self.dir, new_dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns(".detjob"))
            self.dir = new_dir
            ab = self._absolutizer(new_dir)
            for c, cd in zip(self._cells.values(), data["cells"]):
                c.settings = self._map_strings(cd["settings"], ab)
                c.outputs = self._map_strings(cd["outputs"], ab)
                c.last_out_params = self._map_strings(cd["last_out_params"], ab)
        new_dir.mkdir(parents=True, exist_ok=True)
        new_path.parent.mkdir(parents=True, exist_ok=True)
        tmp = new_path.with_suffix(".wbpj.tmp")
        tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")
        fsutil.replace(tmp, new_path)     # Windows kilidinde kısa geri çekilmeli yeniden deneme
        self.path = new_path
        self.journal.save(new_dir / "journal.py")
        self.message(f"Proje kaydedildi: {new_path}")
        return new_path

    @classmethod
    def load(cls, path: str | os.PathLike) -> "Project":
        p = Path(path).resolve()
        data = json.loads(p.read_text(encoding="utf-8"))
        prj = cls(p)
        prj._load_dict(data)
        jf = prj.dir / "journal.py"
        if jf.exists():   # önceki oturumların günlüğü korunur, yeni satırlar eklenir
            prj.journal.lines = [ln for ln in jf.read_text(encoding="utf-8").splitlines()
                                 if ln.strip() and not ln.lstrip().startswith("#")]
        prj.emit("project_loaded", path=str(p))
        return prj

    @journaled
    def archive(self, zip_path: str | os.PathLike) -> Path:
        """Kaydet ve .wbpz (zip: wbpj + _files) arşivi oluştur (#15)."""
        if self.path is None:
            raise ValueError("Arşivlemeden önce proje kaydedilmeli")
        self.save()
        assert self.path is not None
        zp = Path(zip_path)
        if zp.suffix.lower() != ".wbpz":
            zp = zp.with_suffix(".wbpz")
        zp.parent.mkdir(parents=True, exist_ok=True)
        root = self.path.parent
        with zipfile.ZipFile(zp, "w", zipfile.ZIP_DEFLATED) as zf:
            zf.write(self.path, self.path.name)
            if self.dir.exists():
                for f in sorted(self.dir.rglob("*")):
                    # .detjob/: ayrık iş kayıtları (süreç kimlikleri, kilitler) arşive girmez
                    if f.is_file() and ".detjob" not in f.relative_to(self.dir).parts:
                        zf.write(f, f.relative_to(root).as_posix())
        return zp

    @classmethod
    def restore(cls, zip_path: str | os.PathLike, target_dir: str | os.PathLike) -> "Project":
        """Arşivi target_dir'e aç ve projeyi yükle."""
        target = Path(target_dir).resolve()
        target.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            for m in zf.infolist():
                dest = (target / m.filename).resolve()
                if target not in dest.parents and dest != target:
                    raise ValueError(f"Arşivde güvensiz yol: {m.filename}")
            zf.extractall(target)
        wbpj = sorted(target.glob("*.wbpj"))
        if not wbpj:
            raise ValueError("Arşivde .wbpj bulunamadı")
        return cls.load(wbpj[0])

    # ------------------------------------------------------------------ özet
    def summary(self) -> str:
        """Hata ayıklama/batch için metin özeti."""
        lines = []
        for s in self._sys.values():
            cells = ", ".join(
                f"{self._cells[c].uid}{'' if self._cells[c].system_sid == s.sid else '(paylaşılan)'}"
                f":{self._cells[c].type.value}:{self._cells[c].state.value}" for c in s.cell_ids)
            lines.append(f"{s.id} [{s.template_id}] {s.title}: {cells}")
        for l in self.links.values():
            lines.append(f"  {l.id} {l.kind}: {l.src} -> {l.dst}")
        return "\n".join(lines)

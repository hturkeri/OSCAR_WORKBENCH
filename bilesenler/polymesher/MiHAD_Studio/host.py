"""Extra toolbox entries exist only in this Workbench process."""
from copy import deepcopy
from contextvars import ContextVar
from functools import wraps
from pathlib import Path
from PySide6.QtCore import QProcess
from PySide6.QtWidgets import QPushButton, QMessageBox
from workbench.core import registry
from workbench.ui.controller import ProjectController
from workbench.ui.mainwindow import MainWindow
from start import command, HOME

TILES = {"studio_analysis": ("fluid_flow_corrected", "MiHAD Studio • Analiz"),
         "studio_cfd": ("mihad_corrected", "MiHAD Studio • CFD")}
KEY = "mihad_studio_systems_v1"
_route = ContextVar("studio_editor", default=False)


def tiles():
    for code, (base, name) in TILES.items():
        if code in registry.TEMPLATES:
            continue
        t = deepcopy(registry.TEMPLATES[base])
        t.title, t.id = name, code
        t.description = "Studio ile aç • " + " → ".join(t.cell_title(c) for c in t.cells)
        registry.TEMPLATES[code] = t
        next(ids for _, ids in registry.TOOLBOX if base in ids).insert(0, code)


def is_studio(ctx):
    return ctx.cell.system_sid in ctx.project.options.get(KEY, [])


def route_method(method):
    @wraps(method)
    def routed(ctx, *args, **kwargs):
        token = _route.set(is_studio(ctx))
        try:
            return method(ctx, *args, **kwargs)
        finally:
            _route.reset(token)
    return routed


def route_command(native):
    @wraps(native)
    def editor(settings, case_dir):
        if _route.get():
            return command(case_dir, "--no-launcher")
        return native(settings, case_dir)
    editor.studio_router = True
    return editor


class StudioController(ProjectController):
    def __init__(self):
        super().__init__()
        # Keep the native edit transaction, environment, job watcher and save handshake.
        from workbench.engines import setup_oscar, solution_oscar, results_oscar
        for mod, role, methods in [(setup_oscar, "setup", ("edit",)),
                                    (solution_oscar, "solution", ("edit", "watch")),
                                    (results_oscar, "results", ("viewer_command",))]:
            if not getattr(mod.foamstudio_command, "studio_router", False):
                mod.foamstudio_command = route_command(mod.foamstudio_command)
            engine = self.engines.get("oscar_corrected_" + role)
            for method in methods:
                setattr(engine, method, route_method(getattr(engine, method)))

    def add_system(self, template_id, pos=(0., 0.), share_from=None, transfer_from=None):
        if template_id not in TILES:
            return super().add_system(template_id, pos, share_from, transfer_from)
        base, name = TILES[template_id]

        def create():
            # Keep a normal template ID for saved projects and detached workers.
            system = self.project.add_system(base, tuple(map(float, pos)), share_from, transfer_from, title=name)
            self.project.options.setdefault(KEY, []).append(system.sid)
            return system
        return self._op("Studio sistemi eklenemedi", create)


    def _studio_transfer(self, operation, uid, tid, pos=None):
        base,title = TILES[tid]
        def create():
            system = operation(uid,base,pos)
            self.project.options.setdefault(KEY,[]).append(system.sid)
            self.project.rename_system(system.sid,title)
            return system
        return self._op("Studio aktarımı başarısız",create)

    def transfer_to_new(self, uid, tid):
        if tid in TILES:
            return self._studio_transfer(self.project.transfer_to_new,uid,tid)
        return super().transfer_to_new(uid,tid)

    def transfer_from_new(self, uid, tid, pos=None):
        if tid in TILES:
            return self._studio_transfer(self.project.transfer_from_new,uid,tid,pos)
        return super().transfer_from_new(uid,tid,pos)

    def duplicate_system(self, sid):
        if self.project.get_system(sid).sid not in self.project.options.get(KEY,[]):
            return super().duplicate_system(sid)
        def create():
            duplicate = self.project.duplicate_system(sid)
            self.project.options[KEY].append(duplicate.sid)
            return duplicate
        return self._op("Studio sistemi çoğaltılamadı",create)


class StudioHost(MainWindow):
    def __init__(self):
        tiles()
        super().__init__(controller=StudioController())
        self.studio_button = QPushButton("MiHAD Studio aç")
        self.studio_button.setStyleSheet("QPushButton{background:#075d66;color:white;font-weight:600;"
            "padding:6px 12px;border:0;border-radius:4px}QPushButton:hover{background:#117881}")
        self.studio_button.setToolTip("Bağımsız CFD oturumu aç")
        self.studio_button.clicked.connect(self.open_studio)
        self.toolbox.layout().insertWidget(0, self.studio_button)
        menu = self.menuBar().addMenu("Studio")
        menu.addAction("Yeni Studio analizi", lambda: self.add_from_toolbox("studio_analysis"))
        menu.addAction("MiHAD Studio'yu aç", self.open_studio)

    def add_from_toolbox(self, tid):
        system = super().add_from_toolbox(tid)
        if tid in TILES and system:
            from PySide6.QtCore import QTimer
            QTimer.singleShot(80, self.view.zoom_fit)
        return system

    def open_studio(self):
        exe, *args = command("--no-launcher")
        ok, _ = QProcess.startDetached(exe, args, str(HOME))
        if not ok:
            QMessageBox.warning(self, "MiHAD Studio", "Python başlatılamadı. " + exe)


def workbench(args):
    from workbench.app import create_app
    app = create_app(["MiHAD Studio"])
    win = StudioHost()
    if args and args[0].lower().endswith(".wbpj"):
        win.open_project(str(Path(args[0]).resolve()))
    win.show()
    from bootcheck import event_loop
    return event_loop(app,win)

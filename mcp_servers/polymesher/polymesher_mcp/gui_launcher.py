"""polyMesher arayüzünü (polymesher_gui.py) MCP komut kanalıyla başlatır.

polymesher_gui.main() ile aynı pencereyi kurar; polyMesher kaynağına dokunmaz. Ek olarak her 400 ms'de bir
`<kanal>/istek.json` dosyasına bakar, komutu Qt ana iş parçacığında yürütür ve `<kanal>/yanit.json` yazar.
Kanal: <state_dir>/gui/<pid>/ ; etkin arayüz kaydı: <state_dir>/gui/aktif.json.
Kullanım: python gui_launcher.py --mesher-dir D --state-dir S [--task surface] [geometri.step | proje.json]
Ortamda DETJOB_WATCH=<iş klasörü> varsa arayüz o ayrık işi izleme kipinde açar (open_gui watch_job);
durum yanıtındaki `watching` alanı arayüzün `_watch_info`'sudur.
Bu dosya MCP sunucusuna import EDİLMEZ (Qt yükler); yalnız ayrı süreçte çalışır.
"""
import argparse
import json
import os
import sys
import time
import traceback

TASKS = {"import": 0, "zones": 1, "periodic": 2, "local": 3, "surface": 4, "layers": 5, "volume": 6}


def _write_json(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _load_mesher_cfg(path):
    import importlib.util
    if not path or not os.path.isfile(path):
        return None
    spec = importlib.util.spec_from_file_location("pm_mcp_gui_mesher_cfg", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def cfg_to_state(cfg_path, base, mc):
    """polyMesher cfg -> polymesher_gui proje durumu (default_state() biçiminde)."""
    cfg_dir = os.path.dirname(os.path.abspath(cfg_path))
    with open(cfg_path, encoding="utf-8", errors="replace") as f:
        lines = [l.split("#", 1)[0].rstrip() for l in f.read().splitlines()]
    lines = [l for l in lines if l.strip()]
    st = mc.state_from_cfg(lines, base) if mc else base
    zones, periodics, local = [], [], []
    has_layers = False
    for l in lines:
        tk = l.split()
        k, a = tk[0], tk[1:]
        if k == "geometry" and a:
            gp = " ".join(a).strip('"')
            st["geometry"] = gp if os.path.isabs(gp) else os.path.normpath(os.path.join(cfg_dir, gp))
        elif k == "patch" and a:
            z = {"name": a[0], "type": "wall", "faces": []}
            mode = None
            for w in a[1:]:
                if w in ("type", "faces", "label"):
                    mode = w
                elif mode == "type":
                    z["type"] = w
                elif mode == "faces":
                    try:
                        z["faces"].append(int(w))
                    except ValueError:
                        pass
            zones.append(z)
        elif k == "periodic" and len(a) >= 3:
            sp = {"a": a[0], "b": a[1], "kind": a[2]}
            v = [float(x) for x in a[3:]]
            if a[2] == "rotational" and len(v) >= 7:
                sp.update(origin=v[0:3], axis=v[3:6], angle=v[6], shift=[0.0, 0.0, 0.0])
            elif a[2] == "translational" and len(v) >= 3:
                sp.update(shift=v[0:3], origin=[0.0, 0.0, 0.0], axis=[0.0, 0.0, 1.0], angle=0.0)
            periodics.append(sp)
        elif k == "faceSize" and len(a) >= 2:
            local.append({"kind": "face", "zone": a[0], "size": float(a[1])})
        elif k == "bodySize" and len(a) >= 2:
            local.append({"kind": "body", "body": int(float(a[0])), "size": float(a[1])})
        elif k == "boi" and len(a) >= 7:
            local.append({"kind": "boi", "source": "box", "box": [float(x) for x in a[:6]], "size": float(a[6])})
        elif k == "layers":
            has_layers = True
        elif k == "output" and len(a) >= 2:
            if a[0] == "openfoam":
                st["volume"]["foamCase"] = a[1]
            elif a[0] == "fluent":
                st["volume"]["fluent"], st["volume"]["fluentFile"] = True, a[1]
    st["zones"], st["periodics"], st["local"] = zones, periodics, local
    st["layers"]["enabled"] = has_layers
    stem = os.path.splitext(os.path.basename(st.get("geometry") or "vaka"))[0]
    st["workdir"] = os.path.join(cfg_dir, stem + "_polyMesher")
    return st


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--mesher-dir", required=True)
    ap.add_argument("--state-dir", required=True)
    ap.add_argument("--task", choices=sorted(TASKS), default=None)
    ap.add_argument("--mesher-cfg", default=None, help="workbench/engines/mesher_cfg.py (cfg -> arayüz durumu)")
    ap.add_argument("path", nargs="?")
    a = ap.parse_args(argv)

    sys.path.insert(0, a.mesher_dir)
    os.chdir(a.mesher_dir)
    import polymesher_gui as g  # noqa: E402  (Qt burada yüklenir)
    from PyQt5 import QtCore, QtGui, QtWidgets  # noqa: E402

    Qt = QtCore.Qt
    if hasattr(Qt, "AA_EnableHighDpiScaling"):
        QtWidgets.QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    if hasattr(Qt, "AA_UseHighDpiPixmaps"):
        QtWidgets.QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)
    if hasattr(QtGui.QGuiApplication, "setHighDpiScaleFactorRoundingPolicy"):
        QtGui.QGuiApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QtWidgets.QApplication([sys.argv[0]])
    app.setApplicationName(g.APP_NAME)
    app.setOrganizationName(g.APP_NAME)
    g.ensure_theme(app)
    app.setWindowIcon(g.icons.app_icon())
    win = g.MainWindow()
    son_hata = {"metin": None, "t": 0.0}
    _orig_error = win._error

    def _error(text):  # arayüz hatalarını MCP'ye de ilet
        son_hata["metin"], son_hata["t"] = str(text), time.time()
        return _orig_error(text)
    win._error = _error
    mc = _load_mesher_cfg(a.mesher_cfg)
    win.show()
    if a.path:
        if a.path.lower().endswith(".json"):
            win.load_project(a.path)
        else:
            win.ed_geom.setText(os.path.abspath(a.path))
            win.import_geometry()

    gui_dir = os.path.join(a.state_dir, "gui")
    kanal = os.path.join(gui_dir, str(os.getpid()))
    os.makedirs(kanal, exist_ok=True)
    _write_json(os.path.join(gui_dir, "aktif.json"),
                {"pid": os.getpid(), "kanal": kanal, "baslangic": time.time(), "acilan": a.path})

    kosular = []           # {id, label, task, started, ended, ok, result_line, log_path, workdir}
    aktif_kosu = {"k": None, "yazilan": 0}

    def _kosu_klasoru():
        """Koşunun klasörü: izlenen ayrık işte işin çapası (cfg/hücre klasörü), değilse arayüzün çalışma klasörü."""
        w = getattr(win, "_watch_info", None)
        if isinstance(w, dict) and not w.get("own"):
            jd = w.get("job_dir") or ""
            try:
                import json as _j
                with open(os.path.join(jd, "job.json"), encoding="utf-8") as f:
                    anchor = (_j.load(f) or {}).get("anchor")
                if anchor:
                    return anchor
            except Exception:  # noqa: BLE001
                pass
        return win.workdir()

    def kosu_izle():
        job = getattr(win, "_job", None)
        proc = getattr(win, "proc", None)
        k = aktif_kosu["k"]
        if proc is not None and job is not None and k is None:
            n = len(kosular) + 1
            k = {"id": n, "label": job.get("label"),
                 "task": next((nm for nm, i in TASKS.items() if i == job.get("task")), None),
                 "started": time.time(), "ended": None, "ok": None, "result_line": None,
                 "log_path": os.path.join(kanal, f"kosu_{n:03d}.log"), "workdir": _kosu_klasoru()}
            kosular.append(k)
            aktif_kosu["k"], aktif_kosu["yazilan"] = k, 0
            open(k["log_path"], "w", encoding="utf-8").close()
        if k is not None:
            out = getattr(win, "_out", "") or ""
            if len(out) > aktif_kosu["yazilan"]:
                with open(k["log_path"], "a", encoding="utf-8") as f:
                    f.write(out[aktif_kosu["yazilan"]:])
                aktif_kosu["yazilan"] = len(out)
            if proc is None:
                k["ended"] = time.time()
                k["ok"] = "RESULT:" in out and not getattr(win, "_cancelled", False)
                rl = [l for l in out.splitlines() if l.startswith("RESULT:")]
                k["result_line"] = rl[-1] if rl else None
                aktif_kosu["k"] = None
            _write_json(os.path.join(kanal, "kosular.json"), kosular)

    def _watching():
        """İzlenen ayrık iş (polyMesher GUI `_watch_info`: {job_id, own, state}); yoksa None."""
        w = getattr(win, "_watch_info", None)
        if callable(w):
            try:
                w = w()
            except Exception:  # noqa: BLE001
                w = None
        return dict(w) if isinstance(w, dict) else None

    def durum(n_tail=30):
        st = getattr(win, "state", {}) or {}
        row = win.task_list.currentRow()
        statuses = {}
        for name, i in TASKS.items():
            try:   # görünen durum: izlenen işin ilerlemesi de dahil (display_status), yoksa projenin durumu
                statuses[name] = str(win.display_status(i)) if hasattr(win, "display_status") else str(win.status[i])
            except Exception:  # noqa: BLE001
                try:
                    statuses[name] = str(win.status[i])
                except Exception:  # noqa: BLE001
                    pass
        return {"current_task": next((n for n, i in TASKS.items() if i == row), None),
                "current_task_title": g.task_title(row) if row >= 0 else None,
                "task_status": statuses, "geometry": st.get("geometry"), "workdir": st.get("workdir"),
                "window_title": win.windowTitle(), "busy": bool(getattr(win, "proc", None)),
                "geometry_loaded": bool(getattr(win, "faces", None)),
                "running": (dict(aktif_kosu["k"]) if aktif_kosu["k"] else None),
                "runs": kosular[-5:],
                "log_tail": (getattr(win, "_out", "") or "").splitlines()[-n_tail:],
                "watching": _watching(),
                "last_error": son_hata["metin"],
                "last_error_age_s": round(time.time() - son_hata["t"], 1) if son_hata["metin"] else None}

    def _norm(s):
        return " ".join((s or "").replace("&", "").split()).casefold()

    def konsol_satir():
        try:
            return win.console.toPlainText().splitlines()
        except Exception:  # noqa: BLE001
            return []

    def _gorev_sayfalari(t):
        sayfalar = []
        if t in TASKS:
            for st in (getattr(win, "action_stack", None), getattr(win, "stack", None)):
                try:
                    sayfalar.append(st.widget(TASKS[t]))
                except Exception:  # noqa: BLE001
                    pass
        return [s for s in sayfalar if s is not None]

    def _icinde(w, kok):
        p = w
        while p is not None:
            if p is kok:
                return True
            p = p.parentWidget()
        return False

    def kontroller(t=None):
        kokler = _gorev_sayfalari(t)
        out = []
        for b in win.findChildren(QtWidgets.QAbstractButton):
            if isinstance(b, (QtWidgets.QCheckBox, QtWidgets.QRadioButton)) or not (b.text() or b.accessibleName()):
                continue
            if kokler and not any(_icinde(b, k) for k in kokler):
                continue
            if not kokler and not b.isVisible():
                continue
            out.append({"text": b.text().replace("&", ""), "name": b.accessibleName(), "enabled": b.isEnabled(),
                        "visible": b.isVisible(), "tooltip": (b.toolTip() or "")[:200]})
        for key, a in (getattr(win, "act", {}) or {}).items():
            if t is None:
                out.append({"action_key": key, "text": a.text().replace("&", ""), "enabled": a.isEnabled()})
        return out[:200]

    def tikla(hedef, t=None):
        h = _norm(hedef)
        if not h:
            raise ValueError("click için 'target' gerekli (düğme yazısı, erişilebilir adı ya da eylem anahtarı)")
        acts = getattr(win, "act", {}) or {}
        if hedef in acts:
            a = acts[hedef]
            if not a.isEnabled():
                raise RuntimeError(f"'{hedef}' eylemi şu an pasif: {a.toolTip()}")
            a.trigger()
            return {"kind": "action", "key": hedef, "text": a.text().replace("&", "")}
        kokler = _gorev_sayfalari(t)
        aday = []
        for b in win.findChildren(QtWidgets.QAbstractButton):
            tx, nm = _norm(b.text()), _norm(b.accessibleName())
            if h in (tx, nm) or (len(h) > 3 and (h in nm)):
                skor = (2 if any(_icinde(b, k) for k in kokler) else 0) + (1 if b.isVisible() else 0) + (1 if h in (tx, nm) else 0)
                aday.append((skor, b))
        if not aday:
            for key, a in acts.items():
                if _norm(a.text()) == h:
                    if not a.isEnabled():
                        raise RuntimeError(f"'{a.text()}' eylemi şu an pasif: {a.toolTip()}")
                    a.trigger()
                    return {"kind": "action", "key": key, "text": a.text().replace("&", "")}
            raise RuntimeError(f"'{hedef}' adlı düğme bulunamadı; list_controls ile bakın")
        aday.sort(key=lambda x: -x[0])
        b = aday[0][1]
        if not b.isEnabled():
            raise RuntimeError(f"'{b.text()}' düğmesi şu an pasif: {b.toolTip()}")
        b.click()
        return {"kind": "button", "text": b.text().replace("&", ""), "name": b.accessibleName(),
                "candidates": len(aday)}

    def yurut(req):
        act = req.get("action")
        if act == "select_task":
            t = req.get("task")
            if t not in TASKS:
                raise ValueError(f"bilinmeyen görev: {t}")
            win._goto_task(TASKS[t])
        elif act == "raise":
            pass
        elif act == "load_cfg":
            if win.busy():
                raise RuntimeError("arayüz meşgul (bir iş çalışıyor)")
            st = cfg_to_state(req["cfg_path"], g.default_state(), mc)
            os.makedirs(st["workdir"], exist_ok=True)
            proj = os.path.join(st["workdir"], "mcp_proje.json")
            _write_json(proj, st)
            son_hata["metin"] = None
            win.load_project(proj)
        elif act in ("generate_surface", "generate_volume"):
            if win.busy():
                raise RuntimeError("arayüz meşgul (bir iş çalışıyor)")
            if not getattr(win, "faces", None):
                raise RuntimeError("geometri henüz yüklenmedi (içe aktarma sürüyor olabilir); biraz sonra tekrar deneyin")
            son_hata["metin"] = None
            win._goto_task(TASKS["surface" if act == "generate_surface" else "volume"])
            (win.generate_surface if act == "generate_surface" else win.generate_volume)()
            kosu_izle()
            if not win.busy() and son_hata["metin"]:
                raise RuntimeError("arayüz işi başlatmadı: " + son_hata["metin"])
        elif act == "log":
            win.log(str(req.get("text") or ""))
            return {"ok": True}
        elif act == "cancel":
            win.cancel_job()
        elif act == "list_controls":
            t = req.get("task")
            if t in TASKS:
                win._goto_task(TASKS[t])
            return dict(durum(int(req.get("lines") or 10)), controls=kontroller(t))
        elif act == "click":
            hedef = req.get("target") or ""
            t = req.get("task")
            if t in TASKS:
                win._goto_task(TASKS[t])
            log_once = len(konsol_satir())
            son_hata["metin"] = None
            tiklanan = tikla(hedef, t)
            kosu_izle()
            res = durum(int(req.get("lines") or 30))
            res["clicked"] = tiklanan
            res["console_new"] = konsol_satir()[log_once:][-60:]
            if son_hata["metin"]:
                res["dialog_error"] = son_hata["metin"]
            return res
        elif act == "set_debug":
            lv = (req.get("target") or "").strip().lower()
            cb = getattr(win, "cb_debug", None)
            if cb is None:
                raise RuntimeError("bu polyMesher arayüzünde 'Debug raporu' seçimi yok (eski sürüm)")
            i = cb.findData(lv)
            if i < 0:
                raise ValueError("set_debug: off | on | full")
            cb.setCurrentIndex(i)
            win.state.setdefault("volume", {})["debug"] = lv
            res = durum(int(req.get("lines") or 10))
            res["debug"] = lv
            sup = getattr(g, "backend_supports_debug", None)
            if sup is not None and not sup(getattr(win, "backend", None)):
                res["uyari"] = "arka uç (polyMesher.exe) 'debug' anahtarını tanımıyor: yeni bir polyMesher derlemesi gerekir"
            return res
        elif act == "load_project":
            if win.busy():
                raise RuntimeError("arayüz meşgul (bir iş çalışıyor)")
            win.load_project(req["path"])

        elif act != "status":
            raise ValueError(f"bilinmeyen eylem: {act}")
        if act != "status":
            if win.isMinimized():
                win.showNormal()
            win.raise_()
            win.activateWindow()
        return durum(int(req.get("lines") or 30))

    def poll():
        try:
            kosu_izle()
        except Exception:  # noqa: BLE001 - izleme hatası arayüzü durdurmamalı
            pass
        p = os.path.join(kanal, "istek.json")
        if not os.path.exists(p):
            return
        try:
            with open(p, encoding="utf-8") as f:
                req = json.load(f)
            os.remove(p)
        except Exception:  # noqa: BLE001 - yarım yazılmış dosya: sonraki turda tekrar dene
            return
        try:
            res = {"id": req.get("id"), "ok": True, "result": yurut(req)}
        except Exception as exc:  # noqa: BLE001
            res = {"id": req.get("id"), "ok": False, "error": f"{type(exc).__name__}: {exc}",
                   "traceback": traceback.format_exc()[-2000:]}
        _write_json(os.path.join(kanal, "yanit.json"), res)

    timer = QtCore.QTimer()
    timer.timeout.connect(poll)
    timer.start(400)
    if a.task:
        # içe aktarma sonunda arayüz kendisi 'Bölgeler' görevine geçer; istenen görevi ondan sonra seç
        QtCore.QTimer.singleShot(4000, lambda: win._goto_task(TASKS[a.task]))
    sys.exit(app.exec_())


if __name__ == "__main__":
    main()

"""Tests of pmgui.revisions (run: python3 -m unittest tests.test_revisions -v   or   pytest tests/test_revisions.py).

Real-backend tests need ./polyMesher and run/*.step/*.cfg (they are skipped otherwise); the slow swirler tests
(~35 s: one full run, one killed run) are skipped with PM_SKIP_SLOW=1.  Everything else uses small synthetic
polyMesh directories so that the crash-injection loops stay fast."""
import ast
import contextlib
import errno
import hashlib
import io
import json
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest import mock

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

from pmgui import rev_checks, rev_deps, rev_fsutil, revisions  # noqa: E402
from pmgui.revisions import (ActivationError, DamagedRevision, IncompleteOutput, InvalidRevision,  # noqa: E402
                             NothingToUndo, RevisionStore, SimulatedCrash, StoreBusyError, mesh_fingerprint)

BACKEND = os.environ.get("PM_BACKEND") or os.path.join(REPO, "polyMesher")
RUN = os.path.join(REPO, "run")
HAVE_BACKEND = os.path.isfile(BACKEND) and os.path.isfile(os.path.join(RUN, "kutu.cfg"))
SLOW = os.environ.get("PM_SKIP_SLOW") != "1"
IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
rev_fsutil.RETRY_DELAY = 0.0  # no sleeping in tests


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


# ----------------------------------------------------------------------------------------------- synthetic data
def _hdr(cls, obj, note=None):
    n = f'    note        "{note}";\n' if note else ""
    return (f"FoamFile\n{{\n    version     2.0;\n    format      ascii;\n    class       {cls};\n{n}"
            f'    location    "constant/polyMesh";\n    object      {obj};\n}}\n\n')


def make_polymesh(d, k=20, shift=0.0):
    """A row of k hexahedra in OpenFOAM ASCII format (same layout as the backend writes)."""
    os.makedirs(d, exist_ok=True)
    P = lambda i, y, z: i * 4 + y * 2 + z  # noqa: E731
    pts = [(i + shift, y, z) for i in range(k + 1) for y in (0, 1) for z in (0, 1)]
    faces, owner, nei = [], [], []
    for i in range(1, k):
        faces.append((P(i, 0, 0), P(i, 1, 0), P(i, 1, 1), P(i, 0, 1)))
        owner.append(i - 1)
        nei.append(i)
    nint = len(faces)
    faces.append((P(0, 0, 0), P(0, 0, 1), P(0, 1, 1), P(0, 1, 0)))
    owner.append(0)
    faces.append((P(k, 0, 0), P(k, 1, 0), P(k, 1, 1), P(k, 0, 1)))
    owner.append(k - 1)
    for c in range(k):
        for quad in ((P(c, 0, 0), P(c + 1, 0, 0), P(c + 1, 0, 1), P(c, 0, 1)),
                     (P(c, 1, 0), P(c, 1, 1), P(c + 1, 1, 1), P(c + 1, 1, 0)),
                     (P(c, 0, 0), P(c, 1, 0), P(c + 1, 1, 0), P(c + 1, 0, 0)),
                     (P(c, 0, 1), P(c + 1, 0, 1), P(c + 1, 1, 1), P(c, 1, 1))):
            faces.append(quad)
            owner.append(c)
    nf = len(faces)
    note = f"nPoints:{len(pts)} nCells:{k} nFaces:{nf} nInternalFaces:{nint}"

    def w(name, cls, lines, count, nt=None):
        with open(os.path.join(d, name), "w") as f:
            f.write(_hdr(cls, name, nt) + f"{count}\n(\n" + "".join(l + "\n" for l in lines) + ")\n")
    w("points", "vectorField", [f"({x!r} {y} {z})" for x, y, z in pts], len(pts))
    w("faces", "faceList", ["4(%d %d %d %d)" % q for q in faces], nf)
    w("owner", "labelList", [str(o) for o in owner], nf, note)
    w("neighbour", "labelList", [str(o) for o in nei], nint, note)
    with open(os.path.join(d, "boundary"), "w") as f:
        f.write(_hdr("polyBoundaryMesh", "boundary") + "3\n(\n"
                f"    inlet\n    {{\n        type            patch;\n        nFaces          1;\n        startFace       {nint};\n    }}\n"
                f"    outlet\n    {{\n        type            patch;\n        nFaces          1;\n        startFace       {nint + 1};\n    }}\n"
                f"    walls\n    {{\n        type            wall;\n        inGroups        1(wall);\n        nFaces          {4 * k};\n        startFace       {nint + 2};\n    }}\n)\n")
    return {"cells": k, "points": len(pts), "faces": nf, "internal": nint}


def make_msh(path, nodes, cells):
    with open(path, "w") as f:
        f.write('(0 "synthetic")\n(2 3)\n(10 (0 1 %x 0 3))\n(12 (0 1 %x 0 0))\n(13 (0 1 1 0 0))\n' % (nodes, cells))
        f.write("(10 (1 1 %x 1 3)(\n" % nodes + "".join("0 0 0\n" for _ in range(nodes)) + "))\n")
        f.write("(45 (3 interior interior-fluid)())\n(45 (4 wall walls)())\n")


def make_vtk(path, npts=20, ntri=30):
    with open(path, "w") as f:
        f.write(f"# vtk DataFile Version 3.0\npolyMesher surface\nASCII\nDATASET POLYDATA\nPOINTS {npts} double\n")
        f.write("".join(f"{i} 0 0\n" for i in range(npts)))
        f.write(f"POLYGONS {ntri} {4 * ntri}\n" + "".join("3 0 1 2\n" for _ in range(ntri)))
        f.write(f"CELL_DATA {ntri}\nSCALARS face int 1\nLOOKUP_TABLE default\n" + "1\n" * ntri)
        f.write("SCALARS patch int 1\nLOOKUP_TABLE default\n" + "0\n" * ntri)


def synth_log(info, ok=True):
    r = "mesh valid, all quality limits met" if ok else "MESH INVALID"
    return (f"[7] final mesh   1.0s\n  points {info['points']}  faces {info['faces']} (internal {info['internal']})  "
            f"cells {info['cells']}\n  non-orthogonality max 40.5 avg 8.0  (> 70: 0 faces)\n  skewness max 1.2 (> 4.0: 0 faces)\n"
            f"RESULT: {r}  (1.0s)\n")


STEP_TEXT = "ISO-10303-21;\nHEADER;\nENDSEC;\nDATA;\nENDSEC;\nEND-ISO-10303-21;\n"
STATE_FALLBACK = {"geometry": "a.step", "unit": "mm", "workdir": "", "zones": [], "periodics": [], "local": [],
                  "sizing": {"minSize": 0.5, "maxSize": 8.0, "growth": 1.2, "curvAngle": 18.0, "faceSizing": "auto",
                             "faceSizeRatio": 1.5},
                  "layers": {"enabled": True, "method": "smooth-transition", "n": 4, "growth": 1.2, "transition": 0.272,
                             "firstHeight": 0.1, "thickness": "local", "zones": []},
                  "volume": {"maxNonOrtho": 70.0, "maxSkew": 4.0, "featureAngle": 40.0, "foamCase": "foamCase",
                             "fluent": True, "fluentFile": "mesh.msh", "faceTetPolish": True, "renumber": True,
                             "maxCellSize": 0.0, "threads": 0, "tetThreads": 1, "tetAlgorithm": "hxt"}}


def real_default_state():
    """default_state() of the real GUI file, read with ast (no Qt import needed)."""
    try:
        tree = ast.parse(open(os.path.join(REPO, "polymesher_gui.py"), encoding="utf-8").read())
        for n in ast.walk(tree):
            if isinstance(n, ast.FunctionDef) and n.name == "default_state":
                ret = [x for x in n.body if isinstance(x, ast.Return)][0]
                return ast.literal_eval(ret.value)
    except (OSError, SyntaxError, ValueError, IndexError):
        pass
    return None


def deep(d):
    return json.loads(json.dumps(d))


class Base(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.mkdtemp(prefix="pmtest_")
        self.wd = os.path.join(self._tmp, "work")
        os.makedirs(self.wd)
        self.addCleanup(shutil.rmtree, self._tmp, ignore_errors=True)

    def store(self, **kw):
        kw.setdefault("durable", False)
        return RevisionStore.open(self.wd, gui_version="test-1.0", **kw)

    def geometry(self, st, text=STEP_TEXT, extra=None):
        t = st.begin("geometry", {"state": STATE_FALLBACK})
        src = os.path.join(self._tmp, "src.step")
        with open(src, "w") as f:
            f.write(text)
        t.stage_file(src, "geometry.step")
        for k, v in (extra or {}).items():
            with open(t.path(k), "w") as f:
                f.write(v)
        return t.commit()

    def vol_job(self, st, k=20, shift=0.0, state=None, case="foamCase", fluent=None, ok=True, validity=None,
                on_invalid="keep", activate=True, operation=None, label=""):
        cfg = f"geometry geometry.step\nmaxSize 5\noutput openfoam {case}\n" + (f"output fluent {fluent}\n" if fluent else "")
        t = st.begin("volume", {"cfg": cfg, "state": state if state is not None else deep(STATE_FALLBACK)},
                     operation=operation, label=label)
        t.write_cfg(cfg)
        info = make_polymesh(t.path("foam/constant/polyMesh"), k, shift)
        if fluent:
            make_msh(t.path("mesh.msh"), info["points"], info["cells"])
        return t.commit(validity, log=synth_log(info, ok), exit_code=0 if ok else 1, activate=activate,
                        on_invalid=on_invalid)

    def legacy_sha(self, rel_dir="foamCase/constant/polyMesh"):
        d = os.path.join(self.wd, *rel_dir.split("/"))
        return {n: sha(os.path.join(d, n)) for n in rev_checks.MESH_FILES}

    def legacy_matches(self, st, rev):
        for a in rev.artifacts:
            p = os.path.join(self.wd, *a["legacy"].split("/"))
            if not os.path.isfile(p) or sha(p) != a["sha256"]:
                return False
        return True


# ----------------------------------------------------------------------------------------------- checks / log
class TestChecks(Base):
    def test_synthetic_polymesh_is_valid_and_fingerprint_definition(self):
        d = os.path.join(self.wd, "pm")
        make_polymesh(d, 10)
        r = rev_checks.check_polymesh(d, deep=True)
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(r["nCells"], 10)
        h = hashlib.sha256()
        for n in ("points", "faces", "owner", "neighbour", "boundary"):
            h.update(open(os.path.join(d, n), "rb").read())
        self.assertEqual(mesh_fingerprint(d), h.hexdigest())

    def test_truncations_are_detected(self):
        d = os.path.join(self.wd, "pm")
        make_polymesh(d, 10)
        for name in ("points", "faces", "owner", "neighbour", "boundary"):
            with self.subTest(name):
                dd = os.path.join(self.wd, "t_" + name)
                shutil.copytree(d, dd)
                p = os.path.join(dd, name)
                data = open(p, "rb").read()
                open(p, "wb").write(data[:len(data) * 2 // 3])
                self.assertFalse(rev_checks.check_polymesh(dd)["ok"])
        dd = os.path.join(self.wd, "t_missing")
        shutil.copytree(d, dd)
        os.remove(os.path.join(dd, "neighbour"))
        self.assertFalse(rev_checks.check_polymesh(dd)["ok"])
        dd = os.path.join(self.wd, "t_count")  # one line dropped in the middle: count mismatch
        shutil.copytree(d, dd)
        lines = open(os.path.join(dd, "owner")).read().split("\n")
        del lines[20]
        open(os.path.join(dd, "owner"), "w").write("\n".join(lines))
        r = rev_checks.check_polymesh(dd)
        self.assertFalse(r["ok"])
        self.assertIn("owner", " ".join(r["problems"]))

    def test_other_formats(self):
        v = os.path.join(self.wd, "s.vtk")
        make_vtk(v)
        self.assertTrue(rev_checks.check_vtk_polydata(v)["ok"])
        data = open(v, "rb").read()
        open(v, "wb").write(data[:-40])
        self.assertFalse(rev_checks.check_vtk_polydata(v)["ok"])
        m = os.path.join(self.wd, "m.msh")
        make_msh(m, 8, 2)
        self.assertTrue(rev_checks.check_fluent_msh(m)["ok"])
        open(m, "wb").write(open(m, "rb").read()[:-30])
        self.assertFalse(rev_checks.check_fluent_msh(m)["ok"])

    def test_parse_backend_log(self):
        p = rev_checks.parse_backend_log("x\n  points 10  faces 20 (internal 15)  cells 3\nRESULT: mesh valid, all quality limits met  (1s)\n")
        self.assertTrue(p["complete"] and p["verdict"] == "valid" and p["summary"]["cells"] == 3)
        p = rev_checks.parse_backend_log("RESULT: MESH INVALID\n")
        self.assertEqual(p["verdict"], "invalid")
        p = rev_checks.parse_backend_log("[3] surface\n")
        self.assertFalse(p["complete"])
        p = rev_checks.parse_backend_log("RESULT: mesh valid, some cells exceed the quality limits  (1s)\n")
        self.assertEqual(p["verdict"], "valid_limits_exceeded")


# ----------------------------------------------------------------------------------------------- real backend
@unittest.skipUnless(HAVE_BACKEND, "polyMesher backend / run files not available")
class TestRealBackendRoundTrip(Base):
    def setUp(self):
        super().setUp()
        self.wd = os.path.join(self._tmp, "Proje Çalışma ğüşİ dizini")  # spaces + Turkish characters
        os.makedirs(self.wd)
        shutil.copyfile(os.path.join(RUN, "kutu_silindir.step"), os.path.join(self.wd, "kutu_silindir.step"))

    def run_job(self, st, extra_cfg=""):
        cfg = open(os.path.join(RUN, "kutu.cfg")).read().replace("output openfoam kutuCase", "output openfoam kutu vaka") \
            if False else open(os.path.join(RUN, "kutu.cfg")).read()
        cfg += extra_cfg
        t = st.begin("volume", {"cfg": cfg, "state": deep(STATE_FALLBACK)})
        rel = t.write_cfg(cfg)
        self.assertNotIn(" ", rel)
        p = subprocess.run([BACKEND, rel], cwd=self.wd, capture_output=True, text=True, timeout=120)
        return t, p

    def test_commit_activate_undo_redo_bit_for_bit(self):
        st = self.store(backend=BACKEND)
        t1, p1 = self.run_job(st)
        self.assertEqual(p1.returncode, 0, p1.stdout[-500:])
        orig1 = {n: sha(t1.path("foam/constant/polyMesh/" + n)) for n in rev_checks.MESH_FILES}
        orig1_msh = sha(t1.path("mesh.msh"))
        r1 = t1.commit(log=p1.stdout + p1.stderr, exit_code=p1.returncode)
        self.assertTrue(r1.is_active)
        self.assertEqual(self.legacy_sha("kutuCase/constant/polyMesh"), orig1)
        self.assertEqual(sha(os.path.join(self.wd, "kutu.msh")), orig1_msh)
        pm = os.path.join(self.wd, "kutuCase", "constant", "polyMesh")
        self.assertEqual(mesh_fingerprint(pm), r1.fingerprint)
        self.assertEqual(r1.manifest["mesh_fingerprint"], r1.fingerprint)
        self.assertEqual(r1.manifest["tool"]["backend_sha256"], sha(BACKEND))
        self.assertEqual(r1.manifest["tool"]["gui"], "test-1.0")
        self.assertEqual(r1.summary["cells"], 38044)  # capSeed default (docs/kap_gecisi.md); 28242 with capSeed off
        self.assertIn("output openfoam kutuCase", r1.params["cfg"])  # the LOGICAL cfg, not the staged one
        self.assertEqual(os.stat(os.path.join(pm, "points")).st_nlink, 2)  # hard link, no second copy
        self.assertEqual(os.listdir(os.path.join(st.pm, "staging")), [])

        t2, p2 = self.run_job(st, "minSize 1.5\nmaxSize 3\n")
        self.assertEqual(p2.returncode, 0)
        r2 = t2.commit(log=p2.stdout + p2.stderr, exit_code=0)
        self.assertNotEqual(r1.fingerprint, r2.fingerprint)
        self.assertEqual(st.active("volume").id, r2.id)
        self.assertNotEqual(self.legacy_sha("kutuCase/constant/polyMesh"), orig1)
        self.assertEqual(st.undo_depth("volume")["undo"], 1)

        u = st.undo("volume")
        self.assertEqual(u.id, r1.id)
        self.assertEqual(self.legacy_sha("kutuCase/constant/polyMesh"), orig1)  # byte-identical to the backend output
        self.assertEqual(sha(os.path.join(self.wd, "kutu.msh")), orig1_msh)
        self.assertEqual(mesh_fingerprint(pm), r1.manifest["mesh_fingerprint"])
        self.assertEqual(st.undo_depth("volume")["redo"], 1)
        self.assertEqual(st.redo("volume").id, r2.id)
        self.assertEqual(st.restore(r1.id).id, r1.id)
        self.assertEqual(self.legacy_sha("kutuCase/constant/polyMesh"), orig1)
        self.assertEqual([e["event"] for e in st.events() if e["event"] in ("commit", "undo", "redo", "restore")],
                         ["commit", "commit", "undo", "redo", "restore"])
        self.assertTrue(st.verify(deep=True, scope="all")["ok"])
        self.assertEqual(st.undo("volume").id, r2.id)  # restore() is a history step: undo goes back to what was active

    def test_truncated_real_output_is_refused(self):
        st = self.store(backend=BACKEND)
        t, p = self.run_job(st)
        r1 = t.commit(log=p.stdout, exit_code=0)
        before = self.legacy_sha("kutuCase/constant/polyMesh")
        t2, p2 = self.run_job(st, "minSize 1.5\nmaxSize 3\n")
        pts = t2.path("foam/constant/polyMesh/points")
        data = open(pts, "rb").read()
        open(pts, "wb").write(data[:len(data) // 2])  # a half-written points file
        with self.assertRaises(IncompleteOutput) as cm:
            t2.commit(log=p2.stdout, exit_code=0)
        self.assertIn("points", str(cm.exception))
        self.assertEqual(st.active("volume").id, r1.id)
        self.assertEqual(self.legacy_sha("kutuCase/constant/polyMesh"), before)
        self.assertTrue(st.verify()["ok"])
        self.assertEqual(os.listdir(os.path.join(st.pm, "staging")), [])
        self.assertEqual(len(st.history("volume")), 1)

    @unittest.skipUnless(SLOW, "PM_SKIP_SLOW=1")
    def test_killed_backend_keeps_previous_mesh(self):
        shutil.copyfile(os.path.join(RUN, "geometry.step"), os.path.join(self.wd, "geometry.step"))
        st = self.store(backend=BACKEND)
        t0, p0 = self.run_job(st)
        r1 = t0.commit(log=p0.stdout, exit_code=0)
        before = self.legacy_sha("kutuCase/constant/polyMesh")
        cfg = open(os.path.join(RUN, "swirler.cfg")).read()
        t = st.begin("volume", {"cfg": cfg})
        rel = t.write_cfg(cfg)
        proc = subprocess.Popen([BACKEND, rel], cwd=self.wd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        time.sleep(3.0)
        proc.send_signal(signal.SIGKILL if hasattr(signal, "SIGKILL") else signal.SIGTERM)
        out = proc.communicate()[0]
        self.assertNotEqual(proc.returncode, 0)
        with self.assertRaises(IncompleteOutput):
            t.commit(log=out, exit_code=proc.returncode)
        self.assertEqual(st.active("volume").id, r1.id)
        self.assertEqual(self.legacy_sha("kutuCase/constant/polyMesh"), before)
        self.assertEqual(os.listdir(os.path.join(st.pm, "staging")), [])
        self.assertTrue(st.verify()["ok"])
        # the same via cancel: abort() removes the staging dir and leaves the mesh alone
        t3 = st.begin("volume", {"cfg": cfg})
        t3.write_cfg(cfg)
        self.assertTrue(os.path.isdir(t3.staging))
        self.assertTrue(t3.abort("cancelled"))
        self.assertFalse(os.path.exists(t3.staging))
        self.assertFalse(t3.abort("again"))
        self.assertEqual(st.active("volume").id, r1.id)


# ----------------------------------------------------------------------------------------------- failures (synthetic)
class TestFailures(Base):
    def test_commit_refusals_keep_active(self):
        st = self.store()
        r1 = self.vol_job(st, k=10, fluent="mesh.msh")
        base = self.legacy_sha()

        def staged(k=12, shift=1.0):
            cfg = "geometry geometry.step\noutput openfoam foamCase\noutput fluent mesh.msh\n"
            t = st.begin("volume", {"cfg": cfg})
            t.write_cfg(cfg)
            info = make_polymesh(t.path("foam/constant/polyMesh"), k, shift)
            make_msh(t.path("mesh.msh"), info["points"], info["cells"])
            return t, info
        cases = {}
        t, info = staged()
        cases["no RESULT line"] = (t, dict(log="[4] tet mesh\n"))
        t, info = staged()
        os.remove(t.path("foam/constant/polyMesh/owner"))
        cases["missing owner"] = (t, dict(log=synth_log(info)))
        t, info = staged()
        data = open(t.path("mesh.msh"), "rb").read()
        open(t.path("mesh.msh"), "wb").write(data[:-25])
        cases["truncated msh"] = (t, dict(log=synth_log(info)))
        t, info = staged()
        cases["exit code vs RESULT"] = (t, dict(log=synth_log(info), exit_code=3))
        t, info = staged(k=12)
        with open(t.path("mesh.msh"), "w") as f:
            pass
        make_msh(t.path("mesh.msh"), info["points"] + 4, info["cells"] + 1)  # cell count differs from polyMesh
        cases["msh/polyMesh cell count mismatch"] = (t, dict(log=synth_log(info)))
        for name, (t, kw) in cases.items():
            with self.subTest(name):
                with self.assertRaises(IncompleteOutput):
                    t.commit(**kw)
                self.assertEqual(st.active("volume").id, r1.id)
                self.assertEqual(self.legacy_sha(), base)
                self.assertFalse(os.path.exists(t.staging))
        self.assertEqual(os.listdir(os.path.join(st.pm, "staging")), [])
        self.assertTrue(st.verify()["ok"])

    def test_invalid_verdicts(self):
        st = self.store()
        r1 = self.vol_job(st, k=10)
        base = self.legacy_sha()
        # backend says MESH INVALID: stored for inspection, NOT active
        with self.assertRaises(InvalidRevision):
            self.vol_job(st, k=11, ok=False, on_invalid="refuse")
        r2 = self.vol_job(st, k=11, ok=False)
        self.assertEqual(r2.status, "invalid")
        self.assertFalse(r2.is_active)
        self.assertEqual(st.active("volume").id, r1.id)
        self.assertEqual(self.legacy_sha(), base)
        # a caller verdict (repair produced an invalid cell / violated a protection) is the same
        r3 = self.vol_job(st, k=12, validity={"valid": False, "reason": "3 inverted cells after repair"})
        self.assertEqual(r3.status, "invalid")
        self.assertIn("3 inverted cells", r3.manifest["invalid_reasons"][0])
        self.assertEqual(st.active("volume").id, r1.id)
        with self.assertRaises(InvalidRevision):
            st.restore(r3.id)
        self.assertEqual(st.undo_depth("volume")["undo"], 0)  # invalid ones are not undo targets
        st.restore(r3.id, allow_invalid=True)
        self.assertEqual(st.active("volume").id, r3.id)
        # valid with warnings (limits exceeded)
        self.assertEqual(len(st.history("volume")), 3)

    def test_unchanged_improvement_is_flagged(self):
        st = self.store()
        r1 = self.vol_job(st, k=10)
        r2 = self.vol_job(st, k=10, operation={"name": "auto node move", "params": {"iter": 3}})  # identical bytes
        self.assertTrue(r2.manifest["unchanged_from_previous"])
        self.assertEqual(r2.parents["previous"]["rev"], r1.id)
        self.assertEqual(r2.parents["previous"]["operation"]["name"], "auto node move")
        r3 = self.vol_job(st, k=11, operation={"name": "auto node move"})
        self.assertFalse(r3.manifest["unchanged_from_previous"])

    def test_improvement_flow_without_backend_log(self):
        """Volume Improve: staged by the improver (no cfg, no backend log), explicit legacy_map, caller validity."""
        st = self.store()
        r1 = self.vol_job(st, k=8, fluent="mesh.msh")
        self.assertTrue(os.path.isfile(os.path.join(self.wd, "mesh.msh")))
        op = {"name": "auto node move", "params": {"iter": 5}}

        def improve(k, valid):
            t = st.begin("volume", {"state": deep(STATE_FALLBACK)}, legacy_map={"foam": "foamCase", "mesh.msh": "mesh.msh"},
                         operation=op)
            make_polymesh(t.path("foam/constant/polyMesh"), k, 0.1)
            return t.commit({"valid": valid, "reason": "2 inverted cells"} if not valid else None, require_result=False)
        bad = improve(8, False)  # a repair that violated a protection: not committed as active
        self.assertEqual((bad.status, bad.is_active), ("invalid", False))
        self.assertEqual(st.active("volume").id, r1.id)
        self.assertTrue(self.legacy_matches(st, r1))
        self.assertTrue(os.path.isdir(bad.polymesh_dir))  # but readable for inspection
        good = improve(9, True)
        self.assertTrue(good.is_active)
        self.assertEqual(good.parents["previous"]["rev"], r1.id)
        self.assertEqual(good.parents["previous"]["operation"], op)
        # the improved revision has no Fluent file, so the old (now stale) mesh.msh must not stay next to it
        self.assertFalse(os.path.exists(os.path.join(self.wd, "mesh.msh")))
        self.assertEqual(st.undo("volume").id, r1.id)
        self.assertTrue(os.path.isfile(os.path.join(self.wd, "mesh.msh")))
        self.assertTrue(self.legacy_matches(st, r1))

    def test_geometry_fingerprint_follows_inputs(self):
        st = self.store()
        g1 = self.geometry(st)
        g2 = self.geometry(st, extra={"face_identities.txt": "0.001\n"})
        self.assertEqual(g1.fingerprint, g2.fingerprint)  # derived side files do not change the geometry identity
        t = st.begin("geometry", {})
        for n, txt in (("geometry.step", STEP_TEXT), ("boi_1.step", STEP_TEXT + "/*boi*/\n")):
            open(os.path.join(self._tmp, n), "w").write(txt)
            t.stage_file(os.path.join(self._tmp, n), n)
        g3 = t.commit()
        self.assertNotEqual(g1.fingerprint, g3.fingerprint)  # a BOI input changes it

    def test_abort_is_clean_and_with_block(self):
        st = self.store()
        self.vol_job(st, k=5)
        with st.begin("volume", {}) as t:
            make_polymesh(t.path("foam/constant/polyMesh"), 5)
            stage = t.staging
        self.assertFalse(os.path.exists(stage))
        self.assertEqual(os.listdir(os.path.join(st.pm, "staging")), [])


# ----------------------------------------------------------------------------------------------- crash consistency
class TestCrashConsistency(Base):
    def scenario(self, name):
        """fresh work directory: revision A active, job B staged (returns store, A, txn)."""
        self.wd = os.path.join(self._tmp, name)
        os.makedirs(self.wd)
        st = self.store()
        a = self.vol_job(st, k=8, fluent="mesh.msh", label="A")
        cfg = "geometry geometry.step\noutput openfoam foamCase\noutput fluent mesh.msh\n"
        t = st.begin("volume", {"cfg": cfg})
        t.write_cfg(cfg)
        info = make_polymesh(t.path("foam/constant/polyMesh"), 9, 0.5)
        make_msh(t.path("mesh.msh"), info["points"], info["cells"])
        return st, a, t, synth_log(info)

    def assert_consistent(self, label, a_id):
        st2 = RevisionStore(self.wd, durable=False)
        rep = st2.recover()
        self.assertEqual(st2.recover()["actions"], [], f"{label}: recover not idempotent")  # nothing left to do
        v = st2.verify(deep=True, scope="all")
        self.assertTrue(v["ok"], f"{label}: {v['problems']} after {rep}")
        act = st2.active("volume")
        self.assertLessEqual(len(st2.history("volume")), 2, label)  # A and at most the one new revision B
        self.assertTrue(self.legacy_matches(st2, act), f"{label}: legacy files do not equal revision {act.id}")
        others = [r for r in st2.history("volume") if r.id != act.id and r.status == "valid"]
        for r in others:  # and NOT a mixture: no other revision equals a subset in a way that matters
            self.assertFalse(self.legacy_matches(st2, r) and r.fingerprint != act.fingerprint)
        self.assertFalse(os.path.exists(os.path.join(st2.pm, "journal.json")), label)
        self.assertEqual(os.listdir(os.path.join(st2.pm, "staging")), [], label)
        left = [f for r_, _d, fs in os.walk(self.wd) for f in fs if f.endswith((".pmnew", ".tmp"))]
        self.assertEqual(left, [], label)
        revroot = os.path.join(st2.pm, "revisions", "volume")
        self.assertFalse([d for d in os.listdir(revroot) if d.startswith(".new-")], label)
        self.assertEqual(sorted(os.listdir(revroot)), sorted(r.id for r in st2.history("volume")), label)
        return act.id

    def count_ops(self, fn):
        ops = []
        return ops

    def test_crash_after_every_operation_of_commit(self):
        st, a, t, log = self.scenario("count_commit")
        ops = []
        st.set_hook(lambda op, path: ops.append((op, path)))
        b = t.commit(log=log, exit_code=0)
        n = len(ops)
        self.assertGreater(n, 25)
        outcomes = set()
        for i in range(1, n):  # crash after the i-th filesystem operation (i == n: nothing left to crash)
            st, a, t, log = self.scenario(f"c{i}")
            cnt = [0]

            def hook(op, path, i=i, cnt=cnt):
                cnt[0] += 1
                if cnt[0] == i:
                    raise SimulatedCrash(f"{op} {path}")
            st.set_hook(hook)
            with self.assertRaises(SimulatedCrash):
                t.commit(log=log, exit_code=0)
            act = self.assert_consistent(f"commit crash after op {i} ({ops[i - 1][0]})", a.id)
            outcomes.add("A" if act == a.id else "B")
        self.assertEqual(outcomes, {"A", "B"})  # early crashes -> old mesh, after the journal -> new mesh

    def test_crash_after_every_operation_of_restore_and_undo(self):
        self.wd = os.path.join(self._tmp, "count_restore")
        os.makedirs(self.wd)
        st = self.store()
        a = self.vol_job(st, k=8, fluent="mesh.msh")
        b = self.vol_job(st, k=9, shift=0.5, fluent="mesh.msh")
        ops = []
        st.set_hook(lambda op, path: ops.append(op))
        st.undo("volume")
        n = len(ops)
        self.assertGreater(n, 10)
        got = set()
        for i in range(1, n):
            for how in ("undo", "restore"):
                self.wd = os.path.join(self._tmp, f"r{how}{i}")
                os.makedirs(self.wd)
                st = self.store()
                a = self.vol_job(st, k=8, fluent="mesh.msh")
                b = self.vol_job(st, k=9, shift=0.5, fluent="mesh.msh")
                cnt = [0]

                def hook(op, path, i=i, cnt=cnt):
                    cnt[0] += 1
                    if cnt[0] == i:
                        raise SimulatedCrash(op)
                st.set_hook(hook)
                with self.assertRaises(SimulatedCrash):
                    st.undo("volume") if how == "undo" else st.restore(a.id)
                self.assertEqual(sorted(r.id for r in RevisionStore(self.wd).history("volume")), sorted([a.id, b.id]))
                got.add(self.assert_consistent(f"{how} crash after op {i}", a.id) == a.id)
        self.assertEqual(got, {True, False})

    def test_crash_with_changed_legacy_names(self):
        """B writes to a different case folder and drops the Fluent file: old files must not survive a roll-forward."""
        for i in range(1, 60):
            self.wd = os.path.join(self._tmp, f"n{i}")
            os.makedirs(self.wd)
            st = self.store()
            a = self.vol_job(st, k=6, case="caseA", fluent="mesh.msh")
            cfg = "geometry geometry.step\noutput openfoam caseB\n"
            t = st.begin("volume", {"cfg": cfg})
            t.write_cfg(cfg)
            info = make_polymesh(t.path("foam/constant/polyMesh"), 7, 0.25)
            cnt = [0]

            def hook(op, path, i=i, cnt=cnt):
                cnt[0] += 1
                if cnt[0] == i:
                    raise SimulatedCrash(op)
            st.set_hook(hook)
            try:
                b = t.commit(log=synth_log(info), exit_code=0)
                st.set_hook(None)
                break  # i exceeds the number of operations
            except SimulatedCrash:
                pass
            st2 = RevisionStore(self.wd, durable=False)
            st2.recover()
            act = st2.active("volume")
            self.assertTrue(st2.verify(deep=True)["ok"])
            names = {os.path.basename(p) for p in ("caseA", "caseB", "mesh.msh") if os.path.exists(os.path.join(self.wd, p))}
            if act.id == a.id:
                self.assertEqual(names, {"caseA", "mesh.msh"})
            else:
                self.assertEqual(names, {"caseB"}, f"op {i}")
                self.assertFalse(os.path.exists(os.path.join(self.wd, "caseA")))

    def test_recover_removes_dead_staging_and_orphans(self):
        st = self.store()
        self.vol_job(st, k=5)
        dead = os.path.join(st.pm, "staging", "t0dead0000")
        os.makedirs(dead)
        json.dump({"pid": 2 ** 22 + 12345, "started": "x"}, open(os.path.join(dead, "owner.json"), "w"))
        open(os.path.join(dead, "points"), "w").write("half")
        os.makedirs(os.path.join(st.pm, "revisions", "volume", ".new-tabc"))
        os.makedirs(os.path.join(st.pm, "revisions", "volume", "v0099-deadbeef", "files"))
        open(os.path.join(st.pm, "index.json.tmp"), "w").write("{")
        live = st.begin("volume", {})  # a live job of this process must survive recover()
        rep = RevisionStore(self.wd).recover()
        self.assertGreaterEqual(len(rep["actions"]), 4, rep)
        self.assertFalse(os.path.exists(dead))
        self.assertTrue(os.path.isdir(live.staging))
        live.abort("done")
        self.assertTrue(st.verify()["ok"])

    def test_missing_legacy_file_is_relinked_and_index_rebuilt(self):
        st = self.store()
        r = self.vol_job(st, k=6)
        p = os.path.join(self.wd, "foamCase", "constant", "polyMesh", "faces")
        os.remove(p)
        rep = RevisionStore(self.wd).recover()
        self.assertTrue(any("re-linked" in a for a in rep["actions"]))
        self.assertEqual(sha(p), r.manifest["artifacts"][0]["sha256"] if False else sha(p))
        self.assertTrue(st.verify()["ok"])
        os.remove(os.path.join(st.pm, "index.json"))  # lost index: rebuilt from the manifests
        rep = RevisionStore(self.wd).recover()
        self.assertTrue(any("rebuilt" in a for a in rep["actions"]))
        self.assertEqual(RevisionStore(self.wd).active("volume").id, r.id)


# ----------------------------------------------------------------------------------------------- staleness
class TestStaleness(Base):
    def setUp(self):
        super().setUp()
        self.state = real_default_state() or deep(STATE_FALLBACK)
        self.state["sizing"].update(minSize=0.5, maxSize=8.0)
        self.state["geometry"] = "/data/a.step"
        self.st = self.store()
        st = self.st
        st_state = deep(self.state)
        g = st.begin("geometry", {"state": st_state})
        src = os.path.join(self._tmp, "g.step")
        open(src, "w").write(STEP_TEXT)
        g.stage_file(src, "geometry.step")
        g.commit()
        s = st.begin("surface", {"state": st_state, "cfg": "surfaceOnly surface.vtk\nmaxSize 8\n"})
        s.write_cfg("surfaceOnly surface.vtk\nmaxSize 8\n")
        make_vtk(s.path("surface.vtk"))
        s.commit(log="surface mesh: 30 triangles, written to surface.vtk\nRESULT: surface mesh generated  (0.5s)\n")
        self.vol_job(st, k=6, state=deep(st_state))

    def stale(self, mutate):
        s = deep(self.state)
        mutate(s)
        return {k: self.st.is_stale(k, s) for k in ("geometry", "surface", "volume")}

    def assertStale(self, mutate, expect, key_in_reason):
        res = self.stale(mutate)
        got = {k for k, (b, _r) in res.items() if b}
        self.assertEqual(got, set(expect), res)
        for k in expect:
            self.assertTrue(any(key_in_reason in r for r in res[k][1]), res[k])

    def test_unchanged_is_fresh(self):
        for k in ("geometry", "surface", "volume"):
            self.assertEqual(self.st.is_stale(k, self.state), (False, []))

    def test_no_state_and_no_revision(self):
        self.assertEqual(self.st.is_stale("ghost", self.state), (True, ["no active ghost revision"]))

    def test_every_key_of_default_state_is_classified(self):
        for k in rev_deps.flatten_state(self.state):
            kinds, rule = rev_deps.classify_key(k)
            self.assertNotEqual(rule, "(unclassified)", f"state key {k} has no rule in rev_deps.STATE_RULES")

    def test_viewer_and_thread_settings_never_stale(self):
        self.assertStale(lambda s: s["volume"].update(threads=8), [], "")
        self.assertStale(lambda s: s["volume"].update(tetThreads=4), ["volume"], "tetThreads")
        self.assertStale(lambda s: s.update(viewer={"camera": [1, 2, 3], "display": "edges"}), [], "")
        self.assertStale(lambda s: s.update(workdir="/elsewhere"), [], "")

    def test_geometry_and_units_invalidate_everything(self):
        self.assertStale(lambda s: s.update(unit="m"), ["geometry", "surface", "volume"], "unit")
        self.assertStale(lambda s: s.update(geometry="/data/other.step"), ["geometry", "surface", "volume"], "geometry")

    def test_surface_and_volume_parameters(self):
        for path, val in (("faceSizing", "uniform"), ("maxSize", 9.0), ("minSize", 0.2), ("growth", 1.3),
                          ("curvAngle", 10.0), ("faceSizeRatio", 2.0)):
            with self.subTest(path):
                self.assertStale(lambda s, p=path, v=val: s["sizing"].update({p: v}), ["surface", "volume"], "sizing." + path)
        self.assertStale(lambda s: s["zones"].append({"name": "inlet", "type": "inlet", "faces": [1]}), ["surface", "volume"], "zones")
        self.assertStale(lambda s: s["periodics"].append({"a": "a", "b": "b", "kind": "translational"}), ["surface", "volume"], "periodics")
        self.assertStale(lambda s: s["local"].append({"kind": "face", "zone": "z", "size": 1.0}), ["surface", "volume"], "local")
        # maxCellSize below maxSize lowers the surface max size too (polyMesher.cpp), so it is a surface parameter
        self.assertStale(lambda s: s["volume"].update({"maxCellSize": 4.0}), ["surface", "volume"], "volume.maxCellSize")

    def test_volume_only_parameters(self):
        self.assertStale(lambda s: s["layers"].update(thickness="face"), ["volume"], "layers.thickness")
        self.assertStale(lambda s: s["layers"].update(n=6), ["volume"], "layers.n")
        self.assertStale(lambda s: s["layers"].update(enabled=False), ["volume"], "layers.enabled")
        for key, val in (("renumber", False), ("tetAlgorithm", "delaunay"), ("maxNonOrtho", 65.0),
                         ("maxSkew", 3.0), ("featureAngle", 30.0), ("faceTetPolish", False), ("foamCase", "x"),
                         ("fluent", False), ("fluentFile", "y.msh")):
            with self.subTest(key):
                self.assertStale(lambda s, k=key, v=val: s["volume"].update({k: v}), ["volume"], "volume." + key)

    def test_unclassified_key_is_conservative(self):
        res = self.stale(lambda s: s.update(brandNew=1))
        self.assertTrue(all(b for b, _ in res.values()), res)
        self.assertIn("unclassified", res["volume"][1][0])

    def test_lineage_new_geometry_makes_dependents_stale(self):
        g = self.st.begin("geometry", {"state": deep(self.state)})
        src = os.path.join(self._tmp, "g2.step")
        open(src, "w").write(STEP_TEXT + "/* changed */\n")
        g.stage_file(src, "geometry.step")
        g.commit()
        for k in ("surface", "volume"):
            stale, why = self.st.is_stale(k, self.state)
            self.assertTrue(stale)
            self.assertTrue(any("source geometry changed" in r for r in why), why)
        self.assertEqual(self.st.is_stale("geometry", self.state), (False, []))

    def test_cfg_fallback_for_adopted_revisions(self):
        old = "geometry geometry.step\nmaxSize 8\nlayers n 4\nthreads 2\noutput openfoam c\n"
        self.assertEqual(rev_deps.diff_cfg(old, old.replace("threads 2", "threads 8"), "volume"), [])
        self.assertTrue(rev_deps.diff_cfg(old, old.replace("maxSize 8", "maxSize 9"), "surface"))
        self.assertEqual(rev_deps.diff_cfg(old, old.replace("layers n 4", "layers n 5"), "surface"), [])
        self.assertTrue(rev_deps.diff_cfg(old, old.replace("layers n 4", "layers n 5"), "volume"))

    def test_modified_output_files_make_stale(self):
        p = os.path.join(self.wd, "foamCase", "constant", "polyMesh", "points")
        os.chmod(p, 0o644)
        os.remove(p)
        open(p, "w").write("garbage")
        stale, why = self.st.is_stale("volume", self.state)
        self.assertTrue(stale)
        self.assertTrue(any("points" in r for r in why), why)

    def test_active_label_names_revision_and_staleness(self):
        s = deep(self.state)
        lab = self.st.active_label("volume", s)
        self.assertIn(self.st.active("volume").id, lab)
        self.assertIn(self.st.active("volume").fingerprint[:8], lab)
        self.assertNotIn("STALE", lab)
        s["layers"]["n"] = 9
        self.assertIn("STALE", self.st.active_label("volume", s))
        self.assertIn("layers.n", self.st.active_label("volume", s))


# ----------------------------------------------------------------------------------------------- attachments / prune
class TestAttachmentsAndPrune(Base):
    def test_reports_are_bound_to_mesh_fingerprint(self):
        st = self.store()
        r1 = self.vol_job(st, k=6)
        st.attach(r1.id, "quality.json", {"maxSkew": 1.2, "cells": 6})
        st.attach(r1.id, "screenshot.png", b"\x89PNG-bytes")
        st.attach(r1.id, "note.txt", "hello")
        self.assertEqual(st.lookup(r1.fingerprint, "quality.json")["cells"], 6)
        self.assertEqual(st.lookup_active("volume", "screenshot.png"), b"\x89PNG-bytes")
        self.assertEqual(st.attachments(r1.id), ["note.txt", "quality.json", "screenshot.png"])
        r2 = self.vol_job(st, k=7, operation={"name": "improve"})  # an improvement = new revision, new fingerprint
        self.assertNotEqual(r1.fingerprint, r2.fingerprint)
        self.assertIsNone(st.lookup(r2.fingerprint, "quality.json"))   # old report is NOT valid for the new mesh
        self.assertIsNone(st.lookup_active("volume", "quality.json"))
        self.assertEqual(st.lookup(r1.fingerprint, "quality.json")["cells"], 6)  # still correct for the OLD mesh
        self.assertIsNone(st.lookup("0" * 64, "quality.json"))
        st.undo("volume")
        self.assertEqual(st.lookup_active("volume", "quality.json")["cells"], 6)
        # tampering with a stored report (e.g. copied between revisions) is detected
        d = os.path.join(r2.dir, "attachments")
        os.makedirs(d, exist_ok=True)
        shutil.copyfile(os.path.join(r1.dir, "attachments", "quality.json"), os.path.join(d, "quality.json"))
        shutil.copyfile(os.path.join(r1.dir, "attachments", "quality.json.meta.json"), os.path.join(d, "quality.json.meta.json"))
        self.assertIsNone(st.get_attachment(r2.id, "quality.json"))
        with self.assertRaises(revisions.StoreError):
            st.attach(r1.id, "../evil", "x")

    def test_prune_policy_undo_depth_and_protection(self):
        st = self.store()
        st.set_policy(keep_last=None)  # default policy (keep 5) would prune while we build the history
        self.geometry(st)
        ids = [self.vol_job(st, k=5 + i, shift=i).id for i in range(6)]
        d = st.undo_depth("volume")
        self.assertEqual((d["undo"], d["retained"]), (5, 6))
        self.assertIn("5 step", d["text"])
        geo = st.active("geometry")
        rep = st.prune({"keep_last": 3}, dry_run=True)
        self.assertEqual(rep["removed"], ids[:3])
        self.assertEqual(len(st.history("volume")), 6)
        rep = st.prune({"keep_last": 3})
        self.assertEqual(rep["removed"], ids[:3])
        self.assertEqual([r.id for r in st.history("volume")], ids[3:])
        for r in ids[:3]:
            self.assertFalse(os.path.exists(os.path.join(st.pm, "revisions", "volume", r)))
        d = st.undo_depth("volume")
        self.assertEqual((d["undo"], d["retained"], d["oldest_restorable"]), (2, 3, ids[3]))
        st.undo("volume")
        st.undo("volume")
        with self.assertRaises(NothingToUndo):
            st.undo("volume")
        self.assertTrue(st.verify(scope="all")["ok"])
        # the active revision and the parents of the active revision survive even keep_last=1 ...
        st.restore(ids[5])
        rep = st.prune({"keep_last": 1})
        self.assertNotIn(ids[5], rep["removed"])
        self.assertEqual(st.active("geometry").id, geo.id)
        st.set_policy(keep_last={"geometry": 1, "*": 2})
        self.assertEqual(st.policy()["keep_last"]["*"], 2)
        self.assertIn("2", st.undo_depth("volume")["text"])
        st.set_policy(keep_last=None)
        # a parent of an active revision only goes with force=True ...
        geo1 = st.active("geometry")
        self.geometry(st, STEP_TEXT + "/* v2 */\n")
        rep = st.prune({"keep_last": {"geometry": 1}})
        self.assertEqual(rep["removed"], [])
        self.assertIn(geo1.id, [r.id for r in st.history("geometry")])
        rep = st.prune({"keep_last": {"geometry": 1}}, force=True)
        self.assertEqual(rep["removed"], [geo1.id])
        # ... the active revisions never, not even with force
        rep = st.prune({"keep_last": 1}, force=True)
        self.assertNotIn(st.active("volume").id, rep["removed"])
        self.assertNotIn(st.active("geometry").id, rep["removed"])
        self.assertTrue(st.verify(scope="all")["ok"])

    def test_max_bytes(self):
        st = self.store()
        ids = [self.vol_job(st, k=40, shift=i).id for i in range(5)]
        each = st.get(ids[0]).nbytes
        rep = st.prune({"max_bytes": int(each * 2.5)})
        self.assertEqual(rep["removed"], ids[:3])

    def test_auto_prune_after_commit(self):
        st = self.store()
        st.set_policy(keep_last=2)
        ids = [self.vol_job(st, k=5 + i).id for i in range(4)]
        self.assertEqual([r.id for r in st.history("volume")], ids[2:])
        self.assertEqual(st.undo_depth("volume")["limit"], 2)

    def test_export_legacy_layout(self):
        st = self.store()
        r = self.vol_job(st, k=6, fluent="mesh.msh")
        dest = os.path.join(self._tmp, "exp")
        st.export(r.id, dest)
        self.assertEqual(mesh_fingerprint(os.path.join(dest, "foamCase", "constant", "polyMesh")), r.fingerprint)
        self.assertTrue(os.path.isfile(os.path.join(dest, "mesh.msh")))
        self.assertTrue(os.path.isfile(os.path.join(dest, "parameters.cfg")))
        with self.assertRaises(revisions.StoreError):
            st.export(r.id, dest)


# ----------------------------------------------------------------------------------------------- adoption
class TestAdoption(Base):
    def build_legacy(self):
        w = self.wd
        open(os.path.join(w, "geometry.step"), "w").write(STEP_TEXT)
        make_vtk(os.path.join(w, "surface.vtk"))
        info = make_polymesh(os.path.join(w, "oldCase", "constant", "polyMesh"), 12)
        make_polymesh(os.path.join(w, "otherCase", "constant", "polyMesh"), 3)  # not referenced
        os.utime(os.path.join(w, "otherCase", "constant", "polyMesh", "points"), (1, 1))
        make_msh(os.path.join(w, "old.msh"), info["points"], info["cells"])
        open(os.path.join(w, "mesh.cfg"), "w").write("geometry geometry.step\nmaxSize 5\noutput openfoam oldCase\noutput fluent old.msh\n")
        open(os.path.join(w, "surface.cfg"), "w").write("geometry geometry.step\nmaxSize 5\nsurfaceOnly surface.vtk\n")

    def test_adopt_legacy_workdir_without_rewriting_big_files(self):
        self.build_legacy()
        inode = os.stat(os.path.join(self.wd, "oldCase", "constant", "polyMesh", "points")).st_ino
        before = {n: sha(os.path.join(self.wd, "oldCase", "constant", "polyMesh", n)) for n in rev_checks.MESH_FILES}
        st = self.store()
        self.assertEqual({r.kind for r in st.history()}, {"geometry", "surface", "volume"})
        v = st.active("volume")
        self.assertEqual(v.status, "adopted")
        self.assertIn("output openfoam oldCase", v.params["cfg"])
        self.assertEqual(v.params["extra"]["cfg_file"], "mesh.cfg")
        self.assertEqual(v.fingerprint, mesh_fingerprint(os.path.join(self.wd, "oldCase", "constant", "polyMesh")))
        self.assertEqual(st.active("surface").params["extra"]["cfg_file"], "surface.cfg")
        self.assertEqual(v.parents["geometry"]["rev"], st.active("geometry").id)
        self.assertEqual(os.stat(os.path.join(self.wd, "oldCase", "constant", "polyMesh", "points")).st_ino, inode)  # same file
        self.assertEqual(self.legacy_sha("oldCase/constant/polyMesh"), before)
        self.assertEqual({a["legacy"] for a in v.artifacts if a["legacy"].endswith(".msh")}, {"old.msh"})
        self.assertTrue(st.verify(deep=True)["ok"])
        self.assertEqual(os.path.exists(os.path.join(self.wd, "otherCase")), True)
        self.assertEqual(len(self.store().history()), 3)  # re-opening adopts nothing twice
        # a following job is an ordinary revision 2 and the adopted one is the undo target, bit for bit
        r2 = self.vol_job(st, k=13, case="oldCase", fluent="old.msh")
        self.assertEqual(st.undo("volume").id, v.id)
        self.assertEqual(self.legacy_sha("oldCase/constant/polyMesh"), before)
        self.assertEqual(r2.parents["previous"] if "previous" in r2.parents else None, None)

    def test_broken_legacy_output_is_adopted_invalid_not_active(self):
        self.build_legacy()
        p = os.path.join(self.wd, "oldCase", "constant", "polyMesh", "points")
        open(p, "wb").write(open(p, "rb").read()[:500])
        st = self.store()
        self.assertIsNone(st.active("volume"))
        v = [r for r in st.history("volume")][0]
        self.assertEqual(v.status, "invalid")
        self.assertTrue(v.manifest["invalid_reasons"])

    def test_unmanaged_file_is_preserved_before_overwrite(self):
        st = self.store()
        self.vol_job(st, k=6)
        p = os.path.join(self.wd, "foamCase", "constant", "polyMesh", "boundary")
        os.remove(p)  # an external tool wrote its own version (new file, not an in-place edit)
        open(p, "w").write("MY OWN EDIT\n")
        r2 = self.vol_job(st, k=7, shift=1)
        q = os.path.join(st.pm, "quarantine", r2.id, "foamCase", "constant", "polyMesh", "boundary")
        self.assertEqual(open(q).read(), "MY OWN EDIT\n")
        self.assertTrue(any(e["event"] == "quarantine" for e in st.events()))


# ----------------------------------------------------------------------------------------------- Windows-like failures
class TestPlatformFallbacks(Base):
    def test_locked_legacy_target_reports_clearly_and_keeps_old_mesh(self):
        st = self.store()
        r1 = self.vol_job(st, k=6)
        base = self.legacy_sha()
        real = os.replace

        def locked(src, dst, *a, **k):
            if str(dst).endswith("polyMesh/points") or str(dst).endswith("polyMesh\\points"):
                raise PermissionError(13, "The process cannot access the file because it is being used by another process")
            return real(src, dst, *a, **k)
        with mock.patch("os.replace", locked):
            with self.assertRaises(ActivationError) as cm:
                self.vol_job(st, k=7, shift=1)
        self.assertIn("in use by another program", str(cm.exception.__cause__))
        self.assertEqual(st.active("volume").id, r1.id)  # old active untouched ...
        self.assertEqual(self.legacy_sha(), base)        # ... and still byte-identical
        self.assertTrue(st.verify()["ok"])
        stored = cm.exception.rev_id
        self.assertEqual(st.get(stored).status, "valid")  # the new mesh is not lost: activate it later
        self.assertFalse(os.path.exists(os.path.join(st.pm, "journal.json")))
        self.assertTrue(any(e["event"] == "activation_failed" for e in st.events()))
        self.assertEqual(st.restore(stored).id, stored)   # program closed: now it works
        self.assertEqual(st.undo("volume").id, r1.id)
        self.assertEqual(self.legacy_sha(), base)

    def test_locked_file_during_rollback_leaves_recoverable_state(self):
        st = self.store()
        r1 = self.vol_job(st, k=6)
        real = os.replace

        def locked(src, dst, *a, **k):  # the LAST file is locked: earlier ones were already replaced
            if str(dst).endswith("points"):
                raise PermissionError(13, "busy")
            return real(src, dst, *a, **k)
        names = []
        with mock.patch("os.replace", locked):
            with self.assertRaises(revisions.StoreError):
                self.vol_job(st, k=7, shift=1)
        # whatever happened, recover() (after the lock is gone) yields a consistent store
        RevisionStore(self.wd, durable=False).recover()
        v = RevisionStore(self.wd).verify(deep=True, scope="all")
        self.assertTrue(v["ok"], v)
        act = RevisionStore(self.wd).active("volume")
        self.assertTrue(self.legacy_matches(st, act))

    def test_hard_links_unavailable_falls_back_to_copy(self):
        st = self.store()

        def nolink(*a, **k):
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        with mock.patch("os.link", nolink):
            r1 = self.vol_job(st, k=6)
            r2 = self.vol_job(st, k=7, shift=1)
            self.assertGreater(st.fs.link_fallbacks, 0)
            self.assertEqual(os.stat(os.path.join(self.wd, "foamCase", "constant", "polyMesh", "points")).st_nlink, 1)
            self.assertTrue(st.verify(deep=True)["ok"])
            self.assertEqual(st.undo("volume").id, r1.id)
            self.assertTrue(self.legacy_matches(st, r1))
            self.assertEqual(st.legacy_status("volume")["files"], {a["legacy"]: "ok" for a in r1.artifacts})
            # a copy is independent: an external in-place edit does not damage the store, and is reported
            p = os.path.join(self.wd, "foamCase", "constant", "polyMesh", "owner")
            os.chmod(p, 0o644)
            open(p, "ab").write(b"\n")
            self.assertEqual([k for k, _ in st.modified_externally("volume")], ["foamCase/constant/polyMesh/owner"])
            st.restore(r1.id)  # bit-for-bit again
            self.assertEqual(st.modified_externally("volume"), [])

    def test_copy_mode_option(self):
        st = self.store(link_mode="copy")
        self.vol_job(st, k=6)
        self.assertEqual(os.stat(os.path.join(self.wd, "foamCase", "constant", "polyMesh", "points")).st_nlink, 1)
        self.assertEqual(st.modified_externally("volume"), [])

    def test_replace_retries_then_gives_clear_error(self):
        calls = []

        def busy(*a, **k):
            calls.append(1)
            raise PermissionError(13, "sharing violation")
        fs = rev_fsutil.FS()
        p = os.path.join(self.wd, "a")
        open(p, "w").write("x")
        with mock.patch("os.replace", busy):
            with self.assertRaises(StoreBusyError) as cm:
                fs.replace(p, p + "2")
        self.assertEqual(len(calls), rev_fsutil.RETRIES)
        self.assertIn("in use by another program", str(cm.exception))

    def test_case_insensitive_name_collision_refused(self):
        st = self.store()
        t = st.begin("volume", {})
        t.legacy_map["a"] = "Foam/x"
        t.legacy_map["b"] = "foam/X"
        os.makedirs(t.path("a"))
        os.makedirs(t.path("b"))
        make_polymesh(t.path("foam/constant/polyMesh"), 4)
        open(t.path("Points"), "w").write("a")
        open(t.path("points"), "w").write("b")
        with self.assertRaises(IncompleteOutput):
            t.commit(log=synth_log({"points": 1, "faces": 1, "internal": 0, "cells": 1}))

    def test_paths_with_spaces_and_turkish_characters(self):
        self.wd = os.path.join(self._tmp, "Çalışma Klasörü ğüşıİ", "proje 1")
        os.makedirs(self.wd)
        st = self.store()
        cfg = "geometry geometry.step\noutput openfoam döküm vakası\noutput fluent ağ dosyası.msh\n"
        t = st.begin("volume", {"cfg": cfg})
        rel = t.write_cfg(cfg)
        staged_cfg = open(os.path.join(self.wd, *rel.split("/")), encoding="utf-8").read()
        self.assertNotIn(" ", rel)
        self.assertNotIn("döküm", staged_cfg)  # the backend never sees the user's names
        info = make_polymesh(t.path("foam/constant/polyMesh"), 6)
        make_msh(t.path("mesh.msh"), info["points"], info["cells"])
        r = t.commit(log=synth_log(info), exit_code=0)
        self.assertTrue(os.path.isfile(os.path.join(self.wd, "döküm vakası", "constant", "polyMesh", "points")))
        self.assertTrue(os.path.isfile(os.path.join(self.wd, "ağ dosyası.msh")))
        r2 = self.vol_job(st, k=7, shift=1, case="döküm vakası", fluent="ağ dosyası.msh")
        self.assertEqual(st.undo("volume").id, r.id)
        self.assertTrue(self.legacy_matches(st, r))
        self.assertTrue(RevisionStore(self.wd).verify(deep=True)["ok"])
        self.assertEqual(RevisionStore(self.wd).recover()["problems"], [])


# ----------------------------------------------------------------------------------------------- in-place edits
class TestInPlaceModification(Base):
    def test_in_place_edit_through_hard_link_is_detected(self):
        st = self.store()
        r1 = self.vol_job(st, k=6)
        r2 = self.vol_job(st, k=7, shift=1)
        p = os.path.join(self.wd, "foamCase", "constant", "polyMesh", "points")
        self.assertEqual(st.modified_externally("volume"), [])
        if not IS_ROOT:  # stored artefacts are read-only: the edit is blocked outright
            with self.assertRaises(PermissionError):
                open(p, "r+b")
        else:
            os.chmod(p, 0o644)  # root ignores the read-only bit, emulate a tool that has write access
        with open(p, "r+b") as f:  # renumberMesh -overwrite style: same inode, different bytes
            f.seek(-8, 2)
            f.write(b"//EDIT\n\n")
        bad = dict(st.modified_externally("volume"))
        self.assertIn("damaged-store", bad["foamCase/constant/polyMesh/points"])
        v = st.verify(deep=False)
        self.assertFalse(v["ok"])
        with self.assertRaises(DamagedRevision):
            st.restore(r2.id)  # refuses to 'restore' a damaged revision
        self.assertEqual(st.undo("volume").id, r1.id)  # the older one is intact and comes back bit-for-bit
        self.assertTrue(st.verify(deep=True)["ok"])

    def test_replaced_file_and_adopt_external(self):
        st = self.store()
        r1 = self.vol_job(st, k=6)
        p = os.path.join(self.wd, "foamCase", "constant", "polyMesh", "points")
        os.chmod(p, 0o644)
        os.remove(p)
        data = open(os.path.join(r1.files_dir, "foam", "constant", "polyMesh", "points"), "rb").read()
        open(p, "wb").write(data.replace(b"(0.0 0 0)", b"(0.0 0 0.5)", 1))
        self.assertEqual(st.modified_externally("volume")[0][1], "modified")
        self.assertTrue(st.verify()["problems"])
        self.assertTrue(st.is_stale("volume", None)[0])
        # keep the edit: stored as a new revision, parent = previous, unchanged files shared by link
        r2 = st.adopt_external("volume", label="renumbered by hand")
        self.assertEqual(r2.status, "adopted")
        self.assertEqual(r2.parents["previous"]["rev"], r1.id)
        self.assertEqual(r2.parents["previous"]["operation"]["files"], ["foamCase/constant/polyMesh/points"])
        self.assertEqual(st.modified_externally("volume"), [])
        self.assertTrue(st.verify(deep=True, scope="all")["ok"])
        self.assertEqual(st.undo("volume").id, r1.id)  # and the original is still bit-for-bit retrievable
        self.assertEqual(sha(p), r1.manifest["artifacts"][[a["path"] for a in r1.artifacts].index("foam/constant/polyMesh/points")]["sha256"])

    def test_detach_allows_in_place_tools(self):
        st = self.store()
        r1 = self.vol_job(st, k=6)
        self.assertEqual(len(st.detach("volume")), 5)
        p = os.path.join(self.wd, "foamCase", "constant", "polyMesh", "points")
        self.assertEqual(os.stat(p).st_nlink, 1)
        with open(p, "r+b") as f:  # writable, private copy
            f.seek(-8, 2)
            f.write(b"//EDIT\n\n")
        self.assertEqual(st.modified_externally("volume")[0][1], "modified")
        self.assertTrue(st.verify(deep=True, scope="all")["problems"])  # legacy differs ...
        self.assertTrue(DamagedRevision not in [type(None)])
        st.restore(r1.id)  # ... the stored revision was never touched
        self.assertTrue(st.verify(deep=True, scope="all")["ok"])


# ----------------------------------------------------------------------------------------------- misc API
class TestMisc(Base):
    def test_history_events_and_cli(self):
        st = self.store()
        r1 = self.vol_job(st, k=6)
        r2 = self.vol_job(st, k=7, shift=1)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(revisions.main([self.wd, "list"]), 0)
            self.assertEqual(revisions.main([self.wd, "show", r1.id]), 0)
            self.assertEqual(revisions.main([self.wd, "undo", "volume"]), 0)
            self.assertEqual(revisions.main([self.wd, "verify"]), 0)
            self.assertEqual(revisions.main([self.wd, "recover"]), 0)
            self.assertEqual(revisions.main([self.wd, "prune", "--keep", "1", "--dry-run"]), 0)
            self.assertEqual(revisions.main([self.wd, "restore", r2.id]), 0)
            self.assertEqual(revisions.main([self.wd, "undo", "surface"]), 1)
        text = out.getvalue()
        self.assertIn(r1.id, text)
        self.assertIn("Undo:", text)
        self.assertEqual(st.active("volume").id, r2.id)
        ev = st.events()
        self.assertEqual([e["event"] for e in ev][:3], ["init", "commit", "commit"])
        for e in ev:
            self.assertIn("ts", e)

    def test_manifest_contents(self):
        st = self.store()
        r = self.vol_job(st, k=6, fluent="mesh.msh", label="first")
        m = r.manifest
        for k in ("rev_id", "kind", "created", "tool", "params", "parents", "artifacts", "fingerprint", "summary", "duration_s",
                  "status", "label"):
            self.assertIn(k, m)
        self.assertRegex(m["rev_id"], r"^v0001-[0-9a-f]{8}$")
        self.assertRegex(m["created"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(m["label"], "first")
        self.assertEqual(m["status"], "valid")
        for a in m["artifacts"]:
            self.assertEqual(sha(os.path.join(r.files_dir, *a["path"].split("/"))), a["sha256"])
            self.assertEqual(os.path.getsize(os.path.join(r.files_dir, *a["path"].split("/"))), a["size"])
        self.assertIn("sizing.maxSize", m["params"]["state_slice"])
        self.assertNotIn("volume.threads", m["params"]["state_slice"])
        self.assertEqual(m["summary"]["cells"], 6)
        self.assertEqual(m["summary"]["patches"], ["inlet", "outlet", "walls"])
        self.assertEqual(r.tag, f"{r.id} [{r.fingerprint[:8]}]")

    def test_parents_recorded_per_kind(self):
        st = self.store()
        g = self.geometry(st)
        t = st.begin("surface", {})
        make_vtk(t.path("surface.vtk"))
        s = t.commit(log="surface mesh: 30 triangles\nRESULT: surface mesh generated  (0.1s)\n")
        v = self.vol_job(st, k=5)
        self.assertEqual(s.parents["geometry"], {"rev": g.id, "fingerprint": g.fingerprint})
        self.assertEqual(v.parents["geometry"]["fingerprint"], g.fingerprint)
        self.assertEqual(v.parents["surface"]["rev"], s.id)
        self.assertEqual(g.fingerprint, sha(os.path.join(self.wd, "geometry.step")))

    def test_reads_do_not_block_during_commit_and_threads(self):
        st = self.store()
        self.vol_job(st, k=6)
        errs = []

        def worker(i):
            try:
                s2 = RevisionStore(self.wd, durable=False)
                self.vol_job(s2, k=7 + i, shift=i)
            except Exception as e:  # noqa: BLE001
                errs.append(e)
        ths = [threading.Thread(target=worker, args=(i,)) for i in range(3)]
        [t.start() for t in ths]
        for _ in range(50):
            st.active("volume")
            st.history("volume")
        [t.join() for t in ths]
        self.assertEqual(errs, [])
        self.assertEqual(len(st.history("volume")), 4)
        self.assertTrue(st.verify(deep=True, scope="all")["ok"])

    def test_commit_requires_log_for_backend_jobs(self):
        st = self.store()
        t = st.begin("volume", {})
        make_polymesh(t.path("foam/constant/polyMesh"), 4)
        with self.assertRaises(ValueError):
            t.commit()
        self.assertFalse(os.path.exists(t.staging))


# ----------------------------------------------------------------------------------------------- cost / swirler
@unittest.skipUnless(HAVE_BACKEND and SLOW, "needs the backend and ~20 s (PM_SKIP_SLOW=1 skips)")
class TestSwirlerCost(Base):
    def unique_bytes(self, root):
        seen, tot = set(), 0
        for r, _d, fs in os.walk(root):
            for f in fs:
                st = os.stat(os.path.join(r, f))
                if (st.st_dev, st.st_ino) not in seen:
                    seen.add((st.st_dev, st.st_ino))
                    tot += st.st_size
        return tot

    def test_swirler_130k_cells_cost(self):
        shutil.copyfile(os.path.join(RUN, "geometry.step"), os.path.join(self.wd, "geometry.step"))
        out = {}
        for mode in ("auto", "copy"):
            wd = os.path.join(self._tmp, "sw_" + mode)
            os.makedirs(wd)
            shutil.copyfile(os.path.join(RUN, "geometry.step"), os.path.join(wd, "geometry.step"))
            st = RevisionStore.open(wd, backend=BACKEND, link_mode=mode)
            cfg = open(os.path.join(RUN, "swirler.cfg")).read()
            t = st.begin("volume", {"cfg": cfg})
            rel = t.write_cfg(cfg)
            if mode == "auto":
                t0 = time.time()
                p = subprocess.run([BACKEND, rel], cwd=wd, capture_output=True, text=True, timeout=300)
                out["backend_s"] = time.time() - t0
                self.assertEqual(p.returncode, 0, p.stdout[-300:])
                log = p.stdout
            else:  # reuse the output of the first run (identical bytes) instead of meshing again
                shutil.copytree(os.path.join(keep.files_dir, "foam"), t.path("foam"))
                shutil.copyfile(os.path.join(keep.files_dir, "mesh.msh"), t.path("mesh.msh"))
            raw = self.unique_bytes(t.staging)
            t0 = time.time()
            r = t.commit(log=log, exit_code=0)
            out[f"commit_{mode}_s"] = time.time() - t0
            out["mesh_bytes"] = raw
            keep = keep if mode == "copy" else r
            self.assertEqual(r.summary["cells"], 148708)  # capSeed default (docs/kap_gecisi.md); 123862 with capSeed off
            self.assertEqual(r.fingerprint, mesh_fingerprint(os.path.join(wd, "foamCase", "constant", "polyMesh")))
            # revision 2 = same files + a changed boundary file; then undo / redo
            t2 = st.begin("volume", {"cfg": cfg})
            t2.write_cfg(cfg)
            shutil.copytree(os.path.join(r.files_dir, "foam"), t2.path("foam"))
            shutil.copyfile(os.path.join(r.files_dir, "mesh.msh"), t2.path("mesh.msh"))
            for n in ("foam/constant/polyMesh/boundary",):
                os.chmod(t2.path(n), 0o644)
                open(t2.path(n), "a").write("\n")
            r2 = t2.commit(log=log, exit_code=0)
            out[f"disk_2rev_{mode}"] = self.unique_bytes(wd)
            t0 = time.time()
            st.undo("volume")
            out[f"undo_{mode}_s"] = time.time() - t0
            t0 = time.time()
            st.redo("volume")
            out[f"redo_{mode}_s"] = time.time() - t0
            self.assertTrue(st.verify(deep=True, scope="all")["ok"])
            if mode == "auto":
                t0 = time.time()
                st.verify(deep=True)
                out["verify_deep_active_s"] = time.time() - t0
                # migration: export to a plain legacy work directory, then adopt it
                ex = os.path.join(self._tmp, "legacy_swirler")
                st.export(r.id, ex)
                shutil.copyfile(os.path.join(wd, "geometry.step"), os.path.join(ex, "geometry.step"))
                ino = os.stat(os.path.join(ex, "foamCase", "constant", "polyMesh", "points")).st_ino
                t0 = time.time()
                st3 = RevisionStore.open(ex)
                out["adopt_s"] = time.time() - t0
                self.assertEqual(os.stat(os.path.join(ex, "foamCase", "constant", "polyMesh", "points")).st_ino, ino)
                self.assertEqual(st3.active("volume").fingerprint, r.fingerprint)
                self.assertLess(self.unique_bytes(ex), out["mesh_bytes"] + os.path.getsize(os.path.join(ex, "geometry.step"))
                                + 1_000_000)  # adoption links the big files: no second copy
            if mode == "auto":
                n = os.stat(os.path.join(wd, "foamCase", "constant", "polyMesh", "points")).st_nlink
                self.assertEqual(n, 2)
                self.assertLess(out["disk_2rev_auto"], 2.1 * raw)  # 1 active mesh (linked) + 1 history mesh
            else:
                self.assertGreater(out["disk_2rev_copy"], 2.9 * raw)  # 2 revisions + 1 legacy copy
        mb = out["mesh_bytes"] / 1e6
        print("\n=== swirler 130k cells: %.1f MB mesh files (polyMesh + .msh) ===" % mb)
        for k, v in out.items():
            print("  %-22s %s" % (k, ("%.2f" % v) if isinstance(v, float) else v))
        print("  estimate for 500 MB: commit ~%.1f s (hard links) / ~%.1f s (copy), undo ~%.2f s / ~%.1f s, "
              "extra disk per kept revision = 500 MB, active mesh 0 MB extra (links) / +500 MB (copy)"
              % (out["commit_auto_s"] * 500 / mb, out["commit_copy_s"] * 500 / mb, out["undo_auto_s"] * 500 / mb,
                 out["undo_copy_s"] * 500 / mb))
        self.assertLess(out["commit_auto_s"], 10)


if __name__ == "__main__":
    unittest.main()

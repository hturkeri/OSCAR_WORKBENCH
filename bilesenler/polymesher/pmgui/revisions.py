"""Revision store: file-based, crash-safe state management for polyMesher work directories.

No Qt, standard library only (numpy optional, used by deep mesh checks), thread-safe, Windows/NTFS and Linux.

Concepts
--------
* A WORK DIRECTORY keeps its legacy outputs where the GUI, the backend and the user's solvers expect them
  (``geometry.step``, ``surface.vtk``, ``<foamCase>/constant/polyMesh/*``, ``mesh.msh`` ...).
* ``<workdir>/.pm/`` is the store.  Immutable *revisions* of three kinds (geometry, surface, volume; extensible)
  live in ``.pm/revisions/<kind>/<rev_id>/{manifest.json, files/..., attachments/..., log.txt}``.  The ACTIVE
  revision per kind is named by ``.pm/index.json``; the legacy files are HARD LINKS to the active revision's
  stored files (copy fallback), so activating, undoing and keeping history cost no extra disk for the active
  mesh and milliseconds of time.
* A job never writes to the legacy locations.  ``begin()`` hands out a private staging directory, the backend
  writes there, ``Txn.commit()`` checks, fingerprints and atomically activates, ``Txn.abort()`` throws away.

See docs/revizyon_deposu.md (Turkish) for layout, lifecycle, crash-consistency argument, API and limitations.
"""
import argparse
import contextlib
import datetime
import hashlib
import json
import os
import re
import secrets
import sys
import threading
import time

from . import rev_deps
from .rev_checks import (MESH_FILES, check_artifact, check_fluent_msh, check_polymesh, mesh_fingerprint,  # noqa: F401
                         parse_backend_log)
from .rev_fsutil import (FS, IS_WIN, ActivationError, DamagedRevision, IncompleteOutput, InvalidRevision,  # noqa: F401
                         NothingToUndo, SimulatedCrash, StoreBusyError, StoreError, UnknownRevision, lp,
                         same_file, sha256_file)

SCHEMA = 1
STORE_DIR = ".pm"
KIND_RE = re.compile(r"^[a-z][a-z0-9_]{0,23}$")
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.\-]{0,95}$")
PARENT_KINDS = {"geometry": (), "surface": ("geometry",), "volume": ("geometry", "surface")}
RESERVED_STAGING = ("owner.json", "job.cfg")
GEOMETRY_PATTERNS = ("geometry.step", "geometry_scdoc.json", "cad.vtk", "face_identities.txt")
DEFAULT_POLICY = {"keep_last": 5, "max_bytes": None}
_POLY = "constant/polyMesh"


def _now():
    return datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _num(rev_id):
    m = re.search(r"(\d+)-", rev_id)
    return int(m.group(1)) if m else 0


def _posix(p):
    return p.replace("\\", "/")


# ------------------------------------------------------------------------------------------------- locking
class _PathLock:
    def __init__(self):
        self.r = threading.RLock()
        self.depth = 0
        self.fh = None


_PL = {}
_PL_GUARD = threading.Lock()
_LIVE_TXNS = set()
_BACKEND_ID = {}


def _path_lock(path):
    key = os.path.normcase(os.path.abspath(path))
    with _PL_GUARD:
        return _PL.setdefault(key, _PathLock())


def _os_lock(fh, timeout):
    end = time.time() + timeout
    while True:
        try:
            if IS_WIN:
                import msvcrt
                fh.seek(0)
                msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            return
        except OSError:
            if time.time() > end:
                raise StoreBusyError("The revision store is locked by another MiHAD Mesher process (or a stuck "
                                     "operation); try again in a moment.") from None
            time.sleep(0.05)


def _os_unlock(fh):
    try:
        if IS_WIN:
            import msvcrt
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        pass


def _pid_alive(pid):
    if pid == os.getpid():
        return True
    try:
        if IS_WIN:
            import ctypes
            k = ctypes.windll.kernel32
            h = k.OpenProcess(0x1000, False, pid)
            if not h:
                return False
            code = ctypes.c_ulong()
            ok = k.GetExitCodeProcess(h, ctypes.byref(code))
            k.CloseHandle(h)
            return bool(ok) and code.value == 259
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except Exception:  # PermissionError: exists
        return True


def backend_identity(path):
    """sha256 of the backend executable (cached by path/size/mtime)."""
    if not path or not os.path.isfile(path):
        return None
    st = os.stat(path)
    key = (os.path.abspath(path), st.st_size, st.st_mtime_ns)
    if key not in _BACKEND_ID:
        _BACKEND_ID[key] = sha256_file(path)[0]
    return _BACKEND_ID[key]


# ------------------------------------------------------------------------------------------------- Revision
class Revision:
    """Read-only view of one stored revision (wraps its manifest)."""

    def __init__(self, store, manifest, is_active=False):
        self._store = store
        self.manifest = manifest
        self.is_active = is_active

    id = property(lambda s: s.manifest["rev_id"])
    kind = property(lambda s: s.manifest["kind"])
    status = property(lambda s: s.manifest["status"])
    fingerprint = property(lambda s: s.manifest["fingerprint"])
    created = property(lambda s: s.manifest["created"])
    label = property(lambda s: s.manifest.get("label", ""))
    parents = property(lambda s: s.manifest.get("parents", {}))
    params = property(lambda s: s.manifest.get("params", {}))
    summary = property(lambda s: s.manifest.get("summary", {}))
    artifacts = property(lambda s: s.manifest["artifacts"])
    nbytes = property(lambda s: s.manifest.get("bytes", 0))
    dir = property(lambda s: s._store._rev_dir(s.kind, s.id))
    files_dir = property(lambda s: os.path.join(s.dir, "files"))

    @property
    def polymesh_dir(self):
        """Store path of the (first) polyMesh directory of this revision, or None.  Read-only access for viewers of
        inactive / invalid-kept revisions (they have no legacy files).  Never write there."""
        for a in self.artifacts:
            if a["path"].endswith(_POLY + "/points"):
                return os.path.dirname(self.path(a["path"]))
        return None

    @property
    def tag(self):
        """Short label for window titles, screenshots and report footers: ``v0003-1a2b3c4d [9432e2e5]``."""
        return f"{self.id} [{(self.fingerprint or '')[:8]}]"

    def path(self, artifact_path):
        return os.path.join(self.files_dir, *artifact_path.split("/"))

    def to_dict(self):
        return json.loads(json.dumps(self.manifest))

    def __repr__(self):
        return f"<Revision {self.id} {self.kind} {self.status}{' ACTIVE' if self.is_active else ''}>"


# ------------------------------------------------------------------------------------------------- Txn
class Txn:
    """One job's private staging area.  Create with ``RevisionStore.begin``.

    Point the backend at the staging directory (paths in the cfg are relative to the backend's working
    directory = the work directory)::

        cfg_for_backend = txn.rewrite_cfg(cfg_text)   # output openfoam X -> .pm/staging/<id>/foam
        rel = txn.write_cfg(cfg_text)                  # ... and writes it: run  polyMesher <rel>
    """

    def __init__(self, store, kind, tid, params, parents, sources, operation, label, legacy_map):
        self.store, self.kind, self.id = store, kind, tid
        self.params, self.parents, self.sources = params, parents, sources
        self.operation, self.label = operation, label
        self.legacy_map = dict(legacy_map or {})
        self.expected = []
        self.started = time.time()
        self.done = False
        self.cfg_text = None
        self.staging = store._staging_dir(tid)
        self.staging_rel = _posix(os.path.relpath(self.staging, store.workdir))

    # ---- paths
    def path(self, name):
        """Absolute path of a staged file."""
        return os.path.join(self.staging, *name.split("/"))

    def rel(self, name):
        """Path as the backend must see it (relative to the work directory, forward slashes, no spaces)."""
        return self.staging_rel + "/" + name

    def stage_file(self, src, name):
        """Copy an input file (geometry, BOI ...) into the staging area under the artefact name ``name``."""
        dst = self.path(name)
        self.store.fs.makedirs(os.path.dirname(dst))
        self.store.fs.copyfile(src, dst)
        return dst

    def legacy_of(self, staged_rel):
        best = None
        for k in self.legacy_map:
            kk = k.strip("/")
            if staged_rel == kk or staged_rel.startswith(kk + "/"):
                if best is None or len(kk) > len(best[0]):
                    best = (kk, self.legacy_map[k].strip("/"))
        if best is None:
            return staged_rel
        return (best[1] + staged_rel[len(best[0]):]).strip("/")

    def expect(self, *names):
        self.expected += [n for n in names if n not in self.expected]

    # ---- cfg redirection
    _OUT = re.compile(r"^(\s*)(output\s+openfoam|output\s+fluent|surfaceOnly)(\s+)(\S.*?)\s*$")

    def rewrite_cfg(self, text):
        """The cfg text with its output lines pointed at the staging area:

            output openfoam <dir>   ->  output openfoam .pm/staging/<id>/foam      (polyMesh in foam/constant/polyMesh)
            output fluent <file>    ->  output fluent   .pm/staging/<id>/mesh.msh
            surfaceOnly <file>      ->  surfaceOnly     .pm/staging/<id>/surface.vtk

        The original destinations become the legacy locations of the committed artefacts.  The original text is
        what the manifest records as the job's parameters.  A case folder with spaces now works (the backend never
        sees its name)."""
        self.cfg_text = text
        out = []
        for line in text.splitlines():
            m = self._OUT.match(line)
            if m:
                key = re.sub(r"\s+", " ", m.group(2))
                legacy = self.store._legacy_rel(m.group(4).strip('"'))
                if key == "output openfoam":
                    self.legacy_map["foam"] = legacy
                    self.expect(*[f"foam/{_POLY}/{n}" for n in MESH_FILES])
                    line = f"{m.group(1)}output openfoam {self.rel('foam')}"
                elif key == "output fluent":
                    self.legacy_map["mesh.msh"] = legacy
                    self.expect("mesh.msh")
                    line = f"{m.group(1)}output fluent {self.rel('mesh.msh')}"
                else:
                    self.legacy_map["surface.vtk"] = legacy
                    self.expect("surface.vtk")
                    line = f"{m.group(1)}surfaceOnly {self.rel('surface.vtk')}"
            out.append(line)
        return "\n".join(out) + "\n"

    def write_cfg(self, text, name="job.cfg"):
        """Rewrite ``text`` for staging, write it into the staging area, return its backend-relative path."""
        new = self.rewrite_cfg(text)
        self.store.fs.write_atomic(self.path(name), new.encode("utf-8"))
        return self.rel(name)

    # ---- end of life
    def commit(self, validity=None, **kw):
        """Verify, fingerprint and atomically activate.  See ``RevisionStore.commit``."""
        return self.store._commit(self, validity, **kw)

    def abort(self, reason=""):
        """Cancelled / failed job: remove the staging area; the active revision is untouched.  Idempotent."""
        return self.store._abort(self, reason)

    def __enter__(self):
        return self

    def __exit__(self, et, ev, tb):
        if not self.done:
            self.abort("left the with-block without commit" + (f" ({et.__name__})" if et else ""))
        return False


# ------------------------------------------------------------------------------------------------- store
class RevisionStore:
    """Revision store of one work directory.  Prefer ``RevisionStore.open(workdir, ...)``."""

    def __init__(self, workdir, gui_version="", backend=None, link_mode="auto", readonly=True, durable=True,
                 hook=None):
        self.workdir = os.path.abspath(workdir)
        self.gui_version = gui_version
        self.backend = backend
        self.link_mode = link_mode      # "auto": hard links with copy fallback; "copy": always copy
        self.readonly = readonly        # stored artefacts (and the hard-linked legacy files) read-only
        self.fs = FS(hook=hook, durable=durable)
        self.pm = os.path.join(self.workdir, STORE_DIR)
        self._idx = None
        self._man = {}
        self._pl = _path_lock(self.pm)
        if link_mode == "copy":
            self.fs.link_or_copy = self._copy_only

    def _copy_only(self, src, dst):
        self.fs.copyfile(src, dst, tick=False)
        self.fs._tick("copy", dst)
        return "copy"

    # ---- paths
    _idx_path = property(lambda s: os.path.join(s.pm, "index.json"))
    _journal_path = property(lambda s: os.path.join(s.pm, "journal.json"))
    _events_path = property(lambda s: os.path.join(s.pm, "events.jsonl"))

    def _staging_dir(self, tid):
        return os.path.join(self.pm, "staging", tid)

    def _rev_dir(self, kind, rev_id):
        return os.path.join(self.pm, "revisions", kind, rev_id)

    def set_hook(self, hook):
        """Install the crash-injection hook (tests): hook(op, path) is called after every filesystem change."""
        self.fs.hook = hook

    def _legacy_rel(self, p):
        """Normalised legacy destination relative to the work directory (must stay inside it)."""
        p = os.path.expanduser(p)
        if os.path.isabs(p):
            rel = os.path.relpath(p, self.workdir)
        else:
            rel = p
        rel = _posix(os.path.normpath(rel))
        if rel.startswith("..") or os.path.isabs(rel) or re.match(r"^[A-Za-z]:", rel):
            raise StoreError(f"legacy output '{p}' lies outside the work directory")
        if rel == STORE_DIR or rel.startswith(STORE_DIR + "/"):
            raise StoreError("legacy outputs cannot live inside the .pm store")
        return rel

    # ---- open / init
    @classmethod
    def open(cls, workdir, auto_adopt=True, recover=True, **kw):
        """Create/open the store, run ``recover()`` (start-up repair) and adopt legacy outputs of a work
        directory that has none under revision control yet."""
        st = cls(workdir, **kw)
        st.init()
        if recover:
            st.recover()
        if auto_adopt:
            st.adopt_legacy()
        return st

    def init(self):
        os.makedirs(self.workdir, exist_ok=True)
        with self._lock():
            for d in ("revisions", "staging"):
                self.fs.makedirs(os.path.join(self.pm, d))
            if not os.path.isfile(self._idx_path):
                idx = {"schema": SCHEMA, "counter": 0, "generation": 0, "created": _now(), "active": {},
                       "nav": {}, "revisions": {}, "materialized": {}, "policy": dict(DEFAULT_POLICY)}
                self.fs.write_json_atomic(self._idx_path, idx)
                self.fs.write_atomic(os.path.join(self.pm, "README.txt"),
                                     b"polyMesher revision store. Managed automatically - do not edit or delete "
                                     b"files in here by hand (use the application or 'python -m pmgui.revisions').\n")
                if IS_WIN:
                    try:
                        import ctypes
                        ctypes.windll.kernel32.SetFileAttributesW(lp(self.pm), 0x2)  # hidden
                    except Exception:  # noqa: BLE001
                        pass
                self._event("init", schema=SCHEMA)

    @contextlib.contextmanager
    def _lock(self, timeout=30.0):
        pl = self._pl
        if not pl.r.acquire(timeout=timeout):
            raise StoreBusyError("The revision store is busy (another operation of this program is running).")
        try:
            if pl.depth == 0:
                os.makedirs(self.pm, exist_ok=True)
                pl.fh = open(lp(os.path.join(self.pm, "lock")), "a+b")
                try:
                    _os_lock(pl.fh, timeout)
                except BaseException:
                    pl.fh.close()
                    pl.fh = None
                    raise
            pl.depth += 1
            try:
                self._idx = self._read_index() if os.path.isfile(self._idx_path) else None
                yield
            finally:
                pl.depth -= 1
                if pl.depth == 0:
                    _os_unlock(pl.fh)
                    pl.fh.close()
                    pl.fh = None
        finally:
            pl.r.release()

    # ---- index / manifests
    def _read_index(self):
        last = None
        for _ in range(20):  # Windows: the file can be momentarily locked by a concurrent replace
            try:
                with open(lp(self._idx_path), "rb") as f:
                    idx = json.loads(f.read().decode("utf-8"))
                if idx.get("schema", 1) > SCHEMA:
                    raise StoreError("this revision store was written by a newer MiHAD Mesher version")
                return idx
            except FileNotFoundError:
                raise StoreError(f"not a MiHAD Mesher revision store (no {self._idx_path}); use "
                                 f"RevisionStore.open()") from None
            except (OSError, ValueError) as e:
                last = e
                time.sleep(0.01)
        raise StoreError(f"revision index unreadable: {last}; run recover()")

    def _index(self):
        """Fresh lock-free read (os.replace makes the index swap atomic)."""
        return self._read_index()

    def _write_index(self, idx):
        idx["generation"] = idx.get("generation", 0) + 1
        idx["updated"] = _now()
        self.fs.write_json_atomic(self._idx_path, idx)
        self._idx = idx

    def _manifest(self, kind, rev_id):
        m = self._man.get(rev_id)
        if m is None:
            try:
                with open(lp(os.path.join(self._rev_dir(kind, rev_id), "manifest.json")), "rb") as f:
                    m = json.loads(f.read().decode("utf-8"))
            except (OSError, ValueError) as e:
                raise UnknownRevision(f"manifest of {rev_id} unreadable: {e}") from None
            self._man[rev_id] = m
        return m

    def _rev(self, rev_id, idx=None):
        idx = idx or self._index()
        ent = idx["revisions"].get(rev_id)
        if ent is None:
            raise UnknownRevision(f"unknown revision '{rev_id}'")
        return Revision(self, self._manifest(ent["kind"], rev_id), idx["active"].get(ent["kind"]) == rev_id)

    def _event(self, event, /, **kw):
        rec = {"ts": _now(), "event": event}
        rec.update(kw)
        os.makedirs(self.pm, exist_ok=True)
        self.fs.append_line(self._events_path, json.dumps(rec, ensure_ascii=False, sort_keys=True))

    def events(self, last=None):
        """The append-only audit log (a torn last line after a crash is ignored)."""
        out = []
        try:
            with open(lp(self._events_path), "rb") as f:
                for line in f.read().decode("utf-8", "replace").splitlines():
                    try:
                        out.append(json.loads(line))
                    except ValueError:
                        pass
        except FileNotFoundError:
            pass
        return out[-last:] if last else out

    # ---- queries
    def active(self, kind):
        """The active Revision of ``kind`` or None (lock-free; safe from the GUI thread)."""
        idx = self._index()
        rid = idx["active"].get(kind)
        return self._rev(rid, idx) if rid else None

    def get(self, rev_id):
        return self._rev(rev_id)

    def history(self, kind=None):
        """Revisions of ``kind`` (all kinds if None), oldest first; ``is_active`` marks the active ones."""
        idx = self._index()
        ids = [i for i, e in idx["revisions"].items() if kind in (None, e["kind"])]
        ids.sort(key=_num)
        return [self._rev(i, idx) for i in ids]

    def policy(self):
        return dict(self._index().get("policy", DEFAULT_POLICY))

    def set_policy(self, keep_last=None, max_bytes=None):
        """Retention policy: keep_last = int or {kind: int, '*': int}; max_bytes = total store cap (or None)."""
        with self._lock():
            idx = self._idx
            idx["policy"] = {"keep_last": keep_last, "max_bytes": max_bytes}
            self._write_index(idx)

    # ---------------------------------------------------------------------------------------- begin
    def _resolve_ref(self, spec, idx):
        if isinstance(spec, dict):
            return {"rev": spec.get("rev"), "fingerprint": spec.get("fingerprint")}
        if spec is None:
            return {"rev": None, "fingerprint": None}
        if spec in idx["revisions"]:
            return {"rev": spec, "fingerprint": idx["revisions"][spec]["fingerprint"]}
        for rid, e in idx["revisions"].items():
            if e["fingerprint"] == spec:
                return {"rev": rid, "fingerprint": spec}
        return {"rev": None, "fingerprint": spec}

    def begin(self, kind, params=None, sources=None, *, legacy_map=None, label="", operation=None, parent=None):
        """Open a transaction for a job that will produce a ``kind`` revision.

        params   {"cfg": exact cfg text, "state": the GUI state dict (sliced per the dependency map), ...}
        sources  parents by kind {"geometry": rev_id|fingerprint, "surface": ...}; defaults to the ACTIVE
                 revisions at this moment.  Other entries (e.g. "file": path) are stored verbatim.
        operation  e.g. {"name": "auto node move", "params": {...}} for mesh improvement steps; the previous
                 revision (``parent``, default the active one) is then recorded as ``parents.previous``.
        legacy_map {staged name or folder: legacy destination relative to the work directory}; unmapped names are
                 identical to their legacy location.  ``Txn.rewrite_cfg`` fills it from the cfg output lines."""
        if not KIND_RE.match(kind):
            raise StoreError(f"invalid kind '{kind}'")
        params = dict(params or {})
        idx = self._index()
        parents = {}
        extra = dict(sources or {})
        for pk in PARENT_KINDS.get(kind, ()):
            spec = extra.pop(pk, None)
            if spec is None and idx["active"].get(pk):
                spec = idx["active"][pk]
            parents[pk] = self._resolve_ref(spec, idx)
        if operation is not None or parent is not None:
            prev = parent if parent is not None else idx["active"].get(kind)
            ref = self._resolve_ref(prev, idx)
            ref["operation"] = operation
            parents["previous"] = ref
        state = params.get("state")
        p = {"cfg": params.get("cfg"),
             "state_slice": rev_deps.state_slice(state, kind) if state is not None else None,
             "extra": {k: v for k, v in params.items() if k not in ("cfg", "state")}}
        tid = "t%x%04x%s" % (int(time.time()) & 0xfffffff, os.getpid() & 0xffff, secrets.token_hex(2))
        txn = Txn(self, kind, tid, p, parents, json.loads(json.dumps(extra, default=str)), operation, label,
                  {k: self._legacy_rel(v) for k, v in (legacy_map or {}).items()})
        txn.cfg_text = p["cfg"]
        os.makedirs(self.pm, exist_ok=True)
        self.fs.makedirs(txn.staging)
        self.fs.write_json_atomic(os.path.join(txn.staging, "owner.json"),
                                  {"pid": os.getpid(), "started": _now(), "kind": kind})
        _LIVE_TXNS.add((self.pm, tid))
        return txn

    # ---------------------------------------------------------------------------------------- abort
    def _abort(self, txn, reason):
        if txn.done:
            return False
        txn.done = True
        _LIVE_TXNS.discard((self.pm, txn.id))
        try:
            self.fs.rmtree(txn.staging)
            cleaned = True
        except StoreError:  # a killed backend may still hold a file on Windows; recover() removes it later
            cleaned = False
        try:
            self._event("abort", kind=txn.kind, txn=txn.id, reason=reason, cleaned=cleaned)
        except OSError:
            pass
        return True

    def _staged_files(self, txn):
        out = []
        for root, _d, files in os.walk(lp(txn.staging)):
            for f in files:
                rel = _posix(os.path.relpath(os.path.join(root, f), lp(txn.staging)))
                if rel not in RESERVED_STAGING:
                    out.append(rel)
        return sorted(out)

    # ---------------------------------------------------------------------------------------- commit
    @staticmethod
    def _norm_validity(v):
        if v is None or v is True:
            return True, "", {}
        if v is False:
            return False, "declared invalid by the caller", {}
        if isinstance(v, str):
            return False, v, {}
        if isinstance(v, (tuple, list)):
            return bool(v[0]), (v[1] if len(v) > 1 else ""), {}
        return bool(v.get("valid", True)), v.get("reason", ""), v.get("details", {})

    def _tool(self):
        return {"gui": self.gui_version, "backend_sha256": backend_identity(self.backend),
                "backend": os.path.basename(self.backend) if self.backend else None, "store_schema": SCHEMA,
                "python": sys.version.split()[0], "platform": sys.platform}

    def _hash_artifacts(self, root, rels, legacy_of, durable):
        arts = []
        for rel in rels:
            p = os.path.join(root, *rel.split("/"))
            sha, size = sha256_file(p, fsync=durable)
            arts.append({"path": rel, "legacy": legacy_of(rel), "size": size, "sha256": sha,
                         "mtime_ns": os.stat(lp(p)).st_mtime_ns})
        return arts

    @staticmethod
    def _polymesh_dirs(rels):
        return sorted({r[:-len("/points")] for r in rels if r.endswith(_POLY + "/points")})

    def _primary_fingerprint(self, kind, root, rels, arts):
        pm = self._polymesh_dirs(rels)
        if pm:
            return mesh_fingerprint(os.path.join(root, *pm[0].split("/")))
        by = {a["path"]: a for a in arts}
        if kind == "surface" and "surface.vtk" in by:
            return by["surface.vtk"]["sha256"]
        if kind == "geometry":
            # fingerprint of the geometry INPUTS (STEP files); tessellations / scdoc side files are derived
            steps = sorted((a for a in arts if a["path"].lower().endswith((".step", ".stp"))), key=lambda a: a["path"])
            if len(steps) == 1 and steps[0]["path"] == "geometry.step":
                return steps[0]["sha256"]  # the common case: plain sha256 of geometry.step
            if steps:
                h = hashlib.sha256()
                for a in steps:
                    h.update(f"{a['path']} {a['sha256']}\n".encode())
                return h.hexdigest()
        h = hashlib.sha256()
        for a in sorted(arts, key=lambda a: a["path"]):
            h.update(f"{a['path']} {a['sha256']} {a['size']}\n".encode())
        return h.hexdigest()

    def _make_rev_id(self, kind, counter, fingerprint):
        h = hashlib.sha256(f"{kind}|{counter}|{fingerprint}|{_now()}|{secrets.token_hex(4)}".encode()).hexdigest()[:8]
        return f"{kind[0]}{counter:04d}-{h}"

    def _commit(self, txn, validity=None, *, log=None, exit_code=None, summary=None, label=None, duration=None,
                activate=True, on_invalid="keep", require_result=None):
        """Verify the staged output, fingerprint it, write the manifest and (if valid) atomically activate it.

        validity   None | bool | str (reason) | (ok, reason) | {"valid": bool, "reason": str, "details": {}}
                   e.g. {"valid": False, "reason": "12 invalid cells"}  (acceptance f: repairs that violate a
                   protection or create an invalid cell must be reported here)
        log        the backend's complete stdout; REQUIRED for surface/volume jobs (RESULT line, summary numbers)
        on_invalid "keep": store as status 'invalid' (not active, for inspection) | "refuse": raise, store nothing
        Raises IncompleteOutput (truncated/missing output; staging removed, active untouched), InvalidRevision,
        ActivationError (stored, but a legacy file is locked: activate later with restore())."""
        if txn.done:
            raise StoreError("transaction already finished")
        kind = txn.kind
        try:
            rev = self._commit_inner(txn, validity, log, exit_code, summary, label, duration, activate, on_invalid,
                                     require_result)
        except BaseException as e:
            _LIVE_TXNS.discard((self.pm, txn.id))
            if isinstance(e, ActivationError):
                txn.done = True
            elif isinstance(e, Exception):
                txn.done = True
                for d in (txn.staging, os.path.join(self.pm, "revisions", kind, ".new-" + txn.id)):
                    try:
                        self.fs.rmtree(d)
                    except StoreError:
                        pass
                try:
                    self._event("commit_refused", kind=kind, txn=txn.id, reason=str(e)[:500])
                except OSError:
                    pass
            raise
        txn.done = True
        _LIVE_TXNS.discard((self.pm, txn.id))
        return rev

    def _commit_inner(self, txn, validity, log, exit_code, summary, label, duration, activate, on_invalid,
                      require_result):
        kind = txn.kind
        rels = self._staged_files(txn)
        problems, warnings, invalid = [], [], []
        # ---- completeness
        if not rels:
            problems.append("the job produced no output files")
        for e in txn.expected:
            if e not in rels:
                problems.append(f"expected output missing: {e}")
        legacy_seen = {}
        for rel in rels:
            lg = txn.legacy_of(rel)
            if lg.lower() in legacy_seen and legacy_seen[lg.lower()] != rel:
                problems.append(f"two outputs map to the same file name ignoring case: {lg}")
            legacy_seen[lg.lower()] = rel
            if _posix(lg).split("/")[0] == STORE_DIR:
                problems.append(f"output maps into the store: {lg}")
        pms = self._polymesh_dirs(rels)
        info = None
        for d in pms:
            r = check_polymesh(os.path.join(txn.staging, *d.split("/")))
            problems += [f"{d}: {p}" for p in r["problems"]]
            warnings += [f"{d}: {w}" for w in r["warnings"]]
            info = info or r
        if kind == "volume" and not pms:
            problems.append("no polyMesh (constant/polyMesh/points ...) in the output")
        for rel in rels:
            if pms and any(rel.startswith(d + "/") for d in pms):
                continue
            if os.path.getsize(lp(txn.path(rel))) == 0 and not rel.endswith(".txt"):
                problems.append(f"{rel}: empty file")
                continue
            r = check_artifact(txn.path(rel), rel)
            problems += [f"{rel}: {p}" for p in r["problems"]]
            if rel.endswith(".msh") and r.get("cells") is not None and info and info.get("nCells") not in (None, r["cells"]):
                problems.append(f"{rel}: {r['cells']} cells but the polyMesh has {info['nCells']}")
        # ---- the backend's verdict
        if require_result is None:
            require_result = kind in ("surface", "volume")
        parsed = parse_backend_log(log) if log is not None else None
        if require_result and parsed is None:
            raise ValueError("commit() needs the backend log (log=...) for surface/volume jobs")
        res = None
        if parsed is not None:
            res = parsed["result"]
            if require_result and not parsed["complete"]:
                problems.append("the backend printed no final RESULT line (job killed, cancelled or crashed)")
            v = parsed["verdict"]
            if v == "invalid":
                invalid.append("backend: " + str(res))
            elif v == "unknown":
                invalid.append("unrecognised backend RESULT line: " + str(res))
            elif v == "valid_limits_exceeded":
                warnings.append("quality limits exceeded: " + str(res))
            if exit_code not in (None, 0) and v in ("valid", "valid_limits_exceeded"):
                problems.append(f"exit code {exit_code} contradicts RESULT '{res}'")
        ok, reason, details = self._norm_validity(validity)
        if not ok:
            invalid.append("caller: " + (reason or "invalid"))
        if problems:
            raise IncompleteOutput(problems)
        if invalid and on_invalid == "refuse":
            raise InvalidRevision("; ".join(invalid))
        status = "invalid" if invalid else "valid"
        # ---- fingerprints (streaming; fsync in the same pass)
        arts = self._hash_artifacts(txn.staging, rels, txn.legacy_of, self.fs.durable)
        fp = self._primary_fingerprint(kind, txn.staging, rels, arts)
        smry = dict(parsed["summary"]) if parsed else {}
        if info and info.get("nCells") is not None:
            smry.setdefault("cells", info["nCells"])
            smry.setdefault("points", info["nPoints"])
            smry.setdefault("faces", info["nFaces"])
            smry.setdefault("internalFaces", info["nInternalFaces"])
            smry["patches"] = [p["name"] for p in info["patches"]]
        smry.update(summary or {})
        prev = txn.parents.get("previous")
        manifest = {
            "schema": SCHEMA, "kind": kind, "created": _now(), "label": label if label is not None else txn.label,
            "status": status, "invalid_reasons": invalid, "warnings": warnings, "validity_details": details,
            "tool": self._tool(), "params": txn.params, "parents": txn.parents, "sources": txn.sources,
            "operation": txn.operation, "artifacts": arts, "fingerprint": fp,
            "mesh_fingerprint": fp if pms else None, "summary": smry, "result": res, "exit_code": exit_code,
            "duration_s": round(duration if duration is not None else time.time() - txn.started, 3),
            "bytes": sum(a["size"] for a in arts), "unchanged_from_previous": bool(prev and prev.get("fingerprint") == fp),
        }
        # ---- read-only, publish immutable directory
        if self.readonly:
            for a in arts:
                self.fs.set_readonly(txn.path(a["path"]))
        newdir = os.path.join(self.pm, "revisions", kind, ".new-" + txn.id)
        self.fs.makedirs(newdir)
        self.fs.rename(txn.staging, os.path.join(newdir, "files"))  # staging dir is gone: nothing left to clean up
        for r in RESERVED_STAGING:  # our own bookkeeping files (owner.json, job.cfg) do not belong to the revision
            self.fs.remove(os.path.join(newdir, "files", r))
        if log is not None:
            self.fs.write_atomic(os.path.join(newdir, "log.txt"), log.encode("utf-8", "replace"))
        return self._publish(kind, newdir, manifest, activate and status == "valid", op="commit",
                             stored_inactive_event="commit_invalid_kept" if status == "invalid" else "commit_inactive")

    def _publish(self, kind, newdir, manifest, activate, op, stored_inactive_event="commit_inactive"):
        """Under the lock: number the revision, write its manifest, rename the .new dir into place (the revision
        becomes visible complete or not at all), then activate it (journalled) or just register it."""
        with self._lock():
            idx = self._idx
            counter = idx["counter"] + 1
            rev_id = self._make_rev_id(kind, counter, manifest["fingerprint"])
            manifest["rev_id"] = rev_id
            self.fs.write_json_atomic(os.path.join(newdir, "manifest.json"), manifest)
            revdir = self._rev_dir(kind, rev_id)
            self.fs.rename(newdir, revdir)
            self._man[rev_id] = manifest
            if activate:
                nav = idx.get("nav", {}).get(kind, {"stack": [], "pos": -1})
                stack = nav["stack"][:nav["pos"] + 1] + [rev_id]
                self._activate_locked(kind, rev_id, op, {"stack": stack, "pos": len(stack) - 1}, counter)
            else:
                self._apply_patch(idx, {"kind": kind, "register": [rev_id], "counter": counter, "active": "keep",
                                        "nav": None})
                self._write_index(idx)
                self._event(stored_inactive_event, kind=kind, rev=rev_id, status=manifest["status"],
                            fingerprint=manifest["fingerprint"])
            rev = Revision(self, manifest, idx["active"].get(kind) == rev_id)
        if activate:
            self._auto_prune()
        return rev

    # ---------------------------------------------------------------------------------------- activation
    def _entry(self, manifest):
        return {"kind": manifest["kind"], "created": manifest["created"], "status": manifest["status"],
                "fingerprint": manifest["fingerprint"], "bytes": manifest.get("bytes", 0),
                "label": manifest.get("label", ""),
                "parents": {k: (v or {}).get("rev") for k, v in manifest.get("parents", {}).items()}}

    def _apply_patch(self, idx, patch):
        """Idempotently apply an index change (also used by recover() to finish an interrupted activation)."""
        kind = patch["kind"]
        for rid in patch.get("register", []):
            m = self._manifest(kind if rid not in idx["revisions"] else idx["revisions"][rid]["kind"], rid)
            idx["revisions"][rid] = self._entry(m)
        idx["counter"] = max(idx["counter"], patch.get("counter", 0))
        if patch.get("nav") is not None:
            idx.setdefault("nav", {})[kind] = patch["nav"]
        a = patch.get("active", "keep")
        if a != "keep":
            if a is None:
                idx["active"].pop(kind, None)
                idx.setdefault("materialized", {}).pop(kind, None)
            else:
                idx["active"][kind] = a
                idx.setdefault("materialized", {})[kind] = self._materialized_record(kind, a)

    def _materialized_record(self, kind, rev_id):
        man = self._manifest(kind, rev_id)
        rec = {}
        for a in man["artifacts"]:
            dst = os.path.join(self.workdir, *a["legacy"].split("/"))
            src = os.path.join(self._rev_dir(kind, rev_id), "files", *a["path"].split("/"))
            try:
                st = os.stat(lp(dst))
            except OSError:
                continue
            rec[a["legacy"]] = {"rev": rev_id, "mode": "link" if same_file(src, dst) else "copy",
                                "size": st.st_size, "mtime_ns": st.st_mtime_ns}
        return rec

    def _activate_locked(self, kind, target_id, op, nav, counter=None, extra=None):
        """Journalled switch of the legacy files + index to ``target_id`` (lock held).

        1. journal (atomic) = the commit point: from here recover() always completes the switch
        2. legacy files: per file hard-link to <name>.pmnew, os.replace over the legacy name (atomic per file)
        3. index (atomic)   4. journal removed   5. event"""
        idx = self._idx
        kind_prev = idx["active"].get(kind)
        counter = counter if counter is not None else idx["counter"]
        patch = {"kind": kind, "register": [target_id], "counter": counter, "active": target_id, "nav": nav}
        journal = {"op": op, "kind": kind, "target": target_id, "previous": kind_prev, "patch": patch, "ts": _now()}
        self.fs.write_json_atomic(self._journal_path, journal)
        target_m = self._manifest(kind, target_id)
        prev_m = self._manifest(kind, kind_prev) if kind_prev else None
        try:
            self._materialize(kind, target_m, prev_m)
        except Exception as e:  # noqa: BLE001  (a handled failure, e.g. a locked file: NOT a crash)
            self._rollback(kind, journal, target_id, kind_prev, e)
            raise ActivationError(
                f"revision {target_id} was stored but could not be made active (the previous one is untouched): {e}",
                target_id) from e
        self._apply_patch(idx, patch)
        self._write_index(idx)
        self.fs.remove(self._journal_path)
        self._event(op, kind=kind, rev=target_id, previous=kind_prev, fingerprint=target_m["fingerprint"],
                    status=target_m["status"], **(extra or {}))

    def _rollback(self, kind, journal, target_id, prev_id, cause):
        idx = self._idx
        rb = {"op": "rollback", "kind": kind, "target": prev_id, "previous": target_id,
              "patch": {"kind": kind, "register": [target_id], "counter": journal["patch"]["counter"],
                        "active": prev_id, "nav": None}, "ts": _now(), "cause": str(cause)[:300]}
        try:
            self.fs.write_json_atomic(self._journal_path, rb)
            self._materialize(kind, self._manifest(kind, prev_id) if prev_id else None, self._manifest(kind, target_id))
            self._apply_patch(idx, rb["patch"])
            self._write_index(idx)
            self.fs.remove(self._journal_path)
            self._event("activation_failed", kind=kind, rev=target_id, restored=prev_id, error=str(cause)[:300])
        except Exception as e2:  # noqa: BLE001
            raise StoreError(f"activation of {target_id} failed ({cause}) and the previous revision could not be "
                             f"re-materialised ({e2}); close programs using the mesh files and run recover()") from e2

    def _is_managed(self, kind, art_prev, prev_id, dst):
        """Is the file at ``dst`` the (unmodified) materialisation of the previous revision's artefact?"""
        if art_prev is None or prev_id is None:
            return False
        src = os.path.join(self._rev_dir(kind, prev_id), "files", *art_prev["path"].split("/"))
        if same_file(src, dst):
            return True
        rec = (self._idx.get("materialized", {}).get(kind) or {}).get(art_prev["legacy"])
        if rec and rec.get("rev") == prev_id and rec.get("mode") == "copy":
            try:
                st = os.stat(lp(dst))
                return st.st_size == rec["size"] and st.st_mtime_ns == rec["mtime_ns"]
            except OSError:
                return False
        return False

    def _materialize(self, kind, target, previous):
        """Make the legacy files equal ``target``'s artefacts (idempotent, restartable).  Unmanaged files that
        would be overwritten are first preserved (hard link) in .pm/quarantine/<rev>/.  Files of ``previous`` that
        ``target`` does not have are removed when they are still the managed originals."""
        prev_by = {a["legacy"]: a for a in previous["artifacts"]} if previous else {}
        prev_id = previous["rev_id"] if previous else None
        tgt_id = target["rev_id"] if target else None
        done = set()
        if target:
            for a in target["artifacts"]:
                dst = os.path.join(self.workdir, *a["legacy"].split("/"))
                src = os.path.join(self._rev_dir(kind, tgt_id), "files", *a["path"].split("/"))
                done.add(a["legacy"])
                if same_file(src, dst):
                    continue
                if os.path.lexists(lp(dst)) and not self._is_managed(kind, prev_by.get(a["legacy"]), prev_id, dst):
                    q = os.path.join(self.pm, "quarantine", tgt_id, *a["legacy"].split("/"))
                    if not os.path.lexists(lp(q)):
                        self.fs.makedirs(os.path.dirname(q))
                        self.fs.link_or_copy(dst, q)
                        self._event("quarantine", kind=kind, file=a["legacy"], saved_as=_posix(os.path.relpath(q, self.workdir)))
                self.fs.makedirs(os.path.dirname(dst))
                tmp = dst + ".pmnew"
                if os.path.lexists(lp(tmp)):
                    self.fs.remove(tmp)
                self.fs.link_or_copy(src, tmp)
                self.fs.replace(tmp, dst)
                if os.path.lexists(lp(tmp)):  # POSIX: renaming a link onto its own inode is a no-op
                    self.fs.remove(tmp)
        for lg, a in prev_by.items():
            if lg in done:
                continue
            dst = os.path.join(self.workdir, *lg.split("/"))
            if os.path.lexists(lp(dst)) and self._is_managed(kind, a, prev_id, dst):
                self.fs.remove(dst)
            d = os.path.dirname(dst)  # also after a restarted run: the file may already be gone
            while d != self.workdir and d.startswith(self.workdir):
                try:
                    os.rmdir(lp(d))
                except OSError:
                    break
                d = os.path.dirname(d)

    # ---------------------------------------------------------------------------------------- recover
    def recover(self, repair_missing=True, force=False):
        """Start-up repair.  Idempotent.  Returns {"actions": [...], "problems": [...]}.

        1. an interrupted activation (journal) is rolled FORWARD (or back, if the journal says so);
        2. dead staging dirs, unpublished '.new-*' dirs, orphan revision dirs, '*.tmp' / '*.pmnew' leftovers are
           removed; read-only flags of stored artefacts are re-applied;
        3. active legacy files that are missing are re-linked (modified ones are only reported)."""
        actions, problems = [], []
        if not os.path.isfile(self._idx_path):
            if os.path.isdir(os.path.join(self.pm, "revisions")):
                self._rebuild_index(actions)
            else:
                return {"actions": actions, "problems": problems}
        with self._lock():
            idx = self._idx
            self._man.clear()
            # 1. journal
            if os.path.isfile(self._journal_path):
                try:
                    with open(lp(self._journal_path), "rb") as f:
                        j = json.loads(f.read().decode("utf-8"))
                except (OSError, ValueError):
                    j = None
                if j is None:
                    self.fs.remove(self._journal_path)
                    actions.append("removed unreadable journal")
                else:
                    kind, tgt = j["kind"], j["target"]
                    tdir_ok = tgt is None or os.path.isfile(os.path.join(self._rev_dir(kind, tgt), "manifest.json"))
                    if not tdir_ok:
                        problems.append(f"journal target {tgt} missing; rolling back to {j.get('previous')}")
                        tgt = j.get("previous")
                        j["patch"]["active"] = tgt
                        j["patch"]["register"] = []
                        j["patch"]["nav"] = None
                    pm_prev = self._manifest(kind, j["previous"]) if j.get("previous") and os.path.isfile(
                        os.path.join(self._rev_dir(kind, j["previous"]), "manifest.json")) else None
                    self._materialize(kind, self._manifest(kind, tgt) if tgt else None, pm_prev)
                    self._apply_patch(idx, j["patch"])
                    self._write_index(idx)
                    self.fs.remove(self._journal_path)
                    actions.append(f"{j['op']} of {kind}: {'rolled forward' if tgt == j['target'] else 'rolled back'} "
                                   f"to {tgt}")
                    self._event("recovered", kind=kind, op=j["op"], active=tgt)
            # 2. leftovers
            sdir = os.path.join(self.pm, "staging")
            for name in sorted(os.listdir(sdir)) if os.path.isdir(sdir) else []:
                d = os.path.join(sdir, name)
                if not force and (self.pm, name) in _LIVE_TXNS:
                    continue
                alive = False
                try:
                    with open(lp(os.path.join(d, "owner.json")), "rb") as f:
                        o = json.loads(f.read().decode("utf-8"))
                    alive = _pid_alive(o["pid"]) and o["pid"] != os.getpid()
                except (OSError, ValueError, KeyError):
                    alive = time.time() - os.stat(lp(d)).st_mtime < 60
                if alive and not force:
                    continue
                try:
                    self.fs.rmtree(d)
                    actions.append(f"removed dead staging dir {name}")
                except StoreError as e:
                    problems.append(str(e))
            rroot = os.path.join(self.pm, "revisions")
            for kind in sorted(os.listdir(rroot)) if os.path.isdir(rroot) else []:
                for name in sorted(os.listdir(os.path.join(rroot, kind))):
                    d = os.path.join(rroot, kind, name)
                    if name.startswith(".new-"):
                        if not force and (self.pm, name[5:]) in _LIVE_TXNS:
                            continue
                        self.fs.rmtree(d)
                        actions.append(f"removed unpublished revision dir {kind}/{name}")
                    elif name not in idx["revisions"]:
                        self.fs.rmtree(d)
                        actions.append(f"removed orphan revision dir {kind}/{name}")
                        self._event("orphan_removed", kind=kind, rev=name)
            for fn in ("index.json.tmp", "journal.json.tmp"):
                p = os.path.join(self.pm, fn)
                if os.path.exists(lp(p)):
                    self.fs.remove(p)
                    actions.append(f"removed {fn}")
            # table entries without a directory
            for rid in list(idx["revisions"]):
                e = idx["revisions"][rid]
                if not os.path.isfile(os.path.join(self._rev_dir(e["kind"], rid), "manifest.json")):
                    problems.append(f"revision {rid} is in the index but its folder is gone")
            # 3. active legacy files; read-only flags; *.pmnew
            for kind, rid in list(idx["active"].items()):
                try:
                    man = self._manifest(kind, rid)
                except StoreError as e:
                    problems.append(str(e))
                    continue
                for a in man["artifacts"]:
                    dst = os.path.join(self.workdir, *a["legacy"].split("/"))
                    src = os.path.join(self._rev_dir(kind, rid), "files", *a["path"].split("/"))
                    if os.path.lexists(lp(dst + ".pmnew")):
                        self.fs.remove(dst + ".pmnew")
                        actions.append(f"removed leftover {a['legacy']}.pmnew")
                    if self.readonly and os.path.exists(lp(src)):
                        self.fs.set_readonly(src)
                    if not os.path.lexists(lp(dst)) and repair_missing and os.path.exists(lp(src)):
                        self.fs.makedirs(os.path.dirname(dst))
                        tmp = dst + ".pmnew"
                        self.fs.link_or_copy(src, tmp)
                        self.fs.replace(tmp, dst)
                        actions.append(f"re-linked missing {a['legacy']}")
                idx["materialized"][kind] = self._materialized_record(kind, rid)
            self._write_index(idx) if actions else None
            if actions:
                self._event("recover", actions=actions[:50], problems=problems[:20])
        return {"actions": actions, "problems": problems}

    def _rebuild_index(self, actions):
        """The index is missing but revision folders exist: rebuild from the manifests (newest valid = active)."""
        idx = {"schema": SCHEMA, "counter": 0, "generation": 0, "created": _now(), "active": {}, "nav": {},
               "revisions": {}, "materialized": {}, "policy": dict(DEFAULT_POLICY)}
        rroot = os.path.join(self.pm, "revisions")
        for kind in sorted(os.listdir(rroot)):
            for name in sorted(os.listdir(os.path.join(rroot, kind))):
                mp = os.path.join(rroot, kind, name, "manifest.json")
                if name.startswith(".") or not os.path.isfile(mp):
                    continue
                m = self._manifest(kind, name)
                idx["revisions"][name] = self._entry(m)
                idx["counter"] = max(idx["counter"], int(re.search(r"(\d+)-", name).group(1)))
        for kind in {e["kind"] for e in idx["revisions"].values()}:
            ids = sorted([i for i, e in idx["revisions"].items() if e["kind"] == kind and e["status"] != "invalid"])
            if ids:
                idx["active"][kind] = ids[-1]
                idx["nav"][kind] = {"stack": ids, "pos": len(ids) - 1}
        self.fs.write_json_atomic(self._idx_path, idx)
        self._idx = idx
        actions.append("rebuilt the index from the revision manifests (newest valid revision active)")

    # ---------------------------------------------------------------------------------------- restore / undo
    def _verify_revision(self, rev, deep=True):
        """Stored artefacts vs manifest: size (and sha256 when deep).  Per-file sha equality implies the mesh
        fingerprint (a hash of the concatenated bytes) is equal too.  Raises DamagedRevision."""
        bad = []
        for a in rev.artifacts:
            p = rev.path(a["path"])
            try:
                st = os.stat(lp(p))
            except OSError:
                bad.append(f"{a['path']}: missing")
                continue
            if st.st_size != a["size"]:
                bad.append(f"{a['path']}: size {st.st_size} != {a['size']}")
            elif deep == "always" or (deep and st.st_mtime_ns != a["mtime_ns"]):
                if sha256_file(p)[0] != a["sha256"]:
                    bad.append(f"{a['path']}: content differs from the manifest (modified in place?)")
        if bad:
            raise DamagedRevision(f"revision {rev.id} is damaged: " + "; ".join(bad))

    def restore(self, rev_id, *, verify=True, allow_invalid=False, _nav="push", _op="restore"):
        """Make a previous revision active again, bit-for-bit: its stored artefacts are verified by sha256
        against the manifest, then materialised (hard links) at the legacy locations.  Recorded as an event.
        Invalid-kept revisions need ``allow_invalid=True``."""
        with self._lock():
            idx = self._idx
            rev = self._rev(rev_id, idx)
            if rev.status == "invalid" and not allow_invalid:
                raise InvalidRevision(f"revision {rev_id} is invalid ({'; '.join(rev.manifest.get('invalid_reasons', []))})"
                                      f"; pass allow_invalid=True to activate it anyway")
            if verify:
                self._verify_revision(rev, deep="always")
            kind = rev.kind
            nav = idx.get("nav", {}).get(kind, {"stack": [], "pos": -1})
            if _nav == "push":
                if idx["active"].get(kind) == rev_id:
                    nav = None  # already the active one: only (re)materialise, no new history entry
                else:
                    stack = nav["stack"][:nav["pos"] + 1] + [rev_id]
                    nav = {"stack": stack, "pos": len(stack) - 1}
            else:
                nav = _nav
            self._activate_locked(kind, rev_id, _op, nav, idx["counter"])
            return self._rev(rev_id)

    def _nav_target(self, idx, kind, step):
        nav = idx.get("nav", {}).get(kind)
        if not nav:
            return None, None
        i = nav["pos"] + step
        while 0 <= i < len(nav["stack"]):
            rid = nav["stack"][i]
            e = idx["revisions"].get(rid)
            if e and e["status"] != "invalid" and os.path.isdir(self._rev_dir(kind, rid)):
                return rid, i
            i += step
        return None, None

    def undo(self, kind):
        """Re-activate the previous valid revision of ``kind`` (bit-for-bit, verified).  The undone revision stays
        available for ``redo``.  Raises NothingToUndo."""
        with self._lock():
            rid, i = self._nav_target(self._idx, kind, -1)
            if rid is None:
                raise NothingToUndo(f"no earlier {kind} revision to go back to ({self.describe_depth(kind)})")
            nav = dict(self._idx["nav"][kind])
            nav["pos"] = i
            return self.restore(rid, _nav=nav, _op="undo")

    def redo(self, kind):
        with self._lock():
            rid, i = self._nav_target(self._idx, kind, +1)
            if rid is None:
                raise NothingToUndo(f"nothing to redo for {kind}")
            nav = dict(self._idx["nav"][kind])
            nav["pos"] = i
            return self.restore(rid, _nav=nav, _op="redo")

    def undo_depth(self, kind):
        """What the GUI shows: {'undo': n, 'redo': m, 'active', 'retained', 'limit', 'bytes', 'text', 'text_tr'}.
        ``undo`` is the number of earlier valid revisions still stored; ``limit`` the retention limit."""
        idx = self._index()
        nav = idx.get("nav", {}).get(kind, {"stack": [], "pos": -1})

        def usable(ids):
            return [r for r in ids if r in idx["revisions"] and idx["revisions"][r]["status"] != "invalid"
                    and os.path.isdir(self._rev_dir(kind, r))]
        und, red = usable(nav["stack"][:max(nav["pos"], 0)]), usable(nav["stack"][nav["pos"] + 1:])
        pol = idx.get("policy", DEFAULT_POLICY)
        kl = pol.get("keep_last")
        limit = kl.get(kind, kl.get("*")) if isinstance(kl, dict) else kl
        mine = [e for e in idx["revisions"].values() if e["kind"] == kind]
        d = {"kind": kind, "undo": len(und), "redo": len(red), "active": idx["active"].get(kind), "retained": len(mine),
             "limit": limit, "max_bytes": pol.get("max_bytes"), "bytes": sum(e["bytes"] for e in mine),
             "oldest_restorable": und[0] if und else None}
        lim_en = f"older versions beyond the last {limit} are deleted" if limit else "no count limit"
        lim_tr = f"son {limit} sürümden eskileri silinir" if limit else "sayı sınırı yok"
        if pol.get("max_bytes"):
            lim_en += f", store cap {pol['max_bytes'] / 1e9:.1f} GB"
            lim_tr += f", depo üst sınırı {pol['max_bytes'] / 1e9:.1f} GB"
        d["text"] = f"Undo: {len(und)} step(s), redo: {len(red)}; {lim_en}"
        d["text_tr"] = f"Geri al: {len(und)} adım, ileri al: {len(red)}; {lim_tr}"
        return d

    describe_depth = lambda self, kind: self.undo_depth(kind)["text"]  # noqa: E731

    # ---------------------------------------------------------------------------------------- staleness
    def is_stale(self, kind, current_params, current_sources=None, current_cfg=None, check_files=True):
        """(stale, reasons): is the ACTIVE ``kind`` revision out of date?

        current_params   the GUI state dict (``default_state()`` keys); only keys that the dependency map says
                         affect ``kind`` count, so viewer settings or ``volume.threads`` never make anything stale
        current_sources  {"geometry": fingerprint|rev_id} of the sources now; default = the active revisions
        current_cfg      cfg text of the would-be job (fallback when the revision has no recorded state,
                         e.g. adopted ones)
        Also stale: no active revision, a source fingerprint change (LINEAGE), legacy files modified/missing."""
        rev = self.active(kind)
        if rev is None:
            return True, [f"no active {kind} revision"]
        reasons = []
        sl = rev.params.get("state_slice")
        if sl is not None and current_params is not None:
            reasons += rev_deps.diff_state(sl, current_params, kind)
        elif current_cfg is not None and rev.params.get("cfg"):
            reasons += rev_deps.diff_cfg(rev.params["cfg"], current_cfg, kind)
        idx = self._index()
        for pk in rev_deps.LINEAGE.get(kind, ()):
            old = (rev.parents.get(pk) or {}).get("fingerprint")
            if current_sources and pk in current_sources:
                new = self._resolve_ref(current_sources[pk], idx)["fingerprint"]
            else:
                a = idx["active"].get(pk)
                new = idx["revisions"][a]["fingerprint"] if a else None
            if old and new and old != new:
                reasons.append(f"source {pk} changed: {old[:8]} -> {new[:8]}")
        if check_files:
            for lg, st in self.legacy_status(kind)["files"].items():
                if st not in ("ok",):
                    reasons.append(f"output file {lg}: {st}")
        return bool(reasons), reasons

    def staleness(self, current_params, current_sources=None, current_cfg=None):
        """{kind: (stale, reasons)} for every kind that has a revision."""
        kinds = sorted(set(self._index()["active"]) | set(PARENT_KINDS))
        return {k: self.is_stale(k, current_params, current_sources, current_cfg) for k in kinds}

    # ---------------------------------------------------------------------------------------- legacy checks
    def _store_file_ok(self, rev, art, deep=False):
        p = rev.path(art["path"])
        try:
            st = os.stat(lp(p))
        except OSError:
            return False
        if st.st_size != art["size"]:
            return False
        if st.st_mtime_ns == art["mtime_ns"] and not deep:
            return True
        return sha256_file(p)[0] == art["sha256"]

    def legacy_status(self, kind, deep=False):
        """Per legacy file of the active revision: ok | missing | replaced-by-different-file |
        modified | damaged-store (a hard-linked store file was modified in place).  Stat-only unless a stat
        differs (then the content hash decides), so cheap enough to call on window focus."""
        idx = self._index()
        rid = idx["active"].get(kind)
        out = {"kind": kind, "rev": rid, "files": {}}
        if not rid:
            return out
        rev = self._rev(rid, idx)
        rec = idx.get("materialized", {}).get(kind, {})
        for a in rev.artifacts:
            dst = os.path.join(self.workdir, *a["legacy"].split("/"))
            src = rev.path(a["path"])
            if not os.path.lexists(lp(dst)):
                out["files"][a["legacy"]] = "missing"
                continue
            sok = self._store_file_ok(rev, a, deep)
            if same_file(src, dst):
                out["files"][a["legacy"]] = "ok" if sok else "damaged-store (modified in place through the hard link)"
                continue
            r = rec.get(a["legacy"])
            st = os.stat(lp(dst))
            if r and r["mode"] == "copy" and r["rev"] == rid and st.st_size == r["size"] and st.st_mtime_ns == r["mtime_ns"]:
                out["files"][a["legacy"]] = "ok"
            elif st.st_size == a["size"] and sha256_file(dst)[0] == a["sha256"]:
                out["files"][a["legacy"]] = "ok"
            else:
                out["files"][a["legacy"]] = "modified"
        return out

    def modified_externally(self, kind):
        """[(legacy path, state)] of legacy files that are no longer the active revision's content."""
        return [(k, v) for k, v in self.legacy_status(kind)["files"].items() if v != "ok"]

    def detach(self, kind):
        """Replace the hard-linked legacy files of the active revision by private WRITABLE copies so that a tool may
        modify them in place (e.g. ``renumberMesh -overwrite``) without touching the stored revision.  Afterwards
        ``modified_externally`` reports the edit and ``adopt_external`` stores it as a new revision."""
        with self._lock():
            rid = self._idx["active"].get(kind)
            if not rid:
                return []
            rev = self._rev(rid)
            out = []
            for a in rev.artifacts:
                dst = os.path.join(self.workdir, *a["legacy"].split("/"))
                if os.path.exists(lp(dst)) and same_file(rev.path(a["path"]), dst):
                    tmp = dst + ".pmnew"
                    self.fs.copyfile(dst, tmp)
                    self.fs.set_writable(tmp)
                    self.fs.replace(tmp, dst)
                    out.append(a["legacy"])
            self._idx["materialized"][kind] = self._materialized_record(kind, rid)
            self._write_index(self._idx)
            self._event("detach", kind=kind, rev=rid, files=out)
            return out

    def adopt_external(self, kind, label="modified outside MiHAD Mesher"):
        """Store the CURRENT legacy files of ``kind`` (edited by an external tool) as a new revision
        (status 'adopted', parent = the previously active one) and make it active.  Unchanged files are shared
        with the previous revision by hard link (no copy)."""
        with self._lock():
            rid = self._idx["active"].get(kind)
            if not rid:
                raise StoreError(f"no active {kind} revision to compare with")
            prev = self._rev(rid)
            tid = "x%x%s" % (int(time.time()) & 0xfffffff, secrets.token_hex(2))
            newdir = os.path.join(self.pm, "revisions", kind, ".new-" + tid)
            changed = []
            for a in prev.artifacts:
                dst = os.path.join(self.workdir, *a["legacy"].split("/"))
                if not os.path.exists(lp(dst)):
                    raise StoreError(f"legacy file {a['legacy']} is missing; use restore() instead")
                tp = os.path.join(newdir, "files", *a["path"].split("/"))
                self.fs.makedirs(os.path.dirname(tp))
                if same_file(prev.path(a["path"]), dst) and self._store_file_ok(prev, a, True):
                    self.fs.link_or_copy(prev.path(a["path"]), tp)
                else:
                    if sha256_file(dst)[0] == a["sha256"]:
                        self.fs.link_or_copy(prev.path(a["path"]), tp)
                    else:
                        changed.append(a["legacy"])
                        self.fs.link_or_copy(dst, tp)
                if self.readonly:
                    self.fs.set_readonly(tp)
            rels = [a["path"] for a in prev.artifacts]
            lmap = {a["path"]: a["legacy"] for a in prev.artifacts}
            return self._finish_import(kind, newdir, rels, lambda r: lmap[r], label, "adopted",
                                       {"name": "external modification adopted", "files": changed}, prev,
                                       event="adopt_external")

    # ---------------------------------------------------------------------------------------- adoption
    def _scan_legacy(self):
        w = self.workdir
        found = {}
        geo = {"geometry.step": "geometry.step"} if os.path.isfile(os.path.join(w, "geometry.step")) else {}
        if geo:
            for f in sorted(os.listdir(w)):
                if f in GEOMETRY_PATTERNS or re.match(r"^boi_\d+\.(step|vtk)$", f):
                    geo[f] = f
            found["geometry"] = {"files": geo}
        cfgs = {}
        for f in sorted(os.listdir(w)):
            if f.lower().endswith(".cfg") and os.path.isfile(os.path.join(w, f)):
                try:
                    with open(os.path.join(w, f), "r", errors="replace") as fh:
                        cfgs[f] = fh.read()
                except OSError:
                    pass
        if os.path.isfile(os.path.join(w, "surface.vtk")):
            txt = cfgs.get("surface.cfg")
            found["surface"] = {"files": {"surface.vtk": "surface.vtk"}, "cfg": txt,
                                "cfg_file": "surface.cfg" if txt else None}
        # volume: case dir from mesh.cfg, else any cfg with an output line, else newest polyMesh in a subfolder
        case, fluent, cfg_file = None, None, None
        order = (["mesh.cfg"] if "mesh.cfg" in cfgs else []) + [c for c in cfgs if c != "mesh.cfg"]
        for c in order:
            kv = {}
            for k, rest in rev_deps.parse_cfg(cfgs[c]):
                if k == "output":
                    p = rest.split(None, 1)
                    if len(p) == 2:
                        kv[p[0]] = p[1].strip('"')
            cand = kv.get("openfoam")
            if cand and os.path.isfile(os.path.join(w, cand, *_POLY.split("/"), "points")):
                case, fluent, cfg_file = cand, kv.get("fluent"), c
                break
        if case is None:
            best = None
            for d in sorted(os.listdir(w)):
                pth = os.path.join(w, d, *_POLY.split("/"), "points")
                if d != STORE_DIR and os.path.isfile(pth) and (best is None or os.path.getmtime(pth) > best[0]):
                    best = (os.path.getmtime(pth), d)
            if best:
                case = best[1]
                if os.path.isfile(os.path.join(w, "mesh.msh")):
                    fluent = "mesh.msh"
        if case:
            files = {f"foam/{_POLY}/{n}": f"{_posix(case)}/{_POLY}/{n}" for n in MESH_FILES
                     if os.path.isfile(os.path.join(w, case, *_POLY.split("/"), n))}
            if fluent and os.path.isfile(os.path.join(w, fluent)):
                files["mesh.msh"] = _posix(fluent)
            found["volume"] = {"files": files, "cfg": cfgs.get(cfg_file) if cfg_file else None, "cfg_file": cfg_file}
        return found

    def adopt_legacy(self):
        """Migration: put legacy outputs that are not under revision control into the store as revision 'adopted'
        (hard links - the big files are not rewritten; their content is read once for the sha256) and make them
        active.  Kinds that already have revisions are left alone.  Returns the adopted Revisions."""
        out = []
        with self._lock():
            found = self._scan_legacy()
            for kind in ("geometry", "surface", "volume"):
                if kind not in found or any(e["kind"] == kind for e in self._idx["revisions"].values()):
                    continue
                f = found[kind]
                tid = "a%x%s" % (int(time.time()) & 0xfffffff, secrets.token_hex(2))
                newdir = os.path.join(self.pm, "revisions", kind, ".new-" + tid)
                lmap = {}
                for staged, legacy in sorted(f["files"].items()):
                    tp = os.path.join(newdir, "files", *staged.split("/"))
                    self.fs.makedirs(os.path.dirname(tp))
                    self.fs.link_or_copy(os.path.join(self.workdir, *legacy.split("/")), tp)
                    if self.readonly:
                        self.fs.set_readonly(tp)
                    lmap[staged] = legacy
                out.append(self._finish_import(kind, newdir, sorted(lmap), lambda r, m=lmap: m[r], "adopted legacy outputs",
                                               "adopted", None, None, event="adopt",
                                               cfg=f.get("cfg"), cfg_file=f.get("cfg_file")))
        return out

    def _finish_import(self, kind, newdir, rels, legacy_of, label, status, operation, prev, event, cfg=None,
                       cfg_file=None):
        """Common tail of adopt_legacy / adopt_external (lock held): check, hash, manifest, publish, activate."""
        problems = []
        pms = self._polymesh_dirs(rels)
        for d in pms:
            problems += check_polymesh(os.path.join(newdir, "files", *d.split("/")))["problems"]
        for r in rels:
            if not any(r.startswith(d + "/") for d in pms):
                problems += check_artifact(os.path.join(newdir, "files", *r.split("/")), r)["problems"]
        arts = self._hash_artifacts(os.path.join(newdir, "files"), rels, legacy_of, self.fs.durable)
        fp = self._primary_fingerprint(kind, os.path.join(newdir, "files"), rels, arts)
        idx = self._idx
        parents = {}
        for pk in PARENT_KINDS.get(kind, ()):
            parents[pk] = self._resolve_ref(idx["active"].get(pk), idx)
            parents[pk]["assumed"] = True
        if prev is not None:
            parents["previous"] = {"rev": prev.id, "fingerprint": prev.fingerprint, "operation": operation}
        smry = {}
        if pms:
            info = check_polymesh(os.path.join(newdir, "files", *pms[0].split("/")))
            smry = {k: info[k] for k in ("nPoints", "nCells", "nFaces", "nInternalFaces") if info.get(k) is not None}
        manifest = {
            "schema": SCHEMA, "kind": kind, "created": _now(), "label": label, "status": "invalid" if problems else status,
            "invalid_reasons": problems, "warnings": [], "tool": self._tool(),
            "params": {"cfg": cfg if cfg is not None else (prev.params.get("cfg") if prev else None),
                       "state_slice": None, "extra": {"cfg_file": cfg_file, "assumed": True}},
            "parents": parents, "sources": {}, "operation": operation, "artifacts": arts, "fingerprint": fp,
            "mesh_fingerprint": fp if pms else None, "summary": smry, "result": None, "exit_code": None,
            "duration_s": 0.0, "bytes": sum(a["size"] for a in arts),
            "unchanged_from_previous": bool(prev and prev.fingerprint == fp)}
        if problems:  # an unusable legacy output is kept for inspection, never made active
            return self._publish_locked_adopt(kind, newdir, manifest, activate=False)
        return self._publish_locked_adopt(kind, newdir, manifest, activate=True)

    def _publish_locked_adopt(self, kind, newdir, manifest, activate):
        idx = self._idx
        counter = idx["counter"] + 1
        rev_id = self._make_rev_id(kind, counter, manifest["fingerprint"])
        manifest["rev_id"] = rev_id
        self.fs.write_json_atomic(os.path.join(newdir, "manifest.json"), manifest)
        self.fs.rename(newdir, self._rev_dir(kind, rev_id))
        self._man[rev_id] = manifest
        if activate and self._idx["active"].get(kind):  # adopt_external: legacy already holds the content mostly
            nav = idx["nav"].get(kind, {"stack": [], "pos": -1})
            stack = nav["stack"][:nav["pos"] + 1] + [rev_id]
            self._activate_locked(kind, rev_id, "adopt_external", {"stack": stack, "pos": len(stack) - 1}, counter)
        else:
            patch = {"kind": kind, "register": [rev_id], "counter": counter, "active": rev_id if activate else "keep",
                     "nav": {"stack": [rev_id], "pos": 0} if activate else None}
            self._apply_patch(idx, patch)
            self._write_index(idx)
            self._event("adopt", kind=kind, rev=rev_id, status=manifest["status"], fingerprint=manifest["fingerprint"])
        return Revision(self, manifest, self._idx["active"].get(kind) == rev_id)

    # ---------------------------------------------------------------------------------------- attachments
    @staticmethod
    def _check_name(name):
        if not NAME_RE.match(name) or name.endswith(".meta.json"):
            raise StoreError(f"invalid attachment name '{name}'")

    def attach(self, rev_id, name, data, kind=None):
        """Bind a report / cache entry to a revision.  ``data``: bytes | str | JSON-able.  The entry records the
        revision's fingerprint; ``lookup`` only ever returns it for exactly that fingerprint."""
        self._check_name(name)
        with self._lock():
            rev = self._rev(rev_id, self._idx)
            if isinstance(data, bytes):
                raw, typ = data, "bytes"
            elif isinstance(data, str):
                raw, typ = data.encode("utf-8"), "text"
            else:
                raw, typ = json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False).encode("utf-8"), "json"
            d = os.path.join(rev.dir, "attachments")
            self.fs.makedirs(d)
            self.fs.write_atomic(os.path.join(d, name), raw)
            self.fs.write_json_atomic(os.path.join(d, name + ".meta.json"),
                                      {"rev": rev_id, "fingerprint": rev.fingerprint, "type": typ, "size": len(raw),
                                       "sha256": hashlib.sha256(raw).hexdigest(), "created": _now()})
            self._event("attach", rev=rev_id, name=name, size=len(raw))

    def get_attachment(self, rev_id, name):
        rev = self._rev(rev_id)
        p = os.path.join(rev.dir, "attachments", name)
        try:
            with open(lp(p + ".meta.json"), "rb") as f:
                meta = json.loads(f.read().decode("utf-8"))
            with open(lp(p), "rb") as f:
                raw = f.read()
        except (OSError, ValueError):
            return None
        if meta.get("fingerprint") != rev.fingerprint or hashlib.sha256(raw).hexdigest() != meta.get("sha256"):
            return None
        return raw if meta["type"] == "bytes" else raw.decode("utf-8") if meta["type"] == "text" else json.loads(raw)

    def attachments(self, rev_id):
        d = os.path.join(self._rev(rev_id).dir, "attachments")
        return sorted(f for f in os.listdir(d) if not f.endswith((".meta.json", ".tmp"))) if os.path.isdir(d) else []

    def lookup(self, fingerprint, name):
        """The report / cache ``name`` of a mesh with exactly this fingerprint, or None.  Never returns data
        that belongs to another mesh; an improved mesh (new fingerprint) finds nothing until it is re-analysed."""
        idx = self._index()
        for rid in sorted((r for r, e in idx["revisions"].items() if e["fingerprint"] == fingerprint), reverse=True):
            v = self.get_attachment(rid, name)
            if v is not None:
                return v
        return None

    def lookup_active(self, kind, name):
        """Attachment of the ACTIVE revision of ``kind`` (None when absent: e.g. right after an improvement)."""
        rev = self.active(kind)
        return self.get_attachment(rev.id, name) if rev else None

    def active_label(self, kind, current_params=None):
        """Text for screenshots, report headers and the viewer title: which revision is shown, and whether it is stale."""
        rev = self.active(kind)
        if rev is None:
            return f"{kind}: (none)"
        s = f"{kind} {rev.tag} {rev.created} {rev.status}"
        if current_params is not None:
            stale, why = self.is_stale(kind, current_params)
            if stale:
                s += " STALE: " + "; ".join(why[:2])
        return s

    # ---------------------------------------------------------------------------------------- prune / export
    def _protected(self, idx, force):
        prot = set(idx["active"].values())
        if not force:
            for rid in list(prot):
                for ref in idx["revisions"][rid].get("parents", {}).values():
                    if ref:
                        prot.add(ref)
        return prot

    def prune(self, policy=None, *, force=False, dry_run=False, purge_quarantine=False):
        """Apply a retention policy: {"keep_last": N | {kind: N}, "max_bytes": B}; default = the stored policy.
        Never deletes an ACTIVE revision, nor (unless force) a direct parent of an active one.  Returns
        {"removed": [ids], "freed": bytes}.  The index is updated BEFORE folders are deleted (crash-safe)."""
        with self._lock():
            idx = self._idx
            pol = policy if policy is not None else idx.get("policy", DEFAULT_POLICY)
            prot = self._protected(idx, force)
            remove = []
            kl = pol.get("keep_last")
            by_kind = {}
            for rid, e in idx["revisions"].items():
                by_kind.setdefault(e["kind"], []).append(rid)
            key = _num
            for kind, ids in by_kind.items():
                n = kl.get(kind, kl.get("*")) if isinstance(kl, dict) else kl
                if n:
                    ids.sort(key=key)
                    remove += [r for r in ids[:-n] if r not in prot]
            mb = pol.get("max_bytes")
            if mb:
                left = sorted((r for r in idx["revisions"] if r not in remove and r not in prot), key=key)
                total = sum(e["bytes"] for r, e in idx["revisions"].items() if r not in remove)
                while left and total > mb:
                    r = left.pop(0)
                    remove.append(r)
                    total -= idx["revisions"][r]["bytes"]
            freed = sum(idx["revisions"][r]["bytes"] for r in remove)
            if dry_run:
                return {"removed": remove, "freed": freed}
            kinds = {r: idx["revisions"][r]["kind"] for r in remove}
            for r in remove:
                del idx["revisions"][r]
            for kind, nav in idx.get("nav", {}).items():
                stack = [x for x in nav["stack"] if x not in remove]
                act = idx["active"].get(kind)
                nav["stack"] = stack
                nav["pos"] = stack.index(act) if act in stack else len(stack) - 1
            self._write_index(idx)
            for r in remove:
                self.fs.rmtree(self._rev_dir(kinds[r], r))
                self._man.pop(r, None)
            if purge_quarantine:
                self.fs.rmtree(os.path.join(self.pm, "quarantine"))
            if remove or purge_quarantine:
                self._event("prune", removed=remove, freed=freed, policy=pol, force=force)
            return {"removed": remove, "freed": freed}

    def _auto_prune(self):
        pol = self._index().get("policy", DEFAULT_POLICY)
        if pol.get("keep_last") or pol.get("max_bytes"):
            try:
                self.prune()
            except StoreError:
                pass

    def export(self, rev_id, dest, legacy_layout=True):
        """Copy a revision (verified) to ``dest``: artefacts in the legacy layout (or the store layout), plus
        manifest.json and parameters.cfg.  ``dest`` must not exist or be empty."""
        rev = self._rev(rev_id)
        self._verify_revision(rev, deep="always")
        if os.path.isdir(dest) and os.listdir(dest):
            raise StoreError(f"export destination {dest} is not empty")
        for a in rev.artifacts:
            to = os.path.join(dest, *(a["legacy"] if legacy_layout else a["path"]).split("/"))
            os.makedirs(os.path.dirname(to), exist_ok=True)
            self.fs.copyfile(rev.path(a["path"]), to)
            os.chmod(lp(to), 0o644)
            if sha256_file(to)[0] != a["sha256"]:
                raise DamagedRevision(f"export of {a['path']} failed verification")
        with open(os.path.join(dest, "manifest.json"), "w", encoding="utf-8") as f:
            json.dump(rev.manifest, f, indent=1, ensure_ascii=False)
        if rev.params.get("cfg"):
            with open(os.path.join(dest, "parameters.cfg"), "w", encoding="utf-8") as f:
                f.write(rev.params["cfg"])
        self._event("export", rev=rev_id, dest=dest)
        return dest

    # ---------------------------------------------------------------------------------------- verify
    def verify(self, deep=True, scope="active"):
        """Consistency report {"ok", "problems": [...], "warnings": [...], "checked": n}.
        scope 'active' (default) or 'all'.  deep re-hashes every checked artefact and recomputes the mesh
        fingerprint of volume revisions."""
        problems, warnings = [], []
        idx = self._index()
        if os.path.isfile(self._journal_path):
            problems.append("an interrupted operation is pending (journal present): run recover()")
        ids = list(idx["active"].values()) if scope == "active" else list(idx["revisions"])
        n = 0
        for rid in ids:
            try:
                rev = self._rev(rid, idx)
            except StoreError as e:
                problems.append(str(e))
                continue
            n += 1
            try:
                self._verify_revision(rev, deep="always" if deep else False)
            except DamagedRevision as e:
                problems.append(str(e))
            if deep and rev.manifest.get("mesh_fingerprint"):
                pm = self._polymesh_dirs([a["path"] for a in rev.artifacts])
                try:
                    if pm and mesh_fingerprint(os.path.join(rev.files_dir, *pm[0].split("/"))) != rev.fingerprint:
                        problems.append(f"{rid}: mesh fingerprint differs from the manifest")
                except OSError as e:
                    problems.append(f"{rid}: {e}")
        for kind in idx["active"]:
            for lg, st in self.legacy_status(kind, deep)["files"].items():
                if st != "ok":
                    problems.append(f"{kind}: legacy file {lg}: {st}")
        for kind, rid in idx["active"].items():  # foreign files next to the polyMesh files
            man = self._manifest(kind, rid)
            for d in {os.path.dirname(a["legacy"]) for a in man["artifacts"] if a["legacy"].endswith("/points")}:
                full = os.path.join(self.workdir, *d.split("/"))
                own = {os.path.basename(a["legacy"]) for a in man["artifacts"] if os.path.dirname(a["legacy"]) == d}
                extra = sorted(f for f in os.listdir(full) if f not in own and not f.endswith(".pmnew")) if os.path.isdir(full) else []
                if extra:
                    warnings.append(f"{d}: files not belonging to revision {rid} (possibly stale): {', '.join(extra)}")
        sdir = os.path.join(self.pm, "staging")
        if os.path.isdir(sdir) and os.listdir(sdir):
            warnings.append(f"{len(os.listdir(sdir))} staging dir(s) present (running or dead jobs)")
        return {"ok": not problems, "problems": problems, "warnings": warnings, "checked": n}


# ------------------------------------------------------------------------------------------------- CLI
def _fmt_rev(r):
    s = r.summary
    cells = f" cells={s['cells']}" if "cells" in s else ""
    return (f"{'*' if r.is_active else ' '} {r.id:<14} {r.kind:<9} {r.status:<8} {r.created} "
            f"{(r.fingerprint or '')[:8]} {r.nbytes / 1e6:8.1f} MB{cells}  {r.label}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="python -m pmgui.revisions", description="MiHAD Mesher revision store tool")
    ap.add_argument("workdir")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    for c in ("show", "restore"):
        sub.add_parser(c).add_argument("rev")
    for c in ("undo", "redo"):
        sub.add_parser(c).add_argument("kind")
    v = sub.add_parser("verify")
    v.add_argument("--all", action="store_true")
    v.add_argument("--quick", action="store_true")
    r = sub.add_parser("recover")
    r.add_argument("--force", action="store_true")
    p = sub.add_parser("prune")
    p.add_argument("--keep", type=int)
    p.add_argument("--max-gb", type=float)
    p.add_argument("--force", action="store_true")
    p.add_argument("--dry-run", action="store_true")
    e = sub.add_parser("export")
    e.add_argument("rev")
    e.add_argument("dest")
    a = ap.parse_args(argv)
    st = RevisionStore(a.workdir)
    try:
        if a.cmd == "recover":
            if not os.path.isdir(st.pm):
                print("no store here")
                return 1
            print(json.dumps(st.recover(force=a.force), indent=1))
            return 0
        if not os.path.isfile(st._idx_path):
            print(f"no revision store in {a.workdir}")
            return 1
        if a.cmd == "list":
            for r_ in st.history():
                print(_fmt_rev(r_))
            for k in sorted(st._index()["active"]):
                print(st.undo_depth(k)["text"], f"[{k}]")
        elif a.cmd == "show":
            print(json.dumps(st.get(a.rev).manifest, indent=1, ensure_ascii=False))
        elif a.cmd == "restore":
            print("active:", st.restore(a.rev).tag)
        elif a.cmd == "undo":
            print("active:", st.undo(a.kind).tag)
        elif a.cmd == "redo":
            print("active:", st.redo(a.kind).tag)
        elif a.cmd == "verify":
            rep = st.verify(deep=not a.quick, scope="all" if a.all else "active")
            print(json.dumps(rep, indent=1))
            return 0 if rep["ok"] else 2
        elif a.cmd == "prune":
            pol = {"keep_last": a.keep, "max_bytes": int(a.max_gb * 1e9) if a.max_gb else None} \
                if (a.keep or a.max_gb) else None
            print(json.dumps(st.prune(pol, force=a.force, dry_run=a.dry_run), indent=1))
        elif a.cmd == "export":
            print("exported to", st.export(a.rev, a.dest))
    except StoreError as ex:
        print("error:", ex)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Working folder of a geometry import (no Qt: unit-testable).

A project's working folder holds the files of ONE geometry (geometry.step, cad.vtk, surface, meshes, records).
Before v30 a new geometry was imported into whatever folder was in the 'Çalışma klasörü' field, so a second model
opened in the same GUI session overwrote the first project's files.  choose_workdir decides the folder:

- empty field                             -> <geometry without extension>_polyMesher next to the geometry
- folder without a project in it          -> kept (the user's choice)
- folder holding a project of THIS geometry -> kept (re-import of the same model, also after editing the CAD)
- folder holding a project of ANOTHER geometry -> the new geometry's default folder (never overwrite a project)

The source of a folder is its marker file (written after every successful import).  Folders from older versions
have no marker: the geometry is then compared by content (geometry.step, or the SCDOC source checksum)."""

import hashlib
import json
import os

MARKER = "kaynak_geometri.txt"


def _norm(p):
    return os.path.normcase(os.path.normpath(os.path.abspath(p)))


def default_workdir(geometry):
    return os.path.splitext(os.path.abspath(geometry))[0] + "_polyMesher"


def _sha256(path, chunk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(chunk), b""):
            h.update(b)
    return h.hexdigest()


def write_marker(workdir, geometry):
    with open(os.path.join(workdir, MARKER), "w", encoding="utf-8") as f:
        f.write(os.path.abspath(geometry) + "\n")


def _holds_project(workdir):
    return os.path.isfile(os.path.join(workdir, "geometry.step")) or os.path.isfile(os.path.join(workdir, MARKER))


def same_source(workdir, geometry):
    """True when the project in workdir was made from this geometry (by marker path, else by content)."""
    marker = os.path.join(workdir, MARKER)
    if os.path.isfile(marker):
        try:
            with open(marker, encoding="utf-8") as f:
                return _norm(f.read().strip()) == _norm(geometry)
        except OSError:
            pass
    try:
        scdoc = os.path.join(workdir, "geometry_scdoc.json")
        if os.path.isfile(scdoc):
            with open(scdoc, encoding="utf-8") as f:
                return json.load(f).get("source_sha256") == _sha256(geometry)
        step = os.path.join(workdir, "geometry.step")
        if os.path.isfile(step):
            return os.path.getsize(step) == os.path.getsize(geometry) and _sha256(step) == _sha256(geometry)
    except (OSError, ValueError):
        return False
    return False


def choose_workdir(geometry, workdir):
    """(folder to use, Turkish note or "") for importing `geometry` with `workdir` in the field."""
    if not workdir:
        return default_workdir(geometry), ""
    if not os.path.isdir(workdir) or not _holds_project(workdir) or same_source(workdir, geometry):
        return workdir, ""
    new = default_workdir(geometry)
    k = 2
    while os.path.isdir(new) and _holds_project(new) and not same_source(new, geometry) and _norm(new) != _norm(workdir):
        new = default_workdir(geometry) + f"_{k}"
        k += 1
    if _norm(new) == _norm(workdir):  # cannot happen unless the names collide; never overwrite: numbered folder
        new = default_workdir(geometry) + f"_{k}"
    return new, (f"Çalışma klasörü '{os.path.basename(os.path.normpath(workdir))}' başka bir geometrinin projesini "
                 f"içeriyor; o projenin dosyalarını korumak için yeni geometri '{new}' klasörüne aktarılıyor.")

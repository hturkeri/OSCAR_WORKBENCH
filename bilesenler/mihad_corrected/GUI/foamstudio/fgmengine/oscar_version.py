"""Runtime version contract shared by the Windows worker and the GUI."""
from pathlib import Path
import json
import re

VERSION = "v2106"
API = "2106"


def require_v2106(root):
    """Reject unidentified roots and conflicting metadata, even in a folder named v2106."""
    root = Path(root)
    bashrc = root / "etc/bashrc"
    try:
        text = bashrc.read_text(encoding="utf-8-sig", errors="replace")
    except OSError as error:
        raise FileNotFoundError(f"OpenFOAM v2106 requires a readable {bashrc}") from error
    labels = re.findall(r"(?m)^[ \t]*(?:export[ \t]+)?WM_PROJECT_VERSION[ \t]*=[ \t]*([^#\r\n]*)", text)
    if not labels or any(label.strip().strip("'\"") not in (VERSION, API) for label in labels):
        raise FileNotFoundError(f"Expected OpenFOAM v2106 in {bashrc}, found {labels or 'unknown'}.")
    for name in ("runtime-manifest.json", "PROVENANCE.json", "BUILD_INFO.json"):
        meta = root / name
        if not meta.is_file():
            continue
        try:
            info = json.loads(meta.read_text(encoding="utf-8-sig"))
            if not isinstance(info, dict):
                raise ValueError("Expected an object")
        except (OSError, ValueError) as error:
            raise FileNotFoundError(f"Invalid version metadata in {meta}") from error
        for key in ("openfoam", "WM_PROJECT_VERSION", "openfoam_version", "foam_api"):
            label = info.get(key)
            if label is not None and not re.fullmatch(r"(?:(?:OpenCFD|OpenFOAM) +)?v?2106", str(label).strip()):
                raise FileNotFoundError(f"Expected OpenFOAM v2106, found {label!r} in {meta}.")
        if name == "BUILD_INFO.json":
            versions = re.findall(r"\bOpenFOAM[\s_-]+v?(\d{4})\b", json.dumps(info), re.I)
            if any(label != API for label in versions):
                raise FileNotFoundError(f"Conflicting OpenFOAM versions in {meta}.")
    return VERSION, API


def runtime_environment(base, root):
    """Retain general application settings but remove inherited OpenFOAM paths."""
    result = dict(base)
    old_paths = set()
    old_roots = set()
    for key, value in list(result.items()):
        if key.upper().startswith(("WM_", "FOAM_", "MSMPI_")) or key.upper() == "FGM_RUNTIME_ROOT":
            if key.upper() == "FOAM_SIGFPE":
                continue
            if value and key.upper() in ("WM_PROJECT_DIR", "FGM_RUNTIME_ROOT", "FOAM_ROOT"):
                old_roots.add(str(value).replace("\\", "/").rstrip("/").casefold())
            if value and (key.upper().endswith(("BIN","LIB","LIBS")) or key.upper() == "MSMPI_BIN"):
                old_paths.add(str(value).replace("\\", "/").rstrip("/").casefold())
            del result[key]
    import os
    for key in ("PATH", "LD_LIBRARY_PATH"):
        if key not in result:
            continue
        def keep(entry):
            path = entry.strip('"').replace("\\", "/").rstrip("/").casefold()
            return path not in old_paths and not any(
                old and (path == old or path.startswith(old + "/")) for old in old_roots
            ) and not re.search(
                r"(?:^|/)(?:openfoam|of)[-_]?v?\d{4}(?:[-_/]|$)", path)
        result[key] = os.pathsep.join(p for p in result[key].split(os.pathsep) if p and keep(p))
    result.update(WM_PROJECT="OpenFOAM", WM_PROJECT_VERSION=VERSION, FOAM_API=API,
                  WM_PROJECT_DIR=str(root))
    return result

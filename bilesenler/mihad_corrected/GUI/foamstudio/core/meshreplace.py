"""Move staged meshes and results as one recoverable case operation."""
from pathlib import Path
import math
import re
import shutil
import tempfile
import warnings

from .polymesh import mesh_parts


def result_paths(case: Path, include_zero: bool) -> list[Path]:
    """Collect and validate every target before altering any part of the case."""
    root = Path(case).resolve(strict=True)
    paths = []
    for path in root.iterdir():
        if path.is_dir():
            try:
                value = float(path.name)
                numeric = math.isfinite(value) and (include_zero or value > 0)
            except ValueError:
                numeric = False
            partition = re.fullmatch(r"processors?\d+(?:_.*)?", path.name) is not None
            if not (numeric or partition or path.name == "postProcessing"):
                continue
        elif path.name != "foamstudio_residuals.json" or not path.is_file():
            continue
        if path.is_symlink() or path.is_junction() or path.resolve(strict=True) != path:
            raise ValueError(f"Refusing to replace redirected result path: {path}")
        paths.append(path)
    return paths


def install_mesh(stage: Path, case: Path, *, reset_results: bool, after_install=None) -> Path:
    """Call only after checking the format and getting approval for any reset.

    Keep the rollback directory outside the auto-cleaned conversion stage.
    All operations up to the commit point are same-volume renames.
    """
    stage, case = Path(stage).resolve(strict=True), Path(case).resolve(strict=True)
    if stage.parent != case or not stage.name.startswith((".fluent-h5-", ".cyclic-", ".polymesh-")):
        raise ValueError("Invalid mesh staging directory.")
    dest = case / "constant/polyMesh"
    sources = mesh_parts(stage)
    old_parts = mesh_parts(case)
    if not any(p.is_dir() for p in sources) or dest.resolve() != dest or any(
            p.resolve() != p for p in (*sources, *old_parts)):
        raise ValueError("Missing or redirected mesh path.")
    targets = result_paths(case, include_zero=True) if reset_results else []
    dest.parent.mkdir(parents=True, exist_ok=True)
    targets += old_parts
    backup = Path(tempfile.mkdtemp(prefix=".oscar-rollback-", dir=case))
    moved, installed = [], []
    try:
        for current in targets:
            # Region folders exist under both constant/ and system/.
            saved = backup / (current.name if current.parent != case / "system"
                              else f"system-{current.name}")
            current.rename(saved)
            moved.append((current, saved))
        for source in sources:
            new = case / source.relative_to(stage)
            new.parent.mkdir(parents=True, exist_ok=True)
            source.rename(new)
            installed.append((source, new))
    except OSError as error:
        failures = []
        for source, new in reversed(installed):
            try:
                new.rename(source)
            except OSError as exc:
                failures.append(str(exc))
        for current, saved in reversed(moved):
            try:
                if current.exists():
                    raise FileExistsError(current)
                saved.rename(current)
            except OSError as exc:
                failures.append(str(exc))
        if failures:
            raise OSError(f"Mesh replacement failed. Recover the remaining files from {backup}. "
                          + " / ".join(failures)) from error
        backup.rmdir()
        raise
    # Initialization can write new dictionaries and fields. After that point
    # restoring only the old mesh would mix two incompatible case states.
    if after_install is not None:
        try:
            if after_install() is False:
                raise ValueError("Initialization did not complete.")
        except Exception as exc:
            raise OSError(f"New mesh installed but case setup failed: {exc}. "
                          f"Previous mesh and results retained in {backup}.") from exc
    # Committed. Failure to remove a backup must not undo the new mesh.
    try:
        shutil.rmtree(backup)
    except OSError as exc:
        warnings.warn(f"Mesh installed. Could not remove backup {backup}: {exc}", RuntimeWarning)
    return dest

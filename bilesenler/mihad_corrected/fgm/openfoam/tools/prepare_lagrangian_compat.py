"""Build-tree-only OpenCFD Lagrangian compatibility sources.

The system OpenFOAM installation is never edited. Keep the original library
name/ABI so native spray model libraries share the same cloudSolution code.
"""
from pathlib import Path
import os
import shutil
import filecmp
import tempfile
import hashlib
import sys


def intermediate_source():
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    from oscar_version import require_v2106
    root = Path(os.environ["WM_PROJECT_DIR"]).resolve()
    require_v2106(root)
    if os.environ.get("WM_PROJECT_VERSION") not in ("2106", "v2106") or os.environ.get("FOAM_API", "2106") != "2106":
        raise RuntimeError("OSCAR requires OpenFOAM v2106")
    return root / "src/lagrangian/intermediate"


def copy_changed(src, dst):
    if not Path(dst).is_file() or not filecmp.cmp(src, dst, shallow=False):
        shutil.copy2(src, dst)
    return dst


def tracking_options(target, compat):
    # The basic headers must resolve before the system copy of Cloud.H.
    options = target / "Make/options"
    needle = "-I$(LIB_SRC)/lagrangian/basic/lnInclude"
    text = options.read_text()
    if text.count(needle) != 1:
        raise RuntimeError("Unexpected OpenCFD v2106 include order")
    options.write_text(text.replace(needle, "-I" + str(compat) + "-tracking " + needle))


def prepare():
    root = Path(__file__).resolve().parents[1]
    source = intermediate_source()
    # OpenFOAM has thermoCloud.H AND ThermoCloud.H. Build on a case-sensitive
    # Linux filesystem, never on the Windows /mnt/c project mount.
    key = hashlib.sha256(str(('v2106-D20', root, source)).encode()).hexdigest()[:10]
    target = Path(tempfile.gettempdir()) / ('fgm-compat-' + key) / os.environ['WM_OPTIONS']
    shutil.copytree(source, target, dirs_exist_ok=True,
                    copy_function=copy_changed,
                    ignore=shutil.ignore_patterns('lnInclude', 'linux*', 'win*'))
    # Generate from the selected v2106 tree, without modifying the installation.
    from tracking14 import tracking_templates
    basic = source.parent / "basic/Cloud"
    tracking = target.parent / (target.name + "-tracking")
    tracking.mkdir(exist_ok=True)
    templates = target / "clouds/Templates/KinematicCloud"
    files = tracking_templates(
        (basic / "Cloud.H").read_text(), (basic / "Cloud.C").read_text(),
        (templates / "KinematicCloud.C").read_text()
    )
    for name, text in files.items():
        path = (templates if name == "KinematicCloud.C" else tracking) / name
        path.write_text(text)
    tracking_options(target, target)
    overlay = root / "src/fgmLagrangian"
    models = target / "submodels/Kinematic/InjectionModel"
    for name in ("InjectionModel", "ConeNozzleInjection", "ConeInjection"):
        copy_changed(overlay / (name + ".C"), models / name / (name + ".C"))
    path = target / 'clouds/Templates/KinematicCloud/cloudSolution/cloudSolution.C'
    text = path.read_text()
    old = 'if (mesh_.steady())'
    if text.count(old) != 1:
        raise RuntimeError('Unsupported OpenFOAM cloudSolution: expected steady guard')
    text = text.replace(old, '''// FGM opt-in: retain native transient particle state on a steady carrier.
        // The independent LTS rejection above remains in force.
        if (mesh_.steady()
         && !dict_.getOrDefault<bool>("allowSteadyCarrierTransient", false))''')
    path.write_text(text)
    make = target / 'Make/files'
    make.write_text(make.read_text().replace('$(FOAM_LIBBIN)', '$(FOAM_USER_LIBBIN)'))
    print(target)


def prepare_spray(target):
    source = intermediate_source()
    spray = target.parent / (target.name + "-spray")
    shutil.copytree(source.parent / "spray", spray, dirs_exist_ok=True,
                    copy_function=copy_changed,
                    ignore=shutil.ignore_patterns("lnInclude", "linux*", "win*"))
    options = spray / "Make/options"
    options.write_text(options.read_text().replace(
        "$(LIB_SRC)/lagrangian/intermediate/lnInclude", str(target / "lnInclude")
    ))
    tracking_options(spray, target)
    make = spray / "Make/files"
    make.write_text(make.read_text().replace("$(FOAM_LIBBIN)", "$(FOAM_USER_LIBBIN)"))
    print(spray)


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "--spray":
        prepare_spray(Path(sys.argv[2]))
    else:
        prepare()

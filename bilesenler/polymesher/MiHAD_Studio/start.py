"""Entry point for a separate MiHAD Studio process. No installation hooks."""
import os
import sys
from pathlib import Path

HOME = Path(__file__).resolve().parent
ROOT = next(p for p in HOME.parents if (p / "workbench/core/registry.py").is_file())
CFD = ROOT / "bilesenler/mihad_corrected"
VAR = HOME / "var"
VAR.mkdir(exist_ok=True)
sys.dont_write_bytecode = True
sys.path[:0] = [str(HOME), str(ROOT), str(CFD / "GUI"), str(ROOT / ".venv/Lib/site-packages")]
os.environ.update(PYTHONDONTWRITEBYTECODE="1", QT_API="pyside6", MTAGWB_NO_SYNC="1",
                  MTAGWB_SETTINGS=str(VAR / "workbench.json"), MPLCONFIGDIR=str(VAR / "mpl"),
                  PYVISTA_USERDATA_PATH=str(VAR / "pv"), FOAMSTUDIO_FOAM_ROOT=str(CFD / "openfoam"))


def command(*args):
    python = Path(sys.executable)
    windowed = python.with_name("pythonw.exe")
    return [str(windowed if windowed.exists() else python), "-B", str(HOME / "start.py"), "--studio", *map(str, args)]


def main(args):
    os.chdir(HOME)
    if "--studio" in args:
        from studio import launch
        return launch([str(HOME / "start.py")] + [s for s in args if s != "--studio"])
    from host import workbench
    return workbench(args)


if __name__ == "__main__":
    sys.modules["start"] = sys.modules[__name__]
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception:
        import traceback
        message = traceback.format_exc()
        (VAR / "startup.log").write_text(message, encoding="utf-8")
        if os.name == "nt" and os.getenv("QT_QPA_PLATFORM") != "offscreen":
            import ctypes
            ctypes.windll.user32.MessageBoxW(0, message[-1000:], "MiHAD Studio", 16)
        else:
            print(message, file=sys.stderr)
        sys.exit(1)

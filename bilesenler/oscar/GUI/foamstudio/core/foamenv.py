"""OpenFOAM installation detection and process environment.

Reproduces what ``openfoam-env.bat`` of the Windows build does, so that every
OpenFOAM executable started by the GUI sees the same variables and DLL search
path as one started from ``OpenFOAM-Prompt.bat``.

Supported layouts
-----------------
* Windows MinGW package:  <root>/platforms/<WM_OPTIONS>/bin/*.exe + *.dll
* Flat Windows package:   <root>/bin/libOpenFOAM.dll
* Native Linux install:   <root>/platforms/<WM_OPTIONS>/{bin,lib}
* Wine (testing Windows binaries on Linux): set FOAMSTUDIO_WINE=1
"""
from __future__ import annotations

import glob
import os
import re
import shutil
import sys
from dataclasses import dataclass, field
from pathlib import Path

IS_WINDOWS = sys.platform.startswith("win")


def _use_wine() -> bool:
    return (not IS_WINDOWS) and os.environ.get("FOAMSTUDIO_WINE", "") not in ("", "0")


def to_native_path(path: str | os.PathLike) -> str:
    """Convert a host path to the form the OpenFOAM executables expect."""
    p = str(path)
    if _use_wine() and p.startswith("/"):
        return "Z:" + p.replace("/", "\\")
    return p


@dataclass
class FoamInstallation:
    root: Path
    bin_dir: Path
    lib_dirs: list[Path] = field(default_factory=list)
    wm_options: str = "win64MingwDPInt32Opt"
    version: str = "v2412"
    api: str = "2412"
    windows_binaries: bool = True
    mpi: str = "dummy"

    # ------------------------------------------------------------------ #
    @staticmethod
    def detect(root: str | os.PathLike) -> "FoamInstallation":
        """Inspect *root* and return an installation description.

        Raises ``FileNotFoundError`` with a user friendly message if the
        folder does not look like an OpenFOAM installation.
        """
        rootp = Path(root).expanduser().resolve()
        if not rootp.is_dir():
            raise FileNotFoundError(f"Folder not found: {rootp}")

        # Allow the user to pick the parent folder that contains the package
        candidates = [rootp] + [p for p in rootp.iterdir() if p.is_dir()]
        for cand in candidates:
            inst = FoamInstallation._detect_one(cand)
            if inst is not None:
                return inst
        raise FileNotFoundError(
            "No OpenFOAM installation found in\n"
            f"  {rootp}\n\n"
            "Expected platforms/<WM_OPTIONS>/bin/libOpenFOAM.dll (Windows) "
            "or platforms/<WM_OPTIONS>/lib/libOpenFOAM.so (Linux) and an etc/ folder."
        )

    @staticmethod
    def _detect_one(rootp: Path) -> "FoamInstallation | None":
        if not (rootp / "etc").is_dir():
            return None
        version, api = FoamInstallation._read_version(rootp)
        # Windows (platform layout)
        for bdir in sorted(glob.glob(str(rootp / "platforms" / "*" / "bin"))):
            b = Path(bdir)
            if (b / "libOpenFOAM.dll").exists():
                return FoamInstallation(rootp, b, [b], b.parent.name, version, api, True,
                                        FoamInstallation._detect_mpi(b))
        # Windows (flat layout)
        if (rootp / "bin" / "libOpenFOAM.dll").exists():
            b = rootp / "bin"
            return FoamInstallation(rootp, b, [b], "win64MingwDPInt32Opt", version, api, True,
                                    FoamInstallation._detect_mpi(b))
        # Linux native
        for ldir in sorted(glob.glob(str(rootp / "platforms" / "*" / "lib"))):
            lp = Path(ldir)
            if (lp / "libOpenFOAM.so").exists():
                b = lp.parent / "bin"
                libs = [lp] + [Path(d) for d in glob.glob(str(lp / "*")) if Path(d).is_dir()]
                return FoamInstallation(rootp, b, libs, lp.parent.name, version, api, False, "auto")
        return None

    @staticmethod
    def _read_version(rootp: Path) -> tuple[str, str]:
        bashrc = rootp / "etc" / "bashrc"
        if bashrc.is_file():
            match = re.search(r"^export WM_PROJECT_VERSION=(v?\d{4})\s*$",
                              bashrc.read_text(encoding="utf-8", errors="replace"), re.M)
            if match:
                api = match.group(1).lstrip("v")
                return "v" + api, api
        version, api = "v2412", "2412"
        bi = rootp / "BUILD_INFO.json"
        try:
            if bi.exists():
                txt = bi.read_text(encoding="utf-8", errors="replace")
                m = re.search(r"OpenFOAM\s+(v\d{4})", txt)
                if m:
                    version = m.group(1)
                    api = version[1:]
            else:
                m = re.search(r"(v\d{4})", rootp.name)
                if m:
                    version, api = m.group(1), m.group(1)[1:]
        except OSError:
            pass
        return version, api

    @staticmethod
    def _detect_mpi(bin_dir: Path) -> str:
        # OpenFOAM-v2412-FGM-Windows-x64-MPI: real MS-MPI Pstream + mpi/bin/mpiexec.exe.
        # The plain package uses the serial dummy Pstream library.
        root = bin_dir.parent.parent.parent if bin_dir.parent.parent.name == "platforms" \
            else bin_dir.parent
        if (bin_dir / "msmpi.dll").exists() and (root / "mpi" / "bin" / "mpiexec.exe").exists():
            return "msmpi"
        return "dummy"

    @property
    def mpi_bin(self) -> Path:
        return self.root / "mpi" / "bin"

    FGM_APPS = ("reactingFGMFoam", "simpleSprayFGMFOAM", "sprayFGMFoam",
                "chtMultiRegionSimpleSprayFGMFoam", "chtMultiRegionReactingFGMFoam")

    def fgm_solvers(self) -> list[str]:
        """FGM solvers present in this installation (OpenFOAM-v2412-FGM package)."""
        return [a for a in self.FGM_APPS if self.has_app(a)]

    @property
    def fgm_available(self) -> bool:
        lib = self.bin_dir / ("libFGMTable.dll" if self.windows_binaries else "")
        if not self.windows_binaries:
            lib = next((d / "libFGMTable.so" for d in self.lib_dirs
                        if (d / "libFGMTable.so").exists()), self.bin_dir / "libFGMTable.so")
        return bool(self.fgm_solvers()) and lib.exists()

    # ------------------------------------------------------------------ #
    @property
    def parallel_available(self) -> bool:
        return self.mpi not in ("dummy",)

    def exe(self, name: str) -> Path:
        """Return the full path of an OpenFOAM application."""
        if self.windows_binaries:
            p = self.bin_dir / (name if name.lower().endswith(".exe") else name + ".exe")
        else:
            p = self.bin_dir / name
        return p

    def has_app(self, name: str) -> bool:
        return self.exe(name).exists()

    def has_lib(self, name: str) -> bool:
        """lib<name>.dll / lib<name>.so kurulumda var mı (ör. "oscarLive")."""
        if self.windows_binaries:
            return (self.bin_dir / f"lib{name}.dll").exists()
        return any((d / f"lib{name}.so").exists() for d in [*self.lib_dirs, self.bin_dir])

    def list_apps(self) -> list[str]:
        if not self.bin_dir.is_dir():
            return []
        if self.windows_binaries:
            return sorted(p.stem for p in self.bin_dir.glob("*.exe"))
        return sorted(p.name for p in self.bin_dir.iterdir() if os.access(p, os.X_OK))

    def environment(self, base: dict | None = None) -> dict[str, str]:
        """Environment dict equivalent to ``openfoam-env.bat``."""
        env = dict(os.environ if base is None else base)
        n = to_native_path
        root = n(self.root)
        env.update({
            "WM_PROJECT_DIR": root,
            "WM_PROJECT": "OpenFOAM",
            "WM_PROJECT_VERSION": self.version,
            "FOAM_API": self.api,
            "WM_OPTIONS": self.wm_options,
            "FOAM_FILEHANDLER": "uncollated",
            "FOAM_ETC": n(self.root / "etc"),
            "FOAM_TUTORIALS": n(self.root / "tutorials"),
            "FOAM_RUN": n(self.root / "runs"),
            "FOAM_APPBIN": n(self.bin_dir),
            "FOAM_LIBBIN": n(self.lib_dirs[0] if self.lib_dirs else self.bin_dir),
            # Avoid the banner asking for terminal colours etc.
            "FOAM_SIGFPE": env.get("FOAM_SIGFPE", "true"),
        })
        if self.windows_binaries:
            msmpi = self.mpi == "msmpi"
            env.update({
                "WM_ARCH": "win64", "WM_COMPILER": "Mingw",
                "WM_PRECISION_OPTION": "DP", "WM_LABEL_SIZE": "32",
                "WM_LABEL_OPTION": "Int32", "WM_COMPILE_OPTION": "Opt",
                "WM_MPLIB": "MSMPI" if msmpi else "dummy",
                "FOAM_MPI": "msmpi" if msmpi else "dummy",
                "FOAM_USER_LIBBIN": n(self.bin_dir), "FOAM_USER_APPBIN": n(self.bin_dir),
                "FOAM_MPI_LIBBIN": n(self.bin_dir), "FGM_RUNTIME_ROOT": root,
            })
            if msmpi:
                env["MSMPI_BIN"] = n(self.mpi_bin)
            extra = [str(self.bin_dir)] + ([str(self.mpi_bin)] if msmpi else [])
            if IS_WINDOWS:
                env["PATH"] = os.pathsep.join(extra + [env.get("PATH", "")])
            elif _use_wine():
                env["WINEPATH"] = ";".join(n(x) for x in extra)
                env.setdefault("WINEDEBUG", "-all")
        else:
            env["PATH"] = str(self.bin_dir) + os.pathsep + env.get("PATH", "")
            env["LD_LIBRARY_PATH"] = os.pathsep.join(
                [str(p) for p in self.lib_dirs] + [env.get("LD_LIBRARY_PATH", "")])
        return env

    def command(self, app: str, args: list[str]) -> tuple[str, list[str]]:
        """Return (program, arguments) for starting *app* with *args*."""
        exe = self.exe(app)
        if _use_wine() and self.windows_binaries:
            wine = os.environ.get("FOAMSTUDIO_WINE_BIN") or shutil.which("wine") or "wine"
            return wine, [str(exe)] + list(args)
        return str(exe), list(args)

    def describe(self) -> str:
        kind = "Windows x64 (MinGW)" if self.windows_binaries else "Linux"
        par = "serial (dummy Pstream)" if not self.parallel_available else "MS-MPI Pstream"
        fgm = self.fgm_solvers()
        txt = (f"MiHAD CFD runtime {self.version}  |  {kind}  |  {self.wm_options}  |  {par}\n"
               f"Applications: {len(self.list_apps())}   Folder: {self.root}")
        if fgm:
            txt += "\nFGM solvers: " + ", ".join(fgm)
        return txt


def find_paraview() -> str | None:
    """Locate a ParaView executable for 'Export > ParaView'."""
    exe = shutil.which("paraview")
    if exe:
        return exe
    if IS_WINDOWS:
        pats = [r"C:\Program Files\ParaView*\bin\paraview.exe",
                r"C:\Program Files (x86)\ParaView*\bin\paraview.exe"]
        hits = []
        for pat in pats:
            hits += glob.glob(pat)
        if hits:
            return sorted(hits)[-1]
    return None

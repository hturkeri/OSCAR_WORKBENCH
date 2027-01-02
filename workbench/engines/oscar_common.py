"""OSCAR / FoamStudio bileşeni için ortak yardımcılar (Qt'siz).

FoamStudio'nun `foamstudio.core` paketi (model, casewriter, polymesh, foamenv, logparse, fluentmsh) Qt gerektirmez;
`<solver_dir>/GUI` sys.path'e eklenerek içe aktarılır. (`foamstudio.config` ve `core.runner` PySide6 ister: kullanılmaz.)
"""
from __future__ import annotations

import importlib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

from .base import EngineError, tool_setting

_LOADED: dict = {}


def solver_dir(settings) -> Path:
    return Path(tool_setting(settings, "solver_dir"))


def gui_dir(settings) -> Path:
    return solver_dir(settings) / "GUI"


def solver_python(settings) -> str:
    p = tool_setting(settings, "solver_python")
    if p:
        return p
    d = solver_dir(settings)
    for cand in (d / "GUI" / ".venv" / "Scripts" / "python.exe", d / ".venv" / "Scripts" / "python.exe",
                 d / "GUI" / ".venv" / "bin" / "python", d / ".venv" / "bin" / "python"):
        if cand.is_file():
            return str(cand)
    return "python" if os.name == "nt" else sys.executable


def _local_candidates(settings) -> list[Path]:
    """Açıkça verilen Çözücü Python'u ve <solver_dir> (gömülü: bilesenler/oscar) içindeki OSCAR ortamları."""
    c: list[Path] = []
    p = tool_setting(settings, "solver_python")
    if p and p not in ("python", "pythonw"):
        c.append(Path(p))
    c += _env_candidates(solver_dir(settings))
    return c


def _env_candidates(root: Path) -> list[Path]:
    c = []
    for sub in (("build", "oscar-setup-env"), ("GUI", ".venv"), (".venv",)):   # Setup'ın taşınabilir Python'u, .venv
        c.append(root.joinpath(*sub, "Scripts", "pythonw.exe"))
        c.append(root.joinpath(*sub, "bin", "python"))
    return c


def _external_candidates() -> list[Path]:
    """Workbench dışındaki OSCAR kurulumları (OSCAR_v2106, kullanıcı başına OSCAR Setup)."""
    c = _env_candidates(Path.home() / "Downloads" / "OSCAR_v2106" / "OSCARCFD")
    la = os.environ.get("LOCALAPPDATA")
    if la:
        base = Path(la) / "Programs"
        for pat in ("*OSCAR*/pythonw.exe", "*OSCAR*/*/pythonw.exe", "*OSCAR*/*/*/pythonw.exe"):
            c += sorted(base.glob(pat))
    return c


def foamstudio_python_candidates(settings) -> list[Path]:
    """FoamStudio'yu çalıştırabilecek Python adayları (Workbench ortamı hariç; öncelik sırasıyla)."""
    return _local_candidates(settings) + _external_candidates()


def workbench_env_has_foamstudio() -> bool:
    import importlib.util
    try:
        return all(importlib.util.find_spec(m) is not None for m in ("PySide6", "vtk", "pyvista"))
    except (ImportError, ValueError):
        return False


def foamstudio_command(settings, case_dir: str | os.PathLike) -> list[str]:
    """FoamStudio'yu verilen vaka ile açan komut; uygun Python yoksa anlaşılır EngineError.

    Öncelik: Çözücü Python ayarı > <solver_dir> içindeki OSCAR ortamı > Workbench'in kendi ortamı (PySide6+vtk+pyvista)
    > OSCAR_v2106 / OSCAR Setup kurulumları > dondurulmuş FoamStudio.exe."""
    from .base import gui_python_exe
    gui = gui_dir(settings)
    script = gui / "run_foamstudio.py"
    tail = [str(case_dir), "--no-launcher"]
    if script.is_file():
        for c in _local_candidates(settings):
            if c.is_file():
                return [gui_python_exe(c), str(script), *tail]
        if workbench_env_has_foamstudio():
            return [gui_python_exe(sys.executable), str(script), *tail]     # Workbench'in kendi ortamı
        for c in _external_candidates():
            if c.is_file():
                return [gui_python_exe(c), str(script), *tail]
    frozen = gui / "dist" / "FoamStudio" / "FoamStudio.exe"
    if frozen.is_file():
        return [str(frozen), *tail]
    if not script.is_file():
        raise EngineError(f"MiHAD CFD bulunamadı: {script} (Seçenekler > MiHAD CFD çözücü klasörü).")
    raise EngineError("MiHAD CFD için Python ortamı bulunamadı. install_windows.bat'ı yeniden çalıştırıp MiHAD CFD "
                      "bağımlılıklarını kurun (E) ya da Seçenekler > Çözücü Python'a MiHAD CFD'nin python(w).exe yolunu yazın.")


# Workbench -> MiHAD CFD: çözüm hücresinin işlemci sayısı (Çalıştırma Konumu). MiHAD CFD bunu vakaya uygular,
# kendi tercihini (solver_processes) kullanmaz ve çekirdek sayısını yeniden sormaz.
CORES_ENV = "MIHAD_CFD_CORES"
# Workbench Kurulum vakası: çözüm hücresi kendi kopyasını ayrıştırır; MiHAD CFD burada ağ değişince decomposePar yapmaz.
SETUP_ENV = "MIHAD_CFD_WB_KURULUM"


def foamstudio_env(settings, inst=None, cores: int | None = None) -> dict:
    env = dict(os.environ)
    env.setdefault("QT_API", "pyside6")
    env.pop(CORES_ENV, None)
    env.pop(SETUP_ENV, None)
    if cores:
        env[CORES_ENV] = str(max(1, int(cores)))
    if inst is not None:
        env["FOAMSTUDIO_FOAM_ROOT"] = str(inst.root)
    else:
        for r in foam_root_candidates(settings):
            if (r / "bin").is_dir():
                env["FOAMSTUDIO_FOAM_ROOT"] = str(r)
                break
    return env


def load_foamstudio(settings) -> SimpleNamespace:
    """foamstudio.core modüllerini yükler (EngineError: bulunamazsa)."""
    gui = gui_dir(settings)
    key = str(gui)
    if key in _LOADED:
        return _LOADED[key]
    if not (gui / "foamstudio" / "core" / "model.py").is_file():
        raise EngineError(f"MiHAD CFD bulunamadı: {gui} (Seçenekler > MiHAD CFD çözücü klasörü).")
    if gui.parent.name.lower() == "mihad_corrected":
        # Isolate the corrected package from the standard FoamStudio import cache.
        from importlib.util import spec_from_file_location, module_from_spec
        pkg = "_mihad_corrected_foamstudio"
        spec = spec_from_file_location(pkg, gui / "foamstudio" / "__init__.py")
        module = module_from_spec(spec)
        sys.modules[pkg] = module
        spec.loader.exec_module(module)
        names = ("model", "casewriter", "polymesh", "foamenv", "logparse", "fluentmsh", "cht",
                 "retention")
        _LOADED[key] = SimpleNamespace(**{name: importlib.import_module(f"{pkg}.core.{name}") for name in names})
        return _LOADED[key]
    if key not in sys.path:
        sys.path.insert(0, key)
    for name in [n for n in sys.modules if n == "foamstudio" or n.startswith("foamstudio.")]:
        f = getattr(sys.modules[name], "__file__", None) or ""
        if f and not f.startswith(key):
            del sys.modules[name]           # başka bir kopyadan kalan modül
    try:
        ns = SimpleNamespace(
            model=importlib.import_module("foamstudio.core.model"),
            casewriter=importlib.import_module("foamstudio.core.casewriter"),
            polymesh=importlib.import_module("foamstudio.core.polymesh"),
            foamenv=importlib.import_module("foamstudio.core.foamenv"),
            logparse=importlib.import_module("foamstudio.core.logparse"),
            fluentmsh=importlib.import_module("foamstudio.core.fluentmsh"))
    except ImportError as exc:
        raise EngineError(f"MiHAD CFD çekirdeği içe aktarılamadı: {exc}") from exc
    _LOADED[key] = ns
    return ns


def foam_root_candidates(settings) -> list[Path]:
    if solver_dir(settings).name.lower() == "mihad_corrected":
        return [solver_dir(settings) / "openfoam"]
    c: list[Path] = []
    for v in (tool_setting(settings, "foam_root"), os.environ.get("MTAGWB_FOAM_ROOT", ""),
              os.environ.get("FOAMSTUDIO_FOAM_ROOT", "")):
        if v:
            c.append(Path(v))
    d = solver_dir(settings)
    c += [d / "openfoam", d / "runtime" / "windows", d.parent / "openfoam"]
    return c


class LinuxFoamInstallation:
    """Linux OpenFOAM (apt `openfoam`, ESI .com) kurulumu: `etc/bashrc` bir kez `bash -c 'source bashrc; env -0'` ile
    alınır, araçlar doğrudan (bash'siz) çalıştırılır. FoamInstallation ile aynı yüzey (Windows yolu dokunulmaz)."""

    windows_binaries = False
    mpi = "system"

    def __init__(self, root: Path | None, bashrc: Path | None = None):
        self.root = Path(root) if root else Path("/usr")
        self.bashrc = bashrc
        self._env: dict | None = None
        env = self._capture()
        ver = env.get("WM_PROJECT_VERSION", "") or "v2106"
        self.version = ver if ver.startswith("v") else "v" + ver
        self.api = env.get("FOAM_API") or self.version.lstrip("v")
        d = env.get("FOAM_APPBIN")
        self.bin_dir = Path(d) if d and Path(d).is_dir() else Path(shutil.which("simpleFoam") or "/usr/bin/x").parent

    def _capture(self) -> dict:
        if self._env is None:
            base = dict(os.environ)
            if self.bashrc is not None:
                try:
                    out = subprocess.run(["bash", "-c", f"source '{self.bashrc}' >/dev/null 2>&1; env -0"], env=base,
                                         stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=60).stdout
                    for item in out.decode("utf-8", "replace").split("\0"):
                        k, sep, v = item.partition("=")
                        if sep and k:
                            base[k] = v
                except (OSError, subprocess.SubprocessError):
                    pass
            base.setdefault("FOAM_FILEHANDLER", "uncollated")
            self._env = base
        return self._env

    def environment(self, base: dict | None = None) -> dict[str, str]:
        env = dict(self._capture())
        env.pop("PWD", None)          # kaynak kabuğun PWD'si alt sürecin cwd'siyle uyuşmaz (OpenFOAM uyarısı)
        env.pop("OLDPWD", None)
        if base:
            env.update(base)
        return env

    @property
    def mpi_bin(self) -> Path:
        m = shutil.which("mpirun", path=self._capture().get("PATH"))
        return Path(m).parent if m else self.bin_dir

    @property
    def parallel_available(self) -> bool:
        return shutil.which("mpirun", path=self._capture().get("PATH")) is not None

    def exe(self, name: str) -> Path:
        found = shutil.which(name, path=self._capture().get("PATH"))
        return Path(found) if found else self.bin_dir / name

    def has_app(self, name: str) -> bool:
        return shutil.which(name, path=self._capture().get("PATH")) is not None

    def command(self, app: str, args: list[str]) -> tuple[str, list[str]]:
        return str(self.exe(app)), list(args)

    def mpi_command(self, n: int, app: str, args: list) -> list[str]:
        mpirun = shutil.which("mpirun", path=self._capture().get("PATH")) or "mpirun"
        pre = ["--allow-run-as-root"] if hasattr(os, "geteuid") and os.geteuid() == 0 else []
        return [mpirun, *pre, "--oversubscribe", "-np", str(n), str(self.exe(app)), *[str(a) for a in args]]

    def list_apps(self) -> list[str]:
        return sorted(p.name for p in self.bin_dir.iterdir() if os.access(p, os.X_OK)) if self.bin_dir.is_dir() else []

    @property
    def solver_flags(self) -> list[str]:
        """Debian/Ubuntu v1912 paketinde (apt `openfoam`) herhangi bir fonksiyon objesi 'sha1' IOstream hatasıyla çöker;
        orada çözücüler `-noFunctionObjects` ile koşar (postProcessing yerine foam_fallback devreye girer).
        MTAGWB_FOAM_NOFUNCS=0/1 ile zorlanabilir."""
        v = os.environ.get("MTAGWB_FOAM_NOFUNCS", "")
        if v in ("0", "1"):
            return ["-noFunctionObjects"] if v == "1" else []
        return ["-noFunctionObjects"] if (self.version == "v1912" and str(self.root) == "/usr/share/openfoam") else []

    def graph_decomposition_available(self) -> bool:
        """Debian/Ubuntu `openfoam` yalnız kukla (dummy) scotchDecomp kitaplığı taşır; gerçeği yoksa scotch/metis kullanılamaz."""
        env = self._capture()
        dirs = [d for d in env.get("LD_LIBRARY_PATH", "").split(os.pathsep) if d] + [env.get("FOAM_LIBBIN", ""), "/usr/lib"]
        for d in dirs:
            lib = Path(d) / "libscotchDecomp.so"
            if lib.is_file():
                dummy = Path(d) / "dummy" / lib.name
                return not (dummy.is_file() and dummy.stat().st_size == lib.stat().st_size)
        return True

    def decomposition_method(self, method: str | None) -> str:
        """İstenen ayrıştırma yöntemi (scotch/metis) bu kurulumda yoksa 'hierarchical'."""
        m = (method or "scotch").strip() or "scotch"
        if m in ("scotch", "metis") and not self.graph_decomposition_available():
            return "hierarchical"
        return m

    def describe(self) -> str:
        return f"OpenFOAM {self.version} (Linux, {self.root})"


def _is_windows_runtime(root: Path) -> bool:
    return any((root / n).exists() for n in ("OpenFOAM-v2106.cmd", "runtime-manifest.json"))


def _linux_installation(settings):
    """Linux: foam_root / MTAGWB_FOAM_ROOT içinde etc/bashrc varsa ya da simpleFoam PATH'teyse; yoksa None."""
    if os.name == "nt":
        return None
    for root in foam_root_candidates(settings):
        for r in (root,):
            if _is_windows_runtime(r):        # gömülü Windows (MinGW) çalışma zamanı Linux'ta çalışmaz
                continue
            if (r / "etc" / "bashrc").is_file():
                return LinuxFoamInstallation(r, r / "etc" / "bashrc")
    if shutil.which("simpleFoam"):
        wm = os.environ.get("WM_PROJECT_DIR", "")
        if wm and (Path(wm) / "etc" / "bashrc").is_file():
            return LinuxFoamInstallation(Path(wm), Path(wm) / "etc" / "bashrc")
        for r in (Path("/usr/share/openfoam"),):
            if (r / "etc" / "bashrc").is_file():
                return LinuxFoamInstallation(r, r / "etc" / "bashrc")
        return LinuxFoamInstallation(None)
    return None


def find_installation(settings, fs: SimpleNamespace | None = None):
    """OpenFOAM çalışma zamanı (FoamInstallation / Linux'ta LinuxFoamInstallation) ya da None."""
    fs = fs or load_foamstudio(settings)
    for root in foam_root_candidates(settings):
        if os.name != "nt" and _is_windows_runtime(root):
            continue                       # gömülü Windows (MinGW) çalışma zamanı Linux'ta çalışmaz
        try:
            return fs.foamenv.FoamInstallation.detect(root)
        except (FileNotFoundError, OSError):
            continue
    return _linux_installation(settings)


def require_installation(settings, fs=None):
    inst = find_installation(settings, fs)
    if inst is None:
        roots = ", ".join(str(p) for p in foam_root_candidates(settings))
        raise EngineError(f"OpenFOAM çalışma zamanı bulunamadı (aranan: {roots}).")
    return inst


def app_cmd(inst, app: str, args: list) -> list:
    """FoamInstallation.command(): (program, argümanlar) -> tek liste (Wine ortamını da kapsar)."""
    program, pargs = inst.command(app, [str(a) for a in args])
    return [program, *pargs]


def native(path) -> str:
    # load_foamstudio sonrası: MiHAD CFD ya da (yalnız o yüklüyse) MiHAD Corrected kopyasının dönüştürücüsü; ikisi aynıdır
    for name in ("foamstudio.core.foamenv", "_mihad_corrected_foamstudio.core.foamenv"):
        mod = sys.modules.get(name)
        if mod is not None:
            return mod.to_native_path(path)
    from foamstudio.core.foamenv import to_native_path   # noqa: PLC0415
    return to_native_path(path)


def sanitize_key(label: str) -> str:
    return "".join(ch if ch.isalnum() else "_" for ch in label).strip("_")

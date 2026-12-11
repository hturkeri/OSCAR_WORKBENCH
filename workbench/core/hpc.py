"""Çalıştırma konumu (STAR-CCM+ "Run on" benzeri) ve HPC (SSH) bağlantı profili. Qt'siz.

Hücre ayarı (polyMesher ağ ve OSCAR çözüm hücreleri):
  run_mode  "serial"   bu bilgisayarda seri (1 işlemci)
            "parallel" bu bilgisayarda N işlemciyle paralel (polyMesher: OpenMP iş parçacığı; OSCAR: decomposePar+MPI)
            "hpc"      HPC kümesinde SSH ile (vaka yüklenir, doğrudan ya da Slurm/PBS ile çalıştırılır, sonuç indirilir)
  nprocs    işlemci sayısı (polyMesher paralelde 0 = tüm çekirdekler)

Küme bağlantı profili WorkbenchSettings.extra["hpc"] içinde (settings.json) durur; PAROLA ORADA TUTULMAZ:
işletim sisteminin anahtar zincirinde (Windows Kimlik Bilgisi Yöneticisi, `keyring` paketi) ya da yalnız bu oturumun
belleğinde saklanır. Proje dosyasına hiçbir bağlantı bilgisi yazılmaz.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, fields
from typing import Any

RUN_MODES = ("serial", "parallel", "hpc")
RUN_MODE_TEXT = {"serial": "Bu bilgisayarda seri", "parallel": "Bu bilgisayarda paralel", "hpc": "HPC kümesinde (SSH)"}
SCHEDULERS = ("auto", "none", "slurm", "pbs")
SCHEDULER_TEXT = {"auto": "Otomatik algıla", "none": "Yok (doğrudan mpirun)", "slurm": "Slurm (sbatch)",
                  "pbs": "PBS / Torque (qsub)"}
KEYRING_SERVICE = "MTAGWorkbench-HPC"
SETTINGS_KEY = "hpc"


@dataclass
class HpcProfile:
    host: str = ""                    # IP ya da ad
    port: int = 22
    user: str = ""
    auth: str = "password"            # "password" | "key"
    key_path: str = ""                # SSH özel anahtarı (auth="key"); boşsa ~/.ssh/id_* ve ssh-agent denenir
    remote_root: str = "~/mtag_workbench"   # kümede çalışma kökü; her hücre için alt dizin açılır
    scheduler: str = "auto"           # SCHEDULERS
    queue: str = ""                   # Slurm partition / PBS kuyruğu
    account: str = ""                 # Slurm -A / PBS -A (proje hesabı)
    walltime: str = "24:00:00"
    nodes: int = 1
    extra_directives: str = ""        # ek #SBATCH / #PBS satırları (her satır olduğu gibi eklenir)
    env_setup: str = ""               # iş betiğinin başında çalışacak satırlar (ör. module load / source .../etc/bashrc)
    mpirun: str = "mpirun"            # kümedeki MPI başlatıcı (ör. "mpirun", "srun", "mpiexec")
    polymesher: str = "polyMesher"    # kümedeki polyMesher (Linux derlemesi) yolu
    mesher_mpi: bool = False          # polyMesher PM_MPI derlemesi: N MPI süreci (yoksa N OpenMP iş parçacığı)
    foam_version: str = "v2106"       # kümedeki OpenFOAM sürümü (vaka yazımı)
    keep_remote: bool = True          # sonuç indirildikten sonra kümedeki dosyalar kalsın
    poll_seconds: float = 2.0         # günlük izleme aralığı
    connect_timeout: float = 20.0

    @classmethod
    def from_dict(cls, d: dict | None) -> "HpcProfile":
        names = {f.name: f for f in fields(cls)}
        out = cls()
        for k, v in (d or {}).items():
            if k not in names or k == "password":
                continue
            default = getattr(out, k)
            try:
                if isinstance(default, bool):
                    v = v if isinstance(v, bool) else str(v).strip().lower() in ("1", "true", "evet", "yes", "on")
                elif isinstance(default, int):
                    v = int(v)
                elif isinstance(default, float):
                    v = float(v)
                else:
                    v = "" if v is None else str(v)
            except (TypeError, ValueError):
                continue
            setattr(out, k, v)
        return out

    def to_dict(self) -> dict:
        return asdict(self)

    def validate(self) -> list[str]:
        msgs = []
        if not self.host.strip():
            msgs.append("HPC adresi (IP / ad) boş.")
        if not self.user.strip():
            msgs.append("HPC kullanıcı adı boş.")
        if self.auth not in ("password", "key"):
            msgs.append(f"Bilinmeyen kimlik doğrulama: {self.auth}")
        if self.scheduler not in SCHEDULERS:
            msgs.append(f"Bilinmeyen iş zamanlayıcı: {self.scheduler}")
        if not (1 <= int(self.port) <= 65535):
            msgs.append(f"Geçersiz SSH portu: {self.port}")
        return msgs

    def label(self) -> str:
        return f"{self.user}@{self.host}" + (f":{self.port}" if int(self.port) != 22 else "")


# --------------------------------------------------------------------------------------------- profil (settings)
def _extra(settings) -> dict:
    if settings is None:
        return {}
    if isinstance(settings, dict):
        ex = settings.setdefault("extra", {})
        return ex if isinstance(ex, dict) else {}
    ex = getattr(settings, "extra", None)
    if not isinstance(ex, dict):
        try:
            settings.extra = ex = {}
        except AttributeError:
            return {}
    return ex


def load_profile(settings) -> HpcProfile:
    return HpcProfile.from_dict(_extra(settings).get(SETTINGS_KEY))


def save_profile(settings, profile: HpcProfile) -> None:
    d = profile.to_dict()
    d.pop("password", None)
    _extra(settings)[SETTINGS_KEY] = d


# --------------------------------------------------------------------------------------------- parola
_SESSION: dict[tuple[str, str], str] = {}


def _key(host: str, user: str) -> tuple[str, str]:
    return (str(host).strip().lower(), str(user).strip())


def _keyring():
    try:
        import keyring  # type: ignore
        from keyring.errors import NoKeyringError  # noqa: F401  (paket tam mı?)
    except Exception:  # noqa: BLE001
        return None
    try:
        kr = keyring.get_keyring()
        if "fail" in type(kr).__module__.lower() or "null" in type(kr).__name__.lower():
            return None             # arka uç yok (ör. başsız Linux)
    except Exception:  # noqa: BLE001
        return None
    return keyring


def keyring_available() -> bool:
    return _keyring() is not None


def get_password(host: str, user: str) -> str | None:
    k = _key(host, user)
    if k in _SESSION:
        return _SESSION[k]
    kr = _keyring()
    if kr is not None:
        try:
            pw = kr.get_password(KEYRING_SERVICE, f"{k[1]}@{k[0]}")
        except Exception:  # noqa: BLE001
            pw = None
        if pw:
            _SESSION[k] = pw
            return pw
    return None


def set_password(host: str, user: str, password: str | None, remember: bool) -> str:
    """Parolayı oturum belleğine koyar; remember=True ise anahtar zincirine de yazar (yoksa oradan siler).
    Dönüş: nerede saklandığı ("keyring" | "session" | "none")."""
    k = _key(host, user)
    kr = _keyring()
    if not password:
        _SESSION.pop(k, None)
        if kr is not None:
            try:
                kr.delete_password(KEYRING_SERVICE, f"{k[1]}@{k[0]}")
            except Exception:  # noqa: BLE001
                pass
        return "none"
    _SESSION[k] = password
    if kr is not None:
        try:
            if remember:
                kr.set_password(KEYRING_SERVICE, f"{k[1]}@{k[0]}", password)
                return "keyring"
            kr.delete_password(KEYRING_SERVICE, f"{k[1]}@{k[0]}")
        except Exception:  # noqa: BLE001
            pass
    return "session"


def forget_session_passwords() -> None:
    _SESSION.clear()


# --------------------------------------------------------------------------------------------- hücre ayarı
def run_location(cell_settings: dict | None, params: dict | None = None, default_mode: str = "serial",
                 default_n: int = 1) -> tuple[str, int]:
    """Hücrenin çalıştırma konumu (mode, nprocs). Eski projeler (run_mode yok): nprocs>1 ise "parallel"."""
    st = cell_settings or {}
    n_raw: Any = (params or {}).get("nprocs", st.get("nprocs", default_n))
    try:
        n = int(round(float(n_raw)))
    except (TypeError, ValueError):
        n = default_n
    n = max(0, n)
    mode = str(st.get("run_mode") or "").strip().lower()
    if mode not in RUN_MODES:
        mode = default_mode if default_mode != "serial" or n <= 1 else "parallel"
    if mode == "serial":
        n = 1
    return mode, n


def describe(mode: str, n: int, profile: HpcProfile | None = None) -> str:
    if mode == "serial":
        return "Bu bilgisayarda seri"
    if mode == "parallel":
        return f"Bu bilgisayarda paralel ({'tüm çekirdekler' if n == 0 else f'{n} işlemci'})"
    where = profile.label() if profile and profile.host else "HPC"
    return f"HPC: {where}, {max(1, n)} işlemci"

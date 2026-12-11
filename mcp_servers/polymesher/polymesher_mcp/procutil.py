"""Süreç yardımcıları: ayrık başlatma, kimlik denetimli süreç ağacı öldürme, PID canlılığı, öncelik.

Windows (PLAN_MCP.md §2 "Detached runner", "Windows process-tree kill"):
* koşucu `CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB` ile başlatılır (DETACHED_PROCESS
  değil: venv başlatıcısının çocuğu görünür bir konsol açmasın); istemcinin iş
  nesnesi (job object) kopmaya izin vermezse kopma bayrağı olmadan yeniden denenir (breakaway_ok=False);
* çocuk `CREATE_NO_WINDOW` + `BELOW_NORMAL_PRIORITY_CLASS`;
* ağaç öldürme `%SystemRoot%\\System32\\taskkill.exe /PID n /T /F`; önce imaj adı denetlenir (PID yeniden kullanımı):
  psutil varsa o, yoksa ctypes QueryFullProcessImageNameW, o da olmazsa `tasklist.exe /FI "PID eq n" /FO CSV /NH`.
POSIX: `start_new_session=True`; öldürme os.killpg SIGTERM, 3 s sonra SIGKILL (base._kill_tree deseni).

Hiçbir süreç MCP stdio borularını devralmaz: stdin=DEVNULL, çıktı dosyaya ya da DEVNULL'a, close_fds=True.
"""
from __future__ import annotations

import csv
import io
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

IS_WINDOWS = sys.platform == "win32"

# Windows süreç oluşturma bayrakları (subprocess'te olmayan sürümler için sabit değerler)
DETACHED_PROCESS = getattr(subprocess, "DETACHED_PROCESS", 0x00000008)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
CREATE_BREAKAWAY_FROM_JOB = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)
BELOW_NORMAL_PRIORITY_CLASS = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0x00004000)

KILL_GRACE_SEC = 3.0
POSIX_NICE = 5

# Bu süreçte başlatılan (ve henüz biçilmemiş) çocuklar: POSIX'te zombi kalmasınlar diye pid_alive içinde poll edilir.
_SPAWNED: dict[int, subprocess.Popen] = {}


# --------------------------------------------------------------------------------------------- yollar
def system32_exe(name: str) -> str:
    """taskkill.exe / tasklist.exe tam yolu (%SystemRoot%\\System32); PATH'e güvenilmez."""
    root = os.environ.get("SystemRoot") or os.environ.get("SYSTEMROOT") or r"C:\Windows"
    return os.path.join(root, "System32", name)


def _norm_image(name: str) -> str:
    n = os.path.basename(name.strip().strip('"')).lower()
    return n[:-4] if n.endswith(".exe") else n


def image_matches(actual: str | None, expected: tuple[str, ...]) -> bool:
    """İmaj adı karşılaştırması: büyük/küçük harf ve '.exe' yok sayılır; python* adları birbirine eşittir
    (python.exe, pythonw.exe, python3.13). POSIX'te comm 15 karakterle kesildiği için önek eşleşmesi de kabul."""
    if actual is None:
        return False
    a = _norm_image(actual)
    for e in expected:
        x = _norm_image(e)
        if not x:
            continue
        if a == x:
            return True
        if a.startswith("python") and x.startswith("python"):
            return True
        if len(a) == 15 and x.startswith(a):
            return True
    return False


# --------------------------------------------------------------------------------------------- öncelik
def _posix_nice() -> None:  # pragma: no cover - çocukta çalışır
    try:
        os.nice(POSIX_NICE)
    except OSError:
        pass


def priority_flags(level: str) -> dict:
    """Popen kwargs. Windows: creationflags (BELOW_NORMAL_PRIORITY_CLASS); POSIX: preexec_fn ile nice 5.

    POSIX'teki preexec_fn yalnız tek iş parçacıklı koşucuda kullanılmalıdır (sunucuda değil)."""
    if level != "below_normal":
        return {}
    if IS_WINDOWS:
        return {"creationflags": BELOW_NORMAL_PRIORITY_CLASS}
    return {"preexec_fn": _posix_nice}


def child_popen_kwargs(level: str) -> dict:
    """Koşucunun polyMesher / worker çocuğu için Popen kwargs: pencere yok, öncelik, ayrı süreç grubu."""
    kw = priority_flags(level)
    if IS_WINDOWS:
        kw["creationflags"] = kw.get("creationflags", 0) | CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
    else:
        kw["start_new_session"] = True  # killpg ile yalnız çocuğun ağacı öldürülebilsin
    return kw


# --------------------------------------------------------------------------------------------- başlatma
def spawn_detached(cmd: list[str], cwd: Path, env: dict, *, stdout_path: Path | None = None) -> tuple[int, bool]:
    """Ayrık süreç başlat -> (pid, breakaway_ok).

    breakaway_ok: Windows'ta CREATE_BREAKAWAY_FROM_JOB kabul edildiyse True (istemci kapanınca süreç yaşar);
    POSIX'te her zaman True (yeni oturum). Çıktı `stdout_path`'e (yoksa DEVNULL) gider."""
    cmd = [str(c) for c in cmd]
    fh = open(stdout_path, "ab") if stdout_path else None  # noqa: SIM115
    try:
        common = dict(cwd=str(cwd), env=dict(env), stdin=subprocess.DEVNULL,
                      stdout=fh if fh else subprocess.DEVNULL, stderr=subprocess.STDOUT if fh else subprocess.DEVNULL,
                      close_fds=True, shell=False)
        if IS_WINDOWS:
            base = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
            try:
                proc = subprocess.Popen(cmd, creationflags=base | CREATE_BREAKAWAY_FROM_JOB, **common)
                ok = True
            except OSError:
                # istemcinin iş nesnesi kopmaya izin vermiyor: koşucu istemciyle birlikte kapanabilir
                proc = subprocess.Popen(cmd, creationflags=base, **common)
                ok = False
        else:
            proc = subprocess.Popen(cmd, start_new_session=True, **common)
            ok = True
    finally:
        if fh:
            fh.close()
    _SPAWNED[proc.pid] = proc
    return proc.pid, ok


def register(proc: subprocess.Popen) -> None:
    """Başka yoldan başlatılan bir Popen'i pid_alive/reap izlemesine ekle."""
    _SPAWNED[proc.pid] = proc


def reap() -> None:
    """Bu süreçte başlatılmış ve bitmiş çocukları biç (POSIX zombi önleme)."""
    for pid, p in list(_SPAWNED.items()):
        if p.poll() is not None:
            _SPAWNED.pop(pid, None)


# --------------------------------------------------------------------------------------------- sorgu
def _win_pid_alive(pid: int) -> bool:  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not h:
        # erişim reddi (5) süreç var demektir
        return ctypes.get_last_error() == 5
    try:
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return True
        return code.value == STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def pid_alive(pid: int | None) -> bool:
    if not pid or pid <= 0:
        return False
    p = _SPAWNED.get(pid)
    if p is not None:
        if p.poll() is not None:
            _SPAWNED.pop(pid, None)
            return False
        return True
    if IS_WINDOWS:  # pragma: no cover
        try:
            return _win_pid_alive(pid)
        except Exception:  # noqa: BLE001
            return image_name(pid) is not None
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    # başkasının zombisi (biçilmemiş) ölü sayılır
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            stat = fh.read()
        state = stat[stat.rfind(b")") + 2:stat.rfind(b")") + 3]
        if state in (b"Z", b"X"):
            return False
    except OSError:
        pass
    return True


def _win_image_ctypes(pid: int) -> str | None:  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                               ctypes.POINTER(wintypes.DWORD)]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(0x1000, False, pid)
    if not h:
        return None
    try:
        buf = ctypes.create_unicode_buffer(32768)
        size = wintypes.DWORD(len(buf))
        if not k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
            return None
        return os.path.basename(buf.value)
    finally:
        k32.CloseHandle(h)


def _win_image_tasklist(pid: int) -> str | None:  # pragma: no cover - Windows
    try:
        r = subprocess.run([system32_exe("tasklist.exe"), "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=15, shell=False,
                           creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    from .textdecode import decode_line
    for line in r.stdout.splitlines():
        row = next(csv.reader(io.StringIO(decode_line(line))), [])
        if len(row) >= 2 and row[1].strip() == str(pid):
            return row[0]
    return None


def image_name(pid: int | None) -> str | None:
    """Sürecin imaj adı (ör. 'polyMesher.exe', 'python.exe', POSIX'te 'polyMesher'); süreç yoksa None."""
    if not pid or pid <= 0:
        return None
    try:
        import psutil  # type: ignore[import-not-found]
        try:
            return psutil.Process(pid).name()
        except Exception:  # noqa: BLE001
            return None
    except ImportError:
        pass
    if IS_WINDOWS:  # pragma: no cover
        try:
            n = _win_image_ctypes(pid)
            if n:
                return n
        except Exception:  # noqa: BLE001
            pass
        return _win_image_tasklist(pid)
    try:
        return os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        pass
    try:
        with open(f"/proc/{pid}/comm", "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip() or None
    except OSError:
        pass
    try:  # macOS vb.
        r = subprocess.run(["ps", "-p", str(pid), "-o", "comm="], stdin=subprocess.DEVNULL, capture_output=True,
                           timeout=10, shell=False)
        out = r.stdout.decode("utf-8", "replace").strip()
        return os.path.basename(out) if out else None
    except (OSError, subprocess.SubprocessError):
        return None


# --------------------------------------------------------------------------------------------- süreç kimliği
CTIME_TOLERANCE_SEC = 1.0
_EPOCH_DIFF_SEC = 11644473600  # 1601-01-01 -> 1970-01-01


def filetime_to_epoch(filetime: int) -> float:
    """Windows FILETIME (1601'den beri 100 ns) -> Unix epoch saniyesi."""
    return filetime / 1e7 - _EPOCH_DIFF_SEC


def _win_process_ctime(pid: int) -> float | None:  # pragma: no cover - Windows
    """GetProcessTimes ile oluşturulma zamanı (epoch sn); süreç yoksa / açılamazsa None."""
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("dwLowDateTime", wintypes.DWORD), ("dwHighDateTime", wintypes.DWORD)]

    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetProcessTimes.restype = wintypes.BOOL
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE, ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME),
                                    ctypes.POINTER(FILETIME), ctypes.POINTER(FILETIME)]
    k32.CloseHandle.restype = wintypes.BOOL
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    if not h:
        return None
    try:
        created, exited, kernel, user = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        if not k32.GetProcessTimes(h, ctypes.byref(created), ctypes.byref(exited), ctypes.byref(kernel),
                                   ctypes.byref(user)):
            return None
        return filetime_to_epoch((int(created.dwHighDateTime) << 32) | int(created.dwLowDateTime))
    finally:
        k32.CloseHandle(h)


def parse_proc_stat_starttime(stat: bytes) -> int | None:
    """/proc/<pid>/stat içeriğinden starttime (22. alan, saat tikleri). comm parantez içinde boşluk içerebilir."""
    try:
        rest = stat[stat.rfind(b")") + 2:].split()
        return int(rest[19])  # rest[0] = 3. alan (state) -> 22. alan = rest[19]
    except (IndexError, ValueError):
        return None


def _posix_boot_time() -> float | None:
    try:
        with open("/proc/stat", "rb") as fh:
            for line in fh:
                if line.startswith(b"btime"):
                    return float(line.split()[1])
    except (OSError, ValueError, IndexError):
        pass
    return None


def _posix_process_ctime(pid: int) -> float | None:
    try:
        with open(f"/proc/{int(pid)}/stat", "rb") as fh:
            ticks = parse_proc_stat_starttime(fh.read())
        boot = _posix_boot_time()
        if ticks is not None and boot is not None:
            return boot + ticks / float(os.sysconf("SC_CLK_TCK"))
    except (OSError, ValueError, AttributeError):
        pass
    try:
        import psutil  # type: ignore[import-not-found]
        return float(psutil.Process(int(pid)).create_time())
    except Exception:  # noqa: BLE001 - psutil yok / süreç yok
        return None


def process_ctime(pid: int | None) -> float | None:
    """Sürecin oluşturulma zamanı (epoch sn) ya da bulunamazsa None. PID yeniden kullanımını ayırt etmek için
    (pid, ctime) çifti kimlik sayılır."""
    if not pid or pid <= 0:
        return None
    try:
        if IS_WINDOWS:  # pragma: no cover
            return _win_process_ctime(int(pid))
        return _posix_process_ctime(int(pid))
    except Exception:  # noqa: BLE001
        return None


def ctime_matches(stored: float | None, current: float | None, tol: float = CTIME_TOLERANCE_SEC) -> bool:
    return stored is not None and current is not None and abs(float(stored) - float(current)) <= tol


def identity_alive(pid: int | None, ctime: float | None = None, images: tuple[str, ...] = (),
                   not_after: float | None = None) -> bool:
    """`pid` hâlâ beklenen süreç mi? Kimlik sırası: saklı `ctime` (varsa tek ölçüt) > `not_after` (süreç bu zamandan
    sonra başladıysa PID yeniden kullanılmıştır) > imaj adı."""
    if not pid_alive(pid):
        return False
    cur = process_ctime(pid)
    if ctime is not None and cur is not None:
        return ctime_matches(ctime, cur)
    if not_after is not None and cur is not None and cur > float(not_after) + 2.0:
        return False
    if images:
        name = image_name(pid)
        if name is not None and not image_matches(name, images):
            return False
    return True


# --------------------------------------------------------------------------------------------- öldürme
def _wait_dead(pid: int, timeout: float) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if not pid_alive(pid):
            return True
        time.sleep(0.1)
    return not pid_alive(pid)


def kill_tree(pid: int, expect_images: tuple[str, ...], ctime: float | None = None,
              not_after: float | None = None) -> bool:
    """Süreci ve altını öldür. Kendi sürecimize ve ebeveynimize asla dokunulmaz (False). `ctime` verilirse süreç
    oluşturulma zamanı 1 sn içinde uyuşmalıdır (PID yeniden kullanımı); `not_after` bu zamandan sonra başlamış süreç
    reddedilir. `expect_images` boş değilse imaj adı da denetlenir. Uyuşmazlıkta hiçbir şey yapılmaz ve False döner.
    Süreç zaten yoksa True."""
    if not pid or pid <= 0:
        return False
    if pid in (os.getpid(), os.getppid()):
        return False
    if not pid_alive(pid):
        return True
    if ctime is not None or not_after is not None:
        cur = process_ctime(pid)
        if ctime is not None:
            if cur is None or not ctime_matches(ctime, cur):
                return not pid_alive(pid)
        elif cur is not None and cur > float(not_after) + 2.0:  # type: ignore[arg-type]
            return False
    if expect_images:
        name = image_name(pid)
        if name is None:
            return not pid_alive(pid)
        if not image_matches(name, expect_images):
            return False
    if IS_WINDOWS:  # pragma: no cover
        try:
            subprocess.run([system32_exe("taskkill.exe"), "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=30, shell=False, creationflags=CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
        if not _wait_dead(pid, KILL_GRACE_SEC):
            try:
                os.kill(pid, signal.SIGTERM)  # Windows'ta TerminateProcess
            except OSError:
                pass
        return _wait_dead(pid, 5.0)
    try:
        pgid = os.getpgid(pid)
    except OSError:
        pgid = None
    use_group = pgid is not None and pgid == pid and pgid != os.getpgid(0)
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            if use_group:
                os.killpg(pgid, sig)
            else:
                os.kill(pid, sig)
        except (OSError, ProcessLookupError):
            pass
        if _wait_dead(pid, KILL_GRACE_SEC):
            if use_group:  # grubun geri kalanı (torunlar)
                try:
                    os.killpg(pgid, signal.SIGKILL)
                except OSError:
                    pass
            return True
    return not pid_alive(pid)

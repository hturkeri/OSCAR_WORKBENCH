"""detjob — arayüzden bağımsız (ayrık) işler: başlatma, izleme, durdurma (docs/CANLI_IZLEME_PLAN.md §2).

Tek dosya, yalnız standart kütüphane, Qt'siz, Python >= 3.9. Kanonik kopya `workbench/core/detjob.py`;
`bilesenler/polymesher/pmgui/detjob.py` ve `bilesenler/oscar/GUI/foamstudio/core/detjob.py` birebir kopyadır
(`scripts/sync_detjob.py`). Betik olarak da çalışır: `python -I detjob.py --run <job_dir>` (chain koşucusu).

Disk düzeni: `<anchor>/.detjob/{active.json, lock, <job_id>/{job.json, launch.json, runner.json, log.txt,
runner.err, cancel.request, exit.json, result.json, ctx.json, collected.json}}`.
"""
from __future__ import annotations

import contextlib
import csv
import io
import json
import locale
import os
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterator, Optional

SCHEMA, DIRNAME = "detjob/1", ".detjob"
ACTIVE = ("starting", "running", "stopping")
FINISHED = ("done", "error", "cancelled", "lost")

IS_WINDOWS = sys.platform == "win32"
HEARTBEAT_SEC = 2.0
STALL_SEC = 30.0
STARTUP_GRACE_SEC = 20.0
CTIME_TOLERANCE_SEC = 1.0
KILL_GRACE_SEC = 3.0
LOCK_TIMEOUT_SEC = 30.0
POLL_SEC = 0.25
JSON_READ_TRIES = 6
GUI_APPS = ("polymesher_gui", "foamstudio")

# Windows süreç oluşturma bayrakları (subprocess'te olmayan sürümler için sabit değerler)
CREATE_NEW_PROCESS_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0x00000200)
CREATE_BREAKAWAY_FROM_JOB = getattr(subprocess, "CREATE_BREAKAWAY_FROM_JOB", 0x01000000)
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)

# Bu süreçte başlatılan (biçilmemiş) Popen'lar: POSIX'te zombi kalmasınlar diye pid_alive içinde poll edilir.
_SPAWNED: dict = {}


# ============================================================================================ yardımcılar
def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def write_json_atomic(path, data: dict) -> None:
    """Geçici dosya + os.replace; Windows'ta hedef o an açıksa (PermissionError) geri çekilmeli yeniden dene."""
    path = Path(path)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{secrets.token_hex(3)}.tmp")
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1, default=str)
        fh.flush()
        with contextlib.suppress(OSError):
            os.fsync(fh.fileno())
    for i in range(12):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            time.sleep(0.05 * (i + 1))
    try:
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


def read_json(path) -> Optional[dict]:
    """JSON sözlüğü oku; yoksa / sözlük değilse / 6 denemede okunamazsa None."""
    for i in range(JSON_READ_TRIES):
        try:
            with open(path, "r", encoding="utf-8") as fh:
                d = json.load(fh)
            return d if isinstance(d, dict) else None
        except FileNotFoundError:
            return None
        except (OSError, ValueError):
            time.sleep(0.03 * (i + 1))
    return None


def _fallback_encoding() -> str:
    enc = locale.getpreferredencoding(False) or "cp1254"
    if enc.lower().replace("-", "").replace("_", "") in ("utf8", "ascii", "ansix3.41968", "usascii"):
        enc = "cp1254"  # UTF-8 yereli ama girdi UTF-8 değil: Türkçe Windows aracı varsay
    return enc


def decode_line(raw: bytes) -> str:
    """Tek satırı çöz: UTF-8 → yerel ANSI (cp1254) → UTF-8 'replace'; sondaki \\r\\n atılır."""
    try:
        return raw.decode("utf-8").rstrip("\r\n")
    except UnicodeDecodeError:
        pass
    try:
        return raw.decode(_fallback_encoding()).rstrip("\r\n")
    except (UnicodeDecodeError, LookupError):
        return raw.decode("utf-8", errors="replace").rstrip("\r\n")


def new_job_id() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)


def _is_job_id(name: str) -> bool:
    return len(name) == 20 and name[8] == "-" and name[15] == "-" and name[:8].isdigit() and name[9:15].isdigit()


@contextlib.contextmanager
def file_lock(path, timeout: float = LOCK_TIMEOUT_SEC) -> Iterator[None]:
    """Süreçler arası özel kilit: Windows msvcrt.locking, POSIX fcntl.flock."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fh = open(path, "a+b")  # noqa: SIM115
    t0 = time.monotonic()
    try:
        if IS_WINDOWS:  # pragma: no cover - Windows
            import msvcrt
            while True:
                try:
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() - t0 > timeout:
                        raise RuntimeError(f"İş kilidi alınamadı: {path}") from None
                    time.sleep(0.1)
            try:
                yield
            finally:
                with contextlib.suppress(OSError):
                    fh.seek(0)
                    msvcrt.locking(fh.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            while True:
                try:
                    fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() - t0 > timeout:
                        raise RuntimeError(f"İş kilidi alınamadı: {path}") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                with contextlib.suppress(OSError):
                    fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    finally:
        fh.close()


# ============================================================================================ süreçler
def system32_exe(name: str) -> str:
    root = os.environ.get("SystemRoot") or os.environ.get("SYSTEMROOT") or r"C:\Windows"
    return os.path.join(root, "System32", name)


def _norm_image(name: str) -> str:
    n = os.path.basename(str(name).strip().strip('"')).lower()
    return n[:-4] if n.endswith(".exe") else n


def image_matches(actual: Optional[str], expected) -> bool:
    """İmaj adı karşılaştırması: büyük/küçük harf ve '.exe' yok sayılır; python* adları birbirine eşittir;
    POSIX'te comm 15 karakterle kesildiği için önek eşleşmesi de kabul."""
    if actual is None:
        return False
    a = _norm_image(actual)
    for e in expected:
        x = _norm_image(e)
        if not x:
            continue
        if a == x or (a.startswith("python") and x.startswith("python")) or (len(a) == 15 and x.startswith(a)):
            return True
    return False


def _win_open(pid: int):  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    h = k32.OpenProcess(0x1000, False, int(pid))  # PROCESS_QUERY_LIMITED_INFORMATION
    return k32, h


def _win_pid_alive(pid: int) -> bool:  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes
    k32, h = _win_open(pid)
    if not h:
        return ctypes.get_last_error() == 5  # erişim reddi: süreç var
    try:
        k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        code = wintypes.DWORD()
        if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
            return True
        return code.value == 259  # STILL_ACTIVE
    finally:
        k32.CloseHandle(h)


def pid_alive(pid) -> bool:
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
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
    try:  # başkasının zombisi ölü sayılır
        with open(f"/proc/{pid}/stat", "rb") as fh:
            stat = fh.read()
        if stat[stat.rfind(b")") + 2:stat.rfind(b")") + 3] in (b"Z", b"X"):
            return False
    except OSError:
        pass
    return True


def _win_image(pid: int) -> Optional[str]:  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes
    k32, h = _win_open(pid)
    if h:
        try:
            k32.QueryFullProcessImageNameW.argtypes = [wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR,
                                                       ctypes.POINTER(wintypes.DWORD)]
            buf = ctypes.create_unicode_buffer(32768)
            size = wintypes.DWORD(len(buf))
            if k32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return os.path.basename(buf.value)
        finally:
            k32.CloseHandle(h)
    try:
        r = subprocess.run([system32_exe("tasklist.exe"), "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                           stdin=subprocess.DEVNULL, capture_output=True, timeout=15, shell=False,
                           creationflags=CREATE_NO_WINDOW)
    except (OSError, subprocess.SubprocessError):
        return None
    for line in r.stdout.splitlines():
        row = next(csv.reader(io.StringIO(decode_line(line))), [])
        if len(row) >= 2 and row[1].strip() == str(pid):
            return row[0]
    return None


def image_name(pid) -> Optional[str]:
    """Sürecin imaj adı ('polyMesher.exe', 'python3' …); süreç yoksa None."""
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return None
    if pid <= 0:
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
            return _win_image(pid)
        except Exception:  # noqa: BLE001
            return None
    try:
        return os.path.basename(os.readlink(f"/proc/{pid}/exe"))
    except OSError:
        pass
    try:
        with open(f"/proc/{pid}/comm", "r", encoding="utf-8", errors="replace") as fh:
            return fh.read().strip() or None
    except OSError:
        return None


def _win_process_ctime(pid: int) -> Optional[float]:  # pragma: no cover - Windows
    import ctypes
    from ctypes import wintypes

    class FILETIME(ctypes.Structure):
        _fields_ = [("lo", wintypes.DWORD), ("hi", wintypes.DWORD)]

    k32, h = _win_open(pid)
    if not h:
        return None
    try:
        k32.GetProcessTimes.restype = wintypes.BOOL
        k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(FILETIME)] * 4
        c, e, k, u = FILETIME(), FILETIME(), FILETIME(), FILETIME()
        if not k32.GetProcessTimes(h, ctypes.byref(c), ctypes.byref(e), ctypes.byref(k), ctypes.byref(u)):
            return None
        return ((int(c.hi) << 32) | int(c.lo)) / 1e7 - 11644473600
    finally:
        k32.CloseHandle(h)


def _posix_process_ctime(pid: int) -> Optional[float]:
    try:
        with open(f"/proc/{int(pid)}/stat", "rb") as fh:
            stat = fh.read()
        ticks = int(stat[stat.rfind(b")") + 2:].split()[19])
        boot = None
        with open("/proc/stat", "rb") as fh:
            for line in fh:
                if line.startswith(b"btime"):
                    boot = float(line.split()[1])
                    break
        if boot is not None:
            return boot + ticks / float(os.sysconf("SC_CLK_TCK"))
    except (OSError, ValueError, IndexError, AttributeError):
        pass
    try:
        import psutil  # type: ignore[import-not-found]
        return float(psutil.Process(int(pid)).create_time())
    except Exception:  # noqa: BLE001
        return None


def process_ctime(pid) -> Optional[float]:
    """Sürecin oluşturulma zamanı (epoch sn); (pid, ctime) çifti süreç kimliğidir (PID yeniden kullanımı)."""
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return None
    if pid <= 0:
        return None
    try:
        return _win_process_ctime(pid) if IS_WINDOWS else _posix_process_ctime(pid)
    except Exception:  # noqa: BLE001
        return None


def identity_alive(pid, ctime=None, images=(), not_after=None) -> bool:
    """`pid` hâlâ beklenen süreç mi? Saklı ctime varsa tek ölçüt (1 sn tolerans); yoksa not_after / imaj adı."""
    if not pid_alive(pid):
        return False
    cur = process_ctime(pid)
    if ctime is not None and cur is not None:
        return abs(float(ctime) - float(cur)) <= CTIME_TOLERANCE_SEC
    if not_after is not None and cur is not None and cur > float(not_after) + 2.0:
        return False
    if images:
        name = image_name(pid)
        if name is not None and not image_matches(name, images):
            return False
    return True


def _wait_dead(pid: int, timeout: float) -> bool:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        if not pid_alive(pid):
            return True
        time.sleep(0.05)
    return not pid_alive(pid)


def kill_tree(pid, images=(), ctime=None) -> bool:
    """Süreci ve altını öldür. Kimlik (ctime / imaj) uyuşmazsa hiçbir şey yapılmaz (False). Kendi sürecimize ve
    ebeveynimize dokunulmaz. Süreç zaten yoksa True."""
    try:
        pid = int(pid or 0)
    except (TypeError, ValueError):
        return False
    if pid <= 0 or pid in (os.getpid(), os.getppid()):
        return False
    if not pid_alive(pid):
        return True
    if ctime is not None:
        cur = process_ctime(pid)
        if cur is None or abs(float(cur) - float(ctime)) > CTIME_TOLERANCE_SEC:
            return not pid_alive(pid)
    if images:
        name = image_name(pid)
        if name is None:
            return not pid_alive(pid)
        if not image_matches(name, images):
            return False
    if IS_WINDOWS:  # pragma: no cover
        try:
            subprocess.run([system32_exe("taskkill.exe"), "/PID", str(pid), "/T", "/F"], stdin=subprocess.DEVNULL,
                           capture_output=True, timeout=30, shell=False, creationflags=CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            pass
        if not _wait_dead(pid, KILL_GRACE_SEC):
            with contextlib.suppress(OSError):
                os.kill(pid, signal.SIGTERM)  # Windows'ta TerminateProcess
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
        except OSError:
            pass
        if _wait_dead(pid, KILL_GRACE_SEC):
            if use_group:  # grubun geri kalanı (torunlar)
                with contextlib.suppress(OSError):
                    os.killpg(pgid, signal.SIGKILL)
            return True
    return not pid_alive(pid)


def _win_children() -> dict:  # pragma: no cover - Windows
    """{ebeveyn pid: [çocuk pid]} (Toolhelp32 anlık görüntüsü)."""
    import ctypes
    from ctypes import wintypes

    class PE(ctypes.Structure):
        _fields_ = [("dwSize", wintypes.DWORD), ("cntUsage", wintypes.DWORD), ("th32ProcessID", wintypes.DWORD),
                    ("th32DefaultHeapID", ctypes.c_size_t), ("th32ModuleID", wintypes.DWORD),
                    ("cntThreads", wintypes.DWORD), ("th32ParentProcessID", wintypes.DWORD),
                    ("pcPriClassBase", ctypes.c_long), ("dwFlags", wintypes.DWORD), ("szExeFile", ctypes.c_wchar * 260)]
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    k32.CreateToolhelp32Snapshot.restype = wintypes.HANDLE
    snap = k32.CreateToolhelp32Snapshot(0x2, 0)
    out: dict = {}
    if not snap or snap == wintypes.HANDLE(-1).value:
        return out
    try:
        e = PE()
        e.dwSize = ctypes.sizeof(PE)
        ok = k32.Process32FirstW(snap, ctypes.byref(e))
        while ok:
            out.setdefault(int(e.th32ParentProcessID), []).append(int(e.th32ProcessID))
            ok = k32.Process32NextW(snap, ctypes.byref(e))
    finally:
        k32.CloseHandle(snap)
    return out


def full_speed_tree(root_pid: int, done: set) -> int:
    """Windows 11 güç kısıtlamasını (EcoQoS) süreç ağacında kapatır: pencere arka plandayken / simge
    durumundayken Windows arka plan süreçlerini verimlilik (E) çekirdeklerine ve düşük frekansa iter; ölçülen
    etki: aynı FGM sprey koşusunda adım 5,5 s -> 1,9 s. `done` daha önce ayarlanan pid'leri tutar; en iyi çaba."""
    if not IS_WINDOWS or not root_pid:
        return 0
    try:  # pragma: no cover - Windows
        import ctypes
        from ctypes import wintypes

        class PPT(ctypes.Structure):
            _fields_ = [("Version", wintypes.ULONG), ("ControlMask", wintypes.ULONG), ("StateMask", wintypes.ULONG)]
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        kids = _win_children()
        todo, n = [int(root_pid)], 0
        seen = set()
        while todo:
            pid = todo.pop()
            if pid in seen:
                continue
            seen.add(pid)
            todo.extend(kids.get(pid, ()))
            if pid in done:
                continue
            h = k32.OpenProcess(0x0200, False, pid)  # PROCESS_SET_INFORMATION
            if not h:
                continue
            try:
                st = PPT(1, 1, 0)  # EXECUTION_SPEED denetimi açık, durum kapalı = tam hız (HighQoS)
                if k32.SetProcessInformation(h, 4, ctypes.byref(st), ctypes.sizeof(st)):
                    done.add(pid)
                    n += 1
            finally:
                k32.CloseHandle(h)
        return n
    except Exception:  # noqa: BLE001 - yalnız hız ayarı; işi asla bozmasın
        return 0


def _list_processes() -> list:
    """[(pid, imaj, komut satırı, ctime)] — yalnız ikinci tur temizlik için; en iyi çaba."""
    out = []
    try:
        import psutil  # type: ignore[import-not-found]
        for p in psutil.process_iter(["pid", "name", "cmdline", "create_time"]):
            info = p.info
            out.append((info["pid"], info.get("name") or "", " ".join(info.get("cmdline") or []),
                        info.get("create_time")))
        return out
    except ImportError:
        pass
    except Exception:  # noqa: BLE001
        return out
    if IS_WINDOWS:  # pragma: no cover
        # çıktı UTF-8: OEM kod sayfasında (cp857) Türkçe yol adları bozulur ve vaka yolu eşleşmez
        ps = ("[Console]::OutputEncoding = [System.Text.Encoding]::UTF8; "
              "Get-CimInstance Win32_Process | ForEach-Object { \"{0}`t{1}`t{2}\" -f $_.ProcessId, $_.Name, "
              "$_.CommandLine }")
        try:
            r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", ps],
                               stdin=subprocess.DEVNULL, capture_output=True, timeout=60, shell=False,
                               creationflags=CREATE_NO_WINDOW)
        except (OSError, subprocess.SubprocessError):
            return out
        for line in r.stdout.splitlines():
            parts = decode_line(line).split("\t", 2)
            if len(parts) == 3 and parts[0].strip().isdigit():
                pid = int(parts[0])
                out.append((pid, parts[1], parts[2], process_ctime(pid)))
        return out
    try:
        names = os.listdir("/proc")
    except OSError:
        return out
    for n in names:
        if not n.isdigit():
            continue
        try:
            with open(f"/proc/{n}/cmdline", "rb") as fh:
                cmd = fh.read().replace(b"\0", b" ").decode("utf-8", "replace").strip()
            out.append((int(n), image_name(int(n)) or "", cmd, process_ctime(int(n))))
        except OSError:
            continue
    return out


def _path_in_cmdline(nd: str, cmd: str) -> bool:
    """`nd` yolu komut satırında TAM yol olarak geçiyor mu? Ardından gelen karakter yol adı sürdürmemeli
    (".../case1", ".../case10" içinde eşleşmez: komşu vakanın çözücüsü öldürülmesin); alt yol (ayırıcı) kabul."""
    i = cmd.find(nd)
    while i >= 0:
        nxt = cmd[i + len(nd):i + len(nd) + 1]
        if nxt == "" or nxt in " \t\"'\\/":
            return True
        i = cmd.find(nd, i + 1)
    return False


def kill_matching(images, needle: str, not_before: Optional[float] = None) -> int:
    """İkinci tur: imajı `images`'tan biri olan, komut satırında `needle` (vaka yolu) geçen ve `not_before`'dan sonra
    başlamış süreçleri öldür (MS-MPI çözücüleri mpiexec ağacının dışında kalabilir). Yalnız doğrulanmış eşleşme."""
    if not images or not needle:
        return 0
    nd = os.path.normcase(str(needle)).rstrip("\\/")
    if not nd:
        return 0
    want = {_norm_image(e) for e in images} - {""}
    n = 0
    for pid, name, cmd, ct in _list_processes():
        if pid in (os.getpid(), os.getppid()) or _norm_image(name or "") not in want:
            continue  # yalnız TAM imaj adı (image_matches'in python*/önek gevşeklikleri burada yok)
        if not _path_in_cmdline(nd, os.path.normcase(cmd or "")):
            continue
        if not_before is not None and (ct is None or float(ct) + 2.0 < float(not_before)):
            continue  # başlangıç zamanı doğrulanamayan süreç öldürülmez
        if kill_tree(pid, images, ctime=ct):
            n += 1
    return n


def child_popen_kwargs() -> dict:
    """Koşucunun çocukları: pencere yok, ayrı süreç grubu (Windows) / yeni oturum (POSIX)."""
    if IS_WINDOWS:
        return {"creationflags": CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP}
    return {"start_new_session": True}


def spawn_detached(argv, cwd, *, stdout_path=None, env=None) -> tuple:
    """Koşucuyu ayrık başlat → (pid, survives_parent_exit).

    Windows: CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP | CREATE_BREAKAWAY_FROM_JOB (DETACHED_PROCESS değil);
    iş nesnesi kopmaya izin vermezse bayraksız yeniden denenir ve False döner. POSIX: yeni oturum."""
    argv = [str(a) for a in argv]
    fh = open(stdout_path, "ab") if stdout_path else None  # noqa: SIM115
    try:
        common = dict(cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                      stdout=fh if fh else subprocess.DEVNULL, stderr=subprocess.STDOUT if fh else subprocess.DEVNULL,
                      close_fds=True, shell=False)
        if IS_WINDOWS:  # pragma: no cover
            base = CREATE_NO_WINDOW | CREATE_NEW_PROCESS_GROUP
            try:
                proc = subprocess.Popen(argv, creationflags=base | CREATE_BREAKAWAY_FROM_JOB, **common)
                ok = True
            except OSError:
                proc = subprocess.Popen(argv, creationflags=base, **common)
                ok = False
        else:
            proc = subprocess.Popen(argv, start_new_session=True, **common)
            ok = True
    finally:
        if fh:
            fh.close()
    _SPAWNED[proc.pid] = proc
    return proc.pid, ok


def runner_python() -> list:
    """Koşucu için yorumlayıcı komutu. pythonw.exe ise yanındaki python.exe yeğlenir (gizli konsol çocuklara
    miras kalır). Dondurulmuş exe için [] döner (çağıran `--detjob-run` kullanır)."""
    if getattr(sys, "frozen", False):
        return []
    exe = sys.executable or "python"
    if IS_WINDOWS and os.path.basename(exe).lower() == "pythonw.exe":  # pragma: no cover
        cand = os.path.join(os.path.dirname(exe), "python.exe")
        if os.path.isfile(cand):
            exe = cand
    return [exe]


def env_delta(env: dict) -> tuple:
    """`env`'in bu sürecin ortamına göre farkı → ({ayarlanacak}, [kaldırılacak]). Windows'ta adlar büyük/küçük
    harf duyarsız karşılaştırılır."""
    def key(k):
        return k.upper() if IS_WINDOWS else k
    cur = {key(k): v for k, v in os.environ.items()}
    new = {key(k): (k, str(v)) for k, v in env.items()}
    set_ = {orig: v for kk, (orig, v) in new.items() if cur.get(kk) != v}
    unset = [k for k in os.environ if key(k) not in new]
    return set_, unset


def _apply_env(base: dict, env_set=None, env_unset=None, path_prepend=None) -> dict:
    env = dict(base)

    def find(k):
        if not IS_WINDOWS:
            return k if k in env else None
        for kk in env:
            if kk.upper() == k.upper():
                return kk
        return None
    for k in env_unset or ():
        kk = find(k)
        if kk is not None:
            env.pop(kk, None)
    for k, v in (env_set or {}).items():
        kk = find(k)
        if kk is not None and kk != k:
            env.pop(kk, None)
        env[k] = str(v)
    if path_prepend:
        pk = find("PATH") or "PATH"
        env[pk] = os.pathsep.join([str(p) for p in path_prepend] + ([env[pk]] if env.get(pk) else []))
    return env


# ============================================================================================ veri
class JobBusy(Exception):
    """Çapada etkin bir iş var."""

    def __init__(self, job: "JobInfo", msg: str = "") -> None:
        super().__init__(msg or f"Bu klasörde etkin bir iş var: {job.title or job.job_id} ({job.state})")
        self.job = job


@dataclass
class Step:
    name: str
    argv: list
    cwd: str
    log: Optional[str] = None           # None → iş klasöründeki log.txt
    role: str = "main"                  # pre | main | post
    log_mode: str = "w"                 # w | a
    env_set: dict = field(default_factory=dict)
    env_unset: list = field(default_factory=list)
    path_prepend: list = field(default_factory=list)
    allow_fail: bool = False
    stop_file: Optional[str] = None     # nazik durdurmada yazılacak dosya (OpenFOAM: <case>/foamstudio.stop)
    stop_content: str = "stop\n"
    grace_s: float = 0.0                # stop_file sonrası ağaç öldürülmeden önce beklenen süre

    def to_dict(self) -> dict:
        d = asdict(self)
        d["argv"] = [str(a) for a in self.argv]
        d["cwd"] = str(self.cwd)
        d["log"] = None if self.log is None else str(self.log)
        d["stop_file"] = None if self.stop_file is None else str(self.stop_file)
        d["path_prepend"] = [str(p) for p in self.path_prepend]
        return d


@dataclass
class JobInfo:
    job_id: str
    job_dir: str
    anchor: str
    kind: str
    tool: str
    title: str
    owner: dict
    state: str
    stalled: bool = False
    phase: str = ""
    step: int = 0
    step_count: int = 0
    watch: dict = field(default_factory=dict)
    meta: dict = field(default_factory=dict)
    input_key: str = ""
    created_ts: Optional[float] = None
    started_ts: Optional[float] = None
    ended_ts: Optional[float] = None
    rc: Optional[int] = None
    reason: str = ""
    cancel_requested: bool = False
    cancel_force: bool = False
    collected: bool = False
    runner_pid: Optional[int] = None
    child_pid: Optional[int] = None
    survives_parent_exit: Optional[bool] = None

    def active(self) -> bool:
        return self.state in ACTIVE

    def to_dict(self) -> dict:
        d = asdict(self)
        end = self.ended_ts if self.ended_ts is not None else time.time()
        st = self.started_ts or self.created_ts
        d["elapsed_s"] = round(max(0.0, float(end) - float(st)), 2) if st else 0.0
        return d


def _job_dir_of(job) -> Path:
    if isinstance(job, JobInfo):
        return Path(job.job_dir)
    return Path(job)


# ============================================================================================ durum
def _legacy_steps(job: dict, d: Path) -> list:
    """polymesher_mcp düzeni (schema yok): cmd → tek adım, log.txt → adım logu."""
    return [{"name": job.get("label") or job.get("kind") or "iş", "role": "main", "argv": list(job.get("cmd") or []),
             "cwd": job.get("cwd") or str(d), "log": str(d / "log.txt"), "log_mode": "a"}]


def job_steps(job_dir) -> list:
    """job.json'daki adım sözlükleri (log yolları çözülmüş)."""
    d = Path(job_dir)
    job = read_json(d / "job.json") or {}
    steps = job.get("steps")
    if not steps:
        return _legacy_steps(job, d) if job.get("cmd") else []
    out = []
    for s in steps:
        s = dict(s)
        if not s.get("log"):
            s["log"] = str(d / "log.txt")
        out.append(s)
    return out


def _runner_identity_alive(runner: dict, launch: dict, created_ts) -> Optional[bool]:
    pid = runner.get("runner_pid") or launch.get("runner_pid")
    if not pid:
        return None
    ct = runner.get("runner_ctime") or launch.get("runner_ctime")
    return identity_alive(pid, ct, (), not_after=None if ct is not None else created_ts)


def get(job_dir) -> JobInfo:
    """İş kaydını oku ve durumunu hesapla (§2.2)."""
    d = _job_dir_of(job_dir)
    job = read_json(d / "job.json")
    if job is None:
        raise FileNotFoundError(f"İş bulunamadı: {d}")
    legacy = job.get("schema") != SCHEMA
    launch = read_json(d / "launch.json") or {}
    runner = read_json(d / "runner.json") or {}
    ex = read_json(d / "exit.json")
    cancel = read_json(d / "cancel.request")
    cancel_exists = cancel is not None or (d / "cancel.request").exists()
    now = time.time()
    created = job.get("created_ts")
    steps = job.get("steps") or (_legacy_steps(job, d) if job.get("cmd") else [])
    owner = job.get("owner") or ({"app": "polymesher_mcp", "pid": job.get("server_pid")} if legacy else {})
    survives = launch.get("survives_parent_exit", launch.get("survives_client_exit"))
    info = JobInfo(
        job_id=job.get("job_id") or d.name, job_dir=str(d), anchor=str(job.get("anchor") or job.get("cwd") or ""),
        kind=job.get("kind") if not legacy else "chain", tool=job.get("tool") or ("polymesher" if legacy else ""),
        title=job.get("title") or job.get("label") or "", owner=dict(owner), state="running",
        phase=str(runner.get("phase") or (runner.get("watch") or {}).get("phase") or ""),
        step=int(runner.get("step") or 0), step_count=int(runner.get("step_count") or len(steps)),
        watch=dict(runner.get("watch") or {}), meta=dict(job.get("meta") or {}),
        input_key=str(job.get("input_key") or ""), created_ts=created,
        started_ts=runner.get("started_ts") or launch.get("launched_ts"),
        cancel_requested=cancel_exists, cancel_force=bool((cancel or {}).get("force")) if cancel_exists else False,
        collected=(d / "collected.json").exists(),
        runner_pid=runner.get("runner_pid") or launch.get("runner_pid"), child_pid=runner.get("child_pid"),
        survives_parent_exit=None if survives is None else bool(survives),
    )
    if legacy and not info.watch:
        info.watch = {"role": "main", "log": str(d / "log.txt")}
    if ex is not None:
        info.state = ex.get("state") or "error"
        info.rc = ex.get("rc")
        info.reason = ex.get("reason") or ""
        info.ended_ts = ex.get("ended_ts")
        return info
    alive = _runner_identity_alive(runner, launch, created)
    if alive is None:  # koşucu henüz kaydolmadı
        age = now - float(launch.get("launched_ts") or created or now)
        if age <= STARTUP_GRACE_SEC:
            info.state = "starting" if not launch else ("stopping" if cancel_exists else "running")
            return info
        alive = False
    if alive:
        info.state = "stopping" if cancel_exists else "running"
        hb = runner.get("heartbeat_ts")
        if hb is not None and now - float(hb) > STALL_SEC:
            info.stalled = True
        return info
    ex = read_json(d / "exit.json")  # yarış: koşucu tam o an bitirmiş olabilir
    if ex is not None:
        return get(d)
    info.state = "lost"
    info.reason = "koşucu süreci beklenmedik şekilde sonlandı"
    info.ended_ts = runner.get("heartbeat_ts")
    return info


def _active_pointer(anchor) -> Optional[Path]:
    a = read_json(Path(anchor) / DIRNAME / "active.json")
    if not a or not a.get("job_dir"):
        return None
    p = Path(a["job_dir"])
    if not p.is_absolute():
        p = Path(anchor) / DIRNAME / p
    job = read_json(p / "job.json")
    if job is None:
        return None
    # proje taşındı/arşivden açıldı: işaretçi eski konumdaki (başka çapanın) işini gösteriyorsa yok say
    anc = job.get("anchor") or job.get("cwd")
    if anc and not _same_path(anc, anchor):
        return None
    return p


def _same_path(a, b) -> bool:
    try:
        return os.path.normcase(os.path.realpath(str(a))) == os.path.normcase(os.path.realpath(str(b)))
    except (OSError, ValueError):
        return False


def _needs_collect(info: JobInfo) -> bool:
    return (info.kind == "chain" and not info.collected and info.state in FINISHED
            and (info.owner or {}).get("app") in GUI_APPS)


def find_active(*dirs, parents: int = 0, include_uncollected: bool = False) -> Optional[JobInfo]:
    """Verilen klasörlerde (ve `parents` kadar üstünde) active.json'un gösterdiği etkin işi bul. Sıra: her klasör,
    sonra üstleri. `include_uncollected`: arayüz sahipli, bitmiş ama toplanmamış chain işini de döndür."""
    seen = set()
    for base in dirs:
        if not base:
            continue
        p = Path(base)
        for _ in range(int(parents) + 1):
            key = os.path.normcase(os.path.abspath(str(p)))
            if key not in seen:
                seen.add(key)
                jd = _active_pointer(p)
                if jd is not None:
                    try:
                        info = get(jd)
                    except (FileNotFoundError, OSError):
                        info = None
                    if info is not None and (info.active() or (include_uncollected and _needs_collect(info))):
                        return info
            if p.parent == p:
                break
            p = p.parent
    return None


def _job_dirs(anchor) -> list:
    root = Path(anchor) / DIRNAME
    try:
        names = os.listdir(root)
    except OSError:
        return []
    return [root / n for n in sorted(names, reverse=True) if _is_job_id(n) and (root / n / "job.json").is_file()]


def latest(anchor) -> Optional[JobInfo]:
    """Çapanın son işi (active.json'daki, yoksa en yeni iş klasörü)."""
    jd = _active_pointer(anchor)
    if jd is not None:
        with contextlib.suppress(FileNotFoundError, OSError):
            return get(jd)
    for d in _job_dirs(anchor):
        job = read_json(d / "job.json") or {}
        anc = job.get("anchor") or job.get("cwd")
        if anc and not _same_path(anc, anchor):
            continue  # başka konumdan kopyalanmış iş kaydı
        with contextlib.suppress(FileNotFoundError, OSError):
            return get(d)
    return None


def _write_exit(d: Path, state: str, rc=None, reason: str = "", started_ts=None, **extra) -> None:
    ended = time.time()
    data = {"state": state, "rc": rc, "reason": reason, "ended_ts": ended, "ended_at": now_iso(),
            "elapsed_s": round(ended - float(started_ts), 2) if started_ts else None}
    data.update(extra)
    write_json_atomic(d / "exit.json", data)


def reap(job) -> JobInfo:
    """Kayıp (lost) işi temizle: çocuk canlıysa ağacını öldür, exit.json yaz."""
    d = _job_dir_of(job)
    info = get(d)
    if info.state != "lost":
        return info
    runner = read_json(d / "runner.json") or {}
    cpid = runner.get("child_pid")
    if cpid and runner.get("child_ctime") is not None:
        kill_tree(cpid, (), ctime=runner.get("child_ctime"))
    elif cpid and runner.get("child_image"):
        kill_tree(cpid, (runner["child_image"],))
    if read_json(d / "exit.json") is None:
        _write_exit(d, "error", None, "koşucu kayboldu", info.started_ts, lost=True)
    return get(d)


def cancel(job, *, force: bool = False, by: str = "") -> JobInfo:
    """cancel.request yaz (nazik ya da zorla). Koşucu uygular; koşucu kayıpsa reap edilir. Bloklamaz."""
    d = _job_dir_of(job)
    info = get(d)
    if info.state in ("done", "error", "cancelled"):
        return info
    if info.state == "lost":
        return reap(d)
    prev = read_json(d / "cancel.request") or {}
    if not prev or (force and not prev.get("force")):
        write_json_atomic(d / "cancel.request", {"ts": time.time(), "force": bool(force or prev.get("force")),
                                                  "by": by or prev.get("by", "")})
    return get(d)


def wait(job, timeout: Optional[float] = None, poll: float = 0.2) -> JobInfo:
    """İş bitene (ya da kaybolana) kadar bekle; zaman aşımında son durumu döndür."""
    d = _job_dir_of(job)
    t0 = time.monotonic()
    while True:
        info = get(d)
        if info.state in FINISHED:
            return info
        if timeout is not None and time.monotonic() - t0 >= timeout:
            return info
        reap_children()
        time.sleep(poll)


def reap_children() -> None:
    """Bu süreçte başlatılmış ve bitmiş koşucuları biç (POSIX zombi önleme)."""
    for pid, p in list(_SPAWNED.items()):
        if p.poll() is not None:
            _SPAWNED.pop(pid, None)


def mark_collected(job, by) -> None:
    """Arayüz sahipli işin sonucunun işlendiğini kaydet (collected.json; kilit altında, idempotent)."""
    d = _job_dir_of(job)
    info = get(d)
    lock = Path(info.anchor) / DIRNAME / "lock" if info.anchor else d / "collect.lock"
    with file_lock(lock):
        if not (d / "collected.json").exists():
            write_json_atomic(d / "collected.json", {"by": str(by), "ts": time.time()})


def prune(anchor, keep: int = 5) -> int:
    """En yeni `keep` iş dışında bitmiş iş klasörlerini sil. Etkin ve toplanmamış arayüz işlerine dokunulmaz."""
    root = os.path.normcase(os.path.realpath(Path(anchor) / DIRNAME))
    n = 0
    for d in _job_dirs(anchor)[max(0, int(keep)):]:
        try:
            info = get(d)
        except (FileNotFoundError, OSError):
            continue
        if info.state not in ("done", "error", "cancelled") or _needs_collect(info):
            continue
        if os.path.dirname(os.path.normcase(os.path.realpath(d))) != root:
            continue
        shutil.rmtree(d, ignore_errors=True)
        if not d.exists():
            n += 1
    return n


# ============================================================================================ başlatma
def _start(anchor, job: dict, runner_argv: list, files: Optional[dict] = None) -> JobInfo:
    anchor = Path(anchor).resolve()
    root = anchor / DIRNAME
    root.mkdir(parents=True, exist_ok=True)
    with file_lock(root / "lock"):
        jd = _active_pointer(anchor)
        if jd is not None:
            try:
                cur = get(jd)
            except (FileNotFoundError, OSError):
                cur = None
            if cur is not None and cur.state == "lost":
                cur = reap(jd)
            if cur is not None and cur.active():
                raise JobBusy(cur)
        for _ in range(50):
            job_id = new_job_id()
            d = root / job_id
            try:
                d.mkdir(parents=False)
                break
            except FileExistsError:
                continue
        else:  # pragma: no cover
            raise RuntimeError("İş kimliği üretilemedi")
        sd = str(d)
        job = _subst(dict(job), sd)
        job.update({"schema": SCHEMA, "job_id": job_id, "anchor": str(anchor), "created_ts": time.time(),
                    "created_at": now_iso()})
        for st in job.get("steps") or []:
            if not st.get("log"):
                st["log"] = str(d / "log.txt")
                st.setdefault("log_mode", "a")
        write_json_atomic(d / "job.json", job)
        for name, data in (files or {}).items():
            write_json_atomic(d / name, data)
        write_json_atomic(root / "active.json", {"schema": SCHEMA, "job_id": job_id, "job_dir": sd})
        argv = _subst([str(a) for a in runner_argv], sd)
        try:
            pid, ok = spawn_detached(argv, d, stdout_path=d / "runner.err")
        except OSError as exc:
            _write_exit(d, "error", None, f"koşucu başlatılamadı: {exc}")
            raise RuntimeError(f"İş koşucusu başlatılamadı: {exc}") from exc
        write_json_atomic(d / "launch.json", {"runner_pid": pid, "runner_ctime": process_ctime(pid),
                                              "survives_parent_exit": ok, "launched_ts": time.time(),
                                              "launched_at": now_iso(), "argv": argv})
    return get(d)


def _subst(v, job_dir: str):
    if isinstance(v, str):
        return v.replace("{job_dir}", job_dir)
    if isinstance(v, list):
        return [_subst(x, job_dir) for x in v]
    if isinstance(v, dict):
        return {k: _subst(x, job_dir) for k, x in v.items()}
    return v


def _owner(owner) -> dict:
    o = dict(owner) if isinstance(owner, dict) else {"app": str(owner or "")}
    o.setdefault("pid", os.getpid())
    return o


def start_chain(anchor, steps, *, tool, title, owner, meta=None, max_runtime_s=None, python=None) -> JobInfo:
    """Adımları sırayla çalıştıran ayrık koşucu başlat. Her adımın stdout+stderr'i DOĞRUDAN adım loguna gider.
    `python`: koşucu yorumlayıcısı (varsayılan runner_python()); dondurulmuş exe'de `<exe> --detjob-run <dir>`."""
    sd = [s.to_dict() if isinstance(s, Step) else dict(s) for s in steps]
    if not sd:
        raise ValueError("En az bir adım gerekli")
    if python:
        argv = ([python] if isinstance(python, str) else list(python)) + ["-I", os.path.abspath(__file__),
                                                                           "--run", "{job_dir}"]
    else:
        py = runner_python()
        argv = (py + ["-I", os.path.abspath(__file__), "--run", "{job_dir}"]) if py \
            else [sys.executable, "--detjob-run", "{job_dir}"]
    job = {"kind": "chain", "tool": str(tool), "title": str(title), "owner": _owner(owner), "input_key": "",
           "steps": sd, "max_runtime_s": max_runtime_s, "meta": dict(meta or {})}
    return _start(anchor, job, argv)


def start_custom(anchor, runner_argv, *, kind="engine", tool, title, owner, meta=None, input_key="",
                 files=None) -> JobInfo:
    """Özel koşuculu iş (ör. MiHAD hücre işçisi). `runner_argv` içinde "{job_dir}" iş klasörüyle değişir; koşucu
    RunnerSession kullanmalıdır. `files`: {ad: sözlük} iş klasörüne JSON olarak yazılır (ör. ctx.json)."""
    job = {"kind": str(kind), "tool": str(tool), "title": str(title), "owner": _owner(owner),
           "input_key": str(input_key or ""), "steps": [], "max_runtime_s": None, "meta": dict(meta or {})}
    return _start(anchor, job, list(runner_argv), files=files)


# ============================================================================================ izleme
class LogFollower:
    """Büyüyen log dosyasını paylaşımlı okur (her poll'da aç-oku-kapat). Yalnız tamamlanmış satırlar döner;
    dosya küçülür ya da baştan yeniden yazılırsa `reset` True olur ve baştan okunur."""

    def __init__(self, path, from_start: bool = True, max_bytes: int = 4 << 20) -> None:
        self.path = Path(path)
        self.max_bytes = int(max_bytes)
        self.reset = False
        self._pos = 0
        self._head = b""
        if not from_start:
            try:
                with open(self.path, "rb") as fh:
                    self._head = fh.read(64)
                    self._pos = fh.seek(0, os.SEEK_END)
                    # yarım son satırı atla: son yeni satırdan sonrasını bir sonraki poll okusun
                    back = min(self._pos, 65536)
                    fh.seek(self._pos - back)
                    tail = fh.read(back)
                    nl = tail.rfind(b"\n")
                    if nl >= 0:
                        self._pos = self._pos - back + nl + 1
                    elif back == self._pos:
                        self._pos = 0
            except OSError:
                self._pos = 0

    @property
    def position(self) -> int:
        return self._pos

    def poll(self) -> list:
        self.reset = False
        try:
            fh = open(self.path, "rb")  # noqa: SIM115
        except OSError:
            return []
        try:
            size = fh.seek(0, os.SEEK_END)
            if size < self._pos:
                self._restart()
            elif self._pos and self._head:
                fh.seek(0)
                if fh.read(len(self._head)) != self._head:
                    self._restart()
            if size <= self._pos:
                return []
            fh.seek(self._pos)
            data = fh.read(min(size - self._pos, self.max_bytes))
        finally:
            fh.close()
        if self._pos == 0:
            self._head = data[:64]
        nl = data.rfind(b"\n")
        if nl < 0:
            if len(data) >= self.max_bytes:  # tek dev satır: zorla ver
                self._pos += len(data)
                return [decode_line(data)]
            return []
        chunk = data[:nl + 1]
        self._pos += len(chunk)
        parts = chunk.split(b"\n")
        parts.pop()  # son boş parça
        return [decode_line(p) for p in parts]

    def _restart(self) -> None:
        self.reset = True
        self._pos = 0
        self._head = b""


class JobFollower:
    """Qt'siz olay üreticisi. poll() → [("line", role, text) | ("step", idx, name, role) | ("watch", dict)
    | ("state", state) | ("finished", JobInfo)]. chain işlerinde adım logları sırayla izlenir (role = adım rolü);
    engine işlerinde iş klasöründeki log.txt (role = "engine"). "finished" bir kez, loglar boşaltıldıktan sonra."""

    def __init__(self, job_dir, from_start: bool = True) -> None:
        self.job_dir = Path(job_dir)
        self.from_start = from_start
        self._steps = None
        self._idx = -1
        self._lf: Optional[LogFollower] = None
        self._lf_path = None
        self._watch = {}  # No watch event until a first record has been published.
        self._state = None
        self._done = False
        self.info: Optional[JobInfo] = None

    @property
    def finished(self) -> bool:
        return self._done

    def _load_steps(self) -> list:
        if self._steps is None:
            job = read_json(self.job_dir / "job.json")
            if job is None:
                return []
            if job.get("kind") == "engine" or (job.get("schema") == SCHEMA and not job.get("steps")):
                self._steps = [{"name": job.get("title") or "iş", "role": "engine",
                                "log": str(self.job_dir / "log.txt")}]
            else:
                self._steps = job_steps(self.job_dir)
        return self._steps

    def _open(self, idx: int, from_start: bool, out: list) -> None:
        steps = self._steps or []
        if not (0 <= idx < len(steps)):
            return
        st = steps[idx]
        path = str(st.get("log") or self.job_dir / "log.txt")
        self._idx = idx
        if len(steps) > 1 or st.get("role") != "engine":
            out.append(("step", idx, st.get("name", ""), st.get("role", "main")))
        if self._lf is not None and os.path.normcase(path) == os.path.normcase(str(self._lf_path)):
            return  # aynı dosyaya eklemeli adım: izleyiciyi sürdür
        self._lf = LogFollower(path, from_start=from_start)
        self._lf_path = path

    def _drain(self, out: list) -> None:
        if self._lf is None:
            return
        role = (self._steps or [{}])[self._idx].get("role", "main") if self._steps else "main"
        for _ in range(16):  # bir poll'da en çok 16 × max_bytes
            lines = self._lf.poll()
            if not lines:
                break
            out.extend(("line", role, ln) for ln in lines)

    def poll(self) -> list:
        out: list = []
        if self._done:
            return out
        steps = self._load_steps()
        if not steps:
            return out
        try:
            info = get(self.job_dir)
        except (FileNotFoundError, OSError):
            return out
        self.info = info
        cur = max(0, min(int(info.step or 0), len(steps) - 1))
        if self._idx < 0:
            # from_start: ilk adımın başından; değilse etkin adımın logunun sonundan
            self._open(0 if self.from_start else cur, self.from_start, out)
        if info.watch != self._watch:
            self._watch = dict(info.watch)
            out.append(("watch", dict(info.watch)))
        if info.state != self._state:
            self._state = info.state
            out.append(("state", info.state))
        self._drain(out)
        while self._idx < cur:
            self._open(self._idx + 1, True, out)
            self._drain(out)
        if info.state in FINISHED:
            self._drain(out)
            self._done = True
            out.append(("finished", info))
        return out


# ============================================================================================ koşucu tarafı
class RunnerSession:
    """Koşucu tarafı: runner.json (2 sn'de bir kalp atışı, atomik), log.txt, cancel.request, exit.json."""

    def __init__(self, job_dir) -> None:
        self.job_dir = Path(job_dir)
        self.job = read_json(self.job_dir / "job.json") or {}
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None
        self._finished = False
        self._log_lock = threading.Lock()
        self._logfh = None
        self._log_flushed = 0.0
        self.started_ts = time.time()
        steps = self.job.get("steps") or []
        self.state = {"runner_pid": os.getpid(), "runner_ctime": process_ctime(os.getpid()),
                      "child_pid": None, "child_ctime": None, "child_image": None,
                      "step": 0, "step_count": len(steps), "phase": "", "watch": {},
                      "started_ts": self.started_ts, "started_at": now_iso(), "heartbeat_ts": self.started_ts}

    # -- yaşam döngüsü
    def __enter__(self) -> "RunnerSession":
        self._write()
        self._thread = threading.Thread(target=self._beat, name="detjob-heartbeat", daemon=True)
        self._thread.start()
        return self

    def __exit__(self, et, ev, tb) -> bool:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        if not self._finished:
            if ev is not None:
                with contextlib.suppress(Exception):
                    self.log("HATA: " + "".join(traceback.format_exception(et, ev, tb)).rstrip())
                self.finish("error", reason=f"koşucu hatası: {ev}")
            else:
                self.finish("done", 0)
        self._close_log()
        return False

    def _beat(self) -> None:
        n = 0
        while not self._stop.wait(0.2):
            self.flush_log()
            n += 1
            if n * 0.2 >= HEARTBEAT_SEC:
                n = 0
                with contextlib.suppress(OSError):
                    self._write()

    def _write(self) -> None:
        with self._lock:
            self.state["heartbeat_ts"] = time.time()
            write_json_atomic(self.job_dir / "runner.json", dict(self.state))

    # -- API
    def cancel_requested(self) -> Optional[str]:
        p = self.job_dir / "cancel.request"
        if not p.exists():
            return None
        d = read_json(p) or {}
        return "force" if d.get("force") else "soft"

    def publish(self, **watch) -> None:
        with self._lock:
            w = dict(self.state.get("watch") or {})
            w.update({k: (str(v) if isinstance(v, Path) else v) for k, v in watch.items()})
            self.state["watch"] = w
            if "phase" in watch:
                self.state["phase"] = str(watch["phase"] or "")
        with contextlib.suppress(OSError):
            self._write()

    def set_child(self, pid, image=None) -> None:
        with self._lock:
            self.state["child_pid"] = int(pid) if pid else None
            self.state["child_ctime"] = process_ctime(pid) if pid else None
            self.state["child_image"] = image
        with contextlib.suppress(OSError):
            self._write()

    def set_step(self, i, name, role) -> None:
        with self._lock:
            self.state["step"] = int(i)
            self.state["step_name"] = str(name)
            self.state["step_role"] = str(role)
        with contextlib.suppress(OSError):
            self._write()

    def log(self, text) -> None:
        """log.txt'ye satır ekle (UTF-8). Tutamaç açık kalır (yazar); en geç ~0,2 sn'de bir diske boşaltılır."""
        s = str(text)
        if not s.endswith("\n"):
            s += "\n"
        with self._log_lock:
            if self._logfh is None:
                self._logfh = open(self.job_dir / "log.txt", "ab")  # noqa: SIM115
            self._logfh.write(s.encode("utf-8", "replace"))
            now = time.monotonic()
            if now - self._log_flushed >= 0.2:
                self._logfh.flush()
                self._log_flushed = now

    def flush_log(self) -> None:
        with self._log_lock:
            if self._logfh is not None:
                with contextlib.suppress(OSError, ValueError):
                    self._logfh.flush()
                self._log_flushed = time.monotonic()

    def _close_log(self) -> None:
        with self._log_lock:
            if self._logfh is not None:
                with contextlib.suppress(OSError, ValueError):
                    self._logfh.close()
                self._logfh = None

    def finish(self, state, rc=None, reason="") -> None:
        if self._finished:
            return
        self._finished = True
        self._close_log()  # izleyiciler exit.json'u gördüğünde log tam olsun
        _write_exit(self.job_dir, str(state), rc, str(reason or ""), self.started_ts)


def _solver_images(argv: list) -> tuple:
    """mpiexec/mpirun adımında ikinci tur için aday çözücü imajları (seçenek olmayan, sayı olmayan sözcükler)."""
    if not argv or not _norm_image(argv[0]).startswith(("mpiexec", "mpirun")):
        return ()
    out = []
    for a in argv[1:]:
        a = str(a)
        if a.startswith("-") or a.replace(".", "").isdigit() or "=" in a:
            continue
        out.append(os.path.basename(a))
    return tuple(out)


def _run_step(sess: RunnerSession, i: int, st: dict, deadline: Optional[float], after_soft: bool = False) -> tuple:
    """Tek adım → (rc, sonlandırma: None | "soft" | "force" | "timeout"). `after_soft`: adım nazik iptalden SONRA
    başlatıldı ("post" adımı): süren nazik istek bu adımı durdurmaz, yalnız zorla iptal durdurur."""
    d = sess.job_dir
    argv = [str(a) for a in st.get("argv") or []]
    log_path = Path(st.get("log") or d / "log.txt")
    env = _apply_env(os.environ, st.get("env_set"), st.get("env_unset"), st.get("path_prepend"))
    stop_file = st.get("stop_file")
    if stop_file:
        with contextlib.suppress(OSError):
            os.remove(stop_file)  # eski durdurma işareti hemen durdurmasın
    log_path.parent.mkdir(parents=True, exist_ok=True)
    mode = "ab" if st.get("log_mode", "w") == "a" else "wb"
    t_start = time.time()
    sess.flush_log()  # adım başlığı çocuğun çıktısından önce diskte olsun
    fh = open(log_path, mode)  # noqa: SIM115
    try:
        proc = subprocess.Popen(argv, cwd=str(st.get("cwd") or d), env=env, stdin=subprocess.DEVNULL, stdout=fh,
                                stderr=subprocess.STDOUT, close_fds=True, shell=False, **child_popen_kwargs())
    except OSError as exc:
        fh.write(f"HATA: süreç başlatılamadı: {argv[0] if argv else '?'} ({exc})\n".encode("utf-8"))
        fh.close()
        return None, "start_failed"
    fh.close()
    _SPAWNED[proc.pid] = proc
    sess.set_child(proc.pid, os.path.basename(argv[0]) if argv else None)
    ended_by = None
    soft_deadline = None
    images = _solver_images(argv)
    fast: set = set()
    fast_next = 0.0
    case = str(st.get("cwd") or "")

    def kill_all():
        kill_tree(proc.pid, ())
        if images and case:
            with contextlib.suppress(Exception):
                kill_matching(images, case, not_before=t_start)
    while True:
        try:
            rc = proc.wait(timeout=POLL_SEC)
            break
        except subprocess.TimeoutExpired:
            pass
        if IS_WINDOWS and time.monotonic() >= fast_next:
            # mpiexec -> smpd -> çözücü sıraları birkaç saniyede doğar: ilk dakika sık, sonra seyrek bak
            fast_next = time.monotonic() + (2.0 if time.time() - t_start < 60 else 20.0)
            full_speed_tree(proc.pid, fast)
        req = sess.cancel_requested()
        if req == "force" and ended_by != "force":
            ended_by = "force"
            kill_all()
        elif req == "soft" and ended_by is None and not after_soft:
            ended_by = "soft"
            if stop_file:
                try:
                    Path(stop_file).write_text(str(st.get("stop_content", "stop\n")), encoding="utf-8")
                    soft_deadline = time.monotonic() + float(st.get("grace_s") or 0.0)
                except OSError:
                    kill_all()
            else:
                kill_all()
        elif ended_by == "soft" and soft_deadline is not None and time.monotonic() >= soft_deadline:
            soft_deadline = None
            sess.log(f"[detjob] nazik durdurma süresi doldu ({st.get('grace_s')} sn); süreç ağacı sonlandırılıyor")
            kill_all()
        if ended_by is None and deadline is not None and time.monotonic() >= deadline:
            ended_by = "timeout"
            kill_all()
    _SPAWNED.pop(proc.pid, None)
    if ended_by in ("soft", "force") and images and case:
        with contextlib.suppress(Exception):
            kill_matching(images, case, not_before=t_start)
    if stop_file:
        with contextlib.suppress(OSError):
            os.remove(stop_file)
    sess.set_child(None)
    return rc, ended_by


def runner_main(job_dir) -> int:
    """chain koşucusu: adımları sırayla çalıştırır. Nazik iptalde kalan 'post' adımları yine çalışır."""
    d = Path(job_dir)
    job = read_json(d / "job.json")
    if job is None:
        sys.stderr.write(f"job.json okunamadı: {d}\n")
        return 2
    if (d / "exit.json").exists():
        return 0
    steps = job_steps(d)
    max_rt = job.get("max_runtime_s")
    with RunnerSession(d) as sess:
        deadline = time.monotonic() + float(max_rt) if max_rt else None
        if sess.cancel_requested():
            sess.finish("cancelled", None, "başlamadan iptal edildi")
            return 0
        final, rc, reason, last_i = None, 0, "", 0
        cancelled = None
        for i, st in enumerate(steps):
            role = st.get("role", "main")
            if cancelled == "force" or (cancelled == "soft" and role != "post") or final == "error":
                continue
            if cancelled is None:
                req = sess.cancel_requested()
                if req:
                    cancelled = req
                    if req == "force" or role != "post":
                        continue
            last_i = i
            sess.set_step(i, st.get("name", ""), role)
            sess.publish(role=role, name=st.get("name", ""), log=str(st.get("log") or d / "log.txt"))
            if os.path.normcase(str(st.get("log") or "")) != os.path.normcase(str(d / "log.txt")):
                sess.log(f"=== [{i + 1}/{len(steps)}] {st.get('name', '')} ({role}) ===")
            src, how = _run_step(sess, i, st, deadline, after_soft=cancelled == "soft")
            if how == "start_failed":
                final, rc, reason = "error", None, f"adım başlatılamadı: {st.get('name', '')}"
                sess.log("HATA: " + reason)
                continue
            if how in ("soft", "force") and cancelled is None:
                cancelled = how
            if how == "timeout":
                final, rc = "error", src
                reason = f"en uzun çalışma süresi aşıldı ({float(max_rt) / 60:.1f} dk); süreç sonlandırıldı"
                sess.log("HATA: " + reason)
                continue
            if role == "main" or i == len(steps) - 1:
                rc = src
            if how is None and src != 0 and not st.get("allow_fail"):
                if cancelled is None:
                    final, rc, reason = "error", src, f"{st.get('name', '')}: çıkış kodu {src}"
        if final is None:
            if cancelled:
                final, reason = "cancelled", ("kullanıcı isteğiyle durduruldu" if cancelled == "soft"
                                              else "kullanıcı isteğiyle zorla sonlandırıldı")
            else:
                final = "done"
        sess.set_step(last_i, steps[last_i].get("name", "") if steps else "", steps[last_i].get("role", "main")
                      if steps else "main")
        sess.finish(final, rc, reason)
    return 0


def _cli(argv: list) -> int:
    if len(argv) >= 2 and argv[0] in ("--run", "--detjob-run"):
        d = Path(argv[1])
        try:
            return runner_main(d)
        except Exception as exc:  # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            with contextlib.suppress(Exception):
                if not (d / "exit.json").exists():
                    _write_exit(d, "error", None, f"koşucu hatası: {exc}")
            return 1
    sys.stderr.write("kullanım: python -I detjob.py --run <job_dir>\n")
    return 2


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))

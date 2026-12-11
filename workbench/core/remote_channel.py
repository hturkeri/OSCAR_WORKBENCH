"""MCP canlı kip dosya kanalı (Qt'siz; yalnız standart kütüphane + ``core.fsutil``/``core.settings``).

Protokol: ``mcp_servers/workbench/docs/MIMARI_PLAN.md`` §4.

::

    <durum>/gui/oturumlar/<pid>.json          oturum kaydı (köprü yazar, kalp atışı)
    <durum>/gui/kanal/<pid>/istek/<id>.json   istemci yazar (tmp + os.replace)
    <durum>/gui/kanal/<pid>/islenen/<id>.json köprü sahiplenir (os.replace ile taşır)
    <durum>/gui/kanal/<pid>/yanit/<id>.json   köprü yazar; istemci okuyup siler
    <durum>/gui/kanal/<pid>/shots/            ekran görüntüleri

İstemci ucu ``request``; sunucu (köprü) ucu ``ChannelServer.poll_once(handler)``. Süresi dolmuş istek
(``deadline_ts``) işleyiciye verilmez; böylece zaman aşımından sonra yeniden deneme çifte işlem üretmez.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
import uuid
from pathlib import Path
from typing import Any, Callable

from . import fsutil
from .settings import app_root

__all__ = ["API", "STALE_SEC", "RESPONSE_TTL_SEC", "state_dir", "pid_alive", "process_ctime", "list_sessions",
           "find_session", "same_path", "request", "ChannelServer", "sessions_dir", "channel_dir"]

API = 1
STALE_SEC = 15.0            # kalp atışı bundan eskiyse oturum "stale"
RESPONSE_TTL_SEC = 600.0    # okunmamış yanıt dosyaları bu süreden sonra silinir
POLL_SEC = 0.05


# =========================================================================== yollar

def state_dir(override: str | os.PathLike | None = None) -> Path:
    """Durum klasörü: override > WB_MCP_STATE_DIR > <app_root>/.wb_mcp (oluşturulmaz)."""
    if override:
        return Path(override)
    env = os.environ.get("WB_MCP_STATE_DIR")
    if env:
        return Path(env)
    return app_root() / ".wb_mcp"


def sessions_dir(sd: str | os.PathLike | None = None) -> Path:
    return state_dir(sd) / "gui" / "oturumlar"


def channel_dir(sd: str | os.PathLike | None, pid: int) -> Path:
    return state_dir(sd) / "gui" / "kanal" / str(int(pid))


# =========================================================================== süreç yardımcıları

def _kernel32():  # pragma: no cover - yalnız Windows
    """kernel32 (use_last_error) + 64 bit HANDLE imzaları (varsayılan c_int dönüş tipi tutamacı kırpabilir)."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)  # type: ignore[attr-defined]
    k32.OpenProcess.restype = wintypes.HANDLE
    k32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    k32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    k32.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
    k32.CloseHandle.argtypes = [wintypes.HANDLE]
    return k32


def pid_alive(pid: int) -> bool:
    """Süreç yaşıyor mu. Windows: OpenProcess/GetExitCodeProcess; POSIX: os.kill(pid, 0)."""
    try:
        pid = int(pid)
    except (TypeError, ValueError):
        return False
    if pid <= 0:
        return False
    if sys.platform.startswith("win"):
        import ctypes
        k32 = _kernel32()
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        STILL_ACTIVE = 259
        h = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not h:
            return ctypes.get_last_error() == 5    # ERROR_ACCESS_DENIED: süreç var, erişim yok
        try:
            code = ctypes.c_ulong()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except OSError:
        return False
    return True


def process_ctime(pid: int) -> float | None:
    """Süreç başlangıç zamanı (pid yeniden kullanımını ayırt etmek için; bilinmiyorsa None)."""
    try:
        pid = int(pid)
        if sys.platform.startswith("linux"):
            st = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8", errors="replace")
            ticks = float(st.rsplit(")", 1)[1].split()[19])
            return round(ticks / os.sysconf("SC_CLK_TCK"), 2)
        if sys.platform.startswith("win"):
            import ctypes
            from ctypes import wintypes
            k32 = _kernel32()
            h = k32.OpenProcess(0x1000, False, pid)
            if not h:
                return None
            try:
                t = [wintypes.FILETIME() for _ in range(4)]
                if not k32.GetProcessTimes(h, *[ctypes.byref(x) for x in t]):
                    return None
                v = (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime
                return round(v / 1e7 - 11644473600.0, 2)
            finally:
                k32.CloseHandle(h)
    except Exception:  # noqa: BLE001
        return None
    return None


def same_path(a: Any, b: Any) -> bool:
    """normcase(realpath) karşılaştırması; biri boşsa False."""
    if not a or not b:
        return False
    try:
        return os.path.normcase(os.path.realpath(os.fspath(a))) == os.path.normcase(os.path.realpath(os.fspath(b)))
    except (TypeError, ValueError, OSError):
        return False


# =========================================================================== JSON dosyaları

def _write_json(path: Path, data: dict, attempts: int | None = None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:6]}.tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, default=str), encoding="utf-8")
    try:
        if attempts is None:
            fsutil.replace(tmp, path)
        else:
            fsutil.replace(tmp, path, attempts=attempts)
    except OSError:
        try:
            tmp.unlink()            # kilitli hedef: geçici dosya birikmesin
        except OSError:
            pass
        raise


def _read_json(path: Path) -> dict | None:
    """Oku; yoksa ya da yarım/bozuksa None. Kilitte yeniden dener."""
    try:
        txt = fsutil.retry_on_lock(path.read_text, encoding="utf-8", attempts=5)
    except (FileNotFoundError, PermissionError, OSError):
        return None
    try:
        d = json.loads(txt)
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


def _unlink(path: Path) -> bool:
    try:
        fsutil.retry_on_lock(path.unlink, attempts=3)
        return True
    except FileNotFoundError:
        return False
    except OSError:
        return False


# =========================================================================== oturumlar

def _session_alive(d: dict) -> bool:
    pid = d.get("pid")
    if not pid_alive(pid):
        return False
    ct = d.get("ctime")
    if ct is not None:
        now = process_ctime(pid)
        if now is not None and abs(float(now) - float(ct)) > 2.0:
            return False        # pid yeniden kullanılmış
    return True


def list_sessions(sd: Path | None = None) -> list[dict]:
    """Yaşayan GUI oturumları (``alive``, ``stale`` alanları eklenir). Ölü oturum dosyaları silinir."""
    d = sessions_dir(sd)
    out: list[dict] = []
    if not d.is_dir():
        return out
    now = time.time()
    for f in sorted(d.glob("*.json")):
        info = _read_json(f)
        if info is None:
            # yazım sırasında okunmuş olabilir; çok eskiyse çöp
            try:
                if now - f.stat().st_mtime > 60:
                    _unlink(f)
            except OSError:
                pass
            continue
        if not _session_alive(info):
            _unlink(f)
            continue
        info["alive"] = True
        info["stale"] = (now - float(info.get("heartbeat_ts") or 0)) > STALE_SEC
        out.append(info)
    return out


def find_session(sd: Path | None, pid: int | None = None, project_path: str | None = None) -> dict | None:
    """pid ya da proje yoluyla yaşayan oturum (ilk eşleşen)."""
    for s in list_sessions(sd):
        if pid is not None and int(s.get("pid") or 0) != int(pid):
            continue
        if project_path is not None and not same_path(s.get("project_path"), project_path):
            continue
        return s
    return None


# =========================================================================== istemci ucu

def _err(code: str, msg: str, details: dict | None = None):
    from .remote_ops import RemoteOpError
    return RemoteOpError(msg, code, details or {})


def request(session: dict, action: str, args: dict | None = None, *, timeout: float = 15.0,
            grace: float = 10.0, client_name: str = "workbench_mcp") -> dict:
    """GUI oturumuna istek gönder ve yanıtı bekle. Başarıda ``result``; hata → ``RemoteOpError``."""
    from .remote_ops import RemoteOpError
    kanal = Path(session.get("kanal") or "")
    pid = int(session.get("pid") or 0)
    if not session.get("kanal") or not kanal.is_dir():
        raise _err("no_session", "MiHAD Workbench oturumunun kanal klasörü yok (pencere kapanmış olabilir)",
                   {"pid": pid})
    rid = uuid.uuid4().hex
    now = time.time()
    req = {"api": API, "id": rid, "action": str(action), "args": dict(args or {}), "created_ts": now,
           "deadline_ts": now + float(timeout), "client": {"pid": os.getpid(), "name": client_name}}
    ist = kanal / "istek" / f"{rid}.json"
    yan = kanal / "yanit" / f"{rid}.json"
    try:
        _write_json(ist, req)
    except OSError as exc:
        raise _err("io_error", f"İstek yazılamadı: {exc}") from exc

    def wait_until(t_end: float) -> dict | None:
        k = 0
        while True:
            if yan.exists():
                d = _read_json(yan)
                if d is not None and d.get("id") == rid:
                    _unlink(yan)
                    return d
            if time.time() >= t_end:
                return None
            k += 1
            if pid and k % 20 == 0 and not pid_alive(pid):
                _unlink(ist)
                raise _err("no_session", "MiHAD Workbench süreci yanıt beklenirken sonlandı", {"pid": pid})
            time.sleep(POLL_SEC)

    resp = wait_until(now + float(timeout))
    if resp is None:
        if _unlink(ist):
            raise _err("gui_timeout", f"MiHAD Workbench {timeout:g} sn içinde isteği almadı; istek geri çekildi, bu "
                                      "istek uygulanmadı (pencere meşgul olabilir: get_update_status / describe_project "
                                      "ile durumu görüp yeniden deneyin)",
                       {"claimed": False, "id": rid, "action": action})
        resp = wait_until(time.time() + float(grace))
        if resp is None:
            raise _err("gui_timeout", "MiHAD Workbench yanıt vermedi; işlem uygulanmış olabilir; describe_project ile "
                                      "doğrulayın", {"claimed": True, "id": rid, "action": action})
    if resp.get("ok"):
        res = resp.get("result")
        return res if isinstance(res, dict) else {"value": res}
    raise RemoteOpError.from_dict(resp.get("error") or {"code": "internal", "message_tr": "Bilinmeyen hata"})


# =========================================================================== sunucu (köprü) ucu

class ChannelServer:
    """Köprünün Qt'siz çekirdeği: oturum kaydı, kalp atışı ve istek işleme."""

    def __init__(self, sd: Path | None = None, pid: int | None = None):
        self.sd = state_dir(sd)
        self.pid = int(pid if pid is not None else os.getpid())
        self.kanal = channel_dir(self.sd, self.pid)
        self.session_file = sessions_dir(self.sd) / f"{self.pid}.json"
        self.info: dict = {}
        self._last_gc = 0.0

    # ----------------------------------------------------------------- oturum
    def _ensure_dirs(self) -> None:
        for sub in ("istek", "islenen", "yanit", "shots"):
            (self.kanal / sub).mkdir(parents=True, exist_ok=True)

    def register(self, info: dict) -> None:
        """Oturum dosyasını yaz (pid, ctime, kanal, started_ts, heartbeat_ts eklenir)."""
        self._ensure_dirs()
        now = time.time()
        base = {"api": API, "project_path": None, "project_name": "", "dirty": False, "busy": False,
                "busy_label": "", "title": "", "app_root": str(app_root()), "fake_engines": False}
        base.update(dict(info or {}))
        base.update({"api": API, "pid": self.pid, "ctime": process_ctime(self.pid),
                     "kanal": str(self.kanal.resolve()), "started_ts": now, "heartbeat_ts": now})
        self.info = base
        _write_json(self.session_file, self.info)

    def heartbeat(self, **changes: Any) -> None:
        """Alanları güncelle + heartbeat_ts; eski yanıt dosyalarını temizle."""
        if not self.info:
            self.register(changes)
            return
        self.info.update(changes)
        self.info["heartbeat_ts"] = time.time()
        try:
            # GUI iş parçacığında çağrılır: kilitli dosyada (Windows) en çok ~0,3 sn beklenir, sonraki tik yeniden dener
            _write_json(self.session_file, self.info, attempts=3)
        except OSError:
            pass
        now = time.time()
        if now - self._last_gc > 30.0:
            self._last_gc = now
            for sub in ("yanit", "islenen"):
                d = self.kanal / sub
                if not d.is_dir():
                    continue
                for f in d.glob("*.json"):
                    try:
                        if now - f.stat().st_mtime > RESPONSE_TTL_SEC:
                            _unlink(f)
                    except OSError:
                        pass

    def close(self) -> None:
        """Oturum dosyasını ve kanal klasörünü sil."""
        _unlink(self.session_file)
        shutil.rmtree(self.kanal, ignore_errors=True)
        self.info = {}

    def cleanup_stale(self) -> int:
        """Ölü süreçlerin oturum/kanal kalıntılarını sil; silinen oturum sayısı."""
        n = 0
        sdir = sessions_dir(self.sd)
        if sdir.is_dir():
            for f in sdir.glob("*.json"):
                info = _read_json(f)
                try:
                    fpid = int(info.get("pid")) if info else int(f.stem)
                except (TypeError, ValueError):
                    continue
                if fpid == self.pid:
                    continue
                if not (_session_alive(info) if info else pid_alive(fpid)):
                    _unlink(f)
                    n += 1
        kroot = self.sd / "gui" / "kanal"
        if kroot.is_dir():
            for d in kroot.iterdir():
                if not d.is_dir() or not d.name.isdigit() or int(d.name) == self.pid:
                    continue
                if not pid_alive(int(d.name)):
                    shutil.rmtree(d, ignore_errors=True)
        return n

    # ----------------------------------------------------------------- istekler
    def _pending(self) -> list[tuple[float, Path]]:
        d = self.kanal / "istek"
        if not d.is_dir():
            return []
        items = []
        for f in d.glob("*.json"):
            if f.name.startswith("."):
                continue
            info = _read_json(f)
            try:
                ts = float(info.get("created_ts")) if info and info.get("created_ts") is not None \
                    else f.stat().st_mtime
            except (OSError, TypeError, ValueError):
                continue
            items.append((ts, f))
        items.sort(key=lambda x: (x[0], x[1].name))
        return items

    def poll_once(self, handler: Callable[[str, dict], dict], max_requests: int = 5) -> int:
        """Bekleyen istekleri created_ts sırasıyla işle; işlenen istek sayısı."""
        from .remote_ops import RemoteOpError
        n = 0
        for _ts, f in self._pending():
            if n >= max_requests:
                break
            claimed = self.kanal / "islenen" / f.name
            try:
                claimed.parent.mkdir(parents=True, exist_ok=True)
                fsutil.retry_on_lock(os.replace, f, claimed, attempts=3)
            except OSError:
                continue            # istemci geri çekmiş ya da başka bir okuyucu almış
            t0 = time.time()
            req = _read_json(claimed) or {}
            rid = f.stem            # yanıt yolu dosya adından türetilir (istek içeriğindeki "id" yol kaçıramaz)
            result, error = None, None
            if req.get("api") != API:
                error = RemoteOpError(f"Protokol sürümü uyuşmuyor (istek {req.get('api')!r}, köprü {API})",
                                      "invalid").to_dict()
            elif float(req.get("deadline_ts") or 0) < time.time():
                error = RemoteOpError("İstek süresi doldu; uygulanmadı", "expired",
                                      {"claimed": True}).to_dict()
            else:
                action = req.get("action")
                args = req.get("args") or {}
                try:
                    if not isinstance(action, str) or not isinstance(args, dict):
                        raise RemoteOpError("Geçersiz istek: action metin, args sözlük olmalı", "invalid")
                    r = handler(action, args)
                    result = r if isinstance(r, dict) else {"value": r}
                except RemoteOpError as exc:
                    error = exc.to_dict()
                except Exception as exc:  # noqa: BLE001
                    error = RemoteOpError(f"Beklenmeyen hata: {type(exc).__name__}", "internal",
                                          {"error": str(exc)}).to_dict()
            resp = {"api": API, "id": rid, "ok": error is None, "result": result, "error": error,
                    "elapsed_ms": int((time.time() - t0) * 1000),
                    "project_path": self.info.get("project_path"), "busy": bool(self.info.get("busy", False))}
            try:
                _write_json(self.kanal / "yanit" / f"{rid}.json", resp)
            except (OSError, TypeError, ValueError):
                try:
                    resp.update(ok=False, result=None, error=RemoteOpError(
                        "Yanıt yazılamadı (serileştirme)", "internal").to_dict())
                    _write_json(self.kanal / "yanit" / f"{rid}.json", resp)
                except OSError:
                    pass
            _unlink(claimed)
            n += 1
        return n

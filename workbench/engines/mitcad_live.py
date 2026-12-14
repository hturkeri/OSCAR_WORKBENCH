"""Workbench'in açtığı MitCad penceresiyle canlı bağlantı (MitCad'in yerel MCP dinleyicisi).

MitCad masaüstü uygulaması açılışta yalnız 127.0.0.1'e bağlanan bir MCP dinleyicisi başlatır ve kullanıcıya özel bir
keşif kaydı yazar (``bilesenler/mitcad/docs/mcp.md`` > *Connect to the open desktop document*)::

    <keşif dizini>/<instance>.json = {"protocol": 1, "host": "127.0.0.1", "instance", "pid", "port", "token"}

Keşif dizini: ``MITCAD_MCP_DISCOVERY_DIR`` ya da Windows'ta ``%LOCALAPPDATA%\\cache\\Mitcad\\mcp``, Linux'ta
``~/.cache/Mitcad/mcp``, macOS'ta ``~/Library/Caches/Mitcad/mcp``. Bağlantı: TCP'ye ``{"mitcadAuth": token}`` satırı,
cevap ``{"authenticated": true}``; sonra satır satır JSON-RPC (MCP ``initialize``, ``notifications/initialized``,
``tools/call``).

Workbench bu bağlantıyla yalnız şunları yapar:

* ``document_list``: pencerede hangi tasarımın açık olduğunu (yolu, kaydedilmemiş değişikliği) okur;
* ``document_save`` + ``path``: kullanıcının MitCad'de içe aktardığı (henüz hiç kaydedilmemiş, ör. STEP'ten açılmış)
  tasarımı hücre klasörüne kaydeder (MitCad'e ``--mcp-folder <hücre klasörü>`` verildiği için yalnız oraya yazabilir).

Bağlantı kurulamazsa (eski MitCad, dinleyici kapalı ``--no-mcp``, pencere kapalı) her şey eskisi gibi çalışır:
hücre yalnız kendi belgesindeki Ctrl+S kayıtlarını izler.
"""
from __future__ import annotations

import json
import os
import socket
import sys
import time
from pathlib import Path

CLIENT_NAME = "MiHAD Workbench"
CLIENT_VERSION = "1.0"
PROTOCOL_VERSION = "2025-11-25"
TIMEOUT = 1.5                    # s; Workbench arayüz iş parçacığında çağrılır, kısa tutulur
MAX_LINE = 8 * 1024 * 1024


class LiveError(RuntimeError):
    """Canlı MitCad bağlantısı kurulamadı ya da araç reddetti."""


def discovery_dir() -> Path:
    env = os.environ.get("MITCAD_MCP_DISCOVERY_DIR", "").strip()
    if env:
        return Path(env)
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "cache" / "Mitcad" / "mcp"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "Mitcad" / "mcp"
    base = os.environ.get("XDG_CACHE_HOME") or str(Path.home() / ".cache")
    return Path(base) / "Mitcad" / "mcp"


def records(directory: str | os.PathLike | None = None) -> list[dict]:
    """Keşif kayıtları (en yeni önce). Bozuk / eksik kayıtlar atlanır."""
    d = Path(directory) if directory else discovery_dir()
    out = []
    try:
        entries = list(d.glob("*.json"))
    except OSError:
        return []
    for p in entries:
        try:
            if p.is_symlink() or p.stat().st_size > 16384:
                continue
            rec = json.loads(p.read_text(encoding="utf-8"))
            mtime = p.stat().st_mtime
        except (OSError, ValueError):
            continue
        if not isinstance(rec, dict) or not rec.get("token") or not isinstance(rec.get("port"), int):
            continue
        rec["_mtime"] = mtime
        out.append(rec)
    out.sort(key=lambda r: r.get("_mtime", 0.0), reverse=True)
    return out


def _norm(p) -> str:
    try:
        return os.path.normcase(os.path.realpath(str(p)))
    except (OSError, ValueError):
        return os.path.normcase(str(p))


def same_path(a, b) -> bool:
    return bool(a) and bool(b) and _norm(a) == _norm(b)


class LiveClient:
    """Bir MitCad penceresine kimliği doğrulanmış MCP bağlantısı."""

    def __init__(self, record: dict, timeout: float = TIMEOUT):
        self.record = record
        self.timeout = timeout
        self.pid = record.get("pid")
        self._sock: socket.socket | None = None
        self._buf = b""
        self._id = 0

    # ------------------------------------------------------------------ satır protokolü
    def _send(self, obj: dict) -> None:
        assert self._sock is not None
        self._sock.sendall(json.dumps(obj, separators=(",", ":")).encode("utf-8") + b"\n")

    def _readline(self, deadline: float) -> dict:
        assert self._sock is not None
        while b"\n" not in self._buf:
            left = deadline - time.monotonic()
            if left <= 0:
                raise LiveError("MitCad yanıt vermedi (zaman aşımı)")
            self._sock.settimeout(left)
            try:
                chunk = self._sock.recv(65536)
            except socket.timeout as exc:
                raise LiveError("MitCad yanıt vermedi (zaman aşımı)") from exc
            except OSError as exc:
                raise LiveError(f"MitCad bağlantısı koptu: {exc}") from exc
            if not chunk:
                raise LiveError("MitCad bağlantıyı kapattı")
            self._buf += chunk
            if len(self._buf) > MAX_LINE:
                raise LiveError("MitCad yanıtı çok büyük")
        line, self._buf = self._buf.split(b"\n", 1)
        try:
            msg = json.loads(line.decode("utf-8"))
        except ValueError as exc:
            raise LiveError("MitCad yanıtı JSON değil") from exc
        if not isinstance(msg, dict):
            raise LiveError("MitCad yanıtı nesne değil")
        return msg

    def _request(self, method: str, params: dict) -> dict:
        self._id += 1
        rid = f"wb-{self._id}"
        self._send({"jsonrpc": "2.0", "id": rid, "method": method, "params": params})
        deadline = time.monotonic() + self.timeout
        while True:
            msg = self._readline(deadline)
            if msg.get("id") != rid:          # bildirimler (kaynak güncellemesi vb.) atlanır
                continue
            if "error" in msg:
                err = msg.get("error") or {}
                raise LiveError(str(err.get("message") or err))
            return msg.get("result") or {}

    # ------------------------------------------------------------------ oturum
    def connect(self) -> "LiveClient":
        host = str(self.record.get("host") or "127.0.0.1")
        if host not in ("127.0.0.1", "localhost", "::1"):
            raise LiveError(f"MitCad dinleyicisi yerel değil: {host}")
        try:
            self._sock = socket.create_connection((host, int(self.record["port"])), timeout=self.timeout)
        except OSError as exc:
            raise LiveError(f"MitCad dinleyicisine bağlanılamadı: {exc}") from exc
        try:
            self._send({"mitcadAuth": str(self.record["token"])})
            auth = self._readline(time.monotonic() + self.timeout)
            if auth.get("authenticated") is not True:
                raise LiveError("MitCad kimlik doğrulaması reddedildi" + (f": {auth['error']}" if auth.get("error") else ""))
            self._request("initialize", {"protocolVersion": PROTOCOL_VERSION, "capabilities": {},
                                         "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION}})
            self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
        except Exception:
            self.close()
            raise
        return self

    def close(self) -> None:
        if self._sock is not None:
            try:
                self._sock.close()
            except OSError:
                pass
        self._sock = None
        self._buf = b""

    @property
    def connected(self) -> bool:
        return self._sock is not None

    def call(self, name: str, arguments: dict | None = None) -> dict:
        """MCP aracı; dönen: structuredContent (ya da ilk metin bloğunun JSON'u). isError -> LiveError."""
        if self._sock is None:
            raise LiveError("MitCad'e bağlı değil")
        try:
            res = self._request("tools/call", {"name": name, "arguments": dict(arguments or {})})
        except LiveError:
            self.close()
            raise
        value = res.get("structuredContent")
        if not isinstance(value, dict):
            value = {}
            for block in res.get("content") or []:
                if isinstance(block, dict) and block.get("type") == "text":
                    try:
                        value = json.loads(block.get("text") or "{}")
                    except ValueError:
                        value = {"text": block.get("text")}
                    break
        if res.get("isError"):
            raise LiveError(str((value or {}).get("error") or value or "MitCad isteği reddetti"))
        return value if isinstance(value, dict) else {"value": value}

    def documents(self) -> tuple[list[dict], list[str]]:
        """(açık belgeler, ajanların kullanabileceği klasörler) — document_list."""
        v = self.call("document_list")
        docs = [d for d in (v.get("documents") or []) if isinstance(d, dict)]
        folders = [str(f) for f in (v.get("folders") or []) if f]
        return docs, folders


def connect_instance(pid: int | None = None, folder: str | os.PathLike | None = None,
                     directory: str | os.PathLike | None = None, timeout: float = TIMEOUT) -> LiveClient | None:
    """Workbench'in açtığı MitCad penceresine bağlan: önce süreç kimliği (pid) tutan kayıt, yoksa ajan klasörleri
    arasında `folder` (hücre klasörü, ``--mcp-folder``) olan pencere. Bulunamazsa None."""
    recs = records(directory)
    if pid:
        exact = [r for r in recs if r.get("pid") == pid]
        for r in exact:
            try:
                return LiveClient(r, timeout).connect()
            except LiveError:
                continue
    if folder is None:
        return None
    for r in recs:
        if pid and r.get("pid") == pid:
            continue
        try:
            c = LiveClient(r, timeout).connect()
        except LiveError:
            continue
        try:
            _docs, folders = c.documents()
        except LiveError:
            c.close()
            continue
        if any(same_path(f, folder) for f in folders):
            return c
        c.close()
    return None


def pick_document(docs: list[dict]) -> dict | None:
    """Kullanıcının üzerinde çalıştığı belge: etkin pencere, yoksa tek belge."""
    active = [d for d in docs if d.get("active")]
    if active:
        return active[0]
    return docs[0] if len(docs) == 1 else None


def document_modified(doc: dict) -> bool:
    st = doc.get("state")
    return bool(isinstance(st, dict) and st.get("modified"))

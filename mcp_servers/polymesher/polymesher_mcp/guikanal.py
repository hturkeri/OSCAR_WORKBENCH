"""open_gui ile açılmış polyMesher arayüzünün dosya tabanlı komut kanalı (istemci tarafı; yalnız standart kütüphane).

Protokol (gui_launcher.py): <state_dir>/gui/aktif.json -> {pid, kanal}; istek <kanal>/istek.json {id, action, ...},
yanıt <kanal>/yanit.json {id, ok, result | error}.
"""
from __future__ import annotations

import json
import os
import time
import uuid
from pathlib import Path
from typing import Any, Optional

from . import procutil
from .errors import PmMcpError


def active(state_dir: Path) -> Optional[dict]:
    """Canlı bir MCP arayüzü varsa {pid, kanal}; yoksa None."""
    try:
        info = json.loads((Path(state_dir) / "gui" / "aktif.json").read_text(encoding="utf-8"))
        pid, kanal = int(info["pid"]), Path(info["kanal"])
    except Exception:  # noqa: BLE001
        return None
    if not procutil.pid_alive(pid) or not kanal.is_dir():
        return None
    return {"pid": pid, "kanal": kanal}


def request(state_dir: Path, req: dict, timeout: float = 10.0) -> tuple[int, dict]:
    info = active(state_dir)
    if info is None:
        raise PmMcpError("MCP ile açılmış canlı bir polyMesher arayüzü yok. Önce open_gui çağırın.", code="not_found")
    kanal = info["kanal"]
    rid = uuid.uuid4().hex
    yanit = kanal / "yanit.json"
    try:
        yanit.unlink()
    except FileNotFoundError:
        pass
    tmp = kanal / "istek.json.tmp"
    tmp.write_text(json.dumps({"id": rid, **req}), encoding="utf-8")
    os.replace(tmp, kanal / "istek.json")
    deadline = time.monotonic() + max(1.0, timeout)
    while time.monotonic() < deadline:
        try:
            r = json.loads(yanit.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            time.sleep(0.2)
            continue
        if r.get("id") != rid:
            time.sleep(0.2)
            continue
        if not r.get("ok"):
            raise PmMcpError(f"Arayüz komutu başarısız: {r.get('error')}", code="invalid")
        return info["pid"], (r.get("result") or {})
    raise PmMcpError("Arayüz zamanında yanıt vermedi (meşgul olabilir). Biraz sonra tekrar deneyin.", code="io_error")


def request_patient(state_dir: Path, req: dict, timeout: float = 60.0, total: float = 900.0) -> tuple[int, dict]:
    """request() gibi; ama arayüz yaşadığı sürece gecikmeyi hata saymaz (yoğun log akışında arayüzün olay döngüsü
    komut kanalına birkaç saniye geç bakabilir).  Arayüz kapanırsa ya da `total` aşılırsa hata verir."""
    end = time.monotonic() + total
    last: Optional[PmMcpError] = None
    while time.monotonic() < end:
        try:
            return request(state_dir, req, timeout)
        except PmMcpError as exc:
            if exc.code != "io_error":
                raise
            last = exc
            if active(state_dir) is None:
                raise
    raise last or PmMcpError("Arayüz yanıt vermedi.", code="io_error")


def wait_idle(state_dir: Path, timeout: float, poll: float = 1.0, need_geometry: bool = False) -> dict:
    """Arayüz boşalana (ve istenirse geometri yüklenene) kadar bekle; son durumu döndür."""
    end = time.monotonic() + timeout
    time.sleep(0.5)
    res: dict[str, Any] = {}
    while time.monotonic() < end:
        _, res = request_patient(state_dir, {"action": "status", "lines": 5}, 30.0, max(60.0, timeout))
        if not res.get("busy") and (not need_geometry or res.get("geometry_loaded")):
            return res
        time.sleep(poll)
    raise PmMcpError(f"Arayüz {timeout:.0f} sn içinde boşalmadı.", code="io_error")


def console(state_dir: Path, text: str) -> None:
    """Arayüz konsoluna bir satır yaz (eski başlatıcı desteklemiyorsa sessizce geç)."""
    try:
        request(state_dir, {"action": "log", "text": text}, 5.0)
    except PmMcpError:
        pass

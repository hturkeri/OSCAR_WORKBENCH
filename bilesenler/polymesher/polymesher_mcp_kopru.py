"""polyMesher canlı MCP köprüsü (stdio). MitCad'in `mitcad-cli mcp --connect` köprüsüyle aynı mimari.

Kullanım:
  python polymesher_mcp_kopru.py --connect            # açık polyMesher penceresine bağlan (en son etkinleşen)
  python polymesher_mcp_kopru.py --connect --instance ID
  python polymesher_mcp_kopru.py --list-instances     # {"instances": [...]} (jeton yazılmaz)

stdout yalnız JSON-RPC içindir; bilgi iletileri stderr'e yazılır. Pencere yokken köprü initialize ve tools/list'i
kendisi yanıtlar, araç çağrılarına "polyMesher açık değil" der; pencere açılınca (2 sn'de bir ve her araç çağrısında
aranır) istemcinin initialize'ını köprü kimlikleriyle (polymesher-bridge-N) yeniden gönderip bağlanır.
"""
from __future__ import annotations

import argparse
import json
import os
import socket
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pmgui import mcp_live_araclar as cat  # noqa: E402

NOT_RUNNING = "polyMesher açık değil: polyMesher penceresini (MiHAD Workbench'ten ya da doğrudan) açın ve tekrar deneyin"
CUT = "polyMesher bağlantısı bu çağrı sırasında kesildi: pencereyi kontrol edip tekrar deneyin"


def log(*a):
    print("[polymesher-kopru]", *a, file=sys.stderr, flush=True)


def probe(rec: dict, timeout: float):
    """Kaydın jetonu portunda kimlik doğruluyorsa açık soket ve yanıt; değilse None."""
    try:
        s = socket.create_connection((rec.get("host") or "127.0.0.1", int(rec["port"])), timeout=timeout)
        s.settimeout(timeout)
        s.sendall((json.dumps({cat.AUTH_KEY: rec.get("token", ""), "client": "polymesher-kopru"}) + "\n").encode())
        buf = b""
        while b"\n" not in buf:
            chunk = s.recv(4096)
            if not chunk:
                raise OSError("kapandı")
            buf += chunk
        line, rest = buf.split(b"\n", 1)
        ans = json.loads(line.decode("utf-8"))
        if not ans.get("authenticated"):
            s.close()
            return None
        s.settimeout(None)
        return s, ans, rest
    except Exception:  # noqa: BLE001
        return None


def live_records(timeout: float, instance: str | None = None):
    recs = []
    for r in cat.read_records():
        if instance and r.get("instance") != instance:
            continue
        try:
            alive = cat.pid_alive(int(r.get("pid") or 0))
        except Exception:  # noqa: BLE001
            alive = False
        if not alive:
            try:
                os.remove(r["_path"])
            except OSError:
                pass
            continue
        recs.append(r)
    if not recs:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(recs))) as ex:
        res = list(ex.map(lambda r: (r, probe(r, timeout)), recs))
    return [(r, p) for r, p in res if p is not None]


class Bridge:
    def __init__(self, instance=None):
        self.instance = instance
        self.out_lock = threading.Lock()
        self.sock = None
        self.rec = None
        self.lock = threading.RLock()
        self.init_msg = None
        self.initialized_sent = False
        self.bridge_ids = set()
        self.n = 0
        self.inflight = {}                    # istemci id -> True (pencerede bekleyen istek)
        self.last_try = 0.0

    def emit(self, obj):
        with self.out_lock:
            sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
            sys.stdout.flush()

    # ---------------------------------------------------------------- bağlantı
    def connect(self, quiet=False) -> bool:
        with self.lock:
            if self.sock is not None:
                return True
            self.last_try = time.monotonic()
            live = live_records(5.0, self.instance)
            if not live:
                return False
            live.sort(key=lambda x: int(x[0].get("activated_ms") or 0), reverse=True)
            (rec, (s, ans, rest)) = live[0]
            for _r, (s2, _a, _x) in live[1:]:
                s2.close()
            self.sock, self.rec = s, rec
            others = [r.get("title") for r, _ in live[1:]]
            log(f"bağlandı: {rec.get('title')!r} (örnek {rec.get('instance')}, pid {rec.get('pid')})"
                + (f"; diğer pencereler: {others}" if others else ""))
            threading.Thread(target=self.reader, args=(s, rest), daemon=True).start()
            if self.init_msg is not None:
                self.n += 1
                bid = f"polymesher-bridge-{self.n}"
                self.bridge_ids.add(bid)
                self._send(dict(self.init_msg, id=bid))
                if self.initialized_sent:
                    self._send({"jsonrpc": "2.0", "method": "notifications/initialized"})
            return True

    def _send(self, obj):
        data = (json.dumps(obj, ensure_ascii=False) + "\n").encode("utf-8")
        self.sock.sendall(data)

    def reader(self, s, rest):
        buf = rest
        try:
            while True:
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    if not line.strip():
                        continue
                    try:
                        msg = json.loads(line.decode("utf-8"))
                    except Exception:  # noqa: BLE001
                        continue
                    mid = msg.get("id")
                    if mid in self.bridge_ids:
                        self.bridge_ids.discard(mid)
                        continue
                    self.inflight.pop(mid, None)
                    self.emit(msg)
                chunk = s.recv(65536)
                if not chunk:
                    break
                buf += chunk
        except OSError:
            pass
        with self.lock:
            if self.sock is s:
                self.sock = None
                log("pencere bağlantısı kapandı; yeniden aranacak")
                for mid in list(self.inflight):
                    self.emit({"jsonrpc": "2.0", "id": mid,
                               "result": {"content": [{"type": "text", "text": CUT}], "isError": True}})
                self.inflight.clear()

    # ---------------------------------------------------------------- yerel yanıtlar
    def local(self, msg):
        mid, method = msg.get("id"), msg.get("method")
        if mid is None:
            return
        if method == "initialize":
            res = {"protocolVersion": cat.PROTOCOL_VERSION, "capabilities": {"tools": {"listChanged": False}},
                   "serverInfo": {"name": cat.SERVER_NAME, "version": cat.SERVER_VERSION},
                   "instructions": cat.INSTRUCTIONS}
        elif method == "ping":
            res = {}
        elif method == "tools/list":
            res = {"tools": cat.TOOLS}
        elif method == "resources/list":
            res = {"resources": []}
        elif method == "resources/templates/list":
            res = {"resourceTemplates": []}
        elif method == "prompts/list":
            res = {"prompts": []}
        elif method == "tools/call":
            res = {"content": [{"type": "text", "text": NOT_RUNNING}], "isError": True}
        else:
            self.emit({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"no method {method}"}})
            return
        self.emit({"jsonrpc": "2.0", "id": mid, "result": res})

    # ---------------------------------------------------------------- ana döngü
    def watcher(self):
        while True:
            time.sleep(2.0)
            if self.sock is None and self.init_msg is not None:
                try:
                    self.connect(quiet=True)
                except Exception as exc:  # noqa: BLE001
                    log("arama hatası:", exc)

    def run(self):
        threading.Thread(target=self.watcher, daemon=True).start()
        for raw in sys.stdin:
            raw = raw.strip()
            if not raw:
                continue
            try:
                msg = json.loads(raw)
            except Exception:  # noqa: BLE001
                self.emit({"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}})
                continue
            method = msg.get("method")
            if method == "initialize":
                self.init_msg = {k: v for k, v in msg.items() if k != "id"}
            elif method == "notifications/initialized":
                self.initialized_sent = True
            if self.sock is None and (method == "tools/call" or method == "initialize"):
                try:
                    self.connect()
                except Exception as exc:  # noqa: BLE001
                    log("bağlanılamadı:", exc)
            if method == "initialize" and self.sock is not None:
                # pencere de initialize'ı görsün ama istemciye köprünün (aynı) yanıtı gitsin: ikisi de aynı katalog
                pass
            with self.lock:
                s = self.sock
            if s is None:
                self.local(msg)
                continue
            try:
                if msg.get("id") is not None and method is not None:
                    self.inflight[msg["id"]] = True
                self._send(msg)
            except OSError:
                with self.lock:
                    self.sock = None
                self.inflight.pop(msg.get("id"), None)
                self.local(msg)
        log("girdi bitti; köprü kapanıyor")


def main(argv=None):
    ap = argparse.ArgumentParser(description="polyMesher canlı MCP köprüsü")
    ap.add_argument("--connect", action="store_true")
    ap.add_argument("--instance")
    ap.add_argument("--list-instances", action="store_true")
    a = ap.parse_args(argv)
    if a.list_instances:
        inst = []
        for r, p in live_records(0.5):
            p[0].close()
            inst.append({k: r.get(k) for k in ("instance", "pid", "host", "port", "title", "project", "activated_ms")})
        print(json.dumps({"instances": inst}, ensure_ascii=False))
        return 0
    try:
        sys.stdout.reconfigure(encoding="utf-8")
        sys.stdin.reconfigure(encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass
    Bridge(a.instance).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())

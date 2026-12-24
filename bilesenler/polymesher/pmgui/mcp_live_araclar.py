"""polyMesher canlı MCP: araç kataloğu, sunucu yönergeleri ve keşif kayıtları (Qt'siz; köprü de kullanır).

Mimari MitCad'inkiyle aynıdır (bilesenler/mitcad/docs/mcp.md, "Connect to the open desktop document"):
- Açık her polyMesher penceresi 127.0.0.1'de kendiliğinden bir MCP dinleyicisi açar (port işletim sisteminden),
  kullanıcıya özel bir keşif kaydı yazar: {instance, pid, host, port, token, activated_ms, title, project}.
- İstemci (Claude) stdio köprüsünü çalıştırır (`polymesher_mcp_kopru.py --connect`). Köprü canlı kayıtları yoklar,
  jetonla kimlik doğrular, en son etkinleşen pencereyi seçer ve MCP JSON-RPC iletilerini aynen iletir.
- Pencere yokken köprü istemciyi kendisi yanıtlar (initialize, tools/list; araç çağrılarına "polyMesher açık değil").
- Araçlar pencerenin Qt iş parçacığında çalışır: değişiklikler arayüzde anında görünür, settings_undo ile geri alınır.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "polymesher-canli"
SERVER_VERSION = "1.0.0"
AUTH_KEY = "pmAuth"

TASK_NAMES = ["import", "zones", "periodic", "local", "surface", "layers", "volume"]

INSTRUCTIONS = (
    "Açık polyMesher (MiHAD Mesher) penceresine canlı bağlantı. Değişiklikler pencerede anında görünür.\n"
    "Akış: ui_state ile durumu okuyun -> project_get ile ayarları görün -> settings_set ile değiştirin "
    "(geri almak için settings_undo) -> generate ile yüzey/hacim ağını başlatın -> job_wait ile bekleyin -> "
    "ui_screenshot ile görüntüye bakın. Kullanıcı onay istemişse generate'i onaysız çağırmayın. "
    "settings_set varsayılan olarak projeyi kaydeder; pencere MiHAD Workbench'ten açıldıysa hücre ayarları "
    "da güncellenir."
)

_TASK_PROP = {"type": "string", "enum": TASK_NAMES, "description": "İş akışı görevi"}

TOOLS = [
    {"name": "ui_state",
     "description": "Pencerenin durumu: görev durumları (yeşil tik = done), seçili görev, meşgul mü, çalışan iş, proje "
                    "ve geometri yolu, yüklü geometri (yüz/hacim sayısı), konsolun sonu, son hata, geri alma derinliği.",
     "inputSchema": {"type": "object", "properties": {
         "lines": {"type": "integer", "minimum": 0, "maximum": 400, "default": 30,
                   "description": "Konsolun son kaç satırı"}}}},
    {"name": "project_get",
     "description": "Projenin ayarları: sizing (global yüzey boyutları), local (yerel yüz boyutları ve BOI'ler), zones "
                    "(ad, tür, yüz sayısı; faces=true ile numaralar), periodics, layers, volume, iş akışı durumları ve "
                    "hacimler (BOI için gövde numaraları).",
     "inputSchema": {"type": "object", "properties": {
         "faces": {"type": "boolean", "default": False, "description": "Zone yüz numaralarını da ver"}}}},
    {"name": "settings_set",
     "description": "Ayarları canlı değiştirir; paneller anında güncellenir. sizing / layers / volume nesneleri "
                    "birleştirilir (yalnız verilen anahtarlar); local / zones / periodics listeleri tümüyle değiştirilir. "
                    "Etkilenen sonuçlar (yüzey/hacim ağı) 'eski' sayılır. save=true (varsayılan) projeyi kaydeder. "
                    "Bir geri alma adımıdır (settings_undo).",
     "inputSchema": {"type": "object", "properties": {
         "sizing": {"type": "object", "description": "ör. {\"minSize\": 0.1, \"maxSize\": 2, \"growth\": 1.15, "
                                                      "\"curvAngle\": 18, \"narrowFaceCells\": 2}"},
         "layers": {"type": "object"}, "volume": {"type": "object"},
         "local": {"type": "array", "items": {"type": "object"},
                   "description": "{kind: face, zone, size} | {kind: boi, source: volume, body, size} | "
                                  "{kind: boi, source: box, box: [x0,y0,z0,x1,y1,z1], size} | {kind: body, body, size}"},
         "zones": {"type": "array", "items": {"type": "object"}, "description": "{name, type, faces: [int]}"},
         "periodics": {"type": "array", "items": {"type": "object"},
                       "description": "{a, b, kind: rotational|translational, origin, axis, angle (derece), shift, n}"},
         "save": {"type": "boolean", "default": True},
         "label": {"type": "string", "description": "Geri alma adımının adı"}}}},
    {"name": "settings_undo",
     "description": "Son settings_set adımını geri alır (ayarlar önceki hâline döner, paneller güncellenir).",
     "inputSchema": {"type": "object", "properties": {"save": {"type": "boolean", "default": True}}}},
    {"name": "task_select",
     "description": "İş akışı ağacında bir görevi seçer (paneli gösterir).",
     "inputSchema": {"type": "object", "properties": {"task": _TASK_PROP}, "required": ["task"]}},
    {"name": "controls_list",
     "description": "Bir görevin (ya da görünen) düğmeleri ve eylemleri: yazı, erişilebilir ad, etkin mi, ipucu.",
     "inputSchema": {"type": "object", "properties": {"task": _TASK_PROP}}},
    {"name": "control_click",
     "description": "Bir düğmeye ya da eyleme basar (yazısı, erişilebilir adı ya da eylem anahtarıyla). Konsola düşen yeni "
                    "satırları ve açılan hata iletisini döndürür.",
     "inputSchema": {"type": "object", "properties": {"target": {"type": "string"}, "task": _TASK_PROP},
                     "required": ["target"]}},
    {"name": "generate",
     "description": "Arayüzün kendi düğmesiyle aynı işi başlatır: kind=surface (Yüzey Ağını Üret) ya da volume (Hacim "
                    "Ağını Üret). İlerleme pencerede görünür; bitişi job_wait ile bekleyin.",
     "inputSchema": {"type": "object", "properties": {"kind": {"type": "string", "enum": ["surface", "volume"]}},
                     "required": ["kind"]}},
    {"name": "job_wait",
     "description": "Çalışan işin bitmesini bekler (en çok wait_sec saniye) ve durumu döndürür; finished=false ise "
                    "yeniden çağırın.",
     "inputSchema": {"type": "object", "properties": {
         "wait_sec": {"type": "number", "minimum": 0, "maximum": 50, "default": 40},
         "lines": {"type": "integer", "default": 40}}}},
    {"name": "job_cancel", "description": "Çalışan işi iptal eder.",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "project_save", "description": "Projeyi kaydeder (Kaydet ile aynı).",
     "inputSchema": {"type": "object", "properties": {}}},
    {"name": "ui_screenshot",
     "description": "Pencerenin (target=window) ya da 3B görünümün (target=view) görüntüsü (PNG/JPEG).",
     "inputSchema": {"type": "object", "properties": {
         "target": {"type": "string", "enum": ["window", "view"], "default": "view"},
         "max_size": {"type": "integer", "minimum": 64, "maximum": 2560, "default": 1280},
         "format": {"type": "string", "enum": ["png", "jpeg"], "default": "jpeg"}}}},
    {"name": "view_camera",
     "description": "3B görünümü ayarlar: fit (tümünü sığdır) ya da hazır yön (iso, +x, -x, +y, -y, +z, -z).",
     "inputSchema": {"type": "object", "properties": {
         "view": {"type": "string", "enum": ["fit", "iso", "+x", "-x", "+y", "-y", "+z", "-z"], "default": "fit"}}}},
    {"name": "display_mode",
     "description": "3B görünümde ne gösterileceği: cad (geometri), surface (yüzey ağı), volume (hacim ağı).",
     "inputSchema": {"type": "object", "properties": {
         "mode": {"type": "string", "enum": ["cad", "surface", "volume"]}}, "required": ["mode"]}},
]

TOOL_NAMES = {t["name"] for t in TOOLS}


def discovery_dir() -> Path:
    """Kullanıcıya özel keşif klasörü (MitCad: GenericCacheLocation/Mitcad/mcp)."""
    env = os.environ.get("POLYMESHER_MCP_DISCOVERY_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return Path(base) / "cache" / "polyMesher" / "mcp"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "polyMesher" / "mcp"
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "polyMesher" / "mcp"


def read_records() -> list[dict]:
    out = []
    d = discovery_dir()
    if not d.is_dir():
        return out
    for p in d.glob("*.json"):
        try:
            r = json.loads(p.read_text(encoding="utf-8"))
            r["_path"] = str(p)
            out.append(r)
        except Exception:  # noqa: BLE001 - yarım yazılmış / bozuk kayıt
            continue
    return out


def pid_alive(pid: int) -> bool:
    """Süreç çalışıyor mu (Windows'ta os.kill kullanılmaz: sinyal 0 bile süreci sonlandırır)."""
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        k32 = ctypes.windll.kernel32
        h = k32.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return ctypes.GetLastError() == 5            # erişim yok = süreç var
        try:
            code = ctypes.c_ulong()
            ok = k32.GetExitCodeProcess(h, ctypes.byref(code))
            return bool(ok) and code.value == 259        # STILL_ACTIVE
        finally:
            k32.CloseHandle(h)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True

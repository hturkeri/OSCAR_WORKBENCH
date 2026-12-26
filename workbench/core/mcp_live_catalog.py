"""MiHAD canlı MCP: araç kataloğu, sunucu yönergeleri ve keşif kayıtları (Qt'siz; stdio köprüsü de kullanır).

Mimari MitCad'in ("Connect to the open desktop document") ve polyMesher canlı MCP'sinin aynısıdır:

- Açık her MiHAD Workbench penceresi 127.0.0.1'de kendiliğinden bir MCP dinleyicisi açar (port işletim sisteminden)
  ve kullanıcıya özel bir keşif kaydı yazar: {instance, pid, host, port, token, activated_ms, title, project}.
- İstemci (Claude, Codex, opencode) stdio köprüsünü çalıştırır (``mcp_servers/mihad_canli/mihad_mcp_kopru.py
  --connect``). Köprü canlı kayıtları yoklar, jetonla kimlik doğrular, en son etkinleşen pencereyi seçer ve MCP
  JSON-RPC iletilerini aynen iletir. Pencere yokken istemciyi kendisi yanıtlar.
- Araçlar pencerenin Qt (GUI) iş parçacığında çalışır: değişiklikler arayüzde anında görünür; şema/ayar
  değişiklikleri MiHAD'in kendi geri al yığınına girer (Ctrl+Z ya da ``undo``).

Şema araçları (add_system, connect, set_parameter, ...) ``workbench.core.remote_ops.ACTIONS``'tan üretilir; Workbench
MCP sunucusunun dosya kipindeki eylemlerle aynı adlar ve argümanlar.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "mihad-canli"
SERVER_VERSION = "1.0.0"
AUTH_KEY = "mihadAuth"

#: remote_ops eylemlerinden araç yapılmayanlar (karşılığı GUI aracıdır)
SCHEMA_SKIP = {"save"}

INSTRUCTIONS = (
    "Açık MiHAD Workbench penceresine canlı bağlantı. Yaptığınız her değişiklik pencerede anında görünür ve MiHAD'in "
    "geri al yığınına girer (kullanıcı Ctrl+Z ile, siz undo ile geri alırsınız).\n"
    "Akış: ui_state (durum) -> project_get (şema, ayarlar, parametreler) -> settings_catalog(cell) (o hücrenin "
    "arayüzdeki tüm ayarları, motor parametreleri, çalıştırma konumu) -> settings_set / run_location_set / "
    "parameters ve design point araçları -> update -> job_wait (finished=true olana dek) -> ui_screenshot.\n"
    "Kullanıcıyı izlemek: ui_watch(since_seq) kullanıcının arayüzde yaptığı değişiklikleri (ayar, seçim, sekme, "
    "hücre durumu, iletişim kutusu, mesaj) olay olarak verir. Program ayarları (Araçlar > Seçenekler, Birimler, HPC "
    "profili): app_options_get / app_options_set. Her düğme ve menü: controls_list / control_click; sağ tık menüsü: "
    "cell_action; açık iletişim kutusu: ui_dialog; herhangi bir alan: widgets_list / widget_set.\n"
    "Kullanıcı onay istemişse update, reset_cell, delete_system ve program ayarlarını onaysız değiştirmeyin. "
    "Proje diske ancak project_save ile yazılır."
)

_REF_CELL = "hücre: uid ('A2'), cid, '<sistem>:<tip>' (ör. 'A:mesh') ya da '<sistem>#<n>'"
_LINES = {"type": "integer", "minimum": 0, "maximum": 400, "default": 30, "description": "Son kaç satır"}
_WAIT = {"type": "number", "minimum": 0, "maximum": 50, "default": 40, "description": "En çok bekleme (sn)"}
_SCOPES = ["menu", "toolbar", "window", "tab", "dialog", "properties", "progress", "cell_menu", "system_menu",
           "link_menu", "params_menu", "background_menu"]
_VIEWS = ["schematic", "parameters", "requirements", "dx", "dx_monitor", "properties", "messages", "progress",
          "toolbox"]


def _t(name: str, desc: str, props: dict | None = None, required: tuple = (), ro: bool = False,
       destructive: bool = False) -> dict:
    d = {"name": name, "description": desc,
         "inputSchema": {"type": "object", "properties": props or {}, **({"required": list(required)} if required
                                                                          else {})},
         "annotations": {"readOnlyHint": ro, "destructiveHint": destructive}}
    return d


GUI_TOOLS = [
    # ------------------------------------------------------------------ gözlem
    _t("ui_state",
       "Pencerenin durumu: başlık, proje, kirli (kaydedilmemiş), meşgul / süren iş ve genel ilerleme, açık sekme, seçim, "
       "açık iletişim kutusu (başlık, metin, düğmeler; varsa şema değiştirilemez), geri al / ileri al, yakınlaştırma, "
       "birim sistemi, ayrık hücre işleri, açık izleme pencereleri, son güncelleme, son hata, Mesajlar'ın sonu ve "
       "canlı yayının son seq'i (ui_watch için).",
       {"lines": _LINES}, ro=True),
    _t("ui_log",
       "Mesajlar paneli satırları (zaman damgalı) ve İlerleme tablosu. level ile süz (info, warning, error), grep ile ara.",
       {"lines": dict(_LINES, default=100), "level": {"type": "string", "enum": ["info", "warning", "error"]},
        "grep": {"type": "string", "description": "satırda geçen metin (büyük/küçük harf duyarsız)"},
        "progress": {"type": "boolean", "default": True, "description": "İlerleme tablosunu da ver"}}, ro=True),
    _t("ui_screenshot",
       "Görüntü (PNG/JPEG): window (tüm pencere), schematic (proje şeması), tab (açık sekme), properties, messages, "
       "progress, toolbox, dialog (açık iletişim kutusu) ya da widget (object_name ile herhangi bir arayüz öğesi).",
       {"target": {"type": "string", "enum": ["window", "schematic", "tab", "properties", "messages", "progress",
                                              "toolbox", "dialog", "widget"], "default": "window"},
        "object_name": {"type": "string", "description": "target=widget için objectName (widgets_list)"},
        "max_size": {"type": "integer", "minimum": 64, "maximum": 2560, "default": 1400},
        "format": {"type": "string", "enum": ["png", "jpeg"], "default": "jpeg"}}, ro=True),
    _t("ui_watch",
       "Kullanıcının (ve ajanların) arayüzde yaptığı değişiklikleri olay olarak verir: since_seq'ten sonraki olaylar "
       "gelene ya da wait_sec dolana dek bekler. Türler: proje, kaydedildi, sekme, secim, iletisim, sema, hucre_durumu, "
       "ayar (yol 'A2.maxSize'), parametre, tasarim_noktasi, is_basladi, is_bitti, mesaj, hata, mcp. Yanıttaki "
       "next_seq'i sonraki çağrıya verin.",
       {"since_seq": {"type": "integer", "minimum": 0, "default": 0},
        "wait_sec": dict(_WAIT, default=20),
        "types": {"type": "array", "items": {"type": "string"}},
        "max_events": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100}}, ro=True),
    # ------------------------------------------------------------------ görünüm
    _t("ui_select",
       "Şemada seçim yapar; Özellikler paneli seçilenin ayrıntısını gösterir. kind: cell, system, link, params ya da "
       "none (seçimi temizle).",
       {"kind": {"type": "string", "enum": ["cell", "system", "link", "params", "none"]},
        "ref": {"type": "string", "description": "hücre / sistem harfi / bağ kimliği"}}, ("kind",)),
    _t("ui_open",
       "Bir görünümü açar ya da öne getirir: schematic, parameters (Parametre Kümesi), requirements (İsterler sekmesi, "
       "cell gerekli), dx / dx_monitor (DOE / optimizasyon sekmesi, cell), properties / messages / progress / toolbox "
       "(yuvalar; visible=false gizler).",
       {"view": {"type": "string", "enum": _VIEWS}, "cell": {"type": "string", "description": _REF_CELL},
        "visible": {"type": "boolean", "default": True}}, ("view",)),
    _t("view_camera",
       "Proje şeması görünümü: fit (sığdır), zoom_in, zoom_out, reset (%100), zoom (factor ile), center (cell ya da "
       "system üzerinde ortala), running (koşan hücreleri ortala ve yakınlaştır).",
       {"action": {"type": "string", "enum": ["fit", "zoom_in", "zoom_out", "reset", "zoom", "center", "running"],
                   "default": "fit"},
        "factor": {"type": "number", "minimum": 0.05, "maximum": 20},
        "ref": {"type": "string", "description": "center için hücre ya da sistem"}}),
    _t("ui_highlight",
       "Kullanıcıya bir şeyi gösterir (rehber adımı gibi): hücreyi / sistemi şemada seçer, ortalar ve çerçeveler; text "
       "durum çubuğunda ve Mesajlar'da 'MCP rehber:' satırı olarak görünür.",
       {"ref": {"type": "string", "description": "hücre ya da sistem"},
        "text": {"type": "string"}, "seconds": {"type": "number", "minimum": 0.5, "maximum": 30, "default": 4}}),
    # ------------------------------------------------------------------ düğmeler / menüler / alanlar
    _t("controls_list",
       "Düğmeler ve eylemler: menu (menü çubuğu, objectName + kısayol + işaretli mi), toolbar, window (görünen "
       "düğmeler), tab (açık sekme), dialog (açık iletişim kutusu), properties, progress; sağ tık menüleri cell_menu / "
       "system_menu / link_menu (ref ile), params_menu, background_menu.",
       {"scope": {"type": "string", "enum": _SCOPES, "default": "menu"},
        "ref": {"type": "string", "description": "sağ tık menüleri için hücre / sistem / bağ"}}, ro=True),
    _t("control_click",
       "Bir düğmeye, menü eylemine ya da sağ tık menü öğesine basar (objectName, yazı ya da erişilebilir adla). "
       "Tıklama olay döngüsünde yapılır; wait_ms sonra durum, Mesajlar'a düşen yeni satırlar ve açılan iletişim kutusu "
       "döner (açılırsa ui_dialog ile yanıtlayın). Çıkış (actQuit) reddedilir.",
       {"target": {"type": "string"}, "scope": {"type": "string", "enum": _SCOPES, "default": "menu"},
        "ref": {"type": "string"},
        "wait_ms": {"type": "integer", "minimum": 0, "maximum": 20000, "default": 500}}, ("target",)),
    _t("cell_action",
       "Hücrenin sağ tık menüsündeki bir öğeyi çalıştırır (Düzenle, Güncelle, Yenile, Sıfırla, Çalıştırma Konumu, "
       "Parametreleri Yönet, Canlı İzle, Ön Ayar Uygula, ...). action verilmezse menüyü listeler.",
       {"cell": {"type": "string", "description": _REF_CELL}, "action": {"type": "string"},
        "wait_ms": {"type": "integer", "minimum": 0, "maximum": 20000, "default": 500}}, ("cell",)),
    _t("widgets_list",
       "Düzenlenebilir alanlar: satır kutusu, sayı kutusu, açılır liste (seçenekleriyle), onay kutusu, radyo düğmesi, "
       "metin alanı, tablo (satır/sütun değerleri), ağaç. root: window, tab, dialog, properties ya da bir objectName.",
       {"root": {"type": "string", "default": "dialog"},
        "editable_only": {"type": "boolean", "default": True},
        "max_items": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 300}}, ro=True),
    _t("widget_set",
       "Bir alanın değerini arayüzden girilmiş gibi değiştirir (sinyaller tetiklenir): metin, sayı, liste öğesi (yazı ya "
       "da sıra), onay (true/false), tablo hücresi (row, col). Özellikler ağacında ayar yolu için settings_set daha "
       "güvenlidir.",
       {"object_name": {"type": "string"}, "value": {},
        "row": {"type": "integer", "minimum": 0}, "col": {"type": "integer", "minimum": 0},
        "root": {"type": "string", "default": "window"}}, ("object_name", "value")),
    _t("ui_dialog",
       "Açık iletişim kutusu (Seçenekler, Çalıştırma Konumu, Parametreleri Yönet, soru kutuları, ...): state (başlık, "
       "metin, alanlar, düğmeler), set (fields: {objectName: değer}), press (button: yazı ya da Ok/Cancel/Yes/No; "
       "önce fields uygulanır). Dosya seçme kutuları da yazı alanına yol yazılarak yanıtlanır.",
       {"action": {"type": "string", "enum": ["state", "set", "press"], "default": "state"},
        "fields": {"type": "object"}, "button": {"type": "string"},
        "wait_ms": {"type": "integer", "minimum": 0, "maximum": 20000, "default": 300}}),
    _t("ui_type",
       "Odaktaki (ya da object_name verilen) alana metin yazar ve/veya tuş gönderir (ör. key='Return', 'Escape', "
       "'Ctrl+Z', 'F5').",
       {"text": {"type": "string"}, "key": {"type": "string"}, "object_name": {"type": "string"}}),
    # ------------------------------------------------------------------ proje / ayarlar
    _t("project_get",
       "Proje: sistemler, hücreler (durum, ayarlar), bağlar, parametreler, tasarım noktaları, kirli mi, yol. detail: "
       "brief | normal | full.",
       {"detail": {"type": "string", "enum": ["brief", "normal", "full"], "default": "normal"},
        "settings": {"type": "boolean", "default": True, "description": "hücre ayarlarını da ver"}}, ro=True),
    _t("settings_catalog",
       "Arayüzdeki tüm ayarlar. cell verilirse: Özellikler panelindeki her ayar yolu (tür, değer), motorun açılabilir "
       "parametreleri (anahtar, birim, değer), çalıştırma konumu (Ağ / Çözüm), hücreye özgü düzenleyiciler (OSCAR "
       "Private kurulum bölümleri ve varsayılanları, Swirler ön ayarları, isterler, MiHAD CFD Çözüm hücresinin "
       "başlangıç alanı kaynağı init_source = auto | self | linked | none). cell verilmezse: program "
       "seçenekleri (Araçlar > Seçenekler), birim sistemleri, HPC profili.",
       {"cell": {"type": "string", "description": _REF_CELL},
        "defaults": {"type": "boolean", "default": True, "description": "bilinen varsayılanları da ver"}}, ro=True),
    _t("settings_set",
       "Hücre ayarlarını Özellikler panelinden girilmiş gibi değiştirir: values = {'yol.alt': değer} (nokta ile iç içe "
       "anahtar; 'boundaries.inlet.velocity'), unset = silinecek yollar, replace=true tüm ayarları values ile değiştirir "
       "(values bu durumda iç içe nesne olabilir). Tek geri al adımıdır; ilgili hücreler 'güncel değil' olur.",
       {"cell": {"type": "string", "description": _REF_CELL}, "values": {"type": "object"},
        "unset": {"type": "array", "items": {"type": "string"}}, "replace": {"type": "boolean", "default": False}},
       ("cell",)),
    _t("run_location_set",
       "Ağ ya da Çözüm hücresinin çalıştırma konumu (sağ tık > Çalıştırma Konumu): run_mode serial | parallel | hpc, "
       "nprocs (Ağ paralelde 0 = tüm çekirdekler; Çözüm paralelde ≥ 2). HPC bağlantı profili app_options_set(hpc=...) "
       "ile.",
       {"cell": {"type": "string", "description": _REF_CELL},
        "run_mode": {"type": "string", "enum": ["serial", "parallel", "hpc"]},
        "nprocs": {"type": "integer", "minimum": 0}}, ("cell", "run_mode")),
    _t("app_options_get",
       "Program ayarları: Araçlar > Seçenekler alanları (bileşen dizinleri, Python yolları, işlemci sayısı, ...), "
       "birim sistemi, 'değerleri proje birimlerinde göster', HPC profili (parolasız), son projeler.", {}, ro=True),
    _t("app_options_set",
       "Program ayarlarını değiştirir ve settings.json'a kaydeder (save=false: yalnız bu oturum). options: Seçenekler "
       "alanları {ad: değer}; extra: ek seçenekler (birleştirilir); units: birim sistemi anahtarı; show_units; hpc: "
       "HPC profili alanları (parola hariç). Proje geri al yığınına girmez: app_options_undo ile geri alınır.",
       {"options": {"type": "object"}, "extra": {"type": "object"}, "units": {"type": "string"},
        "show_units": {"type": "boolean"}, "hpc": {"type": "object"}, "save": {"type": "boolean", "default": True}},
       destructive=True),
    _t("app_options_undo", "Son app_options_set değişikliğini geri alır.",
       {"save": {"type": "boolean", "default": True}}),
    # ------------------------------------------------------------------ güncelleme / işler
    _t("update",
       "Güncelleme başlatır (Proje Güncelle / sistem / hücre / tasarım noktaları). İlerleme pencerede görünür; bitişini "
       "job_wait ile bekleyin.",
       {"scope": {"type": "string", "enum": ["project", "system", "cell", "design_points"], "default": "project"},
        "target": {"type": "string"}, "design_points": {"type": "array", "items": {"type": "string"}},
        "include_dx": {"type": "boolean"}}, destructive=True),
    _t("job_wait",
       "Süren güncellemenin bitmesini bekler (en çok wait_sec) ve durumu döndürür; finished=false ise yeniden çağırın.",
       {"wait_sec": _WAIT, "lines": dict(_LINES, default=20)}, ro=True),
    _t("job_cancel",
       "Süren güncellemeyi durdurur: önce nazik (çözücü yazıp durur); force=true süreç ağacını sonlandırır.",
       {"force": {"type": "boolean", "default": False}}),
    _t("cell_log",
       "Hücrenin ayrık işinin log kuyruğu: source=tool (polyMesher / çözücü logu) ya da engine (olay günlüğü).",
       {"cell": {"type": "string", "description": _REF_CELL}, "lines": dict(_LINES, default=80),
        "source": {"type": "string", "enum": ["tool", "engine"], "default": "tool"}}, ("cell",), ro=True),
    _t("open_cell_tool",
       "Hücrenin bileşen arayüzünü açar: mode=watch (süren işi polyMesher / FoamStudio'da izle), edit (Düzenle), auto.",
       {"cell": {"type": "string", "description": _REF_CELL},
        "mode": {"type": "string", "enum": ["auto", "watch", "edit"], "default": "auto"}}, ("cell",)),
    _t("debug_report",
       "Ağ / Çözüm hücresinin debug raporu (polyMesher_debug.json, OSCAR_debug.json): section=summary (özet ve "
       "bulunan dosyalar), diagnose (hata/uyarı tanısı), md (rapor metni).",
       {"cell": {"type": "string", "description": _REF_CELL},
        "section": {"type": "string", "enum": ["summary", "diagnose", "md"], "default": "summary"}}, ("cell",),
       ro=True),
    # ------------------------------------------------------------------ dosya / geri al
    _t("undo", "Son işlemi geri alır (Ctrl+Z ile aynı).", {}),
    _t("redo", "Geri alınanı ileri alır (Ctrl+Y ile aynı).", {}),
    _t("project_save", "Projeyi kaydeder (path: farklı kaydet).", {"path": {"type": "string"}}),
    _t("project_open", "Proje (.wbpj) ya da arşiv (.wbpz) açar.",
       {"path": {"type": "string"}, "discard_changes": {"type": "boolean", "default": False}}, ("path",),
       destructive=True),
    _t("project_new", "Yeni boş proje.", {"discard_changes": {"type": "boolean", "default": False}},
       destructive=True),
    _t("log_message", "Mesajlar paneline 'MCP: ...' satırı yazar (kullanıcıya not).",
       {"text": {"type": "string"}, "level": {"type": "string", "enum": ["info", "warning", "error"],
                                              "default": "info"}}, ("text",)),
    _t("apply_operations",
       "Atomik toplu şema işlemi (tek geri al adımı; en çok 200). Her öğe {action, args}; action'lar şema araçlarının "
       "adlarıdır; takma ad 'as' ile '$ad'. Önce dry_run=true.",
       {"operations": {"type": "array", "items": {"type": "object"}},
        "atomic": {"type": "boolean", "default": True}, "dry_run": {"type": "boolean", "default": False}},
       ("operations",)),
]


def schema_tools() -> list[dict]:
    """remote_ops eylemlerinden araçlar (dosya kipindeki Workbench MCP eylemleriyle aynı adlar)."""
    from workbench.core import remote_ops
    out = []
    for name, spec in remote_ops.ACTIONS.items():
        if name in SCHEMA_SKIP:
            continue
        args = spec.args or {}
        schema = {"type": "object", "properties": dict(args.get("properties") or {})}
        if args.get("required"):
            schema["required"] = list(args["required"])
        out.append({"name": name, "description": f"[şema] {spec.summary_tr}"
                    + (" Tek geri al adımı; pencerede anında görünür." if spec.mutating else ""),
                    "inputSchema": schema,
                    "annotations": {"readOnlyHint": not spec.mutating and not spec.file_io,
                                    "destructiveHint": name in ("delete_system", "reset_cell", "disconnect")}})
    return out


def all_tools() -> list[dict]:
    try:
        return GUI_TOOLS + schema_tools()
    except Exception:  # noqa: BLE001 - köprü depo dışından çalışıyorsa yalnız GUI araçları
        return list(GUI_TOOLS)


def tool_names() -> set[str]:
    return {t["name"] for t in all_tools()}


def discovery_dir() -> Path:
    """Kullanıcıya özel keşif klasörü (MitCad: GenericCacheLocation/Mitcad/mcp)."""
    env = os.environ.get("MIHAD_MCP_DISCOVERY_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return Path(base) / "cache" / "MiHAD" / "mcp"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "MiHAD" / "mcp"
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "MiHAD" / "mcp"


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
    """Süreç çalışıyor mu (Windows'ta os.kill kullanılmaz: sinyal 0 bile süreci sonlandırabilir)."""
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

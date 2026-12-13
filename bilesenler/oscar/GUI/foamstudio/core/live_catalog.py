"""MiHAD CFD (FoamStudio) canlı MCP: araç kataloğu, yönergeler ve keşif kayıtları (Qt'siz; stdio köprüsü de kullanır).

Mimari MiHAD Workbench'in ``mihad-canli`` ve polyMesher canlı MCP'sinin aynısıdır:

- Açık her MiHAD CFD (FoamStudio) penceresi 127.0.0.1'de kendiliğinden bir MCP dinleyicisi açar (port işletim
  sisteminden) ve kullanıcıya özel bir keşif kaydı yazar: {instance, pid, host, port, token, activated_ms, title, case}.
- İstemci (Claude, Codex, opencode) stdio köprüsünü çalıştırır (``mcp_servers/mihad_cfd_canli/cfd_mcp_kopru.py``).
  Köprü canlı kayıtları yoklar, jetonla kimlik doğrular, en son etkinleşen pencereyi seçer ve MCP JSON-RPC iletilerini
  aynen iletir. Pencere yokken istemciyi kendisi yanıtlar.
- Araçlar pencerenin Qt (GUI) iş parçacığında çalışır: değişiklikler arayüzde anında görünür. Ayar değişiklikleri
  canlı MCP'nin kendi geri al yığınına girer (``undo`` / ``redo``).

Bu dosya yalnız standart kütüphane kullanır; köprü onu dosya yolundan yükler (foamstudio paketi içe aktarılmaz).
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

PROTOCOL_VERSION = "2025-06-18"
SERVER_NAME = "mihad-cfd-canli"
SERVER_VERSION = "1.0.0"
AUTH_KEY = "mihadCfdAuth"

PAGES = ["general", "models", "materials", "cellzones", "boundaries", "reference", "methods", "controls",
         "report-defs", "monitors", "initialization", "activities", "run-calculation", "graphics", "plots",
         "reports", "surfaces"]
RIBBON_TABS = ["Domain", "Physics", "Solution", "Results", "View", "Parallel", "Help"]
EVENT_TYPES = ["vaka", "kirli", "kaydedildi", "sayfa", "sekme", "iletisim", "ayar", "is_basladi", "is_bitti",
               "cozucu", "baslatma", "mesaj", "hata", "mcp"]

INSTRUCTIONS = (
    "Açık MiHAD CFD (FoamStudio, OSCAR çözücü kurulum penceresi) penceresine canlı bağlantı. Yaptığınız her değişiklik "
    "pencerede anında görünür; ayar değişiklikleri undo ile geri alınır.\n"
    "Akış: ui_state (vaka, ağ, çözücü, kirli, iletişim kutusu) -> case_get (sınırlar, malzemeler, çözücü uygulaması, "
    "başlatılmış mı) -> settings_catalog(section) (alanlar, türler, seçenekler) -> settings_get / settings_set "
    "(yol sözdizimi: general.time, models.viscous.model, boundaries[inlet].vel_mag, run.cores) -> check_case -> "
    "case_write -> initialize -> calculate -> job_wait (finished=true olana dek) -> ui_screenshot.\n"
    "Kullanıcıyı izlemek: ui_watch(since_seq) kullanıcının arayüzde yaptığı değişiklikleri (ayar yolu eski -> yeni, "
    "sayfa, iletişim kutusu, iş, konsol satırı) olay olarak verir. Her şerit (ribbon) düğmesi ve File menüsü: "
    "controls_list / control_click; açık iletişim kutusu: ui_dialog; herhangi bir alan: widgets_list / widget_set; "
    "model ağacı (Outline) öğesi ve iletişim kutuları (Viscous, Species, sınır koşulu ...): outline_open.\n"
    "initialize mevcut çözümü (zaman klasörleri > 0) siler, calculate çözücüyü başlatır: kullanıcı onayı olmadan "
    "çağırmayın. Vaka diske case_write / initialize ile yazılır (başlıkta '*' = yazılmamış değişiklik)."
)

_LINES = {"type": "integer", "minimum": 0, "maximum": 400, "default": 30, "description": "Son kaç satır"}
_WAIT = {"type": "number", "minimum": 0, "maximum": 50, "default": 40, "description": "En çok bekleme (sn)"}
_SCOPES = ["ribbon", "file_menu", "page", "dialog", "window", "outline"]
_TARGETS = ["window", "graphics", "page", "console", "ribbon", "outline", "residuals", "tab", "dialog", "widget"]


def _t(name: str, desc: str, props: dict | None = None, required: tuple = (), ro: bool = False,
       destructive: bool = False) -> dict:
    return {"name": name, "description": desc,
            "inputSchema": {"type": "object", "properties": props or {},
                            **({"required": list(required)} if required else {})},
            "annotations": {"readOnlyHint": ro, "destructiveHint": destructive}}


TOOLS = [
    # ------------------------------------------------------------------ gözlem
    _t("ui_state",
       "Pencerenin durumu: başlık, vaka klasörü, ağ (hücre / yama sayısı, 2B/3B), çözücü uygulaması, kirli (yazılmamış "
       "değişiklik), meşgul / süren iş (çözücü, FGM hazırlığı, potentialFoam), açık görev sayfası, şerit sekmesi, açık "
       "iletişim kutusu (başlık, metin, düğmeler), başlatma durumu (Initialize sayfasındaki satır), son zaman klasörü, "
       "işlemci klasörleri, konsolun sonu, canlı yayının seq'i (ui_watch için), geri al derinliği.",
       {"lines": _LINES}, ro=True),
    _t("ui_log",
       "Konsol satırları (zaman damgalı; level: info, warning, error). grep ile ara. raw=true çözücünün ham çıktısı "
       "yerine konsol metninin kendisini (QPlainTextEdit) verir.",
       {"lines": dict(_LINES, default=100), "level": {"type": "string", "enum": ["info", "warning", "error"]},
        "grep": {"type": "string"}, "raw": {"type": "boolean", "default": False}}, ro=True),
    _t("ui_screenshot",
       "Görüntü (PNG/JPEG): window (tüm pencere), graphics (3B grafik), page (açık görev sayfası), console, ribbon, "
       "outline (model ağacı), residuals (artık grafiği), tab (açık grafik sekmesi), dialog (açık iletişim kutusu), "
       "widget (object_name ile herhangi bir öğe).",
       {"target": {"type": "string", "enum": _TARGETS, "default": "window"},
        "object_name": {"type": "string"},
        "max_size": {"type": "integer", "minimum": 64, "maximum": 2560, "default": 1400},
        "format": {"type": "string", "enum": ["png", "jpeg"], "default": "jpeg"}}, ro=True),
    _t("ui_watch",
       "Kullanıcının (ve ajanların) arayüzde yaptığı değişiklikleri olay olarak verir: since_seq'ten sonraki olaylar "
       "gelene ya da wait_sec dolana dek bekler. Türler: " + ", ".join(EVENT_TYPES) + ". 'ayar' olayı model yolunu "
       "(ör. boundaries[inlet].vel_mag) eski -> yeni değerle verir. Yanıttaki next_seq'i sonraki çağrıya verin.",
       {"since_seq": {"type": "integer", "minimum": 0, "default": 0},
        "wait_sec": dict(_WAIT, default=20),
        "types": {"type": "array", "items": {"type": "string", "enum": EVENT_TYPES}},
        "max_events": {"type": "integer", "minimum": 1, "maximum": 500, "default": 100}}, ro=True),
    # ------------------------------------------------------------------ görünüm
    _t("ui_open",
       "Görev sayfasını (page: " + ", ".join(PAGES) + "), şerit sekmesini (ribbon_tab: " + ", ".join(RIBBON_TABS) +
       ") ya da grafik sekmesini (graphics_tab: 'Graphics', 'Scaled Residuals', rapor grafikleri) açar.",
       {"page": {"type": "string", "enum": PAGES}, "ribbon_tab": {"type": "string", "enum": RIBBON_TABS},
        "graphics_tab": {"type": "string"}}),
    _t("outline_open",
       "Model ağacındaki (Outline) bir öğeyi seçer (edit=false) ya da çift tıklar gibi iletişim kutusunu açar "
       "(edit=true): energy, viscous, species (FGM), dpm, ignition, radiation, multiphase, operating, residuals, "
       "bc:<sınır>, material:<ad>, cellzone:<ad>, report:<ad>, graphics-contours, plots-xy, reports-fluxes ... "
       "İletişim kutusu açılırsa ui_dialog ile okuyun / doldurun / kapatın. key verilmezse ağacı listeler.",
       {"key": {"type": "string"}, "edit": {"type": "boolean", "default": False},
        "wait_ms": {"type": "integer", "minimum": 0, "maximum": 20000, "default": 500}}),
    # ------------------------------------------------------------------ düğmeler / alanlar
    _t("controls_list",
       "Düğmeler: ribbon (tüm şerit düğmeleri 'Sekme > Grup > Düğme'), file_menu (File menüsü), page (açık görev "
       "sayfası), dialog (açık iletişim kutusu), window (görünen tüm düğmeler), outline (model ağacı anahtarları).",
       {"scope": {"type": "string", "enum": _SCOPES, "default": "ribbon"}}, ro=True),
    _t("control_click",
       "Bir düğmeye / menü öğesine basar (yol 'Solution > Initialization > Initialize', yazı ya da objectName). "
       "Tıklama olay döngüsünde yapılır; wait_ms sonra durum, konsola düşen yeni satırlar ve açılan iletişim kutusu "
       "döner (açılırsa ui_dialog ile yanıtlayın). Exit reddedilir.",
       {"target": {"type": "string"}, "scope": {"type": "string", "enum": _SCOPES, "default": "ribbon"},
        "wait_ms": {"type": "integer", "minimum": 0, "maximum": 20000, "default": 500}}, ("target",)),
    _t("ui_dialog",
       "Açık iletişim kutusu (soru kutuları, Viscous / Species / Boundary / Preferences ...): state (başlık, metin, "
       "alanlar, düğmeler), set (fields: {objectName: değer}), press (button: yazı ya da Ok/Cancel/Yes/No; önce "
       "fields uygulanır).",
       {"action": {"type": "string", "enum": ["state", "set", "press"], "default": "state"},
        "fields": {"type": "object"}, "button": {"type": "string"},
        "wait_ms": {"type": "integer", "minimum": 0, "maximum": 20000, "default": 300}}),
    _t("widgets_list",
       "Düzenlenebilir alanlar (satır / sayı kutusu, açılır liste ve seçenekleri, onay, radyo, metin, tablo, ağaç) ve "
       "etiketleri. root: page (açık görev sayfası), dialog, window, console ya da bir objectName.",
       {"root": {"type": "string", "default": "page"}, "editable_only": {"type": "boolean", "default": True},
        "max_items": {"type": "integer", "minimum": 1, "maximum": 1000, "default": 300}}, ro=True),
    _t("widget_set",
       "Bir alanın değerini arayüzden girilmiş gibi değiştirir (sinyaller tetiklenir, model güncellenir). Model "
       "yolu biliniyorsa settings_set daha güvenlidir.",
       {"object_name": {"type": "string"}, "value": {}, "row": {"type": "integer", "minimum": 0},
        "col": {"type": "integer", "minimum": 0}, "root": {"type": "string", "default": "page"}},
       ("object_name", "value")),
    _t("ui_type",
       "Odaktaki (ya da object_name verilen) alana metin yazar ve/veya tuş gönderir (ör. key='Return', 'Escape').",
       {"text": {"type": "string"}, "key": {"type": "string"}, "object_name": {"type": "string"}}),
    # ------------------------------------------------------------------ vaka ve ayarlar
    _t("case_get",
       "Vaka özeti: klasör, ağ, sınırlar (tür, ana değerler), malzemeler, hücre bölgeleri, modeller, çözücü "
       "uygulaması, çalışma (iterasyon, çekirdek, ayrıştırma), zaman klasörleri, işlemci klasörleri, başlatılmış mı. "
       "full=true tüm modeli (foamstudio.json) verir.",
       {"full": {"type": "boolean", "default": False}}, ro=True),
    _t("settings_catalog",
       "Kurulum başvurusu (modelden üretilir): bölümler, alanlar, türler, varsayılanlar, seçenekler. section: general, "
       "models, models.viscous, models.fgm, models.dpm, models.dpm.injections[], models.ignition, materials[], "
       "cell_zones[], boundaries[], methods, controls, residuals, reports[], init, run, surfaces[].",
       {"section": {"type": "string"}}, ro=True),
    _t("settings_get", "Modelin bir bölümünün güncel değerleri (section boşsa tüm model).",
       {"section": {"type": "string"}}, ro=True),
    _t("settings_set",
       "Kurulum ayarlarını değiştirir: values = {'yol': değer} (ör. {'models.viscous.model': 'k-epsilon', "
       "'boundaries[inlet].vel_mag': 12, 'run.cores': 8, 'init.method': 'standard'}). Seçenek dışı değer için "
       "force=true. Hepsi ya da hiçbiri uygulanır; görev sayfaları yenilenir, başlıkta '*' görünür; tek geri al adımı.",
       {"values": {"type": "object"}, "force": {"type": "boolean", "default": False}}, ("values",)),
    _t("settings_add_item",
       "Listeye öge ekler: path materials | cell_zones | reports | surfaces | models.dpm.injections; value 'name' "
       "içeren sözlük (diğer alanlar isteğe bağlı).",
       {"path": {"type": "string"}, "value": {"type": "object"}}, ("path", "value")),
    _t("settings_remove_item", "Listeden öge siler (sınırlar ağdan gelir, silinemez).",
       {"path": {"type": "string"}, "name": {"type": "string"}}, ("path", "name"), destructive=True),
    _t("undo", "Canlı MCP'nin son ayar değişikliğini geri alır (model önceki hâline döner).", {}),
    _t("redo", "Geri alınanı ileri alır.", {}),
    _t("check_case", "Check Case: kurulum denetimi (error / warning / info listesi) ve çözücü uygulaması.", {},
       ro=True),
    # ------------------------------------------------------------------ eylemler
    _t("case_write", "Write Case: system/, constant/ (ve başlatılmamışsa 0/) sözlüklerini ve foamstudio.json'u yazar.",
       {}),
    _t("case_open",
       "Vaka klasörünü açar (foamstudio.json / system / constant). Yazılmamış değişiklik varsa discard_changes=true "
       "gerekir. İşlemci sayısı soru kutusu çıkarsa ui_dialog ile yanıtlayın.",
       {"path": {"type": "string"}, "discard_changes": {"type": "boolean", "default": False},
        "wait_sec": dict(_WAIT, default=20)}, ("path",), destructive=True),
    _t("initialize",
       "Solution > Initialize: (gerekirse FGM tablosunu hazırlar) vakayı yazar, mevcut sonuçları siler, 0/ "
       "alanlarını yazar; hybrid yöntemde potentialFoam koşar. method verilirse önce init.method ayarlanır. Bitene, "
       "bir iletişim kutusu açılana ya da wait_sec dolana dek bekler. 'mevcut çözüm silinecek' sorusunu "
       "discard_solution=true kendiliğinden Evet'ler; yoksa ui_dialog ile yanıtlayın.",
       {"method": {"type": "string", "enum": ["standard", "hybrid"]},
        "discard_solution": {"type": "boolean", "default": False}, "wait_sec": _WAIT}, destructive=True),
    _t("calculate",
       "Run Calculation > Calculate: çözücüyü başlatır (gerekirse vakayı yazar, ayrıştırır). İlerleme için job_wait / "
       "ui_watch. iterations verilirse önce run.iterations (geçici çözümde n_time_steps) ayarlanır.",
       {"iterations": {"type": "integer", "minimum": 1}, "wait_sec": dict(_WAIT, default=5)}, destructive=True),
    _t("interrupt", "Interrupt: süren hesabı nazikçe durdurur (çözücü yazıp durur).", {}),
    _t("job_wait",
       "Süren işin (çözücü, FGM hazırlığı, potentialFoam, yardımcı program) bitmesini bekler (en çok wait_sec); "
       "finished=false ise yeniden çağırın. Son iterasyon satırı ve konsolun sonu döner.",
       {"wait_sec": _WAIT, "lines": dict(_LINES, default=20)}, ro=True),
    _t("solver_log", "Vaka klasöründeki çözücü / yardımcı program logunun kuyruğu (log.<uygulama>; name boşsa en yeni).",
       {"name": {"type": "string"}, "lines": dict(_LINES, default=80),
        "grep": {"type": "string"}}, ro=True),
    _t("console_command",
       "Konsola komut yazar (help, it N, init, stop, check, info, write, case, apps ya da MiHAD CFD yardımcı "
       "programı, ör. 'checkMesh -allGeometry').",
       {"command": {"type": "string"}, "wait_ms": {"type": "integer", "minimum": 0, "maximum": 20000,
                                                     "default": 500}}, ("command",), destructive=True),
    _t("log_message", "Konsola 'MCP: ...' satırı yazar (kullanıcıya not).",
       {"text": {"type": "string"}, "level": {"type": "string", "enum": ["info", "warning", "error"],
                                              "default": "info"}}, ("text",)),
]


def all_tools() -> list[dict]:
    return list(TOOLS)


def tool_names() -> set[str]:
    return {t["name"] for t in TOOLS}


def discovery_dir() -> Path:
    """Kullanıcıya özel keşif klasörü (mihad-canli'ninkinden ayrı: iki köprü birbirinin penceresine bağlanmaz)."""
    env = os.environ.get("MIHAD_CFD_MCP_DISCOVERY_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return Path(base) / "cache" / "MiHAD" / "cfd_mcp"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "MiHAD" / "cfd_mcp"
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "MiHAD" / "cfd_mcp"


def feed_root() -> Path:
    env = os.environ.get("MIHAD_CFD_CANLI_DIR")
    if env:
        return Path(env)
    if sys.platform == "win32":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~\\AppData\\Local")
        return Path(base) / "MiHAD" / "CFD" / "canli"
    return Path(os.environ.get("XDG_CACHE_HOME") or (Path.home() / ".cache")) / "MiHAD" / "CFD" / "canli"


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

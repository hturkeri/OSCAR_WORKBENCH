"""OSCAR (MiHAD CFD) çözücü debug kipi: off | on | full.

Kip proje dosyasında tutulur (``RunSettings.debug_level``); hem arayüzün Calculate'i hem de OSCAR MCP
sunucusunun ``start_solver_job`` aracı aynı kuralları uygular. Bu modül Qt'siz ve yalnız standart kütüphanedir.

on   : çözücü kayan nokta hatasında yığın izi basar ve durur (FOAM_SIGFPE / FOAM_ABORT); her iterasyonda tüm
       ana alanların min/max değeri ve yeri (fieldMinMax) loga yazılır; denklem başına çözücü bilgisi
       (solverInfo) postProcessing'e yazılır; geçici akışta Courant alanı izlenir.
full : on + başlatılmamış bellek NaN ile doldurulur (FOAM_SETNAN), FGMThermo hata ayıklama anahtarı açılır ve
       istenirse son K adet ara sonuç halkası (``debug_snapshot_every`` / ``debug_snapshot_keep``) yazılır:
       ıraksama öncesi alanlar diskte kalır.

Debug kipinde koşu bittiğinde (başarılı, hata ya da iptal) ``debugreport.write_report`` vaka klasörüne
``OSCAR_debug.json`` ve ``OSCAR_debug.md`` yazar.
"""
from __future__ import annotations

LEVELS = ("off", "on", "full")
DEBUG_FO_PREFIX = "oscarDebug"


def normalise(level) -> str:
    """'on'/'1'/True -> 'on'; 'full'/'2' -> 'full'; diğer her şey 'off'."""
    if level is True:
        return "on"
    s = str(level or "").strip().lower()
    if s in ("full", "2", "tam", "all"):
        return "full"
    if s in ("on", "1", "true", "yes", "acik", "açık", "basic", "temel"):
        return "on"
    return "off"


def enabled(level) -> bool:
    return normalise(level) != "off"


def env_for(level) -> dict:
    """Çözücü sürecine eklenecek ortam değişkenleri."""
    lv = normalise(level)
    if lv == "off":
        return {}
    env = {"FOAM_SIGFPE": "true", "FOAM_ABORT": "true", "OSCAR_DEBUG": lv}
    if lv == "full":
        env["FOAM_SETNAN"] = "true"
    return env


def monitored_fields(field_names, fgm: bool = False, compressible: bool = True) -> list[str]:
    """fieldMinMax ile izlenecek alanlar: vakanın yazdığı alanlar (+ türetilmiş rho/nut)."""
    keep = []
    for f in list(field_names) + (["rho"] if compressible else []) + ["nut"]:
        if f in keep or f.startswith("alphat") or "." in f:
            continue
        keep.append(f)
    if fgm:
        for f in ("T", "Zmean", "Zvar", "C", "ha"):
            if f not in keep:
                keep.append(f)
    return keep


def function_objects(level, field_names, *, transient: bool, fgm: bool, raw,
                     compressible: bool = True) -> dict:
    """controlDict 'functions' bloğuna eklenecek debug işlev nesneleri. `raw`: dictio.Raw."""
    lv = normalise(level)
    if lv == "off":
        return {}
    fields = monitored_fields(field_names, fgm, compressible)
    fos = {
        f"{DEBUG_FO_PREFIX}MinMax": {
            "type": "fieldMinMax", "libs": raw("(fieldFunctionObjects)"),
            "writeControl": "timeStep", "writeInterval": 1, "log": "true",
            "location": "true", "mode": "magnitude",
            "fields": raw("(" + " ".join(fields) + ")"),
        },
        f"{DEBUG_FO_PREFIX}SolverInfo": {
            "type": "solverInfo", "libs": raw("(utilityFunctionObjects)"),
            "writeControl": "timeStep", "writeInterval": 1, "log": "false",
            "fields": raw('(".*")'), "writeResidualFields": "no",
        },
    }
    if transient:
        fos[f"{DEBUG_FO_PREFIX}Courant"] = {
            "type": "CourantNo", "libs": raw("(fieldFunctionObjects)"),
            "executeControl": "timeStep", "writeControl": "writeTime", "log": "false",
        }
    return fos


def debug_switches(level) -> dict:
    """controlDict DebugSwitches (yalnız full)."""
    return {"FGMThermo": 1} if normalise(level) == "full" else {}


def snapshot_controls(level, every: int, keep: int) -> dict | None:
    """full + every>0: writeInterval=every, purgeWrite=keep (son K ara sonuç halkası)."""
    if normalise(level) != "full" or int(every or 0) <= 0:
        return None
    return {"writeInterval": int(every), "purgeWrite": max(1, int(keep or 3))}

"""
MTAG Workbench köprüsü (sözleşme: ANSYS_WORKBENCH/docs/SWIRLER_ENTEGRASYON.md §2).

Komutlar (hepsi JSON yazar):
  python tools/wb_bridge.py describe --out spec.json
  python tools/wb_bridge.py build --params in.json [--set key=value ...] --out-dir DIR [--no-cad]
  python tools/wb_bridge.py init --preset N --out params.json

Çıkış kodu: 0 = başarılı, 2 = tasarım hatası (geometrik hata; CAD üretilmez), 1 = beklenmeyen hata
(kullanım hataları dahil).

build çıktıları (DIR/):
  params.json            birleşik tam parametre seti (params.save_json biçimi)
  swirler_cfd.step       CFD akış alanı tek katı 'fluid_cfd'; yüzey adları OpenFOAM yama adları
  swirler_hardware.step  donanım (+ nozul, liner) isimli gövdeler
  results.json           schema swirler-wb/1: ok, errors/warnings/infos, outputs, requirements, files,
                         patches, volumes, elapsed_s (NaN/sonsuz → null)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

from swirler import __version__  # noqa: E402
from swirler.design import REQUIREMENT_OUTPUTS, compute  # noqa: E402
from swirler.params import G_REQ, GROUPS, REQ_FLAGS, SPEC_BY_KEY, SPECS, coerce, load_json, save_json  # noqa: E402
from swirler.presets import get_preset, preset_names  # noqa: E402

SCHEMA = "swirler-wb/1"
CFD_STEP, HW_STEP, PARAMS_JSON, RESULTS_JSON = "swirler_cfd.step", "swirler_hardware.step", "params.json", \
    "results.json"

# Workbench'te varsayılan olarak parametre kümesine yayınlanan girdiler: tüm ister sınırları (etkinlik
# anahtarları hariç) + başlıca tasarım değişkenleri ve çalışma noktası.
PUBLISH_INPUTS = [
    "prim_n", "prim_angle", "prim_r_in", "prim_r_out", "prim_b",
    "sec_n", "sec_angle", "sec_r_in", "sec_r_out", "sec_b",
    "ven_r_throat", "ven_div_angle", "ven_l_div", "cup_r", "flare_angle", "flare_l",
    "op_p3", "op_t3", "op_dp",
]
# Yayınlanan çıktılar: başlıca sonuçlar + ister ölçümleri ve payları (aşağıda eklenir)
PUBLISH_OUTPUTS = [
    "m_t", "m_p", "m_s", "split_p", "ACd", "A_p", "A_s", "dP", "U_c", "Sp_e", "Ss", "S_mw", "S_net",
    "D_max", "L_tot", "D_t", "D_fe", "wall_min", "gap_min", "dp_req", "req_all_ok", "req_n_viol",
]
EXTRA_OUTPUTS = [  # rep.results'ta satırı olmayan sayısal değerler
    ("req_n_viol", "İhlal edilen ister sayısı", ""),
    ("req_all_ok", "Tüm isterler sağlanıyor (1/0)", ""),
]


class _Parser(argparse.ArgumentParser):
    """Kullanım hatasında 2 yerine 1 ile çıkar (2 = tasarım hatası)."""

    def error(self, message):
        self.print_usage(sys.stderr)
        sys.stderr.write(f"{self.prog}: hata: {message}\n")
        sys.exit(1)


def json_safe(x):
    """NaN/sonsuz → None; numpy sayıları ve demetler JSON'a uygun Python tiplerine."""
    if isinstance(x, dict):
        return {str(k): json_safe(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [json_safe(v) for v in x]
    if isinstance(x, bool) or x is None or isinstance(x, str):
        return x
    try:
        import numpy as np

        if isinstance(x, np.generic):
            x = x.item()
    except ImportError:
        pass
    if isinstance(x, bool):
        return x
    if isinstance(x, int):
        return x
    if isinstance(x, float):
        return x if math.isfinite(x) else None
    return str(x)


def _write_json(path: str, data) -> None:
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(json_safe(data), f, indent=2, ensure_ascii=False, allow_nan=False)
    os.replace(tmp, path)


# ----------------------------------------------------------------------------------------------- describe
def _output_catalog():
    """Tüm ön ayarlardaki sayısal sonuçların birleşimi: key → (etiket, birim, grup). Ön ayarlar farklı
    kanat tiplerini, yuvarlatmaları ve jetleri kapsadığı için tasarıma bağlı satırlar da listelenir."""
    cat = {}
    for n in preset_names():
        for r in compute(get_preset(n)).results:
            if r.key and r.key not in cat and isinstance(r.value, (int, float)) and not isinstance(r.value, bool):
                cat[r.key] = (r.label, r.unit, r.group)
    for key, label, unit in EXTRA_OUTPUTS:
        cat.setdefault(key, (label, unit, "İsterler"))
    for rkey, (vkey, vlabel) in REQUIREMENT_OUTPUTS.items():
        cat[f"{rkey}_margin"] = (f"İster payı — {vlabel}", cat.get(vkey, ("", "", ""))[1], "İsterler")
        cat[f"{rkey}_ok"] = (f"İster sağlanıyor (1/0) — {vlabel}", "", "İsterler")
    counts = {}
    for lbl, _, _ in cat.values():
        counts[lbl] = counts.get(lbl, 0) + 1
    # aynı etiketli çıktılara grup öneki (Workbench'te parametre adı = etiket)
    return {k: ((f"{g} — {l}" if counts[l] > 1 else l), u, g) for k, (l, u, g) in cat.items()}


def requirement_defs() -> list:
    """İster tanımları (Workbench İsterler hücresi kataloğu için). Tür/etiket/birim hesap sonucundan alınır, bu
    yüzden design.evaluate_requirements ile tutarlıdır.
      value_key   ölçülen büyüklük (outputs'ta); margin_key / ok_key: pay (≥ 0 sağlanıyor) ve 1/0 çıktıları
      kind        max (değer ≤ sınır) | min (≥) | range (alt ≤ değer ≤ üst)
      limit_keys  sınır parametreleri (params anahtarları); enable_key: etkinlik anahtarı
      format      single: tek sınır [limit_keys[0]]; bounds: [alt, üst]; tolerance: [nominal, ± yüzde tolerans]
                  (debi: aralık = nominal·(1 ± tol/100), birim limit_units[0], tolerans limit_units[1] = %)"""
    out = []
    for q in compute(get_preset(preset_names()[0])).requirements:
        enable = f"{q.key}_on"
        lims = list(REQ_FLAGS[enable])
        fmt = "tolerance" if q.key == "req_mdot" else ("bounds" if q.kind == "range" else "single")
        out.append({"key": q.key, "value_key": q.value_key, "label": q.label, "unit": q.unit, "kind": q.kind,
                    "format": fmt, "limit_keys": lims, "limit_units": [SPEC_BY_KEY[k].unit for k in lims],
                    "enable_key": enable, "margin_key": q.margin_key, "ok_key": f"{q.key}_ok"})
    return out


def describe() -> dict:
    params = []
    for s in SPECS:
        req = s.group == G_REQ
        params.append({
            "key": s.key, "label": s.label, "group": s.group, "unit": s.unit, "default": s.default,
            "min": s.minimum, "max": s.maximum, "kind": s.kind,
            "choices": [[c[0], c[1]] for c in s.choices] if s.choices is not None else None,
            "publish": (req and s.key not in REQ_FLAGS) or s.key in PUBLISH_INPUTS,
            "requirement": req,
            "tip": s.tip,
        })
    cat = _output_catalog()
    pub = set(PUBLISH_OUTPUTS) | {f"{k}_margin" for k in REQUIREMENT_OUTPUTS}
    outputs = [{"key": k, "label": l, "unit": u, "group": g, "publish": k in pub} for k, (l, u, g) in cat.items()]
    return {"schema": SCHEMA, "version": __version__, "params": params, "outputs": outputs, "groups": list(GROUPS),
            "requirement_flags": REQ_FLAGS, "requirements": requirement_defs(), "presets": preset_names()}


# ----------------------------------------------------------------------------------------------- build
def parse_value(key: str, text: str):
    spec = SPEC_BY_KEY.get(key)
    if spec is None:
        raise ValueError(f"bilinmeyen parametre: {key}")
    t = text.strip()
    if spec.kind == "bool":
        if t.lower() in ("1", "true", "yes", "on", "evet", "1.0"):
            return True
        if t.lower() in ("0", "false", "no", "off", "hayır", "hayir", "0.0"):
            return False
        raise ValueError(f"{key}: mantıksal değer bekleniyor (true/false/1/0): {text}")
    if spec.kind == "int":
        return int(round(float(t)))
    if spec.kind == "float":
        return float(t)
    valid = [c[0] for c in spec.choices]
    for v in valid:
        if str(v) == t:
            return v
    try:
        f = float(t)
        for v in valid:
            if isinstance(v, (int, float)) and float(v) == f:
                return v
    except ValueError:
        pass
    raise ValueError(f"{key}: geçersiz seçenek {text!r}; geçerli: {valid}")


def _outputs(rep, cat):
    out = {}
    for k, v in rep.values.items():
        if isinstance(v, bool) or not isinstance(v, (int, float)):
            continue
        lbl, unit, _ = cat.get(k, (k, "", ""))
        out[k] = {"value": v, "unit": unit, "label": lbl}
    return out


def _requirements(rep):
    out = {}
    for q in rep.requirements:
        out[q.key] = {"label": q.label, "unit": q.unit, "value": q.value,
                      "limit": list(q.limit) if q.kind == "range" else q.limit, "kind": q.kind,
                      "enabled": q.enabled, "ok": q.ok, "margin": q.margin,
                      "value_key": q.value_key, "margin_key": q.margin_key, "note": q.note}
    return out


def step_face_names(path: str) -> dict:
    """STEP'teki ADVANCED_FACE adlarının sayımı (doğrulama için)."""
    import re

    counts = {}
    with open(path, "r", encoding="utf-8", errors="replace") as f:
        for m in re.finditer(r"ADVANCED_FACE\s*\(\s*'([^']*)'", f.read()):
            counts[m.group(1)] = counts.get(m.group(1), 0) + 1
    return counts


def build(params_path: str, sets, out_dir: str, no_cad: bool) -> int:
    t0 = time.perf_counter()
    os.makedirs(out_dir, exist_ok=True)
    p = load_json(params_path)
    d = dict(p)
    for it in sets or []:
        if "=" not in it:
            raise ValueError(f"--set anahtar=değer bekleniyor: {it}")
        k, v = it.split("=", 1)
        d[k.strip()] = parse_value(k.strip(), v)
    p = coerce(d)
    save_json(os.path.join(out_dir, PARAMS_JSON), p, meta={"app": f"radial-radial-swirler-cad {__version__}",
                                                           "workbench": {"bridge": SCHEMA}})
    rep = compute(p)
    cat = {k: (o["label"], o["unit"], o["group"]) for k, o in
           ((o["key"], o) for o in describe_outputs_cached())}
    res = {
        "schema": SCHEMA, "ok": not rep.has_errors,
        "errors": [m for lv, m in rep.issues if lv == "error"],
        "warnings": [m for lv, m in rep.issues if lv == "warn"],
        "infos": [m for lv, m in rep.issues if lv == "info"],
        "outputs": _outputs(rep, cat),
        "requirements": _requirements(rep),
        "requirements_ok": rep.requirements_ok,
        "files": {"params": PARAMS_JSON},
        "patches": {}, "volumes": {}, "cad": False,
    }
    for f in (CFD_STEP, HW_STEP):  # eski çıktılar yanlışlıkla güncel sanılmasın
        try:
            os.remove(os.path.join(out_dir, f))
        except OSError:
            pass
    code = 0
    if rep.has_errors:
        code = 2
    elif not no_cad:
        from swirler.export import write_step
        from swirler.geometry import STEP_NAMES, build_model, classify_patches
        from swirler.occ_compat import quiet_occ

        quiet_occ()
        m = build_model(p, with_cfd=True)
        cfd = m.fluid_cfd if m.fluid_cfd is not None else m.fluid_internal
        groups = classify_patches(m)
        cfd_path = os.path.join(out_dir, CFD_STEP)
        write_step(cfd_path, {"fluid_cfd": cfd}, face_names={"fluid_cfd": groups})
        hw = {STEP_NAMES[k]: getattr(m, k) for k in ("hardware", "nozzle", "liner") if getattr(m, k) is not None}
        write_step(os.path.join(out_dir, HW_STEP), hw)
        written = step_face_names(cfd_path)
        expected = {k: len(v) for k, v in groups.items()}
        if written != expected:
            raise RuntimeError(f"STEP yüz adları beklenenle uyuşmuyor: yazılan {written}, beklenen {expected}")
        res["files"].update({"cfd_step": CFD_STEP, "hardware_step": HW_STEP})
        res["patches"] = expected
        res["volumes"] = dict(m.info)
        res["cad"] = True
        res["cad_timings"] = dict(m.timings)
        if not (m.info.get("valid_hardware") and m.info.get("valid_fluid")):
            res["warnings"].append("OpenCASCADE geçerlilik denetimi: geçersiz katı (donanım/akış).")
        if m.fluid_cfd is None:
            res["infos"].append("Plenum ve yanma odası kapalı: CFD STEP iç akış hacmidir.")
    res["elapsed_s"] = time.perf_counter() - t0
    res["files"]["results"] = RESULTS_JSON
    _write_json(os.path.join(out_dir, RESULTS_JSON), res)
    return code


_DESC_CACHE = None


def describe_outputs_cached():
    global _DESC_CACHE
    if _DESC_CACHE is None:
        _DESC_CACHE = describe()["outputs"]
    return _DESC_CACHE


# ----------------------------------------------------------------------------------------------- main
def main(argv=None) -> int:
    ap = _Parser(prog="wb_bridge.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", parser_class=_Parser)
    a1 = sub.add_parser("describe", help="parametre/çıktı şeması")
    a1.add_argument("--out", required=True)
    a2 = sub.add_parser("build", help="hesap + CAD (STEP) + results.json")
    a2.add_argument("--params", required=True)
    a2.add_argument("--set", action="append", default=[], help="anahtar=değer (birden çok kez)")
    a2.add_argument("--out-dir", required=True)
    a2.add_argument("--no-cad", action="store_true", help="yalnız hesap (results.json, params.json)")
    a3 = sub.add_parser("init", help="ön ayardan parametre dosyası")
    a3.add_argument("--preset", type=int, default=0,
                    help="; ".join(f"{i}={n}" for i, n in enumerate(preset_names())))
    a3.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    if a.cmd is None:
        ap.print_help()
        return 1
    try:
        if a.cmd == "describe":
            _write_json(a.out, describe())
            return 0
        if a.cmd == "init":
            names = preset_names()
            if not 0 <= a.preset < len(names):
                raise ValueError(f"ön ayar indeksi 0..{len(names) - 1} olmalı")
            os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
            save_json(a.out, get_preset(names[a.preset]),
                      meta={"app": f"radial-radial-swirler-cad {__version__}", "preset": names[a.preset]})
            return 0
        return build(a.params, a.set, a.out_dir, a.no_cad)
    except Exception as e:  # beklenmeyen hata: mümkünse results.json'a da yaz
        tb = traceback.format_exc()
        sys.stderr.write(tb)
        if a.cmd == "build":
            try:
                os.makedirs(a.out_dir, exist_ok=True)
                _write_json(os.path.join(a.out_dir, RESULTS_JSON),
                            {"schema": SCHEMA, "ok": False, "errors": [f"Beklenmeyen hata: {e}"], "warnings": [],
                             "infos": [], "outputs": {}, "requirements": {}, "files": {}, "exception": tb})
            except Exception:
                pass
        return 1


if __name__ == "__main__":
    sys.exit(main())

"""Fonksiyon objeleri çalışmayan OpenFOAM kurulumları (Debian/Ubuntu apt `openfoam` v1912: 'sha1' IOstream hatası) için
yedek son-işlem: çözücü `-noFunctionObjects` ile koşar; `foamstudio.json` raporlarından yama (surface) raporları son zaman
dizinindeki alanlardan hesaplanıp `postProcessing/<fo>/0/surfaceFieldValue.dat` olarak yazılır (results_oscar aynen okur).

Desteklenen: kind=surface, işlem area-weighted-average / sum / mass-flow-rate / integral; skaler alan (p, phi...).
Tek bir son zaman değeri yazılır (iterasyon geçmişi yok).

`write_mean_reports` aynı hesabı yakınsama sonrası ortalama alanlarla (pMean, phiMean, TMean, rhoMean) yapar ve sonucu
`postProcessing/<fo>/<son zaman>/` altına yazar; results_oscar en son zaman dizinini okuduğu için anlık değerin yerini alır.
"""
from __future__ import annotations

import re
from pathlib import Path

from .base import read_json_atomic
from .foamtools import latest_time_dir


def _patch_areas_vec(case: Path, mesher_dir, names: set):
    """{yama: (face alan büyüklükleri, sahip hücre indeksleri)} (mesher'in numpy ikili polyMesh okuyucusuyla)."""
    import sys
    import numpy as np
    d = str(mesher_dir)
    if d not in sys.path:
        sys.path.insert(0, d)
    from pmgui.foam_binary import read_binary_polymesh  # noqa: PLC0415
    m = read_binary_polymesh(str(case))
    pts, off, conn = m["points"], m["offsets"], m["conn"]
    out = {}
    for p in m["patches"]:
        if p["name"] not in names:
            continue
        a = np.zeros(p["nFaces"])
        own = m["owner"][p["startFace"]:p["startFace"] + p["nFaces"]]
        for i, f in enumerate(range(p["startFace"], p["startFace"] + p["nFaces"])):
            v = pts[conn[off[f]:off[f + 1]]]
            c = np.zeros(3)
            for k in range(1, len(v) - 1):
                c += np.cross(v[k] - v[0], v[k + 1] - v[0])
            a[i] = 0.5 * float(np.linalg.norm(c))
        out[p["name"]] = (a, own)
    return out


def _binary(field_file: Path) -> bool:
    try:
        with open(field_file, "rb") as f:
            return re.search(rb"\bformat\s+binary\s*;", f.read(2048)) is not None
    except OSError:
        return False


def _binary_scalar(field_file: Path, patch: str | None):
    """İkili (writeFormat binary) alan dosyası: yama `value` (patch) ya da internalField (None) -> bkz. çağıranlar."""
    from .alan_aktarim import AktarimHatasi, _AlanHatasi, _oku, _Tarayici
    try:
        t = _Tarayici(_oku(field_file), field_file.name)
        if patch is None:
            g = t.bul("internalField")
        else:
            b = t.bul("boundaryField")
            p = t.bul(patch, b.alt) if b is not None and b.alt is not None else None
            g = t.bul("value", p.alt) if p is not None and p.alt is not None else None
        if g is None:
            return None
        lst = t.degerdeki_liste(g)
        if lst is not None:
            return ("list", t.liste_coz(lst)[:, 0].tolist()) if lst.tip == "scalar" else None
        m = re.match(r"uniform\s+(\S+)$", t.metin(g))
        return ("uniform", float(m.group(1))) if m else None
    except (AktarimHatasi, _AlanHatasi, OSError, ValueError):
        return None


def read_patch_scalar(field_file: Path, patch: str, n: int):
    """Alan dosyasından boundaryField/<patch>/value (uniform ya da nonuniform List<scalar>) -> uzunluğu n liste ya da None."""
    if _binary(field_file):
        v = _binary_scalar(field_file, patch)
        vals = None if v is None else [v[1]] * n if v[0] == "uniform" else v[1]
        return vals if vals is not None and len(vals) == n else None
    try:
        text = field_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    i = text.find("boundaryField")
    m = re.search(r"\b" + re.escape(patch) + r"\s*\{", text[i:] if i >= 0 else text)
    if not m:
        return None
    body = (text[i:] if i >= 0 else text)[m.end():]
    body = body[:body.find("}")]
    mv = re.search(r"\bvalue\s+(uniform\s+([^;\s]+)|nonuniform\s+List<scalar>\s*(\d+)\s*\(([^)]*)\))", body, re.S)
    if not mv:
        return None
    if mv.group(2) is not None:
        return [float(mv.group(2))] * n
    vals = [float(x) for x in mv.group(4).split()]
    return vals if len(vals) == n else None


def read_internal_scalar(field_file: Path):
    """internalField: ('uniform', değer) ya da ('list', [değerler]); okunamazsa None."""
    if _binary(field_file):
        return _binary_scalar(field_file, None)
    try:
        text = field_file.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return None
    m = re.search(r"internalField\s+(?:uniform\s+([^;\s]+);|nonuniform\s+List<scalar>\s*(\d+)\s*\(([^)]*)\))", text, re.S)
    if not m:
        return None
    if m.group(1) is not None:
        return ("uniform", float(m.group(1)))
    return ("list", [float(x) for x in m.group(3).split()])


_SUPPORTED = ("area-weighted-average", "areaAverage", "mass-flow-rate", "sum", "integral", "areaIntegrate")


def _report_field(rep: dict) -> str:
    return "phi" if rep.get("operation", "") in ("mass-flow-rate", "volume-flow-rate") else (rep.get("quantity") or "p")


def write_mean_reports(case, mesher_dir, log=lambda s: None) -> list[str]:
    """Yakınsama sonrası ortalama alanlardan (pMean, phiMean, ...) yüzey raporları; bkz. modül açıklaması."""
    return write_surface_reports(case, mesher_dir, log, field_map=dict(MEAN_FIELDS), time_subdir=True)


def _dat(path: Path, header: str, t: float, val: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"# {header}\n# Time\t{header}\n{t:g}\t{val:.10g}\n", encoding="utf-8")


# casewriter.convergence_functions -> convergenceAverage: ortalaması alınan alanlar (U vektör; yedek hesap yalnız skaler)
MEAN_FIELDS = {"p": "pMean", "phi": "phiMean", "T": "TMean", "rho": "rhoMean"}


def write_surface_reports(case, mesher_dir, log=lambda s: None, field_map: dict | None = None,
                          time_subdir: bool = False) -> list[str]:
    """Yazılan fonksiyon-objesi adları. Hesaplanamayan raporlar için günlüğe uyarı.

    field_map: rapor alanı -> okunacak alan (ör. p -> pMean); eşlenen alan son zamanda yoksa rapor atlanır.
    time_subdir: True ise .dat `postProcessing/<fo>/<son zaman>/` altına, değilse `.../0/` altına yazılır."""
    case = Path(case)
    model = read_json_atomic(case / "foamstudio.json") or {}
    reps = [r for r in model.get("reports", []) or [] if r.get("kind", "surface") == "surface"]
    t = latest_time_dir(case)
    if field_map is not None:
        if t:
            field_map = {k: v for k, v in field_map.items() if (case / t / v).is_file()}
        reps = [r for r in reps if _report_field(r) in (field_map or {})]
    if not reps or not t:
        return []
    try:
        names = {s for r in reps for s in (r.get("surfaces") or [])}
        areas = _patch_areas_vec(case, mesher_dir, names)
    except Exception as exc:  # noqa: BLE001
        log(f"UYARI: yedek son-işlem için ağ okunamadı: {exc}")
        return []
    from .results_oscar import fo_names
    written = []
    for rep in reps:
        op = rep.get("operation", "")
        field = _report_field(rep)
        if field_map is not None:
            if op not in _SUPPORTED:
                continue                          # anlık değer (çözücünün fonksiyon objesi) kalır
            field = field_map[field]
        for fo, surf in fo_names(rep):
            if (surf or "") not in areas:
                log(f"UYARI: rapor '{rep['name']}': yama '{surf}' bulunamadı")
                continue
            a, owner = areas[surf]
            vals = read_patch_scalar(case / t / field, surf, len(a))
            if vals is None:                      # zeroGradient vb.: 'value' yok -> sahip hücre değeri
                inner = read_internal_scalar(case / t / field)
                if inner is not None:
                    vals = [inner[1]] * len(a) if inner[0] == "uniform" else [inner[1][int(i)] for i in owner]
            if vals is None:
                log(f"UYARI: rapor '{rep['name']}': {t}/{field} içinde '{surf}' değeri okunamadı")
                continue
            tot = sum(a)
            if op in ("area-weighted-average", "areaAverage"):
                v = sum(x * y for x, y in zip(vals, a)) / tot if tot else 0.0
            elif op in ("mass-flow-rate", "sum"):
                v = float(sum(vals))
            elif op in ("integral", "areaIntegrate"):
                v = sum(x * y for x, y in zip(vals, a))
            else:
                log(f"UYARI: rapor '{rep['name']}': işlem '{op}' yedek son-işlemde desteklenmiyor")
                continue
            _dat(case / "postProcessing" / fo / (t if time_subdir else "0") / "surfaceFieldValue.dat",
                 f"{op}({surf},{field})", float(t), v)
            written.append(fo)
    if field_map is not None:
        if written:
            log(f"NOT: raporlar yakınsama sonrası ortalama alanlardan ({t}) hesaplandı: {', '.join(written)}")
        return written
    if written:
        log(f"NOT: fonksiyon objeleri kapalı; raporlar son zaman ({t}) alanlarından hesaplandı: {', '.join(written)}")
    return written

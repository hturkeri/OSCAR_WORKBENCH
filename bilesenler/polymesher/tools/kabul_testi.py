#!/usr/bin/env python3
"""Kabul testi çalıştırıcısı (BL_SARTNAME bölüm 9 ve 19) -- backend'in kendi iddialarından bağımsız denetim.

Kullanım:
    python3 tools/kabul_testi.py [--backend polyMesher] [--varyant mevcut|first|ar] [--hepsi | cfg ...]
                                 [--is-dizini run/accept/_sonuc] [--json f] [--md f] [--checkmesh] [--zaman-asimi s]

cfg: run/accept içindeki bir test cfg'si (manifest 'run/accept/kabul_listesi.json' ile eşleşirse geometrik
yüklemler, analitik hacim, ideal profil, aralık bilgisi de kullanılır) ya da herhangi bir polyMesher cfg'si
(ör. run/swirler.cfg; o zaman manifeste bağlı denetimler N/A).  --hepsi: manifestteki bütün testler, seçilen
varyant.

Her test için cfg'nin bir kopyası iş dizinine yazılır (geometry mutlak yol, çıktı yalnız 'output openfoam
case', 'threads' isteğe bağlı) ve backend çalıştırılır.  Ardından denetimler (her biri tablo satırı: test,
denetim, girdi, beklenen, gerçekleşen, tolerans, durum).  Durum: GEÇTİ / KALDI / N-A / BİLGİ.  Zorunlu bir
denetim KALDI ise çıkış kodu 1 (çalıştırma hatası 2).

Denetimlerin listesi ve toleransların gerekçesi: docs/kabul_testleri.md.  Günlük aşama işaretçileri:
docs/bl_kayit_semasi.md bölüm 2.
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
sys.path.insert(0, ROOT)

import numpy as np  # noqa: E402

import bl_olcum  # noqa: E402
import mesh_denetim as MD  # noqa: E402
from pmgui.meshio_poly import read_openfoam_polymesh, validate_mesh, mesh_fingerprint  # noqa: E402

ACCEPT = os.path.join(ROOT, "run", "accept")
MANIFEST = os.path.join(ACCEPT, "kabul_listesi.json")

GECTI, KALDI, NA, BILGI = "GEÇTİ", "KALDI", "N-A", "BİLGİ"

# toleranslar (gerekçe: docs/kabul_testleri.md)
TOL = {
    "hacim_cad_duz": 1e-6,       # düzlemsel yüzlü geometri: düğümler CAD'e izdüşürülmüş, hacim kesin olmalı
    "hacim_cad_egri": 5e-3,      # eğri yüzey: çokgen yüzlerle kiriş hatası (h/R)^2 mertebesi
    "hacim_kendi": 1e-9,         # hücre hacimleri toplamı = sınır yüzeyinin çevrelediği hacim (topolojik özdeşlik)
    "d1_bagil": 0.05,            # düz plaka firstHeight: d1 medyanı ideal h1'e göre
    "oran_mutlak": 0.03,         # büyüme medyanı |r_olc - r|
    "T_bagil": 0.05,             # toplam (katman medyanları toplamı) ideal T'ye göre
    "taninan_duz": 0.90,         # düz / eğri duvar: ilk N hücresi tanınan yüz oranı alt sınırı
    "yama_cad": 1e-6,            # yama düğümünün CAD yüzeyine uzaklığı (kutu köşegenine göre)
    "birim_hucre": 0.02,         # birim eşdeğerliği: hücre sayısı bağıl farkı
    "birim_hacim": 1e-6,         # birim eşdeğerliği: toplam hacim (m^3) bağıl farkı
    "birim_bl": 0.02,            # birim eşdeğerliği: d1 / T medyanı (mm) bağıl farkı
    "oq_esik": 0.1,              # orthogonal quality eşiği (Fluent raporu 'cells quality < 0.10')
}


# ======================================================================================== cfg yardımcıları
def cfg_oku(path):
    """polyMesher cfg -> dict (geometry, scale, patches[{name,type}], layers{n, growth, mode, value, patches})."""
    c = {"geometry": None, "scale": 1.0, "patches": [], "layers": None, "defaultPatch": "walls", "satirlar": []}
    with open(path, encoding="utf-8") as f:
        for raw in f:
            c["satirlar"].append(raw.rstrip("\n"))
            ln = raw.split("#")[0].split()
            if not ln:
                continue
            k = ln[0]
            if k == "geometry":
                c["geometry"] = ln[1]
            elif k == "scale":
                c["scale"] = float(ln[1])
            elif k in ("maxSize", "minSize"):
                c[k] = float(ln[1])
            elif k == "defaultPatch":
                c["defaultPatch"] = ln[1]
            elif k == "patch":
                t = "wall"
                if "type" in ln:
                    t = ln[ln.index("type") + 1]
                c["patches"].append({"name": ln[1], "type": t})
            elif k == "layers":
                L = {"n": 0, "growth": 1.2, "mode": "transition", "value": 0.272, "patches": []}
                i, inp = 1, False
                while i < len(ln):
                    w = ln[i]
                    if w in ("n", "growth", "transition", "firstHeight", "aspectRatio"):
                        v = float(ln[i + 1])
                        if w == "n":
                            L["n"] = int(v)
                        elif w == "growth":
                            L["growth"] = v
                        else:
                            L["mode"], L["value"] = w, v
                        i += 2
                        inp = False
                        continue
                    if w == "patches":
                        inp = True
                    elif inp:
                        L["patches"].append(w)
                    i += 1
                c["layers"] = L
    return c


def cfg_hazirla(cfg_path, workdir, threads=None):
    """İş dizinine çalıştırılabilir cfg kopyası: geometry mutlak, çıktı yalnız openfoam 'case'."""
    src_dir = os.path.dirname(os.path.abspath(cfg_path))
    out = []
    with open(cfg_path, encoding="utf-8") as f:
        for raw in f:
            ln = raw.split("#")[0].split()
            if ln and ln[0] == "geometry":
                g = ln[1]
                if not os.path.isabs(g):
                    g = os.path.join(src_dir, g)
                out.append(f"geometry {g}")
            elif ln and ln[0] in ("output", "surfaceOnly", "threads"):
                continue
            else:
                out.append(raw.rstrip("\n"))
    out.append("output openfoam case")
    if threads:
        out.append(f"threads {threads}")
    os.makedirs(workdir, exist_ok=True)
    p = os.path.join(workdir, "kabul.cfg")
    with open(p, "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return p


# ======================================================================================== günlük ayrıştırma
STAGE_RE = re.compile(r"^\[STAGE\]\s+([A-Z]+)\s+(begin|end|skip|fail)\b(.*)$")
LEGACY_RE = re.compile(r"^\[(\d+)\]\s+(.+?)\s{2,}[\d.]+s\s*$")


def gunluk_ayristir(log):
    lines = log.splitlines()
    st = []
    legacy = []
    info = {"record": None, "blrecord": None, "cad_hacim": None, "hacim_farki": None, "tetq": [], "polyq": [],
            "result": None, "tet_quality_legacy": None, "bl_lines": []}
    for i, ln in enumerate(lines):
        m = STAGE_RE.match(ln.strip())
        if m:
            st.append((i, m.group(1), m.group(2), m.group(3).strip()))
            continue
        m = LEGACY_RE.match(ln.strip())
        if m:
            legacy.append((i, int(m.group(1)), m.group(2).strip()))
        s = ln.strip()
        if s.startswith("[RECORD]"):
            info["record"] = s.split(None, 1)[1].strip()
        elif s.startswith("[BLRECORD]"):
            info["blrecord"] = s.split(None, 1)[1].strip()
        elif s.startswith("[TETQ]"):
            info["tetq"].append(s)
        elif s.startswith("[POLYQ]"):
            info["polyq"].append(s)
        elif s.startswith("[BL]"):
            info["bl_lines"].append(s)
        elif s.startswith("RESULT"):
            info["result"] = s
        m2 = re.search(r"CAD volume ([-+0-9.eE]+), mesh/CAD volume difference ([-+0-9.eE]+)", s)
        if m2:
            info["cad_hacim"], info["hacim_farki"] = float(m2.group(1)), float(m2.group(2))
        m3 = re.search(r"tet quality min ([-+0-9.eE]+)", s)
        if m3:
            info["tet_quality_legacy"] = s
    return st, legacy, info


def islem_sirasi(st, legacy, bl_istendi):
    """(durum, gerçekleşen metni)."""
    if not st:
        leg = {t.split()[0].lower(): (n, t) for _, n, t in legacy}
        tet = next(((n, t) for _, n, t in legacy if t.lower().startswith("tetrahedral")), None)
        bl = next(((n, t) for _, n, t in legacy if t.lower().startswith("boundary layers")), None)
        obs = "günlükte aşama işaretçisi yok"
        if tet or bl:
            seq = " -> ".join(f"[{n}] {t.split(',')[0][:24]}" for _, n, t in legacy)
            o = ""
            if tet and bl:
                o = f"; eski numaralı başlıklara göre BL ([{bl[0]}]) tet'ten ([{tet[0]}]) " + \
                    ("ÖNCE" if bl[0] < tet[0] else "SONRA")
            obs += f"{o} (başlıklar: {seq})"
        _ = leg
        return NA, obs
    first = {}
    for i, name, ev, rest in st:
        first.setdefault((name, ev), i)
    fails = [(n, r) for _, n, e, r in st if e == "fail"]
    seq = " ".join(f"{n}:{e}" for _, n, e, _ in st)
    if fails:
        return KALDI, f"başarısız aşama: {fails}; {seq}"
    if bl_istendi:
        be, tb = first.get(("BL", "end")), first.get(("TET", "begin"))
        if be is None or tb is None:
            return KALDI, f"BL end / TET begin eksik; {seq}"
        return (GECTI if be < tb else KALDI), f"BL end satır {be}, TET begin satır {tb}; {seq}"
    if ("BL", "skip") in first or ("BL", "begin") not in first:
        return GECTI, f"BL kapalı; {seq}"
    return KALDI, f"BL kapalı istendi ama BL aşaması çalıştı; {seq}"


# ======================================================================================== checkMesh
def checkmesh(case, extra=()):
    bashrc = os.environ.get("FOAM_BASHRC", "/usr/share/openfoam/etc/bashrc")
    sysd = os.path.join(case, "system")
    os.makedirs(sysd, exist_ok=True)
    for name, body in (("controlDict", "application checkMesh;\nstartFrom startTime;\nstartTime 0;\nstopAt endTime;\n"
                                       "endTime 1;\ndeltaT 1;\nwriteControl timeStep;\nwriteInterval 1;\n"),
                       ("fvSchemes", "ddtSchemes { default steadyState; }\ngradSchemes { default Gauss linear; }\n"
                                     "divSchemes { default none; }\nlaplacianSchemes { default Gauss linear corrected; }\n"
                                     "interpolationSchemes { default linear; }\nsnGradSchemes { default corrected; }\n"),
                       ("fvSolution", "solvers {}\n")):
        p = os.path.join(sysd, name)
        if not os.path.exists(p):
            with open(p, "w") as f:
                f.write("FoamFile\n{\n    version 2.0;\n    format ascii;\n    class dictionary;\n    object %s;\n}\n%s"
                        % (name, body))
    cmd = f". {bashrc} >/dev/null 2>&1; checkMesh -case '{case}' {' '.join(extra)}"
    try:
        r = subprocess.run(["bash", "-c", cmd], capture_output=True, text=True, timeout=600)
    except Exception as e:  # noqa: BLE001
        return None, f"çalıştırılamadı: {e}"
    out = r.stdout + r.stderr
    if "Mesh OK." in out:
        return True, "Mesh OK."
    m = re.search(r"Failed (\d+) mesh checks", out)
    fails = [ln.strip() for ln in out.splitlines() if ln.strip().startswith("***")]
    if m:
        return False, f"Failed {m.group(1)} mesh checks: " + " | ".join(fails[:6])
    return None, "sonuç okunamadı: " + out[-300:].replace("\n", " ")


# ======================================================================================== bir testin denetimi
class Tablo:
    def __init__(self):
        self.rows = []

    def ekle(self, test, denetim, girdi, beklenen, gercek, tol, durum, zorunlu=True):
        self.rows.append({"test": test, "denetim": denetim, "girdi": girdi, "beklenen": beklenen,
                          "gerceklesen": gercek, "tolerans": tol, "durum": durum, "zorunlu": zorunlu})


def _fmt(x, nd=4):
    if x is None:
        return "-"
    if isinstance(x, float):
        return f"{x:.{nd}g}"
    return str(x)


def testi_calistir(backend, cfg_path, man, varyant, workroot, T: Tablo, a, onceki):
    stem = os.path.splitext(os.path.basename(cfg_path))[0]
    ad = stem
    wd = os.path.join(workroot, stem)
    if os.path.isdir(wd):
        shutil.rmtree(wd)
    run_cfg = cfg_hazirla(cfg_path, wd, a.threads)
    cfg = cfg_oku(cfg_path)
    L = cfg["layers"]
    bl_istendi = bool(L and L["n"] > 0 and L["patches"])
    girdi = os.path.relpath(cfg_path, ROOT)
    t0 = time.time()
    try:
        r = subprocess.run([backend, run_cfg], cwd=wd, capture_output=True, text=True, timeout=a.zaman_asimi)
        log, rc = r.stdout + r.stderr, r.returncode
    except subprocess.TimeoutExpired as e:
        log, rc = (e.stdout or b"").decode(errors="replace") if isinstance(e.stdout, bytes) else (e.stdout or ""), -9
    sure = time.time() - t0
    with open(os.path.join(wd, "backend.log"), "w", encoding="utf-8") as f:
        f.write(log)
    st, legacy, info = gunluk_ayristir(log)
    case = os.path.join(wd, "case")
    mesh_var = os.path.isfile(os.path.join(case, "constant", "polyMesh", "faces"))
    ok_run = rc == 0 and mesh_var
    T.ekle(ad, "calistirma", girdi, "çıkış kodu 0 ve polyMesh yazılmış",
           f"rc={rc}, mesh {'var' if mesh_var else 'YOK'}, {sure:.1f} s; {info['result'] or ''}"[:160], "-",
           GECTI if ok_run else KALDI)
    res = {"ad": ad, "cfg": girdi, "rc": rc, "sure_s": sure}
    durum, obs = islem_sirasi(st, legacy, bl_istendi)
    T.ekle(ad, "islem_sirasi", "günlük [STAGE] satırları",
           "BL end < TET begin" if bl_istendi else "BL skip / BL yok", obs[:400], "-", durum)
    if not ok_run:
        tail = " | ".join(log.strip().splitlines()[-3:])[:200]
        T.ekle(ad, "hata_nedeni", girdi, "-", tail, "-", BILGI, False)
        res["hata"] = tail
        return res
    # ------------------------------------------------------------------ mesh
    mesh = read_openfoam_polymesh(case)
    res["hucre"] = int(mesh.n_cells)
    res["parmak_izi"] = mesh_fingerprint(case)
    rep = validate_mesh(mesh, topology=True)
    T.ekle(ad, "topoloji_validate_mesh", "pmgui.meshio_poly.validate_mesh",
           "hata yok (kapalı hücre, indis, patch kapsamı)",
           "hata yok" if rep.ok else "; ".join(f"{i.code}:{i.count}" for i in rep.errors), "0", GECTI if rep.ok else KALDI)
    bad_or = MD.yon_tutarliligi(mesh)
    T.ekle(ad, "yuz_yonu_tutarli", "hücre başına yönlü kenar sayımı",
           "her kenar her hücrede bir kez ileri bir kez geri", f"{len(bad_or)} tutarsız hücre", "0",
           GECTI if len(bad_or) == 0 else KALDI)
    dups = MD.yinelenen_yuzler(mesh)
    orph = MD.sahipsiz(mesh)
    ni = mesh.n_internal
    bad_int = int(np.count_nonzero(mesh.owner[:ni] == mesh.neighbour))
    T.ekle(ad, "yinelenen_sahipsiz", "yüz düğüm kümeleri, hücre referansları",
           "yinelenen yüz 0, sahipsiz hücre 0, iç yüz 2 farklı hücre, sınır yüzü 1 hücre",
           f"yinelenen {len(dups)}, sahipsiz {len(orph)}, owner==neighbour {bad_int}", "0",
           GECTI if not dups and not len(orph) and not bad_int else KALDI)
    fc, S = MD.yuz_geometrisi(mesh)
    vol = MD.hucre_hacimleri(mesh, fc)
    nbad = int(np.count_nonzero(~(np.isfinite(vol) & (vol > 0))))
    T.ekle(ad, "hacim_pozitif", "yelpaze üçgenleme ile hücre hacmi", "bütün hacimler sonlu ve > 0",
           f"{nbad} geçersiz; min {_fmt(float(vol.min()))} m^3", "0", GECTI if nbad == 0 else KALDI)
    # sınır yüzeyinin çevrelediği hacim (diverjans) ile hücre toplamı
    nb = slice(ni, mesh.n_faces)
    ref = 0.5 * (mesh.points.min(0) + mesh.points.max(0))
    vb = float(np.einsum("ij,ij->", fc[nb] - ref, S[nb]) / 3.0)
    vs = float(vol.sum())
    res["hacim_m3"] = vs
    T.ekle(ad, "hacim_toplam_sinir", "sum V_c vs sınırın çevrelediği hacim",
           "eşit (hücre kabukları kapalı/tutarlı ise topolojik özdeşlik)", f"{vs:.9g} / {vb:.9g}",
           f"bağıl {TOL['hacim_kendi']:g}", GECTI if abs(vs - vb) <= TOL["hacim_kendi"] * abs(vb) + 1e-300 else KALDI)
    sc = cfg["scale"]
    if man and man.get("cad_hacim_analitik"):
        cad = man["cad_hacim_analitik"] * sc ** 3
        radii = [s["yaricap"] for P in man["yamalar"].values() for s in P["yuzeyler"] if s["tur"] == "silindir"]
        tol = TOL["hacim_cad_duz"]
        if radii:  # kiriş hatası: düz çokgen yüzler, kenar h, yarıçap R -> bağıl hacim açığı ~ (h/R)^2/6
            h = cfg.get("maxSize") or 1.0
            tol = max(TOL["hacim_cad_egri"], (h / min(radii)) ** 2 / 6.0)
        tol = man.get("hacim_bagil_tol", tol)   # manifest: eğri yüzü yüklemsiz (yamalar'da silindir yok) vakalar için
        rel = abs(vs - cad) / cad
        T.ekle(ad, "hacim_cad", "analitik CAD hacmi (manifest) x scale^3", f"{cad:.9g} m^3", f"{vs:.9g} (bağıl {rel:.2e})",
               f"bağıl {tol:g}", GECTI if rel <= tol else KALDI)
    elif info["cad_hacim"] is not None:
        cad = info["cad_hacim"] * sc ** 3
        rel = abs(vs - cad) / cad
        T.ekle(ad, "hacim_cad", "günlükteki 'CAD volume'", f"{cad:.9g} m^3", f"{vs:.9g} (bağıl {rel:.2e})",
               f"bağıl {TOL['hacim_cad_egri']:g}", GECTI if rel <= TOL["hacim_cad_egri"] else KALDI)
    else:
        T.ekle(ad, "hacim_cad", "-", "CAD hacmi", "günlükte / manifestte yok", "-", NA)
    # ------------------------------------------------------------------ etiketler
    pnames = {p.name: p for p in mesh.patches}
    exp_p = [(p["name"], p["type"]) for p in cfg["patches"]]
    miss = []
    for nm, tp in exp_p:
        p = pnames.get(nm)
        want = "patch" if tp in ("inlet", "outlet") else tp
        if p is None or p.size == 0 or p.type != want:
            miss.append(f"{nm}({'yok' if p is None else p.type + '/' + str(p.size)})")
    T.ekle(ad, "yama_etiketleri", "cfg 'patch' satırları", "her yama var, tipi doğru, yüz sayısı > 0",
           "tamam: " + ", ".join(f"{p.name}:{p.type}:{p.size}" for p in mesh.patches) if not miss else "EKSİK/YANLIŞ " + ", ".join(miss),
           "-", GECTI if not miss else KALDI)
    if man:
        diag = float(np.linalg.norm(mesh.points.max(0) - mesh.points.min(0))) / sc
        kotu = []
        dmax = 0.0
        for nm, P in man["yamalar"].items():
            if nm not in pnames:
                kotu.append(f"{nm}: yok")
                continue
            if not P["yuzeyler"]:  # analitik yüklemi olmayan yama (örn. B-spline duvarlar): CAD yüzeyi denetimi yok
                continue
            nbad_, dm = MD.yama_cad_denetimi(mesh, nm, P["yuzeyler"], 1.0 / sc, TOL["yama_cad"] * diag)
            dmax = max(dmax, dm)
            if nbad_:
                kotu.append(f"{nm}: {nbad_} yüz")
        T.ekle(ad, "yama_cad_yuzeyi", "manifest geometrik yüklemleri", "her yama yüzü kendi CAD yüzeyinde",
               ("tamam" if not kotu else "; ".join(kotu)) + f"; maks uzaklık {dmax:.2e} CAD birimi",
               f"{TOL['yama_cad']:g} x köşegen", GECTI if not kotu else KALDI)
    # ------------------------------------------------------------------ BL ölçümü
    # PLANAR aşamasının kestiği yüzlerin parçaları (aynı iki hücre arasında) BL topoloji ölçütü için tek yüz sayılır
    # (bl_olcum.parcalari_birlestir; ölçütler aynı).  Diğer bütün denetimler yazılan mesh üzerinde yapılır.
    mesh_bl, parca_bilgi = bl_olcum.parcalari_birlestir(mesh)
    res["duzlem_parcalari"] = parca_bilgi
    if bl_istendi:
        N = L["n"]
        rr = L["growth"]
        try:
            out, yur, o = bl_olcum.olc(mesh_bl, L["patches"], N, rr)
        except KeyError as e:
            T.ekle(ad, "bl_olcum", "-", "-", f"yama yok: {e}", "-", KALDI)
            return res
        res["bl"] = out
        for y, s in out["yamalar"].items():
            if not s.get("yuz_sayisi"):
                T.ekle(ad, f"bl[{y}]", "-", "yüz > 0", "yamada yüz yok", "-", KALDI)
                continue
            t = s.get("toplam_medyan_mm", {})
            d = s["d_medyan_mm"]
            T.ekle(ad, f"bl[{y}]_N", f"N={N}", f"istenen {N} katman (ilk {N} hücresi tanınan yüz / toplam)",
                   f"{s['taninan_yuz']}/{s['yuz_sayisi']}; gerçekleşen N histogramı {s['gerceklesen_N_histogrami']}; "
                   f"tanınmayan nedenler {s['tanınmayan_gecis']['nedenler']}", "-", BILGI, False)
            T.ekle(ad, f"bl[{y}]_profil", f"{L['mode']} {L['value']:g}, r={rr:g}", "ölçülen (medyan, mm)",
                   "d=" + "/".join(_fmt(v, 5) for v in d) + " oran=" + "/".join(_fmt(v, 4) for v in s["oran_medyan"]) +
                   f" T={_fmt(t.get('katman_medyan_toplami'), 5)} (yol {_fmt(t.get('yol_uzunlugu'), 5)}, normal "
                   f"{_fmt(t.get('normal_izdusum'), 5)}, uç-uca {_fmt(t.get('uctan_uca'), 5)}); min izdüşüm "
                   f"{_fmt(s['izdusum']['min_mm'], 4)}", "-", BILGI, False)
            T.ekle(ad, f"bl[{y}]_izdusum_pozitif", "t_i = dx_i . n_duvar", "tanınan yüzlerde bütün t_i > 0",
                   f"{s['izdusum']['pozitif_olmayan_hareket']} / {s['izdusum']['hareket_sayisi']} pozitif değil",
                   "0", GECTI if s["izdusum"]["hareket_sayisi"] == 0 or s["izdusum"]["hepsi_pozitif"] else KALDI)
            tur = (man or {}).get("tur", "")
            if tur in ("duz_plaka", "egri_duvar", "duz_plaka_tr"):
                fr = s["taninan_oran"] or 0.0
                T.ekle(ad, f"bl[{y}]_tanınan_oran", "sıkı prizma", f">= {TOL['taninan_duz']}", f"{fr:.3f}",
                       f"alt sınır {TOL['taninan_duz']}", GECTI if fr >= TOL["taninan_duz"] else KALDI)
            if tur in ("duz_plaka", "egri_duvar", "duz_plaka_kose") and L["mode"] == "firstHeight" and s["taninan_yuz"]:
                h = [L["value"] * rr ** i for i in range(N)]
                Tid = L["value"] * N if abs(rr - 1) < 1e-12 else L["value"] * (rr ** N - 1) / (rr - 1)
                cad2mm = sc * 1000.0
                h_mm = [x * cad2mm for x in h]
                T_mm = Tid * cad2mm
                e1 = abs(d[0] - h_mm[0]) / h_mm[0]
                T.ekle(ad, f"bl[{y}]_h1_ideal", f"firstHeight {L['value']:g} CAD", f"d1 = {h_mm[0]:.5g} mm",
                       f"{d[0]:.5g} mm (bağıl {e1:.3f})", f"bağıl {TOL['d1_bagil']}", GECTI if e1 <= TOL["d1_bagil"] else KALDI)
                eo = max(abs(x - rr) for x in s["oran_medyan"]) if s["oran_medyan"] else 0
                T.ekle(ad, f"bl[{y}]_buyume_ideal", f"r={rr:g}", f"oran medyanları {rr:g}",
                       "/".join(f"{x:.4f}" for x in s["oran_medyan"]), f"mutlak {TOL['oran_mutlak']}",
                       GECTI if eo <= TOL["oran_mutlak"] else KALDI)
                tm = t.get("katman_medyan_toplami")
                eT = abs(tm - T_mm) / T_mm if tm else 1.0
                T.ekle(ad, f"bl[{y}]_T_ideal", f"N={N}", f"T = {T_mm:.5g} mm", f"{_fmt(tm, 5)} mm (bağıl {eT:.3f})",
                       f"bağıl {TOL['T_bagil']}", GECTI if eT <= TOL["T_bagil"] else KALDI)
            elif L["mode"] != "firstHeight" and s["oran_medyan"]:
                eo = max(abs(x - rr) for x in s["oran_medyan"])
                T.ekle(ad, f"bl[{y}]_buyume", f"{L['mode']}, r={rr:g}", f"oran medyanları {rr:g}",
                       "/".join(f"{x:.4f}" for x in s["oran_medyan"]), f"mutlak {TOL['oran_mutlak']}",
                       GECTI if eo <= TOL["oran_mutlak"] else KALDI, tur in ("duz_plaka_tr",))
        # dar aralık: iki tarafın birlikte sığması
        if man and man.get("aralik"):
            _aralik_denetimi(ad, man, mesh_bl, yur, o, out, N, L, sc, T)
        # çakışma / boşluk örneklemesi
        rng = np.random.default_rng(12345)
        P, E = MD.bl_ornek_noktalari(mesh_bl, yur, o, N, rng, a.ornek)
        if len(P):
            tot, nin, nfr = MD.sarim_sayilari(mesh, P, fc)
            bad = (nin != 1) | (nfr > 0) | (np.abs(tot - 1) > 0.02)
            T.ekle(ad, "bl_cekirdek_ortusme", f"{len(P)} örnek nokta (BL üst arayüzünün iki yanı + katman içi)",
                   "her nokta tam 1 hücrede (sarım sayısı 1), kesirli/çift yok",
                   f"{int(bad.sum())} kötü nokta (0 hücre: {int((nin == 0).sum())}, >1 hücre: {int((nin > 1).sum())}, "
                   f"kesirli: {int((nfr > 0).sum())})", "0", GECTI if not bad.any() else KALDI)
        else:
            T.ekle(ad, "bl_cekirdek_ortusme", "-", "örnek nokta", "tanınan BL yüzü yok, örnek alınamadı", "-", NA)
        # BL kaydı
        rp = info["blrecord"] or os.path.join(case, "bl_kayit.json")
        if info["blrecord"] and not os.path.isabs(rp):
            rp = os.path.join(wd, rp)
        if os.path.isfile(rp):
            rec = bl_olcum.kayit_oku(rp)
            cmp_ = bl_olcum.kayit_karsilastir(mesh_bl, yur, o, rec, rec["olcek"] * 1000.0)
            res["kayit_karsilastirmasi"] = cmp_
            T.ekle(ad, "bl_kaydi_sutun_karsilastirmasi", os.path.relpath(rp, wd), "kayıt okunur, sütunlar eşlenir",
                   f"{cmp_['sutun_sayisi']} sütun; eşleme {cmp_['eslesme']}", "-",
                   GECTI if cmp_["eslesme"]["eslesmedi"] == 0 else KALDI)
        else:
            T.ekle(ad, "bl_kaydi_sutun_karsilastirmasi", "-", "BL sonrası/tet öncesi kayıt (docs/bl_kayit_semasi.md)",
                   "kayıt yok", "-", NA, False)
    else:
        out, yur, o = bl_olcum.olc(mesh_bl, None, 3, 1.2)
        res["bl"] = out
        T.ekle(ad, "bl_kapali", "BL kapalı", "geçerli çekirdek mesh (yukarıdaki denetimler)",
               "duvarlarda tesadüfi prizma sütunları (bilgi): " +
               ", ".join(f"{y}:{s.get('taninan_yuz')}/{s.get('yuz_sayisi')}" for y, s in out["yamalar"].items()), "-",
               BILGI, False)
    # ------------------------------------------------------------------ kalite
    tq = info["tetq"] or ([info["tet_quality_legacy"]] if info["tet_quality_legacy"] else [])
    T.ekle(ad, "tet_kalite_raporu", "günlük [TETQ]", "tet kalite metriği + yönü ayrı raporlanmış",
           ("; ".join(tq))[:160] if tq else "yok", "-", (GECTI if info["tetq"] else (BILGI if tq else NA)), False)
    pq = info["polyq"]
    T.ekle(ad, "poly_kalite_raporu", "günlük [POLYQ]", "poly kalite metriği ayrı raporlanmış",
           ("; ".join(pq))[:160] if pq else "yok", "-", GECTI if pq else NA, False)
    if not a.kalite_atla:
        from pmgui import quality as Q
        q = Q.evaluate_cells(mesh, "fluent_orthogonal_quality")
        v = q.values[q.valid]
        mn = float(v.min()) if len(v) else None
        nlow = int(np.count_nonzero(v < TOL["oq_esik"]))
        res["oq_min"] = mn
        res["oq_alt_0_1"] = nlow
        T.ekle(ad, "orthogonal_quality", "pmgui.quality fluent_orthogonal_quality (büyük = iyi)",
               f"< {TOL['oq_esik']} hücre 0 (referans: min 0.2011593, 0 hücre)",
               f"min {_fmt(mn, 5)}, < {TOL['oq_esik']}: {nlow}, geçersiz/NA {q.n_invalid}/{q.n_na}", "-",
               GECTI if nlow == 0 else KALDI, False)
    if a.checkmesh:
        okc, txt = checkmesh(case)
        T.ekle(ad, "checkMesh", "checkMesh (seçeneksiz)", "Mesh OK.", txt[:200], "-",
               NA if okc is None else (GECTI if okc else KALDI))
        okc2, txt2 = checkmesh(case, ("-allGeometry", "-allTopology"))
        T.ekle(ad, "checkMesh_allGeometry", "checkMesh -allGeometry -allTopology", "özet (bilgi)", txt2[:200], "-",
               BILGI, False)
    # ------------------------------------------------------------------ tekrarlanabilirlik kaydı
    rp = info["record"] or os.path.join(case, "polyMesher_kayit.json")
    if info["record"] and not os.path.isabs(rp):
        rp = os.path.join(wd, rp)
    if os.path.isfile(rp):
        try:
            J = json.load(open(rp, encoding="utf-8"))
            need = ["girdi", "cfg", "birim", "ayarlar", "yontemler", "asamalar", "sonuc"]
            miss = [k for k in need if k not in J]
            T.ekle(ad, "tekrarlanabilirlik_kaydi", os.path.relpath(rp, wd), "anahtarlar: " + ",".join(need),
                   "tamam" if not miss else "eksik: " + ",".join(miss), "-", GECTI if not miss else KALDI)
        except Exception as e:  # noqa: BLE001
            T.ekle(ad, "tekrarlanabilirlik_kaydi", rp, "geçerli JSON", f"okunamadı: {e}", "-", KALDI)
    else:
        T.ekle(ad, "tekrarlanabilirlik_kaydi", "-", "[RECORD] / case/polyMesher_kayit.json", "kayıt yok", "-", KALDI)
    # ------------------------------------------------------------------ birim eşdeğerliği
    if man and man.get("birim_esi"):
        esi = man["birim_esi"] + ("" if varyant == "mevcut" else "_" + varyant)
        r0 = onceki.get(esi)
        if r0 is None or "hucre" not in r0:
            T.ekle(ad, "birim_esdegerligi", f"eş: {esi}", "eş test aynı oturumda çalışmalı", "eş sonucu yok", "-", NA)
        else:
            dh = abs(res["hucre"] - r0["hucre"]) / r0["hucre"]
            dv = abs(res["hacim_m3"] - r0["hacim_m3"]) / r0["hacim_m3"]
            msg = [f"hücre {res['hucre']} vs {r0['hucre']} ({dh:.3f})", f"hacim bağıl {dv:.1e}"]
            ok = dh <= TOL["birim_hucre"] and dv <= TOL["birim_hacim"]
            try:
                for y in res["bl"]["yamalar"]:
                    a1 = res["bl"]["yamalar"][y]["d_medyan_mm"][0]
                    b1 = r0["bl"]["yamalar"][y]["d_medyan_mm"][0]
                    ta = res["bl"]["yamalar"][y]["toplam_medyan_mm"]["katman_medyan_toplami"]
                    tb = r0["bl"]["yamalar"][y]["toplam_medyan_mm"]["katman_medyan_toplami"]
                    e1, eT = abs(a1 - b1) / b1, abs(ta - tb) / tb
                    msg.append(f"{y}: d1 {a1:.5g}/{b1:.5g} mm, T {ta:.5g}/{tb:.5g} mm")
                    ok &= e1 <= TOL["birim_bl"] and eT <= TOL["birim_bl"]
            except (KeyError, TypeError, IndexError, ZeroDivisionError):
                msg.append("BL karşılaştırılamadı")
                ok = False
            T.ekle(ad, "birim_esdegerligi", f"eş: {esi} (scale farklı)", "fiziksel olarak eşdeğer",
                   "; ".join(msg), f"hücre {TOL['birim_hucre']}, hacim {TOL['birim_hacim']}, BL {TOL['birim_bl']}",
                   GECTI if ok else KALDI)
    if man and man.get("ozellik"):
        _ozellik_denetimi(backend, ad, man, wd, case, log, T, a, res)
    return res


def _feat_arac(a):
    for c in (a.feat_ihlal, os.path.join(ROOT, "tools", "feat_ihlal.py"), os.environ.get("PM_FEAT_IHLAL"),
              "/home/claude/feat/arac/feat_ihlal.py"):
        if c and os.path.isfile(c):
            return c
    return None


def _ozellik_denetimi(backend, ad, man, wd, case, log, T, a, res):
    """Özellik kenarı (CAD yüz sınırı) ihlali: ölçüm aracı (feat_ihlal.py) çalıştırılır; v33.1'de kusur görülür (> sınır),
    v33.2'de yumuşak + teğet <= sınır, `asan_diger = 0` (günlükte [FEAT] varsa) ve süre.  Sayılar manifestte ('ozellik')."""
    oz = man["ozellik"]
    arac = _feat_arac(a)
    sure_max = oz.get("sure_s_en_cok", 10)
    T.ekle(ad, "sure", "koşma süresi", f"<= {sure_max} s", f"{res['sure_s']:.1f} s", "-",
           GECTI if res["sure_s"] <= sure_max else KALDI, False)
    if not arac:
        T.ekle(ad, "ozellik_ihlali", "feat_ihlal.py", "ölçüm aracı", "araç bulunamadı (--feat-ihlal)", "-", NA)
        return
    step = os.path.join(ACCEPT, man["geometri"])
    vtk = os.path.join(wd, "cad.vtk")
    subprocess.run([backend, "--tessellate", step, vtk], capture_output=True, text=True, timeout=120)
    r = subprocess.run([sys.executable, arac, "--mesh", case, "--cad", vtk, "--olcek", str(oz.get("cad_olcek_carpani", 1000.0)),
                        "--patch", oz.get("yama", "walls"), "--feature-angle", str(oz.get("featureAngle", 40))],
                       capture_output=True, text=True, timeout=600)
    m = re.search(r"IHLAL toplam=(\d+) keskin=(\d+) yumusak=(\d+) teget=(\d+)", r.stdout)
    if not m:
        T.ekle(ad, "ozellik_ihlali", os.path.basename(arac), "IHLAL satırı", (r.stdout + r.stderr)[-160:], "-", KALDI)
        return
    tot, kes, yum, teg = map(int, m.groups())
    res["ozellik_ihlali"] = {"toplam": tot, "keskin": kes, "yumusak": yum, "teget": teg}
    ys = yum + teg
    bek = oz["beklenen"]
    ver = "v332" if a.v332 else "v331"
    if ver == "v332":
        b = bek["v332"]
        ok = ys <= b["yumusak_teget_en_cok"] and kes <= b["keskin_taban_en_cok"]
        T.ekle(ad, "ozellik_ihlali", f"{os.path.basename(arac)} (v33.2)",
               f"yumuşak+teğet <= {b['yumusak_teget_en_cok']}, keskin <= {b['keskin_taban_en_cok']} (ölçüm tabanı)",
               f"yumuşak {yum}, teğet {teg}, keskin {kes}", "-", GECTI if ok else KALDI)
        mm = re.search(r"asan_diger=(\d+)", log)
        if mm:
            T.ekle(ad, "asan_diger", "günlük [FEAT]", "0", mm.group(1), "-", GECTI if mm.group(1) == "0" else KALDI)
        mi = re.search(r"igne_korumasi=(\d+)", log)
        T.ekle(ad, "igne_korumasi", "günlük [SURF]", f">= {b['igne_korumasi_en_az']} (sivri uç)", mi.group(1) if mi else "alan yok",
               "-", GECTI if mi and int(mi.group(1)) >= b["igne_korumasi_en_az"] else (BILGI if not mi else KALDI), False)
    else:
        b = bek["v331"]
        T.ekle(ad, "ozellik_ihlali", f"{os.path.basename(arac)} (v33.1: kusur yeniden üretilir)",
               f"yumuşak+teğet >= {b['yumusak_teget_en_az']}", f"yumuşak {yum}, teğet {teg}, keskin {kes}", "-",
               GECTI if ys >= b["yumusak_teget_en_az"] else BILGI, False)


def _aralik_denetimi(ad, man, mesh, yur, o, out, N, L, sc, T):
    """İki karşı duvarın BL'leri aralığa birlikte sığıyor mu; aynı hücre iki taraftan sayılıyor mu."""
    ar = man["aralik"]
    A, B = ar["duvar_a"], ar["duvar_b"]
    fp = mesh.face_patch[yur.faces]
    ia, ib = mesh.patch_index(A), mesh.patch_index(B)
    k = np.minimum(yur.depth, N)
    fon = o.fon
    # yüz başına BL üst noktasının duvar normali yönündeki yüksekliği (mm): düğümler üzerinden maks
    F = len(yur.faces)
    top = np.full(F, 0.0)
    for lev in range(1, N + 1):
        m = k[fon] >= lev
        if not m.any():
            continue
        h = np.einsum("ij,ij->i", o.X[lev][m] - o.X[0][m], o.n_in[fon[m]])
        hm = np.full(F, -np.inf)
        np.maximum.at(hm, fon[m], h)
        top = np.where((k >= lev) & np.isfinite(hm), np.maximum(top, hm), top)
    cad2mm = sc * 1000.0
    req_T = None
    if L["mode"] == "firstHeight":
        r = L["growth"]
        req_T = L["value"] * (N if abs(r - 1) < 1e-12 else (r ** N - 1) / (r - 1)) * cad2mm
    # çift sayılan hücreler
    ca = set(yur.cells[:N, fp == ia].ravel().tolist()) - {-1}
    cb = set(yur.cells[:N, fp == ib].ravel().tolist()) - {-1}
    cift = len(ca & cb)
    sa, sb = out["yamalar"][A], out["yamalar"][B]
    if "g" in ar:
        g = ar["g"] * cad2mm
        ta, tb = float(top[fp == ia].max()), float(top[fp == ib].max())
        fits = ta + tb <= g * (1 + 1e-9) and cift == 0
        T.ekle(ad, "aralik_sigma", f"aralık g={g:.4g} mm ({ar.get('kat')} x T_istenen)",
               "maks BL üstü (A) + maks BL üstü (B) <= g ve iki tarafın ortak hücresi yok",
               f"{ta:.4g} + {tb:.4g} = {ta + tb:.4g} mm; ortak hücre {cift}", "-", GECTI if fits else KALDI)
        for nm, s in ((A, sa), (B, sb)):
            tm = (s.get("toplam_medyan_mm") or {}).get("katman_medyan_toplami")
            T.ekle(ad, f"aralik_sikistirma[{nm}]", f"T_istenen {_fmt(req_T, 4)} mm",
                   "sıkıştırma/sonlandırma raporlanır (1x: daha az katman veya ince BL beklenir, çökme değil)",
                   f"gerçekleşen N histogramı {s['gerceklesen_N_histogrami']}; T medyanı {_fmt(tm, 4)} mm; oran "
                   f"{_fmt(tm / req_T if (tm and req_T) else None, 3)}", "-", BILGI, False)
    else:  # kama: yerel aralık g(x)
        g0, g1, Lx = ar["g0"] * cad2mm, ar["g1"] * cad2mm, ar["L"] * cad2mm
        xc = np.zeros(F)
        cnt = np.bincount(fon, minlength=F)
        xc = np.bincount(fon, o.X[0][:, 0], F) / np.maximum(cnt, 1)
        nb = 20
        edges = np.linspace(0, Lx, nb + 1)
        worst = -np.inf
        for i in range(nb):
            ma = (fp == ia) & (xc >= edges[i]) & (xc < edges[i + 1])
            mb = (fp == ib) & (xc >= edges[i]) & (xc < edges[i + 1])
            if not ma.any() or not mb.any():
                continue
            gmin = g0 - (g0 - g1) * edges[i + 1] / Lx
            worst = max(worst, (top[ma].max() + top[mb].max()) / gmin)
        T.ekle(ad, "aralik_sigma", f"kama g: {g0:.3g} -> {g1:.3g} mm",
               "her x diliminde maks BL üstü (A)+(B) <= yerel min aralık; ortak hücre yok",
               f"en kötü dilim oranı {worst:.3f}; ortak hücre {cift}", "<= 1", GECTI if worst <= 1 + 1e-9 and cift == 0 else KALDI)
        for nm, s in ((A, sa), (B, sb)):
            T.ekle(ad, f"aralik_sikistirma[{nm}]", f"T_istenen {_fmt(req_T, 4)} mm", "sıkıştırma/sonlandırma raporlanır",
                   f"gerçekleşen N histogramı {s['gerceklesen_N_histogrami']}; ilk yükseklik dağılımı "
                   f"{ {k2: _fmt(v, 3) for k2, v in s['ilk_yukseklik_dagilimi_mm'].items() if k2 in ('min', 'medyan', 'maks')} }",
                   "-", BILGI, False)


# ======================================================================================== rapor
def tablo_yaz(T: Tablo, md=None):
    cols = ["test", "denetim", "girdi", "beklenen", "gerceklesen", "tolerans", "durum"]
    if md:
        with open(md, "w", encoding="utf-8") as f:
            f.write("| " + " | ".join(cols) + " |\n|" + "---|" * len(cols) + "\n")
            for r in T.rows:
                f.write("| " + " | ".join(str(r[c]).replace("|", "/") + (" (zorunlu değil)" if c == "durum" and not r["zorunlu"] and r["durum"] == KALDI else "")
                                          for c in cols) + " |\n")
    for r in T.rows:
        z = "" if r["zorunlu"] or r["durum"] != KALDI else " (zorunlu değil)"
        print(f"{r['durum']:6s} {r['test']:24s} {r['denetim']:30s} | beklenen: {r['beklenen']} | gerçekleşen: "
              f"{r['gerceklesen']} | tol: {r['tolerans']}{z}")


def main(argv=None):
    ap = argparse.ArgumentParser(description="BL->TET->POLY kabul testleri (bölüm 9, 19)")
    ap.add_argument("cfg", nargs="*")
    ap.add_argument("--backend", default=os.path.join(ROOT, "polyMesher"))
    ap.add_argument("--hepsi", action="store_true", help="manifestteki bütün testler (v33.1'den itibaren geçerli olması "
                    "gerekenler hariç: --v331)")
    ap.add_argument("--v331", action="store_true",
                    help="--hepsi ile birlikte manifestte \"v331\": true olan testleri de çalıştır (mikro_kose: v33'te "
                         "MESH INVALID beklenir, v33.1'den itibaren geçerli olmalı)")
    ap.add_argument("--v332", action="store_true",
                    help="--hepsi ile birlikte manifestte \"v332\": true olan testleri (cad_dikis*) de çalıştır; ikili "
                         "v33.2 (cadFeatures) kabul edilir: özellik-kenarı ihlali beklentisi 'v332' (yumuşak + teğet <= sınır). "
                         "Bayraksız elle verilen cfg'de beklenti 'v331' (kusur yeniden üretilir: ihlal > sınır; BİLGİ satırı)")
    ap.add_argument("--feat-ihlal", default=None,
                    help="özellik-kenarı ölçüm aracı (varsayılan: tools/feat_ihlal.py, yoksa $PM_FEAT_IHLAL, "
                         "yoksa /home/claude/feat/arac/feat_ihlal.py)")
    ap.add_argument("--varyant", default="mevcut", choices=("mevcut", "first", "ar"))
    ap.add_argument("--is-dizini", default=os.path.join(ACCEPT, "_sonuc"))
    ap.add_argument("--threads", type=int, default=1)
    ap.add_argument("--zaman-asimi", type=float, default=900)
    ap.add_argument("--ornek", type=int, default=3000, help="çakışma denetimi için azami örnek nokta")
    ap.add_argument("--checkmesh", action="store_true", help="OpenFOAM checkMesh de çalıştır")
    ap.add_argument("--kalite-atla", action="store_true")
    ap.add_argument("--json")
    ap.add_argument("--md")
    a = ap.parse_args(argv)
    backend = os.path.abspath(a.backend)
    if not os.path.isfile(backend):
        print(f"backend yok: {backend}", file=sys.stderr)
        return 2
    M = json.load(open(MANIFEST, encoding="utf-8")) if os.path.isfile(MANIFEST) else {"testler": []}
    by_cfg = {}
    for t in M["testler"]:
        for v, fn in t["cfg"].items():
            by_cfg[fn] = (t, v)
    cfgs = []
    if a.hepsi:
        for t in M["testler"]:
            if t.get("v331") and not a.v331:
                continue
            if t.get("v332") and not a.v332:
                continue
            fn = t["cfg"].get(a.varyant)
            if fn:
                cfgs.append(os.path.join(ACCEPT, fn))
        # birim eşleri: önce eş test çalışsın
        cfgs.sort(key=lambda p: 1 if by_cfg[os.path.basename(p)][0].get("birim_esi") else 0)
    for c in a.cfg:
        if not os.path.isfile(c) and os.path.isfile(os.path.join(ACCEPT, c)):
            c = os.path.join(ACCEPT, c)
        cfgs.append(c)
    if not cfgs:
        ap.error("cfg verilmedi (veya --hepsi)")
    T = Tablo()
    sonuclar = {}
    for c in cfgs:
        base = os.path.basename(c)
        man, var = by_cfg.get(base, (None, a.varyant)) if os.path.dirname(os.path.abspath(c)) == ACCEPT else (None, a.varyant)
        print(f"== {base} ...", flush=True)
        try:
            r = testi_calistir(backend, c, man, var, a.is_dizini, T, a, sonuclar)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            T.ekle(os.path.splitext(base)[0], "denetim_hatasi", base, "denetimler çalışır", f"istisna: {e}", "-", KALDI)
            r = {"ad": base, "hata": str(e)}
        sonuclar[r["ad"]] = r
    print()
    tablo_yaz(T, a.md)
    zf = [r for r in T.rows if r["durum"] == KALDI and r["zorunlu"]]
    print(f"\n{len(T.rows)} denetim: {sum(r['durum'] == GECTI for r in T.rows)} geçti, {len(zf)} zorunlu kaldı, "
          f"{sum(r['durum'] == KALDI and not r['zorunlu'] for r in T.rows)} zorunlu olmayan kaldı, "
          f"{sum(r['durum'] == NA for r in T.rows)} N-A, {sum(r['durum'] == BILGI for r in T.rows)} bilgi")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(bl_olcum._jsonable({"backend": backend, "varyant": a.varyant, "toleranslar": TOL, "satirlar": T.rows,
                                          "sonuclar": sonuclar}), f, indent=1, ensure_ascii=False)
    if any(r["denetim"] == "calistirma" and r["durum"] == KALDI for r in T.rows):
        return 2 if not any(r["durum"] == GECTI and r["denetim"] == "calistirma" for r in T.rows) else 1
    return 1 if zf else 0


if __name__ == "__main__":
    sys.exit(main())

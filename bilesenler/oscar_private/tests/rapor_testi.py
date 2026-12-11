#!/usr/bin/env python3
"""OSCAR Private — rapor çıktısı (output.reports) ve sınır türbülans girişleri (viscosity_ratio, k_value,
omega_value) testi (İP-F2).

Kullanım:
    python3 -B tests/rapor_testi.py <cozucu_yolu> [calisma_dizini] [--workbench <ANSYS_WORKBENCH_koku>]
                                    [--catal <foamstudio.json + constant/polyMesh içeren dizin>] [--catal-iter N]

  cozucu_yolu     derlenmiş oscar_private (Linux) ya da .exe (Windows'ta python ile)
  calisma_dizini  test vakalarının kurulduğu dizin (varsayılan $HOME/op_runs_rapor; OP/ DIŞINDA olmalı)
  --workbench K   Workbench kök dizini (workbench/ paketi burada): results_oscar.collect_metrics /
                  parse_dat_last / read_fo_header ile okuma denetimi (R7) ve --catal çevirisi için gerekir
  --catal D       çeviricinin (workbench/engines/oscar_private_foamstudio.translate) çatal modelinden ürettiği
                  vaka: D/foamstudio.json + D/constant/polyMesh çalışma dizinine KOPYALANIR (D'ye yazılmaz),
                  --check'te bilinmeyen anahtar uyarısı olmamalı, N iterasyon (varsayılan 50) koşulur,
                  postProcessing/{mdot_inlet,mdot_ana,mdot_kat2,p_inlet} üretilmeli (R8)

Denetimler (kutu ağı, 600x20 türbülanslı ısıl kanal, 40 iterasyon; kinematik ve mutlak basınç kipi):
  R1  her rapor için postProcessing/<ad>/0/<dosya>.dat var (surfaceFieldValue / volFieldValue / force);
      OpenFOAM biçimi: '#' başlıkları, son başlık '# Time' + sekme + sütun adı; satır sayısı = iterasyon,
      ilk sütun 1..N, sekme ayrımlı, vektörler (x y z)
  R2  son satır = summary.json (1e-9 bağıl): sum(phi) -> mass_flow (kinematik: /rho), areaAverage(p) ->
      p_avg (kinematik: /rho; mutlak: + operating_pressure), areaAverage(T) -> T_avg_area,
      weightedAverage(T) -> T_avg_mass, areaAverage(U) -> U_avg, area -> area, force total -> force,
      total = pressure + viscous
  R3  hacim raporları result.vtu hücre alanlarıyla (volAverage, volIntegrate, min, max, weightedVolAverage)
  R4  yüzey min <= ortalama <= max, facet-average, integral = ortalama * alan, uniformity 0..1
  R5  sınır girişleri: viscosity_ratio -> girişte k = 1.5 (U I)^2, omega = k/(nu r); k_value / omega_value
      doğrudan; çözüm anahtarlar yokken değişmez (türev vaka result.vtu birebir)
  R6  dosyalar koşu başında yeniden oluşturulur (ikinci koşuda satır sayısı yine N); rapor yokken postProcessing
      yazılmaz; hatalı rapor tanımı --check'te çıkış kodu 1; ağda olmayan yama uyarı
  R7  (--workbench) results_oscar.collect_metrics: FoamStudio gösterim değerleri summary ile tutarlı
      (debi = -mass_flow, p = p_avg, kuvvet = force . yön); parse_dat_last / read_fo_header
  R8  (--catal) yukarıda
"""
import json
import os
import re
import shutil
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

SONUC = []


def kayit(senaryo, ad, gecti, ayrinti=""):
    SONUC.append((senaryo, ad, bool(gecti), ayrinti))
    print(f"  [{'GEÇTI' if gecti else 'KALDI'}] {senaryo:12s} {ad}" + (f"  ({ayrinti})" if ayrinti else ""), flush=True)


def calistir(cozucu, args, cwd):
    p = subprocess.run([cozucu] + args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return p.returncode, p.stdout.decode("utf-8", "replace")


def yakin(a, b, tol=1e-9, olcek=0.0):
    return abs(a - b) <= tol * max(abs(a), abs(b), olcek) + 1e-300


RHO, MU = 1.225, 1.7894e-05
N_IT = 40


def kanal(iter_=N_IT, cikti="out"):
    return {
        "schema": "oscar-private-case/1",
        "mesh": {"type": "box", "n": [120, 16, 1], "min": [0, 0, 0], "max": [2.4, 0.1, 0.01],
                 "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "top",
                           "zmin": "frontBack", "zmax": "frontBack"},
                 "types": {"walls": "wall", "top": "wall", "frontBack": "empty"}},
        "physics": {"flow": True, "energy": True, "turbulence": "k-omega-sst"},
        "turbulence": {"intensity": 0.05, "length_scale": 0.007, "prt": 0.85},
        "fluid": {"rho": RHO, "mu": MU, "cp": 1006.43, "k": 0.025727},
        "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0, "temperature": 300},
                       "outlet": {"type": "pressure-outlet", "pressure": 0, "temperature": 300},
                       "walls": {"type": "wall", "thermal": "heat-flux", "heat_flux": 1000},
                       "top": {"type": "wall", "thermal": "adiabatic"}},
        "initial": {"velocity": [5, 0, 0], "temperature": 300},
        "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "T": 0.95, "turbulence": 0.8}},
        "control": {"iterations": iter_, "log_interval": 1000},
        "output": {"dir": cikti},
    }


def raporlar():
    r = []
    for pt in ("inlet", "outlet"):
        r.append({"name": f"mdot_{pt}", "kind": "surface", "operation": "mass-flow-rate", "field": "phi", "patch": pt})
        r.append({"name": f"vdot_{pt}", "kind": "surface", "operation": "volume-flow-rate", "field": "phi", "patch": pt})
        r.append({"name": f"p_{pt}", "kind": "surface", "operation": "area-weighted-average", "field": "p", "patch": pt})
        r.append({"name": f"T_{pt}", "kind": "surface", "operation": "area-weighted-average", "field": "T", "patch": pt})
        r.append({"name": f"Tm_{pt}", "kind": "surface", "operation": "mass-weighted-average", "field": "T", "patch": pt})
        r.append({"name": f"U_{pt}", "kind": "surface", "operation": "area-weighted-average", "field": "U", "patch": pt})
        r.append({"name": f"A_{pt}", "kind": "surface", "operation": "area", "patch": pt})
    for op in ("integral", "sum", "min", "max", "facet-average", "uniformity-index"):
        r.append({"name": f"s_{op}".replace("-", "_"), "kind": "surface", "operation": op, "field": "T", "patch": "outlet"})
    r.append({"name": "ui_U", "kind": "surface", "operation": "uniformity-index", "field": "U", "patch": "outlet"})
    r.append({"name": "k_in", "kind": "surface", "operation": "area-weighted-average", "field": "k", "patch": "inlet"})
    r.append({"name": "w_in", "kind": "surface", "operation": "area-weighted-average", "field": "omega", "patch": "inlet"})
    r.append({"name": "nut_out", "kind": "surface", "operation": "area-weighted-average", "field": "nut", "patch": "outlet"})
    for op in ("volume-average", "volume-integral", "mass-weighted-average", "min", "max"):
        for f in ("p", "T", "U"):
            r.append({"name": f"v_{op}_{f}".replace("-", "_"), "kind": "volume", "operation": op, "field": f})
    r.append({"name": "F_walls", "kind": "force", "operation": "force", "patches": ["walls"]})
    r.append({"name": "F_all", "kind": "force", "operation": "force", "patches": ["walls", "top"]})
    return r


def dat_oku(yol):
    """-> (başlık satırları, veri satırları: [ [zaman, [değerler...]] ], ham satırlar)"""
    bas, veri, ham = [], [], open(yol, encoding="utf-8").read().splitlines()
    for s in ham:
        if s.startswith("#"):
            bas.append(s)
            continue
        hucre = s.split("\t")
        vals = []
        for h in hucre[1:]:
            h = h.strip()
            if h.startswith("("):
                vals.append([float(x) for x in h.strip("()").split()])
            else:
                vals.append(float(h))
        veri.append([hucre[0], vals])
    return bas, veri, ham


def bicim_denetle(sen, ad, yol, n_it, kind):
    bas, veri, ham = dat_oku(yol)
    ok = bool(bas) and bas[-1].startswith("# Time          \t") and len(veri) == n_it
    ok = ok and [int(v[0]) for v in veri] == list(range(1, n_it + 1))
    ok = ok and all(len(v[0]) == 16 for v in veri)
    if kind == "surface":
        ok = ok and bas[0].startswith("# Region type : patch ") and bas[1].startswith("# Faces         : ")
    elif kind == "volume":
        ok = ok and bas[0] == "# Region type : all" and bas[1].startswith("# Cells         : ")
    else:
        ok = ok and bas[0] == "# Force" and len(veri[-1][1]) == 3 and all(len(x) == 3 for x in veri[-1][1])
    return ok, bas, veri


def yama(sm, ad):
    return next(p for p in sm["patches"] if p["name"] == ad)


def senaryo(cozucu, calisma, ad, mutlak, ro):
    print(f"--- {ad}", flush=True)
    kok = os.path.join(calisma, ad)
    shutil.rmtree(kok, ignore_errors=True)
    os.makedirs(kok)
    vj = kanal()
    vj["boundaries"]["inlet"].update({"turb_intensity": 5.0, "viscosity_ratio": 10.0})
    vj["boundaries"]["outlet"].update({"turb_intensity": 5.0, "viscosity_ratio": 10.0})
    pop = 101325.0 if mutlak else 0.0
    vj["output"]["foam"] = {"enabled": False, "pressure": "absolute" if mutlak else "kinematic"}
    if mutlak:
        vj["output"]["foam"]["operating_pressure"] = pop
    vj["output"]["reports"] = raporlar()
    json.dump(vj, open(os.path.join(kok, "c.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["c.json", "--check"], kok)
    kayit(ad, "--check: bilinmeyen anahtar uyarısı yok", rc == 0 and "bilinmeyen anahtar" not in log, log[-300:] if rc else "")
    rc, log = calistir(cozucu, ["c.json"], kok)
    if rc != 0:
        kayit(ad, "çözücü koşusu", False, log[-500:])
        return
    sm = json.load(open(os.path.join(kok, "out", "summary.json")))
    N = sm["iterations"]
    kayit(ad, "çözücü koşusu", rc == 0 and N == N_IT and "Raporlar (" in log)
    pp = os.path.join(kok, "out", "postProcessing")
    son = {}
    bicim_ok, eksik = True, []
    for r in vj["output"]["reports"]:
        dosya = {"surface": "surfaceFieldValue.dat", "volume": "volFieldValue.dat", "force": "force.dat"}[r["kind"]]
        yol = os.path.join(pp, r["name"], "0", dosya)
        if not os.path.isfile(yol):
            eksik.append(r["name"])
            continue
        ok, bas, veri = bicim_denetle(ad, r["name"], yol, N, r["kind"])
        bicim_ok = bicim_ok and ok
        if not ok:
            print("     biçim:", r["name"], bas[-1:], len(veri))
        son[r["name"]] = (bas, veri[-1][1])
    kayit(ad, "R1 dosyalar ve biçim (başlık, N satır, Time 1..N, sekme, vektör)", bicim_ok and not eksik, " ".join(eksik))

    sc = 1.0 if mutlak else 1.0 / RHO
    hatalar = []

    def esit(etiket, a, b, olcek=0.0):
        if not yakin(a, b, 1e-9, olcek):
            hatalar.append(f"{etiket}: {a!r} != {b!r}")

    for pt in ("inlet", "outlet"):
        y = yama(sm, pt)
        esit(f"mdot_{pt}", son[f"mdot_{pt}"][1][0], y["mass_flow"] * sc)
        esit(f"vdot_{pt}", son[f"vdot_{pt}"][1][0], y["mass_flow"] * sc)
        pa = son[f"p_{pt}"][1][0]
        esit(f"p_{pt}", (pa - pop) if mutlak else pa * RHO, y["p_avg"], olcek=1.0)   # çıkışta p_avg = 0
        esit(f"T_{pt}", son[f"T_{pt}"][1][0], y["T_avg_area"])
        esit(f"Tm_{pt}", son[f"Tm_{pt}"][1][0], y["T_avg_mass"])
        for i in range(3):
            esit(f"U_{pt}[{i}]", son[f"U_{pt}"][1][0][i], y["U_avg"][i], olcek=abs(y["U_avg"][0]))
        esit(f"A_{pt}", son[f"A_{pt}"][1][0], y["area"])
    fw = yama(sm, "walls")["force"]
    ft = yama(sm, "top")["force"]
    tot, pr, vi = son["F_walls"][1]
    tot2 = son["F_all"][1][0]
    sk = max(abs(x) for x in fw + ft)
    for i in range(3):
        esit(f"F_walls[{i}]", tot[i], fw[i], olcek=sk)
        esit(f"F_walls p+v[{i}]", pr[i] + vi[i], tot[i], olcek=sk)
        esit(f"F_all[{i}]", tot2[i], fw[i] + ft[i], olcek=sk)
    kayit(ad, "R2 son satır = summary.json (debi, p, T, U, alan, kuvvet; 1e-9 bağıl)", not hatalar, "; ".join(hatalar[:4]))

    # R3 hacim raporları result.vtu ile
    try:
        import numpy as np
        import vturead
        vt = vturead.read(os.path.join(kok, "out", "result.vtu"))
        cell = vt["cell"]
        V = cell.get("cellVolume")
        if V is None:
            raise KeyError("result.vtu: hücre hacmi alanı yok")
        h3 = []
        for f in ("p", "T", "U"):
            a = np.asarray(cell[f], float)
            if f == "p":
                a = a * sc + pop
            Vb = V.reshape(-1, 1) if a.ndim == 2 else V
            beklenen = {"volume-average": (a * Vb).sum(0) / V.sum(), "volume-integral": (a * Vb).sum(0),
                        "mass-weighted-average": (a * Vb).sum(0) / V.sum(), "min": a.min(0), "max": a.max(0)}
            for op, b in beklenen.items():
                d = son[f"v_{op}_{f}".replace("-", "_")][1][0]
                d = np.atleast_1d(np.asarray(d, float))
                b = np.atleast_1d(b)
                olc = float(np.abs(b).max()) if b.size else 1.0
                if not np.allclose(d, b, rtol=1e-9, atol=1e-9 * max(olc, 1e-300)):
                    h3.append(f"{op}({f}) {d} != {b}")
        kayit(ad, "R3 hacim raporları = result.vtu hücre alanları", not h3, "; ".join(h3[:3]))
    except ImportError:
        kayit(ad, "R3 hacim raporları (numpy yok: ATLANDI)", True)
    except KeyError as e:
        kayit(ad, "R3 hacim raporları", False, str(e))

    # R4 tutarlılık
    yo = yama(sm, "outlet")
    mn, mx = son["s_min"][1][0], son["s_max"][1][0]
    av = son["T_outlet"][1][0]
    integ, sm_, fa, ui = son["s_integral"][1][0], son["s_sum"][1][0], son["s_facet_average"][1][0], son["s_uniformity_index"][1][0]
    nf = int(re.search(r"Faces\s*:\s*(\d+)", "\n".join(son["s_sum"][0])).group(1))
    ok4 = mn <= av <= mx and yakin(integ, av * yo["area"]) and yakin(fa, sm_ / nf) and 0.0 <= ui <= 1.0 \
        and 0.0 <= son["ui_U"][1][0] <= 1.0
    kayit(ad, "R4 min<=ort<=max, integral=ort*A, facet-average=sum/N, uniformity 0..1", ok4,
          f"min {mn} ort {av} max {mx} ui {ui}")

    # R5 viscosity_ratio
    k_in, w_in = son["k_in"][1][0], son["w_in"][1][0]
    kb = 1.5 * (5.0 * 0.05) ** 2
    wbek = kb / (MU / RHO * 10.0)
    kayit(ad, "R5 viscosity_ratio: girişte k = 1.5 (U I)^2, omega = k/(nu r)", yakin(k_in, kb) and yakin(w_in, wbek),
          f"k {k_in} / {kb}, omega {w_in} / {wbek}")

    # R6 yeniden oluşturma
    rc, log = calistir(cozucu, ["c.json"], kok)
    _, veri, _ = dat_oku(os.path.join(pp, "mdot_inlet", "0", "surfaceFieldValue.dat"))
    kayit(ad, "R6 ikinci koşuda dosya yeniden oluşturuldu (satır sayısı N)", rc == 0 and len(veri) == N, f"{len(veri)} satır")

    if ro is not None:
        r7(ad, kok, sm, vj, mutlak, pop, ro)


def r7(ad, kok, sm, vj, mutlak, pop, ro):
    case = __import__("pathlib").Path(kok, "out")
    model = {"general": {"operating_pressure": pop or 101325.0, "solver_type": "pressure-based"},
             "models": {"energy": True},
             "materials": [{"name": "air", "density": RHO}], "cell_zones": [{"material": "air"}],
             "reports": [
                 {"name": "mdot_inlet", "kind": "surface", "operation": "mass-flow-rate", "quantity": "p", "surfaces": ["inlet"]},
                 {"name": "p_inlet", "kind": "surface", "operation": "area-weighted-average", "quantity": "p", "surfaces": ["inlet"]},
                 {"name": "T_outlet", "kind": "surface", "operation": "area-weighted-average", "quantity": "T", "surfaces": ["outlet"]},
                 {"name": "F_walls", "kind": "force", "operation": "force", "surfaces": ["walls"], "direction": [1, 0, 0]},
                 {"name": "v_volume_average_T", "kind": "volume", "operation": "volume-average", "quantity": "T"}]}
    solver = "rhoSimpleFoam" if mutlak else "simpleFoam"
    log = []
    m = ro.collect_metrics(case, model, solver, log=log.append)
    yi = yama(sm, "inlet")
    beklenen = {"mdot_inlet": -yi["mass_flow"], "p_inlet": yi["p_avg"], "T_outlet": yama(sm, "outlet")["T_avg_area"],
                "F_walls": yama(sm, "walls")["force"][0]}
    h = [f"{k}: {m.get(k)!r} != {v!r}" for k, v in beklenen.items() if k not in m or not yakin(m[k], v, 1e-9, 1e-6)]
    h += [f"eksik {k}" for k in ("v_volume_average_T",) if k not in m]
    kayit(ad, "R7 results_oscar.collect_metrics = summary (debi -mass_flow, p_avg, T, kuvvet.x)", not h and not log,
          "; ".join(h + log)[:400])
    row = ro.parse_dat_last(case / "postProcessing" / "F_walls" / "0" / "force.dat")
    hdr = ro.read_fo_header(case, "F_walls", "force.dat")
    hdr2 = ro.read_fo_header(case, "p_inlet", "surfaceFieldValue.dat")
    kayit(ad, "R7 parse_dat_last (10 sayı) / read_fo_header (Time ilk sütun)",
          row is not None and len(row) == 10 and row[0] == sm["iterations"] and hdr[:1] == ["Time"]
          and hdr2 == ["Time", "areaAverage(p)"], f"{len(row or [])} {hdr2}")


def deger_senaryosu(cozucu, calisma):
    ad = "k_omega_deger"
    print(f"--- {ad}", flush=True)
    kok = os.path.join(calisma, ad)
    shutil.rmtree(kok, ignore_errors=True)
    os.makedirs(kok)
    vj = kanal(iter_=5)
    vj["boundaries"]["inlet"].update({"k_value": 0.123, "omega_value": 456.0})
    vj["output"]["reports"] = [
        {"name": "k_in", "kind": "surface", "operation": "area-weighted-average", "field": "k", "patch": "inlet"},
        {"name": "w_in", "kind": "surface", "operation": "area-weighted-average", "field": "omega", "patch": "inlet"}]
    json.dump(vj, open(os.path.join(kok, "c.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["c.json"], kok)
    pp = os.path.join(kok, "out", "postProcessing")
    k = dat_oku(os.path.join(pp, "k_in", "0", "surfaceFieldValue.dat"))[1][-1][1][0] if rc == 0 else None
    w = dat_oku(os.path.join(pp, "w_in", "0", "surfaceFieldValue.dat"))[1][-1][1][0] if rc == 0 else None
    kayit(ad, "R5 k_value / omega_value girişte doğrudan", rc == 0 and k == 0.123 and w == 456.0, f"k {k} omega {w}")
    # geçersiz değer
    vj["boundaries"]["inlet"]["omega_value"] = -1
    json.dump(vj, open(os.path.join(kok, "c2.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["c2.json", "--check"], kok)
    kayit(ad, "R5 omega_value <= 0 -> --check çıkış kodu 1", rc == 1 and "omega_value" in log)


def anahtar_yok_senaryosu(cozucu, calisma):
    ad = "anahtar_yok"
    print(f"--- {ad}", flush=True)
    sonuc = {}
    for alt, ekle in (("yok", None), ("rapor", "rapor")):
        kok = os.path.join(calisma, ad + "_" + alt)
        shutil.rmtree(kok, ignore_errors=True)
        os.makedirs(kok)
        vj = kanal(iter_=15)
        if ekle:
            vj["output"]["reports"] = raporlar()
        json.dump(vj, open(os.path.join(kok, "c.json"), "w"), indent=1)
        rc, log = calistir(cozucu, ["c.json"], kok)
        sonuc[alt] = (rc, open(os.path.join(kok, "out", "result.vtu"), "rb").read() if rc == 0 else b"",
                      os.path.isdir(os.path.join(kok, "out", "postProcessing")))
    kayit(ad, "R6 rapor yokken postProcessing yazılmaz", sonuc["yok"][0] == 0 and not sonuc["yok"][2])
    kayit(ad, "R6 raporlar çözümü değiştirmez (result.vtu birebir)",
          sonuc["yok"][1] != b"" and sonuc["yok"][1] == sonuc["rapor"][1])
    # viscosity_ratio yokken (yalnız turb_intensity) eski davranış: aynı vaka + bilinmeyen alan yok
    kok = os.path.join(calisma, ad + "_hata")
    shutil.rmtree(kok, ignore_errors=True)
    os.makedirs(kok)
    vj = kanal(iter_=3)
    vj["output"]["reports"] = [{"name": "x", "kind": "surface", "operation": "ortalama", "field": "p", "patch": "inlet"}]
    json.dump(vj, open(os.path.join(kok, "c.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["c.json", "--check"], kok)
    kayit(ad, "R6 tanınmayan işlem -> --check çıkış kodu 1", rc == 1 and "operation" in log)
    vj["output"]["reports"] = [{"name": "x", "kind": "surface", "operation": "sum", "field": "p", "patch": "yok_boyle"},
                               {"name": "y", "kind": "force", "patches": ["walls", "outlet"]}]
    json.dump(vj, open(os.path.join(kok, "c.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["c.json", "--check"], kok)
    kayit(ad, "R6 ağda olmayan yama / duvar olmayan kuvvet yaması -> uyarı", rc == 0 and "'yok_boyle' ağda yok" in log
          and "duvar değil" in log)


def catal_senaryosu(cozucu, calisma, kaynak, wbkok, n_it):
    ad = "catal"
    print(f"--- {ad}", flush=True)
    sys.path.insert(0, wbkok)
    from workbench.engines import oscar_private_foamstudio as T
    kok = os.path.join(calisma, ad)
    shutil.rmtree(kok, ignore_errors=True)
    os.makedirs(os.path.join(kok, "constant"))
    os.makedirs(os.path.join(kok, "0"))
    shutil.copytree(os.path.join(kaynak, "constant", "polyMesh"), os.path.join(kok, "constant", "polyMesh"))
    md = json.load(open(os.path.join(kaynak, "foamstudio.json"), encoding="utf-8"))
    txt = open(os.path.join(kok, "constant", "polyMesh", "boundary"), encoding="utf-8").read()
    pts = re.findall(r"(\w+)\s*\{\s*type\s+(\w+);", txt)
    case, iss = T.translate(md, pts)
    case["control"]["iterations"] = n_it
    json.dump(case, open(os.path.join(kok, "oscar_private.json"), "w"), indent=1)
    rc, log = calistir(cozucu, ["oscar_private.json", "--check"], kok)
    kayit(ad, "R8 --check: bilinmeyen anahtar uyarısı yok", rc == 0 and "bilinmeyen anahtar" not in log,
          "; ".join(l for l in log.splitlines() if "UYARI" in l)[:300])
    rc, log = calistir(cozucu, ["oscar_private.json"], kok)
    sm = json.load(open(os.path.join(kok, "results", "summary.json"))) if rc == 0 else {}
    pp = os.path.join(kok, "postProcessing")
    adlar = ("mdot_inlet", "mdot_ana", "mdot_kat2", "p_inlet")
    var = [a for a in adlar if os.path.isfile(os.path.join(pp, a, "0", "surfaceFieldValue.dat"))]
    kayit(ad, f"R8 {n_it} iterasyon: postProcessing/{{{','.join(adlar)}}} üretildi", rc == 0 and len(var) == 4, " ".join(var))
    if rc != 0 or len(var) != 4:
        return
    rho = case["fluid"]["rho"]
    kin = case["output"]["foam"]["pressure"] == "kinematic"
    sc = 1.0 / rho if kin else 1.0
    yp = {"mdot_inlet": "inlet", "mdot_ana": "outlet_ana", "mdot_kat2": "outlet_kat2"}
    h = []
    for a, p in yp.items():
        _, veri, _ = dat_oku(os.path.join(pp, a, "0", "surfaceFieldValue.dat"))
        if len(veri) != n_it or not yakin(veri[-1][1][0], yama(sm, p)["mass_flow"] * sc):
            h.append(f"{a} {veri[-1][1][0]} / {yama(sm, p)['mass_flow'] * sc}")
    _, veri, _ = dat_oku(os.path.join(pp, "p_inlet", "0", "surfaceFieldValue.dat"))
    pin = veri[-1][1][0] * (rho if kin else 1.0) - (0.0 if kin else case["output"]["foam"].get("operating_pressure", 101325))
    if not yakin(pin, yama(sm, "inlet")["p_avg"]):
        h.append(f"p_inlet {pin} / {yama(sm, 'inlet')['p_avg']}")
    kayit(ad, "R8 son satırlar = summary.json (1e-9 bağıl)", not h, "; ".join(h))
    from workbench.engines import results_oscar as ro
    m = ro.collect_metrics(__import__("pathlib").Path(kok), md, "simpleFoam" if kin else "rhoSimpleFoam")
    b = {"mdot_inlet": -yama(sm, "inlet")["mass_flow"], "p_inlet": yama(sm, "inlet")["p_avg"]}
    h = [f"{k} {m.get(k)} / {v}" for k, v in b.items() if k not in m or not yakin(m[k], v, 1e-9, 1e-9)]
    kayit(ad, "R8 collect_metrics (çatal modeli) = summary", not h and all(k in m for k in adlar), "; ".join(h) + f" {sorted(m)}")


def main(argv):
    if not argv or argv[0].startswith("--"):
        print(__doc__)
        return 2
    cozucu = os.path.abspath(argv[0])
    calisma = os.path.join(os.path.expanduser("~"), "op_runs_rapor")
    wbkok, catal, catal_it = None, None, 50
    i = 1
    while i < len(argv):
        if argv[i] == "--workbench" and i + 1 < len(argv):
            wbkok = os.path.abspath(argv[i + 1]); i += 1
        elif argv[i] == "--catal" and i + 1 < len(argv):
            catal = os.path.abspath(argv[i + 1]); i += 1
        elif argv[i] == "--catal-iter" and i + 1 < len(argv):
            catal_it = int(argv[i + 1]); i += 1
        elif not argv[i].startswith("--"):
            calisma = os.path.abspath(argv[i])
        i += 1
    op = os.path.realpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
    if os.path.realpath(calisma).startswith(op + os.sep) or os.path.realpath(calisma) == op:
        print("HATA: çalışma dizini OP/ içinde olamaz")
        return 2
    os.makedirs(calisma, exist_ok=True)
    ro = None
    if wbkok:
        sys.path.insert(0, wbkok)
        from workbench.engines import results_oscar as ro  # noqa: F811
    senaryo(cozucu, calisma, "kinematik", False, ro)
    senaryo(cozucu, calisma, "mutlak", True, ro)
    deger_senaryosu(cozucu, calisma)
    anahtar_yok_senaryosu(cozucu, calisma)
    if catal:
        if not wbkok:
            kayit("catal", "R8 --catal için --workbench gerekli", False)
        else:
            catal_senaryosu(cozucu, calisma, catal, wbkok, catal_it)
    n_ok = sum(1 for s in SONUC if s[2])
    print(f"\nToplam {len(SONUC)} denetim, {n_ok} geçti, {len(SONUC) - n_ok} kaldı")
    print("GENEL:", "GEÇTI" if n_ok == len(SONUC) else "KALDI")
    return 0 if n_ok == len(SONUC) else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

#!/usr/bin/env python3
"""OSCAR Private — HDF5 kayıt (.ocas.h5 / .odat.h5) ve restart testi (Faz 0, G0 kapısı).

Kullanım: python3 -B tests/hdf5_restart_testi.py <oscar_private ikilisi> [çalışma dizini] [--hizli]
İkili HDF5 ile derlenmiş olmalı (bash ucuncu_taraf/hdf5_derle.sh && bash derle.sh). Okuma denetimleri için h5py + numpy
gerekir (yoksa ilgili denetimler ATLANIR ve bu yazılır); XDMF denetimi için vtk (isteğe bağlı).

Denetimler (vaka: 3B kutu kanal, 40x12x8 = 3840 hücre, k-ω SST + enerji; ayrıca k-ε):
  R1  seri: 60 iterasyon kesintisiz == 30 + restart 30  (PCG; result.vtu, boundary.vtp, residuals.csv, summary BİT AYNI)
  R2  aynı (k-ε: modelin kendi alanı ε kayda girer)
  R3  --np 4: 60 kesintisiz == 30 + restart 30 (--np 4)   BİT AYNI
  R4  4 rank'la yazılan ağ (ocas) seriyle yazılanla BİT AYNI (rank sayısından bağımsız global sıra; XDMF topolojisi dahil)
  G0  4 rank'la (--np 4) yazılan kayıttan 1 rank (seri), 16 rank (--np 16) ve küme TCP 16 rank (--decompose 16) ile
      sürdürülen çözümler yakınsar ve kesintisiz seri çözümle aynıdır (bağıl fark < 1e-7; kesintisiz --np 4 ile aynı düzey)
  K1  küme TCP 4 rank birleştiricilerle (sırayla) yazar; seri restart okur ve sürdürür (R1 gibi BİT AYNI değil: dağıtık
      PCG; yalnız açılır ve yakınsar)
  B1  bozuk veri dosyası (bir bayt değişmiş) restart'ta açık hata verir (sağlama / Fletcher-32)
  B2  başka ağın kaydı restart'ta açık hata verir (ağ boyutu / topoloji sağlaması)
  M1  mesh.type = "ocas" ile kayıttaki ağdan okunan vaka, kutu ağıyla aynı sonucu verir (BİT AYNI)
  X1  XDMF eki VTK ile okunur: hücre sayısı, toplam hacim, alan adları (vtk yoksa ATLANIR)
  W1  write_interval + keep: ara kayıtlar yazılır, en yeni 'keep' tanesi kalır
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile

OP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
KUME = os.name != "nt"   # küme TCP denetimleri Slurm ortam değişkenleri benzetimiyle (Linux)
fails = 0
try:
    import numpy as np
    import h5py
except Exception:   # noqa: BLE001
    np = h5py = None


def check(ok, what):
    global fails
    print(('  [OK]   ' if ok else '  [HATA] ') + what, flush=True)
    if not ok:
        fails += 1


def skip(what):
    print('  [ATLA] ' + what, flush=True)


BASE = {
    "schema": "oscar-private-case/1",
    "mesh": {"type": "box", "n": [40, 12, 8], "min": [0, 0, 0], "max": [1.0, 0.1, 0.06],
             "faces": {"xmin": "inlet", "xmax": "outlet", "ymin": "walls", "ymax": "walls", "zmin": "walls", "zmax": "walls"},
             "types": {"walls": "wall"}},
    "physics": {"flow": True, "energy": True, "turbulence": "k-omega-sst"},
    "turbulence": {"intensity": 0.05, "length_scale": 0.007, "prt": 0.85},
    "fluid": {"rho": 1.225, "mu": 1.7894e-05, "cp": 1006.43, "k": 0.025727},
    "boundaries": {"inlet": {"type": "velocity-inlet", "velocity_magnitude": 5.0, "temperature": 300},
                   "outlet": {"type": "pressure-outlet", "pressure": 0, "temperature": 300},
                   "walls": {"type": "wall", "thermal": "heat-flux", "heat_flux": 1000}},
    "initial": {"velocity": [5, 0, 0], "temperature": 300},
    "numerics": {"convection": "linearUpwind", "relax": {"U": 0.7, "p": 0.3, "T": 0.95, "turbulence": 0.8},
                 "pressure_solver": "PCG"},
    "control": {"iterations": 60, "tolerance": {"U": 1e-12, "p": 1e-12, "T": 1e-14, "turbulence": 1e-12},
                "log_interval": 1000},
    "output": {"dir": "OUT", "hdf5": {"enabled": True}},
}


def case(work, name, iters, out, restart=None, sub=None, **edits):
    c = json.loads(json.dumps(BASE))
    c["control"]["iterations"] = iters
    c["output"]["dir"] = out
    if restart:
        c["restart"] = {"file": restart}
    for path, val in edits.items():
        d = c
        keys = path.split("__")
        for k in keys[:-1]:
            d = d.setdefault(k, {})
        d[keys[-1]] = val
    if sub:   # küme vakaları: processor dizinleri vaka kökünde, her küme vakası kendi alt dizininde
        work = os.path.join(work, sub)
        os.makedirs(work, exist_ok=True)
    p = os.path.join(work, name + ".json")
    with open(p, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=1)
    return p


def run(exe, args, cwd, log, env=None):
    with open(os.path.join(cwd, log), "w") as f:
        r = subprocess.run([exe] + args, cwd=cwd, stdout=f, stderr=subprocess.STDOUT, env=env, timeout=1800)
    return r.returncode


def tail(cwd, log, n=3):
    with open(os.path.join(cwd, log), encoding="utf-8", errors="replace") as f:
        return "".join(f.readlines()[-n:]).strip()


def same_files(a, b, names):
    bad = []
    for n in names:
        pa, pb = os.path.join(a, n), os.path.join(b, n)
        if not (os.path.exists(pa) and os.path.exists(pb)):
            bad.append(n + " (yok)")
            continue
        if n == "summary.json":
            ja, jb = json.load(open(pa, encoding="utf-8")), json.load(open(pb, encoding="utf-8"))
            ja.pop("elapsed_s", None)
            jb.pop("elapsed_s", None)
            if ja != jb:
                bad.append(n)
        elif open(pa, "rb").read() != open(pb, "rb").read():
            bad.append(n)
    return bad


def rel_diff(fa, fb, keys):
    out = {}
    with h5py.File(fa) as a, h5py.File(fb) as b:
        for k in keys:
            x, y = a["cells/" + k][...], b["cells/" + k][...]
            out[k] = float(np.max(np.abs(x - y)) / max(np.max(np.abs(y)), 1e-300))
    return out


def tcp_cluster(exe, work, casefile, P, extra, log):
    secret = os.path.join(work, "sir")
    if not os.path.exists(secret):
        subprocess.run([exe, "--make-secret", secret], check=True, capture_output=True)
    port = 26000 + (os.getpid() * 7 + P) % 3000
    procs = []
    for r in range(P):
        env = {k: v for k, v in os.environ.items() if not k.startswith(("SLURM", "PBS", "OSCAR"))}
        env.update({"SLURM_PROCID": str(r), "SLURM_NTASKS": str(P), "SLURM_JOB_NODELIST": "localhost", "SLURM_JOB_ID": "77"})
        f = open(os.path.join(work, f"{log}.{r}"), "w")
        procs.append((subprocess.Popen([exe, casefile, "--comm", "tcp", "--secret-file", secret, "--port", str(port)] + extra,
                                       cwd=work, env=env, stdout=f, stderr=subprocess.STDOUT), f))
    rc = 0
    for p, f in procs:
        try:
            p.wait(timeout=1800)
        except subprocess.TimeoutExpired:
            for q, _ in procs:
                q.kill()
            rc = 99
        f.close()
        rc = rc or p.returncode
    return rc


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    if not args:
        sys.exit(__doc__)
    exe = os.path.abspath(args[0])
    work = os.path.abspath(args[1]) if len(args) > 1 else tempfile.mkdtemp(prefix="op_h5_")
    if os.path.exists(work):
        shutil.rmtree(work)
    os.makedirs(work)
    print(f"İkili: {exe}\nÇalışma dizini: {work}")
    if h5py is None:
        print("UYARI: h5py/numpy yok: alan karşılaştırmaları (R4, G0) atlanacak")
    files = ["result.vtu", "boundary.vtp", "residuals.csv", "summary.json"]

    # ---- R1 / R2: seri bit aynı restart
    for tag, model in (("R1", "k-omega-sst"), ("R2", "k-epsilon")):
        print(f"== {tag}: seri 60 == 30 + restart 30 ({model})")
        s = case(work, f"{tag}_s", 60, f"o{tag}_s", physics__turbulence=model)
        h = case(work, f"{tag}_h", 30, f"o{tag}_h", physics__turbulence=model)
        c = case(work, f"{tag}_c", 30, f"o{tag}_c", restart=f"o{tag}_h/oscar.odat.h5", physics__turbulence=model)
        rc = [run(exe, [x], work, os.path.basename(x) + ".log") for x in (s, h, c)]
        check(rc == [0, 0, 0], f"{tag}: üç koşu başarılı (çıkış {rc})")
        bad = same_files(os.path.join(work, f"o{tag}_s"), os.path.join(work, f"o{tag}_c"), files)
        check(not bad, f"{tag}: kesintisiz ve restart'lı sonuç BİT AYNI" + (f" (farklı: {bad})" if bad else ""))

    # ---- R3: --np 4 bit aynı restart
    print("== R3: --np 4: 60 == 30 + restart 30")
    s = case(work, "R3_s", 60, "oR3_s")
    h = case(work, "R3_h", 30, "oR3_h")
    c = case(work, "R3_c", 30, "oR3_c", restart="oR3_h/oscar.odat.h5")
    rc = [run(exe, [x, "--np", "4"], work, os.path.basename(x) + ".log") for x in (s, h, c)]
    check(rc == [0, 0, 0], f"R3: üç koşu başarılı (çıkış {rc})")
    bad = same_files(os.path.join(work, "oR3_s"), os.path.join(work, "oR3_c"), files)
    check(not bad, "R3: --np 4 kesintisiz ve restart'lı sonuç BİT AYNI" + (f" (farklı: {bad})" if bad else ""))

    # ---- R4: ağ dosyası rank sayısından bağımsız
    print("== R4: 4 rank'la yazılan .ocas.h5 == seri yazılan")
    if h5py is not None:
        with h5py.File(os.path.join(work, "oR3_h/oscar.ocas.h5")) as a, h5py.File(os.path.join(work, "oR1_h/oscar.ocas.h5")) as b:
            keys = ["points", "faces", "faces_offsets", "owner", "neighbour", "patch_start", "patch_size",
                    "xdmf_topology", "xdmf_topology_offsets"]
            bad = [k for k in keys if not np.array_equal(a["mesh/" + k][...], b["mesh/" + k][...])]
            check(not bad, "R4: ağ veri kümeleri BİT AYNI" + (f" (farklı: {bad})" if bad else ""))
            check(a.attrs["writer_ranks"] == 4 and b.attrs["writer_ranks"] == 1, "R4: writer_ranks özniteliği 4 / 1")
            check(a.attrs["mesh_owner_checksum"] == b.attrs["mesh_owner_checksum"], "R4: ağ sağlamaları aynı")
            check(len(str(a.attrs["git_commit"])) > 0 and str(a.attrs["format"]) == "OSCAR-H5", "R4: biçim / sürüm öznitelikleri")
    else:
        skip("R4 (h5py yok)")

    # ---- G0: 4 rank yaz, 1 / 16 / küme 16 rank ile sürdür
    print("== G0: 4 rank'la yazılan kayıttan 1, 16 ve küme TCP 16 rank ile sürdürme")
    tol = {"U": 1e-10, "p": 1e-10, "T": 1e-12, "turbulence": 1e-10}
    ref = case(work, "G0_ref", 1500, "oG0_ref", control__tolerance=tol, numerics__pressure_solver="GAMG")
    np4 = case(work, "G0_np4", 1500, "oG0_np4", control__tolerance=tol, numerics__pressure_solver="GAMG")
    w4 = case(work, "G0_w4", 40, "oG0_w4", control__tolerance=tol, numerics__pressure_solver="GAMG")
    c1 = case(work, "G0_c1", 1460, "oG0_c1", restart="oG0_w4/oscar.odat.h5", control__tolerance=tol,
              numerics__pressure_solver="GAMG")
    c16 = case(work, "G0_c16", 1460, "oG0_c16", restart="oG0_w4/oscar.odat.h5", control__tolerance=tol,
               numerics__pressure_solver="GAMG")
    ck16 = case(work, "G0_ck16", 1460, os.path.join(work, "oG0_ck16"), restart=os.path.join(work, "oG0_w4/oscar.odat.h5"),
                sub="kume16", control__tolerance=tol, numerics__pressure_solver="GAMG")
    rc = [run(exe, [ref], work, "G0_ref.log"), run(exe, [np4, "--np", "4"], work, "G0_np4.log"),
          run(exe, [w4, "--np", "4"], work, "G0_w4.log"), run(exe, [c1], work, "G0_c1.log"),
          run(exe, [c16, "--np", "16"], work, "G0_c16.log")]
    check(rc == [0] * 5, f"G0: koşular başarılı (çıkış {rc})")
    # küme: --decompose 16, sonra 16 TCP rank (her biri yalnız kendi processor dizinini okur; kayıt globalden seçer)
    kd = os.path.dirname(ck16)
    if KUME:
        rcd = run(exe, [ck16, "--decompose", "16"], kd, "G0_dec.log")
        rck = tcp_cluster(exe, kd, ck16, 16, [], "G0_ck16.log") if rcd == 0 else -1
        check(rcd == 0 and rck == 0, f"G0: küme TCP 16 rank restart koştu (decompose {rcd}, küme {rck})")
    else:
        skip("G0 küme TCP 16 rank (yalnız Linux: Slurm benzetimi)")
    if h5py is not None:
        R = os.path.join(work, "oG0_ref/oscar.odat.h5")
        with h5py.File(os.path.join(work, "oG0_w4/oscar.odat.h5")) as w:
            check(int(w.attrs["writer_ranks"]) == 4 and int(w.attrs["iteration"]) == 40, "G0: kayıt 4 rank'la, 40. iterasyonda yazıldı")
        keys = ["U", "p", "T", "k", "omega"]
        base = rel_diff(os.path.join(work, "oG0_np4/oscar.odat.h5"), R, keys)
        print("     kesintisiz --np 4 / kesintisiz seri: " + "  ".join(f"{k} {v:.1e}" for k, v in base.items()))
        runs = [("oG0_c1", "4 -> 1 rank"), ("oG0_c16", "4 -> 16 rank (--np)")]
        if KUME:
            runs.append(("oG0_ck16", "4 -> 16 rank (küme TCP)"))
        for name, label in runs:
            p = os.path.join(work, name, "oscar.odat.h5")
            if not os.path.exists(p):
                check(False, f"G0: {label}: veri dosyası yok")
                continue
            d = rel_diff(p, R, keys)
            with h5py.File(p) as f:
                it, wr = int(f.attrs["iteration"]), int(f.attrs["writer_ranks"])
            worst = max(d.values())
            check(worst < 1e-7, f"G0: {label} (iterasyon {it}, yazan {wr} rank) / kesintisiz seri: en büyük bağıl fark {worst:.1e} < 1e-7  ["
                  + "  ".join(f"{k} {v:.1e}" for k, v in d.items()) + "]")
    else:
        skip("G0 alan karşılaştırması (h5py yok)")

    # ---- K1: küme TCP 4 rank yazar (birleştiriciler sırayla), seri okur
    print("== K1: küme TCP 4 rank yazar, seri restart sürdürür")
    if not KUME:
        skip("K1 (yalnız Linux: Slurm benzetimi)")
    k4 = KUME and case(work, "K1_w", 30, os.path.join(work, "oK1_w"), sub="kume4", output__hdf5={"enabled": True, "aggregators": 3})
    rck = -1
    if KUME:
        kd = os.path.dirname(k4)
        rcd = run(exe, [k4, "--decompose", "4"], kd, "K1_dec.log")
        rck = tcp_cluster(exe, kd, k4, 4, [], "K1_w.log") if rcd == 0 else -1
        kc = case(work, "K1_c", 30, "oK1_c", restart="oK1_w/oscar.odat.h5")
        rcs = run(exe, [kc], work, "K1_c.log")
        check(rcd == 0 and rck == 0 and rcs == 0, f"K1: küme yazdı, seri sürdürdü (decompose {rcd}, küme {rck}, seri {rcs})")
    if KUME and h5py is not None and rck == 0:
        with h5py.File(os.path.join(work, "oK1_w/oscar.ocas.h5")) as a, h5py.File(os.path.join(work, "oR1_h/oscar.ocas.h5")) as b:
            same = all(np.array_equal(a["mesh/" + k][...], b["mesh/" + k][...]) for k in ("points", "faces", "owner", "neighbour"))
            check(same, "K1: küme (3 birleştirici) ağ dosyası seriyle BİT AYNI")

    # ---- B1: bozuk dosya
    print("== B1 / B2: bozuk ve yanlış ağlı kayıt")
    src = os.path.join(work, "oR1_h/oscar.odat.h5")
    bad = os.path.join(work, "bozuk.odat.h5")
    data = bytearray(open(src, "rb").read())
    if h5py is not None:   # /cells/p veri kümesinin ortasına dokun (üstveri değil)
        with h5py.File(src) as f:
            off = f["cells/p"].id.get_offset() if f["cells/p"].chunks is None else f["cells/p"].id.get_chunk_info(0).byte_offset
    else:
        off = len(data) // 2
    data[off + 64] ^= 0xFF
    open(bad, "wb").write(bytes(data))
    b1 = case(work, "B1", 5, "oB1", restart="bozuk.odat.h5")
    rc = run(exe, [b1], work, "B1.log")
    t = tail(work, "B1.log", 40)
    check(rc == 1 and ("sağlama" in t or "okuma" in t or "bozuk" in t), f"B1: bozuk dosya reddedildi (çıkış {rc}): {t.splitlines()[-1] if t else ''}")
    b2 = case(work, "B2", 5, "oB2", restart=os.path.join(work, "oR1_h/oscar.odat.h5"), mesh__n=[40, 12, 6])
    rc = run(exe, [b2], work, "B2.log")
    t = tail(work, "B2.log", 40)
    check(rc == 1 and "ağ uyuşmuyor" in t, f"B2: başka ağın kaydı reddedildi (çıkış {rc}): {t.splitlines()[-1] if t else ''}")

    # ---- M1: mesh.type ocas
    print("== M1: mesh.type = ocas")
    m1 = case(work, "M1", 30, "oM1")
    with open(m1, encoding="utf-8") as f:
        c = json.load(f)
    c["mesh"] = {"type": "ocas", "path": "oR1_h/oscar.ocas.h5"}
    with open(m1, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=1)
    rc = run(exe, [m1], work, "M1.log")
    bad = same_files(os.path.join(work, "oR1_h"), os.path.join(work, "oM1"), ["result.vtu", "residuals.csv"])
    check(rc == 0 and not bad, "M1: .ocas.h5'ten okunan ağla sonuç kutu ağıyla BİT AYNI" + (f" (farklı: {bad})" if bad else ""))

    # ---- X1: XDMF
    print("== X1: XDMF eki (VTK)")
    try:
        import vtk
        from vtk.util import numpy_support as ns
        r = vtk.vtkXdmfReader()
        r.SetFileName(os.path.join(work, "oR3_h/oscar.xmf"))
        r.Update()
        g = r.GetOutputDataObject(0)
        if g.IsA("vtkMultiBlockDataSet"):
            g = g.GetBlock(0)
        cs = vtk.vtkCellSizeFilter()
        cs.SetInputData(g)
        cs.SetComputeVolume(True)
        cs.Update()
        vol = ns.vtk_to_numpy(cs.GetOutput().GetCellData().GetArray("Volume"))
        names = [g.GetCellData().GetArrayName(i) for i in range(g.GetCellData().GetNumberOfArrays())]
        check(g.GetNumberOfCells() == 3840 and abs(vol.sum() - 0.006) < 1e-12 and vol.min() > 0
              and {"U", "p", "T", "k", "omega"} <= set(names),
              f"X1: VTK {vtk.vtkVersion.GetVTKVersion()} okudu: {g.GetNumberOfCells()} çokyüzlü, hacim {vol.sum():.6g}, alanlar {names}")
    except ImportError:
        skip("X1 (vtk yok)")

    # ---- W1: write_interval + keep
    print("== W1: write_interval + keep")
    w1 = case(work, "W1", 50, "oW1", output__hdf5={"enabled": True, "write_interval": 10, "keep": 2})
    rc = run(exe, [w1], work, "W1.log")
    got = sorted(f for f in os.listdir(os.path.join(work, "oW1")) if f.endswith(".odat.h5"))
    check(rc == 0 and got == ["oscar-000040.odat.h5", "oscar-000050.odat.h5", "oscar.odat.h5"], f"W1: ara kayıtlar {got}")

    print(f"\nSONUÇ: {'GEÇTİ' if fails == 0 else f'{fails} HATA'}")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()

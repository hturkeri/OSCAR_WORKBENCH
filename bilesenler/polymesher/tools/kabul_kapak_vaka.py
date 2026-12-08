#!/usr/bin/env python3
"""``mikro_kose`` kabul vakasını (gen5 kesiti: kapak üçgeni) bir polyMesher ikilisiyle koşar ve denetler.

Adımlar (her biri ayrı iş dizininde, kaynak dosyalar kopyalanır):
  1. yüzey  : cfg + ``surfaceOnly yuzey.vtk``  (~0.1 s) -> tools/yuzey_kapak_tara.py ile kapak / mikro kenar / dik üçgen
  2. çekirdek: mikro_kose_bl_yok.cfg tam koşu    (~1 s)   -> ``RESULT:`` satırı
  3. BL     : mikro_kose[_first].cfg tam koşu    (v33: 1-3 dk, onarım döngüleri; düzeltilmiş yapıda ~20 s) (--bl)

Beklenti (--bekle):
  v33   (varsayılan) ham yüzeyde 1 kapak + 8 iğne + 4 mikro kenar; tam koşular ``MESH INVALID``
  v331  ham yüzeyde aynı kapak (surfaceOnly temizlikten önce yazılır; --yuzey-kapak-yok ile 0 beklenir) ve tam koşular
        geçerli (``mesh valid``)

Çıkış kodu: 0 beklentiler sağlandı; 1 en az biri sağlanmadı; 2 koşu yapılamadı.

Kullanım:
    python3 tools/kabul_kapak_vaka.py --backend /home/claude/pm_v33              # yüzey + katmansız (~2 s)
    python3 tools/kabul_kapak_vaka.py --backend ./pm_new --bekle v331 --bl      # BL'li koşu da
    python3 tools/kabul_kapak_vaka.py --backend ./pm_new --bekle v331 --is-parcacigi 1,2   # 1 ve 2 iş parçacığı
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
ACCEPT = os.path.join(ROOT, "run", "accept")
sys.path.insert(0, HERE)

import yuzey_kapak_tara as YK  # noqa: E402


def _kos(backend, cfg_ad, ek, wd, zaman_asimi, is_parcacigi):
    """cfg'yi wd'ye kopyalar (+ ek satırlar), backend'i koşar.  (rc, süre, günlük yolu, RESULT satırı)"""
    os.makedirs(wd, exist_ok=True)
    shutil.copyfile(os.path.join(ACCEPT, "mikro_kose.step"), os.path.join(wd, "mikro_kose.step"))
    with open(os.path.join(ACCEPT, cfg_ad), encoding="utf-8") as f:
        cfg = f.read()
    cfg += "".join(s + "\n" for s in ek)
    cp = os.path.join(wd, "kos.cfg")
    with open(cp, "w", encoding="utf-8", newline="\n") as f:
        f.write(cfg)
    log = os.path.join(wd, "log.txt")
    ortam = dict(os.environ, PM_THREADS=str(is_parcacigi), OMP_NUM_THREADS=str(is_parcacigi))  # tools/perf_karsilastir.py ile aynı
    t0 = time.time()
    with open(log, "w", encoding="utf-8") as lf:
        try:
            r = subprocess.run([backend, "kos.cfg"], cwd=wd, stdout=lf, stderr=subprocess.STDOUT, timeout=zaman_asimi, env=ortam)
            rc = r.returncode
        except subprocess.TimeoutExpired:
            rc = -9
    dt = time.time() - t0
    res = ""
    with open(log, encoding="utf-8", errors="replace") as lf:
        for ln in lf:
            if ln.startswith("RESULT:"):
                res = ln.strip()
    return rc, dt, log, res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--backend", required=True)
    ap.add_argument("--bekle", choices=("v33", "v331"), default="v33")
    ap.add_argument("--bl", action="store_true", help="BL'li vakayı da koş (v33'te dakikalar sürer)")
    ap.add_argument("--varyant", default="first", choices=("mevcut", "first"), help="BL'li cfg varyantı")
    ap.add_argument("--is-parcacigi", default="1", help="virgüllü liste (1,2): her biri için koşulur")
    ap.add_argument("--is-dizini", default=os.path.join(ACCEPT, "_sonuc", "mikro_kose"))
    ap.add_argument("--zaman-asimi", type=float, default=900)
    ap.add_argument("--yuzey-kapak-yok", action="store_true", help="ham yüzeyde kapak beklenmez (0)")
    a = ap.parse_args(argv)
    backend = os.path.abspath(a.backend)
    if not os.path.isfile(backend):
        print(f"backend yok: {backend}", file=sys.stderr)
        return 2
    gecerli_bekle = a.bekle == "v331"
    kalan = 0
    ozet = []
    for nt in [int(x) for x in a.is_parcacigi.split(",")]:
        wd0 = os.path.join(a.is_dizini, f"t{nt}")
        # 1) yüzey
        rc, dt, log, res = _kos(backend, "mikro_kose_bl_yok.cfg", ["surfaceOnly yuzey.vtk"], os.path.join(wd0, "yuzey"),
                                a.zaman_asimi, nt)
        vtk = os.path.join(wd0, "yuzey", "yuzey.vtk")
        if rc != 0 or not os.path.isfile(vtk):
            print(f"[t{nt}] yüzey koşusu başarısız (rc={rc}); günlük {log}", file=sys.stderr)
            return 2
        r = YK.tara(YK.oku(vtk), min_size=1.0)
        beklenen_kapak = 0 if a.yuzey_kapak_yok else 1
        ok = r["kapak"] == beklenen_kapak and r["mikro_kenar"] == 4 and r["igne"] == 8
        print(f"[t{nt}] yüzey ({dt:.1f}s): kapak {r['kapak']} (beklenen {beklenen_kapak}), mikro kenar {r['mikro_kenar']} (4), "
              f"iğne {r['igne']} (8), duvara dik {r['duvara_dik']}  -> {'GEÇTİ' if ok else 'KALDI'}")
        for k in r["kapaklar"]:
            print(f"      kapak üçgen {k['ucgen']} yüz {k['yuz']} açı {k['max_aci']:.2f} h/L {k['h_oran']:.4f} u {k['u']:.3f} tepe {k['nokta']}")
        kalan += 0 if ok else 1
        ozet.append(("yuzey", nt, ok, r["kapak"]))
        # 2) katmansız, 3) BL'li
        kosular = [("bl_yok", "mikro_kose_bl_yok.cfg")]
        if a.bl:
            kosular.append(("bl", "mikro_kose.cfg" if a.varyant == "mevcut" else "mikro_kose_first.cfg"))
        for ad, cfg in kosular:
            rc, dt, log, res = _kos(backend, cfg, [], os.path.join(wd0, ad), a.zaman_asimi, nt)
            gecerli = res.startswith("RESULT: mesh valid")
            ok = gecerli == gecerli_bekle and rc in (0, 1)
            print(f"[t{nt}] {ad:7s} ({dt:.1f}s): {res or 'RESULT yok (rc=%d)' % rc}  beklenen "
                  f"{'geçerli' if gecerli_bekle else 'MESH INVALID'} -> {'GEÇTİ' if ok else 'KALDI'}   günlük {log}")
            kalan += 0 if ok else 1
            ozet.append((ad, nt, ok, res))
    print("SONUC:", "tamam" if kalan == 0 else f"{kalan} beklenti sağlanmadı")
    return 0 if kalan == 0 else 1


if __name__ == "__main__":
    sys.exit(main())

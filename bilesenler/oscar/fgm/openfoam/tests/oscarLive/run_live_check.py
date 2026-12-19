#!/usr/bin/env python3
"""oscarLiveFields uçtan uca sınama: gerçek çözücü koşarken bellekten oku, sonunda dosyayla karşılaştır.

Kullanım (ağı hazır, tek hücre kalınlığında 2B vaka; ör. OpenFOAM tutorials simpleFoam/pitzDaily):

    python3 run_live_check.py --case /tmp/pitz --lib /yol/liboscarLive.so -- simpleFoam
    python3 run_live_check.py --case /tmp/pitz --lib /yol/liboscarLive.so --np 3 -- \
        mpirun -np 3 simpleFoam -parallel          (önce decomposePar)

Yapılanlar:
  1. controlDict'e oscarLive fonksiyon objesi eklenir (z = sabit kesit + isteğe bağlı sınır yüzeyi).
  2. Çözücü başlatılır; koşarken LiveReader ile çerçeveler okunur, bir kez koşu içi istek gönderilir
     (aralık değişimi) ve onaylandığı denetlenir.
  3. Çözücü bitince son çerçevedeki U ve p, çözücünün son zaman klasörüne yazdığı alanlarla hücre hücre
     karşılaştırılır (yalnız bu sınamada dosya okunur; fark, 6 basamaklı ascii yazımın yuvarlaması
     içinde olmalı).
Çıkış kodu 0: tamam.
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
import time
import uuid
from pathlib import Path

import numpy as np

# Dosya ascii ve writePrecision 6 (6 anlamlı basamak) ile yazılır; bellek aktarımı float32 (~6e-8).
TOLERANCE = 1e-5
HERE = Path(__file__).resolve()
sys.path.insert(0, str(HERE.parents[4] / "GUI"))
from foamstudio.core import live_fields as lf  # noqa: E402


def inject(case: Path, lib: str, token: str, interval: int, patch: str | None) -> None:
    p = case / "system" / "controlDict"
    text = p.read_text()
    text = re.sub(r"\n\s*#includeFunc[^\n]*", "", text)
    text = re.sub(r"\nfunctions\s*\{.*\}\s*$", "\n", text, flags=re.S)
    surfaces = "kesit { type plane; point (0 0 0); normal (0 0 1); }"
    if patch:
        surfaces += f" duvar {{ type patch; patches ({patch}); }}"
    text += (f'\nfunctions\n{{\n    oscarLive\n    {{\n        type oscarLiveFields;\n        libs ("{lib}");\n'
             f"        token {token};\n        interval {interval};\n        fields (U p);\n"
             f"        surfaces {{ {surfaces} }}\n    }}\n}}\n")
    p.write_text(text)


def read_internal(path: Path) -> np.ndarray:
    text = path.read_text()
    m = re.search(r"internalField\s+nonuniform\s+List<(\w+)>\s*\n?(\d+)\s*\n?\(", text)
    if not m:
        raise SystemExit(f"{path}: nonuniform internalField bulunamadı (ascii yazım gerekli)")
    n = int(m.group(2))
    body = text[m.end():]
    if m.group(1) == "scalar":
        return np.array(body.split(maxsplit=n)[:n], dtype=float)
    rows = re.findall(r"\(([^()]+)\)", body)[:n]
    return np.array([r.split() for r in rows], dtype=float)


def latest_time(case: Path) -> Path:
    times = [d for d in case.iterdir() if d.is_dir() and re.fullmatch(r"[0-9.eE+-]+", d.name) and float(d.name) > 0]
    return max(times, key=lambda d: float(d.name))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--case", required=True)
    ap.add_argument("--lib", required=True)
    ap.add_argument("--np", type=int, default=1)
    ap.add_argument("--interval", type=int, default=50)
    ap.add_argument("--patch", default="")
    ap.add_argument("--timeout", type=float, default=600.0)
    ap.add_argument("cmd", nargs="+")
    a = ap.parse_args()
    case = Path(a.case)
    token = "chk" + uuid.uuid4().hex[:8]
    inject(case, a.lib, token, a.interval, a.patch or None)
    reader = lf.LiveReader(token)
    log = open(case / "log.liveCheck", "w")
    proc = subprocess.Popen(a.cmd, cwd=case, stdout=log, stderr=subprocess.STDOUT)
    frames, last, requested, t0 = [], None, False, time.time()
    while time.time() - t0 < a.timeout:
        frame = reader.poll()
        if frame is not None:
            frames.append(frame.time_index)
            last = frame
            if not requested and len(frames) == 2:
                reader.request(interval=a.interval * 2, publish_now=False)
                requested = True
        if proc.poll() is not None and frame is None:
            break
        time.sleep(0.01)
    rc = proc.wait()
    st = reader.status()
    print(f"çözücü çıkış kodu {rc}; {len(frames)} çerçeve: {frames}")
    print(f"durum: ranks={st.ranks} aralık={st.interval} istek/onay={st.request_seq}/{st.ack_seq} state={st.state}")
    ok = rc == 0 and last is not None and st.ranks == a.np and st.state == lf.STATE_ENDED
    if requested:
        ok = ok and st.ack_seq == st.request_seq and st.interval == a.interval * 2
        steps = np.diff(frames[2:-1])
        print(f"istek sonrası çerçeve aralıkları: {sorted(set(steps.tolist()))}")
        ok = ok and (len(steps) == 0 or set(steps.tolist()) <= {a.interval * 2, a.interval})
    if last is None:
        print("HATA: hiç çerçeve okunamadı")
        return 1
    # son çerçeve (end() yayını) ile son yazılan zaman aynı adım olmalı
    tdir = latest_time(case)
    if a.np == 1:
        s = last.surfaces["kesit"]
        print(f"son çerçeve adım {last.time_index}, dosya zamanı {tdir.name}, kesit yüzü {s.n_faces}")
        ok = ok and float(tdir.name) == float(last.time)
        for name in ("U", "p"):
            ref = read_internal(tdir / name)
            got = s.fields[name].astype(float)
            if ref.shape != got.shape:
                print(f"HATA {name}: boyut {got.shape} != dosya {ref.shape}")
                ok = False
                continue
            scale = max(float(np.abs(ref).max()), 1e-30)
            err = float(np.abs(got - ref).max()) / scale
            print(f"{name}: en büyük bağıl fark (bellek - dosya) = {err:.3e}")
            ok = ok and err < TOLERANCE
    else:
        n = sum(1 for _ in (case / "processor0").iterdir())
        print(f"paralel: son çerçeve adım {last.time_index}, kesit yüzü {last.surfaces['kesit'].n_faces} "
              f"(processor0 girdisi {n}); dosya karşılaştırması yalnız seri koşuda")
    if a.patch:
        ok = ok and last.surfaces["duvar"].n_faces > 0
    reader.close()
    leftovers = [p.name for p in Path(lf.SHM_DIR).glob(f"OSCAR-live-{token}-*")] if not lf.WINDOWS else []
    if leftovers:
        print(f"HATA: bellek blokları kaldı: {leftovers}")
        ok = False
    print("SONUÇ:", "TAMAM" if ok else "BAŞARISIZ")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())

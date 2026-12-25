"""polyMesher yürütülebilir dosyasını çağırma: sürüm, --faces-json, --split, ağ koşusu.

Bütün çağrılar çalışma dizini = dosyaların dizini ve GÖRELİ adlarla yapılır: boşluklu / ASCII dışı yollar komut satırına
girmez (cfg'de `geometry` ve `interfaceRead/Write` boşluklu yol kabul etmez; Windows'ta argv kod sayfasına bağlıdır).
"""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path


class SurecHatasi(RuntimeError):
    pass


class IptalEdildi(RuntimeError):
    pass


_SHA_ONBELLEK: dict = {}


def dosya_sha(yol) -> str:
    h = hashlib.sha256()
    with open(yol, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def program_sha(exe) -> str:
    """Yürütülebilir dosyanın SHA-256'sı ((yol, boyut, mtime) ile bellekte tutulur)."""
    p = Path(exe)
    st = p.stat()
    k = (str(p.resolve()), st.st_size, st.st_mtime_ns)
    if k not in _SHA_ONBELLEK:
        _SHA_ONBELLEK[k] = dosya_sha(p)
    return _SHA_ONBELLEK[k]


def calistir(exe, argumanlar, cwd, *, gunluk=None, ortam: dict | None = None, zaman_asimi: float | None = None, iptal=None):
    """Dönüş: (çıkış kodu, süre [s]). Çıktı (stdout + stderr) `gunluk` dosyasına yazılır. iptal(): True dönerse süreç öldürülür."""
    env = os.environ.copy()
    env.setdefault("MIMESH_HIBRIT", "1")   # mimesh'in kendi tet adımı dar kanallı bölgede bitmeyebiliyor; gmsh'i etkilemez
    if ortam:
        env.update({k: str(v) for k, v in ortam.items()})
    ek = {}
    if sys.platform == "win32":
        ek["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    t0 = time.monotonic()
    cikti = open(gunluk, "wb") if gunluk else subprocess.DEVNULL
    try:
        try:
            p = subprocess.Popen([str(Path(exe).resolve())] + [str(a) for a in argumanlar], cwd=str(cwd), env=env, stdout=cikti,
                                 stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, **ek)
        except OSError as e:
            raise SurecHatasi(f"polyMesher başlatılamadı: {exe}: {e}") from e
        while True:
            try:
                rc = p.wait(timeout=0.25)
                break
            except subprocess.TimeoutExpired:
                if iptal is not None and iptal():
                    p.kill()
                    p.wait()
                    raise IptalEdildi("iptal edildi") from None
                if zaman_asimi is not None and time.monotonic() - t0 > zaman_asimi:
                    p.kill()
                    p.wait()
                    raise SurecHatasi(f"polyMesher zaman aşımı ({zaman_asimi:.0f} s)") from None
    finally:
        if gunluk:
            cikti.close()
    return rc, time.monotonic() - t0


def gunluk_sonu(gunluk, n: int = 15) -> list:
    try:
        s = Path(gunluk).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    return s[-n:]


def gunluk_hatasi(gunluk) -> str:
    """Günlükteki son 'error:' satırı (yoksa son satır)."""
    s = gunluk_sonu(gunluk, 400)
    for x in reversed(s):
        if x.lower().startswith("error"):
            return x.strip()
    return s[-1].strip() if s else ""


def gunluk_sonucu(gunluk) -> str:
    for x in reversed(gunluk_sonu(gunluk, 400)):
        if x.startswith("RESULT:"):
            return x[7:].strip()
    return ""


def surum(exe) -> str:
    try:
        r = subprocess.run([str(Path(exe).resolve()), "--version"], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise SurecHatasi(f"polyMesher çalıştırılamadı: {exe}: {e}") from e
    return (r.stdout or "").strip().splitlines()[0] if r.stdout else ""


def yuzler_json(exe, step, *, cekirdek: str = "mimesh", iptal=None) -> dict:
    """`polyMesher --faces-json`: STEP yüz / eğri / hacim imzaları. Sonuç step'in yanına <ad>.yuzler.json olarak da yazılır."""
    step = Path(step)
    cikti = step.with_name(step.stem + ".yuzler.json")
    gunluk = step.with_name(step.stem + ".yuzler.log")
    rc, _ = calistir(exe, ["--faces-json", step.name, cikti.name], step.parent, gunluk=gunluk, ortam={"PM_MESHER": cekirdek}, iptal=iptal)
    if rc != 0 or not cikti.is_file():
        raise SurecHatasi(f"--faces-json başarısız ({step.name}, çıkış {rc}): {gunluk_hatasi(gunluk)}")
    try:
        d = json.loads(cikti.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise SurecHatasi(f"--faces-json çıktısı okunamadı: {cikti}: {e}") from e
    if d.get("schema") != "polymesher-faces/1":
        raise SurecHatasi("--faces-json: beklenmeyen şema (polyMesher sürümü eski olabilir)")
    return d


def bol(exe, step, onek: str, duzlemler, *, iptal=None) -> dict:
    """`polyMesher --split`: step'i düzlemlerle böler; <onek>_<i>.step ve <onek>.json step'in dizinine yazılır."""
    step = Path(step)
    arg = ["--split", step.name, onek]
    for d in duzlemler:
        arg += ["plane"] + [repr(float(x)) for x in d]
    gunluk = step.with_name(onek + ".bol.log")
    rc, _ = calistir(exe, arg, step.parent, gunluk=gunluk, iptal=iptal)
    js = step.with_name(onek + ".json")
    if rc != 0 or not js.is_file():
        raise SurecHatasi(f"--split başarısız (çıkış {rc}): {gunluk_hatasi(gunluk)}")
    return json.loads(js.read_text(encoding="utf-8"))

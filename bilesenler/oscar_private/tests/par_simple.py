#!/usr/bin/env python3
"""OSCAR Private — İP-8bT0 paralel SIMPLE bağımsız test altyapısı (sözleşmeye göre; uygulayıcı kodundan bağımsız).

Kullanım:
    python3 -B tests/par_simple.py <cozucu> [calisma_dizini] [altkomut ...] [seçenekler]

  cozucu          derlenmiş oscar_private
  calisma_dizini  varsayılan $HOME/op_par_runs (OP/ DIŞINDA olmalı); her alt komut kendi alt dizinini SİLİP yeniden kurar
  altkomut        seri-koruma operator k1 k2 determinizm uctan-uca cok-rank iterasyon-buyume bellek yeniden-baslatma
                  hata-yollari | hepsi (varsayılan)
Seçenekler:
  --eski B             I1: paralel öncesi (eski) ikili; P=1,T=1 çıktısı bununla SHA aynı olmalı
  --hizli              türbülanslı vakalar (turb_channel_20) atlanır, bellek/büyüme boyutları küçültülür
  --P 2,4,8            operator/k1/k2 için P listesi (P=1 her zaman temel)
  --cok-rank 16,64,128,512      --buyume 4,16,64      --buyume-hucre 20000
  --bellek-hucre 1e6   ayrıştırma aracı ölçüm ağı (1-5e6)   --cozucu-bellek-hucre 2e5  çözücü RSS ölçüm ağı
  --mpirun "mpirun --oversubscribe -np {P}"   (D2 MPI ayağı; PATH'te mpirun yoksa ATLANDI)
  --zaman-asimi S      tek koşu için üst süre (varsayılan 1800 s)

SÖZLEŞME (mimar; uygulanmamış özellik --help çıktısından/çıkış kodundan tespit edilir, yoksa ilgili satır ATLANDI):
  seri `oscar_private vaka.json`; masaüstü `--np N` (bellek içi ayrıştırma, tek parça çıktı); küme `--comm mpi|tcp`
  (processorK/ dizinlerinden; Slurm ortamı, yerelde tests/hpc_simulasyon.py benzetimi); `--decompose N [--method
  rcb|graph] [--threads T]` (processorK/constant/polyMesh ikili + *ProcAddressing + kökte decomp.json); `--reconstruct
  [--time N]`; `--threads T`; `--reduce mpi`. summary.json isteğe bağlı `parallel`, `timing` blokları (karşılaştırmada
  atlanır). OSCAR_PAR_CHECK=1: phi antisimetri denetimi + rank 0 stdout'unda "PARCHECK <ad> <özet>" satırları (FNV-1a,
  global hücre sıralı; ilk iterasyon). Ayrıştırıcı tek yer: parcheck_ayristir().

ÖLÇÜTLER
  seri-koruma (I1)  P=1: regresyon vakaları + par_kanal3b koşar, yakınsar, tests/referans ile regresyon.py kuralı
                    (içe aktarılır) geçer; par_kanal3b analitik dp/dx. --eski: eski ikiliyle çıktı SHA aynı.
                    --np var: `--np 1 [--threads 1]` çıktısı seri ile SHA aynı.
  operator (C.2)    OSCAR_PAR_CHECK=1, P∈{1,2,4,8}: her PARCHECK özeti P=1 ile bit aynı; çıkış 0; antisimetri
                    hatası yok (vakalar: poiseuille, zigzag_poiseuille, cavity, heated_channel, turb_channel_20,
                    conduction; control.iterations=2). --decompose+--comm tcp varsa P=4 TCP de karşılaştırılır.
  k1 (K1 sıkı)      control.tolerance tümü 1e-12, numerics.p_rel_tol 0, doğrusal 1e-13 (anahtar --check ile tanınırsa;
                    yoksa BİLGİ). summary: laminer/ısıl bağıl <= 1e-9, türbülanslı <= 1e-7 (regresyon kuralı, mutlak
                    taban 1e-10*ölçek); iterasyon farkı <= max(3, %3); kalıntı aynı mertebe. result.vtu her hücre
                    alanı L∞/ölçek <= 1e-8 (laminer/ısıl), <= 1e-6 (türbülanslı); ölçek = referans alanın maks |.|
                    (vektör: maks |v|); gürültü düzeyindeki massImbalance/residual alanları hariç (summary mertebe kuralı).
  k2 (K2 varsayılan) vaka ayarları değişmeden: bağıl <= 1e-4 (mutlak taban 1e-6*ölçek), iterasyon <= max(3, %3),
                    kalıntı aynı mertebe; analitik/literatür ölçütleri (regresyon.py olcut_*) HER P'de.
  determinizm       D1 aynı ayrıştırma+P+T+ikili iki koşu SHA aynı (P=1 seri dahil); D2 aynı P'de Thread(--np) ≡
                    TCP(decompose→tcp→reconstruct) ≡ MPI SHA aynı; D3 farklı P yalnız K2 (P=2 ↔ P=4).
  uctan-uca         --decompose 4 (çıktı yapısı + adresleme bütünlüğü + işlemci ağları geçerli) → --comm tcp (4 yerel
                    rank, Slurm benzetimi) → --reconstruct; sonuç `--np 4` çıktısıyla ORTAK dosyalarda BİT aynı
                    (İP-8b7 sözleşmesi: `--np` seri gibi tek parça VTU + `<N>/` yazar; küme kipi VTU YAZMAZ, processor<K>/<N>/
                    yazar ve tek parça sonuç `--reconstruct` ile alınır). Ortak dosyalar: `<N>/` alanları (reconstruct
                    edilmiş), out/residuals.csv, postProcessing/**/*.dat, summary.json (elapsed_s, files, timing, parallel
                    hariç). VTU (result.vtu, boundary.vtp) karşılaştırmadan ÇIKARILIR; yalnız varlık sözleşmesi denetlenir
                    (--np'de var, küme kipinde yok).
  cok-rank          Thread arka ucu, küçük ağ (par_kanal3b 32x16x16), P=16,64,128,512: çıkış 0, yakınsama, K2 (P=1'e
                    göre), analitik dp/dx — yalnız doğruluk.
  iterasyon-buyume  ~20k hücre/rank, P=4,16,64 (sabit 30 dış iterasyon): ortalama basınç iç iterasyonu (residuals.csv
                    pIt) pIt(P)/pIt(4) <= 1.5.
  bellek            çözücü tepe RSS (VmHWM; Linux wait4 ru_maxrss) / hücre: hex <= 2.6 kB, polihedral <= 5 kB (seri,
                    ayrıca --np 4). Ayrıştırma aracı (--decompose 4 --threads 4, 1-5 M hücre): RSS/hücre <= 0.45 kB
                    (hex), <= 1.0 kB (polihedral); süre <= 6 s / M hücre.
  yeniden-baslatma  dur (N/2 iterasyon) + devam (--restart|--resume|--continue) ≡ kesintisiz N: K2 zorunlu, SHA aynı hedef
                    (BİLGİ). Bayrak yoksa ATLANDI.
  hata-yollari      seri: vaka yok / bilinmeyen bayrak / eksik argüman -> anlaşılır hata, çıkış != 0. Paralel: P≠nParts,
                    eksik processor dizini, bozuk addressing (TCP ve --reconstruct) -> anlaşılır hata, çıkış != 0,
                    asılı kalma yok (zaman aşımı = KALDI), sinyal/çökme yok.
SHA tanımı: çıktı dizinindeki tüm dosyalar (göreli yol + içerik; *.log, *.oscar_tmp hariç); summary.json'dan
  elapsed_s, timing, parallel çıkarılıp sıralı anahtarla eklenir.
Çıkış kodu: 0 KALDI yok (ATLANDI serbest), 1 en az bir KALDI, 2 kullanım hatası. Yalnız standart kütüphane + numpy.
"""
import contextlib
import copy
import hashlib
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time

sys.dont_write_bytecode = True
HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import regresyon as R            # karşılaştırma kuralları ve analitik ölçütler (İÇE AKTARILIR)
import hpc_simulasyon as H       # yerel Slurm benzetimi (spawn, slurm_env, run_all)
import ag_uret as A              # test ağı üreteci + polyMesh okuyucu/denetleyici

try:
    import numpy as np
    import vturead
    HAVE_NP = True
except Exception:
    HAVE_NP = False

ALTKOMUTLAR = ["seri-koruma", "operator", "k1", "k2", "determinizm", "uctan-uca", "cok-rank", "iterasyon-buyume",
               "bellek", "yeniden-baslatma", "hata-yollari"]
OP_VAKALAR = ["poiseuille", "zigzag_poiseuille", "cavity", "heated_channel", "turb_channel_20", "conduction"]
TURB = {"turb_channel_20", "turb_channel_20_standard"}
ANA_KANAL3B = 3e-2           # kare kanal dp/dx bağıl hata (16x16 kesit: ~1.5e-2)
FRE_KARE = 56.908            # Shah & London (1978): kare kanal, gelişmiş laminer, Darcy f·Re_Dh
K1_ANAHTAR = [("numerics", "linear_tolerance", 1e-13), ("numerics", "linear_rel_tol", 0.0)]   # aday adlar
RESTART_BAYRAK = ["--restart", "--resume", "--continue"]
GURULTU_ALAN = ("imbalance", "residual")    # VTU L∞ karşılaştırmasından hariç (summary'de mertebe kuralıyla denetlenir)

# ------------------------------------------------------------------ sonuç tablosu
SONUC = []    # (altkomut, vaka, ölçüt, değer, eşik, durum)


def ekle(ak, vaka, olcut, deger="", esik="", durum="BİLGİ"):
    SONUC.append((ak, vaka, olcut, deger, esik, durum))
    d = deger if isinstance(deger, str) else ("%.4e" % deger if isinstance(deger, float) else str(deger))
    print("  [%-7s] %-16s %-22s %s %s" % (durum, ak, vaka[:22], olcut, ("= " + d) if d != "" else ""), flush=True)
    return durum != "KALDI"


def gecti(b):
    return "GEÇTI" if b else "KALDI"


def tablo():
    print("\n%-16s | %-20s | %-70s | %-11s | %-10s | %s" % ("altkomut", "vaka", "ölçüt", "değer", "eşik", "durum"))
    print("-" * 150)
    for (ak, v, o, d, e, s) in SONUC:
        ds = d if isinstance(d, str) else ("%.4e" % d if isinstance(d, float) else str(d))
        print("%-16s | %-20s | %-70s | %-11s | %-10s | %s" % (ak, v[:20], o[:70], ds[:11], str(e)[:10], s))
    say = {}
    for r in SONUC:
        say[r[5]] = say.get(r[5], 0) + 1
    return say


# ------------------------------------------------------------------ koşu
class Kosu:
    def __init__(self, rc, cikti, sure, rss_kb):
        self.rc, self.cikti, self.sure, self.rss_kb = rc, cikti, sure, rss_kb


def kos(arg, cwd, env_ek=None, zaman=1800, log=None):
    """Tek süreç; tepe RSS (VmHWM) wait4 ru_maxrss ile (Linux, kB). Zaman aşımında rc=-9."""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("SLURM", "PBS", "OSCAR", "OMPI"))}
    env.update(env_ek or {})
    log = log or os.path.join(cwd, "kosu_%d.log" % int(time.time() * 1e6))
    t0 = time.time()
    with open(log, "w", encoding="utf-8", errors="replace") as f:
        p = subprocess.Popen(arg, cwd=cwd, env=env, stdout=f, stderr=subprocess.STDOUT)
        rss = None
        if hasattr(os, "wait4"):
            while True:
                pid, st, ru = os.wait4(p.pid, os.WNOHANG)
                if pid:
                    rc = os.waitstatus_to_exitcode(st)
                    rss = ru.ru_maxrss
                    p.returncode = rc
                    break
                if time.time() - t0 > zaman:
                    p.kill()
                    _, st, ru = os.wait4(p.pid, 0)
                    rc = -9
                    p.returncode = rc
                    break
                time.sleep(0.01)
        else:
            try:
                rc = p.wait(timeout=zaman)
            except subprocess.TimeoutExpired:
                p.kill()
                p.wait()
                rc = -9
    sure = time.time() - t0
    return Kosu(rc, open(log, encoding="utf-8", errors="replace").read(), sure, rss)


class Yetenek:
    """Sözleşme özelliklerinin varlığı (--help metni + gerekirse yoklama)."""

    def __init__(self, cozucu, cal):
        self.cozucu, self.cal = cozucu, cal
        r = subprocess.run([cozucu, "--help"], capture_output=True, text=True, errors="replace")
        self.yardim = r.stdout + r.stderr
        self.yardim_rc = r.returncode
        v = self.var
        self.np = v("--np")
        self.decompose = v("--decompose")
        self.reconstruct = v("--reconstruct")
        self.threads = v("--threads")
        self.method = v("--method")
        self.reduce = v("--reduce")
        self.comm_tcp = bool(re.search(r"--comm\s+[^\n]*tcp", self.yardim))
        self.comm_mpi = bool(re.search(r"--comm\s+[^\n]*mpi", self.yardim))
        self.restart = next((b for b in RESTART_BAYRAK if v(b)), None)
        self.mpirun = shutil.which("mpirun") or shutil.which("mpiexec")
        self._parcheck = None

    def var(self, b):
        return bool(re.search(r"(?<![\w-])" + re.escape(b) + r"(?![\w-])", self.yardim))

    def ozet(self):
        return ("--np:%s --decompose:%s --reconstruct:%s --threads:%s --method:%s --reduce:%s --comm tcp:%s "
                "--comm mpi:%s restart:%s mpirun:%s" % (self.np, self.decompose, self.reconstruct, self.threads,
                                                        self.method, self.reduce, self.comm_tcp, self.comm_mpi,
                                                        self.restart, bool(self.mpirun)))

    def parcheck(self):
        """OSCAR_PAR_CHECK=1 ile PARCHECK satırı basılıyor mu (P=1 yolu)."""
        if self._parcheck is None:
            d = temiz(os.path.join(self.cal, "_yoklama_parcheck"))
            vj = vaka_yaz(d, "poiseuille", {"control/iterations": 2})
            k = kos([self.cozucu, vj] + (["--np", "1"] if self.np else []), d, {"OSCAR_PAR_CHECK": "1"}, 120)
            self._parcheck = k.rc == 0 and bool(parcheck_ayristir(k.cikti))
        return self._parcheck


def temiz(d):
    if os.path.isdir(d):
        shutil.rmtree(d)
    os.makedirs(d)
    return d


# ------------------------------------------------------------------ vaka
def vaka_sozluk(ad):
    yol = os.path.join(HERE, "cases", ad + ".json")
    if os.path.isfile(yol):
        return json.load(open(yol, encoding="utf-8"))
    return R.vaka_json(ad)      # regresyon türev vakaları (cavity128, zigzag100 ...)


def degistir(c, degisim):
    for yol, deger in (degisim or {}).items():
        p = yol.split("/")
        d = c
        for q in p[:-1]:
            d = d.setdefault(q, {})
        d[p[-1]] = deger
    return c


def vaka_yaz(dizin, ad, degisim=None, sozluk=None):
    c = copy.deepcopy(sozluk) if sozluk is not None else vaka_sozluk(ad)
    degistir(c, degisim)
    os.makedirs(dizin, exist_ok=True)
    vj = os.path.join(dizin, ad + ".json")
    with open(vj, "w", encoding="utf-8") as f:
        json.dump(c, f, indent=1, ensure_ascii=False)
    return vj


def vaka_oku(vj):
    return json.load(open(vj, encoding="utf-8"))


def cikti_dizini(vj):
    return os.path.join(os.path.dirname(vj), vaka_oku(vj)["output"]["dir"])


def summary_oku(od):
    p = os.path.join(od, "summary.json")
    return json.load(open(p, encoding="utf-8")) if os.path.isfile(p) else None


def norm_summary(s):
    return {k: v for k, v in (s or {}).items() if k not in ("elapsed_s", "timing", "parallel")}


def cikti_sha(od):
    """Çıktı dizini SHA-256 (belge başı tanım). Dizin yoksa None."""
    if not os.path.isdir(od):
        return None
    h = hashlib.sha256()
    for kok, dirs, files in sorted(os.walk(od)):
        dirs.sort()
        for f in sorted(files):
            if f.endswith((".log", ".oscar_tmp")):
                continue
            p = os.path.join(kok, f)
            rel = os.path.relpath(p, od).replace(os.sep, "/")
            h.update(rel.encode() + b"\0")
            if rel == "summary.json":
                h.update(json.dumps(norm_summary(json.load(open(p, encoding="utf-8"))), sort_keys=True).encode())
            else:
                h.update(open(p, "rb").read())
    return h.hexdigest()


def ortak_dosyalar(vj):
    """İP-8b7 sözleşmesi: `--np` ≡ (decompose → tcp|mpi → reconstruct) ORTAK dosyaları {ad: sha}.
    Vaka kökü = vaka dosyasının dizini. Ortak: <N>/ alanları (N = summary.iterations), <çıktı>/residuals.csv,
    postProcessing/**/*.dat, summary.json (elapsed_s/files/timing/parallel hariç). VTU kapsam dışı."""
    kok = os.path.dirname(vj)
    od = cikti_dizini(vj)
    out = {}
    s = summary_oku(od)
    if s is None:
        return out
    out["summary(-elapsed,-files,-timing,-parallel)"] = hashlib.sha256(json.dumps(
        {k: v for k, v in norm_summary(s).items() if k != "files"}, sort_keys=True).encode()).hexdigest()
    rc = os.path.join(od, "residuals.csv")
    if os.path.isfile(rc):
        out["residuals.csv"] = hashlib.sha256(open(rc, "rb").read()).hexdigest()
    td = os.path.join(kok, str(s.get("iterations")))
    if os.path.isdir(td):
        for kk, _, files in os.walk(td):
            for f in files:
                if f == "oscar_written.lst" or f.endswith(".oscar_tmp"):
                    continue
                pth = os.path.join(kk, f)
                out["alan/" + os.path.relpath(pth, td).replace(os.sep, "/")] = hashlib.sha256(open(pth, "rb").read()).hexdigest()
    pp = os.path.join(kok, "postProcessing")
    if os.path.isdir(pp):
        for kk, _, files in os.walk(pp):
            for f in sorted(files):
                if f.endswith(".dat"):
                    pth = os.path.join(kk, f)
                    out["pp/" + os.path.relpath(pth, pp).replace(os.sep, "/")] = hashlib.sha256(open(pth, "rb").read()).hexdigest()
    return out


def ortak_sha(vj):
    """Ortak dosyaların toplu SHA'sı (None: summary yok / hiç alan yok)."""
    d = ortak_dosyalar(vj)
    if not d or not any(k.startswith("alan/") for k in d):
        return None
    h = hashlib.sha256()
    for k in sorted(d):
        h.update(k.encode() + b"\0" + d[k].encode() + b"\0")
    return h.hexdigest()


def ortak_farki(vj1, vj2):
    a, b = ortak_dosyalar(vj1), ortak_dosyalar(vj2)
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


def sha_farki(od1, od2):
    """Farklı dosyaların listesi (tanı)."""
    def dosyalar(od):
        out = {}
        for kok, _, files in os.walk(od):
            for f in files:
                if not f.endswith((".log", ".oscar_tmp")):
                    p = os.path.join(kok, f)
                    rel = os.path.relpath(p, od)
                    b = open(p, "rb").read()
                    if rel == "summary.json":
                        b = json.dumps(norm_summary(json.loads(b)), sort_keys=True).encode()
                    out[rel] = hashlib.sha256(b).hexdigest()
        return out
    a, b = dosyalar(od1), dosyalar(od2)
    return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))


# ------------------------------------------------------------------ PARCHECK ayrıştırıcı (TEK YER)
PARCHECK_RE = re.compile(r"^\s*PARCHECK\s+(\S+)\s+(.*?)\s*$", re.M)


def parcheck_ayristir(metin):
    """'PARCHECK <ad> <özet>' satırları -> {ad: özet} (sıra korunur; aynı ad tekrar ederse İLK değer = ilk iterasyon)."""
    out = {}
    for m in PARCHECK_RE.finditer(metin or ""):
        out.setdefault(m.group(1), m.group(2))
    return out


def antisimetri_hatasi(metin):
    """phi antisimetri denetimi başarısız mı (PARCHECK ya da HATA satırında antisim* + hata/fail/KALDI)."""
    for l in (metin or "").splitlines():
        ll = l.lower()
        if "antisim" in ll or "antisym" in ll:
            if any(k in ll for k in ("hata", "fail", "kaldı", "kaldi", "error", "ihlal", "violat")):
                return l.strip()
    return None


# ------------------------------------------------------------------ karşılaştırma kuralları (regresyon.py'den)
@contextlib.contextmanager
def kural(bagil, taban=None):
    eski = (R.BAGIL_TOL, R.MUTLAK_TABAN)
    R.BAGIL_TOL = bagil
    if taban is not None:
        R.MUTLAK_TABAN = taban
    try:
        yield
    finally:
        R.BAGIL_TOL, R.MUTLAK_TABAN = eski


def iter_esik(a, b):
    return max(3, int(0.03 * max(abs(a), abs(b))))


def summary_karsilastir(yeni, ref, vaka, bagil, taban):
    """regresyon.karsilastir (içe aktarılan kural) + iterasyon toleransı. Döner: (geçti, satır listesi, özet metin)."""
    with kural(bagil, taban):
        satirlar, _ = R.karsilastir(norm_summary(yeni), norm_summary(ref), vaka)
    out = []
    for r in satirlar:
        k, s, g, b, a, m, e, gec = r
        if s == "birebir" and k.lstrip("/") == "iterations":
            d = abs(int(a) - int(b))
            gec = d <= iter_esik(a, b)
            r = (k, s, g, b, a, float(d), iter_esik(a, b), gec)
        out.append(r)
    kalan = [r for r in out if not r[7]]
    fiz = [r for r in out if r[1] == "fiziksel"]
    en = max(fiz, key=lambda r: r[5]) if fiz else None
    it = next((r for r in out if r[0].lstrip("/") == "iterations"), None)
    metin = "fiziksel en kötü oran %.2e (%s); iter %s->%s" % (en[5] if en else 0.0, en[0] if en else "-",
                                                             it[3] if it else "?", it[4] if it else "?")
    return not kalan, out, metin, kalan


def _hucre_merkez(v):
    pts, conn, off = v["points"], v["connectivity"], v["offsets"]
    start = np.concatenate([[0], off[:-1]])
    say = off - start
    idx = np.repeat(np.arange(len(off)), say)
    return np.stack([np.bincount(idx, pts[conn][:, d]) for d in range(3)], 1) / say[:, None]


def vtu_karsilastir(yeni, ref):
    """Hücre alanları L∞/ölçek. Hücre sırası farklıysa hücre merkezleriyle eşler. Döner: {alan: oran} ya da hata metni."""
    a, b = vturead.read(yeni), vturead.read(ref)
    na, nb = len(a["offsets"]), len(b["offsets"])
    if na != nb:
        return "hücre sayısı farklı %d / %d" % (na, nb)
    perm = None
    if not (np.array_equal(a["points"], b["points"]) and np.array_equal(a["connectivity"], b["connectivity"])):
        ca, cb = _hucre_merkez(a), _hucre_merkez(b)
        olc = max(float(np.ptp(cb, axis=0).max()), 1e-300)
        ka = np.round(ca / olc, 9)
        kb = np.round(cb / olc, 9)
        ia = np.lexsort(ka.T[::-1])
        ib = np.lexsort(kb.T[::-1])
        if not np.allclose(ka[ia], kb[ib], atol=2e-9):
            return "hücre merkezleri eşlenemedi"
        perm = np.empty(na, np.int64)
        perm[ib] = ia            # b hücresi ib[j] <-> a hücresi ia[j]
    out = {}
    for ad, fb in b["cell"].items():
        if any(k in ad.lower() for k in GURULTU_ALAN):
            continue                # yuvarlama gürültüsü düzeyindeki alanlar (ör. massImbalance ~1e-15): L∞/ölçek anlamsız
        fa = a["cell"].get(ad)
        if fa is None:
            out[ad] = float("inf")
            continue
        if perm is not None:
            fa = fa[perm]
        fa, fb = np.asarray(fa, float), np.asarray(fb, float)
        if fa.ndim > 1:
            d, s = np.linalg.norm(fa - fb, axis=1).max(), np.linalg.norm(fb, axis=1).max()
        else:
            d, s = np.abs(fa - fb).max(), np.abs(fb).max()
        out[ad] = float(d / s) if s > 0 else float(d)
    return out


def olcut_satirlari(ak, vaka, satirlar, on=""):
    """regresyon olcut_* çıktısını (ad, değer, eşik, kip) tabloya ekler. Döner geçti."""
    ok = True
    for (ad, val, esik, kip) in satirlar:
        if kip == "bilgi":
            ekle(ak, vaka, on + ad, val, "-", "BİLGİ")
            continue
        if kip == "aralik":
            g = esik[0] <= val <= esik[1]
            et = "%.3g..%.3g" % esik
        else:
            g = {"<=": val <= esik, "<": val < esik, ">=": val >= esik}[kip]
            et = "%s %.3g" % (kip, esik)
        g = g and val == val
        ok = ok and g
        ekle(ak, vaka, on + ad, val, et, gecti(g))
    return ok


def kanal3b_dpdx(od, vaka):
    """Kare kanal (par_kanal3b) gelişmiş bölge dp/dx bağıl hatası (Shah & London f·Re = 56.908)."""
    v = vturead.read(os.path.join(od, "result.vtu"))
    c = _hucre_merkez(v)
    p = v["cell"]["p"]
    lo, hi = vaka["mesh"].get("min", [0, 0, 0]), vaka["mesh"].get("max", [0.6, 0.1, 0.1])
    L = hi[0] - lo[0]
    D = hi[1] - lo[1]
    xs = np.linspace(lo[0] + 0.5 * L, lo[0] + 0.9 * L, 9)
    xm, pm = [], []
    for x0, x1 in zip(xs[:-1], xs[1:]):
        m = (c[:, 0] >= x0) & (c[:, 0] < x1)
        if m.any():
            xm.append(0.5 * (x0 + x1))
            pm.append(float(p[m].mean()))
    e = np.polyfit(xm, pm, 1)[0]
    mu = vaka["fluid"]["mu"]
    U = vaka["boundaries"]["inlet"]["velocity_magnitude"]
    ana = -0.5 * FRE_KARE * mu * U / D ** 2
    return abs(e - ana) / abs(ana)


def analitik(ak, ad, d, vj, on=""):
    """Vaka için analitik/literatür ölçütleri (regresyon.py ölçüt fonksiyonları). d: çıktı dizinlerinin üst dizini."""
    if not HAVE_NP:
        return ekle(ak, ad, on + "analitik ölçütler (numpy yok)", "", "-", "ATLANDI")
    c = vaka_oku(vj)
    try:
        if ad == "poiseuille":
            s = R.olcut_poiseuille(d)
        elif ad == "zigzag_poiseuille":
            r2, en, xen = R.poiseuille_hata(d, c["output"]["dir"])
            s = [R.satir("L1z dp/dx bağıl hata", r2, R.L1Z_DPDX), R.satir("L1z profil (x=%.3f)" % xen, en, R.L1Z_PROFIL)]
        elif ad == "cavity":
            s = R.olcut_cavity(d)
        elif ad == "conduction":
            s = R.olcut_conduction(d, c)
        elif ad == "heated_channel":
            s = R.olcut_heated(d, c)
        elif ad in TURB:
            s = R.olcut_turb_kanal(d, c)
        elif ad == "par_kanal3b":
            s = [R.satir("kare kanal dp/dx bağıl hata (fRe=56.908)", kanal3b_dpdx(cikti_dizini(vj), c), ANA_KANAL3B)]
        else:
            return True
    except Exception as ex:
        return ekle(ak, ad, on + "ölçüt hatası: %s" % ex, "", "-", "KALDI")
    return olcut_satirlari(ak, ad, s, on)


# ------------------------------------------------------------------ çalıştırma kalıpları
class Ortam:
    def __init__(self, cozucu, cal, yet, sec):
        self.B, self.cal, self.y, self.s = cozucu, cal, yet, sec
        self.port = 25000 + os.getpid() % 3000
        self._sir = None

    def sir(self):
        if self._sir is None:
            self._sir = os.path.join(self.cal, "_sir")
            if not os.path.exists(self._sir):
                subprocess.run([self.B, "--make-secret", self._sir], capture_output=True)
        return self._sir

    def seri(self, vj, env=None, ek=None, B=None):
        return kos([B or self.B, vj] + (ek or []), os.path.dirname(vj), env, self.s.zaman)

    def np_(self, vj, P, T=None, env=None):
        ek = ["--np", str(P)] + (["--threads", str(T)] if (T and self.y.threads) else [])
        return kos([self.B, vj] + ek, os.path.dirname(vj), env, self.s.zaman)

    def decompose(self, vj, P, ek=None):
        return kos([self.B, vj, "--decompose", str(P)] + (ek or []), os.path.dirname(vj), None, self.s.zaman)

    def reconstruct(self, vj, ek=None):
        return kos([self.B, vj, "--reconstruct"] + (ek or []), os.path.dirname(vj), None, self.s.zaman)

    def tcp(self, vj, P, env=None, ek=None, zaman=None):
        """P yerel süreç, Slurm benzetimi (tests/hpc_simulasyon.py). Döner: [(rc, stdout, stderr)]."""
        self.port += 7
        arg = [vj, "--comm", "tcp", "--secret-file", self.sir(), "--port", str(self.port)] + (ek or [])
        procs = [H.spawn(self.B, arg, H.slurm_env(r, P, extra=env), os.path.dirname(vj)) for r in range(P)]
        return H.run_all(procs, zaman or self.s.zaman)

    def mpi(self, vj, P, ek=None, env=None):
        sab = shlex.split(self.s.mpirun.format(P=P))
        return kos(sab + [self.B, vj, "--comm", "mpi"] + (ek or []), os.path.dirname(vj), env, self.s.zaman)


def tcp_ozet(res):
    return [c for c, _, _ in res]


# ================================================================== ALT KOMUTLAR
def ak_seri_koruma(o):
    ak = "seri-koruma"
    d0 = temiz(os.path.join(o.cal, ak))
    vakalar = [v for v in ["poiseuille", "zigzag_poiseuille", "cavity", "conduction", "heated_channel",
                           "turb_channel_20", "par_kanal3b"] if not (o.s.hizli and v in TURB)]
    for v in vakalar:
        d = os.path.join(d0, "seri")
        vj = vaka_yaz(d, v)
        k = o.seri(vj)
        sm = summary_oku(cikti_dizini(vj))
        if k.rc != 0 or sm is None:
            ekle(ak, v, "P=1 seri koşu çıkış kodu", k.rc, "= 0", "KALDI")
            continue
        ekle(ak, v, "P=1 seri koşu (%.1f s, %s, %s it)" % (k.sure, sm.get("status"), sm.get("iterations")),
             int(bool(sm.get("converged"))), "= 1", gecti(sm.get("converged")))
        refyol = os.path.join(HERE, "referans", v + ".json")
        if os.path.isfile(refyol):
            satirlar, _ = R.karsilastir(sm, json.load(open(refyol, encoding="utf-8")), vaka_oku(vj))
            kalan = [r for r in satirlar if not r[7]]
            ekle(ak, v, "regresyon.py kuralı (tests/referans) %d alan, uyuşmayan" % len(satirlar), len(kalan), "= 0",
                 gecti(not kalan))
        analitik(ak, v, d, vj)
        sha_seri = cikti_sha(cikti_dizini(vj))
        # eski ikili
        if o.s.eski:
            de = os.path.join(d0, "eski")
            vje = vaka_yaz(de, v)
            ke = o.seri(vje, B=o.s.eski)
            sh = cikti_sha(cikti_dizini(vje))
            ekle(ak, v, "I1 eski ikili ile SHA aynı (P=1,T=1)", sh[:12] if sh else "yok", "= seri", gecti(ke.rc == 0
                                                                                                          and sh == sha_seri))
            if sh != sha_seri and sh:
                ekle(ak, v, "farklı dosyalar: " + ",".join(sha_farki(cikti_dizini(vje), cikti_dizini(vj))), "", "-", "BİLGİ")
        else:
            ekle(ak, v, "I1 eski ikili ile SHA (--eski verilmedi)", "", "-", "ATLANDI")
        if o.y.np:
            dn = os.path.join(d0, "np1")
            vjn = vaka_yaz(dn, v)
            kn = o.np_(vjn, 1, 1)
            sh = cikti_sha(cikti_dizini(vjn))
            ekle(ak, v, "I1 --np 1%s SHA = seri" % (" --threads 1" if o.y.threads else ""), sh[:12] if sh else "yok",
                 "= seri", gecti(kn.rc == 0 and sh == sha_seri))
        else:
            ekle(ak, v, "I1 --np 1 SHA = seri (--np yok)", "", "-", "ATLANDI")


def ak_operator(o):
    ak = "operator"
    d0 = temiz(os.path.join(o.cal, ak))
    if not o.y.parcheck():
        ekle(ak, "-", "OSCAR_PAR_CHECK=1 PARCHECK satırı yok (P=1 yolu; özellik uygulanmamış)", "", "-", "ATLANDI")
        return
    for v in OP_VAKALAR:
        if o.s.hizli and v in TURB:
            continue
        env = {"OSCAR_PAR_CHECK": "1"}
        d1 = os.path.join(d0, v, "P1")
        vj = vaka_yaz(d1, v, {"control/iterations": 2})
        k1 = o.np_(vj, 1, 1, env) if o.y.np else o.seri(vj, env)
        ref = parcheck_ayristir(k1.cikti)
        a = antisimetri_hatasi(k1.cikti)
        ekle(ak, v, "P=1 PARCHECK %d özet: %s" % (len(ref), " ".join(ref)), len(ref), "> 0",
             gecti(k1.rc == 0 and len(ref) > 0 and a is None))
        if a:
            ekle(ak, v, "P=1 antisimetri: " + a, "", "-", "KALDI")
        if not o.y.np:
            ekle(ak, v, "C.2 P=%s (--np yok)" % ",".join(map(str, o.s.P)), "", "-", "ATLANDI")
            continue
        for P in o.s.P:
            dP = os.path.join(d0, v, "P%d" % P)
            vjP = vaka_yaz(dP, v, {"control/iterations": 2})
            k = o.np_(vjP, P, None, env)
            ozet = parcheck_ayristir(k.cikti)
            a = antisimetri_hatasi(k.cikti)
            if k.rc != 0:
                ekle(ak, v, "C.2 P=%d çıkış kodu" % P, k.rc, "= 0", "KALDI")
                continue
            if a:
                ekle(ak, v, "C.2 P=%d antisimetri: %s" % (P, a), "", "-", "KALDI")
            farkli = [n for n in ref if ozet.get(n) != ref[n]] + [n for n in ozet if n not in ref]
            ekle(ak, v, "C.2 P=%d PARCHECK bit aynı (%d özet); farklı: %s" % (P, len(ref), ",".join(farkli) or "-"),
                 len(farkli), "= 0", gecti(not farkli))
        if o.y.decompose and o.y.comm_tcp:
            dT = os.path.join(d0, v, "TCP4")
            vjT = vaka_yaz(dT, v, {"control/iterations": 2})
            kd = o.decompose(vjT, 4)
            res = o.tcp(vjT, 4, env) if kd.rc == 0 else []
            ozet = parcheck_ayristir(res[0][1]) if res else {}
            farkli = [n for n in ref if ozet.get(n) != ref[n]]
            ekle(ak, v, "C.2 TCP P=4 PARCHECK bit aynı; farklı: %s" % (",".join(farkli) or "-"), len(farkli), "= 0",
                 gecti(kd.rc == 0 and res and all(c == 0 for c in tcp_ozet(res)) and not farkli))


def _k1_degisim(o, v, d):
    c = vaka_sozluk(v)
    dg = {"control/tolerance/" + k: 1e-12 for k in (c.get("control", {}).get("tolerance") or {"U": 0, "p": 0})}
    if c.get("physics", {}).get("flow", True):
        dg["numerics/p_rel_tol"] = 0.0
    # doğrusal 1e-13 aday anahtarları: --check ile tanınıyorsa ekle
    for (blk, ad, val) in K1_ANAHTAR:
        dd = dict(dg)
        dd[blk + "/" + ad] = val
        vj = vaka_yaz(os.path.join(d, "_k1_yoklama"), v, dd)
        k = kos([o.B, vj, "--check"], os.path.dirname(vj), None, 120)
        if "bilinmeyen anahtar '%s.%s'" % (blk, ad) not in k.cikti and k.rc == 0:
            dg[blk + "/" + ad] = val
    return dg


def ak_k(o, kip):
    ak = kip
    siki = kip == "k1"
    d0 = temiz(os.path.join(o.cal, ak))
    vakalar = [v for v in OP_VAKALAR + (["par_kanal3b"] if not siki else []) if not (o.s.hizli and v in TURB)]
    for v in vakalar:
        turb = v in TURB
        if siki:
            dg = _k1_degisim(o, v, d0)
            eksik = [b + "." + a for (b, a, _) in K1_ANAHTAR if (b + "/" + a) not in dg]
            if eksik and v == vakalar[0]:
                ekle(ak, "-", "doğrusal 1e-13/relTol 0 anahtarı tanınmıyor (%s); yalnız tolerance 1e-12, "
                              "p_rel_tol 0 uygulandı" % ",".join(eksik), "", "-", "BİLGİ")
            bagil, taban = (1e-7 if turb else 1e-9), R.MUTLAK_TABAN
            vtu_esik = 1e-6 if turb else 1e-8
        else:
            dg = {}
            bagil, taban, vtu_esik = 1e-4, 1e-6, None
        d1 = os.path.join(d0, v, "P1")
        vj1 = vaka_yaz(d1, v, dg)
        k1 = o.np_(vj1, 1, 1) if o.y.np else o.seri(vj1)
        s1 = summary_oku(cikti_dizini(vj1))
        ok1 = k1.rc == 0 and s1 is not None
        ekle(ak, v, "P=1 temel koşu (%.1f s, %s, %s it)" % (k1.sure, (s1 or {}).get("status"),
                                                          (s1 or {}).get("iterations")), k1.rc, "= 0", gecti(ok1))
        if not ok1:
            continue
        if not siki:
            analitik(ak, v, d1, vj1, "P=1 ")
        if not o.y.np:
            ekle(ak, v, "%s P=%s (--np yok)" % (kip.upper(), ",".join(map(str, o.s.P))), "", "-", "ATLANDI")
            continue
        for P in o.s.P:
            dP = os.path.join(d0, v, "P%d" % P)
            vjP = vaka_yaz(dP, v, dg)
            k = o.np_(vjP, P)
            sP = summary_oku(cikti_dizini(vjP))
            if k.rc != 0 or sP is None:
                ekle(ak, v, "P=%d çıkış kodu" % P, k.rc, "= 0", "KALDI")
                continue
            g, satirlar, metin, kalan = summary_karsilastir(sP, s1, vaka_oku(vj1), bagil, taban)
            ekle(ak, v, "P=%d summary bağıl<=%g: %s" % (P, bagil, metin), len(kalan), "= 0", gecti(g))
            for r in kalan[:5]:
                ekle(ak, v, "  uyuşmayan %s: %s -> %s" % (r[0], r[3], r[4]), r[5], r[6], "BİLGİ")
            if siki and HAVE_NP:
                vt = vtu_karsilastir(os.path.join(cikti_dizini(vjP), "result.vtu"),
                                     os.path.join(cikti_dizini(vj1), "result.vtu"))
                if isinstance(vt, str):
                    ekle(ak, v, "P=%d VTU: %s" % (P, vt), "", "-", "KALDI")
                else:
                    en = max(vt, key=vt.get) if vt else "-"
                    ekle(ak, v, "P=%d VTU L∞/ölçek en kötü alan %s" % (P, en), vt.get(en, 0.0), "<= %g" % vtu_esik,
                         gecti(all(x <= vtu_esik for x in vt.values())))
            if not siki:
                analitik(ak, v, dP, vjP, "P=%d " % P)


def _kume_kos_birlestir(o, vj, P, arka="tcp", env=None, ek=None):
    """Var olan ayrıştırma ile küme koşusu (tcp: yerel Slurm benzetimi, mpi: mpirun) + gerekirse --reconstruct.
    Çıktı dizini önce silinir (eski birleşik sonuç yanıltmasın). Döner (geçti, açıklama)."""
    od = cikti_dizini(vj)
    if os.path.isdir(od):
        shutil.rmtree(od)
    if arka == "tcp":
        res = o.tcp(vj, P, env, ek)
        if not all(c == 0 for c in tcp_ozet(res)):
            return False, "--comm tcp çıkış kodları %s: %s" % (tcp_ozet(res), (res[0][1] + res[0][2]).strip()[-200:])
    else:
        k = o.mpi(vj, P, ek, env)
        if k.rc != 0:
            return False, "--comm mpi çıkış %d: %s" % (k.rc, k.cikti.strip()[-200:])
    if not os.path.isfile(os.path.join(od, "result.vtu")):
        if not o.y.reconstruct:
            return False, "dağıtık çıktı ama --reconstruct yok"
        kr = o.reconstruct(vj)
        if kr.rc != 0:
            return False, "--reconstruct çıkış %d: %s" % (kr.rc, kr.cikti.strip()[-200:])
    return True, "tamam"


def _tcp_zinciri(o, vj, P, env=None, ek_tcp=None, arka="tcp"):
    """decompose → tcp|mpi → reconstruct. Döner (geçti, açıklama)."""
    kd = o.decompose(vj, P)
    if kd.rc != 0:
        return False, "--decompose %d çıkış %d: %s" % (P, kd.rc, kd.cikti.strip()[-200:])
    return _kume_kos_birlestir(o, vj, P, arka, env, ek_tcp)


def ak_determinizm(o):
    ak = "determinizm"
    d0 = temiz(os.path.join(o.cal, ak))
    for v in ["poiseuille", "par_kanal3b"]:
        # D1 P=1 seri
        shas = []
        for t in range(2):
            vj = vaka_yaz(os.path.join(d0, v, "seri_%d" % t), v)
            k = o.seri(vj)
            shas.append(cikti_sha(cikti_dizini(vj)) if k.rc == 0 else None)
        ekle(ak, v, "D1 P=1 seri iki koşu SHA aynı", (shas[0] or "yok")[:12], "= 2. koşu",
             gecti(shas[0] is not None and shas[0] == shas[1]))
        if not o.y.np:
            ekle(ak, v, "D1 --np P (P=2,4) tekrar SHA (--np yok)", "", "-", "ATLANDI")
        else:
            for P in (2, 4):
                for T in ([None, 2] if o.y.threads else [None]):
                    s = []
                    for t in range(2):
                        vj = vaka_yaz(os.path.join(d0, v, "np%d_T%s_%d" % (P, T, t)), v)
                        k = o.np_(vj, P, T)
                        s.append(cikti_sha(cikti_dizini(vj)) if k.rc == 0 else None)
                    ekle(ak, v, "D1 --np %d%s iki koşu SHA aynı" % (P, " --threads %d" % T if T else ""),
                         (s[0] or "yok")[:12], "= 2. koşu", gecti(s[0] is not None and s[0] == s[1]))
        # D2: aynı P (4) Thread ≡ TCP ≡ MPI
        P = 4
        sha = {}
        if o.y.np:
            vj = vaka_yaz(os.path.join(d0, v, "D2_thread"), v)
            k = o.np_(vj, P)
            sha["thread"] = cikti_sha(cikti_dizini(vj)) if k.rc == 0 else None
        if o.y.decompose and o.y.comm_tcp:
            vj = vaka_yaz(os.path.join(d0, v, "D2_tcp"), v)
            g, acik = _tcp_zinciri(o, vj, P)
            sha["tcp"] = cikti_sha(cikti_dizini(vj)) if g else None
            if not g:
                ekle(ak, v, "D2 TCP zinciri: " + acik, "", "-", "KALDI")
            # D1 (küme): aynı ayrıştırma ile ikinci TCP koşusu
            if g:
                g2, acik2 = _kume_kos_birlestir(o, vj, P)
                s2 = cikti_sha(cikti_dizini(vj)) if g2 else None
                ekle(ak, v, "D1 TCP P=4 aynı ayrıştırma iki koşu SHA aynı" + ("" if g2 else ": " + acik2),
                     (s2 or "yok")[:12], "= 1. koşu", gecti(s2 is not None and s2 == sha["tcp"]))
        if o.y.decompose and o.y.comm_mpi and o.y.mpirun:
            vj = vaka_yaz(os.path.join(d0, v, "D2_mpi"), v)
            g, acik = _tcp_zinciri(o, vj, P, arka="mpi")
            sha["mpi"] = cikti_sha(cikti_dizini(vj)) if g else None
            if not g:
                ekle(ak, v, "D2 MPI zinciri: " + acik, "", "-", "KALDI")
            if o.y.reduce and g:
                vjr = vaka_yaz(os.path.join(d0, v, "D2_mpi_reduce"), v)
                gr, acik = _tcp_zinciri(o, vjr, P, None, ["--reduce", "mpi"], arka="mpi")
                s_r, s_m = summary_oku(cikti_dizini(vjr)), summary_oku(cikti_dizini(vj))
                if gr and s_r and s_m:
                    g, _, metin, kalan = summary_karsilastir(s_r, s_m, vaka_oku(vj), 1e-4, 1e-6)
                    ekle(ak, v, "--reduce mpi ↔ varsayılan MPI (K2): " + metin, len(kalan), "= 0", gecti(g))
                else:
                    ekle(ak, v, "--reduce mpi zinciri: " + acik, "", "-", "KALDI")
        else:
            ekle(ak, v, "D2 MPI ayağı (--comm mpi:%s, mpirun:%s)" % (o.y.comm_mpi, bool(o.y.mpirun)), "", "-", "ATLANDI")
        if len(sha) >= 2:
            degerler = set(sha.values())
            ekle(ak, v, "D2 P=4 %s SHA aynı" % "≡".join(sha), ",".join("%s:%s" % (k, (x or "yok")[:8])
                                                                        for k, x in sha.items()),
                 "hepsi aynı", gecti(None not in degerler and len(degerler) == 1))
        else:
            ekle(ak, v, "D2 Thread≡TCP≡MPI (en az iki arka uç gerekli; mevcut: %s)" % (",".join(sha) or "-"), "", "-",
                 "ATLANDI")
    # D3: farklı P yalnız K2
    if o.y.np:
        v = "par_kanal3b"
        s2 = summary_oku(cikti_dizini(os.path.join(d0, v, "np2_TNone_0", v + ".json")))
        s4 = summary_oku(cikti_dizini(os.path.join(d0, v, "np4_TNone_0", v + ".json")))
        if s2 and s4:
            g, _, metin, kalan = summary_karsilastir(s4, s2, vaka_sozluk(v), 1e-4, 1e-6)
            ekle(ak, v, "D3 P=2 ↔ P=4 yalnız K2: " + metin, len(kalan), "= 0", gecti(g))
    else:
        ekle(ak, "par_kanal3b", "D3 P=2 ↔ P=4 K2 (--np yok)", "", "-", "ATLANDI")


def ayristirma_denetle(ak, v, vj, P, ncells, kutu_hacmi=None):
    """--decompose çıktı yapısı: processorK/constant/polyMesh ikili, *ProcAddressing, decomp.json, adresleme bütünlüğü,
    işlemci ağlarının geçerliliği (ag_uret.dogrula)."""
    kok = os.path.dirname(vj)
    ok = True
    dj = os.path.join(kok, "decomp.json")
    if os.path.isfile(dj):
        try:
            dd = json.load(open(dj, encoding="utf-8"))
            np_ = next((dd[k] for k in ("nParts", "n_parts", "nparts", "parts", "nProcs", "P") if k in dd), None)
            ok &= ekle(ak, v, "decomp.json okunur; parça sayısı alanı", np_, "= %d" % P,
                       gecti(np_ is None or int(np_) == P) if np_ is not None else "BİLGİ")
        except Exception as ex:
            ok &= ekle(ak, v, "decomp.json bozuk: %s" % ex, "", "-", "KALDI")
    else:
        ok &= ekle(ak, v, "kökte decomp.json var", "yok", "var", "KALDI")
    tum = []
    for p in range(P):
        pm = os.path.join(kok, "processor%d" % p, "constant", "polyMesh")
        if not os.path.isfile(os.path.join(pm, "faces")):
            ok &= ekle(ak, v, "processor%d/constant/polyMesh var" % p, "yok", "var", "KALDI")
            continue
        bic = A.FoamDosya(os.path.join(pm, "faces")).bicim
        ok &= ekle(ak, v, "processor%d polyMesh biçimi" % p, bic, "binary", gecti(bic == "binary"))
        adr = {}
        for ad in ("cellProcAddressing", "faceProcAddressing", "pointProcAddressing", "boundaryProcAddressing"):
            yol = next((y for y in (os.path.join(pm, ad), os.path.join(kok, "processor%d" % p, ad)) if os.path.isfile(y)),
                       None)
            if yol is None:
                durum = "BİLGİ" if ad == "boundaryProcAddressing" else "KALDI"
                ok &= ekle(ak, v, "processor%d %s var" % (p, ad), "yok", "var", durum)
                continue
            adr[ad] = A.label_oku(yol)
        try:
            ag = A.oku(pm)
            d = A.dogrula(ag, None, 200000)
            kotu = [x[0] for x in d if not x[1] and x[0] not in ("yamalar sınırı ardışık kapsar",)]
            ok &= ekle(ak, v, "processor%d ağı geçerli (%d hücre); kusur: %s" % (p, ag.ncells, ",".join(kotu) or "-"),
                       len(kotu), "= 0", gecti(not kotu))
            if "cellProcAddressing" in adr:
                ok &= ekle(ak, v, "processor%d cellProcAddressing uzunluğu" % p, len(adr["cellProcAddressing"]),
                           "= %d" % ag.ncells, gecti(len(adr["cellProcAddressing"]) == ag.ncells))
            if "pointProcAddressing" in adr and len(adr["pointProcAddressing"]) != len(ag.points):
                ok &= ekle(ak, v, "processor%d pointProcAddressing uzunluğu" % p, len(adr["pointProcAddressing"]),
                           "= %d" % len(ag.points), "KALDI")
            if "faceProcAddressing" in adr and len(adr["faceProcAddressing"]) != ag.nfaces:
                ok &= ekle(ak, v, "processor%d faceProcAddressing uzunluğu" % p, len(adr["faceProcAddressing"]),
                           "= %d" % ag.nfaces, "KALDI")
        except Exception as ex:
            ok &= ekle(ak, v, "processor%d ağı okunamadı: %s" % (p, ex), "", "-", "KALDI")
        if "cellProcAddressing" in adr:
            tum.append(adr["cellProcAddressing"])
    if tum and HAVE_NP:
        c = np.concatenate(tum)
        tam = len(c) == ncells and np.array_equal(np.sort(c), np.arange(ncells))
        ok &= ekle(ak, v, "cellProcAddressing birleşimi 0..N-1 tam bir kez", len(c), "= %d" % ncells, gecti(tam))
    return ok


def hucre_sayisi(o, vj):
    k = kos([o.B, vj, "--check-mesh"], os.path.dirname(vj), None, 600)
    m = re.search(r"Ağ: \d+ nokta, \d+ yüz \(\d+ iç\), (\d+) hücre", k.cikti)
    return int(m.group(1)) if m else None


def ak_uctan_uca(o):
    ak = "uctan-uca"
    d0 = temiz(os.path.join(o.cal, ak))
    v, P = "par_kanal3b", 4
    # İP-8b7: alan (<N>/) ve rapor (postProcessing) dosyaları da karşılaştırılsın diye foam çıktısı ve raporlar açık
    # (kutu ağında case_dir = vaka dizini).
    ek = {"output/foam": {"enabled": True, "case_dir": "."},
          "output/reports": [{"name": "p_giris", "kind": "surface", "operation": "area-weighted-average",
                              "field": "p", "patch": "inlet"},
                             {"name": "kuvvet", "kind": "force", "patches": ["walls"]}]}
    def polymesh_vaka(dizin):
        """İP-8b7: `--reconstruct` kökte GLOBAL constant/polyMesh/boundary ister; kutu ağı polyMesh'e yazılıp vaka ona
        bağlanır (zincir ve --np 4 aynı ağı okur)."""
        vj0 = vaka_yaz(dizin, v, ek)
        os.makedirs(os.path.join(dizin, "0"), exist_ok=True)   # output.foam: vaka kökünde 0/ yoksa alanlar yazılmaz (UYARI)
        kw = o.seri(vj0, ek=["--check-mesh", "--write-mesh", os.path.join(dizin, "constant", "polyMesh")])
        c = vaka_oku(vj0)
        c["mesh"] = {"type": "polyMesh", "path": "constant/polyMesh"}
        with open(vj0, "w", encoding="utf-8") as f:
            json.dump(c, f, indent=1, ensure_ascii=False)
        return vj0, kw

    vjs = vaka_yaz(os.path.join(d0, "seri"), v, ek)
    ks = o.seri(vjs)
    ekle(ak, v, "P=1 seri temel koşu", ks.rc, "= 0", gecti(ks.rc == 0))
    eksik = [b for b, x in (("--decompose", o.y.decompose), ("--comm tcp", o.y.comm_tcp),
                            ("--reconstruct", o.y.reconstruct), ("--np", o.y.np)) if not x]
    if eksik:
        ekle(ak, v, "decompose 4 → tcp → reconstruct ≡ --np 4 (eksik: %s)" % " ".join(eksik), "", "-", "ATLANDI")
        return
    vj, kw = polymesh_vaka(os.path.join(d0, "zincir"))
    if not ekle(ak, v, "kutu ağı polyMesh'e yazıldı (zincir; --reconstruct için global boundary)", kw.rc, "= 0", gecti(kw.rc == 0)):
        return
    kd = o.decompose(vj, P)
    if not ekle(ak, v, "--decompose %d çıkış kodu (%.1f s)" % (P, kd.sure), kd.rc, "= 0", gecti(kd.rc == 0)):
        return
    ayristirma_denetle(ak, v, vj, P, hucre_sayisi(o, vj) or -1)
    res = o.tcp(vj, P)
    if not ekle(ak, v, "--comm tcp %d yerel rank (Slurm benzetimi) çıkış kodları" % P, str(tcp_ozet(res)), "hepsi 0",
                gecti(all(c == 0 for c in tcp_ozet(res)))):
        ekle(ak, v, "rank 0 çıktı sonu: " + (res[0][1] + res[0][2]).strip()[-160:], "", "-", "BİLGİ")
        return
    # İP-8b7: küme kipi VTU yazmaz; processor<K>/<N>/ yazar; tek parça sonuç --reconstruct ile alınır
    od = cikti_dizini(vj)
    vtu_var = [f for f in ("result.vtu", "boundary.vtp") if os.path.isfile(os.path.join(od, f))]
    ekle(ak, v, "küme kipi (tcp) VTU yazmaz (--reconstruct öncesi; sözleşme İP-8b7)", ",".join(vtu_var) or "yok", "yok",
         gecti(not vtu_var))
    nit = (summary_oku(od) or {}).get("iterations")
    pdirs = [os.path.isdir(os.path.join(os.path.dirname(vj), "processor%d" % k, str(nit))) for k in range(P)]
    ekle(ak, v, "küme kipi processor<K>/<N>/ yazdı (K=0..%d, N=%s)" % (P - 1, nit), str(sum(pdirs)), str(P), gecti(all(pdirs)))
    kr = o.reconstruct(vj)
    if not ekle(ak, v, "--reconstruct çıkış kodu", kr.rc, "= 0", gecti(kr.rc == 0)):
        return
    vjn, kwn = polymesh_vaka(os.path.join(d0, "np4"))
    kn = o.np_(vjn, P) if kwn.rc == 0 else kwn
    odn = cikti_dizini(vjn)
    vtu_np = [f for f in ("result.vtu", "boundary.vtp") if os.path.isfile(os.path.join(odn, f))]
    ekle(ak, v, "--np %d seri gibi tek parça VTU yazar (sözleşme İP-8b7)" % P, ",".join(vtu_np) or "yok", "result.vtu,boundary.vtp",
         gecti(kn.rc == 0 and len(vtu_np) == 2))
    a, b = ortak_sha(vj), ortak_sha(vjn)
    g = kn.rc == 0 and a is not None and a == b
    nort = len(ortak_dosyalar(vj))
    ekle(ak, v, "decompose→tcp→reconstruct ≡ --np 4: ortak dosyalar (<N>/ alanlar, residuals.csv, postProcessing, summary; "
         "VTU hariç) SHA [%d dosya]" % nort, (a or "yok")[:12], (b or "yok")[:12], gecti(g))
    if not g and a and b:
        ekle(ak, v, "farklı dosyalar: " + ",".join(ortak_farki(vj, vjn)), "", "-", "BİLGİ")


def ak_cok_rank(o):
    ak = "cok-rank"
    d0 = temiz(os.path.join(o.cal, ak))
    v = "par_kanal3b"
    dg = {"mesh/n": [32, 16, 16]}
    vj1 = vaka_yaz(os.path.join(d0, "P1"), v, dg)
    k1 = o.seri(vj1)
    s1 = summary_oku(cikti_dizini(vj1))
    if not ekle(ak, v, "P=1 temel (32x16x16=8192 hücre, %.1f s, %s it)" % (k1.sure, (s1 or {}).get("iterations")),
                k1.rc, "= 0", gecti(k1.rc == 0 and s1 and s1.get("converged"))):
        return
    analitik(ak, v, os.path.dirname(vj1), vj1, "P=1 ")
    if not o.y.np:
        ekle(ak, v, "Thread arka ucu P=%s (--np yok)" % ",".join(map(str, o.s.cok_rank)), "", "-", "ATLANDI")
        return
    for P in o.s.cok_rank:
        vj = vaka_yaz(os.path.join(d0, "P%d" % P), v, dg)
        k = o.np_(vj, P)
        s = summary_oku(cikti_dizini(vj))
        if not ekle(ak, v, "P=%d (%d hücre/rank) çıkış, yakınsama (%.1f s)" % (P, 8192 // P, k.sure), k.rc, "= 0",
                    gecti(k.rc == 0 and s and s.get("converged"))):
            continue
        g, _, metin, kalan = summary_karsilastir(s, s1, vaka_oku(vj1), 1e-4, 1e-6)
        ekle(ak, v, "P=%d K2 ↔ P=1: %s" % (P, metin), len(kalan), "= 0", gecti(g))
        analitik(ak, v, os.path.dirname(vj), vj, "P=%d " % P)


def pit_ortalama(od, atla=1):
    """residuals.csv pIt sütunu ortalaması (ilk 'atla' iterasyon hariç)."""
    yol = os.path.join(od, "residuals.csv")
    if not os.path.isfile(yol):
        return None
    sat = open(yol, encoding="utf-8").read().strip().splitlines()
    bas = sat[0].split(",")
    if "pIt" not in bas:
        return None
    i = bas.index("pIt")
    v = [float(l.split(",")[i]) for l in sat[1 + atla:] if l.strip()]
    return sum(v) / len(v) if v else None


def ak_iterasyon_buyume(o):
    ak = "iterasyon-buyume"
    d0 = temiz(os.path.join(o.cal, ak))
    v = "par_kanal3b"
    N = 30
    sabit = {"control/iterations": N, "control/tolerance": {"U": 1e-30, "p": 1e-30}, "control/log_interval": N}
    Ps = o.s.buyume
    nler = {P: A.boyut_sec(o.s.buyume_hucre * P, "hex", (0.6, 0.1, 0.1)) for P in Ps}
    P0 = Ps[0]
    vj = vaka_yaz(os.path.join(d0, "seri_P%d_agi" % P0), v, dict(sabit, **{"mesh/n": list(nler[P0])}))
    k = o.seri(vj)
    p0 = pit_ortalama(cikti_dizini(vj))
    n0 = nler[P0][0] * nler[P0][1] * nler[P0][2]
    ekle(ak, v, "P=1 seri, P=%d ağı (%d hücre) %d dış it. ortalama pIt (%.1f s)" % (P0, n0, N, k.sure),
         p0 if p0 is not None else "yok", "-", gecti(k.rc == 0 and p0 is not None))
    if not o.y.np:
        ekle(ak, v, "P=%s, ~%d hücre/rank pIt büyümesi (--np yok)" % (",".join(map(str, Ps)), o.s.buyume_hucre), "",
             "-", "ATLANDI")
        return
    pit = {}
    for P in Ps:
        n = nler[P]
        vjP = vaka_yaz(os.path.join(d0, "P%d" % P), v, dict(sabit, **{"mesh/n": list(n)}))
        kP = o.np_(vjP, P)
        pit[P] = pit_ortalama(cikti_dizini(vjP)) if kP.rc == 0 else None
        ekle(ak, v, "P=%d, %dx%dx%d (%d hücre/rank) ortalama pIt (%.1f s)" % (P, n[0], n[1], n[2],
                                                                          n[0] * n[1] * n[2] // P, kP.sure),
             pit[P] if pit[P] is not None else "yok", "-", gecti(pit[P] is not None))
    if pit.get(P0):
        for P in Ps[1:]:
            if pit.get(P) is not None:
                r = pit[P] / pit[P0]
                ekle(ak, v, "pIt(P=%d)/pIt(P=%d)" % (P, P0), r, "<= 1.5", gecti(r <= 1.5))


def _rss_olc(o, ak, etiket, vj, ncells, esik_kb, np_=None):
    k = o.np_(vj, np_) if np_ else o.seri(vj)
    if k.rc != 0 or not k.rss_kb:
        return ekle(ak, etiket, "koşu (rc %s, RSS %s)" % (k.rc, k.rss_kb), k.rc, "= 0", "KALDI")
    b = k.rss_kb * 1024.0 / ncells / 1000.0
    return ekle(ak, etiket, "%s tepe RSS %.0f MB, %d hücre -> kB/hücre" % ("--np %d" % np_ if np_ else "seri",
                                                                          k.rss_kb / 1024.0, ncells),
                b, "<= %g" % esik_kb, gecti(b <= esik_kb))


def ak_bellek(o):
    ak = "bellek"
    d0 = temiz(os.path.join(o.cal, ak))
    v = "par_kanal3b"
    Nc = int(o.s.cozucu_bellek_hucre)
    it = {"control/iterations": 3, "control/tolerance": {"U": 1e-30, "p": 1e-30}}
    # çözücü: hex (kutu) ve polihedral (ag_uret) ağ
    n = A.boyut_sec(Nc, "hex")
    vjh = vaka_yaz(os.path.join(d0, "cozucu_hex"), v, dict(it, **{"mesh/n": list(n)}))
    nh = n[0] * n[1] * n[2]
    pmd = os.path.join(d0, "cozucu_poli", "ag")
    ag = A.uret("poli", hucre=Nc)
    A.yaz(ag, os.path.join(pmd, "constant", "polyMesh"))
    vjp = vaka_yaz(os.path.join(d0, "cozucu_poli"), v, dict(it, **{"mesh": {"type": "polyMesh", "path": pmd}}))
    npc = ag.ncells
    del ag
    _rss_olc(o, ak, "hex", vjh, nh, 2.6)
    _rss_olc(o, ak, "polihedral", vjp, npc, 5.0)
    if o.y.np:
        _rss_olc(o, ak, "hex", vjh, nh, 2.6, 4)
        _rss_olc(o, ak, "polihedral", vjp, npc, 5.0, 4)
    else:
        ekle(ak, "-", "--np 4 RSS/hücre (--np yok)", "", "-", "ATLANDI")
    # ayrıştırma aracı
    if not o.y.decompose:
        ekle(ak, "-", "ayrıştırma aracı RSS/hücre ve s/M hücre (--decompose yok)", "", "-", "ATLANDI")
        return
    Nd = int(o.s.bellek_hucre)
    for tip, esik in (("hex", 0.45), ("poli", 1.0)):
        dd = temiz(os.path.join(d0, "ayristirma_" + tip))
        ag = A.uret(tip, hucre=Nd)
        A.yaz(ag, os.path.join(dd, "ag", "constant", "polyMesh"))
        nc = ag.ncells
        del ag
        vj = vaka_yaz(dd, v, {"mesh": {"type": "polyMesh", "path": os.path.join(dd, "ag")}})
        ek = ["--threads", "4"] if o.y.threads else []
        k = kos([o.B, vj, "--decompose", "4"] + ek, dd, None, o.s.zaman)
        if k.rc != 0 or not k.rss_kb:
            ekle(ak, tip, "--decompose 4 çıkış kodu", k.rc, "= 0", "KALDI")
            continue
        b = k.rss_kb * 1024.0 / nc / 1000.0
        ekle(ak, tip, "--decompose 4%s %d hücre: tepe RSS %.0f MB -> kB/hücre" % (" --threads 4" if ek else "", nc,
                                                                                  k.rss_kb / 1024.0),
             b, "<= %g" % esik, gecti(b <= esik))
        sm = k.sure / (nc / 1e6)
        ekle(ak, tip, "--decompose 4 süre %.1f s -> s / M hücre" % k.sure, sm, "<= 6", gecti(sm <= 6.0))


def ak_yeniden_baslatma(o):
    ak = "yeniden-baslatma"
    d0 = temiz(os.path.join(o.cal, ak))
    v = "par_kanal3b"
    if not o.y.restart:
        ekle(ak, v, "dur+devam ≡ kesintisiz (bayrak yok: %s)" % "/".join(RESTART_BAYRAK), "", "-", "ATLANDI")
        return
    N = 60
    sabit = {"control/tolerance": {"U": 1e-30, "p": 1e-30}}
    for kip in ["seri"] + (["np4"] if o.y.np else []):
        ek = ["--np", "4"] if kip == "np4" else []
        vj = vaka_yaz(os.path.join(d0, kip, "kesintisiz"), v, dict(sabit, **{"control/iterations": N}))
        k = kos([o.B, vj] + ek, os.path.dirname(vj), None, o.s.zaman)
        vjd = vaka_yaz(os.path.join(d0, kip, "dur_devam"), v, dict(sabit, **{"control/iterations": N // 2}))
        k1 = kos([o.B, vjd] + ek, os.path.dirname(vjd), None, o.s.zaman)
        vaka_yaz(os.path.join(d0, kip, "dur_devam"), v, dict(sabit, **{"control/iterations": N}))
        k2 = kos([o.B, vjd, o.y.restart] + ek, os.path.dirname(vjd), None, o.s.zaman)
        if k.rc or k1.rc or k2.rc:
            ekle(ak, v, "%s koşular (kesintisiz, dur, devam) çıkış" % kip, "%s/%s/%s" % (k.rc, k1.rc, k2.rc), "0/0/0",
                 "KALDI")
            continue
        sa, sb = summary_oku(cikti_dizini(vj)), summary_oku(cikti_dizini(vjd))
        g, _, metin, kalan = summary_karsilastir(sb, sa, vaka_oku(vj), 1e-4, 1e-6)
        ekle(ak, v, "%s dur(%d)+devam ≡ kesintisiz(%d) K2: %s" % (kip, N // 2, N, metin), len(kalan), "= 0", gecti(g))
        a, b = cikti_sha(cikti_dizini(vj)), cikti_sha(cikti_dizini(vjd))
        ekle(ak, v, "%s dur+devam SHA = kesintisiz (hedef)" % kip, "aynı" if a == b else "farklı", "aynı", "BİLGİ")


ANLASILIR = ("hata", "error", "geçersiz", "bulunamadı", "açılamadı", "eksik", "uyuşm", "bozuk", "invalid", "missing")


def anlasilir(metin, anahtarlar=()):
    t = (metin or "").lower()
    if any(k in t for k in ("segmentation", "terminate called", "core dumped", "traceback")):
        return False
    return any(k in t for k in ANLASILIR) and (not anahtarlar or any(k.lower() in t for k in anahtarlar))


def hata_satiri(ak, v, ad, rc_list, metin, anahtarlar=()):
    rcs = rc_list if isinstance(rc_list, list) else [rc_list]
    asili = any(c == -9 or c is None for c in rcs) or "[ZAMAN AŞIMI]" in (metin or "")
    sinyal = any(c is not None and c < 0 for c in rcs)
    g = all(c not in (0, None) for c in rcs) and not asili and not sinyal and anlasilir(metin, anahtarlar)
    ilk = next((l.strip() for l in (metin or "").splitlines() if re.search(r"hata|error", l, re.I)), "")
    return ekle(ak, v, "%s -> %s" % (ad, ilk[:70] or "(ileti yok)"), str(rcs), "!= 0, ileti", gecti(g))


def ak_hata_yollari(o):
    ak = "hata-yollari"
    d0 = temiz(os.path.join(o.cal, ak))
    v = "par_kanal3b"
    k = kos([o.B, os.path.join(d0, "yok.json")], d0, None, 60)
    hata_satiri(ak, "seri", "olmayan vaka dosyası", k.rc, k.cikti, ("yok.json",))
    vj = vaka_yaz(os.path.join(d0, "seri"), v)
    k = kos([o.B, vj, "--bilinmeyen-bayrak"], d0, None, 60)
    hata_satiri(ak, "seri", "bilinmeyen bayrak", k.rc, k.cikti, ("bilinmeyen",))
    k = kos([o.B, vj, "--write-mesh"], d0, None, 60)
    hata_satiri(ak, "seri", "--write-mesh argümansız", k.rc, k.cikti, ("write-mesh",))
    if o.y.np:
        for bozuk in ("0", "-2", "iki"):
            k = kos([o.B, vj, "--np", bozuk], d0, None, 60)
            hata_satiri(ak, "np", "--np %s" % bozuk, k.rc, k.cikti, ("np",))
    else:
        ekle(ak, "np", "--np geçersiz değerler (--np yok)", "", "-", "ATLANDI")
    if not (o.y.decompose and o.y.comm_tcp):
        ekle(ak, v, "P≠nParts, eksik processor dizini, bozuk addressing (--decompose/--comm tcp yok)", "", "-",
             "ATLANDI")
        return
    zt = 90

    def hazir(ad):
        vj = vaka_yaz(os.path.join(d0, ad), v)
        kd = o.decompose(vj, 4)
        return vj if kd.rc == 0 else None
    vj = hazir("p_uyusmaz")
    if vj:
        res = o.tcp(vj, 2, zaman=zt)
        hata_satiri(ak, v, "decompose 4, tcp 2 rank (P≠nParts)", tcp_ozet(res), res[0][1] + res[0][2],
                    ("4", "nparts", "parça", "rank"))
    vj = hazir("eksik_processor")
    if vj:
        kok = os.path.dirname(vj)
        os.rename(os.path.join(kok, "processor3"), os.path.join(kok, "processor3_kayip"))
        res = o.tcp(vj, 4, zaman=zt)
        tum = "".join(a + b for _, a, b in res)
        hata_satiri(ak, v, "processor3 eksik, tcp 4 rank", tcp_ozet(res), tum, ("processor3", "processor"))
        k = kos([o.B, vj, "--reconstruct"], kok, None, zt)
        hata_satiri(ak, v, "processor3 eksik, --reconstruct", k.rc, k.cikti, ("processor",))
    vj = hazir("bozuk_adres")
    if vj:
        kok = os.path.dirname(vj)
        pm = os.path.join(kok, "processor1", "constant", "polyMesh")
        yol = next((y for y in (os.path.join(pm, "cellProcAddressing"),
                                os.path.join(kok, "processor1", "cellProcAddressing")) if os.path.isfile(y)), None)
        if yol is None:
            ekle(ak, v, "bozuk addressing: processor1 cellProcAddressing bulunamadı", "", "-", "KALDI")
        else:
            b = open(yol, "rb").read()
            open(yol, "wb").write(b[:max(len(b) // 2, 1)])     # yarıya kes
            res = o.tcp(vj, 4, zaman=zt)
            tum = "".join(a + c for _, a, c in res)
            hata_satiri(ak, v, "cellProcAddressing yarıya kesik, tcp 4 rank", tcp_ozet(res), tum,
                        ("addressing", "adresleme", "cellProcAddressing", "processor1"))
            k = kos([o.B, vj, "--reconstruct"], kok, None, zt)
            hata_satiri(ak, v, "cellProcAddressing yarıya kesik, --reconstruct", k.rc, k.cikti,
                        ("addressing", "adresleme", "cellProcAddressing", "processor1"))


# ================================================================== giriş
class Secenek:
    pass


def main(argv):
    t0 = time.time()
    s = Secenek()
    s.eski, s.hizli, s.P = None, False, [2, 4, 8]
    s.cok_rank, s.buyume, s.buyume_hucre = [16, 64, 128, 512], [4, 16, 64], 20000
    s.bellek_hucre, s.cozucu_bellek_hucre = 1e6, 2e5
    s.mpirun, s.zaman = "mpirun --oversubscribe -np {P}", 1800
    if hasattr(os, "geteuid") and os.geteuid() == 0:     # OpenMPI root altında (kapsayıcı) ek bayrak ister
        s.mpirun += " --allow-run-as-root"
    pos, alt = [], []
    liste = lambda x: [int(q) for q in x.split(",") if q]
    i = 0
    try:
        while i < len(argv):
            a = argv[i]
            nxt = lambda: argv[i + 1]
            if a in ("-h", "--help"):
                print(__doc__)
                return 0
            elif a == "--hizli":
                s.hizli = True
            elif a == "--eski":
                s.eski = os.path.abspath(nxt()); i += 1
            elif a == "--P":
                s.P = liste(nxt()); i += 1
            elif a == "--cok-rank":
                s.cok_rank = liste(nxt()); i += 1
            elif a == "--buyume":
                s.buyume = liste(nxt()); i += 1
            elif a == "--buyume-hucre":
                s.buyume_hucre = int(float(nxt())); i += 1
            elif a == "--bellek-hucre":
                s.bellek_hucre = float(nxt()); i += 1
            elif a == "--cozucu-bellek-hucre":
                s.cozucu_bellek_hucre = float(nxt()); i += 1
            elif a == "--mpirun":
                s.mpirun = nxt(); i += 1
            elif a == "--zaman-asimi":
                s.zaman = float(nxt()); i += 1
            elif a.startswith("--"):
                print("HATA: bilinmeyen seçenek " + a)
                return 2
            elif a in ALTKOMUTLAR or a == "hepsi":
                alt.append(a)
            else:
                pos.append(a)
            i += 1
    except IndexError:
        print("HATA: %s bir değer ister" % argv[i])
        return 2
    if not pos:
        print(__doc__)
        return 2
    cozucu = os.path.abspath(pos[0])
    if not os.path.isfile(cozucu):
        print("HATA: çözücü bulunamadı: " + cozucu)
        return 2
    if s.eski and not os.path.isfile(s.eski):
        print("HATA: eski ikili bulunamadı: " + s.eski)
        return 2
    cal = os.path.abspath(pos[1]) if len(pos) > 1 else os.path.join(os.path.expanduser("~"), "op_par_runs")
    op = os.path.dirname(HERE)
    if os.path.commonpath([cal, op]) == op:
        print("HATA: çalışma dizini OP/ içinde olamaz: " + cal)
        return 2
    if s.hizli:
        s.cozucu_bellek_hucre = min(s.cozucu_bellek_hucre, 1e5)
        s.buyume_hucre = min(s.buyume_hucre, 5000)
    os.makedirs(cal, exist_ok=True)
    if not alt or "hepsi" in alt:
        alt = list(ALTKOMUTLAR)
    y = Yetenek(cozucu, cal)
    print("Çözücü: %s\nÇalışma dizini: %s\nnumpy: %s\nYetenekler: %s\nAlt komutlar: %s\n" % (
        cozucu, cal, "var" if HAVE_NP else "YOK", y.ozet(), " ".join(alt)), flush=True)
    o = Ortam(cozucu, cal, y, s)
    islev = {"seri-koruma": ak_seri_koruma, "operator": ak_operator, "k1": lambda o: ak_k(o, "k1"),
             "k2": lambda o: ak_k(o, "k2"), "determinizm": ak_determinizm, "uctan-uca": ak_uctan_uca,
             "cok-rank": ak_cok_rank, "iterasyon-buyume": ak_iterasyon_buyume, "bellek": ak_bellek,
             "yeniden-baslatma": ak_yeniden_baslatma, "hata-yollari": ak_hata_yollari}
    for a in ALTKOMUTLAR:
        if a not in alt:
            continue
        t1 = time.time()
        print("== %s" % a, flush=True)
        try:
            islev[a](o)
        except Exception as ex:
            import traceback
            traceback.print_exc()
            ekle(a, "-", "beklenmeyen test altyapısı hatası: %s" % ex, "", "-", "KALDI")
        ekle(a, "-", "alt komut süresi %.1f s" % (time.time() - t1), "", "-", "BİLGİ")
    say = tablo()
    genel = say.get("KALDI", 0) == 0
    print("\nÖzet: %s" % ", ".join("%s %d" % kv for kv in sorted(say.items())))
    print("Toplam süre: %.0f s" % (time.time() - t0))
    print("GENEL: %s%s" % ("GEÇTI" if genel else "KALDI",
                           "  (%d ATLANDI: sözleşme özelliği henüz yok)" % say["ATLANDI"] if say.get("ATLANDI") else ""))
    return 0 if genel else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))

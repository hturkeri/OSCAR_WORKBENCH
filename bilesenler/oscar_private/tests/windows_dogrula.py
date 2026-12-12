# -*- coding: utf-8 -*-
"""OSCAR Private - Windows dogrulama yardimci betigi (windows_dogrula.bat cagirir).

Adimlar:
  1) ortam: Python, PySide6, pytest, numpy, exe + SHA-256 (certutil), g++ (varsa), cekirdek sayisi
  2) exe ile regresyon (tests/regresyon.py <exe> <calisma_dizini>)
  3) Workbench OSCAR Private pytest testleri (gercek Qt: QT_QPA_PLATFORM=windows)
  4) Paralel olcekleme (thread iletisimi): par_poisson 1/2/4/8 rank -> sure + hizlanma tablosu
  5) Windows TCP (localhost): exe TCP destekliyorsa 2 ve 4 rank; desteklemiyorsa ATLANDI;
     5b (bilgi) g++ varsa par_tcp_test ile 2 ve 4 rank TCP senaryolari

Yalniz Python std. Hicbir kaynak dosyayi degistirmez; tum uretilen dosyalar OP disindaki
%USERPROFILE%\\op_windows_dogrula altina yazilir; tek istisna rapor:
OP\\tests\\windows_dogrula_sonuc.txt
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time

IS_WIN = os.name == "nt"
TESTS = os.path.dirname(os.path.abspath(__file__))
OP = os.path.dirname(TESTS)
REPO = os.path.dirname(os.path.dirname(OP))          # ANSYS_WORKBENCH
SRC = os.path.join(OP, "src")

GECTI, KALDI, ATLANDI, BILGI = "GEÇTİ", "KALDI", "ATLANDI", "BİLGİ"

satirlar = []     # rapor satirlari
ozet = []         # (adim, durum, sure_s, not)


def yaz(s=""):
    print(s, flush=True)
    satirlar.append(s)


def baslik(s):
    yaz("")
    yaz("=" * 78)
    yaz(s)
    yaz("=" * 78)


def adim_bitir(ad, durum, t0, not_=""):
    sure = time.time() - t0
    ozet.append((ad, durum, sure, not_))
    yaz(">>> %s: %s  (%.0f s)%s" % (ad, durum, sure, ("  - " + not_) if not_ else ""))


def kill_tree(p):
    try:
        if IS_WIN:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], capture_output=True)
        else:
            p.kill()
    except Exception:
        pass


def calistir(cmd, cwd=None, env=None, timeout=1800, log=None, sessiz=False):
    """Komutu calistirir, ciktiyi satir satir ekrana + log dosyasina yazar.
    Donus: (rc, cikti_metni, zaman_asimi_mi)"""
    e = dict(os.environ)
    e["PYTHONUTF8"] = "1"
    e["PYTHONIOENCODING"] = "utf-8"
    e["PYTHONDONTWRITEBYTECODE"] = "1"
    e["PYTHONUNBUFFERED"] = "1"
    if env:
        e.update(env)
    if not sessiz:
        print("$ " + " ".join('"%s"' % c if " " in str(c) else str(c) for c in cmd), flush=True)
    try:
        p = subprocess.Popen([str(c) for c in cmd], cwd=cwd, env=e, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                             text=True, encoding="utf-8", errors="replace", bufsize=1)
    except Exception as ex:                                      # exe yok / calistirilamadi
        return -1, "CALISTIRILAMADI: %s" % ex, False
    dolu = {"to": False}

    def oldur():
        dolu["to"] = True
        kill_tree(p)

    tm = threading.Timer(timeout, oldur)
    tm.start()
    cikti = []
    lf = open(log, "w", encoding="utf-8") if log else None
    try:
        for ln in p.stdout:
            cikti.append(ln)
            if lf:
                lf.write(ln)
            if not sessiz:
                sys.stdout.write(ln)
                sys.stdout.flush()
        p.wait()
    finally:
        tm.cancel()
        if lf:
            lf.close()
    return p.returncode, "".join(cikti), dolu["to"]


def son(metin, n=15):
    return "\n".join(metin.rstrip().splitlines()[-n:])


def sha256_certutil(path):
    if not IS_WIN:
        return None
    rc, out, _ = calistir(["certutil", "-hashfile", path, "SHA256"], timeout=120, sessiz=True)
    for ln in out.splitlines():
        h = ln.strip().replace(" ", "").lower()
        if re.fullmatch(r"[0-9a-f]{64}", h):
            return h
    return None


def sha256_py(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for blk in iter(lambda: f.read(1 << 20), b""):
            h.update(blk)
    return h.hexdigest()


def gpp_bul():
    g = shutil.which("g++")
    if g:
        return g
    if IS_WIN:
        adaylar = [os.path.expandvars(r"%USERPROFILE%\msys64\ucrt64\bin"),
                   os.path.expandvars(r"%USERPROFILE%\msys64\mingw64\bin"),
                   r"C:\msys64\ucrt64\bin", r"C:\msys64\mingw64\bin", r"C:\mingw64\bin", r"C:\mingw32\bin",
                   r"C:\MinGW\bin", r"C:\ProgramData\mingw64\mingw64\bin", r"C:\Program Files\mingw-w64\bin",
                   os.path.expandvars(r"%USERPROFILE%\mingw64\bin"), os.path.expandvars(r"%USERPROFILE%\scoop\apps\mingw\current\bin")]
        for d in adaylar:
            p = os.path.join(d, "g++.exe")
            if os.path.isfile(p):
                return p
    return None


def derle(gpp, kaynaklar, cikti, ekstra_bayrak=(), ekstra_lib=()):
    env = {"PATH": os.path.dirname(gpp) + os.pathsep + os.environ.get("PATH", "")}
    cmd = [gpp, "-std=c++17", "-O2", "-Wall", "-Wextra", "-pthread", "-I", SRC] + list(ekstra_bayrak) + \
          kaynaklar + ["-o", cikti] + list(ekstra_lib)
    t0 = time.time()
    rc, out, to = calistir(cmd, env=env, timeout=900, sessiz=True)
    nw = out.count("warning:")
    yaz("  derleme %s: rc=%s, uyarı=%d, %.0f s" % (os.path.basename(cikti), rc, nw, time.time() - t0))
    if rc != 0:
        yaz(son(out, 25))
    return rc == 0 and os.path.isfile(cikti), nw


def pytest_ozet(out):
    d = {}
    for k in ("passed", "failed", "skipped", "error", "errors", "xfailed", "xpassed", "deselected"):
        m = re.search(r"(\d+) %s" % k, out)
        d[k] = int(m.group(1)) if m else 0
    return d


# ------------------------------------------------------------------------------------------------ ADIM 1
def adim1(a, ctx):
    baslik("ADIM 1 - Ortam: Python, PySide6, exe, SHA-256, derleyici, çekirdek sayısı")
    t0 = time.time()
    ok = True
    notlar = []
    yaz("Python    : %s" % sys.version.replace("\n", " "))
    yaz("Python yolu: %s" % sys.executable)
    yaz("Sistem    : %s" % (os.environ.get("OS", "") + " " + sys.platform))
    for mod, zorunlu in (("PySide6", True), ("pytest", True), ("numpy", False)):
        rc, out, _ = calistir([sys.executable, "-c",
                               "import %s as m;print(getattr(m,'__version__','?'))" % mod], timeout=120, sessiz=True)
        if rc == 0:
            yaz("%-10s: VAR (%s)" % (mod, out.strip().splitlines()[-1] if out.strip() else "?"))
        else:
            yaz("%-10s: YOK%s" % (mod, "" if zorunlu else "  (isteğe bağlı; regresyon ölçütleri 'ATLANDI' olur)"))
            if zorunlu:
                ok = False
                notlar.append("%s yok" % mod)
    exe = a.exe
    if os.path.isfile(exe):
        yaz("Exe       : VAR  %s (%d bayt)" % (exe, os.path.getsize(exe)))
        hc = sha256_certutil(exe)
        hp = sha256_py(exe)
        yaz("SHA-256 (certutil): %s" % (hc or "(certutil yok/okunamadı)"))
        yaz("SHA-256 (python)  : %s" % hp)
        if hc and hc != hp:
            yaz("UYARI: certutil ve python özetleri farklı!")
            ok = False
            notlar.append("SHA-256 uyuşmuyor")
        ctx["sha"] = hc or hp
        rc, out, _ = calistir([exe, "--version"], timeout=30, sessiz=True)
        yaz("exe --version: rc=%s  %s" % (rc, out.strip()))
        if rc != 0:
            ok = False
            notlar.append("exe --version çalışmadı")
        rc, out, _ = calistir([exe, "--help"], timeout=30, sessiz=True)
        ctx["help"] = out
        yaz("exe --help seçenekleri:")
        for ln in out.splitlines():
            yaz("    " + ln)
    else:
        yaz("Exe       : YOK  %s" % exe)
        ok = False
        notlar.append("exe yok")
        ctx["help"] = ""
    gpp = gpp_bul()
    ctx["gpp"] = gpp
    if gpp:
        rc, out, _ = calistir([gpp, "--version"], env={"PATH": os.path.dirname(gpp) + os.pathsep + os.environ.get("PATH", "")},
                              timeout=60, sessiz=True)
        yaz("g++       : VAR  %s  (%s)" % (gpp, out.splitlines()[0] if out else "?"))
    else:
        yaz("g++       : YOK (adım 4 ve 5b derleme gerektirir; MinGW-w64/MSYS2 kurulup PATH'e eklenirse çalışır)")
    nproc = os.environ.get("NUMBER_OF_PROCESSORS") or str(os.cpu_count())
    ctx["nproc"] = nproc
    yaz("NUMBER_OF_PROCESSORS = %s   (os.cpu_count() = %s)" % (nproc, os.cpu_count()))
    adim_bitir("1) Ortam / exe / SHA-256", GECTI if ok else KALDI, t0, "; ".join(notlar))


# ------------------------------------------------------------------------------------------------ ADIM 2
def adim2(a, ctx):
    baslik("ADIM 2 - Regresyon: exe + tests/regresyon.py (referanslara karşı)")
    t0 = time.time()
    if not os.path.isfile(a.exe):
        yaz("exe yok, adım yapılamaz.")
        adim_bitir("2) Regresyon", KALDI, t0, "exe yok")
        return
    calisma = os.path.join(a.work, "regresyon")
    os.makedirs(calisma, exist_ok=True)
    cmd = [sys.executable, "-B", os.path.join(TESTS, "regresyon.py"), a.exe, calisma]
    if a.hizli:
        cmd.append("--hizli")
    rc, out, to = calistir(cmd, cwd=a.work, timeout=3600, log=os.path.join(a.work, "log_2_regresyon.txt"))
    genel = re.search(r"GENEL[^\n]*", out)
    yaz("regresyon.py çıkış kodu: %s%s" % (rc, "  (ZAMAN AŞIMI)" if to else ""))
    if genel:
        yaz("regresyon GENEL satırı: " + genel.group(0).strip())
    gecti = (rc == 0) and bool(re.search(r"GENEL[^\n]*GE[ÇC]T[Iİ]", out)) and not to
    adim_bitir("2) Regresyon", GECTI if gecti else KALDI, t0, "" if gecti else "ayrıntı: log_2_regresyon.txt")
    if not gecti:
        yaz(son(out, 25))


# ------------------------------------------------------------------------------------------------ ADIM 3
def adim3(a, ctx):
    baslik("ADIM 3 - Workbench OSCAR Private pytest testleri (gerçek Qt, offscreen DEĞİL)")
    yaz("Not: bir pencere açılıp kapanabilir; bu normaldir. Pencereye dokunmayın.")
    t0 = time.time()
    dosyalar = ["test_engines_oscar_private.py", "test_oscar_private_setup_model.py",
                "test_oscar_private_results_data.py", "test_ui_oscar_private.py"]
    env = {"MTAGWB_OSCAR_PRIVATE_EXE": a.exe, "QT_API": "pyside6"}
    if a.qt_platform:
        env["QT_QPA_PLATFORM"] = a.qt_platform
    elif IS_WIN:
        env["QT_QPA_PLATFORM"] = "windows"
    else:
        env["QT_QPA_PLATFORM"] = "offscreen"      # Linux kuru deneme
    yaz("QT_QPA_PLATFORM = %s" % env["QT_QPA_PLATFORM"])
    hepsi = True
    notlar = []
    for f in dosyalar:
        yol = os.path.join(REPO, "tests", f)
        if not os.path.isfile(yol):
            yaz("%-40s YOK" % f)
            hepsi = False
            notlar.append(f + " yok")
            continue
        rc, out, to = calistir([sys.executable, "-m", "pytest", yol, "-q", "-rs", "-p", "no:cacheprovider"],
                               cwd=REPO, env=env, timeout=1500,
                               log=os.path.join(a.work, "log_3_%s.txt" % f.replace(".py", "")))
        d = pytest_ozet(out)
        durum = rc == 0 and not to
        if f.startswith("test_ui") and d["passed"] == 0:
            durum = False
            notlar.append("Qt testleri hiç koşmadı (PySide6/ekran sorunu?)")
        if not durum:
            hepsi = False
            notlar.append("%s rc=%s%s" % (f, rc, " ZAMAN AŞIMI" if to else ""))
        yaz("--> %-40s %s  geçti=%d kaldı=%d atlandı=%d hata=%d" % (
            f, GECTI if durum else KALDI, d["passed"], d["failed"], d["skipped"], d["error"] + d["errors"]))
        if not durum:
            yaz(son(out, 20))
    adim_bitir("3) Workbench pytest (gerçek Qt)", GECTI if hepsi else KALDI, t0, "; ".join(notlar))


# ------------------------------------------------------------------------------------------------ ADIM 4
def adim4(a, ctx):
    baslik("ADIM 4 - Paralel ölçekleme (thread iletişimi): par_poisson %d^3 kutu, 1/2/4/8 rank" % a.kutu)
    t0 = time.time()
    gpp = ctx.get("gpp")
    nproc = ctx.get("nproc")
    yaz("Çekirdek sayısı (NUMBER_OF_PROCESSORS): %s" % nproc)
    if not gpp:
        yaz("g++ bulunamadı: par_poisson derlenemiyor.")
        yaz("Çözüm: MSYS2 (https://www.msys2.org) kurup 'pacman -S mingw-w64-ucrt-x86_64-gcc', ya da WinLibs;")
        yaz("        g++'ın bin klasörünü PATH'e ekleyip bu betiği yeniden çalıştırın.")
        adim_bitir("4) Paralel ölçekleme", ATLANDI, t0, "g++ yok")
        return
    exe_out = os.path.join(a.work, "par_poisson" + (".exe" if IS_WIN else ""))
    srcs = [os.path.join(TESTS, "par_poisson_main.cpp")] + [os.path.join(SRC, f) for f in
            ("linearAlgebra/linsolve.cpp", "core/ThreadPool.cpp", "linearAlgebra/amg.cpp", "parallel/decomposition/partition.cpp", "parallel/decomposition/decomp.cpp", "parallel/communication/comm_thread.cpp", "mesh/mesh.cpp",
             "io/mesh/polymesh_io.cpp", "core/json.cpp")]
    ok, nw = derle(gpp, srcs, exe_out)
    if not ok:
        adim_bitir("4) Paralel ölçekleme", KALDI, t0, "par_poisson derlenemedi")
        return
    env = {"PATH": os.path.dirname(gpp) + os.pathsep + os.environ.get("PATH", "")}
    ranks = [int(x) for x in a.ranks.split(",")]
    hepsi = True
    notlar = []
    tablo = {}
    for yontem in ("PCG", "GAMG"):
        js = os.path.join(a.work, "par_poisson_%s.jsonl" % yontem)
        if os.path.exists(js):
            os.remove(js)
        rc, out, to = calistir([exe_out, "--box", str(a.kutu), "--ranks", a.ranks, "--methods", yontem,
                                "--repeat", "3", "--json", js], env=env, timeout=1800,
                               log=os.path.join(a.work, "log_4_%s.txt" % yontem))
        yaz("par_poisson %s çıkış kodu: %s%s" % (yontem, rc, " (ZAMAN AŞIMI)" if to else ""))
        if rc != 0 or to:
            hepsi = False
            notlar.append("%s rc=%s" % (yontem, rc))
        satir = {}
        if os.path.isfile(js):
            for ln in open(js, encoding="utf-8", errors="replace"):
                ln = ln.strip()
                if ln.startswith("{"):
                    try:
                        j = json.loads(ln)
                        satir[int(j["ranks"])] = j
                    except Exception:
                        pass
        tablo[yontem] = satir
        for r in ranks:
            if r not in satir:
                hepsi = False
                notlar.append("%s %d rank sonucu yok" % (yontem, r))
    yaz("")
    yaz("Ölçekleme tablosu (%d^3 = %d hücre; süre = 3 tekrarın medyanı, s; hızlanma = t(1 rank)/t(n rank))" %
        (a.kutu, a.kutu ** 3))
    yaz("Çekirdek sayısı: %s   (rank sayısı çekirdekten fazlaysa ölçüm aşırı abone olur, hızlanma düşer)" % nproc)
    yaz("%-7s %5s %7s %10s %10s %9s %9s %12s" % ("yöntem", "rank", "iter", "süre_s", "kurulum_s", "hızlanma", "verim_%", "1rank_fark"))
    for yontem in ("PCG", "GAMG"):
        s = tablo.get(yontem, {})
        t1 = s.get(1, {}).get("time_med")
        for r in ranks:
            j = s.get(r)
            if not j:
                yaz("%-7s %5d %7s" % (yontem, r, "(yok)"))
                continue
            sp = (t1 / j["time_med"]) if t1 and j["time_med"] > 0 else float("nan")
            yaz("%-7s %5d %7d %10.3f %10.3f %9.2f %9.1f %12.2e" % (
                yontem, r, j["iter"], j["time_med"], j["setup"], sp, 100.0 * sp / r, j.get("diff1", -1)))
    try:
        if int(nproc) < max(ranks):
            yaz("UYARI: %s çekirdek < %d rank: büyük rank sayılarındaki hızlanma donanımla sınırlıdır." % (nproc, max(ranks)))
    except Exception:
        pass
    adim_bitir("4) Paralel ölçekleme", GECTI if hepsi else KALDI, t0, "; ".join(notlar) + (" (derleme uyarısı=%d)" % nw if nw else ""))


# ------------------------------------------------------------------------------------------------ ADIM 5
def adim5(a, ctx):
    baslik("ADIM 5 - Gerçek Windows TCP (localhost, 2 ve 4 rank)")
    yaz("DİKKAT: Windows Güvenlik Duvarı 'Bu uygulamanın bazı özelliklerini engelledi' uyarısı çıkabilir")
    yaz("         (oscar_private.exe veya par_tcp_test.exe için). Soket yalnız 127.0.0.1'de dinler; uyarıda")
    yaz("         'Özel ağlar'ı işaretleyip 'Erişime izin ver' demeniz yeterlidir. Uyarı penceresi arkada")
    yaz("         kalırsa test bekler (zaman aşımı olur): görev çubuğuna bakın.")
    t0 = time.time()
    yardim = ctx.get("help", "")
    mevcut = sorted(set(re.findall(r"--[a-z][a-z0-9-]*", yardim)))
    yaz("exe --help'ten tespit edilen seçenekler: " + (" ".join(mevcut) if mevcut else "(yok)"))
    if "--tcp" not in mevcut:
        yaz("exe --tcp seçeneğini desteklemiyor.")
        adim_bitir("5) Windows TCP (exe)", ATLANDI, t0, "İP-8c2 bekleniyor")
    else:
        hepsi = True
        notlar = []
        vaka = os.path.join(OP, "tests", "cases", "cavity.json")
        for n in (2, 4):
            d = os.path.join(a.work, "tcp_exe_%d" % n)
            os.makedirs(d, exist_ok=True)
            shutil.copy(vaka, os.path.join(d, "cavity.json"))
            rc, out, to = calistir([a.exe, "cavity.json", "--tcp", "--ranks", str(n)], cwd=d, timeout=900,
                                   log=os.path.join(a.work, "log_5_exe_%d.txt" % n))
            ok = rc == 0 and not to
            yaz("--> exe --tcp --ranks %d: %s (rc=%s)  [ölçüt yalnız çıkış kodu]" % (n, GECTI if ok else KALDI, rc))
            if not ok:
                hepsi = False
                notlar.append("%d rank rc=%s" % (n, rc))
        adim_bitir("5) Windows TCP (exe)", GECTI if hepsi else KALDI, t0, "; ".join(notlar))
    # 5b: test sürücüsü ile gerçek Winsock TCP (bilgi amaçlı)
    t1 = time.time()
    gpp = ctx.get("gpp")
    yaz("")
    yaz("--- 5b (bilgi) par_tcp_test ile Winsock TCP: allreduce/collective/halo-box senaryoları, 2 ve 4 rank ---")
    if not gpp:
        yaz("g++ yok: 5b atlandı.")
        adim_bitir("5b) TCP test sürücüsü (bilgi)", ATLANDI, t1, "g++ yok")
        return
    exe_out = os.path.join(a.work, "par_tcp_test" + (".exe" if IS_WIN else ""))
    srcs = [os.path.join(TESTS, "par_tcp_main.cpp")] + [os.path.join(SRC, f) for f in
            ("parallel/communication/comm_tcp.cpp", "parallel/communication/launcher.cpp", "parallel/communication/comm_thread.cpp", "parallel/decomposition/partition.cpp", "parallel/decomposition/decomp.cpp", "mesh/mesh.cpp",
             "io/mesh/polymesh_io.cpp", "core/json.cpp")]
    ok, nw = derle(gpp, srcs, exe_out, ekstra_lib=(["-lws2_32"] if IS_WIN else []))
    if not ok:
        adim_bitir("5b) TCP test sürücüsü (bilgi)", KALDI, t1, "derlenemedi (ayrıntı yukarıda)")
        return
    env = {"PATH": os.path.dirname(gpp) + os.pathsep + os.environ.get("PATH", "")}
    hepsi = True
    notlar = []
    for n in (2, 4):
        for sc in ("allreduce", "collective", "halo-box"):
            d = os.path.join(a.work, "tcp_%d_%s" % (n, sc))
            os.makedirs(d, exist_ok=True)
            ts = time.time()
            rc, out, to = calistir([exe_out, "--tcp", "--ranks", str(n), "--scenario", sc, "--out", d], env=env,
                                   timeout=300, log=os.path.join(a.work, "log_5b_%d_%s.txt" % (n, sc)), sessiz=True)
            ok2 = rc == 0 and not to
            yaz("  %d rank %-11s : %s  rc=%s  %.1f s%s" % (n, sc, GECTI if ok2 else KALDI, rc, time.time() - ts,
                                                         "  ZAMAN AŞIMI (güvenlik duvarı penceresi?)" if to else ""))
            if not ok2:
                hepsi = False
                notlar.append("%d/%s rc=%s" % (n, sc, rc))
                yaz(son(out, 8))
    adim_bitir("5b) TCP test sürücüsü (bilgi)", GECTI if hepsi else KALDI, t1, "; ".join(notlar))


# ------------------------------------------------------------------------------------------------ ANA
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--exe", default=os.path.join(OP, "bin", "oscar_private.exe"))
    ap.add_argument("--work", default=os.path.join(os.path.expanduser("~"), "op_windows_dogrula"))
    ap.add_argument("--rapor", default=os.path.join(TESTS, "windows_dogrula_sonuc.txt"))
    ap.add_argument("--hizli", action="store_true", help="regresyonda turb_channel_20'yi atla")
    ap.add_argument("--kutu", type=int, default=100, help="adım 4 kutu ağı kenar hücre sayısı")
    ap.add_argument("--ranks", default="1,2,4,8")
    ap.add_argument("--qt-platform", default="", help="varsayılan Windows'ta 'windows' (offscreen değil)")
    ap.add_argument("--adimlar", default="1,2,3,4,5")
    a = ap.parse_args()
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    a.exe = os.path.abspath(a.exe)
    a.work = os.path.abspath(a.work)
    if (a.work + os.sep).startswith(OP + os.sep):
        sys.exit("HATA: çalışma dizini OP/ içinde olamaz")
    os.makedirs(a.work, exist_ok=True)
    T0 = time.time()
    yaz("OSCAR Private - Windows doğrulama   %s" % time.strftime("%Y-%m-%d %H:%M:%S"))
    yaz("OP dizini      : %s" % OP)
    yaz("Çalışma dizini : %s   (kayıtlar ve ara dosyalar burada; OP içine yazılmaz)" % a.work)
    yaz("Rapor          : %s" % a.rapor)
    ctx = {}
    secili = set(a.adimlar.split(","))
    if "1" not in secili:                                 # adım 1 seçilmediyse bağlamı sessizce hazırla
        ctx["gpp"] = gpp_bul()
        ctx["nproc"] = os.environ.get("NUMBER_OF_PROCESSORS") or str(os.cpu_count())
        ctx["help"] = calistir([a.exe, "--help"], timeout=30, sessiz=True)[1] if os.path.isfile(a.exe) else ""
    try:
        for no, fn in (("1", adim1), ("2", adim2), ("3", adim3), ("4", adim4), ("5", adim5)):
            if no in secili:
                try:
                    fn(a, ctx)
                except Exception as ex:                      # bir adımın çökmesi diğerlerini durdurmasın
                    import traceback
                    yaz(traceback.format_exc())
                    ozet.append((no + ") (beklenmeyen hata)", KALDI, 0.0, str(ex)))
    finally:
        baslik("ÖZET (toplam %.0f s)" % (time.time() - T0))
        yaz("%-40s %-9s %8s  %s" % ("Adım", "Durum", "Süre(s)", "Not"))
        for ad, d, s, n in ozet:
            yaz("%-40s %-9s %8.0f  %s" % (ad, d, s, n))
        if ctx.get("sha"):
            yaz("")
            yaz("exe SHA-256: %s" % ctx["sha"])
        kaldi = [o for o in ozet if o[1] == KALDI and not o[0].startswith("5b")]
        genel = GECTI if not kaldi else KALDI
        yaz("")
        yaz("GENEL: %s   (5b ve ATLANDI adımları genel sonucu etkilemez)" % genel)
        try:
            with open(a.rapor, "w", encoding="utf-8-sig") as f:
                f.write("\n".join(satirlar) + "\n")
            print("Rapor yazıldı: %s" % a.rapor)
        except Exception as ex:
            print("RAPOR YAZILAMADI (%s): %s" % (a.rapor, ex))
    sys.exit(0 if genel == GECTI else 1)


if __name__ == "__main__":
    main()

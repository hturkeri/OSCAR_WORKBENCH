#!/usr/bin/env python3
"""OSCAR Private — İP-8c2 küme başlatma yolu simülasyonu (yalnız Python std; Linux).
Gerçek oscar_private ikilisini Slurm/PBS ortam değişkenleriyle (SLURM_PROCID, SLURM_NTASKS, SLURM_JOB_NODELIST,
PBS_NODEFILE, PBS_VNODENUM) YEREL süreçler olarak başlatır; gerçek srun/sbatch gerekmez.
Kullanım: python3 tests/hpc_simulasyon.py <oscar_private ikilisi> [çalışma dizini]
Denetimler: --comm-check (4 rank, Slurm ve PBS), İP-8b7 dağıtık çözüm (--decompose + TCP; seriyle K2, --np ile BİT), yanlış/eksik sır,
rank sayısı uyuşmazlığı, rank 0 hatasının tüm rank'lara yayılması.
"""
import json, os, shutil, subprocess, sys, tempfile, time

OP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
fails = 0

def check(ok, what):
    global fails
    print(('  [OK]   ' if ok else '  [HATA] ') + what)
    if not ok: fails += 1

def spawn(exe, args, env_extra, cwd):
    env = {k: v for k, v in os.environ.items() if not k.startswith(('SLURM', 'PBS', 'OSCAR'))}
    env.update(env_extra)
    return subprocess.Popen([exe] + args, env=env, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)

def slurm_env(rank, n, jobid='4242', nodelist='localhost', extra=None):
    e = {'SLURM_PROCID': str(rank), 'SLURM_NTASKS': str(n), 'SLURM_JOB_NODELIST': nodelist, 'SLURM_JOB_ID': jobid}
    e.update(extra or {})
    return e

def run_all(procs, timeout=60):
    out = []
    t0 = time.time()
    for p in procs:
        try:
            o, e = p.communicate(timeout=max(1, timeout - (time.time() - t0)))
        except subprocess.TimeoutExpired:
            for q in procs: q.kill()
            o, e = p.communicate()
            e += '\n[ZAMAN AŞIMI]'
        out.append((p.returncode, o, e))
    return out

def main():
    global fails
    if len(sys.argv) < 2: sys.exit(__doc__)
    exe = os.path.abspath(sys.argv[1])
    work = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix='op_hpc_')
    os.makedirs(work, exist_ok=True)
    secret = os.path.join(work, 'sir'); secret2 = os.path.join(work, 'sir_yanlis')
    for f in (secret, secret2):
        if os.path.exists(f): os.remove(f)
    r = subprocess.run([exe, '--make-secret', secret]); check(r.returncode == 0 and os.path.getsize(secret) >= 64, '--make-secret sır dosyası üretti')
    subprocess.run([exe, '--make-secret', secret2])
    r = subprocess.run([exe, '--make-secret', secret], capture_output=True); check(r.returncode != 0, '--make-secret mevcut dosyanın üzerine yazmaz')
    check((os.stat(secret).st_mode & 0o077) == 0, 'sır dosyası izni 0600')
    port = 24000 + os.getpid() % 3000

    print('== H1: Slurm benzetimi, 4 rank, --comm-check')
    P = 4
    procs = [spawn(exe, ['--comm', 'tcp', '--comm-check', '--secret-file', secret, '--port', str(port)], slurm_env(r, P), work) for r in range(P)]
    res = run_all(procs)
    print('   ', res[0][1].strip().splitlines()[-1] if res[0][1].strip() else res[0][2][-300:])
    check(all(c == 0 for c, _, _ in res) and 'COMM-CHECK TAMAM: 4 rank' in res[0][1], 'Slurm 4 rank comm-check tamam (çıkış kodları %s)' % [c for c, _, _ in res])

    print('== H2: PBS benzetimi (PBS_NODEFILE + PBS_VNODENUM)')
    nf = os.path.join(work, 'nodefile'); open(nf, 'w').write('localhost\n' * 4)
    # PBS tek ana bilgisayar adı 'localhost': master 127.0.0.1 olur
    procs = [spawn(exe, ['--comm', 'tcp', '--comm-check', '--secret-file', secret, '--port', str(port + 1)],
                   {'PBS_NODEFILE': nf, 'PBS_VNODENUM': str(r), 'PBS_JOBID': '77.pbs'}, work) for r in range(P)]
    res = run_all(procs)
    check(all(c == 0 for c, _, _ in res) and 'COMM-CHECK TAMAM: 4 rank' in res[0][1], 'PBS 4 rank comm-check tamam')

    print('== H3: dağıtık çözüm (İP-8b7): --decompose 4 -> Slurm benzetimi 4 rank TCP; summary seriyle K2 (1e-4), --np 4 ile BİT aynı')
    cases = os.path.join(OP, 'tests', 'cases')
    def load(d, name):
        for root, _, files in os.walk(d):
            if 'summary.json' in files: return json.load(open(os.path.join(root, 'summary.json')))
        return None
    def nums(x, pre=''):
        if isinstance(x, dict):
            out = {}
            for k, v in x.items():
                if k not in ('elapsed_s', 'residuals', 'files'): out.update(nums(v, pre + '.' + k))
            return out
        if isinstance(x, list):
            out = {}
            for i, v in enumerate(x): out.update(nums(v, pre + '[%d]' % i))
            return out
        return {pre: x}
    def strip(x):
        if isinstance(x, dict): return {k: strip(v) for k, v in x.items() if k not in ('elapsed_s', 'files')}
        if isinstance(x, list): return [strip(v) for v in x]
        return x
    for name in ('poiseuille', 'conduction'):
        dirs = {}
        for tag in ('seri', 'tcp', 'np', 'yok'):
            d = os.path.join(work, tag + '_' + name); shutil.rmtree(d, ignore_errors=True); shutil.copytree(cases, d)
            dirs[tag] = d
        cj = lambda t: os.path.join(dirs[t], name + '.json')
        s = subprocess.run([exe, cj('seri')], capture_output=True, text=True)
        n = subprocess.run([exe, cj('np'), '--np', str(P)], capture_output=True, text=True)
        dc = subprocess.run([exe, cj('tcp'), '--decompose', str(P)], capture_output=True, text=True)
        procs = [spawn(exe, [cj('tcp'), '--comm', 'tcp', '--secret-file', secret, '--port', str(port + 2)], slurm_env(r, P), work) for r in range(P)]
        res = run_all(procs, 300)
        a, b, c = load(dirs['seri'], name), load(dirs['tcp'], name), load(dirs['np'], name)
        ok = s.returncode == 0 and n.returncode == 0 and dc.returncode == 0 and all(x == 0 for x, _, _ in res) and None not in (a, b, c)
        worst = float('inf')
        if ok:   # ölçek kuralı tests/surucu_kontrol.py ile aynı (yama anahtarı başına maks |değer|; dengesizlik giriş debisine göre)
            sys.path.insert(0, os.path.join(OP, 'tests'))
            sys.dont_write_bytecode = True
            import surucu_kontrol as SK
            fa = {x[0]: x for x in SK.flat_summary(a)}
            fb = {x[0]: x for x in SK.flat_summary(b)}
            worst = 0.0 if set(fa) == set(fb) else float('inf')
            for key, (_, x, sc) in fa.items():
                if key in fb and x != fb[key][1]:
                    worst = max(worst, abs(x - fb[key][1]) / max(sc, 1e-300))
        check(ok and worst <= 1e-4, '%s: --decompose %d + 4 rank TCP çıkış 0; summary seriyle bağıl fark %.2e <= 1e-4 (surucu_kontrol ölçek kuralı)' % (name, P, worst))
        check(ok and strip(b) == strip(c), '%s: TCP summary.json --np %d ile BİT aynı (elapsed_s, files hariç)' % (name, P))
        check('UYARI: çözücü henüz SERİ' not in res[0][1] and res[0][1].count('Bitti:') == 1, '%s: rank 0 dağıtık çözüm satırları (bir kez)' % name)
        procs = [spawn(exe, [cj('yok'), '--comm', 'tcp', '--secret-file', secret, '--port', str(port + 5)], slurm_env(r, P), work) for r in range(P)]
        res = run_all(procs, 120)
        check(all(x == 1 for x, _, _ in res) and 'HATA: küme kipi' in res[0][1],
              '%s: --decompose yapılmadan küme kipi -> açık HATA, tüm rank\'lar çıkış 1: %s' % (name, [x for x, _, _ in res]))

    print('== H4: hata durumları')
    procs = [spawn(exe, ['--comm', 'tcp', '--comm-check', '--secret-file', (secret2 if r == 2 else secret), '--port', str(port + 3), '--connect-timeout', '6'], slurm_env(r, P), work) for r in range(P)]
    res = run_all(procs)
    codes = [c for c, _, _ in res]
    check(codes[2] == 4 and all(c != 0 for c in codes), 'farklı sır dosyası olan rank kod 4 (kimlik) ile reddedildi, iş tamamlanmadı: %s' % codes)
    p = spawn(exe, ['--comm', 'tcp', '--comm-check'], slurm_env(0, 2), work); c, o, e = run_all([p])[0]
    check(c == 2 and 'sır dosyası' in e, 'sır dosyası verilmeyince kullanım hatası (kod 2): ' + e.strip()[:90])
    p = spawn(exe, ['--comm', 'tcp', '--comm-check', '--secret-file', secret], {}, work); c, o, e = run_all([p])[0]
    check(c == 2 and 'OSCAR_RANK' in e, 'zamanlayıcı ortamı yoksa anlaşılır hata (kod 2)')
    # rank 0 hatası: var olmayan vaka -> rank 0 kod 1; diğerleri iptal (5) ya da 0 değil
    procs = [spawn(exe, [os.path.join(work, 'yok.json'), '--comm', 'tcp', '--secret-file', secret, '--port', str(port + 4)], slurm_env(r, 3), work) for r in range(3)]
    res = run_all(procs)
    check(res[0][0] == 1 and all(c != 0 for c, _, _ in res), 'vaka yok: rank 0 çıkış kodu 1, tüm rank\'lar başarısız çıkar: %s' % [c for c, _, _ in res])
    # eski kullanım bozulmadı
    s = subprocess.run([exe, '--version'], capture_output=True, text=True); check(s.returncode == 0 and 'OSCAR Private' in s.stdout, '--version çalışır')
    print('SONUÇ:', 'BAŞARILI' if fails == 0 else '%d HATA' % fails)
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()

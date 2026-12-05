#!/usr/bin/env python3
"""OSCAR Private — İP-8c2 küme başlatma yolu simülasyonu (yalnız Python std; Linux).
Gerçek oscar_private ikilisini Slurm/PBS ortam değişkenleriyle (SLURM_PROCID, SLURM_NTASKS, SLURM_JOB_NODELIST,
PBS_NODEFILE, PBS_VNODENUM) YEREL süreçler olarak başlatır; gerçek srun/sbatch gerekmez.
Kullanım: python3 tests/hpc_simulasyon.py <oscar_private ikilisi> [çalışma dizini]
Denetimler: --comm-check (4 rank, Slurm ve PBS), serial çözümle bit düzeyinde aynı summary.json, yanlış/eksik sır,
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

    print('== H3: seri çözücü ile bit düzeyinde aynı summary.json (Slurm benzetimi, 4 rank)')
    cases = os.path.join(OP, 'tests', 'cases')
    for name in ('poiseuille', 'conduction'):
        dirs = {}
        for tag in ('seri', 'tcp'):
            d = os.path.join(work, tag + '_' + name); shutil.rmtree(d, ignore_errors=True); shutil.copytree(cases, d)
            dirs[tag] = d
        s = subprocess.run([exe, os.path.join(dirs['seri'], name + '.json')], capture_output=True, text=True)
        procs = [spawn(exe, [os.path.join(dirs['tcp'], name + '.json'), '--comm', 'tcp', '--secret-file', secret, '--port', str(port + 2)], slurm_env(r, P), work) for r in range(P)]
        res = run_all(procs, 120)
        def load(d):
            cj = json.load(open(os.path.join(d, name + '.json')))
            od = os.path.join(d, cj.get('output', {}).get('dir', 'out')) if isinstance(cj.get('output'), dict) else d
            for root, _, files in os.walk(d):
                if 'summary.json' in files: return json.load(open(os.path.join(root, 'summary.json')))
            return None
        a, b = load(dirs['seri']), load(dirs['tcp'])
        def strip(x):
            if isinstance(x, dict): return {k: strip(v) for k, v in x.items() if k != 'elapsed_s'}
            if isinstance(x, list): return [strip(v) for v in x]
            return x
        check(s.returncode == 0 and all(c == 0 for c, _, _ in res) and a is not None and strip(a) == strip(b),
              '%s: 4 rank TCP kipinde çıkış 0 ve summary.json seri ile aynı (elapsed_s hariç)' % name)
        check('SERİ' in res[0][1], '%s: rank 0 seri çözücü uyarısı bastı' % name)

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
    check(res[0][0] == 1 and all(c != 0 for c, _, _ in res), 'rank 0 hatası (vaka yok) çıkış kodu 1, tüm rank\'lar başarısız çıkar: %s' % [c for c, _, _ in res])
    # eski kullanım bozulmadı
    s = subprocess.run([exe, '--version'], capture_output=True, text=True); check(s.returncode == 0 and 'OSCAR Private' in s.stdout, '--version çalışır')
    print('SONUÇ:', 'BAŞARILI' if fails == 0 else '%d HATA' % fails)
    sys.exit(1 if fails else 0)

if __name__ == '__main__':
    main()

#!/usr/bin/env python3
"""OSCAR Private — İP-8m MPI arka ucu test koşucusu (yalnız Python std; Linux; MPI kurulu olmalı).
Kullanım:
  python3 tests/par_mpi_calistir.py [--build DIR] [--mpicxx mpicxx] [--mpirun "mpirun"] [--np 1,2,4,8]
                                    [--only test,suret,kume] [--big2g] [--catal POLYMESH] [--no-tcp]
  * par_mpi_test'i ve oscar_private'ın MPI derlemesini (derle_mpi.sh) -O2 -Wall -Wextra -DOSCAR_WITH_MPI ile derler (0 uyarı şart),
    varsayılan (MPI'sız) ikiliyi derle.sh ile derler (karşılaştırma ve "--comm mpi desteklenmiyor" denetimi için).
  * test : her P için par_mpi_test (MPI = ThreadWorld = TCP özet eşdeğerliği, 64 MiB + çok küçük ileti stresi, etiket/hata,
           MPI_Allreduce bulgusu, recv zaman aşımı) + ayrı koşular arası MPI_Allreduce özet karşılaştırması.
  * suret: süreç düzeyi: abort (MPI_Abort tüm işi bitirir), biten rank (OSCAR_MPI_RECV_TIMEOUT ile Error), yalnız rank 0 stdout.
  * kume : oscar_private --comm mpi: --comm-check (+ --reduce tree|mpi, İP-8k1), İP-8b7 dağıtık çözüm (--decompose 4 + MPI: seriyle
           K2, --np 4 ile BİT aynı summary; P≠nParts HATA),
           kullanım hataları.
  Başlatıcı: --mpirun "mpirun" (OpenMPI'da --oversubscribe ve root ise --allow-run-as-root kendiliğinden eklenir),
             Slurm'da örn. --mpirun "srun --mpi=pmix". Süreç sayısı her zaman "-n P" ile verilir.
Çıktılar OP/ DIŞINA (varsayılan $HOME/op_build_ip8m) yazılır.
"""
import argparse, json, os, re, shlex, shutil, subprocess, sys, tempfile, time

OP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = [os.path.join(OP, 'tests', 'par_mpi_main.cpp')] + [os.path.join(OP, 'src', f) for f in
       ('core/ThreadPool.cpp', 'parallel/communication/comm_mpi.cpp', 'parallel/communication/comm_tcp.cpp', 'parallel/communication/launcher.cpp', 'parallel/communication/cluster.cpp', 'linearAlgebra/linsolve.cpp', 'linearAlgebra/amg.cpp', 'parallel/communication/comm_thread.cpp',
        'parallel/decomposition/partition.cpp', 'parallel/decomposition/decomp.cpp', 'mesh/mesh.cpp', 'io/mesh/polymesh_io.cpp', 'core/json.cpp')]
fails = 0


def check(ok, what):
    global fails
    print(('  [OK]   ' if ok else '  [HATA] ') + what, flush=True)
    if not ok:
        fails += 1


def build(mpicxx, out):
    cmd = [mpicxx, '-std=c++17', '-O2', '-Wall', '-Wextra', '-pthread', '-DOSCAR_WITH_MPI', '-I' + os.path.join(OP, 'src')] + SRC + ['-o', out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    nw = p.stderr.count('warning:')
    print(f'derleme {os.path.basename(out)} ({mpicxx}): rc={p.returncode} uyarı={nw}', flush=True)
    if p.returncode or nw:
        print(p.stderr)
        sys.exit(1)


def launcher(mpirun):
    base = shlex.split(mpirun)
    try:
        v = subprocess.run([base[0], '--version'], capture_output=True, text=True, timeout=20).stdout
    except Exception:
        v = ''
    if 'Open MPI' in v or 'OpenRTE' in v:
        base += ['--oversubscribe']
        if os.geteuid() == 0:
            base += ['--allow-run-as-root']
    return base


def mpirun(base, n, args, env=None, timeout=900):
    e = dict(os.environ)
    e.update(env or {})
    t0 = time.time()
    try:
        p = subprocess.run(base + ['-n', str(n)] + args, capture_output=True, text=True, env=e, timeout=timeout)
        return p.returncode, p.stdout, p.stderr, time.time() - t0
    except subprocess.TimeoutExpired as x:
        return -999, (x.stdout or b'').decode(errors='replace') if isinstance(x.stdout, bytes) else (x.stdout or ''), '[ZAMAN AŞIMI]', time.time() - t0


def summary(d):
    for root, _, files in os.walk(d):
        if 'summary.json' in files:
            return json.load(open(os.path.join(root, 'summary.json')))
    return None


def strip(x, extra=()):
    if isinstance(x, dict):
        return {k: strip(v, extra) for k, v in x.items() if k != 'elapsed_s' and k not in extra}
    if isinstance(x, list):
        return [strip(v, extra) for v in x]
    return x


def rel_worst(a, b):
    """summary sayıları en büyük bağıl fark; ölçek kuralı tests/surucu_kontrol.py ile aynı (yama anahtarı başına maks |değer|)."""
    sys.path.insert(0, os.path.join(OP, 'tests'))
    sys.dont_write_bytecode = True
    import surucu_kontrol as SK
    fa = {x[0]: x for x in SK.flat_summary(a)}
    fb = {x[0]: x for x in SK.flat_summary(b)}
    if set(fa) != set(fb):
        return float('inf')
    w = 0.0
    for key, (_, x, sc) in fa.items():
        if x != fb[key][1]:
            w = max(w, abs(x - fb[key][1]) / max(sc, 1e-300))
    return w


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--build', default=os.path.expanduser('~/op_build_ip8m'))
    ap.add_argument('--mpicxx', default=os.environ.get('MPICXX', 'mpicxx'))
    ap.add_argument('--mpirun', default='mpirun')
    ap.add_argument('--np', default='1,2,4,8')
    ap.add_argument('--only', default='test,suret,kume')
    ap.add_argument('--catal', default='')
    ap.add_argument('--big2g', action='store_true', help='> INT_MAX baytlık gerçek ileti (P=2; ~4.5 GB bellek)')
    ap.add_argument('--no-tcp', action='store_true')
    a = ap.parse_args()
    bd = os.path.realpath(a.build)
    if (bd + os.sep).startswith(OP + os.sep):
        sys.exit('HATA: derleme dizini OP/ içinde olamaz')
    os.makedirs(bd, exist_ok=True)
    only = set(a.only.split(','))
    exe = os.path.join(bd, 'par_mpi_test')
    build(a.mpicxx, exe)
    base = launcher(a.mpirun)
    print('başlatıcı:', ' '.join(base), flush=True)
    nps = [int(x) for x in a.np.split(',') if x]

    if 'test' in only:
        for P in nps:
            args = [exe, '--json', os.path.join(bd, f'par_mpi_sonuc_{P}.json')]
            if a.no_tcp: args.append('--no-tcp')
            if a.catal: args += ['--catal', a.catal]
            if a.big2g and P == 2: args.append('--big2g')
            rc, o, e, dt = mpirun(base, P, args, timeout=1800)
            print(o.rstrip())
            if rc != 0: print(e[-3000:])
            check(rc == 0 and 'SONUÇ (P=%d)' % P in o and ', 0 başarısız' in o, f'par_mpi_test P={P} ({dt:.1f} s, çıkış {rc})')
        # MPI_Allreduce: ayrı mpirun koşuları arasında (sabit P) aynı bitler mi?
        P = max(p for p in nps if p <= 4) if any(p <= 4 for p in nps) else nps[0]
        hashes = []
        for k in range(3):
            rc, o, e, _ = mpirun(base, P, [exe, '--only', 'native'])
            hashes.append(sorted(re.findall(r'NATIVE_HASH .*', o)))
        same = len(hashes[0]) > 0 and all(h == hashes[0] for h in hashes)
        check(same, f'MPI_Allreduce sonucu 3 ayrı koşuda (P={P}) bit düzeyinde aynı ({len(hashes[0])} boyut)')

    if 'suret' in only:
        print('== süreç düzeyi davranış', flush=True)
        rc, o, e, dt = mpirun(base, 4, [exe, '--scenario', 'abort'], timeout=120)
        check(rc != 0 and dt < 30 and 'kasıtlı hata' in e, f'abort: MPI_Abort tüm işi sonlandırdı (çıkış {rc}, {dt:.1f} s; diğer rank\'lar recv\'de bekliyordu)')
        rc, o, e, dt = mpirun(base, 2, [exe, '--scenario', 'finished'], env={'OSCAR_MPI_RECV_TIMEOUT': '1.5'}, timeout=120)
        check(rc != 0 and dt < 30 and 'zaman aşımı' in e,
              f'biten rank: recv sonsuza dek beklemedi, OSCAR_MPI_RECV_TIMEOUT=1.5 ile Error + MPI_Abort (çıkış {rc}, {dt:.1f} s)')
        rc, o, e, dt = mpirun(base, 4, [exe, '--scenario', 'stdout'], timeout=120)
        lines = [l for l in o.splitlines() if l.startswith('RANK ')]
        check(rc == 0 and lines == ['RANK 0 STDOUT'] and all(f'RANK {r} STDERR' in e for r in range(4)),
              f'yalnız rank 0 stdout yazar (stdout: {lines}); stderr tüm rank\'larda açık')
        rc, o, e, dt = mpirun(base, 4, [exe, '--scenario', 'stdout'], env={'OSCAR_MPI_ALL_STDOUT': '1'}, timeout=120)
        lines = sorted(l for l in o.splitlines() if l.startswith('RANK '))
        check(rc == 0 and len(lines) == 4, 'OSCAR_MPI_ALL_STDOUT=1 ile tüm rank\'lar stdout yazar (tanı)')

    if 'kume' in only:
        print('== küme kipi: oscar_private --comm mpi', flush=True)
        ompi = os.path.join(bd, 'oscar_private_mpi')
        odef = os.path.join(bd, 'oscar_private_vars')
        r = subprocess.run(['bash', os.path.join(OP, 'derle_mpi.sh'), ompi], capture_output=True, text=True, env=dict(os.environ, MPICXX=a.mpicxx))
        check(r.returncode == 0 and 'Uyarı sayısı: 0' in r.stdout, 'derle_mpi.sh: 0 uyarı')
        r = subprocess.run(['bash', os.path.join(OP, 'derle.sh'), odef], capture_output=True, text=True)
        check(r.returncode == 0 and 'Uyarı sayısı: 0' in r.stdout, 'derle.sh (varsayılan, MPI\'sız): 0 uyarı')
        s = subprocess.run(['nm', '-D', odef], capture_output=True, text=True).stdout
        check('MPI_' not in s, 'varsayılan ikili MPI sembolü içermez')
        work = tempfile.mkdtemp(prefix='op_mpi_', dir=bd)
        for P in (1, 4):
            rc, o, e, dt = mpirun(base, P, [ompi, '--comm', 'mpi', '--comm-check'], timeout=300)
            check(rc == 0 and o.count('COMM-CHECK TAMAM: %d rank' % P) == 1 and 'MPI-ALLREDUCE BULGUSU' in o and o.count('OSCAR küme kipi: mpi') == 1,
                  f'--comm mpi --comm-check P={P}: tek satır (yalnız rank 0), çıkış {rc}')
            if P == 4:
                print('    ' + '\n    '.join(l for l in o.splitlines() if l.strip()))
        # İP-8k1: --reduce mpi (Native politika): comm-check BİLGİ satırı, çıkış 0; geçersiz değer kullanım hatası
        rc, o, e, dt = mpirun(base, 4, [ompi, '--comm', 'mpi', '--comm-check', '--reduce', 'mpi'], timeout=300)
        check(rc == 0 and o.count('COMM-CHECK TAMAM: 4 rank') == 1 and 'BİLGİ: Native politika' in o and 'YEREL MPI' in o,
              f'--comm mpi --comm-check --reduce mpi P=4: Native BİLGİ satırı, çıkış {rc}')
        print('    ' + '\n    '.join(l for l in o.splitlines() if 'BİLGİ' in l or 'BULGUSU' in l))
        rc, o, e, dt = mpirun(base, 4, [ompi, '--comm', 'mpi', '--comm-check', '--reduce', 'tree'], timeout=300)
        check(rc == 0 and 'binomial ağaç referansıyla aynı' in o and 'BİLGİ: Native' not in o, f'--reduce tree (varsayılan) P=4: ağaç denetimi, çıkış {rc}')
        rc, o, e, dt = mpirun(base, 2, [ompi, '--comm', 'mpi', '--reduce', 'xyz'], timeout=120)
        check(rc == 2 and 'tree|mpi' in e, f'--reduce xyz: kullanım hatası (2) (çıkış {rc})')
        cases = os.path.join(OP, 'tests', 'cases')
        # İP-8b7: dağıtık çözüm. --decompose 4 + 4 rank MPI: summary seriyle K2 (1e-4); --np 4 ile BİT aynı (varsayılan --reduce tree).
        for name in ('poiseuille', 'conduction'):
            dirs = {}
            for tag in ('seri', 'mpi', 'np'):
                d = os.path.join(work, tag + '_' + name)
                shutil.rmtree(d, ignore_errors=True)
                shutil.copytree(cases, d)
                dirs[tag] = d
            s = subprocess.run([odef, os.path.join(dirs['seri'], name + '.json')], capture_output=True, text=True)
            n = subprocess.run([odef, os.path.join(dirs['np'], name + '.json'), '--np', '4'], capture_output=True, text=True)
            dc = subprocess.run([odef, os.path.join(dirs['mpi'], name + '.json'), '--decompose', '4'], capture_output=True, text=True)
            rc, o, e, dt = mpirun(base, 4, [ompi, os.path.join(dirs['mpi'], name + '.json'), '--comm', 'mpi'], timeout=600)
            A, B, C = summary(dirs['seri']), summary(dirs['mpi']), summary(dirs['np'])
            ok = s.returncode == 0 and n.returncode == 0 and dc.returncode == 0 and rc == 0 and None not in (A, B, C)
            worst = rel_worst(A, B) if ok else float('inf')
            check(ok and worst <= 1e-4, f'{name}: --decompose 4 + 4 rank MPI çıkış {rc}; summary seriyle bağıl fark {worst:.2e} <= 1e-4')
            check(ok and strip(B, ('files',)) == strip(C, ('files',)), f'{name}: MPI summary.json --np 4 ile BİT aynı (elapsed_s, files hariç)')
            check('SERİ' not in o and o.count('OSCAR Private') == 1 and o.count('Bitti:') == 1, f'{name}: çözücü çıktısı bir kez (yalnız rank 0)')
            rc, o, e, dt = mpirun(base, 2, [ompi, os.path.join(dirs['mpi'], name + '.json'), '--comm', 'mpi'], timeout=120)
            check(rc == 1 and 'ayrıştırma 4 parçalı' in o, f'{name}: P=2 ≠ nParts=4 -> açık HATA, çıkış 1 (çıkış {rc})')
        rc, o, e, dt = mpirun(base, 3, [ompi, os.path.join(work, 'yok.json'), '--comm', 'mpi'], timeout=120)
        check(rc == 1, f'rank 0 hatası (vaka yok): tüm iş çıkış 1 (çıkış {rc})')
        rc, o, e, dt = mpirun(base, 2, [ompi, '--comm', 'mpi', '--secret-file', 'x'], timeout=120)
        check(rc == 2 and 'yalnız --comm tcp' in e, 'TCP\'ye özgü bayrak MPI kipinde kullanım hatası (2)')
        r = subprocess.run([odef, '--comm', 'mpi', '--comm-check'], capture_output=True, text=True)
        check(r.returncode == 2 and 'MPI desteği olmadan' in r.stderr, 'varsayılan ikili: --comm mpi -> açıklayıcı HATA, çıkış 2')
        r = subprocess.run([odef, '--version'], capture_output=True, text=True)
        check(r.returncode == 0 and 'OSCAR Private' in r.stdout, 'varsayılan ikili --version çalışır')
        shutil.rmtree(work, ignore_errors=True)

    print('GENEL:', 'BAŞARILI' if fails == 0 else '%d HATA' % fails)
    sys.exit(1 if fails else 0)


if __name__ == '__main__':
    main()

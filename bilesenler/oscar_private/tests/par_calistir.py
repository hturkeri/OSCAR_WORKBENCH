#!/usr/bin/env python3
"""OSCAR Private — İP-8p test koşucusu (yalnız Python std).

Kullanım: python3 tests/par_calistir.py [--catal <polyMesh>] [--build <dizin>] [--tsan] [--parts 2,3,4,8]
  * par_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart), comm+ağaç(İP-8k1, P=1..512)+kutu+çatal testlerini koşar.
  * --tsan: ayrıca -fsanitize=thread ile derleyip comm+ağaç(P<=64)+kutu (+ çatal 4,8) testlerini ASLR kapalı koşar.
Çıktılar OP/ DIŞINA (varsayılan $HOME/op_build_ip8p) yazılır.
"""
import argparse, os, platform, subprocess, sys

OP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = [os.path.join(OP, 'tests', 'par_test_main.cpp')] + [os.path.join(OP, 'src', f) for f in
       ('parallel/decomposition/partition.cpp', 'parallel/decomposition/decomp.cpp', 'parallel/communication/comm_thread.cpp', 'mesh/mesh.cpp', 'io/mesh/polymesh_io.cpp', 'core/json.cpp')]


def build(out, extra):
    cmd = ['g++', '-std=c++17', '-Wall', '-Wextra', '-pthread', '-I' + os.path.join(OP, 'src')] + extra + SRC + ['-o', out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    nw = p.stderr.count('warning:')
    print(f'derleme {os.path.basename(out)}: rc={p.returncode} uyarı={nw}')
    if p.returncode or nw:
        print(p.stderr)
        sys.exit(1)


def run(cmd):
    print('$', ' '.join(cmd), flush=True)
    return subprocess.run(cmd).returncode


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--catal', default='')
    ap.add_argument('--build', default=os.path.expanduser('~/op_build_ip8p'))
    ap.add_argument('--parts', default='2,3,4,8')
    ap.add_argument('--tsan', action='store_true')
    a = ap.parse_args()
    bd = os.path.realpath(a.build)
    if (bd + os.sep).startswith(OP + os.sep):
        sys.exit('HATA: derleme dizini OP/ içinde olamaz')
    os.makedirs(bd, exist_ok=True)
    exe = os.path.join(bd, 'par_test')
    build(exe, ['-O2'])
    only = 'comm,tree,box' + (',catal' if a.catal else '')
    args = [exe, '--only', only, '--parts', a.parts, '--json', os.path.join(bd, 'par_sonuc.json')]
    if a.catal:
        args += ['--catal', a.catal]
    rc = run(args)
    if a.tsan:
        tex = os.path.join(bd, 'par_test_tsan')
        build(tex, ['-O1', '-g', '-fsanitize=thread'])
        env = dict(os.environ, TSAN_OPTIONS='halt_on_error=1')
        pre = ['setarch', platform.machine(), '-R']   # GCC 11 TSan + yüksek mmap_rnd_bits: ASLR kapalı koş
        rc |= subprocess.run(pre + [tex, '--only', 'comm,tree,box', '--tree-max', '64'], env=env).returncode
        if a.catal:
            rc |= subprocess.run(pre + [tex, '--only', 'catal', '--parts', '4,8', '--catal', a.catal], env=env).returncode
    print('GENEL:', 'BAŞARILI' if rc == 0 else 'BAŞARISIZ')
    sys.exit(rc)


if __name__ == '__main__':
    main()

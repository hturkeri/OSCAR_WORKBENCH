#!/usr/bin/env python3
"""OSCAR Private — İP-8c TCP test koşucusu (yalnız Python std; Linux).
Kullanım: python3 tests/par_tcp_calistir.py [--catal <polyMesh>] [--build <dizin>] [--tsan] [--only equiv,exc,...]
  * par_tcp_test'i -O2 -Wall -Wextra ile derler (0 uyarı şart) ve koşar.
  * --tsan: bellek içi (ThreadWorld) parçalarını (thread) -fsanitize=thread ile ASLR kapalı koşar.
Çıktılar OP/ DIŞINA (varsayılan $HOME/op_build_ip8c) yazılır.
"""
import argparse, os, platform, subprocess, sys

OP = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = [os.path.join(OP, 'tests', 'par_tcp_main.cpp')] + [os.path.join(OP, 'src', f) for f in
       ('core/ThreadPool.cpp', 'parallel/communication/comm_tcp.cpp', 'parallel/communication/launcher.cpp', 'parallel/communication/cluster.cpp', 'linearAlgebra/linsolve.cpp', 'linearAlgebra/amg.cpp', 'parallel/communication/comm_thread.cpp', 'parallel/decomposition/partition.cpp', 'parallel/decomposition/decomp.cpp', 'mesh/mesh.cpp', 'io/mesh/polymesh_io.cpp', 'core/json.cpp')]

def build(out, extra):
    cmd = ['g++', '-std=c++17', '-Wall', '-Wextra', '-pthread', '-I' + os.path.join(OP, 'src')] + extra + SRC + ['-o', out]
    p = subprocess.run(cmd, capture_output=True, text=True)
    nw = p.stderr.count('warning:')
    print(f'derleme {os.path.basename(out)}: rc={p.returncode} uyarı={nw}')
    if p.returncode or nw:
        print(p.stderr); sys.exit(1)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--catal', default='')
    ap.add_argument('--build', default=os.path.expanduser('~/op_build_ip8c'))
    ap.add_argument('--only', default='equiv,exc,kill,auth,attack,hpc,port,fin,bench')
    ap.add_argument('--tsan', action='store_true')
    a = ap.parse_args()
    bd = os.path.realpath(a.build)
    if (bd + os.sep).startswith(OP + os.sep):
        sys.exit('HATA: derleme dizini OP/ içinde olamaz')
    os.makedirs(bd, exist_ok=True)
    exe = os.path.join(bd, 'par_tcp_test')
    build(exe, ['-O2'])
    args = [exe, '--only', a.only, '--json', os.path.join(bd, 'par_tcp_sonuc.json')]
    if a.catal: args += ['--catal', a.catal]
    rc = subprocess.run(args).returncode
    if a.tsan:
        tex = os.path.join(bd, 'par_tcp_test_tsan')
        build(tex, ['-O1', '-g', '-fsanitize=thread'])
        env = dict(os.environ, TSAN_OPTIONS='halt_on_error=1')
        rc |= subprocess.run(['setarch', platform.machine(), '-R', tex, '--only', 'thread'], env=env).returncode
    print('GENEL:', 'BAŞARILI' if rc == 0 else 'BAŞARISIZ')
    sys.exit(rc)

if __name__ == '__main__':
    main()

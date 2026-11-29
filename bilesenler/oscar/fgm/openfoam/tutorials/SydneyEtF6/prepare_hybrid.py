"""Create a separate steady-carrier/transient-spray Sydney EtF6 case."""
from pathlib import Path
import argparse
import json
import re
import shutil
from configure_hybrid_injection import configure

ROOT = Path(__file__).resolve().parents[3]
parser = argparse.ArgumentParser()
parser.add_argument('--source', type=Path, default=ROOT/'output/SydneyEtF6/axisymmetric2D')
parser.add_argument('--output', type=Path, default=ROOT/'output/SydneyEtF6/axisymmetric2D-hybrid')
args = parser.parse_args()
source, target = args.source.resolve(), args.output.resolve()
if target.exists():
    raise FileExistsError(f'Existing case will not be overwritten: {target}')
cloud = (source/'constant/sprayCloudProperties').read_text(encoding='utf-8')
rates = {name: float(rate) for name, rate in re.findall(
    r'\b(bin\d+)\s*\{[^\n]*?massFlowRate\s+constant\s+([^;]+);', cloud)}
if len(rates) != 48:
    raise ValueError(f'Expected 48 Sydney injection bins, got {len(rates)}')
target.mkdir(parents=True)
for name in ['0', 'constant', 'system', 'reference']:
    if (source/name).exists():
        shutil.copytree(source/name, target/name,
                        ignore=shutil.ignore_patterns('lagrangian', 'polyMesh.bak'))
cloud = re.sub(r'\btransient\s+no;', 'transient yes; allowSteadyCarrierTransient true;', cloud)
cloud = re.sub(r'\b(explicit|semiImplicit)\s+[\d.]+;', r'\1 1;', cloud)
cloud = re.sub(r'\bmassFlowRate\s+constant\s+([^;]+);', r'massTotal \1; minParticlesPerParcel 1e-12;', cloud)
(target/'constant/sprayCloudProperties').write_text(cloud, encoding='utf-8')
(target/'injection_rates.json').write_text(json.dumps(rates, indent=2), encoding='utf-8')
control_path = target/'system/controlDict'
control = control_path.read_text(encoding='utf-8').replace('.dll', '.so')
for key, value in [('startFrom','startTime'), ('startTime','0'), ('writeInterval','100'),
                   ('writeControl','timeStep'), ('stopAt','endTime')]:
    control = re.sub(r'(?m)^(\s*)'+key+r'\s+[^;]+;', rf'\g<1>{key} {value};', control)
if re.search(r'\badjustTimeStep\s+', control):
    control = re.sub(r'\badjustTimeStep\s+[^;]+;', 'adjustTimeStep no;', control)
else:
    control += '\nadjustTimeStep no;\n'
control_path.write_text(control, encoding='utf-8')
schemes = (target/'system/fvSchemes').read_text(encoding='utf-8')
if not re.search(r'ddtSchemes\s*\{\s*default\s+steadyState;', schemes):
    raise ValueError('Expected steadyState FV schemes')
if 'residualControl' in (target/'system/fvSolution').read_text(encoding='utf-8'):
    raise ValueError('Remove residualControl early termination for a fixed-duration spray run')
shutil.copy2(Path(__file__).with_name('configure_hybrid_injection.py'), target/'configure_injection.py')
configure(target, 0.1, 1e-5)
(target/'SydneyEtF6-hybrid.foam').touch()
(target/'Allrun').write_text('''#!/bin/bash
case_dir="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
project_dir="$(cd "$case_dir/../../.." && pwd)"
source /usr/lib/openfoam/openfoam2412/etc/bashrc
set -eo pipefail
source "$project_dir/openfoam/env.sh"
cd "$case_dir"
python3 configure_injection.py
checkMesh > log.checkMesh 2>&1
simpleSprayFGMFOAM 2>&1 | tee log.hybrid
''', encoding='utf-8', newline='\n')
(target/'README.txt').write_text('''Sydney EtF6 — steady FV / transient spray

Başlatma (WSL, proje klasöründen):
  bash output/SydneyEtF6/axisymmetric2D-hybrid/Allrun

deltaT=1e-5 s; endTime=0.1 s; 100 adımda bir çıktı (0.001 s).
Gaz FV denklemleri steadyState; damlacıklar transient, coupled.
48 grubun özgün debi, konum, hız ve çap dağılımı korunmuştur.
Enjeksiyon SOI=0 ile endTime arasında sabit debili ve süreklidir.
Her gruba yaklaşık bir parcel/adım hedeflenir. Wedge modelindeki küçük
kütle akıları için kesirli fiziksel parçacık ağırlığına izin verilmiştir
(minParticlesPerParcel=1e-12); bu, fiziksel debiyi değiştirmez.
Toplam wedge debisi: 9.51388888888889e-6 kg/s; tam çember karşılığı 41.1 g/dak.

Süreyi değiştirme örneği (case klasöründe):
  python3 configure_injection.py --end-time 0.2 --delta-t 1e-5
Allrun, controlDict süresini okuyup massTotal ve parcelsPerInjector değerlerini
aynı sabit debiyi koruyacak şekilde günceller. Koşu sırasında endTime'ı
tek başına artırmayın; durdurup bu komutla enjeksiyon süresini de güncelleyin.
Sıfırdan başlar; önceki case'in zaman sonuçları veya damlacıkları kopyalanmadı.
Mevcut ana case değiştirilmedi. Bu case deneysel olarak doğrulanmış sayılmaz.
''', encoding='utf-8')
print(target)

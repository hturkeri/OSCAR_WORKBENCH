"""Create an isolated short hybrid tracking test from an existing methanol case."""
from pathlib import Path
import re
import shutil
import sys

source, target = map(Path, sys.argv[1:3])
target.mkdir(parents=True, exist_ok=False)
for name in ('0', 'constant', 'system'):
    shutil.copytree(source/name, target/name)
path = target/'constant/sprayCloudProperties'
text = path.read_text()
text = text.replace('transient no;', 'transient yes; allowSteadyCarrierTransient true;')
text = re.sub(r'(explicit|semiImplicit)\s+\.5;', r'\1 1;', text)
# NIST ring injectors specify steady massFlowRate. Transient injection requires
# the integrated mass over duration (here one second).
text = re.sub(r'massFlowRate constant ([\deE.+-]+);', r'massTotal \1;', text)
text = text.replace('parcelsPerInjector 1;', 'parcelsPerInjector 100000;')
text = text.replace('thermo_mu cell;', 'thermo:mu cell;')
path.write_text(text)
path = target/'system/controlDict'
text = path.read_text().split('functions')[0]
text = re.sub(r'deltaT\s+[^;]+;', 'deltaT 1e-5;', text)
text = re.sub(r'endTime\s+[^;]+;', 'endTime 4e-5;', text)
text = text.replace('.dll', '.so')
path.write_text(text)
print(target)

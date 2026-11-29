"""Reproducible CHEMKIN syntax normalization; no kinetic/thermo coefficient edits."""
from pathlib import Path
import re,json,hashlib
import cantera as ct
from cantera.ck2yaml import Parser
HERE=Path(__file__).resolve().parent
if __name__=='__main__':
    for src,dst in [('ethanol_mech.txt','mechanism_upper.inp'),('ethanol_v1b_therm.txt','thermo_upper.dat'),('ethanol_trandat.txt','transport_upper.dat')]:
        text=(HERE/src).read_text()
        if src=='ethanol_mech.txt':text=re.sub(r'(?im)^thermo\s*\nend\s*\n','',text)
        (HERE/dst).write_text(text.upper(),encoding='ascii')
    mech=(HERE/'mechanism_upper.inp').read_text()
    names=set(re.search(r'(?s)\bSPECIES\b(.*?)\bEND\b',mech)[1].split())
    lines=(HERE/'thermo_upper.dat').read_text().splitlines()
    selected=['THERMO','   300.000  1000.000  5000.000'];seen=set()
    for i,line in enumerate(lines):
        name=line[:18].split()[0] if line[:18].split() else ''
        if name in names and len(line)>75 and line.rstrip().endswith('1') and name not in seen:
            selected.extend(lines[i:i+4]);seen.add(name)
    if seen!=names:raise ValueError('Missing thermo: '+str(names-seen))
    (HERE/'thermo_selected.dat').write_text('\n'.join(selected+['END'])+'\n',encoding='ascii')
    Parser.convert_mech(str(HERE/'mechanism_upper.inp'),str(HERE/'thermo_selected.dat'),str(HERE/'transport_upper.dat'),out_name=str(HERE/'marinov_ethanol.yaml'),permissive=True)
    g=ct.Solution(HERE/'marinov_ethanol.yaml')
    manifest={'source_page':'https://combustion.llnl.gov/archived-mechanisms/ethanol','reference':'Marinov 1999, Int. J. Chem. Kinet. 31:183-220','species':g.n_species,'reactions':g.n_reactions,'changes':['Species and CHEMKIN tokens uppercased for project naming; numerical parameters unchanged','Empty inline THERMO/END block removed; external LLNL thermo retained','Only declared species thermo blocks retained, first occurrence as in ck2yaml permissive duplicate handling; unrelated solid thermo excluded','Permissive CHEMKIN parsing; inspect log.convert for diagnostics'],'sha256':{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in HERE.iterdir() if f.suffix in ('.txt','.yaml','.inp','.dat')}}
    (HERE/'provenance.json').write_text(json.dumps(manifest,indent=2))
    print('MECHANISM',g.n_species,g.n_reactions)

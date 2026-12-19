"""Native Windows runtime discovery, case staging and safe argument construction."""
from pathlib import Path
import json
import os
import re
import shutil
import subprocess
import sys
import uuid

if __package__:
    from .oscar_version import require_v2106, runtime_environment
else:
    from oscar_version import require_v2106, runtime_environment

ROOT=Path(__file__).resolve().parent
SOLVERS=('reactingFGMFoam','simpleSprayFGMFOAM','sprayFGMFoam',
         'chtMultiRegionSimpleSprayFGMFoam','chtMultiRegionReactingFGMFoam')
TOOLS=('blockMesh','checkMesh','decomposePar','reconstructPar','foamDictionary','foamToVTK','snappyHexMesh')
TEMPLATES={
 'Sandia D / reactingFGMFoam':'sandia',
 'Metanol spray / simpleSprayFGMFOAM':'spray',
 'Aachen bomb / sprayFGMFoam':'aachen',
 'CHT spray / steady':'chtSpray',
 'CHT reacting / transient':'chtReacting',
 'CHT P1 radyasyon / steady':'radSteady',
 'CHT P1 radyasyon / transient':'radTransient',
 'Damlacık radyasyonu / heating':'parcelHeating',
 'Enhanced wall treatment / kanal':'ewt'}

class NativeRuntime:
    def __init__(self,path=None):
        if path is not None:
            self.root = Path(path)
        else:
            candidates = [ROOT.parent/'openfoam', ROOT/'runtime/windows']
            if ROOT.name == 'fgmengine':
                candidates.extend([ROOT.parents[2]/'openfoam', ROOT.parents[2]/'runtime/windows'])
            if getattr(sys, 'frozen', False):
                candidates.insert(0, Path(sys.executable).parent/'runtime/windows')
            self.root = next((p for p in candidates if (p/'etc/bashrc').is_file()), candidates[0])
    def executable(self,name):
        require_v2106(self.root)
        if name not in (*SOLVERS,*TOOLS,'fgmQueryTable','fgmProgressSourceTest','fgmSpraySourceTest','mpiexec'):
            raise ValueError('Desteklenmeyen yerel araç: '+name)
        p=self.root/('mpi/bin' if name=='mpiexec' else 'bin')/(name+'.exe')
        with p.open('rb') as stream:
            if stream.read(2)!=b'MZ':raise FileNotFoundError('Windows EXE eksik: '+str(p))
        return str(p.resolve())
    def environment(self):
        require_v2106(self.root)
        root=self.root.resolve().as_posix()
        env=runtime_environment(os.environ,root)
        env.update(WM_PROJECT='OpenFOAM',WM_PROJECT_VERSION='v2106',WM_PROJECT_DIR=root,
            FOAM_ETC=root+'/etc',FOAM_APPBIN=root+'/bin',FOAM_LIBBIN=root+'/bin',
            FOAM_USER_LIBBIN=root+'/bin',FOAM_USER_APPBIN=root+'/bin',WM_OPTIONS='win64MingwDPInt32Opt',
            WM_PRECISION_OPTION='DP',WM_LABEL_SIZE='32',WM_MPLIB='MSMPI',FOAM_MPI='msmpi',
            MSMPI_BIN=str(self.root.resolve()/'mpi/bin')+os.sep)
        env['PATH']=os.pathsep.join([str(self.root.resolve()/'bin'),str(self.root.resolve()/'mpi/bin'),env.get('PATH','')])
        return env
    def command(self,name,case,args=(),cpus=1):
        if not isinstance(cpus,int) or cpus<1 or cpus>(os.cpu_count() or 1):raise ValueError('Geçersiz CPU sayısı')
        p=self.executable(name);a=[p,'-case',str(Path(case).resolve()),*map(str,args)]
        if cpus>1:
            if name not in SOLVERS:raise ValueError('MPI yalnız solver işleri için seçilir')
            a=[self.executable('mpiexec'),'-n',str(cpus),*a,'-parallel']
        return a
    def check(self):
        result={n:Path(self.executable(n)).name for n in (*SOLVERS,*TOOLS,'mpiexec')}
        for name in ('FGMTable','FGMCombustion','FGMThermo','fgmLagrangian','fgmThermalCoupling','fgmEnhancedWallTreatment'):
            p=self.root/'bin'/('lib'+name+'.dll')
            with p.open('rb') as stream:
                if stream.read(2)!=b'MZ':raise FileNotFoundError(str(p))
        return result
    def dictionary(self,case,path,entry,value):
        args=[self.executable('foamDictionary'),str(Path(case)/path),'-entry',entry,'-set',str(value)]
        r=subprocess.run(args,env=self.environment(),capture_output=True,text=True,encoding='utf-8',errors='replace',
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0),timeout=30)
        if r.returncode:raise RuntimeError(r.stdout+r.stderr)

def native_text(text):
    return text.replace('thermo:mu','thermo_mu').replace('.so"','.dll"').replace('.so;','.dll;')

def create_case(template,destination):
    if template not in TEMPLATES.values():raise ValueError('Geçersiz şablon')
    src=ROOT/'case_templates/native'/template;dst=Path(destination).resolve()
    if dst.exists() and any(dst.iterdir()):raise FileExistsError('Yeni case için boş bir klasör seçin')
    if not src.is_dir():raise FileNotFoundError('Case şablonu eksik: '+str(src))
    shutil.copytree(src,dst,dirs_exist_ok=True)
    (dst/'case.foam').touch()
    return dst

def case_solver(case):
    text=(Path(case)/'system/controlDict').read_text(encoding='utf-8')
    m=re.search(r'\bapplication\s+(\w+)\s*;',text)
    if not m or m[1] not in SOLVERS:raise ValueError('controlDict içinde desteklenen application bulunamadı')
    return m[1]

def fluid_regions(case):
    p=Path(case)/'constant/regionProperties'
    if not p.exists():return ['']
    s=re.sub(r'//[^\n]*|/\*.*?\*/','',p.read_text(),flags=re.S)
    m=re.search(r'fluid\s*\(([^()]*)\)',s)
    if not m:raise ValueError('Akışkan bölgeleri okunamadı')
    return m[1].split()

def all_regions(case):
    p=Path(case)/'constant/regionProperties'
    if not p.exists():return ['']
    s=p.read_text();return sum((x.split() for x in re.findall(r'(?:fluid|solid)\s*\(([^()]*)\)',s)),[])

def preflight(case):
    case=Path(case);solver=case_solver(case)
    if not (case/'system/fvSchemes').exists() and not solver.startswith('cht'):raise ValueError('fvSchemes eksik')
    for region in fluid_regions(case):
        c=case/'constant'/region;zero=case/'0'/region
        required=['fgmTable','fgmProperties','thermophysicalProperties','turbulenceProperties']
        if 'Spray' in solver or solver=='sprayFGMFoam':required+=['fgmCarrierThermo','sprayCloudProperties']
        for n in required:
            if not (c/n).is_file():raise FileNotFoundError(str(c/n))
        for n in ('U','p','T','ha','Zmean','Zvar','C','alphat'):
            if not (zero/n).is_file():raise FileNotFoundError(str(zero/n))
        turb=(c/'turbulenceProperties').read_text()
        if re.search(r'simulationType\s+RAS\s*;',turb):
            for n in ('k','epsilon','nut'):
                if not (zero/n).is_file():raise FileNotFoundError('Türbülans başlangıç alanı eksik: '+str(zero/n))
        rad=c/'radiationProperties'
        if rad.exists() and re.search(r'radiation\s+(on|true|yes)\s*;',rad.read_text()) and not (zero/'G').is_file():
            raise FileNotFoundError('Radyasyon sınır koşulları gerekli: '+str(zero/'G'))
    return solver

def pipeline(runtime,case,cpus=1,mesh=False,restart=False):
    case=Path(case).resolve();solver=preflight(case);regions=all_regions(case)
    jobs=[]
    if mesh:
        for region in regions:
            if (case/'constant'/region/'polyMesh').exists():raise FileExistsError('Ağ mevcut; yeniden oluşturmak için yeni case kullanın')
            a=['-region',region] if region else []
            jobs.append(runtime.command('blockMesh',case,a))
    for region in regions:
        jobs.append(runtime.command('checkMesh',case,['-region',region] if region else []))
    runtime.dictionary(case,'system/controlDict','runTimeModifiable','true')
    runtime.dictionary(case,'system/controlDict','stopAt','endTime')
    runtime.dictionary(case,'system/controlDict','startFrom','latestTime' if restart else 'startTime')
    if cpus>1:
        processors=list(case.glob('processor[0-9]*'))
        if processors and not restart:raise ValueError('processor sonuçları mevcut; son zamandan devam seçin veya yeni case kullanın.')
        if processors and len(processors)!=cpus:raise ValueError('Devam için önceki hesapla aynı CPU sayısını seçin.')
        for region in dict.fromkeys(['',*regions]):
            p=case/'system'/region/'decomposeParDict';p.parent.mkdir(parents=True,exist_ok=True)
            p.write_text('FoamFile { version 2.0; format ascii; class dictionary; object decomposeParDict; }\n'
                f'numberOfSubdomains {cpus}; method scotch;\n')
        a=['-allRegions'] if regions!=[''] else []
        if not processors:jobs.append(runtime.command('decomposePar',case,a))
    jobs.append(runtime.command(solver,case,cpus=cpus))
    if cpus>1:jobs.append(runtime.command('reconstructPar',case,['-allRegions'] if regions!=[''] else []))
    return jobs

def worker_command(mode,args):
    if getattr(sys,'frozen',False):return [str(Path(sys.executable).with_name('FGMWorker.exe')),mode,*map(str,args)]
    return [sys.executable,'-u',str(ROOT/'worker_entry.py'),mode,*map(str,args)]

def write_atomic(path,text):
    path=Path(path);p=path.with_name(path.name+'.'+uuid.uuid4().hex+'.tmp')
    p.write_text(text,encoding='utf-8',newline='\n');os.replace(p,path)

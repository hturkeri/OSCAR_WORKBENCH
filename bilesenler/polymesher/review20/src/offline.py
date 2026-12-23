from pathlib import Path
import sys,os,subprocess
def environment():
    root=Path('../../mihad_corrected/openfoam').resolve()
    env={k:os.environ[k] for k in ['SystemRoot','WINDIR','TEMP','TMP','USERPROFILE','COMSPEC','USERNAME','COMPUTERNAME'] if k in os.environ}
    env.update(WM_PROJECT='OpenFOAM',WM_PROJECT_VERSION='v2106',WM_PROJECT_DIR=str(root),WM_OPTIONS='win64MingwDPInt32Opt',WM_PRECISION_OPTION='DP',WM_LABEL_SIZE='32',WM_MPLIB='MSMPI',FOAM_MPI='msmpi',MSMPI_BIN=str(root/'mpi/bin')+os.sep,FOAM_ETC=str(root/'etc'),FOAM_LIBBIN=str(root/'bin'),FOAM_USER_LIBBIN=str(root/'bin'),FOAM_APPBIN=str(root/'bin'),FOAM_USER_APPBIN=str(root/'bin'),PATH=os.pathsep.join([str(root/'bin'),str(root/'mpi/bin'),str(Path(os.environ['SystemRoot'])/'System32')]))
    return env
def run(case,exe,dst,flags):
    env=environment();binary=Path(env['FOAM_APPBIN'])/(exe+'.exe')
    with open(dst,'wb') as out:
        return subprocess.run([str(binary),'-case',case.name]+flags,env=env,cwd=case.resolve().parent,stdin=subprocess.DEVNULL,stdout=out,stderr=subprocess.STDOUT,creationflags=subprocess.CREATE_NO_WINDOW).returncode
if __name__=='__main__':
    sys.exit(run(Path(sys.argv[1]),sys.argv[2],sys.argv[3],sys.argv[4:]))

"""A diagnostic only. Never registers a case as accepted."""
import os,tempfile,shutil,sys
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
import bench,pm_gate
def inspect(source,diagnostics):
    diagnostics.mkdir()
    root=pm_gate.FOAM
    env=os.environ.copy()
    env.update(WM_PROJECT="OpenFOAM",WM_PROJECT_VERSION="v2106",WM_PROJECT_DIR=str(root),
               WM_OPTIONS="win64MingwDPInt32Opt",WM_PRECISION_OPTION="DP",WM_LABEL_SIZE="32",
               WM_MPLIB="MSMPI",FOAM_MPI="msmpi",MSMPI_BIN=str(root/"mpi/bin")+os.sep,
               FOAM_ETC=str(root/"etc"),FOAM_LIBBIN=str(root/"bin"),FOAM_APPBIN=str(root/"bin"),
               FOAM_USER_LIBBIN=str(root/"bin"),FOAM_USER_APPBIN=str(root/"bin"),
               PATH=os.pathsep.join([str(root/"bin"),str(root/"mpi/bin"),env.get("PATH","")]))
    with tempfile.TemporaryDirectory(prefix='geom_') as td:
        wd=Path(td)
        shutil.copytree(D/'wide/system',wd/'system')
        shutil.copytree(source/'constant/polyMesh',wd/'constant/polyMesh')
        assert pm_gate.digest(source/'constant/polyMesh')==pm_gate.digest(wd/'constant/polyMesh')
        out=diagnostics/'geometry.log'
        state=bench.run([str(root/'bin/checkMesh.exe'),'-case',wd.name,'-allGeometry'],out,wd.parent,env)
        text=out.read_text(encoding='latin1')
        print('Geometry only',pm_gate.evaluate(state['exit'],text),text[-300:])
if __name__=='__main__':inspect(D/sys.argv[1],D/sys.argv[2])

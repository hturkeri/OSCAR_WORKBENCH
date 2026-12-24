"""Additional direct STEP -> PolyMesher load test with many wall layers."""
import sys,shutil,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bench import D,run
def generate(name,size,depth):
    wd=D/name
    wd.mkdir()
    shutil.copyfile(D/'run/boru.step',wd/'boru.step')
    s=(D/'run/boru_first.cfg').read_bytes().decode('ascii','ignore')
    cfg=s.replace('minSize 0.3',f'minSize {size*.75}').replace('maxSize 1.2',f'maxSize {size}').replace('n 3 growth 1.2 firstHeight 0.1',f'n {depth} growth 1.01 firstHeight {size*.07}').replace('output openfoam','tetThreads 1\nthreads 6\noutput openfoam')
    (wd/'mesh.cfg').write_text(cfg)
    run([str(D/'mesher6.exe'),'mesh.cfg'],wd/'mesh.log',wd)
if __name__=='__main__':generate(sys.argv[1],float(sys.argv[2]),int(sys.argv[3]))

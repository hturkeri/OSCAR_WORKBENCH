from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parent))
from bench import run,D
if __name__=='__main__':
    for i in range(1,len(sys.argv),2):
        source,dest=sys.argv[i:i+2]
        r=run([sys.executable,'-X','utf8','-B',str(D/'repair.py'),source,dest],D/(dest+'.log'),D)
        if r['stopped']:break

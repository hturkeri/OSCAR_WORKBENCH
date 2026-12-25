import sys,os,runpy
from pathlib import Path
D=Path(__file__).resolve().parent
sys.path.insert(0,str(D))
if sys.version_info[:2]==(3,11):sys.path.append(str(D.parents[2]/'.venv/Lib/site-packages'))
os.environ['MTAGWB_APP_ROOT']=str(D.parents[2])
os.environ['QT_QPA_PLATFORM']='offscreen'
sys.argv.pop(0)
runpy.run_path(sys.argv[0],run_name='__main__')

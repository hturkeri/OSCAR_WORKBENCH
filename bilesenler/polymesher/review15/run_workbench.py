import os
import sys
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
if sys.version_info[:2]==(3,11):
    sys.path.append(str(root.parents[2]/".venv/Lib/site-packages"))
sys.dont_write_bytecode=True
os.environ["MTAGWB_APP_ROOT"]=str(root.parents[2])
import pm_gate
os.environ["POLYMESHER"]=str(pm_gate.BACKEND)
from workbench.__main__ import main
if __name__=="__main__":
    sys.exit(main())

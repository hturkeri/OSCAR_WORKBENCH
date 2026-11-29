"""Exercise actual QProcess streaming and a native MPI restart."""
from pathlib import Path
import sys,json
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from PySide6.QtCore import QCoreApplication,QTimer
from windows_runtime import NativeRuntime,pipeline
from native_jobs import JobQueue
app=QCoreApplication([]);rt=NativeRuntime();case=ROOT/'output/native-validation/chtReacting-cpu2'
rt.dictionary(case,'system/controlDict','endTime','6e-7')
root=ROOT/'output/native-queue-test';root.mkdir(exist_ok=True)
q=JobQueue(root,rt);output=[];q.output.connect(output.append)
def done(ok):
    assert ok,'QProcess native job failed'
    assert (case/'6e-07/gas/T').exists(),'MPI restart did not reach requested end time'
    assert any('Solving for' in s for s in output),'Live solver output missing'
    (root/'queue-report.json').write_text(json.dumps({'passed':True,'native_MPI_restart_time':'6e-07','log':q.current['log']},indent=2))
    app.exit(0)
q.finished.connect(done);QTimer.singleShot(180000,lambda:app.exit(2))
q.submit('Native MPI restart',pipeline(rt,case,2,restart=True),case)
raise SystemExit(app.exec())

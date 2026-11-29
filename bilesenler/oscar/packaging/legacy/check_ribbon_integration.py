"""Exercise real desktop actions through QProcess, not mocked callbacks."""
from pathlib import Path
from datetime import datetime
import json,sys
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
from PySide6.QtWidgets import QApplication,QMessageBox
from PySide6.QtCore import QTimer
from professional_studio import RibbonStudio
from windows_runtime import create_case

out=ROOT/'output'/('ribbon-integration-'+datetime.now().strftime('%Y%m%d-%H%M%S'));out.mkdir(parents=True)
app=QApplication([]);w=RibbonStudio(out/'settings');w.show();report={'checks':[]};phase=0
def fail(message):
    report['error']=str(message);report['passed']=False
    (out/'report.json').write_text(json.dumps(report,indent=2));print(message,flush=True);app.exit(1)
QMessageBox.warning=lambda parent,title,text:fail(title+': '+text)
export_case=create_case('sandia',out/'export-case');solve_case=create_case('sandia',out/'solve-case')
w.set_case(export_case);w.files.setCurrentText('0/T');w.load_editor();original=w.editor.toPlainText()
w.editor.setPlainText(original+'\n// Ribbon editor integration check\n');w.save_editor()
assert list((export_case/'fgm-backups').rglob('T'))
w.set_case(solve_case);assert w.editor_path is None
report['checks'].append('dictionary backup and case-switch isolation')
w.pdf_source.setText(str(ROOT/'output/frozen-reactive-check/free'));w.pdf_output.setText(str(out/'pdf'))
w.means.setValue(5);w.segs.setText('0,0.5,1');w.pdf_cpu.setValue(2)
def advance():
    global phase
    try:
        if phase==0:
            phase=1;w.run_pdf()
        elif phase==1:
            assert (out/'pdf/table.npz').exists();w.table_plot.load(out/'pdf/table.npz')
            assert w.table_plot.axes
            report['checks'].append('parallel PDF action, live output and real table plotting')
            w.set_case(export_case);w.case_source.setText(str(out/'pdf'));w.case_form.set_values({'overwrite':True,'turbulence':'laminar'})
            phase=2;w.export_case()
        elif phase==2:
            assert (export_case/'constant/fgmCaseReport.json').exists()
            report['checks'].append('FGM export action and Windows constant dictionaries')
            w.set_case(solve_case)
            for key,value in [('adjustTimeStep','no'),('writeControl','timeStep'),('purgeWrite',0)]:w.runtime.dictionary(solve_case,'system/controlDict',key,value)
            for key,value in [('endTime','3e-6'),('deltaT','1e-6'),('writeInterval','1')]:w.run_controls[key].setText(value)
            w.cpus.setValue(2);phase=3;w.run_case()
        else:
            assert w.residuals and 'Solving for' in w.log.toPlainText()
            w.show_results();w.viewer.time.setCurrentIndex(w.viewer.time.count()-1)
            assert w.viewer.grid.GetNumberOfCells()>0
            w.viewer.edges.setChecked(True);w.viewer.draw();assert w.viewer.actor.GetProperty().GetEdgeVisibility()
            w.viewer.auto_range.setChecked(False);w.viewer.range_min.setValue(200);w.viewer.range_max.setValue(3000);w.viewer.draw()
            assert w.viewer.actor.GetMapper().GetScalarRange()==(200.,3000.)
            w.scene_mode('Kesit');w.viewer.level.setValue(w.viewer.grid.GetCenter()[0]);w.viewer.draw()
            assert w.viewer.actor.GetMapper().GetInput().GetNumberOfPoints()>0
            w.job_list.setCurrentRow(0);live=w.log.toPlainText();w.show_log();assert live==w.log.toPlainText()
            report['checks'].append('native MPI solve, residuals, VTK slice, mesh edges, color scale, isolated historical log')
            report['passed']=True;(out/'report.json').write_text(json.dumps(report,indent=2));print('RIBBON_INTEGRATION_OK',out,flush=True)
            w.close();app.exit(0)
    except Exception as exc:fail(repr(exc))
def finished(ok):
    if not ok:fail('Job failed: '+w.log.toPlainText()[-2000:])
    else:QTimer.singleShot(100,advance)
w.queue.finished.connect(finished);QTimer.singleShot(0,advance);QTimer.singleShot(240000,lambda:fail('timeout'))
raise SystemExit(app.exec())

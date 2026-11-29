"""Widget integration checks, also run inside the installed executable."""
from PySide6.QtWidgets import QApplication,QPushButton

def check_workspace(w,dest):
    checks=[]
    assert w.workflow.count()==4 and w.tabs.count()==5
    for index,key in ((0,'case'),(1,'flame'),(2,'solve'),(3,'scene')):
        w.workflow.setCurrentIndex(index);QApplication.processEvents()
        assert w.properties.currentWidget() is w.property_pages[key]
    checks.append('four workspaces and contextual properties')
    w.select_key('pdf')
    assert w.properties.currentWidget() is w.property_pages['pdf']
    assert any(b.text()=='PDF üret' for b in w.property_pages['pdf'].findChildren(QPushButton))
    w.select_key('radiation')
    assert w.case_form.form.isRowVisible(w.case_form.rows['radiation'])
    assert not w.case_form.form.isRowVisible(w.case_form.rows['diameter'])
    w.select_key('spray')
    assert w.case_form.form.isRowVisible(w.case_form.rows['diameter'])
    checks.append('FGM, PDF, radiation and spray model routes')
    w.manual_min.setChecked(True);w.flame_form.controls['minimum_temperature'].setText('275')
    w.flame_form.controls['fuel_temperature'].setText('510')
    assert w.flame_form.controls['minimum_temperature'].text()=='275'
    w.manual_min.setChecked(False)
    assert float(w.flame_form.controls['minimum_temperature'].text())==360
    checks.append('automatic and manual minimum temperature')
    project=dest/'workspace.fgmproj';before=w.project_data();w.save_project_to(project)
    w.means.setValue(123)
    if before['case'] is None:w.case=dest  # Simulate a previously selected project.
    w.load_project_from(project)
    assert w.project_data()==before
    checks.append('project round trip')
    state=w.saveState();w.property_dock.hide();assert w.restoreState(state)
    assert not w.property_dock.isHidden()
    checks.append('dock layout restoration')
    w.workflow.setCurrentIndex(0)
    return checks

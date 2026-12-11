"""Small end-to-end case editor check, also run inside the packaged GUI."""
from pathlib import Path
from case_import import import_case

def check_case_editor(window,destination,app):
    root=Path(destination)/'case-editor-sample';(root/'constant/polyMesh').mkdir(parents=True,exist_ok=True);(root/'0').mkdir(exist_ok=True)
    (root/'constant/polyMesh/boundary').write_text('FoamFile {format ascii;}\n2 ( inlet {type patch; nFaces 2; startFace 0;} wall {type wall; nFaces 2; startFace 2;} )')
    for field,value in dict(T='320',U='(1 0 0)',p='101325',k='.01',epsilon='.02',Zmean='0',Zvar='0',C='0').items():
        body='type fixedValue; value uniform '+value+';'
        if field=='U':body='type fixedValue; value nonuniform List<vector> 2 ((1 0 0) (2 0 0));'
        wall='type noSlip;' if field=='U' else 'type zeroGradient;'
        (root/'0'/field).write_text('FoamFile {format ascii; object '+field+';}\ninternalField uniform '+value+';\nboundaryField {inlet {'+body+'} wall {'+wall+'}}')
    e=window.boundary_editor;e.load_case(root)
    assert e.controls['T'].value()==320 and e.field_controls['U'].expert.isChecked()
    assert all(e.turbulence_tabs.isTabVisible(i) for i in range(5)), 'Imported k/epsilon must remain editable even if the export model is laminar'
    t=e.field_controls['T'];t.type.setCurrentIndex(t.type.findData('inletOutlet'));t.controls['inletValue'].setText('330')
    e.list.setCurrentRow(1);assert not t.controls
    e.list.setCurrentRow(0);assert t.controls['inletValue'].text()=='330'
    p=e.field_controls['p'];p.type.setCurrentIndex(p.type.findData('totalPressure'));p.controls['p0'].setText('102000')
    e.save_case();loaded=import_case(root)
    assert loaded['patches'][0]['field_bc']['p']['parameters']['p0']==102000
    assert loaded['patches'][0]['field_bc']['T']['parameters']['inletValue']==330
    assert 'nonuniform List<vector>' in (root/'0/U').read_text()
    assert list(root.glob('boundary-backup-*'))
    window.steps.setCurrentRow(5);window.export_main_tabs.setCurrentIndex(0);window.export_subtabs.setCurrentIndex(window.export_subtabs.count()-1)
    e.turbulence_tabs.setCurrentIndex(2);app.processEvents();window.grab().save(str(Path(destination)/'case-editor.png'))
    return {'passed':True,'case_import':True,'dynamic_parameters':True,'nonuniform_preserved':True,'backup_created':True}

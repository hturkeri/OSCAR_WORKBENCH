import copy,json,os,re,tempfile,time,unittest
from unittest.mock import patch
from pathlib import Path
import numpy as np
from case_boundary import read_boundary,import_boundary,TemperatureTable,validate_setup
from openfoam_case import CaseOptions,export_case
from test_openfoam_case import fixture

ROOT=Path(__file__).parent
BOUNDARY='''FoamFile { version 2.0; format ascii; class polyBoundaryMesh; object boundary; }
6 (
airInlet { type patch; nFaces 10; startFace 50; }
outlet { type patch; nFaces 10; startFace 60; }
walls { type wall; inGroups 1(wall); nFaces 20; startFace 70; }
frontAndBack { type empty; nFaces 20; startFace 90; }
periodicA { type cyclic; neighbourPatch periodicB; nFaces 4; startFace 110; }
periodicB { type cyclic; neighbourPatch periodicA; nFaces 4; startFace 114; }
)'''

class BoundaryTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=ROOT/'output');self.root=Path(self.tmp.name)
        self.source=self.root/'pdf';fixture(self.source);self.boundary=self.root/'boundary';self.boundary.write_text(BOUNDARY)
        self.config=import_boundary(self.boundary)
        for p,role in zip(self.config['patches'],('inlet','outlet','wall','special','special','special')):p['role']=role
        self.config['patches'][2].update(thermal='fixed',T=450.)
    def tearDown(self):self.tmp.cleanup()
    def test_parser_and_protection(self):
        self.assertEqual(len(read_boundary(self.boundary)['patches']),6)
        for text in (BOUNDARY.replace('type wall','type #include'),BOUNDARY.replace('6 (','7 ('),BOUNDARY.replace('outlet {','airInlet {')):
            self.boundary.write_text(text)
            with self.assertRaises((ValueError,IndexError)):read_boundary(self.boundary)
    def test_inverse_enthalpy_no_clipping(self):
        t=TemperatureTable(self.source/'table.npz');s=dict(self.config['initial'],T=400)
        row=t.state(s);a=t.at(0,0,0,-1);b=t.at(0,0,0,0);h=t.names.index('h_J_kg')
        self.assertAlmostEqual(row['ha'],(a[h]+b[h])/2)
        endpoint=t.state(dict(s,C=.2))
        self.assertEqual(endpoint['C'],.2)
        self.assertEqual(endpoint['c'],1.)
        for changes in ({'T':100},{'T':900},{'Zvar':.1},{'Zmean':float('nan')}):
            with self.assertRaises(ValueError):t.state(dict(s,**changes))
    def test_export_exact_patches_backup_and_preview(self):
        dest=self.root/'case';o=CaseOptions(solver='simpleSprayFGMFOAM',radiation=True,turbulence='kEpsilon')
        export_case(self.source,dest,o,dry_run=True,write_case_files=True,boundary_setup=self.config);self.assertFalse(dest.exists())
        report=export_case(self.source,dest,o,write_case_files=True,boundary_setup=self.config)
        for f in ('ha','T','U','p','k','epsilon','G','Ydefault.carrier'):
            text=(dest/'0'/f).read_text();self.assertIn('periodicA { type cyclic;',text);self.assertNotIn('fuelInlet',text)
        self.assertRegex((dest/'0/ha').read_text(),r'walls \{ type fixedValue;')
        self.assertRegex((dest/'0/ha').read_text(),r'outlet \{ type inletOutlet;')
        self.assertIn('450',(dest/'0/T').read_text())
        self.assertTrue((dest/'constant/boundaryRadiationProperties').exists())
        y=(dest/'0/Ydefault.carrier').read_text();self.assertNotIn('internalField uniform 0;',y)
        (dest/'0/ha').write_text('OLD HA')
        with self.assertRaises(FileExistsError):export_case(self.source,dest,o,write_case_files=True,boundary_setup=self.config)
        o.overwrite=True;r=export_case(self.source,dest,o,write_case_files=True,boundary_setup=self.config)
        self.assertEqual((Path(r['backup'])/'0/ha').read_text(),'OLD HA')
        self.assertEqual(report['boundary_setup']['patch_count'],6)
    def test_stale_and_target_mesh(self):
        t=TemperatureTable(self.source/'table.npz');o=CaseOptions();dest=self.root/'case';bp=dest/'constant/polyMesh/boundary';bp.parent.mkdir(parents=True);bp.write_text(BOUNDARY.replace('startFace 50','startFace 49'))
        with self.assertRaisesRegex(ValueError,'uyuşmuyor'):validate_setup(self.config,t,o,dest)
        self.boundary.write_text(BOUNDARY+'\n')
        with self.assertRaisesRegex(ValueError,'değişti'):validate_setup(self.config,t,o)
    def test_unassigned_and_special_roles(self):
        t=TemperatureTable(self.source/'table.npz');c=copy.deepcopy(self.config);c['patches'][0]['role']=''
        with self.assertRaisesRegex(ValueError,'rolünü'):validate_setup(c,t,CaseOptions())
        c=copy.deepcopy(self.config);c['patches'][3]['role']='wall'
        with self.assertRaisesRegex(ValueError,'değiştirilemez'):validate_setup(c,t,CaseOptions())
    def test_cht_reciprocal_pair(self):
        dest=self.root/'cht';bp=dest/'constant/gas/polyMesh/boundary';bp.parent.mkdir(parents=True)
        bp.write_text(BOUNDARY.replace('type wall; inGroups','type mappedWall; sampleRegion solid; samplePatch toGas; inGroups'))
        c=import_boundary(bp);c['initial']=self.config['initial']
        for p,old in zip(c['patches'],self.config['patches']):p['role']=old['role']
        c['patches'][2]['thermal']='cht'
        sb=dest/'constant/solid/polyMesh/boundary';sb.parent.mkdir(parents=True)
        sb.write_text('2 ( toGas {type mappedWall; sampleRegion gas; samplePatch walls; nFaces 20; startFace 0;} insulated {type wall; nFaces 5; startFace 20;} )')
        st=dest/'0/solid/T';st.parent.mkdir(parents=True);st.write_text('FoamFile {class volScalarField; object T;} dimensions [0 0 0 1 0 0 0]; internalField uniform 300; boundaryField { toGas {type zeroGradient;} insulated {type zeroGradient;} }')
        o=CaseOptions(solver='chtMultiRegionReactingFGMFoam',region='gas',overwrite=True)
        solids=[dict(region='solid',rho=7800,Cp=500,kappa=15,Hf=0,molWeight=56)]
        export_case(self.source,dest,o,write_case_files=True,solids=solids,boundary_setup=c)
        self.assertIn('fgmCoupledEnthalpy',(dest/'0/gas/ha').read_text())
        self.assertIn('kappaMethod solidThermo',st.read_text());self.assertIn('insulated {type zeroGradient;}',st.read_text())
        sb.write_text(sb.read_text().replace('samplePatch walls','samplePatch wrong'))
        with self.assertRaisesRegex(ValueError,'eşleşmesi'):export_case(self.source,dest,o,write_case_files=True,solids=solids,boundary_setup=c)
    def test_gui_project_roundtrip(self):
        from PySide6.QtWidgets import QApplication
        from generator_gui import GeneratorWindow
        app=QApplication.instance() or QApplication([]);w=GeneratorWindow(self.root/'ui')
        try:
            w.create_project_at('Boundary test',self.root);ed=w.boundary_editor;ed.load_boundary(self.boundary)
            ed.role.setCurrentIndex(ed.role.findData('inlet'));ed.controls['T'].setValue(420)
            ed.list.setCurrentRow(1);ed.role.setCurrentIndex(ed.role.findData('outlet'))
            ed.list.setCurrentRow(2);ed.role.setCurrentIndex(ed.role.findData('wall'));ed.thermal.setCurrentIndex(ed.thermal.findData('fixed'));ed.controls['T'].setValue(450)
            ed.list.setCurrentRow(0);self.assertEqual(ed.controls['T'].value(),420)
            w.export_source.setText(str(self.source));ed.check();self.assertIn('J/kg',ed.ha.text())
            w.save_project_to(w.project_path);saved=w.project_path
            ed.restore({});w.load_project_from(saved);self.assertEqual(ed.controls['T'].value(),420);self.assertTrue(ed.enabled.isChecked())
            with patch('generator_gui.QDesktopServices.openUrl',return_value=True):
                w.export_files(False);deadline=time.monotonic()+60
                while (w.queue.current or w.queue.pending) and time.monotonic()<deadline:app.processEvents();time.sleep(.03)
                app.processEvents();self.assertFalse(w.queue.current)
                self.assertEqual(w.queue.history[-1]['state'],'Tamamlandı',w.log.toPlainText())
            dest=Path(w.export_destination.text());self.assertTrue((dest/'constant/fgmBoundarySetup.json').exists())
            self.assertIn('airInlet',(dest/'0/ha').read_text())
            w.create_project_at('Empty',self.root);self.assertIsNone(ed.config)
        finally:w.close();w.deleteLater();app.processEvents()

if __name__=='__main__':unittest.main()

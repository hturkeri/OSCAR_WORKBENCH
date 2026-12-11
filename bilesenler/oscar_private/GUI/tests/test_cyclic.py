import os, tempfile, unittest
from pathlib import Path
from unittest.mock import patch
os.environ.setdefault('QT_QPA_PLATFORM','offscreen')
from PySide6.QtWidgets import QApplication
from foamstudio.core import cyclic,polymesh
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel,BoundaryCondition
from foamstudio.core.fluenth5 import convert
from foamstudio.ui.dialogs.cyclic_dialog import CyclicDialog
from test_periodic import periodic_fixture

class CyclicTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.app=QApplication.instance() or QApplication([])
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.case=self.root/'case'
        periodic_fixture(self.root/'in.msh.h5');convert(self.root/'in.msh.h5',self.case)
    def test_all_field_types_preserve_cyclic(self):
        writer=CaseWriter(CaseModel(),self.case)
        pt=polymesh.read_boundary(self.case)[0];bc=BoundaryCondition(pt.name,'cyclic','cyclic')
        for field in writer.FIELD_INFO:
            with self.subTest(field=field):self.assertEqual(writer.patch_entry(field,bc,pt),{'type':'cyclic'})
        before=pt.entries.copy();polymesh.write_boundary(self.case,polymesh.read_boundary(self.case))
        self.assertEqual(polymesh.read_boundary(self.case)[0].entries,before)
    def test_dialog_loads_rotation_and_both_patches(self):
        dlg=CyclicDialog(polymesh.read_boundary(self.case),'periodic_a')
        self.assertEqual(dlg.neighbour.currentData(),'periodic_b')
        self.assertFalse(dlg.neighbour.isEnabled());self.assertEqual(dlg.transform.currentData(),'rotational')
        other,attrs=dlg.values();self.assertEqual(other,'periodic_b');self.assertIn('rotationCentre',attrs)
        dlg.axis.setValue([0,0,0])
        with patch('foamstudio.ui.dialogs.cyclic_dialog.QMessageBox.warning') as warning:
            dlg.accept();warning.assert_called_once();self.assertEqual(dlg.result(),0)
        dlg.close()
    def test_staging_never_modifies_original_and_reciprocal_translation(self):
        before=(self.case/'constant/polyMesh/boundary').read_bytes()
        stage=self.case/'.cyclic-test'
        cyclic.prepare_case(self.case,stage,'periodic_a','periodic_b',cyclic.settings('translational',[1,2,3],[0,0,1],[0,0,0],1e-6))
        self.assertEqual((self.case/'constant/polyMesh/boundary').read_bytes(),before)
        dictionary=(stage/'system/createPatchDict').read_text()
        self.assertIn('separationVector (-1 -2 -3)',dictionary)
        self.assertTrue((stage/'system/fvSchemes').exists())
    def test_bad_settings_and_pair_rejected(self):
        for tolerance in [0,-1,.1,float('nan')]:
            with self.assertRaises(ValueError):cyclic.settings('unknown',[],[],[],tolerance)
        with self.assertRaises(ValueError):cyclic.prepare_case(self.case,self.case/'.cyclic-bad','periodic_a','walls',{})
        self.assertFalse((self.case/'.cyclic-bad').exists())

if __name__=='__main__':unittest.main()

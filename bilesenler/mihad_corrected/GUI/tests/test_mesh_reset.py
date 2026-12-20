import sys,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel

class MeshResetTests(unittest.TestCase):
    def test_new_mesh_removes_all_times_and_processors_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('0','0.0001','5','1e-3','processor0','processor1','processors4','postProcessing','constant','system','0.orig','processor-notes'):
                (root/name).mkdir();(root/name/'sentinel').write_text('keep or delete')
            (root/'foamstudio_residuals.json').write_text('[]')
            CaseWriter(CaseModel(),root).remove_results(include_zero=True)
            self.assertEqual({p.name for p in root.iterdir()},{'constant','system','0.orig','processor-notes'})

    def test_initialize_preserves_zero_but_removes_old_partitions(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            for name in ('0','2','processor0'):(root/name).mkdir()
            CaseWriter(CaseModel(),root).remove_results()
            self.assertEqual({p.name for p in root.iterdir()},{'0'})

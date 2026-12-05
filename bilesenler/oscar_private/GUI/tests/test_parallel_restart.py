import sys, tempfile, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core.model import CaseModel
from foamstudio.core.casewriter import CaseWriter

class RestartTests(unittest.TestCase):
    def test_common_checkpoint_and_core_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            w = CaseWriter(CaseModel(), Path(tmp))
            self.assertIsNone(w.parallel_restart_time(2))
            for rank in range(2):
                proc = Path(tmp) / f"processor{rank}"
                (proc / "constant/polyMesh").mkdir(parents=True)
                (proc / "constant/polyMesh/boundary").write_text("mesh")
                for time in ("2", "4"):
                    (proc / time).mkdir()
                    for field in w.field_names():
                        (proc / time / field).write_text("checkpoint")
            # A partially written newest rank must not shift the start time.
            (Path(tmp) / "processor1/4/U").unlink()
            self.assertEqual(w.parallel_restart_time(2), "2")
            with self.assertRaises(ValueError):
                w.parallel_restart_time(4)
            w.restart_time = "2"
            control = w.control_dict()
            self.assertEqual(control["startFrom"], "startTime")
            self.assertEqual(float(control["startTime"]), 2)
            self.assertGreater(float(control["endTime"]), 2)

    def test_spray_restart_without_initial_carrier_template_at_latest_time(self):
        with tempfile.TemporaryDirectory() as tmp:
            model=CaseModel();model.models.species='fgm'
            model.general.fgm_solver='simpleSprayFGMFOAM'
            model.models.dpm.enabled=True
            w=CaseWriter(model,Path(tmp))
            self.assertIn('Ydefault.carrier',w.field_names())
            for rank in range(2):
                proc=Path(tmp)/f'processor{rank}'
                (proc/'constant/polyMesh').mkdir(parents=True)
                (proc/'constant/polyMesh/boundary').write_text('mesh')
                history=proc/'0.002/uniform/lagrangian/sprayCloud/sprayCloudOutputProperties'
                history.parent.mkdir(parents=True)
                history.write_text('injectionModel { injector { parcelsAddedTotal 200; } }')
                for time in ('0','0.002'):
                    (proc/time).mkdir(exist_ok=True)
                    for field in w.field_names():
                        if time=='0' or field!='Ydefault.carrier':
                            (proc/time/field).write_text('checkpoint')
            self.assertEqual(w.parallel_restart_time(2),'0.002')
            import shutil
            for rank in range(2):
                proc=Path(tmp)/f'processor{rank}'
                (proc/'0.003').mkdir()
                for field in w.field_names():
                    if field!='Ydefault.carrier':
                        shutil.copy2(proc/'0.002'/field,proc/'0.003'/field)
            # An interrupted write with Eulerian fields but no injector history
            # must not reset the parcel count on restart.
            self.assertEqual(w.parallel_restart_time(2),'0.002')
            (Path(tmp)/'processor1/0.002/ha').unlink()
            self.assertEqual(w.parallel_restart_time(2),'0')

    def test_injection_changes_do_not_change_restart_fields(self):
        from foamstudio.core.model import Injection
        m=CaseModel();m.models.dpm.enabled=True
        m.models.dpm.injections=[Injection('fuel',material='C12H26')]
        w=CaseWriter(m,Path('.'));baseline=w.restart_field_signature()
        j=m.models.dpm.injections[0]
        j.mass_flow=.002;j.parcels=2000000;j.position=[.01,0,0];j.outer_angle=40
        j.diameter=5e-5;j.velocity=30;j.duration=2
        self.assertEqual(w.restart_field_signature(),baseline)
        j.material='NC12H26'
        self.assertEqual(w.restart_field_signature(),baseline)
        j.material='CH3OH'
        self.assertNotEqual(w.restart_field_signature(),baseline)
        j.material='C12H26';m.general.operating_pressure=200000
        self.assertNotEqual(w.restart_field_signature(),baseline)

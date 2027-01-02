import json, os, sys, tempfile, time, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from foamstudio.core import retention
from foamstudio.core.casewriter import CaseWriter
from foamstudio.core.model import CaseModel


class RetentionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.case = Path(self.tmp.name)
        self.w = CaseWriter(CaseModel(), self.case)

    def write(self, *times, ranks=0, spray=False, skip=()):
        for folder in ([self.case / f"processor{r}" for r in range(ranks)] or [self.case]):
            for t in times:
                (folder / t).mkdir(parents=True)
                for f in self.w.field_names():
                    if f not in skip:
                        (folder / t / f).write_text("x")
                if spray:
                    h = folder / t / retention.SPRAY_HISTORY
                    h.parent.mkdir(parents=True)
                    h.write_text("x")

    def times(self, sub=""):
        return sorted((d.name for d in (self.case / sub).iterdir()
                       if d.is_dir() and d.name[0].isdigit()), key=float)

    def test_default_and_old_files(self):
        self.assertEqual(self.w.control_dict()["purgeWrite"], 2)
        for schema, stored, expected in ((None, 0, 2), (1, 0, 2), (1, 5, 5), (2, 0, 0), (2, 3, 3)):
            d = json.loads(CaseModel().to_json())
            d["run"]["retain_files"] = stored
            d.pop("schema") if schema is None else d.update(schema=schema)
            self.assertEqual(CaseModel.from_dict(d).run.retain_files, expected)

    def test_binary_is_the_default_and_a_later_ascii_choice_stays(self):
        self.assertEqual(self.w.control_dict()["writeFormat"], "binary")
        for schema, expected in ((None, "binary"), (2, "binary"), (3, "ascii")):
            d = json.loads(CaseModel().to_json())
            d["run"]["write_format"] = "ascii"
            d.pop("schema") if schema is None else d.update(schema=schema)
            self.assertEqual(CaseModel.from_dict(d).run.write_format, expected)

    def test_restarted_runs_keep_two_in_root_and_processors(self):
        retention.begin(self.w)
        self.write("0", "100", "200", "300", ranks=2)
        self.write("0", "200", "300")
        (self.case / "postProcessing/100").mkdir(parents=True)
        self.assertEqual(retention.prune(self.w), ["100"])
        retention.begin(self.w)
        self.write("400", "500", ranks=2)
        self.write("500")
        self.assertEqual(retention.prune(self.w), ["200", "300"])
        self.assertEqual(self.times("processor0"), ["0", "400", "500"])
        self.assertEqual(self.times("processor1"), ["0", "400", "500"])
        self.assertEqual(self.times(), ["0", "300", "500"])
        self.assertTrue((self.case / "postProcessing/100").is_dir())
        self.assertFalse(list(self.case.rglob("*" + retention.TRASH)))

    def test_results_from_before_the_rule_and_keep_all_stay(self):
        self.write("100", "200")
        retention.begin(self.w)
        self.write("300", "400", "500")
        self.assertEqual(retention.prune(self.w), ["300"])
        self.w.m.run.retain_files = 0
        retention.begin(self.w)
        self.write("600", "700", "800")
        self.assertEqual(retention.prune(self.w), [])
        self.w.m.run.retain_files = 2
        retention.begin(self.w)
        self.write("900", "1000", "1100")
        self.assertEqual(retention.prune(self.w), ["900"])
        self.assertEqual(self.times(), ["100", "200", "400", "500", "600", "700", "800", "1000", "1100"])

    def test_no_ledger_or_broken_ledger_deletes_nothing(self):
        self.write("100", "200", "300")
        self.assertEqual(retention.prune(self.w), [])
        (self.case / retention.LEDGER).write_text("{")
        with self.assertRaises(ValueError):
            retention.prune(self.w)
        self.assertEqual(self.times(), ["100", "200", "300"])

    def test_times_rewritten_after_reset_are_not_protected(self):
        self.write("100")
        retention.begin(self.w)
        for f in (self.case / "100").iterdir():
            f.unlink()
        (self.case / "100").rmdir()
        retention.begin(self.w)
        self.write("100", "200", "300")
        self.assertEqual(retention.prune(self.w), ["100"])

    def test_incomplete_newest_times_do_not_push_out_restart_checkpoint(self):
        m = CaseModel()
        m.models.species = "fgm"
        m.general.fgm_solver = "simpleSprayFGMFOAM"
        m.models.dpm.enabled = True
        self.w = CaseWriter(m, self.case)
        retention.begin(self.w)
        skip = ("Ydefault.carrier",)
        self.write("0.001", "0.002", "0.003", ranks=2, spray=True, skip=skip)
        self.write("0.004", "0.005", ranks=2, skip=skip)      # enjeksiyon geçmişi yok: restart edilemez
        for r in range(2):
            (self.case / f"processor{r}/constant/polyMesh").mkdir(parents=True)
            (self.case / f"processor{r}/constant/polyMesh/boundary").write_text("x")
        before = self.w.parallel_restart_time(2)
        self.assertEqual(retention.prune(self.w), ["0.001"])
        self.assertEqual(self.w.parallel_restart_time(2), before)
        self.assertEqual(before, "0.003")
        (self.case / "processor1/0.003/U").unlink()           # tek eksiksiz kayıt kaldı: hiçbir şey silinmez
        self.assertEqual(retention.prune(self.w), [])

    def age(self, seconds, *times, ranks):
        for r in range(ranks):
            for t in times:
                for p in (self.case / f"processor{r}" / t).iterdir():
                    os.utime(p, (time.time() - seconds,) * 2)

    def test_watcher_deletes_during_run_but_not_for_a_time_being_written(self):
        """Spreyli çözücü purgeWrite'ı uygulamaz: silme koşu sürerken dışarıdan yapılır."""
        retention.begin(self.w)
        self.write("0", "100", "200", "300", ranks=2)
        self.age(60, "100", "200", ranks=2)                    # 300 henüz yazılıyor
        with retention.Watcher(self.w, interval=0.01) as watcher:
            time.sleep(0.15)
            self.assertEqual(self.times("processor0"), ["0", "100", "200", "300"])
            self.age(60, "300", ranks=2)
            self.w.m.run.retain_files = 1                      # süren koşuyu etkilemez
            end = time.time() + 5
            while not watcher.removed and time.time() < end:
                time.sleep(0.01)
        self.assertEqual(watcher.removed, ["100"])
        for r in range(2):
            self.assertEqual(self.times(f"processor{r}"), ["0", "200", "300"])

    def test_watcher_keep_all_does_nothing(self):
        self.w.m.run.retain_files = 0
        retention.begin(self.w)
        self.write("100", "200", "300")
        with retention.Watcher(self.w, interval=0.01, settle=0):
            time.sleep(0.05)
        self.assertEqual(self.times(), ["100", "200", "300"])


if __name__ == "__main__":
    unittest.main()

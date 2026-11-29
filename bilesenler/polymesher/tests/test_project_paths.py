import json, os, tempfile, unittest, hashlib
from pmgui import project_paths as pp


class TestWorkdir(unittest.TestCase):
    def setUp(self):
        self.d = tempfile.mkdtemp()
        self.a = os.path.join(self.d, "swirler.step"); self.b = os.path.join(self.d, "CRM.step")
        for p, t in ((self.a, "A"), (self.b, "B")):
            with open(p, "w") as f:
                f.write(t)

    def proj(self, geom, wd=None, marker=True):
        wd = wd or pp.default_workdir(geom)
        os.makedirs(wd, exist_ok=True)
        with open(geom, "rb") as s, open(os.path.join(wd, "geometry.step"), "wb") as d:
            d.write(s.read())
        if marker:
            pp.write_marker(wd, geom)
        return wd

    def test_empty_field_default(self):
        self.assertEqual(pp.choose_workdir(self.a, ""), (pp.default_workdir(self.a), ""))

    def test_other_geometry_gets_its_own_folder(self):  # the CRM-into-swirler case
        wd = self.proj(self.a)
        new, note = pp.choose_workdir(self.b, wd)
        self.assertEqual(new, pp.default_workdir(self.b))
        self.assertIn("başka bir geometrinin", note)

    def test_same_geometry_kept_also_after_cad_edit(self):
        wd = self.proj(self.a)
        with open(self.a, "w") as f:
            f.write("A edited")
        self.assertEqual(pp.choose_workdir(self.a, wd), (wd, ""))

    def test_old_project_without_marker_by_content(self):
        wd = self.proj(self.a, os.path.join(self.d, "custom"), marker=False)
        self.assertEqual(pp.choose_workdir(self.a, wd), (wd, ""))
        self.assertNotEqual(pp.choose_workdir(self.b, wd)[0], wd)

    def test_old_scdoc_project_by_source_checksum(self):
        wd = os.path.join(self.d, "sc"); os.makedirs(wd)
        open(os.path.join(wd, "geometry.step"), "w").write("converted")
        sha = hashlib.sha256(open(self.a, "rb").read()).hexdigest()
        json.dump({"source_sha256": sha}, open(os.path.join(wd, "geometry_scdoc.json"), "w"))
        self.assertEqual(pp.choose_workdir(self.a, wd), (wd, ""))
        self.assertNotEqual(pp.choose_workdir(self.b, wd)[0], wd)

    def test_empty_custom_folder_kept(self):
        wd = os.path.join(self.d, "bos"); os.makedirs(wd)
        self.assertEqual(pp.choose_workdir(self.b, wd), (wd, ""))

    def test_default_folder_taken_by_another_project_numbered(self):
        wd = self.proj(self.a)
        self.proj(self.a, pp.default_workdir(self.b))  # odd: B's default folder holds A
        new, _ = pp.choose_workdir(self.b, wd)
        self.assertEqual(new, pp.default_workdir(self.b) + "_2")


if __name__ == "__main__":
    unittest.main()

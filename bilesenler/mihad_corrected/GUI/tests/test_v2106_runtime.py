"""OSCAR OpenFOAM runtime selection and isolation, without launching a solver."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from foamstudio.core import detjob
from foamstudio.core.foamenv import FoamInstallation
from foamstudio.core.runner import FoamJob, FoamRunner
from foamstudio.fgmengine.windows_runtime import NativeRuntime


class VersionTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())) / "OpenFOAM-v2106"
        (self.root / "bin").mkdir(parents=True)
        (self.root / "etc").mkdir()
        for name in ("libOpenFOAM.dll", "fgmProgressSourceTest.exe"):
            (self.root / "bin" / name).write_bytes(b"MZ")
        self.bashrc = self.root / "etc/bashrc"
        self.bashrc.write_text("export WM_PROJECT_VERSION=v2106\n")
        self.worker = NativeRuntime(self.root)

    def reject(self):
        with self.assertRaises(FileNotFoundError):
            FoamInstallation.detect(self.root)
        with self.assertRaises(FileNotFoundError):
            self.worker.executable("fgmProgressSourceTest")
        with self.assertRaises(FileNotFoundError):
            self.worker.environment()

    def test_identified_only(self):
        for name in ("v2106", '"2106"', "'v2106'"):
            self.bashrc.write_text(f"export WM_PROJECT_VERSION={name} # test\n")
            self.assertEqual(FoamInstallation.detect(self.root).api, "2106")
            self.assertEqual(self.worker.environment()["WM_PROJECT_VERSION"], "v2106")
            self.assertTrue(self.worker.executable("fgmProgressSourceTest").endswith(".exe"))

    def test_no_fallback_from_folder(self):
        self.bashrc.unlink()
        self.reject()
        for text in ("", "# WM_PROJECT_VERSION=v2106", "WM_PROJECT_VERSION=v2412",
                     "WM_PROJECT_VERSION=v2106\nWM_PROJECT_VERSION=2306"):
            with self.subTest(text=text):
                self.bashrc.write_text(text)
                self.reject()

    def test_metadata_conflict(self):
        for name in ("PROVENANCE.json", "runtime-manifest.json", "BUILD_INFO.json"):
            for text in ("{", "[]", json.dumps({"openfoam": "OpenCFD v2412"})):
                with self.subTest(name=name, text=text):
                    p = self.root / name
                    p.write_text(text)
                    self.reject()
                    p.unlink()

    def test_version_changed_after_selection(self):
        inst = FoamInstallation.detect(self.root)
        self.bashrc.write_text("WM_PROJECT_VERSION=v2206")
        with self.assertRaises(FileNotFoundError):
            inst.command("blockMesh", [])
        with self.assertRaises(FileNotFoundError):
            inst.environment()

    def test_environment(self):
        base = dict(WM_PROJECT_DIR="D:/old", WM_PROJECT_VERSION="v2412", FOAM_API="2412",
                    FOAM_SITE_LIBBIN="D:/other", FOAM_SIGFPE="false", MSMPI_INC="old",
                    PATH=os.pathsep.join(["D:/old/bin", "D:/other", "D:/OpenFOAM-v2412/bin", "keep"]))
        inst = FoamInstallation.detect(self.root)
        with patch.dict(os.environ, base):
            for result in (inst.environment(), self.worker.environment()):
                self.assertEqual(result["WM_PROJECT_VERSION"], "v2106")
                self.assertEqual(result["FOAM_API"], "2106")
                self.assertEqual(result["FOAM_SIGFPE"], "false")
                self.assertNotIn("FOAM_SITE_LIBBIN", result)
                self.assertNotIn("MSMPI_INC", result)
                self.assertTrue(result["PATH"].endswith(os.pathsep + "keep"))
                for stale in ("D:/old", "D:/other", "2412"):
                    self.assertNotIn(stale, result["PATH"])

    def test_mpi_does_not_restore_inherited_keys(self):
        with patch.dict(os.environ, {"FOAM_SITE_LIBBIN": "stale"}):
            runner = FoamRunner()
            runner.case = self.root
            mpi = FoamJob("test", program="mpiexec.exe", env=self.worker.environment(),
                          inherit_environment=False)
            step, _ = runner._job_step(mpi, detjob, "main", "test")
            self.assertIn("FOAM_SITE_LIBBIN", step.env_unset)
            other = FoamJob("other", program="python.exe")
            ordinary, _ = runner._job_step(other, detjob, "main", "other")
            self.assertNotIn("FOAM_SITE_LIBBIN", ordinary.env_unset)

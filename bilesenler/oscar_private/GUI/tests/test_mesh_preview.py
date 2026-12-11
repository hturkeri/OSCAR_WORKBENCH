from pathlib import Path
import tempfile
import unittest

from foamstudio.core.mesh_preview import read_ascii_boundary


class MeshPreviewTests(unittest.TestCase):
    def test_ascii_tail_preserves_patches_with_multiline_faces(self):
        with tempfile.TemporaryDirectory() as folder:
            case = Path(folder)
            mesh = case / "constant/polyMesh"
            mesh.mkdir(parents=True)
            (mesh / "boundary").write_text(
                "2\n(\ninlet {type patch; nFaces 1; startFace 1;}\n"
                "wall {type wall; nFaces 1; startFace 2;}\n)\n"
            )
            (mesh / "faces").write_text(
                "FoamFile {format ascii; class faceList;}\n3\n(\n"
                "3(0 2 3)\n3(0 1 2)\n\n4\n(\n0\n1\n2\n3\n)\n)\n"
            )
            (mesh / "points").write_text(
                "FoamFile {format ascii; class vectorField;}\n4\n(\n"
                "(0 0 0)\n(1 0 0)\n(1 1 0)\n(0 1 0)\n)\n"
            )
            patches = read_ascii_boundary(case)
            self.assertEqual({name: data.n_cells for name, data in patches.items()},
                             {"inlet": 1, "wall": 1})
            self.assertAlmostEqual(patches["inlet"].area, 0.5)
            self.assertAlmostEqual(patches["wall"].area, 1.0)

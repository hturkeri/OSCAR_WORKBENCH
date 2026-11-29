"""STEP adlı yüzlerinin polyMesher (Gmsh) yüzlerine geometrik eşlenmesi."""
import numpy as np

from workbench.engines.step_faces import match_named_faces

STEP = """ISO-10303-21;
DATA;
#1 = CARTESIAN_POINT('',(0.,0.,0.));
#2 = DIRECTION('',(0.,0.,1.));
#3 = DIRECTION('',(1.,0.,0.));
#4 = AXIS2_PLACEMENT_3D('',#1,#2,#3);
#5 = PLANE('',#4);
#6 = CARTESIAN_POINT('',(1.,0.,0.));
#7 = VERTEX_POINT('',#6);
#8 = CIRCLE('',#4,1.);
#9 = EDGE_CURVE('',#7,#7,#8,.T.);
#10 = ORIENTED_EDGE('',*,*,#9,.T.);
#11 = EDGE_LOOP('',(#10));
#12 = FACE_BOUND('',#11,.T.);
#13 = ADVANCED_FACE('inlet',(#12),#5,.F.);
#14 = CYLINDRICAL_SURFACE('',#4,1.);
#15 = CARTESIAN_POINT('',(1.,0.,5.));
#16 = VERTEX_POINT('',#15);
#17 = CARTESIAN_POINT('',(0.,0.,5.));
#18 = AXIS2_PLACEMENT_3D('',#17,#2,#3);
#19 = CIRCLE('',#18,1.);
#20 = SURFACE_CURVE('',#19,(#18),.PCURVE_S1.);
#21 = EDGE_CURVE('',#16,#16,#20,.T.);
#22 = ORIENTED_EDGE('',*,*,#21,.T.);
#23 = EDGE_LOOP('',(#10,#22));
#24 = FACE_BOUND('',#23,.T.);
#25 = ADVANCED_FACE('yan',(#24),#14,.T.);
ENDSEC;
END-ISO-10303-21;
"""


def _mesh():
    th = np.linspace(0, 2 * np.pi, 13)[:-1]
    ring0 = np.c_[np.cos(th), np.sin(th), np.zeros_like(th)]
    ring5 = ring0 + [0, 0, 5]
    pts = np.vstack([[0, 0, 0], ring0, [0, 0, 5], ring5])
    tris, face = [], []
    for k in range(12):
        a, b = 1 + k, 1 + (k + 1) % 12
        tris.append([0, a, b]); face.append(1)                     # alt disk
        tris.append([13, 13 + a, 13 + b]); face.append(3)          # üst disk (adsız)
        tris.append([a, b, 13 + a]); face.append(2)                # silindir
    return pts, np.array(tris), np.array(face)


def test_match_plane_and_cylinder():
    pts, tris, face = _mesh()
    got, warns = match_named_faces(STEP, pts, tris, face)
    assert got == {"inlet": [1], "yan": [2]} and warns == []


def test_disk_with_only_rim_nodes_is_not_the_cylinder():
    """Windows'taki kaba görüntü üçgenlemesi: disklerin bütün düğümleri çemberde (silindirin üzerinde)."""
    th = np.linspace(0, 2 * np.pi, 13)[:-1]
    ring0 = np.c_[np.cos(th), np.sin(th), np.zeros_like(th)]
    ring5 = ring0 + [0, 0, 5]
    pts = np.vstack([ring0, ring5])
    tris, face = [], []
    for k in range(1, 11):                                   # diskler: yalnız çember düğümleriyle yelpaze
        tris.append([0, k, k + 1]); face.append(1)
        tris.append([12, 12 + k, 12 + k + 1]); face.append(3)
    for k in range(12):
        a, b = k, (k + 1) % 12
        tris.append([a, b, 12 + a]); face.append(2)
        tris.append([b, 12 + b, 12 + a]); face.append(2)
    step = STEP.replace("#25 = ADVANCED_FACE('yan'", "#25 = ADVANCED_FACE('yan'")
    got, warns = match_named_faces(step, pts, np.array(tris), np.array(face))
    assert got == {"inlet": [1], "yan": [2]}, (got, warns)

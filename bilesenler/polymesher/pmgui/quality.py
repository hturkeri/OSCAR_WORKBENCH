"""Mesh quality core: metric registry, scope-based evaluation, results, histograms and reports.

Pipeline (specification section 6): data preparation (:class:`~pmgui.quality_geometry.QualityGeometry`, built
once per mesh) -> metric evaluation (registered evaluator, chosen per cell type / face topology inside the
evaluator; unsupported types are reported N/A with the reason) -> result reporting (:class:`MetricResult`).

Usage::

    from pmgui import quality as Q
    from pmgui.meshio_poly import read_openfoam_polymesh
    mesh = read_openfoam_polymesh("run/foamCase")
    r = Q.evaluate_cells(mesh, "fluent_orthogonal_quality", Q.Scope(patches=("swirler_wall",)))
    print(r.summary()); h = r.histogram(10); ids = r.select(h.edges[0], h.edges[1])
    r.to_json("oq.json"); r.to_csv("oq.csv")

CLI: ``python -m pmgui.quality <case> [--metric id ...] [--scope patch=NAME ...] [--bins N] [--json f]
[--csv f] [--list]``

Only numpy is required.  No module-level mutable state: the registry is built once at import and is not
modified afterwards; caches live on the mesh / geometry objects.
"""
from __future__ import annotations

import csv
import io
import json
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Callable, Optional

import numpy as np

from . import quality_fluent as FL
from . import quality_issues as IS
from . import quality_openfoam as OF
from .meshio_poly import (CELL_TYPE_NAMES, FACE_TYPE_NAMES, PolyMesh, file_sha256, mesh_fingerprint,
                          read_openfoam_polymesh, HEX, TET, PRISM, PYRAMID, POLYPRISM, POLYHEDRON)
from .quality_base import EvalOutput, NA, INVALID, VALID, na_metric
from .quality_geometry import QualityGeometry

__all__ = ["MetricDefinition", "Scope", "MetricResult", "Histogram", "REGISTRY", "evaluate", "evaluate_cells",
           "evaluate_faces", "get_geometry", "list_metrics", "UI_CELL_QUALITY_MEASURES", "UI_QUALITY_MEASURE_PANEL",
           "UI_TET_SKEWNESS_METHODS", "UI_DIAGNOSTIC_ISSUES", "UI_FACE_QUALITY_MEASURES", "boundary_layer_cells",
           "UnknownMetricError", "WrongDomainError", "mesh_identity"]

# ------------------------------------------------------------------------------------------------ sources
URL_FUG_SOL = "https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/flu_ug_GridQuality.html"
URL_FUG_MESH = "https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/flu_ug/tgd_user_report.html"
URL_ICM_OQ = "https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/icm_help/iedit_fluentortho.html"
URL_ICM_SKEW = "https://ansyshelp.ansys.com/public/Views/Secured/corp/v242/en/icm_help/iedit_tgridskew.html"
URL_F63 = "https://wwwafs.portici.enea.it/project/neptunius/docs/fluent/html/ug/node167.htm"
URL_OF = "https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/primitiveMesh"
URL_OF_POLY = "https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/src/OpenFOAM/meshes/polyMesh"
URL_OF_CHECK = ("https://develop.openfoam.com/Development/openfoam/-/tree/OpenFOAM-v1912/applications/utilities/"
                "mesh/manipulation/checkMesh")
FLUENT_TRN = "ref/fluent_poly_bl3_20261118/fluent.trn (Fluent 2023 R1 hacim ağı raporu, 'cells (quality < 0.10)')"

ALL_CELLS = tuple(CELL_TYPE_NAMES)
STD_CELLS = ("tet", "pyramid", "prism", "hex")
ALL_FACES = tuple(FACE_TYPE_NAMES)


class UnknownMetricError(KeyError):
    pass


class WrongDomainError(ValueError):
    pass


@dataclass(frozen=True)
class MetricDefinition:
    """Registry record.  Exactly the fields of specification section 4.

    entity_domain: 'cell', 'face' (all faces) or 'boundary-face'.  supported_cell_types lists cell type names for
    cell metrics and face type names (tri/quad/polygon) for face metrics; an empty tuple = not implemented (N/A
    everywhere, reason in provenance['na_reason']).  thresholds = {'warn', 'fail', 'source'} (None = no
    documented limit).  provenance = {'source', 'url', 'section', 'formula', 'note', 'validation', 'na_reason'}."""
    metric_id: str
    display_name: str
    family: str
    definition_version: str
    entity_domain: str
    supported_cell_types: tuple
    units: str
    theoretical_range: tuple
    good_direction: str
    thresholds: dict
    evaluator: Callable
    provenance: dict

    @property
    def implemented(self):
        return bool(self.supported_cell_types)

    def describe(self):
        d = {k: getattr(self, k) for k in ("metric_id", "display_name", "family", "definition_version",
                                           "entity_domain", "supported_cell_types", "units", "theoretical_range",
                                           "good_direction", "thresholds", "provenance")}
        d["implemented"] = self.implemented
        d["theoretical_range"] = [_jsonnum(x) for x in self.theoretical_range]
        return d


def _jsonnum(x):
    if x is None:
        return None
    x = float(x)
    if np.isinf(x):
        return "inf" if x > 0 else "-inf"
    return x


INF = float("inf")


def _m(metric_id, display_name, family, version, domain, types, units, rng, good, thresholds, evaluator, **prov):
    return MetricDefinition(metric_id, display_name, family, version, domain, tuple(types), units, tuple(rng), good,
                            dict(thresholds), evaluator, dict(prov))


def _thr(warn=None, fail=None, source=""):
    return {"warn": warn, "fail": fail, "source": source}


def _oq_eval(which):
    def ev(mesh, geom, **opt):
        return FL.OrthogonalQualityEvaluator(mesh, geom, centroid=opt.get("centroid", "volume"),
                                             boundary=opt.get("boundary", "face_vector"),
                                             tet_method=opt.get("tet_method", "equivolume")).output(which)
    return ev


NA_ICEM = ("ICEM CFD Quality, ICEM'e özgü determinant / max orthogls / max warpgls bileşenlerinin birleşimidir; "
           "bu bileşenlerin formülleri Fluent kılavuzu metninde yok (yalnız aralık 0-2 ve tür bazlı bileşen adları) "
           "ve çokyüzlü hücre için tanım yok. Belgelenmiş tanım olmadan uygulanmadı.")
NA_AR_MESHING = ("Fluent Meshing 'Aspect Ratio' her eleman türü için ayrı tanımlanır (tri, tet, quad, hex) fakat "
                 "tür bazlı formüller yalnız denklem görsellerinde; metin yalnız 'en uzun / en kısa kenar' der. Bu "
                 "genel ifade Edge Ratio ile aynı formül olur; iki farklı ada aynı formülü bağlamamak için N/A. "
                 "Çokyüzlü hücre için tanım yok. Belgelenmiş alternatif: 'FLUENT Aspect Ratio'.")
NA_WARP = ("Warp (Eq. 6-4) yalnız dörtgenler için; denklem yalnız görsel olarak yayınlanmış (simgeler: en iyi "
           "düzlemden sapma ve kenar orta noktalarını birleştiren doğru parçalarının uzunlukları) ve birleşim "
           "biçimi metinden çıkarılamıyor. Tahmin edilmiş formül Fluent Warp olarak sunulmadı. Düzlemsellik için "
           "OpenFOAM 'of_face_flatness' kullanılabilir.")
NA_ENH = ("Enhanced Orthogonal Quality: kılavuz yalnız üç bileşeni (yüz ortogonalliği, yerel kenar şekli, yüz "
          "normallerinin değişimi) sayar ve aralığı negatif değerleri de içerir; birleşim formülü yayınlanmamış. "
          "Standart OQ'nun yeniden adlandırılması değildir; uygulanmadı.")
NA_SURF = ("Yüzey ağı kesişim/yakınlık kontrolü: üçgen-üçgen kesişim ve mesafe sorguları için uzamsal arama "
           "yapısı gerekir; bu modülde doğrulanmış bir uygulama yok.")


def _build_registry():
    R = []
    # ------------------------------------------------------------------ OpenFOAM family
    of_v = "openfoam-v1912"
    R.append(_m("of_non_orthogonality", "Yüz ortogonal olmama açısı (non-orthogonality)", "openfoam", of_v, "face",
                ALL_FACES, "deg", (0, 180), "low",
                _thr(70.0, 90.0, "OpenFOAM primitiveMesh::nonOrthThreshold_=70 (severe), >90 hata; ürün hedefi <=70 "
                     "(foammesher/core/quality_targets.py QUALITY)"),
                OF.non_orthogonality, source="OpenFOAM v1912", url=URL_OF,
                section="primitiveMeshTools::faceOrthogonality, polyMeshTools::faceOrthogonality, "
                        "polyMeshCheck::checkFaceOrthogonality",
                formula="theta = acos( d.S / (|d||S|) ), d = C_N - C_P (cyclic: dönüştürülmüş komşu merkezi). "
                        "checkMesh ortalaması = acos(mean cos) (internal+master yüzler, sınır yüzleri cos=1).",
                note="Sınır (coupled olmayan) yüzleri N/A. aggregates['checkmesh_average_deg'] checkMesh ile aynı.",
                validation="fixture + OpenFOAM checkMesh (max, ortalama, hücre alanı nonOrthoAngle)"))
    R.append(_m("of_cell_non_orthogonality", "Hücre maks. ortogonal olmama açısı (cell non-orthogonality)", "openfoam",
                of_v, "cell", ALL_CELLS, "deg", (0, 180), "low", _thr(70.0, 90.0, "of_non_orthogonality ile aynı"),
                OF.cell_non_orthogonality, source="OpenFOAM v1912 checkMesh -writeFields", url=URL_OF_CHECK,
                section="writeFields.C nonOrthoAngle (maxFaceToCell)",
                formula="hücrenin tüm yüzleri üzerinden maks(theta); sınır yüzü 0", validation="OpenFOAM alan karşılaştırması"))
    R.append(_m("of_skewness", "Yüz çarpıklığı (OpenFOAM skewness)", "openfoam", of_v, "face", ALL_FACES, "-",
                (0, INF), "low", _thr(None, 4.0, "OpenFOAM primitiveMesh::skewThreshold_=4; ürün hedefi <=4"),
                OF.skewness, source="OpenFOAM v1912", url=URL_OF,
                section="primitiveMeshTools::faceSkewness / boundaryFaceSkewness, polyMeshTools::faceSkewness",
                formula="|sv|/fd; sv = Cpf - (S.Cpf/S.d) d; fd = max(0.2|d| (sınırda 0.4|d|, d = n(n.Cpf)), "
                        "max_v |svHat.(x_v - x_f)|)",
                note="Fluent 0-1 skewness ölçeğiyle karıştırılmamalı.",
                validation="fixture + OpenFOAM checkMesh (max, hücre alanı skewness)"))
    R.append(_m("of_cell_skewness", "Hücre maks. OpenFOAM çarpıklığı", "openfoam", of_v, "cell", ALL_CELLS, "-",
                (0, INF), "low", _thr(None, 4.0, "of_skewness ile aynı"), OF.cell_skewness,
                source="OpenFOAM v1912 checkMesh -writeFields", url=URL_OF_CHECK, section="writeFields.C skewness",
                formula="hücrenin tüm yüzleri üzerinden maks(skewness)", validation="OpenFOAM alan karşılaştırması"))
    R.append(_m("cell_volume", "Hücre hacmi (cell volume) [Fluent 'Volume']", "geometry", of_v, "cell", ALL_CELLS,
                "uzunluk^3", (0, INF), "high", _thr(None, 0.0, "hacim <= 0 geçersiz (OpenFOAM checkCellVolumes)"),
                OF.cell_volume, source="OpenFOAM v1912 primitiveMeshCellCentresAndVols", url=URL_OF,
                section="primitiveMeshCellCentresAndVols.C; Fluent Diagnostics 'Volume' ölçüsü aynı büyüklüktür",
                formula="V = sum_f S_f.(x_f - C_est)/3 (yüz-piramit ayrışımı)",
                validation="fixture + OpenFOAM checkMesh (min/max/toplam, hücre alanı cellVolume)"))
    R.append(_m("face_area", "Yüz alanı (face area)", "geometry", of_v, "face", ALL_FACES, "uzunluk^2", (0, INF),
                "high", _thr(None, 0.0, "alan 0 dejenere"), OF.face_area, source="OpenFOAM v1912", url=URL_OF,
                section="primitiveMeshFaceCentresAndAreas.C", formula="|S_f|, S_f = 1/2 sum (p_i+1 - p_i) x (c_est - p_i)",
                validation="fixture + OpenFOAM checkMesh (min/max)"))
    R.append(_m("of_face_flatness", "Yüz düzlemselliği (face flatness)", "openfoam", of_v, "face", ALL_FACES, "-",
                (0, 1), "high", _thr(0.8, None, "OpenFOAM checkFaceFlatness warnFlatness=0.8"), OF.face_flatness,
                source="OpenFOAM v1912", url=URL_OF, section="primitiveMeshTools::faceFlatness",
                formula="|S_f| / sum |tri(p_i, p_i+1, x_f)|; üçgen = 1",
                validation="fixture + OpenFOAM checkMesh (min, ortalama, <0.8 sayısı)"))
    R.append(_m("of_face_concavity", "Yüz içbükeyliği (face concavity, maks sin)", "openfoam", of_v, "face",
                ALL_FACES, "-", (0, 1), "low", _thr(None, 1e-15, "OpenFOAM checkFaceAngles (maxDeg=10): > SMALL"),
                OF.face_concavity, source="OpenFOAM v1912", url=URL_OF, section="primitiveMeshTools::faceConcavity",
                formula="içbükey köşelerde maks |e_prev x e_next| (|.| >= sin10)",
                validation="OpenFOAM checkMesh (sayı, maks açı)"))
    R.append(_m("of_cell_determinant", "Hücre determinantı (cell determinant)", "openfoam", of_v, "cell", ALL_CELLS,
                "-", (0, INF), "high", _thr(None, 0.001, "OpenFOAM checkCellDeterminant minDet=0.001"),
                OF.cell_determinant, source="OpenFOAM v1912", url=URL_OF, section="primitiveMeshTools::cellDeterminant",
                formula="|det( sum_f (S_f/Abar)(S_f/Abar) )| / 8, yalnız iç ve coupled yüzler (iç küp = 1)",
                note="1/8 normu checkMesh v1912 çıktısıyla (cellDeterminant alanı) doğrulandı.",
                validation="fixture + OpenFOAM checkMesh (min, ortalama, hücre alanı)"))
    R.append(_m("of_face_weight", "Yüz enterpolasyon ağırlığı (face weight)", "openfoam", of_v, "face", ALL_FACES,
                "-", (0, 0.5), "high", _thr(None, 0.05, "OpenFOAM checkFaceWeight minWeight=0.05"), OF.face_weight,
                source="OpenFOAM v1912", url=URL_OF_POLY, section="polyMeshTools::faceWeights",
                formula="min(dN,dP)/(dN+dP), dP = |S.(x_f-C_P)|, dN = |S.(C_N-x_f)|",
                validation="OpenFOAM checkMesh (min, ortalama, <0.05 sayısı, hücre alanı)"))
    R.append(_m("of_volume_ratio", "Komşu hacim oranı (volume ratio)", "openfoam", of_v, "face", ALL_FACES, "-",
                (0, 1), "high", _thr(None, 0.01, "OpenFOAM checkVolRatio minRatio=0.01"), OF.volume_ratio,
                source="OpenFOAM v1912", url=URL_OF_POLY, section="polyMeshTools::volRatio",
                formula="min(V_P,V_N)/max(V_P,V_N)", validation="OpenFOAM checkMesh (min, ortalama, hücre alanı)"))
    R.append(_m("of_aspect_ratio", "En-boy oranı (OpenFOAM aspect ratio)", "openfoam", of_v, "cell", ALL_CELLS, "-",
                (1, INF), "low", _thr(None, 1000.0, "OpenFOAM primitiveMesh::aspectThreshold_=1000"), OF.aspect_ratio,
                source="OpenFOAM v1912", url=URL_OF, section="primitiveMeshTools::cellClosedness",
                formula="max( max_k Sk/min_k Sk, (1/6) sum_k Sk / V^(2/3) ), Sk = sum_f |S_f,k|",
                validation="fixture + OpenFOAM checkMesh (maks, hücre alanı)"))
    R.append(_m("of_cell_openness", "Hücre açıklığı (cell openness)", "openfoam", of_v, "cell", ALL_CELLS, "-",
                (0, 1), "low", _thr(None, 1e-6, "OpenFOAM primitiveMesh::closedThreshold_=1e-6"), OF.cell_openness,
                source="OpenFOAM v1912", url=URL_OF, section="primitiveMeshTools::cellClosedness",
                formula="max_k |sum_f ±S_f,k| / sum_f |S_f,k|", validation="OpenFOAM checkMesh (maks)"))
    R.append(_m("of_face_pyramids", "Yüz piramit hacmi (min, yönlü)", "openfoam", of_v, "face", ALL_FACES,
                "uzunluk^3", (-INF, INF), "high", _thr(None, 0.0, "OpenFOAM checkFacePyramids: negatif hacim hata"),
                OF.face_pyramids, source="OpenFOAM v1912", url=URL_OF, section="primitiveMeshCheck::checkFacePyramids",
                formula="min( S.(x_f-C_P)/3, S.(C_N-x_f)/3 )", validation="fixture (ters hücre) + OpenFOAM checkMesh"))
    R.append(_m("of_face_tets", "Yüz-tet ayrışımı kalitesi (face tets)", "openfoam", of_v, "face", ALL_FACES, "-",
                (-INF, INF), "high", _thr(None, 1e-15, "OpenFOAM polyMeshTetDecomposition::minTetQuality=1e-15"),
                OF.face_tets, source="OpenFOAM v1912", url=URL_OF_POLY,
                section="polyMeshTetDecomposition::checkFaceTets + findSharedBasePoint",
                formula="min( yüz merkezi ayrışımı tet kalitesi (p_i, p_i+1, x_f, C), en iyi taban noktası fan "
                        "tetlerinin min kalitesi ); quality = V/(8/(9√3) R^3), pozitif = geçerli",
                validation="OpenFOAM checkMesh (hatalı yüz sayısı)"))
    R.append(_m("of_concave_cells", "İçbükey hücre bayrağı (concave cell)", "openfoam", of_v, "cell", ALL_CELLS, "-",
                (0, 1), "low", _thr(None, 0.5, "OpenFOAM checkConcaveCells (planarCosAngle=1e-6)"), OF.concave_cells,
                source="OpenFOAM v1912", url=URL_OF, section="primitiveMeshCheck::checkConcaveCells",
                formula="1: bir başka yüz merkezi bir yüzün düzleminin dış tarafında veya üzerinde",
                validation="OpenFOAM checkMesh (sayı)"))
    # ------------------------------------------------------------------ Fluent family
    fl_v = "fluent-2024R2-ug-text-v1"
    R.append(_m("fluent_orthogonal_quality", "Ortogonal kalite (Orthogonal Quality)", "fluent-orthogonal",
                FL.OrthogonalQualityEvaluator.definition_version, "cell", ALL_CELLS, "-", (-1, 1), "high",
                _thr(0.25, 0.1, "Fluent UG 2024R2 6.3.3.4 bantları (0-0.25 bad/sliver); Fluent 2023R1 hacim raporu "
                     "'cells (quality < 0.10)'"),
                _oq_eval("oq"), source="ANSYS Fluent User's Guide 2024 R2 6.2.2 + 6.3.3.4; ICEM CFD help 'Orthogonal Quality'",
                url=URL_FUG_SOL, url2=URL_FUG_MESH, url3=URL_ICM_OQ,
                section="6.2.2 Mesh Quality; 6.3.3.4 Quality Measure (Inverse Orthogonal Quality, Ortho Skew)",
                formula="orth = min_i min(A_i.f_i/(|A_i||f_i|), A_i.c_i/(|A_i||c_i|)) (sınır yüzünde c_i yok); "
                        "tet/prizma/piramit: OQ = min(orth, 1 - skewness); hex/çokyüzlü: OQ = orth",
                note="Aralık -1..1, 0-1'e kırpılmaz. cos(açı) tüm türler için OQ olarak kullanılmaz: tür bazlı kural.",
                validation="fixture + Fluent canlı gözlem (swirler_poly_bl3.msh.h5)"))
    R.append(_m("fluent_inverse_orthogonal_quality", "Ters ortogonal kalite (Inverse Orthogonal Quality)",
                "fluent-orthogonal", FL.OrthogonalQualityEvaluator.definition_version, "cell", ALL_CELLS, "-", (0, 2),
                "low", _thr(0.75, 0.9, "OQ eşiklerinin tümleyeni (1-OQ), Fluent UG 6.3.3.4"), _oq_eval("ioq"),
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH, section="Inverse Orthogonal Quality",
                formula="IOQ = 1 - OQ (tet/prizma/piramit: max(skewness, 1 - orth); hex/çokyüzlü: 1 - orth)",
                validation="fixture"))
    R.append(_m("fluent_ortho_skew", "Orto çarpıklık (Ortho Skew)", "fluent-orthogonal",
                FL.OrthogonalQualityEvaluator.definition_version, "cell", ALL_CELLS, "-", (0, 2), "low",
                _thr(0.75, 0.9, "Fluent skewness bantları (6.3.3.4)"), _oq_eval("orthoskew"),
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH, section="Ortho Skew, Eqs. 6-5, 6-6",
                formula="max_i max(1 - cos(A_i,f_i), 1 - cos(A_i,c_i)) (sınırda c_i yok); piramit: max(skewness, .)",
                note="Hex/çokyüzlüde belgelenmiş olarak IOQ ile sayısal eşittir; tet/prizmada skewness terimi yoktur.",
                validation="fixture"))
    R.append(_m("fluent_skewness", "Çarpıklık (Fluent Skewness)", "fluent-skewness", fl_v, "cell", STD_CELLS, "-",
                (0, 1), "low", _thr(0.75, 0.9, "Fluent UG 6.3.3.4 bantları (0.75-0.9 poor, 0.9-1 bad)"),
                FL.fluent_skewness, source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH,
                section="Skewness (Eq. 6-1 tet varsayılanı, Eq. 6-2 diğerleri)",
                formula="tet: (V_opt - V)/V_opt (seçenek: equiangle); piramit/prizma/hex: maks yüz eşaçı skewness",
                note="Seçenek tet_method='equivolume'|'equiangle' (Tet Skewness Method). Çokyüzlü N/A.",
                validation="fixture"))
    R.append(_m("fluent_equivolume_skewness", "Eşhacim sapması (Equilateral Volume Deviation)", "fluent-skewness",
                fl_v, "cell", ("tet",), "-", (0, 1), "low", _thr(0.75, 0.9, "Fluent UG 6.3.3.4 bantları"),
                FL.equivolume_skewness, source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH,
                section="Equilateral-Volume-Based Skewness (Eq. 6-1)",
                formula="(V_opt - V)/V_opt, V_opt = 8√3 R^3/27 (aynı çevrel yarıçaplı eşkenar tet)", validation="fixture"))
    R.append(_m("fluent_equiangle_skewness", "Normalize eşaçı sapması (Normalized Equiangle Deviation)",
                "fluent-skewness", fl_v, "cell", STD_CELLS, "-", (0, 1), "low",
                _thr(0.75, 0.9, "Fluent UG 6.3.3.4 bantları"), FL.equiangle_skewness,
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH, url2=URL_ICM_SKEW,
                section="Normalized Equiangle Skewness (Eq. 6-2)",
                formula="max((θmax-θe)/(180-θe), (θe-θmin)/θe), θe=60 (üçgen), 90 (dörtgen); hücre: yüzlerin maks.",
                validation="fixture"))
    R.append(_m("fluent_face_skewness", "Yüz çarpıklığı (Fluent face skewness)", "fluent-skewness", fl_v, "face",
                ("tri", "quad"), "-", (0, 1), "low", _thr(0.75, 0.9, "Fluent UG 6.3.3.4 bantları"),
                FL.face_equiangle_skewness, source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH,
                section="Normalized Equiangle Skewness (Eq. 6-2), yüzler", formula="Eq. 6-2, θe=60/90; çokgen N/A",
                validation="fixture"))
    R.append(_m("fluent_face_orthogonal_quality", "Yüz ortogonal kalitesi (surface Orthogonal Quality)",
                "fluent-orthogonal", fl_v, "face", ALL_FACES, "-", (-1, 1), "high",
                _thr(0.25, 0.1, "hücre OQ bantlarıyla aynı (Fluent UG 6.3.3.4)"), FL.face_orthogonal_quality,
                source="ICEM CFD help 'Orthogonal Quality' (2D/yüzey), Fluent UG 6.3.3.4 Fig. 6.21", url=URL_ICM_OQ,
                section="2D surface meshes: edge normal A_i, face centroid -> edge centroid e_i",
                formula="min_i A_i.e_i/(|A_i||e_i|), A_i = kenar x yüz normali (düzlem içi dış normal)",
                validation="fixture"))
    R.append(_m("fluent_aspect_ratio", "Fluent en-boy oranı (FLUENT Aspect Ratio)", "fluent", fl_v, "cell", ALL_CELLS,
                "-", (1, INF), "low", _thr(35.0, None, "Fluent 6.3 UG 6.2.2: enerji çözümünde < 35:1 önerisi"),
                FL.fluent_aspect_ratio, source="ANSYS Fluent User's Guide 2024 R2 6.2.2 ve 6.3.3.4 (Fig. 6.22)",
                url=URL_FUG_SOL, url2=URL_FUG_MESH,
                section="Aspect ratio (solution mode) / Fluent Aspect Ratio (meshing mode)",
                formula="max/min { |n_f.(x_f - C)| } ∪ { |x_v - C| }; birim küp 0.866/0.5 = 1.732",
                validation="fixture (birim küp = √3)"))
    R.append(_m("fluent_aspect_ratio_meshing", "En-boy oranı (Fluent Meshing Aspect Ratio)", "fluent", fl_v, "cell", (),
                "-", (1, INF), "low", _thr(), na_metric("cell", "not_documented", NA_AR_MESHING),
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH, section="Aspect Ratio",
                na_reason=NA_AR_MESHING, validation="none"))
    R.append(_m("fluent_edge_ratio", "Kenar oranı (Edge Ratio)", "fluent", fl_v, "cell", ALL_CELLS, "-", (1, INF),
                "low", _thr(), FL.edge_ratio, source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH,
                section="Edge Ratio", formula="en uzun kenar / en kısa kenar (hücrenin tüm yüz kenarları)",
                validation="fixture"))
    R.append(_m("fluent_face_edge_ratio", "Yüz kenar oranı (face Edge Ratio)", "fluent", fl_v, "face", ALL_FACES, "-",
                (1, INF), "low", _thr(), FL.face_edge_ratio, source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4",
                url=URL_FUG_MESH, section="Edge Ratio", formula="en uzun / en kısa kenar", validation="fixture"))
    R.append(_m("fluent_size_change", "Boyut değişimi (Size Change)", "fluent", fl_v + "+pm-reduction", "cell",
                ALL_CELLS, "-", (1, INF), "low", _thr(), FL.size_change,
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH, section="Size Change",
                formula="maks_n max(V_n/V, V/V_n) (yüz komşuları)",
                note="Kılavuz hücre hacminin her komşuya oranını tanımlar; hücre başına indirgeme (simetrik maks, >= 1) "
                     "bu ürünün seçimidir ve Fluent ile birebir aynı olduğu doğrulanmadı.",
                validation="fixture (BL büyüme oranı)"))
    R.append(_m("fluent_face_size_change", "Yüz boyut değişimi (surface Size Change)", "fluent", fl_v + "+pm-reduction",
                "boundary-face", ALL_FACES, "-", (1, INF), "low", _thr(), FL.face_size_change,
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH, section="Size Change",
                formula="maks_n max(A_n/A, A/A_n), kenar komşusu sınır yüzleri", note="indirgeme ürün seçimi",
                validation="fixture"))
    R.append(_m("fluent_squish", "Hücre squish indeksi (cell squish)", "fluent", fl_v, "cell", ALL_CELLS, "-",
                (0, 2), "low", _thr(None, 0.99, "Fluent 6.3 UG 6.2.2: maks. hücre squish < 0.99"), FL.squish,
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4 (Eq. 6-3) ve Fluent 6.3 UG 6.2.2", url=URL_FUG_MESH,
                url2=URL_F63, section="Squish",
                formula="maks_i (1 - A_i.f_i/(|A_i||f_i|))",
                note="Vektörler (yüz birim alan vektörü, hücre->yüz merkezi) metinde; '1 - cos' biçimi Fluent 6.3 "
                     "metninden ('1'e yakın = en kötü') ve Ortho Skew tanımından çıkarıldı (Eq. 6-3 görseli alınamadı).",
                validation="fixture"))
    R.append(_m("fluent_face_squish", "Yüz squish indeksi (face squish)", "fluent", fl_v, "face", ALL_FACES, "-",
                (0, 2), "low", _thr(None, 0.99, "Fluent 6.3 UG 6.2.2"), FL.face_squish,
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4 (Eq. 6-3)", url=URL_FUG_MESH, url2=URL_F63,
                section="Squish (face)", formula="1 - A.c/(|A||c|), c = komşu hücre merkezleri arası",
                note="squish ile aynı biçim varsayımı", validation="fixture"))
    R.append(_m("fluent_warp", "Çarpılma (Warp)", "fluent", fl_v, "face", (), "-", (0, 1), "low", _thr(),
                na_metric("face", "not_documented", NA_WARP), source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4",
                url=URL_FUG_MESH, section="Warp (Eq. 6-4)", na_reason=NA_WARP, validation="none"))
    R.append(_m("fluent_dihedral_angle", "Dihedral açı (Dihedral Angle)", "fluent", fl_v, "boundary-face", ALL_FACES,
                "deg", (0, 180), "low", _thr(), FL.dihedral_angle, source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4",
                url=URL_FUG_MESH, section="Dihedral Angle",
                formula="yüz başına maks açı(n_f, n_g), g = kenar komşusu sınır yüzleri",
                note="'Komşu yüz' kenar paylaşan sınır yüzü olarak yorumlandı (tüm zone'lar).", validation="fixture"))
    R.append(_m("fluent_icemcfd_quality", "ICEM CFD kalitesi (ICEMCFD Quality)", "fluent", fl_v, "cell", (), "-",
                (0, 2), "low", _thr(), na_metric("cell", "not_documented", NA_ICEM),
                source="ANSYS Fluent User's Guide 2024 R2 6.3.3.4", url=URL_FUG_MESH, section="ICEM CFD Quality",
                na_reason=NA_ICEM, validation="none"))
    R.append(_m("fluent_enhanced_orthogonal_quality", "Gelişmiş ortogonal kalite (Enhanced Orthogonal Quality)",
                "fluent-orthogonal", fl_v, "cell", (), "-", (-INF, 1), "high", _thr(),
                na_metric("cell", "not_documented", NA_ENH), source="ANSYS Fluent User's Guide 2024 R2 6.2.2 / 6.3.3.4",
                url=URL_FUG_SOL, section="enhanced-orthogonal-quality", na_reason=NA_ENH, validation="none"))
    # ------------------------------------------------------------------ issues
    is_v = "pm-issue-v1"
    R.append(_m("issue_free_faces", "Serbest yüzler (Free Faces)", "issue", is_v, "boundary-face", ALL_FACES,
                "kenar sayısı", (0, INF), "low", _thr(None, 0.5, "kapalı yüzeyde serbest kenar olmamalı"),
                IS.free_faces, source="kapalı sınır yüzeyi topolojisi", url="", section="Diagnostics: Free Faces",
                formula="yalnız 1 sınır yüzünce kullanılan kenar sayısı", validation="fixture"))
    R.append(_m("issue_multi_faces", "Çoklu bağlı yüzler (Multi Faces)", "issue", is_v, "boundary-face", ALL_FACES,
                "kenar sayısı", (0, INF), "low", _thr(None, 0.5, "manifold yüzeyde kenar en çok 2 yüzce paylaşılır"),
                IS.multi_faces, source="kapalı sınır yüzeyi topolojisi", url="", section="Diagnostics: Multi Faces",
                formula="> 2 sınır yüzünce paylaşılan kenar sayısı", validation="fixture"))
    R.append(_m("issue_invalid_normals", "Geçersiz normaller (Invalid Normals)", "issue", is_v, "boundary-face",
                ALL_FACES, "bayrak", (0, 1), "low", _thr(None, 0.5, "sınır normali alan dışına bakmalı"),
                IS.invalid_normals, source="OpenFOAM yönelim kuralı (normal owner dışına)", url=URL_OF,
                section="Diagnostics: Invalid Normals", formula="S.(x_f - C_P) <= 0", validation="fixture"))
    R.append(_m("issue_isolated_cells", "Yalıtılmış hücreler (Isolated Cells)", "issue", is_v, "cell", ALL_CELLS,
                "bayrak", (0, 1), "low", _thr(None, 0.5, "her hücrenin en az bir yüz komşusu olmalı"),
                IS.isolated_cells, source="hücre-yüz bağlantısı", url="", section="Diagnostics: Isolated Cells",
                formula="iç/cyclic yüzü olmayan hücre; aggregates['regions'] = bağlı bölge sayısı", validation="fixture"))
    R.append(_m("issue_domain_extents", "Alan sınırları (Domain Extents)", "issue", is_v, "cell", ALL_CELLS, "-",
                (0, 0), "low", _thr(), IS.domain_extents, source="nokta koordinatları", url="",
                section="Diagnostics: Domain Extents", formula="kullanılan noktaların sınır kutusu (aggregates)",
                validation="OpenFOAM checkMesh bounding box"))
    for mid, name in (("issue_self_intersections", "Öz kesişimler (Self Intersections)"),
                      ("issue_self_proximity", "Öz yakınlık (Self Proximity)"),
                      ("issue_point_contacts", "Nokta temasları (Point Contacts)")):
        R.append(_m(mid, name, "issue", is_v, "boundary-face", (), "-", (0, INF), "low", _thr(),
                    na_metric("face", "not_implemented", NA_SURF), source="Fluent Meshing Diagnostics Tools", url="",
                    section="Diagnostics: " + name, na_reason=NA_SURF, validation="none"))
    reg = {}
    for d in R:
        assert d.metric_id not in reg, d.metric_id
        reg[d.metric_id] = d
    return reg


REGISTRY = _build_registry()

# UI name -> metric id (Fluent 2023 R1 live lists, specification section 4)
UI_CELL_QUALITY_MEASURES = (("Orthogonal", "fluent_orthogonal_quality"), ("Skewness", "fluent_skewness"),
                            ("Volume", "cell_volume"), ("Size Change", "fluent_size_change"),
                            ("Aspect Ratio", "fluent_aspect_ratio_meshing"), ("ICEMCFD", "fluent_icemcfd_quality"))
UI_QUALITY_MEASURE_PANEL = (("Orthogonal Quality", "fluent_orthogonal_quality"), ("Skewness", "fluent_skewness"),
                            ("Size Change", "fluent_size_change"), ("Edge Ratio", "fluent_edge_ratio"),
                            ("Aspect Ratio", "fluent_aspect_ratio_meshing"), ("Squish", "fluent_squish"),
                            ("Warp", "fluent_warp"), ("Dihedral Angle", "fluent_dihedral_angle"),
                            ("ICEMCFD Quality", "fluent_icemcfd_quality"), ("Ortho Skew", "fluent_ortho_skew"),
                            ("FLUENT Aspect Ratio", "fluent_aspect_ratio"),
                            ("Inverse Orthogonal Quality", "fluent_inverse_orthogonal_quality"))
UI_TET_SKEWNESS_METHODS = (("Equilateral Volume Deviation", "fluent_equivolume_skewness", "equivolume"),
                           ("Normalized Equiangle Deviation", "fluent_equiangle_skewness", "equiangle"))
UI_FACE_QUALITY_MEASURES = (("Orthogonal Quality", "fluent_face_orthogonal_quality"),
                            ("Skewness", "fluent_face_skewness"), ("Size Change", "fluent_face_size_change"),
                            ("Edge Ratio", "fluent_face_edge_ratio"), ("Squish", "fluent_face_squish"),
                            ("Warp", "fluent_warp"), ("Dihedral Angle", "fluent_dihedral_angle"),
                            ("Area", "face_area"))
UI_DIAGNOSTIC_ISSUES = (("Face Quality", None), ("Free Faces", "issue_free_faces"), ("Multi Faces", "issue_multi_faces"),
                        ("Self Intersections", "issue_self_intersections"), ("Self Proximity", "issue_self_proximity"),
                        ("Point Contacts", "issue_point_contacts"), ("Invalid Normals", "issue_invalid_normals"),
                        ("Cell Quality", None), ("Isolated Cells", "issue_isolated_cells"),
                        ("Domain Extents", "issue_domain_extents"))
DEFAULT_METRICS = ("of_non_orthogonality", "of_skewness", "cell_volume", "of_aspect_ratio", "of_face_weight",
                   "of_volume_ratio", "of_cell_determinant", "fluent_orthogonal_quality", "fluent_aspect_ratio",
                   "fluent_skewness")


def list_metrics(domain=None, family=None, implemented=None):
    out = []
    for d in REGISTRY.values():
        if domain and not (d.entity_domain == domain or (domain == "face" and d.entity_domain == "boundary-face")):
            continue
        if family and not d.family.startswith(family):
            continue
        if implemented is not None and d.implemented != implemented:
            continue
        out.append(d)
    return out


# ================================================================================================= geometry access
_GEOM_LOCK = threading.Lock()  # guards creation of the per-mesh geometry attribute (not global data)


def get_geometry(mesh) -> QualityGeometry:
    """The QualityGeometry of a mesh (built on first use, then cached on the mesh object)."""
    if isinstance(mesh, QualityGeometry):
        return mesh
    g = mesh.__dict__.get("_quality_geometry")
    if g is None:
        with _GEOM_LOCK:
            g = mesh.__dict__.get("_quality_geometry")
            if g is None:
                g = QualityGeometry(mesh)
                mesh.__dict__["_quality_geometry"] = g
    return g


def mesh_identity(mesh: PolyMesh):
    """{'fingerprint', 'fingerprint_definition', 'source'}: polyMesh -> mesh_fingerprint(dir); Fluent file ->
    sha256 of the file; in-memory mesh -> sha256 of the array bytes."""
    ident = mesh.__dict__.get("_quality_identity")
    if ident:
        return ident
    if mesh.polymesh_dir:
        fp, how = mesh_fingerprint(mesh.polymesh_dir), "sha256(points|faces|owner|neighbour|boundary)"
    elif mesh.source and mesh.source.endswith(".h5"):
        fp, how = file_sha256(mesh.source), "sha256(file)"
    else:
        import hashlib
        h = hashlib.sha256()
        for a in (mesh.points, mesh.face_offsets, mesh.face_nodes, mesh.owner, mesh.neighbour):
            h.update(np.ascontiguousarray(a).tobytes())
        fp, how = h.hexdigest(), "sha256(in-memory arrays)"
    ident = {"fingerprint": fp, "fingerprint_definition": how, "source": mesh.source}
    mesh.__dict__["_quality_identity"] = ident
    return ident


# ================================================================================================= scope
@dataclass(frozen=True)
class Scope:
    """Entity selection.  All given criteria are intersected.

    patches          face metrics: faces of these patches ('internal' = the internal faces);
                     cell metrics: cells adjacent to (owning a face of) these patches.
    cell_types       cell type names (cell metrics: the cell's type; face metrics: faces of such cells).
    ids              explicit entity ids (cell ids / face ids of the metric's domain).
    boundary_layer   patch names: the prismatic boundary-layer cells grown from these patches (cell metrics;
                     face metrics: faces of those cells), see boundary_layer_cells().
    predicate        callable(mesh, geom, ids) -> bool mask over ids.
    label            free text for reports."""
    patches: tuple = ()
    cell_types: tuple = ()
    ids: Optional[tuple] = None
    boundary_layer: tuple = ()
    predicate: Optional[Callable] = None
    label: str = ""

    def describe(self):
        parts = []
        if self.label:
            parts.append(self.label)
        if self.patches:
            parts.append("patch=" + ",".join(self.patches))
        if self.cell_types:
            parts.append("tür=" + ",".join(self.cell_types))
        if self.ids is not None:
            parts.append(f"ids({len(self.ids)})")
        if self.boundary_layer:
            parts.append("BL(" + ",".join(self.boundary_layer) + ")")
        if self.predicate is not None:
            parts.append("predicate=" + getattr(self.predicate, "__name__", "fn"))
        return "; ".join(parts) if parts else "tümü (all)"

    def select(self, mesh, geom, domain):
        n = mesh.n_cells if domain == "cell" else mesh.n_faces
        mask = np.ones(n, bool)
        if domain == "boundary-face":
            mask[:mesh.n_internal] = False
        if self.patches:
            if domain == "cell":
                cm = np.zeros(n, bool)
                for p in self.patches:
                    pt = mesh.patches[mesh.patch_index(p)]
                    cm[mesh.owner[pt.start:pt.stop]] = True
                mask &= cm
            else:
                fm = np.zeros(n, bool)
                for p in self.patches:
                    if p == "internal":
                        fm[:mesh.n_internal] = True
                    else:
                        pt = mesh.patches[mesh.patch_index(p)]
                        fm[pt.start:pt.stop] = True
                mask &= fm
        if self.cell_types:
            bad = [t for t in self.cell_types if t not in CELL_TYPE_NAMES]
            if bad:
                raise ValueError(f"bilinmeyen hücre türü {bad}; geçerli: {CELL_TYPE_NAMES}")
            codes = [CELL_TYPE_NAMES.index(t) for t in self.cell_types]
            cm = np.isin(mesh.cell_types, codes)
            mask &= cm if domain == "cell" else _faces_of_cells(mesh, cm)
        if self.boundary_layer:
            cm = np.zeros(mesh.n_cells, bool)
            cm[boundary_layer_cells(mesh, self.boundary_layer)[0]] = True
            mask &= cm if domain == "cell" else _faces_of_cells(mesh, cm)
        if self.ids is not None:
            im = np.zeros(n, bool)
            ids = np.asarray(self.ids, np.int64)
            if len(ids) and (ids.min() < 0 or ids.max() >= n):
                raise IndexError(f"kapsam ID'leri aralık dışında (0..{n - 1})")
            im[ids] = True
            mask &= im
        ids = np.flatnonzero(mask)
        if self.predicate is not None and len(ids):
            ids = ids[np.asarray(self.predicate(mesh, geom, ids), bool)]
        return ids


def _faces_of_cells(mesh, cell_mask):
    fm = cell_mask[mesh.owner].copy()
    fm[:mesh.n_internal] |= cell_mask[mesh.neighbour]
    return fm


def boundary_layer_cells(mesh, patches, max_layers=50):
    """(cell ids, layer index 1..) of the prismatic layer cells grown from the faces of the given patches.

    Strict topological chain (as the owner's audit_h5.py): starting from a wall face with n corners, the owner cell
    must be a prism on that face: a second n-gon (the opposite cap) without a common vertex, 2n vertices in total, and
    side faces with half of their vertices on either cap.  Usually these are n quads; where the mesher joined
    neighbouring coplanar quads (cfg key concaveFix) a side face has 6 or more vertices.  The opposite cap is the entry
    of the next layer.  Stops at the first other cell.  Topology only: says nothing about geometric thickness or
    growth."""
    offs, cf = mesh.cell_faces
    fo, fn, sz = mesh.face_offsets, mesh.face_nodes, mesh.face_sizes
    faces = np.concatenate([np.arange(mesh.patches[mesh.patch_index(p)].start, mesh.patches[mesh.patch_index(p)].stop)
                            for p in patches]) if patches else np.zeros(0, np.int64)
    cells = mesh.owner[faces]
    seen = np.zeros(mesh.n_cells, np.int64)
    n_pts = int(fn.max()) + 1 if len(fn) else 1

    def expand(start, count):
        """(row, index) of the ragged ranges start[i] .. start[i] + count[i] - 1."""
        row = np.repeat(np.arange(len(start)), count)
        return row, start[row] + np.arange(len(row)) - np.repeat(np.cumsum(count) - count, count)

    layer = 1
    while len(faces) and layer <= max_layers:
        ok = seen[cells] == 0
        faces, cells = faces[ok], cells[ok]
        if not len(faces):
            break
        n = sz[faces]
        # the other faces of the cells, and how many of their vertices lie on the entry face
        row, k = expand(offs[cells], offs[cells + 1] - offs[cells])
        cand = cf[k]
        keep = cand != faces[row]
        row, cand = row[keep], cand[keep]
        r, k = expand(fo[faces], n)
        entry = r * n_pts + fn[k]
        fr, k = expand(fo[cand], sz[cand])
        common = np.bincount(fr[np.isin(row[fr] * n_pts + fn[k], entry)], minlength=len(cand))
        cap = (common == 0) & (sz[cand] == n[row])
        side = (sz[cand] >= 4) & (2 * common == sz[cand])
        n_cap = np.bincount(row[cap], minlength=len(cells))
        n_face = np.bincount(row, minlength=len(cells))
        n_vert = 2 + (np.bincount(row, weights=sz[cand], minlength=len(cells)).astype(np.int64) + n) // 2 - (n_face + 1)
        prism = (n_cap == 1) & (np.bincount(row[side], minlength=len(cells)) == n_face - 1) & (n_vert == 2 * n)
        exit_face = np.full(len(cells), -1, np.int64)
        exit_face[row[cap]] = cand[cap]
        seen[cells[prism]] = layer
        good = prism & (exit_face < mesh.n_internal)
        ef = exit_face[good]
        c = cells[good]
        faces, cells = ef, np.where(mesh.owner[ef] == c, mesh.neighbour[ef], mesh.owner[ef])
        layer += 1
    ids = np.flatnonzero(seen)
    return ids, seen[ids]


# ================================================================================================= results
@dataclass
class Histogram:
    """Equal-width histogram of the VALID samples of a result.

    Edge convention: bin k counts lo + k*w <= v < lo + (k+1)*w, the last bin is closed (v == hi counted in it);
    valid samples < lo are counted in 'below', > hi in 'above'.  sum(counts) + below + above == n_valid.
    If lo == hi every in-range sample is counted in the first bin."""
    edges: np.ndarray
    counts: np.ndarray
    below: int
    above: int
    n_valid: int

    def to_dict(self):
        return {"edges": self.edges.tolist(), "counts": self.counts.tolist(), "below": self.below,
                "above": self.above, "n_valid": self.n_valid,
                "edge_convention": "[e_k, e_k+1), son kutu kapalı [e_n-1, e_n]"}


def _bin_index(v, lo, hi, nb):
    if hi > lo:
        edges = np.linspace(lo, hi, nb + 1)
        k = np.searchsorted(edges, v, side="right") - 1
        return np.minimum(k, nb - 1)
    return np.zeros(len(v), np.int64)


class MetricResult:
    """Result of one metric on one scope (reporting step).  Arrays are aligned: ids[i], values[i], status[i]."""

    def __init__(self, metric: MetricDefinition, mesh, geom, ids, out: EvalOutput, scope: Scope, options, elapsed):
        self.metric = metric
        self.mesh = mesh
        self.geom = geom
        self.ids = np.asarray(ids, np.int64)
        self.values = out.values[self.ids]
        self.status = out.status[self.ids]
        self.group = out.group[self.ids]
        self.labels = list(out.labels)
        self.aggregates = dict(out.aggregates) if len(self.ids) == len(out.values) else \
            {"note": "global aggregates are reported for an unscoped evaluation only"}
        self.full_aggregates = dict(out.aggregates)
        self.scope = scope
        self.scope_description = scope.describe()
        self.options = dict(options)
        self.elapsed_s = float(elapsed)
        self.timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")

    # ------------------------------------------------------------------------------------- counts
    @property
    def domain(self):
        return self.metric.entity_domain

    @property
    def valid(self):
        return self.status == VALID

    @property
    def n(self):
        return len(self.ids)

    @property
    def n_valid(self):
        return int(np.count_nonzero(self.status == VALID))

    @property
    def n_na(self):
        return int(np.count_nonzero(self.status == NA))

    @property
    def n_invalid(self):
        return int(np.count_nonzero(self.status == INVALID))

    def _breakdown(self, code):
        out = {}
        sel = self.status == code
        if sel.any():
            g, c = np.unique(self.group[sel], return_counts=True)
            for gi, ci in zip(g, c):
                key, reason = self.labels[gi]
                out[key] = {"count": int(ci), "reason": reason}
        return out

    def na_breakdown(self):
        return self._breakdown(NA)

    def invalid_breakdown(self):
        return self._breakdown(INVALID)

    def invalid_ids(self):
        return self.ids[self.status == INVALID]

    def na_ids(self):
        return self.ids[self.status == NA]

    # ------------------------------------------------------------------------------------- statistics
    def _beyond(self, thr):
        if thr is None:
            return 0
        v = self.values[self.valid]
        return int(np.count_nonzero(v < thr if self.metric.good_direction == "high" else v > thr))

    def summary(self):
        v = self.values[self.valid]
        s = {"count": self.n, "valid": int(len(v)), "invalid": self.n_invalid, "na": self.n_na,
             "min": None, "max": None, "mean": None, "percentiles": {}}
        if len(v):
            p = np.percentile(v, [1, 5, 50, 95, 99])
            s.update(min=float(v.min()), max=float(v.max()), mean=float(v.mean()),
                     percentiles={k: float(x) for k, x in zip(("p1", "p5", "p50", "p95", "p99"), p)})
        th = self.metric.thresholds
        s["beyond_warn"] = self._beyond(th.get("warn"))
        s["beyond_fail"] = self._beyond(th.get("fail"))
        s["na_breakdown"] = self.na_breakdown()
        s["invalid_breakdown"] = self.invalid_breakdown()
        return s

    def histogram(self, bins=10, range=None):
        v = self.values[self.valid]
        if range is None:
            lo, hi = (float(v.min()), float(v.max())) if len(v) else (0.0, 1.0)
        else:
            lo, hi = float(range[0]), float(range[1])
        if not hi >= lo:
            raise ValueError("histogram aralığı: hi >= lo olmalı")
        inside = (v >= lo) & (v <= hi)
        k = _bin_index(v[inside], lo, hi, bins)
        counts = np.bincount(k, minlength=bins)[:bins] if len(k) else np.zeros(bins, np.int64)
        return Histogram(np.linspace(lo, hi, bins + 1), counts.astype(np.int64), int(np.count_nonzero(v < lo)),
                         int(np.count_nonzero(v > hi)), int(len(v)))

    def select_bin(self, hist: Histogram, k):
        """Entity ids counted in bin k of hist (same edge convention as the histogram)."""
        lo, hi, nb = float(hist.edges[0]), float(hist.edges[-1]), len(hist.counts)
        v = self.values
        inside = self.valid & (v >= lo) & (v <= hi)
        idx = np.flatnonzero(inside)
        kk = _bin_index(v[idx], lo, hi, nb)
        return self.ids[idx[kk == k]]

    def select(self, lo=-np.inf, hi=np.inf):
        """Ids of VALID entities with lo <= value <= hi (closed range; histogram 'In Range' -> highlight)."""
        m = self.valid & (self.values >= lo) & (self.values <= hi)
        return self.ids[m]

    def worst(self, n=10):
        """(ids, values) of the n worst VALID entities (direction aware; ties broken by id)."""
        v = self.values[self.valid]
        ids = self.ids[self.valid]
        key = -v if self.metric.good_direction == "low" else v
        order = np.lexsort((ids, key))[:n]
        return ids[order], v[order]

    def by_zone(self):
        """Face metrics: per boundary patch (+ 'internal'); cell metrics: per cell type and per 'adjacent:<patch>'."""
        m = self.mesh
        groups = {}
        if self.domain == "cell":
            ct = m.cell_types[self.ids]
            for t in np.unique(ct):
                groups["type:" + CELL_TYPE_NAMES[t]] = ct == t
            for p in m.patches:
                adj = np.zeros(m.n_cells, bool)
                adj[m.owner[p.start:p.stop]] = True
                sel = adj[self.ids]
                if sel.any():
                    groups["adjacent:" + p.name] = sel
        else:
            fp = m.face_patch[self.ids]
            if np.any(fp < 0):
                groups["internal"] = fp < 0
            for k, p in enumerate(m.patches):
                sel = fp == k
                if sel.any():
                    groups[p.name] = sel
        res = {}
        for name, sel in groups.items():
            vv = self.values[sel & self.valid]
            res[name] = {"count": int(sel.sum()), "valid": int(len(vv)),
                         "invalid": int(np.count_nonzero(sel & (self.status == INVALID))),
                         "na": int(np.count_nonzero(sel & (self.status == NA))),
                         "min": float(vv.min()) if len(vv) else None, "max": float(vv.max()) if len(vv) else None,
                         "mean": float(vv.mean()) if len(vv) else None}
        return res

    # ------------------------------------------------------------------------------------- reports
    def header(self):
        ident = mesh_identity(self.mesh)
        md = self.metric
        return {"mesh_fingerprint": ident["fingerprint"], "fingerprint_definition": ident["fingerprint_definition"],
                "mesh_source": ident["source"], "length_unit": self.mesh.length_unit,
                "metric_id": md.metric_id, "display_name": md.display_name, "family": md.family,
                "definition_version": md.definition_version, "entity_domain": md.entity_domain, "units": md.units,
                "good_direction": md.good_direction, "theoretical_range": [_jsonnum(x) for x in md.theoretical_range],
                "thresholds": md.thresholds, "scope": self.scope_description, "options": self.options,
                "timestamp_utc": self.timestamp, "elapsed_s": round(self.elapsed_s, 4),
                "provenance": md.provenance}

    def to_dict(self, bins=10, worst_n=20, include_values=False):
        ids, vals = self.worst(worst_n)
        d = {"header": self.header(), "summary": self.summary(), "histogram": self.histogram(bins).to_dict(),
             "worst": [{"id": int(i), "value": float(v)} for i, v in zip(ids, vals)], "by_zone": self.by_zone(),
             "aggregates": _clean(self.aggregates)}
        if self.mesh.native_face_ids is not None or self.mesh.native_cell_ids is not None:
            nat = self.mesh.native_cell_ids if self.domain == "cell" else self.mesh.native_face_ids
            d["worst_native_ids"] = [int(nat[i]) for i in ids] if nat is not None else None
        if include_values:
            d["entities"] = {"ids": self.ids.tolist(), "values": [None if not np.isfinite(x) else float(x)
                                                                  for x in self.values],
                             "status": self.status.tolist()}
        return d

    def to_json(self, path=None, **kw):
        s = json.dumps(_clean(self.to_dict(**kw)), indent=2, ensure_ascii=False)
        if path:
            with open(path, "w", encoding="utf-8") as f:
                f.write(s)
        return s

    def to_csv(self, path=None):
        """Header lines '# key: value' (fingerprint, metric id + definition version, units, scope, timestamp), then
        one row per entity: id, native_id, value, status (valid/na/invalid), reason, zone."""
        buf = io.StringIO()
        h = self.header()
        for k in ("mesh_fingerprint", "fingerprint_definition", "mesh_source", "metric_id", "display_name",
                  "definition_version", "entity_domain", "units", "length_unit", "scope", "timestamp_utc"):
            buf.write(f"# {k}: {h[k]}\n")
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["id", "native_id", "value", "status", "reason", "zone"])
        nat = self.mesh.native_cell_ids if self.domain == "cell" else self.mesh.native_face_ids
        st_name = {VALID: "valid", NA: "na", INVALID: "invalid"}
        if self.domain == "cell":
            zone = np.array(CELL_TYPE_NAMES, dtype=object)[self.mesh.cell_types[self.ids]]
        else:
            pn = np.array([p.name for p in self.mesh.patches] + ["internal"], dtype=object)
            zone = pn[self.mesh.face_patch[self.ids]]
        for i in range(self.n):
            g = self.group[i]
            w.writerow([int(self.ids[i]), int(nat[self.ids[i]]) if nat is not None else int(self.ids[i]),
                        repr(float(self.values[i])) if np.isfinite(self.values[i]) else "",
                        st_name[int(self.status[i])], self.labels[g][0] if g >= 0 else "", zone[i]])
        s = buf.getvalue()
        if path:
            with open(path, "w", encoding="utf-8", newline="") as f:
                f.write(s)
        return s


def _clean(o):
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (np.integer,)):
        return int(o)
    if isinstance(o, (np.floating, float)):
        x = float(o)
        return x if np.isfinite(x) else (None if np.isnan(x) else ("inf" if x > 0 else "-inf"))
    if isinstance(o, np.ndarray):
        return _clean(o.tolist())
    if callable(o):
        return getattr(o, "__name__", "fn")
    return o


# ================================================================================================= entry points
def _definition(metric_id):
    try:
        return REGISTRY[metric_id]
    except KeyError:
        raise UnknownMetricError(f"bilinmeyen ölçüt '{metric_id}'; kayıtlı: {', '.join(REGISTRY)}") from None


def _full_output(geom, md, options):
    key = ("metric", md.metric_id, tuple(sorted(options.items())))
    return geom.memo(key, lambda: md.evaluator(geom.mesh, geom, **options))


def _evaluate(mesh, md, scope, options):
    geom = get_geometry(mesh)
    mesh = geom.mesh
    scope = scope or Scope()
    t0 = time.perf_counter()
    out = _full_output(geom, md, options)
    ids = scope.select(mesh, geom, md.entity_domain)
    return MetricResult(md, mesh, geom, ids, out, scope, options, time.perf_counter() - t0)


def evaluate_cells(mesh, metric_id, scope: Scope = None, **options) -> MetricResult:
    """CELL quality entry point.  mesh: PolyMesh or QualityGeometry.  Raises WrongDomainError for face metrics."""
    md = _definition(metric_id)
    if md.entity_domain != "cell":
        raise WrongDomainError(f"'{metric_id}' bir yüz ölçütü ({md.entity_domain}); evaluate_faces kullanın")
    return _evaluate(mesh, md, scope, options)


def evaluate_faces(mesh, metric_id, scope: Scope = None, **options) -> MetricResult:
    """FACE / SURFACE quality entry point (domain 'face' or 'boundary-face')."""
    md = _definition(metric_id)
    if md.entity_domain == "cell":
        raise WrongDomainError(f"'{metric_id}' bir hücre ölçütü; evaluate_cells kullanın")
    return _evaluate(mesh, md, scope, options)


def evaluate(mesh, metric_id, scope: Scope = None, **options) -> MetricResult:
    """Dispatch to evaluate_cells / evaluate_faces by the metric's domain."""
    md = _definition(metric_id)
    return (evaluate_cells if md.entity_domain == "cell" else evaluate_faces)(mesh, metric_id, scope, **options)


# ================================================================================================= CLI
def _fmt(x):
    if x is None:
        return "-"
    if isinstance(x, str):
        return x
    ax = abs(x)
    return f"{x:.4g}" if (ax == 0 or 1e-3 <= ax < 1e5) else f"{x:.3e}"


def _parse_scope(items):
    patches, types, bl = [], [], []
    for it in items or ():
        k, _, v = it.partition("=")
        if k == "patch":
            patches += v.split(",")
        elif k == "type":
            types += v.split(",")
        elif k == "bl":
            bl += v.split(",")
        else:
            raise SystemExit(f"bilinmeyen kapsam '{it}' (patch=, type=, bl=)")
    return Scope(patches=tuple(patches), cell_types=tuple(types), boundary_layer=tuple(bl))


def main(argv=None):
    import argparse
    import os
    from .meshio_poly import validate_mesh, read_fluent_h5
    ap = argparse.ArgumentParser(prog="python -m pmgui.quality",
                                 description="polyMesh kalite ölçümü (OpenFOAM ve Fluent tanımları)")
    ap.add_argument("case", nargs="?", help="OpenFOAM case / polyMesh dizini (veya .msh.h5)")
    ap.add_argument("--metric", action="append", help="ölçüt kimliği (tekrarlanabilir; varsayılan: temel set)")
    ap.add_argument("--scope", action="append", help="patch=AD[,AD] | type=hex,polyhedron | bl=PATCH")
    ap.add_argument("--bins", type=int, default=10)
    ap.add_argument("--json", help="JSON rapor dosyası")
    ap.add_argument("--csv", help="CSV rapor dosyası (tek ölçüt; birden çoksa ölçüt adı eklenir)")
    ap.add_argument("--list", action="store_true", help="kayıtlı ölçütleri listele")
    ap.add_argument("--no-validate", action="store_true")
    a = ap.parse_args(argv)
    if a.list or not a.case:
        print(f"{'metric_id':38s} {'alan':13s} {'aile':18s} {'durum':6s} ad")
        for d in REGISTRY.values():
            print(f"{d.metric_id:38s} {d.entity_domain:13s} {d.family:18s} {'var' if d.implemented else 'N/A':6s} "
                  f"{d.display_name}")
        return 0
    t0 = time.perf_counter()
    mesh = read_fluent_h5(a.case) if a.case.endswith(".h5") else read_openfoam_polymesh(a.case)
    t_read = time.perf_counter() - t0
    if not a.no_validate:
        rep = validate_mesh(mesh)
        print(rep.text())
        if not rep.ok:
            return 2
    t1 = time.perf_counter()
    geom = get_geometry(mesh)
    t_geom = time.perf_counter() - t1
    sc = mesh.summary_counts()
    print(f"Ağ: {mesh.source}\n  hücre {sc['cells']}  yüz {sc['faces']} (iç {sc['internal_faces']})  nokta {sc['points']}"
          f"  birim {mesh.length_unit}\n  hücre türleri: " +
          ", ".join(f"{k} {v}" for k, v in sc["cell_types"].items() if v))
    print(f"  parmak izi: {mesh_identity(mesh)['fingerprint']}")
    print(f"  süre: okuma {t_read:.2f} s, geometri {t_geom:.2f} s")
    scope = _parse_scope(a.scope)
    metrics = a.metric or list(DEFAULT_METRICS)
    reports = []
    print(f"\n{'Ölçüt':40s} {'birim':6s} {'geçerli':>9s} {'N/A':>7s} {'geçersiz':>8s} {'min':>11s} {'ort':>11s} "
          f"{'maks':>11s} {'uyarı':>7s} {'hata':>7s} {'s':>6s}")
    for mid in metrics:
        r = evaluate(mesh, mid, scope)
        s = r.summary()
        print(f"{mid:40s} {r.metric.units:6s} {s['valid']:9d} {s['na']:7d} {s['invalid']:8d} {_fmt(s['min']):>11s} "
              f"{_fmt(s['mean']):>11s} {_fmt(s['max']):>11s} {s['beyond_warn']:7d} {s['beyond_fail']:7d} "
              f"{r.elapsed_s:6.2f}")
        for k, v in s["na_breakdown"].items():
            print(f"    N/A {k}: {v['count']} — {v['reason']}")
        for k, v in s["invalid_breakdown"].items():
            print(f"    geçersiz {k}: {v['count']} — {v['reason']}")
        agg = {k: v for k, v in r.aggregates.items() if k.startswith("checkmesh")}
        if agg:
            print("    checkMesh eşdeğeri: " + ", ".join(f"{k}={_fmt(v)}" for k, v in agg.items()))
        reports.append(r)
        if a.csv:
            p = a.csv if len(metrics) == 1 else os.path.splitext(a.csv)[0] + f"_{mid}.csv"
            r.to_csv(p)
    if a.bins and len(reports) == 1:
        h = reports[0].histogram(a.bins)
        print(f"\nHistogram ({a.bins} kutu, [e_k, e_k+1), son kutu kapalı):")
        for k in range(len(h.counts)):
            print(f"  {h.edges[k]:12.6g} .. {h.edges[k + 1]:12.6g} : {h.counts[k]}")
        print(f"  aralık altı {h.below}, üstü {h.above}, toplam geçerli {h.n_valid}")
    if a.json:
        doc = {"reports": [r.to_dict(bins=a.bins) for r in reports], "mesh": sc,
               "timings_s": {"read": t_read, "geometry": t_geom}}
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(_clean(doc), f, indent=2, ensure_ascii=False)
    print(f"\nToplam süre {time.perf_counter() - t0:.2f} s")
    return 0


if __name__ == "__main__":
    from pmgui import quality as _q  # use the package module (single registry instance)
    raise SystemExit(_q.main())

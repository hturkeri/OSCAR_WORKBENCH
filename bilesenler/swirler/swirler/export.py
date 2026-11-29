"""
Dışa aktarım: STEP (isimli gövdeler), IGES, STL, BREP ve OpenFOAM için yamalı STL paketi.
Birimler: mm. (OpenFOAM'da 'scale 0.001' veya surfaceTransformPoints -scale 0.001 kullanın.)
"""
from __future__ import annotations

import json
import os
from typing import Dict, Iterable, Optional

import numpy as np

from OCP.BRepTools import BRepTools
from OCP.IFSelect import IFSelect_RetDone
from OCP.IGESControl import IGESControl_Writer
from OCP.Interface import Interface_Static
from OCP.STEPControl import STEPControl_AsIs, STEPControl_Writer
from OCP.StlAPI import StlAPI_Writer
from OCP.TopoDS import TopoDS_Compound
from OCP.BRep import BRep_Builder

from .design import compute
from .geometry import STEP_NAMES, Model, classify_patches, face_triangles, mesh_shape, faces
from .occ_compat import static
from .params import save_json


def compound(shapes: Iterable):
    comp = TopoDS_Compound()
    bld = BRep_Builder()
    bld.MakeCompound(comp)
    for s in shapes:
        bld.Add(comp, s)
    return comp


def write_step(path: str, named_shapes: Dict[str, object],
               face_names: Optional[Dict[str, Dict[str, list]]] = None) -> None:
    """Gövdeleri isimleriyle (XCAF) tek STEP dosyasına yazar; XCAF yoksa düz yazıcıya düşer.

    face_names: {gövde adı: {yüz adı: [TopoDS_Face, ...]}} — verilirse yüzler XCAF alt şekil etiketi olarak
    adlandırılır ve STEP'e ADVANCED_FACE('<ad>', ...) olarak yazılır (write.stepcaf.subshapes.name = 1).
    Yüzler aynı gövde nesnesinden (geometry.faces) alınmış olmalıdır. Yüz adları istendiyse XCAF yazımı
    başarısız olduğunda düz yazıcıya düşülmez (adsız STEP sessizce üretilmez), hata yükseltilir.
    """
    try:
        from OCP.STEPCAFControl import STEPCAFControl_Writer
        from OCP.TCollection import TCollection_ExtendedString
        from OCP.TDataStd import TDataStd_Name
        from OCP.TDocStd import TDocStd_Document
        from OCP.XCAFDoc import XCAFDoc_DocumentTool

        doc = TDocStd_Document(TCollection_ExtendedString("XmlOcaf"))
        tool = static(XCAFDoc_DocumentTool, "ShapeTool")(doc.Main())
        for name, shp in named_shapes.items():
            lbl = tool.AddShape(shp, False)
            static(TDataStd_Name, "Set")(lbl, TCollection_ExtendedString(name))
            for fname, flist in (face_names or {}).get(name, {}).items():
                for fc in flist:
                    sub = tool.AddSubShape(lbl, fc)
                    if sub.IsNull():
                        raise RuntimeError(f"yüz alt şekil olarak eklenemedi: {name}/{fname}")
                    static(TDataStd_Name, "Set")(sub, TCollection_ExtendedString(fname))
        w = STEPCAFControl_Writer()  # STEP statik parametreleri yazıcı oluşturulunca tanımlanır
        static(Interface_Static, "SetCVal")("write.step.unit", "MM")
        static(Interface_Static, "SetIVal")("write.stepcaf.subshapes.name", 1 if face_names else 0)
        w.SetNameMode(True)
        if not w.Transfer(doc, STEPControl_AsIs):
            raise RuntimeError("XCAF transfer başarısız")
        if w.Write(path) != IFSelect_RetDone:
            raise RuntimeError("STEP yazılamadı")
        return
    except Exception:
        if face_names:
            raise
    static(Interface_Static, "SetCVal")("write.step.unit", "MM")
    w = STEPControl_Writer()
    shp = compound(named_shapes.values()) if len(named_shapes) > 1 else next(iter(named_shapes.values()))
    w.Transfer(shp, STEPControl_AsIs)
    if w.Write(path) != IFSelect_RetDone:
        raise RuntimeError(f"STEP yazılamadı: {path}")


def write_iges(path: str, shapes: Iterable) -> None:
    w = IGESControl_Writer("MM", 1)
    for s in shapes:
        w.AddShape(s)
    w.ComputeModel()
    if not w.Write(path):
        raise RuntimeError(f"IGES yazılamadı: {path}")


def write_brep(path: str, shape) -> None:
    static(BRepTools, "Write")(shape, path)


def write_stl(path: str, shape, lin: float = 0.03, ang_deg: float = 12.0, ascii: bool = False) -> None:
    mesh_shape(shape, lin, ang_deg)
    w = StlAPI_Writer()
    try:
        w.ASCIIMode = ascii
    except Exception:
        try:
            w.SetASCIIMode(ascii)
        except Exception:
            pass
    if not w.Write(shape, path):
        raise RuntimeError(f"STL yazılamadı: {path}")


def _write_solid_ascii(fh, name: str, face_list, lin, ang, scale: float = 1.0) -> int:
    n = 0
    fh.write(f"solid {name}\n")
    for f in face_list:
        pts, tris = face_triangles(f)
        if scale != 1.0:
            pts = pts * scale
        for a, b, c in tris:
            p0, p1, p2 = pts[a], pts[b], pts[c]
            nrm = np.cross(p1 - p0, p2 - p0)
            ln = np.linalg.norm(nrm)
            if ln < 1e-14:
                continue
            nrm /= ln
            fh.write(f"  facet normal {nrm[0]:.6e} {nrm[1]:.6e} {nrm[2]:.6e}\n    outer loop\n")
            for q in (p0, p1, p2):
                fh.write(f"      vertex {q[0]:.8e} {q[1]:.8e} {q[2]:.8e}\n")
            fh.write("    endloop\n  endfacet\n")
            n += 1
    fh.write(f"endsolid {name}\n")
    return n


def write_openfoam_package(folder: str, m: Model, lin: Optional[float] = None,
                           ang_deg: Optional[float] = None) -> Dict[str, int]:
    """CFD akış alanını yama gruplarına ayrılmış ASCII STL'ler olarak yazar.

    Çıktılar:
      <folder>/swirler_fluid.stl          çok-bölgeli (multi-solid) STL, snappyHexMesh 'regions' için
      <folder>/patches/<yama>.stl         her yama ayrı dosya (cfMesh / Fluent meshing için)
      <folder>/swirler_fluid.step         akış hacmi katısı (yüzey adları = yama adları)
      <folder>/parameters.json            tasarım parametreleri
      <folder>/README_openfoam.txt        locationInMesh, sınır kutusu, yama listesi
    """
    p = m.params
    lin = lin if lin is not None else p.mesh_lin
    ang_deg = ang_deg if ang_deg is not None else p.mesh_ang
    os.makedirs(os.path.join(folder, "patches"), exist_ok=True)
    shape = m.fluid_cfd if m.fluid_cfd is not None else m.fluid_internal
    mesh_shape(shape, lin, ang_deg)
    groups = classify_patches(m)
    counts: Dict[str, int] = {}
    with open(os.path.join(folder, "swirler_fluid.stl"), "w", encoding="utf-8", newline="\n") as fh:
        for name in sorted(groups):
            counts[name] = _write_solid_ascii(fh, name, groups[name], lin, ang_deg)
    for name, fl in groups.items():
        with open(os.path.join(folder, "patches", f"{name}.stl"), "w", encoding="utf-8", newline="\n") as fh:
            _write_solid_ascii(fh, name, fl, lin, ang_deg)
    write_step(os.path.join(folder, "swirler_fluid.step"), {"fluid": shape}, face_names={"fluid": groups})
    save_json(os.path.join(folder, "parameters.json"), p)

    st = m.st
    if m.fluid_cfd is not None and p.cfd_chamber:
        loc = (st.x_fe + 0.5 * p.cfd_chamber_l, 0.0, 0.0)
    else:
        loc = (st.x_t0 + 0.5 * max(p.ven_l_throat, 0.01), 0.0, 0.0)
    from .geometry import bbox
    bb = bbox(shape)
    rep = compute(p)
    lines = [
        "Radial-radial swirler — OpenFOAM yüzey paketi",
        "=============================================",
        "Birim: mm  →  OpenFOAM'da metreye çevirin:",
        "   surfaceTransformPoints -scale '(0.001 0.001 0.001)' swirler_fluid.stl constant/triSurface/swirler_fluid.stl",
        "",
        f"locationInMesh (mm): ({loc[0]:.4f} {loc[1]:.4f} {loc[2]:.4f})",
        f"locationInMesh (m) : ({loc[0]*1e-3:.6f} {loc[1]*1e-3:.6f} {loc[2]*1e-3:.6f})",
        f"Sınır kutusu (mm)  : x[{bb[0]:.3f}, {bb[3]:.3f}]  y[{bb[1]:.3f}, {bb[4]:.3f}]  z[{bb[2]:.3f}, {bb[5]:.3f}]",
        "",
        "Yamalar (bölge adı : üçgen sayısı):",
    ]
    for k in sorted(counts):
        lines.append(f"   {k:<18s}: {counts[k]}")
    lines += [
        "",
        "snappyHexMeshDict geometry örneği:",
        "   geometry { swirler_fluid.stl { type triSurfaceMesh; name swirler;",
        "       regions { " + " ".join(f"{k} {{ name {k}; }}" for k in sorted(counts)) + " } } }",
        "",
        "Ön boyutlandırma sonuçları:",
        rep.as_text(),
    ]
    with open(os.path.join(folder, "README_openfoam.txt"), "w", encoding="utf-8") as fh:
        fh.write("\n".join(lines) + "\n")
    return counts


def export_bodies(folder: str, m: Model, fmt: str, which: Iterable[str], basename: str = "swirler") -> list:
    """Seçili gövdeleri istenen biçimde yazar; yazılan dosya yollarını döndürür."""
    os.makedirs(folder, exist_ok=True)
    bodies = {k: v for k, v in m.bodies().items() if k in set(which)}
    out = []
    fmt = fmt.lower()
    if fmt == "step":
        path = os.path.join(folder, f"{basename}.step")
        write_step(path, {STEP_NAMES.get(k, k): v for k, v in bodies.items()})
        out.append(path)
        return out
    for k, shp in bodies.items():
        path = os.path.join(folder, f"{basename}_{k}.{ 'igs' if fmt == 'iges' else fmt}")
        if fmt == "iges":
            write_iges(path, [shp])
        elif fmt == "stl":
            write_stl(path, shp, m.params.mesh_lin, m.params.mesh_ang)
        elif fmt == "brep":
            write_brep(path, shp)
        else:
            raise ValueError(fmt)
        out.append(path)
    return out

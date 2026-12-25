// dny_cad.hpp - DENEYSEL: STEP yuzeylerine izdusum. Her yama noktasi bir CAD yuzune (en yakin) baglanir ve yalniz o yuzde kayar.
#ifndef DNY_CAD_HPP
#define DNY_CAD_HPP
#include "foam_oku.hpp"
#include <BRepAdaptor_Surface.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <BRepClass_FaceClassifier.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <STEPControl_Reader.hxx>
#include <ShapeAnalysis_Surface.hxx>
#include <TopExp_Explorer.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Face.hxx>
#include <algorithm>
#include <memory>
namespace dny
{
struct Cad
{
    struct Yuz { TopoDS_Face f; Bnd_Box b; opencascade::handle<ShapeAnalysis_Surface> s; };
    std::vector<Yuz> y; double olcek; TopoDS_Shape sekil;
    Cad(const std::string& step, double k) : olcek(k)
    {
        STEPControl_Reader r; if (r.ReadFile(step.c_str()) != IFSelect_RetDone) throw std::runtime_error("STEP okunamadi: " + step); r.TransferRoots(); sekil = r.OneShape();
        for (TopExp_Explorer e(sekil, TopAbs_FACE); e.More(); e.Next()) { Yuz q; q.f = TopoDS::Face(e.Current()); BRepBndLib::Add(q.f, q.b); q.s = new ShapeAnalysis_Surface(BRep_Tool::Surface(q.f)); y.push_back(q); }
    }
    gp_Pnt mm(foam::V p) const { return {p.x / olcek, p.y / olcek, p.z / olcek}; }
    // en yakin kirpilmis yuz; uz: uzaklik [m]
    int yuzBul(foam::V p, double& uz) const
    {
        const gp_Pnt q = mm(p); Bnd_Box bq; bq.Add(q); std::vector<std::pair<double, int>> s; for (size_t i = 0; i < y.size(); ++i) s.push_back({y[i].b.Distance(bq), int(i)}); std::sort(s.begin(), s.end());
        double en = 1e300; int k = -1; const TopoDS_Shape v = BRepBuilderAPI_MakeVertex(q).Vertex(); for (auto& [d, i] : s) { if (d >= en) break; BRepExtrema_DistShapeShape e(v, y[size_t(i)].f); if (e.IsDone() && e.NbSolution() && e.Value() < en) en = e.Value(), k = i; }
        uz = en * olcek; return k;
    }
    // f yuzunun yuzeyine izdusum; kirpilmis bolgenin disina dusuyorsa false (nokta tasinmaz)
    bool izdus(int f, foam::V& p, foam::V* nrm = nullptr) const
    {
        const Yuz& q = y[size_t(f)]; const gp_Pnt x = mm(p); const gp_Pnt2d uv = q.s->ValueOfUV(x, 1e-7); const gp_Pnt z = q.s->Value(uv); BRepClass_FaceClassifier c(q.f, uv, 1e-7);
        if (c.State() != TopAbs_IN) return false;
        if (nrm) { gp_Pnt a; gp_Vec du, dv; BRepAdaptor_Surface S(q.f); S.D1(uv.X(), uv.Y(), a, du, dv); gp_Vec n = du.Crossed(dv); if (n.Magnitude() < 1e-14) return false; n.Normalize(); *nrm = {n.X(), n.Y(), n.Z()}; }
        p = {z.X() * olcek, z.Y() * olcek, z.Z() * olcek}; return true;
    }
};
} // namespace dny
#endif

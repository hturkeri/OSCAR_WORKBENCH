// geotani tani  <a.step>                      : geometri kusur raporu (JSON), dosya degismez
// geotani onar  <a.step> <b.step>             : yalniz dikis + birebir cift yuz ayiklama; kabul edilmezse b.step YAZILMAZ
// geotani bozuk <a.step> <b.step> <tur> <yuz> [mm]: sinama icin kusurlu kopya: ayrik | eksik | bosluk | cift | manifold | kesisim
// Tolerans geometri olceginden: ust sinir = min(1e-4 x kutu kosegeni, 0,1 x en kisa gercek kenar, 0,1 x en kucuk silindir capi).
// Hicbir delik, kanal ya da ince bolge otomatik kapatilmaz / silinmez: eksik yuz ve acik cevrim yalniz raporlanir.
#include <BOPAlgo_ArgumentAnalyzer.hxx>
#include <BRepAdaptor_Curve.hxx>
#include <BRepAdaptor_Surface.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_Copy.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <BRepBuilderAPI_Sewing.hxx>
#include <BRepBuilderAPI_Transform.hxx>
#include <BRepCheck_Analyzer.hxx>
#include <BRepClass_FaceClassifier.hxx>
#include <BRepExtrema_DistShapeShape.hxx>
#include <BRepGProp.hxx>
#include <BRepLib.hxx>
#include <BRepTools.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GCPnts_AbscissaPoint.hxx>
#include <GProp_GProps.hxx>
#include <STEPControl_Reader.hxx>
#include <STEPControl_Writer.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_IndexedDataMapOfShapeListOfShape.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Shell.hxx>
#include <TopoDS_Solid.hxx>
#include <chrono>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <map>
#include <string>
#include <algorithm>
#include <stdexcept>
#include <vector>
static TopoDS_Shape oku(const char* f) { STEPControl_Reader r; if (r.ReadFile(f) != IFSelect_RetDone) throw std::runtime_error("STEP okunamadi"); r.TransferRoots(); return r.OneShape(); }
static std::vector<TopoDS_Face> yuzler(const TopoDS_Shape& s) { std::vector<TopoDS_Face> v; TopTools_IndexedMapOfShape m; for (TopExp_Explorer e(s, TopAbs_FACE); e.More(); e.Next()) if (m.Add(e.Current()) > int(v.size())) v.push_back(TopoDS::Face(e.Current())); return v; }
static double alan(const TopoDS_Shape& s) { GProp_GProps g; BRepGProp::SurfaceProperties(s, g); return g.Mass(); }
static gp_Pnt agir(const TopoDS_Shape& s) { GProp_GProps g; BRepGProp::SurfaceProperties(s, g); return g.CentreOfMass(); }
static double uzaklik(const gp_Pnt& p, const TopoDS_Shape& s) { BRepExtrema_DistShapeShape e(BRepBuilderAPI_MakeVertex(p).Vertex(), s); return e.IsDone() && e.NbSolution() ? e.Value() : 1e300; }
// yuz ornekleri: kirpilmis bolge icindeki uv izgarasi
static std::vector<gp_Pnt> ornek(const TopoDS_Face& f, int n) { std::vector<gp_Pnt> v; double a, b, c, d; BRepTools::UVBounds(f, a, b, c, d); BRepAdaptor_Surface S(f); for (int i = 0; i < n; ++i) for (int j = 0; j < n; ++j) { const gp_Pnt2d uv(a + (b - a) * (i + .5) / n, c + (d - c) * (j + .5) / n); if (BRepClass_FaceClassifier(f, uv, 1e-9).State() == TopAbs_IN) v.push_back(S.Value(uv.X(), uv.Y())); } return v; }
struct Tani { int kati = 0, kabuk = 0, yuz = 0, kenar = 0, acik = 0, cokYuzlu = 0, kucukKenar = 0, kendiKesen = 0; bool gecerli = false; double kosegen = 0, minKenar = 1e300, minCap = 1e300, maxTol = 0, alan = 0, tolUst = 0, boslukMaks = 0; std::vector<int> kucukYuz, darYuz, acikYuz; std::vector<std::pair<int, int>> cift; std::map<std::string, int> silindir; int cevrimKenari = 0; };
static Tani tani(const TopoDS_Shape& s, bool kesisim)
{
    Tani t; Bnd_Box b; BRepBndLib::Add(s, b); t.kosegen = std::sqrt(b.SquareExtent()); for (TopExp_Explorer e(s, TopAbs_SOLID); e.More(); e.Next()) ++t.kati; for (TopExp_Explorer e(s, TopAbs_SHELL); e.More(); e.Next()) ++t.kabuk;
    const auto F = yuzler(s); t.yuz = int(F.size()), t.alan = alan(s), t.gecerli = BRepCheck_Analyzer(s).IsValid(); TopTools_IndexedDataMapOfShapeListOfShape M; TopExp::MapShapesAndAncestors(s, TopAbs_EDGE, TopAbs_FACE, M); std::vector<TopoDS_Edge> ac; TopTools_IndexedMapOfShape FM; for (auto& f : F) FM.Add(f);
    for (int i = 1; i <= M.Extent(); ++i)
    {
        const TopoDS_Edge e = TopoDS::Edge(M.FindKey(i)); if (BRep_Tool::Degenerated(e) || !BRep_Tool::IsGeometric(e)) continue; ++t.kenar; t.maxTol = std::max(t.maxTol, BRep_Tool::Tolerance(e)); BRepAdaptor_Curve c(e); const double L = GCPnts_AbscissaPoint::Length(c); t.minKenar = std::min(t.minKenar, L);
        const int n = M(i).Extent(); if (!n) continue; const TopoDS_Face f = TopoDS::Face(M(i).First()); if (n == 1 && !BRep_Tool::IsClosed(e, f)) ++t.acik, ac.push_back(e), t.acikYuz.push_back(FM.FindIndex(f)); if (n > 2) ++t.cokYuzlu;
    }
    std::sort(t.acikYuz.begin(), t.acikYuz.end()), t.acikYuz.erase(std::unique(t.acikYuz.begin(), t.acikYuz.end()), t.acikYuz.end());
    std::vector<double> A; std::vector<gp_Pnt> C;
    for (size_t i = 0; i < F.size(); ++i) { A.push_back(alan(F[i])), C.push_back(agir(F[i])); BRepAdaptor_Surface S(F[i]); if (S.GetType() == GeomAbs_Cylinder) { const double cap = 2 * S.Cylinder().Radius(); t.minCap = std::min(t.minCap, cap); char k[32]; std::snprintf(k, sizeof k, "%.4g", cap); ++t.silindir[k]; } }
    t.tolUst = std::min({1e-4 * t.kosegen, 0.1 * t.minKenar, 0.1 * t.minCap}); const double kc = 1e-3 * t.kosegen; for (int i = 1; i <= M.Extent(); ++i) if (const TopoDS_Edge e = TopoDS::Edge(M.FindKey(i)); !BRep_Tool::Degenerated(e)) { BRepAdaptor_Curve c(e); t.kucukKenar += GCPnts_AbscissaPoint::Length(c) < kc; }
    for (size_t i = 0; i < F.size(); ++i) { GProp_GProps g; BRepGProp::LinearProperties(F[i], g); const double en = 4 * A[i] / std::max(1e-300, g.Mass()); if (A[i] < kc * kc) t.kucukYuz.push_back(int(i) + 1); else if (en < kc) t.darYuz.push_back(int(i) + 1); }
    for (size_t i = 0; i < F.size(); ++i) for (size_t j = i + 1; j < F.size(); ++j) if (std::fabs(A[i] - A[j]) < 1e-6 * A[i] && C[i].Distance(C[j]) < std::max(1e-7, t.tolUst)) { bool ayni = true; for (auto& p : ornek(F[i], 5)) if (uzaklik(p, F[j]) > std::max(1e-7, t.tolUst)) { ayni = false; break; } if (ayni) t.cift.push_back({int(i) + 1, int(j) + 1}); }
    // acik kenarlarin karsi acik kenara uzakligi (5 ornek); 'cevrim': karsiligi tolUst x 100 icinde olmayan kenar = eksik yuz / gercek delik adayi
    for (size_t i = 0; i < ac.size(); ++i) { TopoDS_Compound k; BRep_Builder B; B.MakeCompound(k); int n = 0; Bnd_Box bi; BRepBndLib::Add(ac[i], bi); for (size_t j = 0; j < ac.size(); ++j) if (j != i) B.Add(k, ac[j]), ++n; if (!n) { ++t.cevrimKenari; continue; } BRepAdaptor_Curve c(ac[i]); double u = 0; for (int q = 1; q < 6; ++q) u = std::max(u, uzaklik(c.Value(c.FirstParameter() + (c.LastParameter() - c.FirstParameter()) * q / 6), k)); if (u > 100 * std::max(1e-7, t.tolUst)) ++t.cevrimKenari; else t.boslukMaks = std::max(t.boslukMaks, u); }
    if (kesisim) { BOPAlgo_ArgumentAnalyzer a; a.SetShape1(s); a.ArgumentTypeMode() = Standard_False; a.SelfInterMode() = Standard_True; a.SmallEdgeMode() = a.RebuildFaceMode() = a.TangentMode() = a.MergeVertexMode() = a.MergeEdgeMode() = a.ContinuityMode() = Standard_False; a.Perform(); for (const auto& r : a.GetCheckResult()) t.kendiKesen += r.GetCheckStatus() == BOPAlgo_SelfIntersect; }
    return t;
}
static void yaz(const Tani& t)
{
    auto l = [](const std::vector<int>& v) { std::string s = "["; for (size_t i = 0; i < v.size() && i < 40; ++i) s += (i ? "," : "") + std::to_string(v[i]); return s + "]"; };
    std::printf("{\"kati\":%d,\"kabuk\":%d,\"yuz\":%d,\"kenar\":%d,\"brepGecerli\":%s,\"acikKenar\":%d,\"eksikYuzAdayiKenar\":%d,\"boslukMaks_mm\":%.4g,\"cokYuzluKenar\":%d,\"ciftYuz\":[", t.kati, t.kabuk, t.yuz, t.kenar, t.gecerli ? "true" : "false", t.acik, t.cevrimKenari, t.boslukMaks, t.cokYuzlu);
    for (size_t i = 0; i < t.cift.size(); ++i) std::printf("%s[%d,%d]", i ? "," : "", t.cift[i].first, t.cift[i].second);
    std::printf("],\"kendiKesisim\":%d,\"kucukKenar\":%d,\"kucukYuz\":%s,\"darYuz\":%s,\"acikKenarliYuz\":%s,\"kosegen_mm\":%.6g,\"minKenar_mm\":%.4g,\"maxTolerans_mm\":%.3g,\"tolUst_mm\":%.3g,\"alan_mm2\":%.10g,\"silindirCaplari\":{", t.kendiKesen, t.kucukKenar, l(t.kucukYuz).c_str(), l(t.darYuz).c_str(), l(t.acikYuz).c_str(), t.kosegen, t.minKenar, t.maxTol, t.tolUst, t.alan);
    bool i = true; for (auto& c : t.silindir) std::printf("%s\"%s\":%d", i ? "" : ",", c.first.c_str(), c.second), i = false; std::printf("}}");
}
int main(int ac, char** av)
{
    const std::string is = av[1]; const auto t0 = std::chrono::steady_clock::now(); auto sn = [&] { return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(); }; const TopoDS_Shape s = oku(av[2]);
    if (is == "tani") { const Tani t = tani(s, true); std::printf("{\"sure_s\":%.2f,\"tani\":", sn()); yaz(t); std::printf("}\n"); return 0; }
    BRep_Builder B; const auto F = yuzler(s);
    if (is == "bozuk")
    {
        const std::string tur = av[4]; const int k = std::atoi(av[5]); const double d = ac > 6 ? std::atof(av[6]) : 0; TopoDS_Compound c; B.MakeCompound(c);
        for (size_t i = 0; i < F.size(); ++i) { TopoDS_Shape f = BRepBuilderAPI_Copy(F[i]).Shape(); const bool bu = int(i) + 1 == k; if (bu && tur == "eksik") continue; if (bu && tur == "bosluk") { gp_Trsf T; T.SetTranslation(gp_Vec(d, d * .3, d * .2)); f = BRepBuilderAPI_Transform(f, T, true).Shape(); } B.Add(c, f); if (bu && tur == "cift") B.Add(c, BRepBuilderAPI_Copy(F[i]).Shape()); if (bu && tur == "kesisim") { gp_Trsf T; T.SetRotation(gp_Ax1(agir(F[i]), gp_Dir(1, 1, 0.3)), 0.4); B.Add(c, BRepBuilderAPI_Transform(F[i], T, true).Shape()); } }
        TopoDS_Shape o = c; if (tur == "eksik" || tur == "kesisim" || tur == "manifold") { BRepBuilderAPI_Sewing S(1e-6); S.Add(c); if (tur == "manifold") { gp_Trsf T; Bnd_Box b; BRepBndLib::Add(s, b); T.SetMirror(gp_Ax2(agir(F[size_t(k) - 1]), BRepAdaptor_Surface(F[size_t(k) - 1]).Plane().Axis().Direction())); S.SetNonManifoldMode(true); for (size_t i = 0; i < F.size(); ++i) if (int(i) + 1 != k) S.Add(BRepBuilderAPI_Transform(F[i], T, true).Shape()); } S.Perform(); o = S.SewedShape(); }
        STEPControl_Writer w; w.Transfer(o, STEPControl_AsIs); w.Write(av[3]); return 0;
    }
    const Tani t = tani(s, true); std::vector<char> at(F.size() + 1, 0); for (auto& c : t.cift) at[size_t(c.second)] = 1; std::printf("{\"once\":"); yaz(t); std::string neden; TopoDS_Shape y; double tol = 0; int denenen = 0; std::vector<int> esle(F.size() + 1, 0);
    for (double q = std::max(1e-6, std::min(t.tolUst, 1e-5)); ; q = std::min(q * 4, t.tolUst))
    {
        ++denenen, tol = q, neden.clear(); BRepBuilderAPI_Sewing S(q); for (size_t i = 0; i < F.size(); ++i) if (!at[i + 1]) S.Add(F[i]); S.Perform(); y = S.SewedShape();
        if (S.NbDeletedFaces()) neden = "dikis yuz siliyor (korunan kucuk detay)"; else if (S.NbFreeEdges()) neden = "acik kenar kaldi: " + std::to_string(S.NbFreeEdges()); else if (S.NbMultipleEdges()) neden = "cok yuzlu kenar: " + std::to_string(S.NbMultipleEdges());
        if (neden.empty()) { TopoDS_Compound c; B.MakeCompound(c); int n = 0; for (TopExp_Explorer e(y, TopAbs_SHELL); e.More(); e.Next(), ++n) { TopoDS_Solid k; B.MakeSolid(k); B.Add(k, e.Current()); BRepLib::OrientClosedSolid(k); B.Add(c, k); y = k; } if (n > 1) y = c; if (!n) neden = "kabuk olusmadi"; const auto Y = yuzler(y); TopTools_IndexedMapOfShape YM; for (auto& f : Y) YM.Add(f); for (size_t i = 0; i < F.size(); ++i) esle[i + 1] = at[i + 1] ? 0 : YM.FindIndex(S.Modified(F[i])); }
        if (neden.empty() || q >= t.tolUst) break;
    }
    double sap = 0; if (neden.empty())
    {
        const Tani u = tani(y, true); std::vector<TopoDS_Face> Y = yuzler(y); int kay = 0; for (size_t i = 0; i < F.size(); ++i) if (!at[i + 1]) { if (!esle[i + 1]) { ++kay; continue; } for (auto& p : ornek(F[i], 6)) sap = std::max(sap, uzaklik(p, Y[size_t(esle[i + 1]) - 1])); }
        double A0 = 0; for (size_t i = 0; i < F.size(); ++i) if (!at[i + 1]) A0 += alan(F[i]);
        if (kay) neden = "yuz eslemesi eksik: " + std::to_string(kay); else if (!u.gecerli) neden = "BRepCheck gecersiz"; else if (u.kendiKesen) neden = "kendini kesen yuzey"; else if (std::fabs(u.alan / A0 - 1) > 1e-4) neden = "alan degisti"; else if (sap > t.tolUst) neden = "sapma toleransi asti"; else if (u.silindir != t.silindir && t.cift.empty()) neden = "silindir (delik) listesi degisti";
        std::printf(",\"sonra\":"); yaz(u);
    }
    std::printf(",\"kabul\":%s,\"neden\":\"%s\",\"tolerans_mm\":%.3g,\"deneme\":%d,\"sapmaMaks_mm\":%.3g,\"ayiklananCift\":%zu,\"yuzEsleme\":[", neden.empty() ? "true" : "false", neden.c_str(), tol, denenen, sap, t.cift.size()); for (size_t i = 1; i < esle.size(); ++i) std::printf("%s%d", i > 1 ? "," : "", esle[i]); std::printf("],\"sure_s\":%.2f}\n", sn());
    if (neden.empty()) { STEPControl_Writer w; w.Transfer(y, STEPControl_AsIs); w.Write(av[3]); } return neden.empty() ? 0 : 2;
}

// mimesh/mm_geom.hpp - MiMesh geometri cekirdegi: pm::kern::Geom'un OpenCASCADE (OCCT) uygulamasi (MiMesh Faz 1)
//
// Lisans: yalniz OCCT'ye baglanir (LGPL-2.1 + OCCT istisnasi). Gmsh basligi veya kodu kullanilmaz. Gmsh ile ayni sonucu
// vermesi gereken davranislar (varlik numaralari, sinir sirasi, tur adlari) Gmsh'in belgelenmis API'sine bakilarak ve
// ciktilari karsilastirilarak (tools/mimesh_geom_karsilastir.py) kuruldu; Gmsh kaynagindan kod alinmadi.
//
// Numaralandirma: ice aktarilan bicimin en yuksek boyutlu varliklari (kati varsa katilar) bir bilesikte toplanir ve her
// boyut icin TopExp::MapShapes sirasiyla 1'den numaralanir; bir kenara ait olmayan serbest kose numaralanmaz. Boylece
// polyMesher'in --list ciktisindaki yuz numaralari (cfg'lerin patch tanimlari) Gmsh secenegindekilerle aynidir.
//
// addPoint + fragment: OCCT genel birlestirme (periyodik eslerin eksik koseleri). IGES yok (acik hatayla durur).
// setVisibility yalniz Gmsh'in ag yazimini etkiler, burada bir sey yapmaz.
#pragma once
#include <Precision.hxx>
#include <memory>
#include "../pm_kernel.hpp"

#include <BRepAlgoAPI_BuilderAlgo.hxx>
#include <BRepBndLib.hxx>
#include <BRepBuilderAPI_MakeVertex.hxx>
#include <TopTools_ListIteratorOfListOfShape.hxx>
#include <BRepGProp.hxx>
#include <BRepTools.hxx>
#include <ShapeAnalysis.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <Bnd_Box.hxx>
#include <GProp_GProps.hxx>
#include <Geom2d_Curve.hxx>
#include <GeomAPI_ProjectPointOnCurve.hxx>
#include <GeomAPI_ProjectPointOnSurf.hxx>
#include <GeomAdaptor_Curve.hxx>
#include <GeomAdaptor_Surface.hxx>
#include <GeomLProp_CLProps.hxx>
#include <GeomLProp_SLProps.hxx>
#include <Geom_Curve.hxx>
#include <Geom_Surface.hxx>
#include <IFSelect_ReturnStatus.hxx>
#include <Interface_Static.hxx>
#include <STEPCAFControl_Reader.hxx>
#include <TCollection_AsciiString.hxx>
#include <TDF_Label.hxx>
#include <TDF_LabelSequence.hxx>
#include <TDataStd_Name.hxx>
#include <TDocStd_Document.hxx>
#include <TopExp.hxx>
#include <TopExp_Explorer.hxx>
#include <TopTools_IndexedDataMapOfShapeListOfShape.hxx>
#include <TopTools_IndexedMapOfShape.hxx>
#include <TopTools_ListOfShape.hxx>
#include <TopoDS.hxx>
#include <TopoDS_Compound.hxx>
#include <TopoDS_Edge.hxx>
#include <TopoDS_Face.hxx>
#include <TopoDS_Shape.hxx>
#include <TopoDS_Vertex.hxx>
#include <TopoDS_Wire.hxx>
#include <XCAFApp_Application.hxx>
#include <XCAFDoc_DocumentTool.hxx>
#include <XCAFDoc_ShapeTool.hxx>

#include <algorithm>
#include <atomic>
#include <cmath>
#include <map>
#include <mutex>
#include <stdexcept>
#include <string>
#include <array>
#include <vector>

namespace pm { namespace mimesh {

class OccGeom final : public kern::Geom
{
  public:
    // ---- ice aktarma
    void importShapes(const std::string& fileName, kern::vectorpair& outDimTags, const bool highestDimOnly, const std::string& format) override
    {
        std::string fmt = format;
        if (fmt.empty())
        {
            std::string ext = fileName.substr(fileName.find_last_of('.') + 1);
            std::transform(ext.begin(), ext.end(), ext.begin(), [](unsigned char c) { return char(std::tolower(c)); });
            fmt = ext == "stp" || ext == "step" ? "step" : ext == "brep" || ext == "brp" ? "brep" : ext;
        }
        TopoDS_Shape root;
        std::map<int, std::string> solidNames; // TopExp_Explorer SOLID order -> XCAF label name
        if (fmt == "step")
        {
            root = readStep(fileName, solidNames);
            if (root.IsNull() || !TopExp_Explorer(root, TopAbs_SOLID).More())
            {
                // katilari ortak yuz paylasan STEP (NON_MANIFOLD_SURFACE_SHAPE_REPRESENTATION): OCCT bunu varsayilan ayarda
                // kati olarak okumaz.  Yalniz kati bulunamadiginda ve daha cok kati veriyorsa bu ayarla yeniden okunur.
                const int before = Interface_Static::IVal("read.step.nonmanifold");
                Interface_Static::SetIVal("read.step.nonmanifold", 1);
                std::map<int, std::string> names2;
                TopoDS_Shape r2;
                auto kept = pendingFaceNames_;
                pendingFaceNames_.clear();
                try { r2 = readStep(fileName, names2); }
                catch (const std::exception&) { r2.Nullify(); }
                Interface_Static::SetIVal("read.step.nonmanifold", before);
                if (!r2.IsNull() && TopExp_Explorer(r2, TopAbs_SOLID).More()) root = r2, solidNames = names2;
                else pendingFaceNames_ = kept;
            }
        }
        else if (fmt == "brep")
        {
            BRep_Builder bb;
            if (!BRepTools::Read(root, fileName.c_str(), bb)) throw std::runtime_error("MiMesh: BREP okunamadi: " + fileName);
        }
        else throw std::runtime_error("MiMesh: desteklenmeyen CAD bicimi '" + fmt + "' (step | brep)");
        if (root.IsNull()) throw std::runtime_error("MiMesh: dosyada sekil yok: " + fileName);

        // en yuksek boyutlu varliklar
        static const TopAbs_ShapeEnum kType[4] = {TopAbs_VERTEX, TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID};
        int top = -1;
        for (int d = 3; d >= 0 && top < 0; --d)
            if (TopExp_Explorer(root, kType[d]).More()) top = d;
        if (top < 0) throw std::runtime_error("MiMesh: dosyada varlik yok: " + fileName);
        TopoDS_Compound comp;
        BRep_Builder cb;
        cb.MakeCompound(comp);
        if (highestDimOnly)
        {
            TopTools_IndexedMapOfShape tops;
            TopExp::MapShapes(root, kType[top], tops);
            for (int i = 1; i <= tops.Extent(); ++i) cb.Add(comp, tops(i));
        }
        else cb.Add(comp, root);

        TopTools_IndexedDataMapOfShapeListOfShape vToE;
        TopExp::MapShapesAndAncestors(comp, TopAbs_VERTEX, TopAbs_EDGE, vToE);
        outDimTags.clear();
        for (int d = top; d >= 0; --d)
        {
            TopTools_IndexedMapOfShape m;
            TopExp::MapShapes(comp, kType[d], m);
            for (int i = 1; i <= m.Extent(); ++i)
            {
                const TopoDS_Shape& s = m(i);
                if (index_[d].Contains(s)) continue;
                if (d == 0 && top > 0 && (!vToE.Contains(s) || vToE.FindFromKey(s).IsEmpty())) continue; // free vertex
                int tag = add(d, s);
                if (d == top) outDimTags.push_back({d, tag});
                if (d == 3)
                {
                    auto it = solidNames.find(i);
                    if (it != solidNames.end()) name_[{3, tag}] = it->second;
                }
            }
        }
    }

    void synchronize() override {}

    // ---- kutle, agirlik merkezi
    void getMass(const int dim, const int tag, double& mass) override { mass = props(dim, tag).Mass(); }
    void getCenterOfMass(const int dim, const int tag, double& x, double& y, double& z) override
    {
        if (dim == 0)
        {
            gp_Pnt p = BRep_Tool::Pnt(TopoDS::Vertex(shape(0, tag)));
            x = p.X(), y = p.Y(), z = p.Z();
            return;
        }
        gp_Pnt c = props(dim, tag).CentreOfMass();
        x = c.X(), y = c.Y(), z = c.Z();
    }

    // ---- imprinting points (polyMesher: the missing CAD vertices of periodic face pairs, then fragment(volumes, points))
    int addPoint(const double x, const double y, const double z, const double, const int tag) override
    {
        if (tag > 0) throw std::runtime_error("MiMesh: addPoint verilen numarayla desteklenmiyor");
        return add(0, BRepBuilderAPI_MakeVertex(gp_Pnt(x, y, z)).Vertex());
    }
    // General fuse of the objects and tools (OCCT Boolean "builder" algorithm). Numbering: an entity whose image is one
    // shape keeps its tag (polyMesher requires the faces and volumes to keep theirs); a split entity's first image keeps
    // the tag, the others and every new shape get new tags; tool points become the vertices they merged into.
    void fragment(const kern::vectorpair& objectDimTags, const kern::vectorpair& toolDimTags, kern::vectorpair& outDimTags, std::vector<kern::vectorpair>& outDimTagsMap,
                  const int tag, const bool removeObject, const bool removeTool) override
    {
        if (tag > 0 || !removeObject || !removeTool) throw std::runtime_error("MiMesh: fragment yalniz varsayilan secenekle (tag -1, nesne ve arac silinir)");
        BRepAlgoAPI_BuilderAlgo b;
        TopTools_ListOfShape args;
        for (auto* v : {&objectDimTags, &toolDimTags})
            for (auto& [d, t] : *v) args.Append(shape(d, std::abs(t)));
        b.SetArguments(args);
        b.SetRunParallel(false);
        b.Build();
        if (!b.IsDone() || b.HasErrors()) throw std::runtime_error("MiMesh: fragment (OCCT genel birlestirme) basarisiz");
        const TopoDS_Shape R = b.Shape();
        TopTools_IndexedMapOfShape inR[4];
        for (int d = 0; d <= 3; ++d) TopExp::MapShapes(R, type(d), inR[d]);
        // images of the old entities, highest dimension first
        std::map<std::pair<int, int>, std::vector<int>> img; // old (dim, tag) -> tags of its images
        for (int d = 3; d >= 0; --d)
        {
            const std::size_t n = ent_[d].size();
            for (std::size_t i = 0; i < n; ++i)
            {
                if (!alive_[d][i]) continue;
                const TopoDS_Shape old = ent_[d][i];
                if (inR[d].Contains(old)) { img[{d, int(i) + 1}] = {int(i) + 1}; continue; } // untouched
                const TopTools_ListOfShape& L = b.Modified(old);
                std::vector<int> mine;
                bool first = true;
                for (TopTools_ListIteratorOfListOfShape it(L); it.More(); it.Next())
                {
                    const TopoDS_Shape& s = it.Value();
                    if (s.ShapeType() != type(d) || !inR[d].Contains(s)) continue;
                    if (int t0 = tagOf(d, s); t0 && t0 != int(i) + 1) { mine.push_back(t0); continue; } // already an image of another
                    if (first)
                    {
                        ent_[d][i] = s, bind(d, s, int(i) + 1), geo_[d][i].reset(new GeoCache);
                        mine.push_back(int(i) + 1), first = false;
                    }
                    else mine.push_back(add(d, s));
                }
                if (first) alive_[d][i] = 0; // deleted, or only merged into shapes of other entities
                img[{d, int(i) + 1}] = mine;
            }
        }
        // shapes of the result that no entity holds yet (new vertices, edge pieces)
        for (int d = 3; d >= 0; --d)
            for (int i = 1; i <= inR[d].Extent(); ++i)
                if (!tagOf(d, inR[d](i))) add(d, inR[d](i));
        // entities no longer in the result
        for (int d = 0; d <= 3; ++d)
            for (std::size_t i = 0; i < ent_[d].size(); ++i)
                if (alive_[d][i] && !inR[d].Contains(ent_[d][i])) alive_[d][i] = 0;
        for (auto& c : upCache_) c.valid = false;
        outDimTags.clear(), outDimTagsMap.clear();
        for (auto* v : {&objectDimTags, &toolDimTags})
            for (auto& [d, t] : *v)
            {
                kern::vectorpair m;
                for (int x : img[{d, std::abs(t)}]) m.push_back({d, x}), outDimTags.push_back({d, x});
                outDimTagsMap.push_back(m);
            }
        std::sort(outDimTags.begin(), outDimTags.end());
        outDimTags.erase(std::unique(outDimTags.begin(), outDimTags.end()), outDimTags.end());
    }
    // the OCCT shape of an entity (Gmsh-free kernel: display triangulation)
    const TopoDS_Shape& entityShape(int d, int tag) const { return shape(d, tag); }

    // ---- silme
    void removeShapes(const kern::vectorpair& dimTags, const bool recursive) override { remove(dimTags, recursive); }
    void removeEntities(const kern::vectorpair& dimTags, const bool recursive) override { remove(dimTags, recursive); }
    void setVisibility(const kern::vectorpair&, const int, const bool) override {}

    // ---- topoloji
    void getEntities(kern::vectorpair& dimTags, const int dim) override
    {
        dimTags.clear();
        for (int d = 0; d <= 3; ++d)
        {
            if (dim >= 0 && d != dim) continue;
            for (size_t i = 0; i < ent_[d].size(); ++i)
                if (alive_[d][i]) dimTags.push_back({d, int(i) + 1});
        }
    }

    void getBoundary(const kern::vectorpair& dimTags, kern::vectorpair& outDimTags, const bool combined, const bool oriented, const bool recursive) override
    {
        outDimTags.clear();
        if (recursive)
        {
            // every point on the boundary, in increasing order of first appearance
            std::vector<int> seen;
            for (auto& [d, t] : dimTags)
            {
                if (d == 0) continue;
                TopTools_IndexedMapOfShape m;
                TopExp::MapShapes(shape(d, std::abs(t)), TopAbs_VERTEX, m);
                for (int i = 1; i <= m.Extent(); ++i)
                {
                    int vt = tagOf(0, m(i));
                    if (vt > 0 && std::find(seen.begin(), seen.end(), vt) == seen.end()) seen.push_back(vt);
                }
            }
            for (int vt : seen) outDimTags.push_back({0, vt});
            return;
        }
        if (!combined)
        {
            for (auto& [d, t] : dimTags)
                for (int c : children(d, std::abs(t), true)) outDimTags.push_back({d - 1, oriented ? c : std::abs(c)});
            return;
        }
        // combined: an entity bounding two input entities with opposite orientations is interior and cancels
        std::map<std::pair<int, int>, int> sum;
        std::vector<std::pair<int, int>> order;
        for (auto& [d, t] : dimTags)
            for (int c : children(d, std::abs(t), true))
            {
                std::pair<int, int> k{d - 1, std::abs(c)};
                if (!sum.count(k)) order.push_back(k);
                sum[k] += c > 0 ? 1 : -1;
            }
        for (auto& k : order)
        {
            int s = sum[k];
            if (s == 0) continue;
            outDimTags.push_back({k.first, oriented && s < 0 ? -k.second : k.second});
        }
    }

    void getAdjacencies(const int dim, const int tag, std::vector<int>& upward, std::vector<int>& downward) override
    {
        upward.clear(), downward.clear();
        if (dim < 3)
        {
            shape(dim, tag); // throws for a missing entity
            // parents of every entity of this dimension, rebuilt when the entities of either dimension change
            auto& c = upCache_[dim];
            std::size_t sig = ent_[dim].size() * 1000003u + ent_[dim + 1].size();
            for (int d : {dim, dim + 1})
                for (char a : alive_[d]) sig = sig * 31u + std::size_t(a);
            if (!c.valid || c.sig != sig)
            {
                c.up.assign(ent_[dim].size(), {});
                for (size_t i = 0; i < ent_[dim + 1].size(); ++i)
                {
                    if (!alive_[dim + 1][i]) continue;
                    TopTools_IndexedMapOfShape m;
                    TopExp::MapShapes(ent_[dim + 1][i], type(dim), m);
                    for (int k = 1; k <= m.Extent(); ++k)
                    {
                        const int t = tagOf(dim, m(k));
                        if (t > 0) c.up[std::size_t(t - 1)].push_back(int(i) + 1);
                    }
                }
                c.sig = sig, c.valid = true;
            }
            upward = c.up[std::size_t(tag - 1)];
        }
        if (dim > 0)
            for (int c : children(dim, tag, false)) downward.push_back(c);
    }

    void getBoundingBox(const int dim, const int tag, double& xmin, double& ymin, double& zmin, double& xmax, double& ymax, double& zmax) override
    {
        if (dim < 0) // the whole model: union of the boxes of its highest-dimensional entities (each with its own gap)
        {
            bool any = false;
            for (int d = 3; d >= 0 && !any; --d)
                for (size_t i = 0; i < ent_[d].size(); ++i)
                {
                    if (!alive_[d][i]) continue;
                    double a[6];
                    getBoundingBox(d, int(i) + 1, a[0], a[1], a[2], a[3], a[4], a[5]);
                    if (!any) xmin = a[0], ymin = a[1], zmin = a[2], xmax = a[3], ymax = a[4], zmax = a[5];
                    xmin = std::min(xmin, a[0]), ymin = std::min(ymin, a[1]), zmin = std::min(zmin, a[2]);
                    xmax = std::max(xmax, a[3]), ymax = std::max(ymax, a[4]), zmax = std::max(zmax, a[5]);
                    any = true;
                }
            if (!any) throw std::runtime_error("MiMesh: bos model");
            return;
        }
        Bnd_Box b;
        if (dim == 0)
        {
            gp_Pnt p = BRep_Tool::Pnt(TopoDS::Vertex(shape(0, tag))); // a point's box is the point itself
            xmin = xmax = p.X(), ymin = ymax = p.Y(), zmin = zmax = p.Z();
            return;
        }
        if (dim > 0) BRepBndLib::Add(shape(dim, tag), b, false);
        if (b.IsVoid()) throw std::runtime_error("MiMesh: bos sinir kutusu");
        b.Get(xmin, ymin, zmin, xmax, ymax, zmax);
    }

    void getType(const int dim, const int tag, std::string& entityType) override
    {
        if (dim == 0) entityType = "Point";
        else if (dim == 3) entityType = "Volume";
        else if (dim == 1)
        {
            if (BRep_Tool::Degenerated(TopoDS::Edge(shape(1, tag)))) { entityType = "Unknown"; return; } // no 3D curve
            GeomAdaptor_Curve c = curveAdaptor(tag);
            switch (c.GetType())
            {
            case GeomAbs_Line: entityType = "Line"; break;
            case GeomAbs_Circle: entityType = "Circle"; break;
            case GeomAbs_Ellipse: entityType = "Ellipse"; break;
            case GeomAbs_Hyperbola: entityType = "Hyperbola"; break;
            case GeomAbs_Parabola: entityType = "Parabola"; break;
            case GeomAbs_BezierCurve: entityType = "Bezier"; break;
            case GeomAbs_BSplineCurve: entityType = "BSpline"; break;
            case GeomAbs_OffsetCurve: entityType = "Offset"; break;
            default: entityType = "Unknown"; break;
            }
        }
        else
        {
            GeomAdaptor_Surface s(surface(tag));
            switch (s.GetType())
            {
            case GeomAbs_Plane: entityType = "Plane"; break;
            case GeomAbs_Cylinder: entityType = "Cylinder"; break;
            case GeomAbs_Cone: entityType = "Cone"; break;
            case GeomAbs_Sphere: entityType = "Sphere"; break;
            case GeomAbs_Torus: entityType = "Torus"; break;
            case GeomAbs_BezierSurface: entityType = "Bezier surface"; break;
            case GeomAbs_BSplineSurface: entityType = "BSpline surface"; break;
            case GeomAbs_SurfaceOfRevolution: entityType = "Surface of Revolution"; break;
            case GeomAbs_SurfaceOfExtrusion: entityType = "Surface of Extrusion"; break;
            case GeomAbs_OffsetSurface: entityType = "Offset surface"; break;
            default: entityType = "Other surface"; break;
            }
        }
    }

    void getEntityName(const int dim, const int tag, std::string& name) override
    {
        auto it = name_.find({dim, tag});
        name = it == name_.end() ? std::string() : it->second;
    }

    // ---- parametrik sorgular
    void getClosestPoint(const int dim, const int tag, const std::vector<double>& coord, std::vector<double>& closestCoord,
                         std::vector<double>& parametricCoord) override
    {
        closestCoord.clear(), parametricCoord.clear();
        for (size_t i = 0; i + 2 < coord.size(); i += 3)
        {
            gp_Pnt p(coord[i], coord[i + 1], coord[i + 2]);
            if (dim == 1)
            {
                double t = curveParam(tag, p);
                gp_Pnt q = curveAdaptor(tag).Value(t);
                closestCoord.insert(closestCoord.end(), {q.X(), q.Y(), q.Z()});
                parametricCoord.push_back(t);
            }
            else if (dim == 2)
            {
                double u, v;
                surfaceParam(tag, p, u, v);
                gp_Pnt q = surfProj(tag).S->Value(u, v);
                closestCoord.insert(closestCoord.end(), {q.X(), q.Y(), q.Z()});
                parametricCoord.insert(parametricCoord.end(), {u, v});
            }
            else throw std::runtime_error("MiMesh: getClosestPoint yalniz egri ve yuzey icin");
        }
    }

    void getParametrization(const int dim, const int tag, const std::vector<double>& coord, std::vector<double>& parametricCoord) override
    {
        std::vector<double> xyz;
        getClosestPoint(dim, tag, coord, xyz, parametricCoord);
    }

    void getParametrizationBounds(const int dim, const int tag, std::vector<double>& min, std::vector<double>& max) override
    {
        if (dim == 1)
        {
            double a, b;
            BRep_Tool::Range(TopoDS::Edge(shape(1, tag)), a, b);
            min = {a}, max = {b};
        }
        else if (dim == 2)
        {
            double u0, u1, v0, v1;
            ShapeAnalysis::GetFaceUVBounds(TopoDS::Face(shape(2, tag)), u0, u1, v0, v1);
            min = {u0, v0}, max = {u1, v1};
        }
        else min.clear(), max.clear();
    }

    void getValue(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& coord) override
    {
        coord.clear();
        if (dim == 0)
        {
            gp_Pnt p = BRep_Tool::Pnt(TopoDS::Vertex(shape(0, tag)));
            coord = {p.X(), p.Y(), p.Z()};
        }
        else if (dim == 1)
        {
            if (parametricCoord.empty()) return;
            // one adaptor for the call (its B-spline span cache depends on the span only, not on the parameter that
            // built it: the same values as a new adaptor per parameter)
            const GeomAdaptor_Curve c = curveAdaptor(tag);
            coord.reserve(3 * parametricCoord.size());
            for (double t : parametricCoord)
            {
                gp_Pnt p = c.Value(t);
                coord.insert(coord.end(), {p.X(), p.Y(), p.Z()});
            }
        }
        else if (dim == 2)
        {
            const Handle(Geom_Surface)& s = surface(tag);
            coord.reserve(3 * (parametricCoord.size() / 2));
            for (size_t i = 0; i + 1 < parametricCoord.size(); i += 2)
            {
                gp_Pnt p = s->Value(parametricCoord[i], parametricCoord[i + 1]);
                coord.insert(coord.end(), {p.X(), p.Y(), p.Z()});
            }
        }
    }

    void getCurvature(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& curvatures) override
    {
        curvatures.clear();
        if (dim == 1)
        {
            const Handle(Geom_Curve)& c = geo(1, tag).c;
            for (double t : parametricCoord)
            {
                if (c.IsNull()) { curvatures.push_back(0); continue; }
                GeomLProp_CLProps pr(c, t, 2, 1e-12);
                curvatures.push_back(pr.IsTangentDefined() ? std::abs(pr.Curvature()) : 0.0);
            }
        }
        else if (dim == 2)
        {
            const Handle(Geom_Surface)& s = surface(tag);
            for (size_t i = 0; i + 1 < parametricCoord.size(); i += 2)
            {
                GeomLProp_SLProps pr(s, parametricCoord[i], parametricCoord[i + 1], 2, 1e-12);
                curvatures.push_back(pr.IsCurvatureDefined() ? std::max(std::abs(pr.MaxCurvature()), std::abs(pr.MinCurvature())) : 0.0);
            }
        }
        else throw std::runtime_error("MiMesh: getCurvature yalniz egri ve yuzey icin");
    }

    void getPrincipalCurvatures(const int tag, const std::vector<double>& parametricCoord, std::vector<double>& curvatureMax,
                                std::vector<double>& curvatureMin, std::vector<double>& directionMax, std::vector<double>& directionMin) override
    {
        curvatureMax.clear(), curvatureMin.clear(), directionMax.clear(), directionMin.clear();
        const Handle(Geom_Surface)& s = surface(tag);
        for (size_t i = 0; i + 1 < parametricCoord.size(); i += 2)
        {
            GeomLProp_SLProps pr(s, parametricCoord[i], parametricCoord[i + 1], 2, 1e-12);
            if (!pr.IsCurvatureDefined())
            {
                curvatureMax.push_back(0), curvatureMin.push_back(0);
                directionMax.insert(directionMax.end(), {0, 0, 0}), directionMin.insert(directionMin.end(), {0, 0, 0});
                continue;
            }
            curvatureMax.push_back(pr.MaxCurvature()), curvatureMin.push_back(pr.MinCurvature());
            gp_Dir a(1, 0, 0), b(0, 1, 0);
            if (!pr.IsUmbilic()) pr.CurvatureDirections(a, b);
            directionMax.insert(directionMax.end(), {a.X(), a.Y(), a.Z()});
            directionMin.insert(directionMin.end(), {b.X(), b.Y(), b.Z()});
        }
    }

    // Faz 2 (yuzey ag ureticisi icin): birinci turevler, yuzey normali, egri / kose -> yuzey parametreleri
    void getDerivative(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& derivatives) override
    {
        derivatives.clear();
        if (dim == 1)
        {
            GeomAdaptor_Curve c = curveAdaptor(tag);
            for (double t : parametricCoord)
            {
                gp_Pnt p;
                gp_Vec d;
                c.D1(t, p, d);
                derivatives.insert(derivatives.end(), {d.X(), d.Y(), d.Z()});
            }
        }
        else if (dim == 2)
        {
            const Handle(Geom_Surface)& s = surface(tag);
            for (size_t i = 0; i + 1 < parametricCoord.size(); i += 2)
            {
                gp_Pnt p;
                gp_Vec du, dv;
                s->D1(parametricCoord[i], parametricCoord[i + 1], p, du, dv);
                derivatives.insert(derivatives.end(), {du.X(), du.Y(), du.Z(), dv.X(), dv.Y(), dv.Z()});
            }
        }
        else throw std::runtime_error("MiMesh: getDerivative yalniz egri ve yuzey icin");
    }

    // normal = du x dv / |du x dv|, yuz bilesikte ters yonluyse cevrilir (yuzun disari bakan yonu)
    void getNormal(const int tag, const std::vector<double>& parametricCoord, std::vector<double>& normals) override
    {
        normals.clear();
        const Handle(Geom_Surface)& s = surface(tag);
        const bool rev = shape(2, tag).Orientation() == TopAbs_REVERSED;
        for (size_t i = 0; i + 1 < parametricCoord.size(); i += 2)
        {
            gp_Pnt p;
            gp_Vec du, dv;
            s->D1(parametricCoord[i], parametricCoord[i + 1], p, du, dv);
            gp_Vec n = du.Crossed(dv);
            const double m = n.Magnitude();
            if (m > 0) n /= (rev ? -m : m);
            normals.insert(normals.end(), {n.X(), n.Y(), n.Z()});
        }
    }

    // dim 0: kosenin yuzdeki (u, v)'si; dim 1: egri parametrelerinin yuzdeki karsiliklari (pcurve). Dikis kenarinin iki
    // pcurve'u vardir; which ikisinden birini secer (Gmsh ile ayni secim, karsilastirmayla dogrulandi).
    void reparametrizeOnSurface(const int dim, const int tag, const std::vector<double>& parametricCoord, const int surfaceTag,
                                std::vector<double>& surfaceParametricCoord, const int which) override
    {
        surfaceParametricCoord.clear();
        // the occurrences of an edge in the face (explorer order); a seam edge occurs twice and which 0 is its LAST
        // occurrence, which 1 the first (the choice Gmsh makes, found by comparison)
        const TopoDS_Face f = TopoDS::Face(shape(2, surfaceTag));
        auto pcurveOf = [&](const TopoDS_Shape& e, int w, double& a, double& b) {
            std::vector<TopoDS_Edge> occ;
            for (TopExp_Explorer x(f, TopAbs_EDGE); x.More(); x.Next())
                if (x.Current().IsSame(e)) occ.push_back(TopoDS::Edge(x.Current()));
            if (occ.empty()) return Handle(Geom2d_Curve)();
            const TopoDS_Edge& use = occ.size() > 1 && w == 1 ? occ.front() : occ.back();
            return BRep_Tool::CurveOnSurface(use, f, a, b);
        };
        if (dim == 0)
        {
            // a vertex on a seam has two valid (u, v); Gmsh's choice there is not documented (the comparison accepts
            // either: same point on the surface)
            const TopoDS_Vertex v = TopoDS::Vertex(shape(0, tag));
            bool on = false;
            for (TopExp_Explorer x(f, TopAbs_VERTEX); x.More() && !on; x.Next()) on = x.Current().IsSame(v);
            if (!on) throw std::runtime_error("MiMesh: kose " + std::to_string(tag) + " yuz " + std::to_string(surfaceTag) + " uzerinde degil");
            gp_Pnt2d uv = BRep_Tool::Parameters(v, f);
            surfaceParametricCoord = {uv.X(), uv.Y()};
            return;
        }
        if (dim != 1) throw std::runtime_error("MiMesh: reparametrizeOnSurface yalniz kose ve egri icin");
        double a, b;
        Handle(Geom2d_Curve) pc = pcurveOf(shape(1, tag), which, a, b);
        if (pc.IsNull()) throw std::runtime_error("MiMesh: egri " + std::to_string(tag) + " yuz " + std::to_string(surfaceTag) + " uzerinde degil / pcurve'u yok");
        for (double t : parametricCoord)
        {
            gp_Pnt2d uv = pc->Value(t);
            surfaceParametricCoord.insert(surfaceParametricCoord.end(), {uv.X(), uv.Y()});
        }
    }

    // ---- MiMesh'e ozgu: STEP'te ADVANCED_FACE adi tasiyan yuzlerin adlari (Gmsh bunlari okumaz)
    const std::map<int, std::string>& stepFaceNames() const { return faceName_; }

  private:
    struct UpCache
    {
        bool valid = false;
        std::size_t sig = 0;
        std::vector<std::vector<int>> up;
    };
    UpCache upCache_[3];
    std::vector<TopoDS_Shape> ent_[4];
    std::vector<char> alive_[4];
    TopTools_IndexedMapOfShape index_[4];
    std::vector<int> indexTag_[4]; // index_[d] position (1-based) -> tag
    std::map<std::pair<int, int>, std::string> name_;
    std::map<int, std::string> faceName_;

    static TopAbs_ShapeEnum type(int d)
    {
        static const TopAbs_ShapeEnum t[4] = {TopAbs_VERTEX, TopAbs_EDGE, TopAbs_FACE, TopAbs_SOLID};
        return t[d];
    }

    // Geometry of a curve / face in the model's coordinates, kept per entity. BRep_Tool::Curve / ::Surface return a
    // transformed COPY of the geometry on every call when the shape carries a location (every entity of an assembly
    // STEP); the copy made once gives the same values. Filled on first use (any thread: flag + lock), dropped when
    // the entity's shape changes (add, fragment: one thread, no query running).
    struct GeoCache
    {
        std::atomic<int> ready{0};
        Handle(Geom_Curve) c;
        double a = 0, b = 0;
        Handle(Geom_Surface) s;
    };
    mutable std::vector<std::unique_ptr<GeoCache>> geo_[4];
    mutable std::mutex geoMutex_;
    const GeoCache& geo(int d, int tag) const
    {
        const TopoDS_Shape& sh = shape(d, tag);
        GeoCache& g = *geo_[d][std::size_t(tag - 1)];
        if (g.ready.load(std::memory_order_acquire) != 1)
        {
            std::lock_guard<std::mutex> lk(geoMutex_);
            if (g.ready.load(std::memory_order_relaxed) != 1)
            {
                if (d == 1) g.c = BRep_Tool::Curve(TopoDS::Edge(sh), g.a, g.b);
                else g.s = BRep_Tool::Surface(TopoDS::Face(sh));
                g.ready.store(1, std::memory_order_release);
            }
        }
        return g;
    }

    int add(int d, const TopoDS_Shape& s)
    {
        ent_[d].push_back(s);
        geo_[d].emplace_back(new GeoCache);
        alive_[d].push_back(1);
        int tag = int(ent_[d].size());
        bind(d, s, tag);
        return tag;
    }
    // shape -> tag (a shape seen before is re-pointed)
    void bind(int d, const TopoDS_Shape& s, int tag)
    {
        if (const int i = index_[d].FindIndex(s)) indexTag_[d][std::size_t(i - 1)] = tag;
        else index_[d].Add(s), indexTag_[d].push_back(tag);
    }

    const TopoDS_Shape& shape(int d, int tag) const
    {
        if (d < 0 || d > 3 || tag < 1 || tag > int(ent_[d].size()) || !alive_[d][tag - 1])
            throw std::runtime_error("MiMesh: varlik yok (" + std::to_string(d) + ", " + std::to_string(tag) + ")");
        return ent_[d][tag - 1];
    }

    int tagOf(int d, const TopoDS_Shape& s) const
    {
        int i = index_[d].FindIndex(s);
        if (i == 0) return 0;
        int tag = indexTag_[d][i - 1];
        return alive_[d][tag - 1] ? tag : 0;
    }

    // signed direct children: volume -> faces, face -> edges, edge -> vertices (begin, end), in explorer order
    std::vector<int> children(int d, int tag, bool sign) const
    {
        std::vector<int> out;
        const TopoDS_Shape s = shape(d, tag).Oriented(TopAbs_FORWARD); // orientation relative to the entity's own parametrization
        if (d == 1)
        {
            TopoDS_Vertex a, b;
            TopExp::Vertices(TopoDS::Edge(s), a, b);
            for (auto& v : {a, b})
                if (!v.IsNull())
                    if (int t = tagOf(0, v)) out.push_back(t);
            return out;
        }
        if (d == 2)
        {
            // edges of each wire in stored order, signed by their use in the face; a wire used reversed in the face is
            // walked backwards so that the loop keeps its direction
            const TopoDS_Face f = TopoDS::Face(s);
            for (TopExp_Explorer w(f, TopAbs_WIRE); w.More(); w.Next())
            {
                std::vector<int> loop;
                for (TopExp_Explorer x(w.Current(), TopAbs_EDGE); x.More(); x.Next())
                {
                    int t = tagOf(1, x.Current());
                    if (!t) continue;
                    bool rev = x.Current().Orientation() == TopAbs_REVERSED;
                    loop.push_back(sign && rev ? -t : t);
                }
                if (w.Current().Orientation() == TopAbs_REVERSED) std::reverse(loop.begin(), loop.end());
                out.insert(out.end(), loop.begin(), loop.end());
            }
            return out;
        }
        for (TopExp_Explorer x(s, type(d - 1)); x.More(); x.Next())
        {
            int t = tagOf(d - 1, x.Current());
            if (!t) continue;
            bool rev = x.Current().Orientation() == TopAbs_REVERSED;
            out.push_back(sign && rev ? -t : t);
        }
        return out;
    }

    void remove(const kern::vectorpair& dimTags, bool recursive)
    {
        for (auto& [d, t] : dimTags)
        {
            const TopoDS_Shape s = shape(d, std::abs(t));
            alive_[d][std::abs(t) - 1] = 0;
            if (!recursive) continue;
            for (int c = d - 1; c >= 0; --c)
            {
                TopTools_IndexedMapOfShape m;
                TopExp::MapShapes(s, type(c), m);
                for (int i = 1; i <= m.Extent(); ++i)
                {
                    int ct = tagOf(c, m(i));
                    if (!ct) continue;
                    bool used = false; // still on the boundary of a live higher-dimensional entity
                    for (int u = c + 1; u <= 3 && !used; ++u)
                        for (size_t j = 0; j < ent_[u].size() && !used; ++j)
                        {
                            if (!alive_[u][j]) continue;
                            TopTools_IndexedMapOfShape mu;
                            TopExp::MapShapes(ent_[u][j], type(c), mu);
                            used = mu.Contains(m(i));
                        }
                    if (!used) alive_[c][ct - 1] = 0;
                }
            }
        }
    }

    GProp_GProps props(int dim, int tag) const
    {
        const TopoDS_Shape& s = shape(dim, tag);
        // the last result of this thread (getMass and getCenterOfMass of one entity follow each other; the
        // integration is the costly part). The shape itself is compared: a changed model computes again.
        struct Last
        {
            const void* self = nullptr;
            int dim = -1, tag = 0;
            TopoDS_Shape s;
            GProp_GProps g;
        };
        thread_local Last last;
        if (last.self == this && last.dim == dim && last.tag == tag && last.s.IsEqual(s)) return last.g;
        GProp_GProps g;
        if (dim == 3) BRepGProp::VolumeProperties(s, g);
        else if (dim == 2) BRepGProp::SurfaceProperties(s, g);
        else if (dim == 1) BRepGProp::LinearProperties(s, g);
        else throw std::runtime_error("MiMesh: noktanin kutlesi yok");
        last.self = this, last.dim = dim, last.tag = tag, last.s = s, last.g = g;
        return g;
    }

    GeomAdaptor_Curve curveAdaptor(int tag) const
    {
        const GeoCache& g = geo(1, tag);
        if (g.c.IsNull()) throw std::runtime_error("MiMesh: egrinin 3B geometrisi yok (" + std::to_string(tag) + ")");
        return GeomAdaptor_Curve(g.c, g.a, g.b);
    }

    const Handle(Geom_Surface)& surface(int tag) const { return geo(2, tag).s; }

    // projections reuse one initialised projector per curve / surface and thread (OCCT samples the geometry when a
    // projector is initialised, the costly part; Perform on an initialised projector gives the same result)
    double curveParam(int tag, const gp_Pnt& p) const
    {
        const TopoDS_Edge E = TopoDS::Edge(shape(1, tag));
        struct Pc
        {
            TopoDS_Edge e;
            Handle(Geom_Curve) c;
            double a = 0, b = 0;
            GeomAPI_ProjectPointOnCurve pr;
        };
        // keyed by geometry object and tag; the edge itself is compared, so a reloaded model rebuilds the projector
        thread_local std::map<std::pair<const void*, int>, std::unique_ptr<Pc>> cache;
        auto& slot = cache[{this, tag}];
        if (!slot || !slot->e.IsEqual(E))
        {
            slot.reset(new Pc);
            slot->e = E;
            slot->c = BRep_Tool::Curve(E, slot->a, slot->b);
            slot->pr.Init(slot->c, slot->a, slot->b);
        }
        const Handle(Geom_Curve)& c = slot->c;
        const double a = slot->a, b = slot->b;
        GeomAPI_ProjectPointOnCurve& pr = slot->pr;
        // nearest of the orthogonal feet inside the range and the two ends (an end can be nearer than every foot)
        double best = c->Value(a).SquareDistance(p) <= c->Value(b).SquareDistance(p) ? a : b;
        double bd = c->Value(best).SquareDistance(p);
        pr.Perform(p);
        if (pr.NbPoints() > 0)
        {
            const double t = pr.LowerDistanceParameter(), d = c->Value(t).SquareDistance(p);
            if (d <= bd) best = t;
        }
        return best;
    }

    // Per-face projection state, cached per thread. OCCT's global extrema
    // search (GeomAPI_ProjectPointOnSurf) costs ~0.6 ms per call on B-spline
    // faces; for free-form surfaces we start Newton from the nearest sample of
    // a fixed uv grid and fall back to the global search only when it fails.
    struct SurfProj
    {
        TopoDS_Face f;
        Handle(Geom_Surface) S;
        GeomAPI_ProjectPointOnSurf all;
        bool freeForm = false;
        double u0 = 0, u1 = 0, v0 = 0, v1 = 0;
        static constexpr int N = 17;
        std::vector<gp_Pnt> grid; // N x N
    };

    SurfProj& surfProj(int tag) const
    {
        const TopoDS_Face Fc = TopoDS::Face(shape(2, tag));
        thread_local std::map<std::pair<const void*, int>, std::unique_ptr<SurfProj>> cache;
        auto& slot = cache[{this, tag}];
        if (!slot || !slot->f.IsEqual(Fc))
        {
            slot.reset(new SurfProj);
            slot->f = Fc;
            slot->S = BRep_Tool::Surface(Fc);
            double bu0, bu1, bv0, bv1;
            slot->S->Bounds(bu0, bu1, bv0, bv1); // whole (untrimmed) surface, as the (P,S) constructor
            slot->all.Init(slot->S, bu0, bu1, bv0, bv1);
            ShapeAnalysis::GetFaceUVBounds(Fc, slot->u0, slot->u1, slot->v0, slot->v1);
            GeomAdaptor_Surface ad(slot->S);
            const GeomAbs_SurfaceType ty = ad.GetType();
            slot->freeForm = ty == GeomAbs_BSplineSurface || ty == GeomAbs_BezierSurface || ty == GeomAbs_OffsetSurface ||
                             ty == GeomAbs_SurfaceOfRevolution || ty == GeomAbs_SurfaceOfExtrusion || ty == GeomAbs_OtherSurface;
            if (slot->freeForm)
            {
                const int N = SurfProj::N;
                slot->grid.resize(size_t(N) * N);
                for (int i = 0; i < N; ++i)
                    for (int j = 0; j < N; ++j)
                        slot->grid[size_t(i) * N + j] = slot->S->Value(slot->u0 + (slot->u1 - slot->u0) * i / (N - 1),
                                                                       slot->v0 + (slot->v1 - slot->v0) * j / (N - 1));
            }
        }
        return *slot;
    }

    // Newton on f(u,v) = |S(u,v)-p|^2 / 2 inside the face uv box; true when it
    // reaches a stationary point that is a local minimum.
    static bool newtonProject(const SurfProj& sp, const gp_Pnt& p, double& u, double& v)
    {
        const double du = sp.u1 - sp.u0, dv = sp.v1 - sp.v0;
        for (int it = 0; it < 40; ++it)
        {
            gp_Pnt q;
            gp_Vec Su, Sv, Suu, Svv, Suv;
            sp.S->D2(u, v, q, Su, Sv, Suu, Svv, Suv);
            const gp_Vec r(p, q);
            const double gu = r.Dot(Su), gv = r.Dot(Sv);
            const double a = Su.Dot(Su) + r.Dot(Suu), b = Su.Dot(Sv) + r.Dot(Suv), c = Sv.Dot(Sv) + r.Dot(Svv);
            const double det = a * c - b * b;
            double su, sv;
            if (a > 0 && det > 1e-300 * (a * c + 1e-300)) su = -(c * gu - b * gv) / det, sv = -(a * gv - b * gu) / det;
            else
            {   // not convex here: gradient step scaled by first fundamental form
                const double e = Su.Dot(Su), g = Sv.Dot(Sv);
                if (e <= 0 || g <= 0) return false;
                su = -gu / e, sv = -gv / g;
            }
            // limit the step to a quarter of the box
            const double lim = 0.25;
            if (std::fabs(su) > lim * du) sv *= lim * du / std::fabs(su), su = std::copysign(lim * du, su);
            if (std::fabs(sv) > lim * dv) su *= lim * dv / std::fabs(sv), sv = std::copysign(lim * dv, sv);
            const double nu = std::min(sp.u1, std::max(sp.u0, u + su)), nv = std::min(sp.v1, std::max(sp.v0, v + sv));
            const double moved = std::fabs(nu - u) / (du > 0 ? du : 1) + std::fabs(nv - v) / (dv > 0 ? dv : 1);
            u = nu, v = nv;
            if (moved < 1e-12)
            {
                // converged: interior stationary point or a clamped one whose
                // gradient points out of the box
                gp_Pnt q2;
                gp_Vec Su2, Sv2;
                sp.S->D1(u, v, q2, Su2, Sv2);
                const gp_Vec r2(p, q2);
                const double g2u = r2.Dot(Su2), g2v = r2.Dot(Sv2);
                // (the second term: rounding of the point coordinates, which on a large model exceeds the first one near the surface)
                const double tol = (1e-9 * (r2.Magnitude() + 1e-12) + 8.9e-16 * (std::fabs(p.X()) + std::fabs(p.Y()) + std::fabs(p.Z()))) *
                                   std::sqrt(Su2.Dot(Su2) + Sv2.Dot(Sv2));
                // on the surface (the residual is rounding noise in an arbitrary direction): converged
                if (r2.Magnitude() <= 1e-10 * (std::sqrt(Su2.Dot(Su2)) * du + std::sqrt(Sv2.Dot(Sv2)) * dv)) return true;
                const bool okU = std::fabs(g2u) <= tol || (u <= sp.u0 && g2u > 0) || (u >= sp.u1 && g2u < 0);
                const bool okV = std::fabs(g2v) <= tol || (v <= sp.v0 && g2v > 0) || (v >= sp.v1 && g2v < 0);
                return okU && okV;
            }
        }
        return false;
    }

    void surfaceParam(int tag, const gp_Pnt& p, double& u, double& v) const
    {
        SurfProj& sp = surfProj(tag);
        if (sp.freeForm)
        {
            const int N = SurfProj::N;
            size_t best = 0;
            double bd = 1e300;
            for (size_t k = 0; k < sp.grid.size(); ++k)
            {
                const double d = sp.grid[k].SquareDistance(p);
                if (d < bd) bd = d, best = k;
            }
            u = sp.u0 + (sp.u1 - sp.u0) * double(best / N) / (N - 1);
            v = sp.v0 + (sp.v1 - sp.v0) * double(best % N) / (N - 1);
            if (newtonProject(sp, p, u, v) && sp.S->Value(u, v).SquareDistance(p) <= bd * (1 + 1e-12)) return;
            // the nearest sample was a poor start (a pole, or Newton ran into the border of the box): the next nearest
            // ones, before the global search (a thousand times slower on a large B-spline face)
            std::array<std::pair<double, size_t>, 6> nearest;
            nearest.fill({1e300, size_t(0)});
            for (size_t k = 0; k < sp.grid.size(); ++k)
            {
                std::pair<double, size_t> x{sp.grid[k].SquareDistance(p), k};
                if (k == best || !(x < nearest.back())) continue;
                for (auto& n : nearest)
                    if (x < n) std::swap(x, n);
            }
            for (const auto& n : nearest)
            {
                if (n.first >= 1e300) break;
                u = sp.u0 + (sp.u1 - sp.u0) * double(n.second / N) / (N - 1);
                v = sp.v0 + (sp.v1 - sp.v0) * double(n.second % N) / (N - 1);
                if (newtonProject(sp, p, u, v) && sp.S->Value(u, v).SquareDistance(p) <= bd * (1 + 1e-12)) return;
            }
        }
        sp.all.Perform(p);
        if (sp.all.NbPoints() > 0) return sp.all.LowerDistanceParameters(u, v);
        GeomAPI_ProjectPointOnSurf pr(p, sp.S, sp.u0, sp.u1, sp.v0, sp.v1);
        if (pr.NbPoints() > 0) return pr.LowerDistanceParameters(u, v);
        throw std::runtime_error("MiMesh: nokta yuzeye izdusurulemedi (" + std::to_string(tag) + ")");
    }

    TopoDS_Shape readStep(const std::string& file, std::map<int, std::string>& solidNames)
    {
        Handle(XCAFApp_Application) app = XCAFApp_Application::GetApplication();
        Handle(TDocStd_Document) doc;
        app->NewDocument("MDTV-XCAF", doc);
        STEPCAFControl_Reader r;
        r.SetNameMode(true);
        if (r.ReadFile(file.c_str()) != IFSelect_RetDone) throw std::runtime_error("MiMesh: STEP okunamadi: " + file);
        if (!r.Transfer(doc)) throw std::runtime_error("MiMesh: STEP aktarilamadi: " + file);
        Handle(XCAFDoc_ShapeTool) st = XCAFDoc_DocumentTool::ShapeTool(doc->Main());
        TDF_LabelSequence free;
        st->GetFreeShapes(free);
        BRep_Builder bb;
        TopoDS_Compound all;
        bb.MakeCompound(all);
        std::vector<std::pair<TopoDS_Shape, std::string>> named;
        for (int i = 1; i <= free.Length(); ++i)
        {
            TopoDS_Shape s = XCAFDoc_ShapeTool::GetShape(free.Value(i));
            bb.Add(all, s);
            named.push_back({s, labelName(free.Value(i))});
            // named sub-shapes (faces): MiMesh extra, Gmsh does not read them
            TDF_LabelSequence subs;
            XCAFDoc_ShapeTool::GetSubShapes(free.Value(i), subs);
            for (int k = 1; k <= subs.Length(); ++k)
            {
                TopoDS_Shape f = XCAFDoc_ShapeTool::GetShape(subs.Value(k));
                std::string n = labelName(subs.Value(k));
                if (!n.empty() && f.ShapeType() == TopAbs_FACE) pendingFaceNames_.push_back({f, n});
            }
        }
        TopoDS_Shape root = free.Length() == 1 ? XCAFDoc_ShapeTool::GetShape(free.Value(1)) : TopoDS_Shape(all);
        // solid names: the XCAF path "Shapes/<assembly>/<component>/<part>" of the shape that holds the solid
        TopTools_IndexedMapOfShape solids;
        TopExp::MapShapes(root, TopAbs_SOLID, solids);
        std::map<int, std::string> byIndex;
        for (int i = 1; i <= free.Length(); ++i)
            nameSolids(free.Value(i), XCAFDoc_ShapeTool::GetShape(free.Value(i)), "Shapes", solids, byIndex);
        solidNames = byIndex;
        return root;
    }

    std::vector<std::pair<TopoDS_Shape, std::string>> pendingFaceNames_;

    // label: a shape label (part or assembly) or a component; located: its shape placed in the model
    static void nameSolids(const TDF_Label& label, const TopoDS_Shape& located, const std::string& parent, const TopTools_IndexedMapOfShape& solids,
                           std::map<int, std::string>& byIndex)
    {
        std::string path = parent + "/" + labelName(label);
        if (XCAFDoc_ShapeTool::IsReference(label))
        {
            TDF_Label ref;
            XCAFDoc_ShapeTool::GetReferredShape(label, ref);
            return nameSolids(ref, located, path, solids, byIndex);
        }
        if (XCAFDoc_ShapeTool::IsAssembly(label))
        {
            TDF_LabelSequence comps;
            XCAFDoc_ShapeTool::GetComponents(label, comps);
            for (int k = 1; k <= comps.Length(); ++k)
                nameSolids(comps.Value(k), XCAFDoc_ShapeTool::GetShape(comps.Value(k)), path, solids, byIndex);
            return;
        }
        for (TopExp_Explorer x(located, TopAbs_SOLID); x.More(); x.Next())
            if (int i = solids.FindIndex(x.Current()); i > 0 && !byIndex.count(i)) byIndex[i] = path;
    }

    static std::string labelName(const TDF_Label& l)
    {
        Handle(TDataStd_Name) n;
        if (!l.FindAttribute(TDataStd_Name::GetID(), n)) return std::string();
        TCollection_AsciiString a(n->Get());
        return a.ToCString();
    }

  public:
    // resolves the STEP face names against the face tags (call after importShapes)
    void resolveFaceNames()
    {
        for (auto& [f, n] : pendingFaceNames_)
            if (int t = tagOf(2, f)) faceName_[t] = n;
    }
};

}} // namespace pm::mimesh

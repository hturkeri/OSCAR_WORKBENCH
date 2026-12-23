// mimesh/mm_pure.hpp - 'mesher mimesh': Gmsh'siz ag cekirdegi (yalniz PM_OCCT ile; mimesh/mm_occ.cpp derleme biriminde)
//
// Dort arayuzun (pm_kernel.hpp) hepsi MiMesh'tir; Gmsh hicbir asamada cagrilmaz (polyMesher bu secenekte Gmsh'i
// baslatmaz bile, bu yuzden kacak bir Gmsh cagrisi "Gmsh has not been initialized" hatasiyla hemen gorunur):
//   Session  secenekler (Gmsh adlari ve varsayilanlariyla bir tablo), modeller, gunluk; surfaceSave / surfaceLoad icin
//            .msh yazma / okuma MiMesh deposunun kendi ikili kaydidir, .stl yazma (CAD gorunumu) OCCT ucgenlemesidir
//   Geom     OCCT (mm_geom.hpp) + depoya addDiscreteEntity ile eklenen varliklar
//   Store    MiMesh deposu (mm_store.hpp), model basina
//   Mesher   HybridMesher siki kipte (mm_hybrid.hpp): egri, yuz, periyodik kopya ve tet MiMesh'te; MiMesh'in aglayamadigi bir
//            varlik acik hatayla durur (arka uc yok)
#pragma once
#include "mm_geom.hpp"
#include "mm_hybrid.hpp"
#include "mm_store.hpp"

#include <BRepMesh_IncrementalMesh.hxx>
#include <BRep_Builder.hxx>
#include <BRep_Tool.hxx>
#include <TopoDS_Compound.hxx>
#include <Poly_Triangulation.hxx>
#include <TopLoc_Location.hxx>

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <map>
#include <memory>
#include <sstream>
#include <string>
#ifdef __GLIBC__
#include <malloc.h> // mallopt
#endif

namespace pm { namespace mimesh {

// one Gmsh-free model: its CAD (OCCT) and its mesh store
struct PureModel
{
    OccGeom occ;
    Store store{occ};
};

class PureModels
{
  public:
    PureModel& cur()
    {
        auto it = m_.find(cur_);
        if (it == m_.end()) it = m_.emplace(cur_, std::make_unique<PureModel>()).first;
        return *it->second;
    }
    const std::string& name() const { return cur_; }
    void add(const std::string& n)
    {
        m_[n] = std::make_unique<PureModel>();
        cur_ = n;
    }
    void removeCurrent()
    {
        m_.erase(cur_);
        cur_ = m_.empty() ? std::string() : m_.begin()->first;
    }
    void setCurrent(const std::string& n) { cur_ = n; }
    void clear()
    {
        m_.clear();
        cur_.clear();
    }

  private:
    std::map<std::string, std::unique_ptr<PureModel>> m_;
    std::string cur_;
};

// kern::Geom: the current model's OCCT geometry, plus the discrete entities of its store
class PureGeom final : public kern::Geom, public ParallelGeomSource
{
  public:
    explicit PureGeom(PureModels& m) : m_(m) {}
    kern::Geom* parallelGeom() override { return &m_.cur().occ; }

    void importShapes(const std::string& fileName, kern::vectorpair& outDimTags, const bool highestDimOnly = true, const std::string& format = "") override
    {
        o().importShapes(fileName, outDimTags, highestDimOnly, format);
        o().resolveFaceNames();
    }
    void synchronize() override {}
    void getMass(const int dim, const int tag, double& mass) override { o().getMass(dim, tag, mass); }
    void getCenterOfMass(const int dim, const int tag, double& x, double& y, double& z) override { o().getCenterOfMass(dim, tag, x, y, z); }
    int addPoint(const double x, const double y, const double z, const double meshSize = 0., const int tag = -1) override { return o().addPoint(x, y, z, meshSize, tag); }
    void fragment(const kern::vectorpair& objectDimTags, const kern::vectorpair& toolDimTags, kern::vectorpair& outDimTags, std::vector<kern::vectorpair>& outDimTagsMap,
                  const int tag = -1, const bool removeObject = true, const bool removeTool = true) override
    {
        o().fragment(objectDimTags, toolDimTags, outDimTags, outDimTagsMap, tag, removeObject, removeTool);
    }
    void removeShapes(const kern::vectorpair& dimTags, const bool recursive = false) override { removeEntities(dimTags, recursive); }
    void removeEntities(const kern::vectorpair& dimTags, const bool recursive = false) override
    {
        kern::vectorpair cad;
        for (auto& dt : dimTags)
        {
            const std::pair<int, int> k{dt.first, std::abs(dt.second)};
            if (s().isDiscrete(k.first, k.second)) s().entityRemoved(k.first, k.second);
            else cad.push_back(k);
        }
        if (cad.empty()) return;
        kern::vectorpair before, after;
        o().getEntities(before, -1);
        o().removeEntities(cad, recursive);
        o().getEntities(after, -1);
        for (auto& e : before) // the mesh of a removed entity goes with it
            if (!std::binary_search(after.begin(), after.end(), e)) s().entityRemoved(e.first, e.second);
    }
    void setVisibility(const kern::vectorpair&, const int, const bool = false) override {} // MiMesh meshes only empty entities

    void getEntities(kern::vectorpair& dimTags, const int dim = -1) override
    {
        o().getEntities(dimTags, dim);
        const auto d = s().discreteEntities(dim);
        if (d.empty()) return;
        dimTags.insert(dimTags.end(), d.begin(), d.end());
        std::sort(dimTags.begin(), dimTags.end());
        dimTags.erase(std::unique(dimTags.begin(), dimTags.end()), dimTags.end());
    }
    void getBoundary(const kern::vectorpair& dimTags, kern::vectorpair& outDimTags, const bool combined = true, const bool oriented = false, const bool recursive = false) override
    {
        kern::vectorpair cad;
        for (auto& dt : dimTags)
            if (!s().isDiscrete(dt.first, std::abs(dt.second))) cad.push_back(dt); // a discrete entity has no CAD boundary
        outDimTags.clear();
        if (!cad.empty()) o().getBoundary(cad, outDimTags, combined, oriented, recursive);
    }
    void getAdjacencies(const int dim, const int tag, std::vector<int>& upward, std::vector<int>& downward) override
    {
        if (s().isDiscrete(dim, tag)) { upward.clear(), downward.clear(); return; }
        o().getAdjacencies(dim, tag, upward, downward);
    }
    void getBoundingBox(const int dim, const int tag, double& xmin, double& ymin, double& zmin, double& xmax, double& ymax, double& zmax) override
    {
        o().getBoundingBox(dim, tag, xmin, ymin, zmin, xmax, ymax, zmax);
    }
    void getType(const int dim, const int tag, std::string& entityType) override
    {
        if (s().isDiscrete(dim, tag)) { entityType = "Discrete"; return; }
        o().getType(dim, tag, entityType);
    }
    void getEntityName(const int dim, const int tag, std::string& name) override { o().getEntityName(dim, tag, name); }
    void getClosestPoint(const int dim, const int tag, const std::vector<double>& coord, std::vector<double>& closestCoord, std::vector<double>& parametricCoord) override
    {
        o().getClosestPoint(dim, tag, coord, closestCoord, parametricCoord);
    }
    void getParametrization(const int dim, const int tag, const std::vector<double>& coord, std::vector<double>& parametricCoord) override
    {
        o().getParametrization(dim, tag, coord, parametricCoord);
    }
    void getParametrizationBounds(const int dim, const int tag, std::vector<double>& min, std::vector<double>& max) override { o().getParametrizationBounds(dim, tag, min, max); }
    void getValue(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& coord) override { o().getValue(dim, tag, parametricCoord, coord); }
    void getCurvature(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& curvatures) override
    {
        o().getCurvature(dim, tag, parametricCoord, curvatures);
    }
    void getPrincipalCurvatures(const int tag, const std::vector<double>& parametricCoord, std::vector<double>& curvatureMax, std::vector<double>& curvatureMin,
                                std::vector<double>& directionMax, std::vector<double>& directionMin) override
    {
        o().getPrincipalCurvatures(tag, parametricCoord, curvatureMax, curvatureMin, directionMax, directionMin);
    }
    void getDerivative(const int dim, const int tag, const std::vector<double>& parametricCoord, std::vector<double>& derivatives) override
    {
        o().getDerivative(dim, tag, parametricCoord, derivatives);
    }
    void getNormal(const int tag, const std::vector<double>& parametricCoord, std::vector<double>& normals) override { o().getNormal(tag, parametricCoord, normals); }
    void reparametrizeOnSurface(const int dim, const int tag, const std::vector<double>& parametricCoord, const int surfaceTag, std::vector<double>& surfaceParametricCoord,
                                const int which = 0) override
    {
        o().reparametrizeOnSurface(dim, tag, parametricCoord, surfaceTag, surfaceParametricCoord, which);
    }

  private:
    PureModels& m_;
    OccGeom& o() { return m_.cur().occ; }
    Store& s() { return m_.cur().store; }
};

// kern::MeshStore: the current model's store
class PureStore final : public kern::MeshStore
{
  public:
    explicit PureStore(PureModels& m) : m_(m) {}
    int addDiscreteEntity(const int dim, const int tag = -1, const std::vector<int>& boundary = std::vector<int>()) override
    {
        // a new tag above every entity of that dimension (CAD and discrete), as the geometry lists them
        int t = tag;
        if (t < 0)
        {
            kern::vectorpair e;
            m_.cur().occ.getEntities(e, dim);
            t = 0;
            for (auto& [d, x] : e) t = std::max(t, x);
            for (auto& [d, x] : s().discreteEntities(dim)) t = std::max(t, x);
            t += 1;
        }
        return s().addDiscreteEntity(dim, t, boundary);
    }
    void addNodes(const int dim, const int tag, const std::vector<std::size_t>& nodeTags, const std::vector<double>& coord,
                  const std::vector<double>& parametricCoord = std::vector<double>()) override
    {
        s().addNodes(dim, tag, nodeTags, coord, parametricCoord);
    }
    void addElementsByType(const int tag, const int elementType, const std::vector<std::size_t>& elementTags, const std::vector<std::size_t>& nodeTags) override
    {
        s().addElementsByType(tag, elementType, elementTags, nodeTags);
    }
    void preallocateElementsByType(const int elementType, const bool elementTag, const bool nodeTag, std::vector<std::size_t>& elementTags, std::vector<std::size_t>& nodeTags,
                                   const int tag = -1) override
    {
        s().preallocateElementsByType(elementType, elementTag, nodeTag, elementTags, nodeTags, tag);
    }
    void getNodes(std::vector<std::size_t>& nodeTags, std::vector<double>& coord, std::vector<double>& parametricCoord, const int dim = -1, const int tag = -1,
                  const bool includeBoundary = false, const bool returnParametricCoord = true) override
    {
        s().getNodes(nodeTags, coord, parametricCoord, dim, tag, includeBoundary, returnParametricCoord);
    }
    void getElements(std::vector<int>& elementTypes, std::vector<std::vector<std::size_t>>& elementTags, std::vector<std::vector<std::size_t>>& nodeTags, const int dim = -1,
                     const int tag = -1) override
    {
        s().getElements(elementTypes, elementTags, nodeTags, dim, tag);
    }
    void getElementsByType(const int elementType, std::vector<std::size_t>& elementTags, std::vector<std::size_t>& nodeTags, const int tag = -1, const std::size_t task = 0,
                           const std::size_t numTasks = 1) override
    {
        s().getElementsByType(elementType, elementTags, nodeTags, tag, task, numTasks);
    }
    void getMaxNodeTag(std::size_t& maxTag) override { s().getMaxNodeTag(maxTag); }
    void getMaxElementTag(std::size_t& maxTag) override { s().getMaxElementTag(maxTag); }
    void setNode(const std::size_t nodeTag, const std::vector<double>& coord, const std::vector<double>& parametricCoord) override
    {
        s().setNode(nodeTag, coord, parametricCoord);
    }
    void rebuildNodeCache(const bool = true) override {}
    void rebuildElementCache(const bool = true) override {}
    void clearMesh(const kern::vectorpair& dimTags = kern::vectorpair()) override { s().clearMesh(dimTags); }
    void getPeriodic(const int dim, const std::vector<int>& tags, std::vector<int>& tagMaster) override { s().getPeriodic(dim, tags, tagMaster); }
    void getPeriodicNodes(const int dim, const int tag, int& tagMaster, std::vector<std::size_t>& nodeTags, std::vector<std::size_t>& nodeTagsMaster,
                          std::vector<double>& affineTransform, const bool includeHighOrderNodes = false) override
    {
        s().getPeriodicNodes(dim, tag, tagMaster, nodeTags, nodeTagsMaster, affineTransform, includeHighOrderNodes);
    }

  private:
    PureModels& m_;
    Store& s() { return m_.cur().store; }
};

// the HybridMesher's "back end" in the Gmsh-free kernel: the periodic pairs go to the store, every constraint and size
// field is MiMesh's own (HybridMesher keeps them), and nothing is ever meshed here
class PureBack final : public kern::Mesher
{
  public:
    explicit PureBack(PureModels& m) : m_(m) {}
    void generate(const int dim = 3) override
    {
        throw std::runtime_error("MiMesh: " + std::to_string(dim) + "B ag icin Gmsh yedegi yok (mesher mimesh Gmsh kullanmaz)");
    }
    void setSizeCallback(std::function<double(int, int, double, double, double, double)>) override {}
    void removeSizeCallback() override {}
    void embed(const int, const std::vector<int>&, const int, const int) override {}
    void removeEmbedded(const kern::vectorpair&, const int = -1) override {}
    void setPeriodic(const int dim, const std::vector<int>& tags, const std::vector<int>& tagsMaster, const std::vector<double>& affineTransform) override
    {
        m_.cur().store.setPeriodic(dim, tags, tagsMaster, affineTransform);
    }
    int fieldAdd(const std::string&, const int tag = -1) override { return tag > 0 ? tag : ++lastField_; }
    void fieldSetNumber(const int, const std::string&, const double) override {}
    void fieldSetNumbers(const int, const std::string&, const std::vector<double>&) override {}
    void fieldSetAsBackgroundMesh(const int) override {}

  private:
    PureModels& m_;
    int lastField_ = 0;
};

// kern::Session: options, models, log, files
class PureSession final : public kern::Session
{
  public:
    PureSession(PureModels& m, HybridMesher& h) : m_(m), h_(h) { defaults(); }
    void initialize(int = 0, char** = 0, const bool = true, const bool = false) override
    {
        clearAll();
        defaults();
        heapTuning();
    }
    // Bellek (yalniz glibc, yalniz 'mesher mimesh'): mmap esigi 1 MB'a sabitlenir. glibc'nin dinamik esigi, bosaltilan
    // her buyuk blokla 32 MB'a kadar yukselir; ondan sonra MiMesh is parcaciklarinin (tet cekirdegi, yuzey) buyuk gecici
    // dizileri is parcacigi arenalarindan ayrilir ve bosalinca sisteme donmez (malloc_trim sonrasi bile: kutu_300k, 4 is
    // parcacigi, tet cikarimindan sonra RSS 183 MB; tek arenayla 97 MB). Sabit esikle 1 MB ve ustu her blok kendi
    // eslemesidir ve free ile hemen geri verilir. Sonuca etkisi yoktur (yalniz ayiricinin bellegi nereden aldigi degisir);
    // Gmsh yolunda uygulanmaz (orada HXT'nin okudugu ilklenmemis yigin icerigi icin M_PERTURB korumasi var, bkz.
    // polyMesher.cpp HxtHeapFill). Kullanicinin MALLOC_MMAP_THRESHOLD_ ayari varsa dokunulmaz; kapatmak icin PM_MMAP_ESIK=0,
    // baska deger icin PM_MMAP_ESIK=<bayt>. Olcum: docs/mimesh_bellek.md.
    static void heapTuning()
    {
#ifdef __GLIBC__
        if (std::getenv("MALLOC_MMAP_THRESHOLD_")) return;
        long esik = 1L << 20;
        if (const char* e = std::getenv("PM_MMAP_ESIK")) esik = std::atol(e);
        if (esik > 0) mallopt(M_MMAP_THRESHOLD, int(esik));
#endif
    }
    void finalize() override { clearAll(); }
    void clearAll() override
    {
        h_.allCleared();
        m_.clear();
    }
    void merge(const std::string& fileName) override
    {
        if (ext(fileName) != "msh") throw std::runtime_error("MiMesh: yalniz kendi ag kaydi (.msh) okunur: " + fileName);
        std::ifstream is(fileName, std::ios::binary);
        if (!is) throw std::runtime_error("MiMesh: dosya acilamadi: " + fileName);
        std::ostringstream ss;
        ss << is.rdbuf();
        m_.cur().store.load(ss.str());
    }
    void write(const std::string& fileName) override
    {
        const std::string e = ext(fileName);
        if (e == "msh") return writeBytes(fileName, m_.cur().store.dump());
        if (e == "stl") return writeStl(fileName);
        throw std::runtime_error("MiMesh: desteklenmeyen yazma bicimi: " + fileName);
    }
    void logStart() override { log_.clear(); }
    void logStop() override {}
    void logGet(std::vector<std::string>& log) override { log = log_; }
    void setOptionNumber(const std::string& name, const double value) override { num_[name] = value; }
    void getOptionNumber(const std::string& name, double& value) override
    {
        static const char* box[6] = {"General.MinX", "General.MinY", "General.MinZ", "General.MaxX", "General.MaxY", "General.MaxZ"};
        for (int i = 0; i < 6; ++i)
            if (name == box[i])
            {
                double b[6] = {0, 0, 0, 0, 0, 0};
                try
                {
                    m_.cur().occ.getBoundingBox(-1, -1, b[0], b[1], b[2], b[3], b[4], b[5]);
                }
                catch (...)
                {
                }
                value = b[i];
                return;
            }
        auto it = num_.find(name);
        if (it == num_.end()) throw std::runtime_error("MiMesh: bilinmeyen secenek " + name);
        value = it->second;
    }
    void getOptionString(const std::string& name, std::string& value) override
    {
        if (name == "General.Version") { value = "MiMesh-1"; return; }
        throw std::runtime_error("MiMesh: bilinmeyen secenek " + name);
    }
    void addModel(const std::string& name) override
    {
        h_.modelAdded(name);
        m_.add(name);
    }
    void removeModel() override
    {
        h_.modelRemoved();
        m_.removeCurrent();
    }
    void setCurrentModel(const std::string& name) override { m_.setCurrent(name); }
    void getCurrentModel(std::string& name) override { name = m_.name(); }

  private:
    PureModels& m_;
    HybridMesher& h_;
    std::map<std::string, double> num_;
    std::vector<std::string> log_;

    // Gmsh option names polyMesher sets and reads, with Gmsh's documented defaults (only those MiMesh reads matter)
    void defaults()
    {
        num_ = {{"General.Terminal", 0},
                {"General.Verbosity", 5},
                {"General.NumThreads", 1},
                {"Mesh.MeshSizeMin", 0},
                {"Mesh.MeshSizeMax", 1e22},
                {"Mesh.MeshSizeFactor", 1},
                {"Mesh.MeshSizeFromCurvature", 0},
                {"Mesh.MeshSizeFromPoints", 1},
                {"Mesh.MeshSizeExtendFromBoundary", 1},
                {"Mesh.MinimumCircleNodes", 7},
                {"Mesh.MinimumCurveNodes", 3},
                {"Mesh.MeshOnlyEmpty", 0},
                {"Mesh.MeshOnlyVisible", 0},
                {"Mesh.Renumber", 1},
                {"Mesh.Algorithm", 6},
                {"Mesh.Algorithm3D", 1},
                {"Mesh.Optimize", 1},
                {"Mesh.OptimizeNetgen", 0},
                {"Mesh.MaxNumThreads3D", 0},
                {"Mesh.Binary", 0},
                {"Mesh.SaveParametric", 0},
                {"Mesh.MshFileVersion", 4.1},
                {"Mesh.SaveAll", 0},
                {"Mesh.StlAngularDeflection", 0.3490658503988659},
                {"Mesh.StlLinearDeflection", 0.01},
                {"Mesh.StlLinearDeflectionRelative", 0},
                {"Mesh.StlOneSolidPerSurface", 0}};
    }
    double opt(const char* n)
    {
        double v = 0;
        getOptionNumber(n, v);
        return v;
    }
    static std::string ext(const std::string& f)
    {
        std::string e = f.substr(f.find_last_of('.') + 1);
        for (char& c : e) c = char(std::tolower(static_cast<unsigned char>(c)));
        return e;
    }
    static void writeBytes(const std::string& f, const std::string& b)
    {
        std::ofstream os(f, std::ios::binary);
        if (!os || !os.write(b.data(), std::streamsize(b.size()))) throw std::runtime_error("MiMesh: yazilamadi: " + f);
    }
    // the CAD faces as an ASCII STL from OCCT's own triangulation (BRepMesh), one 'solid <tag>' per face
    void writeStl(const std::string& f)
    {
        OccGeom& g = m_.cur().occ;
        kern::vectorpair faces;
        g.getEntities(faces, 2);
        const double ang = opt("Mesh.StlAngularDeflection"), lin = opt("Mesh.StlLinearDeflection");
        const bool rel = opt("Mesh.StlLinearDeflectionRelative") != 0;
        std::ofstream os(f);
        if (!os) throw std::runtime_error("MiMesh: yazilamadi: " + f);
        os.precision(16);
        TopoDS_Compound all; // one triangulation of every face together: shared edges get the same points
        BRep_Builder bb;
        bb.MakeCompound(all);
        for (auto& [d, t] : faces) bb.Add(all, g.entityShape(2, t));
        BRepMesh_IncrementalMesh(all, lin, rel, ang, false);
        for (auto& [d, t] : faces)
        {
            const TopoDS_Face F = TopoDS::Face(g.entityShape(2, t));
            TopLoc_Location L;
            const Handle(Poly_Triangulation) T = BRep_Tool::Triangulation(F, L);
            os << "solid " << t << '\n';
            if (!T.IsNull())
            {
                const gp_Trsf tr = L.Transformation();
                const bool rev = F.Orientation() == TopAbs_REVERSED;
                for (int i = 1; i <= T->NbTriangles(); ++i)
                {
                    int a, b, c;
                    T->Triangle(i).Get(a, b, c);
                    if (rev) std::swap(b, c);
                    const gp_Pnt p[3] = {T->Node(a).Transformed(tr), T->Node(b).Transformed(tr), T->Node(c).Transformed(tr)};
                    gp_Vec n = gp_Vec(p[0], p[1]).Crossed(gp_Vec(p[0], p[2]));
                    if (n.Magnitude() > 0) n.Normalize();
                    os << "facet normal " << n.X() << ' ' << n.Y() << ' ' << n.Z() << "\nouter loop\n";
                    for (auto& q : p) os << "vertex " << q.X() << ' ' << q.Y() << ' ' << q.Z() << '\n';
                    os << "endloop\nendfacet\n";
                }
            }
            os << "endsolid " << t << '\n';
        }
    }
};

// the Gmsh-free kernel
struct PureKernel
{
    PureModels models;
    PureGeom geom{models};
    PureStore store{models};
    PureBack back{models};
    HybridMesher mesher;
    PureSession session{models, mesher};
    PureKernel() : mesher(session, geom, store, back, true) {}
};

}} // namespace pm::mimesh

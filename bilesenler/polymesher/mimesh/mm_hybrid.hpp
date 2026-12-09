// mimesh/mm_hybrid.hpp - 'mesher mimesh' icin pm::kern::Mesher (MiMesh Faz 2)
//
// 1B (egri) ve 2B (yuz) aglari MiMesh uretir (mm_surfmesh.hpp) ve ag deposuna (pm::kern::MeshStore) yazar; geometri,
// depo ve 3B tet bu fazda henuz arka uctadir (Gmsh). Arka uca kalan isler, her generate'te gunluge yazilir:
//   - 3B (tet) ve tet eniyilestirme (Faz 3-4'te MiMesh'e gelecek)
//   - periyodik eslenmis yuzler ve egrileri (Faz 5), dejenere kenarli (kutup) yuzler, MiMesh'in basaramadigi yuzler,
//     yuze gomulu (embed) nokta / egri tasiyan yuzler.
// generate(d) yalniz agsiz varliklari agar (Gmsh'in Mesh.MeshOnlyEmpty = 1 davranisi): polyMesher her yeni gecisten
// once depoyu temizler (clearMesh), bu yuzden sonuc ayni.
#pragma once
#include "mm_surfmesh.hpp"
#include <cstdlib>

namespace pm::mimesh
{
class HybridMesher final : public kern::Mesher
{
  public:
    HybridMesher(kern::Session& s, kern::Geom& g, kern::MeshStore& m, kern::Mesher& back) : s_(s), g_(g), m_(m), back_(back) {}

    // ---- model life cycle (HybridSession calls these before forwarding to the back end). The constraints and fields
    // belong to a model, like in the back end: a new model starts empty, switching models keeps each one's state, and a
    // cleared or removed model forgets it (otherwise a periodic / embed set of the old model would apply to the tags
    // of the next one: BOI model in buildBoiRegion, clearAll before the BL stage).
    void modelAdded(const std::string& name) { models_.erase(name); }
    void modelRemoved() { models_.erase(currentName()); }
    void allCleared() { models_.clear(); }

    // ---- kern::Mesher
    void generate(const int dim = 3) override
    {
        readOptions(M().sf);
        if (dim >= 1) meshCurves();
        if (dim >= 2) meshFaces();
        if (dim >= 3) meshVolumes();
    }
    void setSizeCallback(std::function<double(int, int, double, double, double, double)> callback) override
    {
        callback_ = callback;
        back_.setSizeCallback(callback);
    }
    void removeSizeCallback() override
    {
        callback_ = nullptr;
        back_.removeSizeCallback();
    }
    void embed(const int dim, const std::vector<int>& tags, const int inDim, const int inTag) override
    {
        if (inDim == 2) M().embeddedFaces.insert(inTag);
        back_.embed(dim, tags, inDim, inTag);
    }
    void removeEmbedded(const kern::vectorpair& dimTags, const int dim = -1) override
    {
        for (auto& [d, t] : dimTags)
            if (d == 2) M().embeddedFaces.erase(t);
        back_.removeEmbedded(dimTags, dim);
    }
    void setPeriodic(const int dim, const std::vector<int>& tags, const std::vector<int>& tagsMaster, const std::vector<double>& affineTransform) override
    {
        if (dim == 2)
            for (auto* v : {&tags, &tagsMaster})
                for (int f : *v)
                {
                    M().periodicFaces.insert(f);
                    kern::vectorpair b;
                    g_.getBoundary({{2, f}}, b, false, false, false);
                    for (auto& [d, c] : b) M().periodicCurves.insert(std::abs(c));
                }
        if (dim == 1)
            for (auto* v : {&tags, &tagsMaster})
                for (int c : *v) M().periodicCurves.insert(c);
        back_.setPeriodic(dim, tags, tagsMaster, affineTransform);
    }
    int fieldAdd(const std::string& fieldType, const int tag = -1) override
    {
        const int t = back_.fieldAdd(fieldType, tag);
        M().sf.add(fieldType, t);
        return t;
    }
    void fieldSetNumber(const int tag, const std::string& option, const double value) override
    {
        auto& f = M().sf.fields[tag];
        f.num[option] = value;
        f.tree.reset();
        back_.fieldSetNumber(tag, option, value);
    }
    void fieldSetNumbers(const int tag, const std::string& option, const std::vector<double>& values) override
    {
        auto& f = M().sf.fields[tag];
        f.nums[option] = values;
        f.tree.reset();
        back_.fieldSetNumbers(tag, option, values);
    }
    void fieldSetAsBackgroundMesh(const int tag) override
    {
        M().sf.background = tag;
        back_.fieldSetAsBackgroundMesh(tag);
    }

    tri2d::Options faceOptions;

  private:
    kern::Session& s_;
    kern::Geom& g_;
    kern::MeshStore& m_;
    kern::Mesher& back_;
    std::function<double(int, int, double, double, double, double)> callback_; // global, like the back end's
    struct ModelState
    {
        explicit ModelState(kern::Geom& g) : sf(g) {}
        SizeField sf; // fields + background of the model (options and callback are copied in before each generate)
        std::set<int> periodicFaces, periodicCurves, embeddedFaces;
        std::set<std::pair<int, int>> ours; // entities meshed by MiMesh (hidden from the back end's 3D pass)
    };
    std::map<std::string, ModelState> models_;
    std::string currentName()
    {
        std::string n;
        s_.getCurrentModel(n);
        return n;
    }
    ModelState& M()
    {
        const std::string n = currentName();
        auto it = models_.find(n);
        if (it == models_.end()) it = models_.emplace(n, ModelState(g_)).first;
        return it->second;
    }
    // development aid: MIMESH_ARKA_YUZ="3,7,..." sends these faces to the back end (curves stay MiMesh) to bisect
    // which faces' MiMesh triangles cause a difference further down the pipeline
    static const std::set<int>& debugBackFaces()
    {
        static const std::set<int> s = [] {
            std::set<int> r;
            if (const char* e = std::getenv("MIMESH_ARKA_YUZ"))
                for (const char* p = e; *p;)
                {
                    char* q;
                    const long v = std::strtol(p, &q, 10);
                    if (q == p) { ++p; continue; }
                    r.insert(int(v)), p = q;
                }
            return r;
        }();
        return s;
    }

    double opt(const char* name, double def)
    {
        try
        {
            double v = def;
            s_.getOptionNumber(name, v);
            return v;
        }
        catch (...)
        {
            return def;
        }
    }
    void readOptions(SizeField& sf)
    {
        sf.callback = callback_;
        sf.sizeMin = opt("Mesh.MeshSizeMin", 0);
        sf.sizeMax = opt("Mesh.MeshSizeMax", 1e22);
        sf.factor = opt("Mesh.MeshSizeFactor", 1);
        sf.fromCurvature = opt("Mesh.MeshSizeFromCurvature", 0);
        sf.extendFromBoundary = opt("Mesh.MeshSizeExtendFromBoundary", 1) != 0;
        sf.minCircleNodes = int(opt("Mesh.MinimumCircleNodes", 7));
        sf.minCurveNodes = int(opt("Mesh.MinimumCurveNodes", 3));
        sf.prepare();
    }

    // largest node tag in use (getMaxNodeTag keeps the old maximum after a clear: new tags would leave a gap and the
    // back end renumbers all nodes in its next generate, which breaks the node tags polyMesher keeps across stages)
    std::size_t maxNodeInUse()
    {
        std::vector<std::size_t> nt;
        std::vector<double> c, p;
        m_.getNodes(nt, c, p, -1, -1, false, false);
        std::size_t m = 0;
        for (std::size_t t : nt) m = std::max(m, t);
        return m;
    }

    bool hasElements(int dim, int tag)
    {
        std::vector<int> types;
        std::vector<std::vector<std::size_t>> et, en;
        m_.getElements(types, et, en, dim, tag);
        for (auto& v : et)
            if (!v.empty()) return true;
        return false;
    }

    // the back end meshes the empty entities of dimension <= dim (Mesh.MeshOnlyEmpty = 1 for that call)
    void backFill(int dim)
    {
        const double old = opt("Mesh.MeshOnlyEmpty", 0);
        s_.setOptionNumber("Mesh.MeshOnlyEmpty", 1);
        try
        {
            back_.generate(dim);
        }
        catch (...)
        {
            s_.setOptionNumber("Mesh.MeshOnlyEmpty", old); // the option outlives the call: a failed pass must not leave it on
            throw;
        }
        s_.setOptionNumber("Mesh.MeshOnlyEmpty", old);
    }

    // -------------------------------------------------------------------------------- 1D
    void meshCurves()
    {
        const auto t0 = std::chrono::steady_clock::now();
        kern::vectorpair ps, cs;
        g_.getEntities(ps, 0), g_.getEntities(cs, 1);
        std::size_t next = maxNodeInUse();
        // CAD points: one node and a point element each
        int nP = 0;
        for (auto& [d, p] : ps)
        {
            if (hasElements(0, p)) continue;
            std::vector<double> x;
            g_.getValue(0, p, {}, x);
            const std::size_t id = ++next;
            m_.addNodes(0, p, {id}, x, {});
            m_.addElementsByType(p, 15, {}, {id});
            M().ours.insert({0, p}), ++nP;
        }
        CurveMesher cm(g_, M().sf);
        int nC = 0, nBack = 0;
        for (auto& [d, c] : cs)
        {
            if (hasElements(1, c)) continue;
            if (M().periodicCurves.count(c)) { ++nBack; continue; }
            CurveMesh C = cm.mesh(c);
            if (C.degenerate) { ++nBack; continue; }
            std::size_t a = pointNode(C.v0), b = pointNode(C.v1);
            if (!a || !b) { ++nBack; continue; }
            std::vector<std::size_t> ids;
            std::vector<double> xyz, par;
            for (size_t i = 1; i + 1 < C.t.size(); ++i)
            {
                ids.push_back(++next);
                xyz.insert(xyz.end(), C.x[i].begin(), C.x[i].end());
                par.push_back(C.t[i]);
            }
            if (!ids.empty()) m_.addNodes(1, c, ids, xyz, par);
            std::vector<std::size_t> conn;
            std::size_t prev = a;
            for (std::size_t id : ids) conn.push_back(prev), conn.push_back(id), prev = id;
            conn.push_back(prev), conn.push_back(b);
            m_.addElementsByType(c, 1, {}, conn);
            M().ours.insert({1, c}), ++nC;
        }
        if (nBack) backFill(1);
        if (nC + nBack + nP == 0) return; // nothing was empty (e.g. the call before the tets)
        std::printf("[MIMESH] 1B: %d egri MiMesh%s, %d nokta   %.2fs\n", nC, nBack ? (", " + std::to_string(nBack) + " egri arka uc (periyodik / dejenere)").c_str() : "", nP,
                    std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
    }

    std::size_t pointNode(int p)
    {
        if (!p) return 0;
        std::vector<std::size_t> nt;
        std::vector<double> c, par;
        m_.getNodes(nt, c, par, 0, p, false, false);
        return nt.empty() ? 0 : nt[0];
    }

    // curve meshes as stored (whoever made them): ordered node ids from v0 to v1 and their parameters
    bool readCurve(int c, CurveMesh& C, CurveNodes& N)
    {
        C = CurveMesh{};
        N = CurveNodes{};
        C.tag = c;
        std::string type;
        g_.getType(1, c, type);
        kern::vectorpair b;
        g_.getBoundary({{1, c}}, b, false, false, false);
        if (!b.empty()) C.v0 = std::abs(b.front().second), C.v1 = std::abs(b.back().second);
        if (type == "Unknown" || type == "Degenerated") { C.degenerate = true; return true; }
        std::vector<std::size_t> et, en;
        m_.getElementsByType(1, et, en, c, 0, 1);
        if (en.empty()) return false;
        const std::size_t a = pointNode(C.v0), z = pointNode(C.v1);
        // chain the segments starting at the node of v0
        std::map<std::size_t, std::vector<std::size_t>> adj;
        for (size_t i = 0; i + 1 < en.size(); i += 2) adj[en[i]].push_back(en[i + 1]), adj[en[i + 1]].push_back(en[i]);
        std::vector<std::size_t> ids{a};
        std::set<std::size_t> seen{a};
        const size_t nSeg = en.size() / 2;
        while (ids.size() <= nSeg)
        {
            std::size_t nx = 0;
            for (std::size_t y : adj[ids.back()])
                if (!seen.count(y) || (y == z && ids.size() == nSeg)) { nx = y; break; }
            if (!nx) return false;
            ids.push_back(nx), seen.insert(nx);
        }
        if (ids.back() != z) return false;
        std::vector<std::size_t> nt;
        std::vector<double> xyz, par;
        m_.getNodes(nt, xyz, par, 1, c, false, true);
        std::map<std::size_t, std::pair<double, P3>> info;
        for (size_t i = 0; i < nt.size(); ++i) info[nt[i]] = {par.size() == nt.size() ? par[i] : 0.0, {xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]}};
        std::vector<double> lo, hi;
        g_.getParametrizationBounds(1, c, lo, hi);
        for (size_t i = 0; i < ids.size(); ++i)
        {
            double t;
            P3 x;
            if (i == 0 || i + 1 == ids.size())
            {
                t = i == 0 ? lo[0] : hi[0];
                std::vector<std::size_t> pn;
                std::vector<double> pc, pp;
                m_.getNodes(pn, pc, pp, 0, i == 0 ? C.v0 : C.v1, false, false);
                x = {pc[0], pc[1], pc[2]};
            }
            else
            {
                auto it = info.find(ids[i]);
                if (it == info.end()) return false;
                t = it->second.first, x = it->second.second;
            }
            C.t.push_back(t), C.x.push_back(x);
        }
        // a curve meshed against its parametrisation runs v0 -> v1 with growing t; anything else is not usable here
        for (size_t i = 1; i < C.t.size(); ++i)
            if (!(C.t[i] > C.t[i - 1])) return false;
        N.ids = ids;
        return true;
    }

    // -------------------------------------------------------------------------------- 2D
    void meshFaces()
    {
        const auto t0 = std::chrono::steady_clock::now();
        kern::vectorpair fs;
        g_.getEntities(fs, 2);
        std::map<int, CurveMesh> curves;
        std::map<int, CurveNodes> cnodes;
        std::map<std::string, int> why;
        int nF = 0, nBack = 0;
        std::size_t nTri = 0;
        FaceMesher fm(g_, M().sf);
        std::size_t next = maxNodeInUse();
        for (auto& [d, f] : fs)
        {
            if (hasElements(2, f)) continue;
            std::string reason;
            if (M().periodicFaces.count(f)) reason = "periyodik";
            else if (M().embeddedFaces.count(f)) reason = "gomulu nokta / egri";
            else if (debugBackFaces().count(f)) reason = "MIMESH_ARKA_YUZ";
            if (reason.empty())
            {
                kern::vectorpair b;
                g_.getBoundary({{2, f}}, b, false, false, false);
                for (auto& [dd, c] : b)
                {
                    const int ac = std::abs(c);
                    if (curves.count(ac)) continue;
                    CurveMesh C;
                    CurveNodes N;
                    if (!readCurve(ac, C, N)) { reason = "egri agi okunamadi"; break; }
                    curves[ac] = C, cnodes[ac] = N;
                }
            }
            FaceMesh F;
            if (reason.empty())
            {
                F = fm.mesh(f, curves, cnodes, faceOptions);
                if (!F.error.empty()) reason = F.error;
            }
            if (!reason.empty())
            {
                ++nBack, why[reason]++;
                continue;
            }
            std::vector<std::size_t> id(F.uv.size()), inner;
            std::vector<double> xyz, par;
            for (size_t i = 0; i < F.nB; ++i) id[i] = F.bnd[i];
            for (size_t i = F.nB; i < F.uv.size(); ++i)
            {
                id[i] = ++next;
                inner.push_back(id[i]);
                xyz.insert(xyz.end(), F.x[i - F.nB].begin(), F.x[i - F.nB].end());
                par.push_back(F.uv[i].u), par.push_back(F.uv[i].v);
            }
            if (!inner.empty()) m_.addNodes(2, f, inner, xyz, par);
            std::vector<std::size_t> conn;
            for (auto& t : F.tri) conn.insert(conn.end(), {id[t[0]], id[t[1]], id[t[2]]});
            m_.addElementsByType(f, 2, {}, conn);
            M().ours.insert({2, f}), ++nF, nTri += F.tri.size();
        }
        if (nBack) backFill(2);
        if (nF + nBack == 0) return;
        std::printf("[MIMESH] 2B: %d yuz MiMesh (%zu ucgen)%s   %.2fs\n", nF, nTri, nBack ? (", " + std::to_string(nBack) + " yuz arka uc").c_str() : "",
                    std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
        for (auto& [r, n] : why) std::printf("[MIMESH]   arka uc nedeni: %s (%d yuz)\n", r.c_str(), n);
    }

    // -------------------------------------------------------------------------------- 3D (back end)
    // The back end would remesh entities it did not mesh itself; they are hidden for the call (Mesh.MeshOnlyVisible),
    // its tet mesher still uses their elements.
    void meshVolumes()
    {
        kern::vectorpair hide;
        for (auto& e : M().ours)
            if (hasElements(e.first, e.second)) hide.push_back(e);
        const double old = opt("Mesh.MeshOnlyVisible", 0);
        if (!hide.empty())
        {
            g_.setVisibility(hide, 0, false);
            s_.setOptionNumber("Mesh.MeshOnlyVisible", 1);
        }
        try
        {
            back_.generate(3);
        }
        catch (...)
        {
            if (!hide.empty()) g_.setVisibility(hide, 1, false), s_.setOptionNumber("Mesh.MeshOnlyVisible", old);
            throw;
        }
        if (!hide.empty()) g_.setVisibility(hide, 1, false), s_.setOptionNumber("Mesh.MeshOnlyVisible", old);
    }
};

// kern::Session of 'mesher mimesh': the back end's session, and the model life cycle reported to the HybridMesher
class HybridSession final : public kern::Session
{
  public:
    HybridSession(kern::Session& back, HybridMesher& h) : b_(back), h_(h) {}
    void initialize(int argc = 0, char** argv = 0, const bool readConfigFiles = true, const bool run = false) override
    {
        h_.allCleared();
        b_.initialize(argc, argv, readConfigFiles, run);
    }
    void finalize() override { h_.allCleared(), b_.finalize(); }
    void clearAll() override { h_.allCleared(), b_.clearAll(); }
    void merge(const std::string& fileName) override { b_.merge(fileName); }
    void write(const std::string& fileName) override { b_.write(fileName); }
    void logStart() override { b_.logStart(); }
    void logStop() override { b_.logStop(); }
    void logGet(std::vector<std::string>& log) override { b_.logGet(log); }
    void setOptionNumber(const std::string& name, const double value) override { b_.setOptionNumber(name, value); }
    void getOptionNumber(const std::string& name, double& value) override { b_.getOptionNumber(name, value); }
    void getOptionString(const std::string& name, std::string& value) override { b_.getOptionString(name, value); }
    void addModel(const std::string& name) override { h_.modelAdded(name), b_.addModel(name); }
    void removeModel() override { h_.modelRemoved(), b_.removeModel(); }
    void setCurrentModel(const std::string& name) override { b_.setCurrentModel(name); }
    void getCurrentModel(std::string& name) override { b_.getCurrentModel(name); }

  private:
    kern::Session& b_;
    HybridMesher& h_;
};
} // namespace pm::mimesh

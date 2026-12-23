// mimesh/mm_hybrid.hpp - 'mesher mimesh' icin pm::kern::Mesher (MiMesh Faz 2)
//
// 1B (egri) ve 2B (yuz) aglari MiMesh uretir (mm_surfmesh.hpp) ve ag deposuna (pm::kern::MeshStore) yazar; geometri,
// depo ve 3B tet bu fazda henuz arka uctadir (Gmsh). Arka uca kalan isler, her generate'te gunluge yazilir:
//   - 3B (tet) ve tet eniyilestirme (Faz 3-4'te MiMesh'e gelecek)
//   - eslesmeyen periyodik yuz esleri (eslesenler MiMesh'te: ana yuz aglanir, es yuz kopyasi), dejenere kenarli (kutup) yuzler,
//     MiMesh'in basaramadigi yuzler,
//     yuze gomulu (embed) nokta / egri tasiyan yuzler.
// generate(d) yalniz agsiz varliklari agar (Gmsh'in Mesh.MeshOnlyEmpty = 1 davranisi): polyMesher her yeni gecisten
// once depoyu temizler (clearMesh), bu yuzden sonuc ayni.
#pragma once
#include "mm_surfmesh.hpp"
#include "mm_tetmesh.hpp"
#include "mm_dualest.hpp"
#include "mm_parallel.hpp"
#include <cstdlib>

namespace pm::mimesh
{
// a geometry whose queries may run on several threads at once (the OCCT model of mm_dualgeom.hpp); nullptr: the
// queries go to the back end (Gmsh), the work stays on one thread
struct ParallelGeomSource
{
    virtual ~ParallelGeomSource() = default;
    virtual kern::Geom* parallelGeom() = 0;
};
class HybridMesher final : public kern::Mesher
{
  public:
    // strict: the Gmsh-free kernel (mm_pure.hpp): there is no back end, an entity MiMesh cannot mesh is an error
    HybridMesher(kern::Session& s, kern::Geom& g, kern::MeshStore& m, kern::Mesher& back, bool strict = false) : s_(s), g_(g), m_(m), back_(back), strict_(strict) {}

    // ---- model life cycle (HybridSession calls these before forwarding to the back end). The constraints and fields
    // belong to a model, like in the back end: a new model starts empty, switching models keeps each one's state, and a
    // cleared or removed model forgets it (otherwise a periodic / embed set of the old model would apply to the tags
    // of the next one: BOI model in buildBoiRegion, clearAll before the BL stage).
    void modelAdded(const std::string& name) { models_.erase(name); }
    void modelRemoved() { models_.erase(currentName()); }
    void allCleared() { models_.clear(); }
    // the back end renames an unnamed model when a mesh file is merged into it (surfaceLoad: '' -> the file's base
    // name); the state follows the model, not the name
    void modelRenamed(const std::string& from, const std::string& to)
    {
        if (from == to) return;
        auto it = models_.find(from);
        if (it == models_.end()) return;
        models_.erase(to);
        auto node = models_.extract(it);
        node.key() = to;
        models_.insert(std::move(node));
    }
    std::string currentModelName() { return currentName(); }

    // ---- kern::Mesher
    void generate(const int dim = 3) override
    {
        readOptions(M().sf);
        if (dim >= 1) matchPeriodic();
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
        if (inDim == 3)
            for (int t : tags) M().embeddedIn[inTag].push_back({dim, t}); // for the tet input (mm_tet_input.hpp)
        back_.embed(dim, tags, inDim, inTag);
    }
    void removeEmbedded(const kern::vectorpair& dimTags, const int dim = -1) override
    {
        for (auto& [d, t] : dimTags)
        {
            if (d == 2) M().embeddedFaces.erase(t);
            if (d == 3)
            {
                auto& v = M().embeddedIn[t];
                v.erase(std::remove_if(v.begin(), v.end(), [&](const std::pair<int, int>& e) { return dim < 0 || e.first == dim; }), v.end());
            }
        }
        back_.removeEmbedded(dimTags, dim);
    }
    void setPeriodic(const int dim, const std::vector<int>& tags, const std::vector<int>& tagsMaster, const std::vector<double>& affineTransform) override
    {
        if (dim == 2 && affineTransform.size() == 16)
            for (size_t i = 0; i < tags.size() && i < tagsMaster.size(); ++i) M().perSlave[tags[i]] = {tagsMaster[i], affineTransform};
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
        f.tree.reset(), f.kind = 0;
        back_.fieldSetNumber(tag, option, value);
    }
    void fieldSetNumbers(const int tag, const std::string& option, const std::vector<double>& values) override
    {
        auto& f = M().sf.fields[tag];
        f.nums[option] = values;
        f.tree.reset(), f.kind = 0;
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
    const bool strict_;
    std::function<double(int, int, double, double, double, double)> callback_; // global, like the back end's
    struct ModelState
    {
        explicit ModelState(kern::Geom& g) : sf(g) {}
        SizeField sf; // fields + background of the model (options and callback are copied in before each generate)
        std::set<int> periodicFaces, periodicCurves, embeddedFaces; // periodic*: left to the back end
        struct PerPair
        {
            int master = 0;
            std::vector<double> T; // 4x4 by row, x_slave = T x_master (the back end's convention)
        };
        std::map<int, PerPair> perSlave;                // slave face -> master face (setPeriodic)
        std::map<int, std::pair<int, bool>> perCurve;   // slave curve -> (master curve, reversed): MiMesh copies
        std::map<int, int> perCurveFace;                // slave curve -> its slave face (for the transform)
        std::set<int> perCurveProj;                     // slave curves whose parameter is not a linear map: projected
        std::set<std::pair<int, int>> ours; // entities meshed by MiMesh (hidden from the back end's 3D pass)
        std::map<int, std::vector<std::pair<int, int>>> embeddedIn; // volume -> entities embedded in it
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
    // MIMESH_ARKA_EGRI="..." the same for curves; -1 in a list means every entity of that dimension
    static std::set<int> envList(const char* name)
    {
            std::set<int> r;
            if (const char* e = std::getenv(name))
                for (const char* p = e; *p;)
                {
                    char* q;
                    const long v = std::strtol(p, &q, 10);
                    if (q == p) { ++p; continue; }
                    r.insert(int(v)), p = q;
                }
            return r;
    }
    static bool debugBack(int dim, int tag)
    {
        static const std::set<int> f = envList("MIMESH_ARKA_YUZ"), c = envList("MIMESH_ARKA_EGRI");
        const std::set<int>& s = dim == 2 ? f : c;
        return s.count(tag) || s.count(-1);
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

    // the back end meshes the empty entities of dimension <= dim (Mesh.MeshOnlyEmpty = 1 for that call); strict: error
    void backFill(int dim, const std::string& why = "")
    {
        if (strict_)
            throw std::runtime_error("MiMesh: " + std::to_string(dim) + "B ag uretilemedi" + (why.empty() ? std::string() : " (" + why + ")") +
                                     "; mesher mimesh Gmsh'e dusmez");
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


    // -------------------------------------------------------------------------------- periodic pairs
    static P3 xform(const std::vector<double>& T, const P3& x)
    {
        return {T[0] * x[0] + T[1] * x[1] + T[2] * x[2] + T[3], T[4] * x[0] + T[5] * x[1] + T[6] * x[2] + T[7],
                T[8] * x[0] + T[9] * x[1] + T[10] * x[2] + T[11]};
    }
    P3 curvePoint(int c, double t)
    {
        std::vector<double> x;
        g_.getValue(1, c, {t}, x);
        return x.size() >= 3 ? P3{x[0], x[1], x[2]} : P3{1e300, 1e300, 1e300};
    }
    double modelTol()
    {
        double x0, y0, z0, x1, y1, z1;
        g_.getBoundingBox(-1, -1, x0, y0, z0, x1, y1, z1);
        return 1e-7 * std::max(1e-300, std::sqrt((x1 - x0) * (x1 - x0) + (y1 - y0) * (y1 - y0) + (z1 - z0) * (z1 - z0)));
    }
    // slave parameter of master parameter t (linear map between the parameter ranges, possibly reversed)
    struct ParMap
    {
        double lm = 0, hm = 1, ls = 0, hs = 1;
        bool rev = false;
        double operator()(double t) const
        {
            const double r = (t - lm) / (hm - lm);
            return rev ? hs - r * (hs - ls) : ls + r * (hs - ls);
        }
    };
    bool parMap(int cm, int cs, bool rev, ParMap& pm)
    {
        std::vector<double> lo, hi;
        g_.getParametrizationBounds(1, cm, lo, hi);
        pm.lm = lo[0], pm.hm = hi[0];
        g_.getParametrizationBounds(1, cs, lo, hi);
        pm.ls = lo[0], pm.hs = hi[0], pm.rev = rev;
        return pm.hm > pm.lm && pm.hs > pm.ls;
    }

    // Which periodic face pairs MiMesh meshes itself: the master face is meshed, the slave face is its transformed copy
    // (curves too), and the back end is told the node correspondence afterwards (setPeriodic after meshing). Each
    // slave curve must be the image of one master curve under T, with a linear parameter map (checked at 9 points).
    // Anything else (shared curves, chains, closed or degenerate curves, curved maps) stays with the back end.
    void matchPeriodic()
    {
        auto& S = M();
        S.periodicFaces.clear(), S.periodicCurves.clear(), S.perCurve.clear(), S.perCurveFace.clear(), S.perCurveProj.clear();
        if (S.perSlave.empty()) return;
        const double tol = modelTol();
        std::set<int> masters;
        for (auto& [sl, p] : S.perSlave) masters.insert(p.master);
        auto bound = [&](int f) {
            kern::vectorpair b;
            g_.getBoundary({{2, f}}, b, false, false, false);
            std::vector<int> r;
            for (auto& [d, c] : b) r.push_back(std::abs(c));
            return r;
        };
        auto giveUp = [&](int sl, int ma) {
            for (int f : {sl, ma})
            {
                S.periodicFaces.insert(f);
                for (int c : bound(f)) S.periodicCurves.insert(c);
            }
        };
        // slave curve cs matched to master curve cm of the pair (T, 9 points along the linear parameter map)
        auto images = [&](const std::vector<double>& T, int cm, int cs, bool rev) {
            ParMap pm;
            if (!parMap(cm, cs, rev, pm)) return false;
            for (int k = 0; k <= 8; ++k)
            {
                const double t = pm.lm + (pm.hm - pm.lm) * k / 8;
                if (dist(xform(T, curvePoint(cm, t)), curvePoint(cs, pm(t))) > 100 * tol) return false;
            }
            return true;
        };
        // the same curve with another parametrization (a B-spline trimmed differently on the two sides of the CAD
        // model): the ends map onto each other and 7 inner points project onto the slave curve in order
        auto imagesProj = [&](const std::vector<double>& T, int cm, int cs, bool rev) {
            ParMap pm;
            if (!parMap(cm, cs, rev, pm)) return false;
            const P3 m0 = xform(T, curvePoint(cm, pm.lm)), m1 = xform(T, curvePoint(cm, pm.hm));
            const P3 s0 = curvePoint(cs, pm.ls), s1 = curvePoint(cs, pm.hs);
            if (dist(m0, rev ? s1 : s0) > 100 * tol || dist(m1, rev ? s0 : s1) > 100 * tol) return false;
            std::vector<double> xyz, cl, par;
            for (int k = 1; k <= 7; ++k)
            {
                const P3 y = xform(T, curvePoint(cm, pm.lm + (pm.hm - pm.lm) * k / 8));
                xyz.insert(xyz.end(), y.begin(), y.end());
            }
            g_.getClosestPoint(1, cs, xyz, cl, par);
            if (cl.size() != xyz.size() || par.size() != 7) return false;
            double prev = rev ? pm.hs : pm.ls;
            for (int k = 0; k < 7; ++k)
            {
                if (dist({xyz[3 * k], xyz[3 * k + 1], xyz[3 * k + 2]}, {cl[3 * k], cl[3 * k + 1], cl[3 * k + 2]}) > 100 * tol) return false;
                if (rev ? par[k] >= prev : par[k] <= prev) return false;
                prev = par[k];
            }
            return true;
        };
        for (auto& [sl, p] : S.perSlave)
        {
            const std::vector<int> bs = bound(sl), bm = bound(p.master);
            bool ok = !masters.count(sl) && !S.perSlave.count(p.master) && !S.embeddedFaces.count(sl) && !S.embeddedFaces.count(p.master) && !debugBack(2, sl) &&
                      !debugBack(2, p.master);
            std::string why = ok ? "" : "zincirleme / gomulu / MIMESH_ARKA_YUZ";
            std::map<int, std::pair<int, bool>> found;
            std::set<int> foundProj;
            std::set<int> usedMasterCurve; // two slave curves of one face never copy the same master curve
            for (int cs : bs)
            {
                if (!ok) break;
                std::string ts;
                g_.getType(1, cs, ts);
                kern::vectorpair vb;
                g_.getBoundary({{1, cs}}, vb, false, false, false);
                // closed curves (a circle around a hole in the periodic face: one CAD point) are copied like open ones;
                // the 9-point check maps the master's point onto the slave's
                if (ts == "Unknown" || ts == "Degenerated" || vb.empty() || vb.size() > 2)
                {
                    ok = false, why = "egri " + std::to_string(cs) + " turu " + ts;
                    break;
                }
                // a curve of both faces (the rotation axis of a sector through the axis) must be fixed by T: it is
                // meshed once and its nodes are their own periodic images
                if (std::find(bm.begin(), bm.end(), cs) != bm.end())
                {
                    ok = images(p.T, cs, cs, false);
                    if (!ok) why = "iki yuzun ortak egrisi " + std::to_string(cs) + " donusumle kendi uzerine gitmiyor";
                    continue;
                }
                bool hit = false;
                for (int cm : bm)
                {
                    if (usedMasterCurve.count(cm)) continue;
                    for (int proj = 0; proj < 2 && !hit; ++proj)
                        for (bool rev : {false, true})
                            if (proj ? imagesProj(p.T, cm, cs, rev) : images(p.T, cm, cs, rev))
                            {
                                hit = true;
                                usedMasterCurve.insert(cm);
                                // a curve already copied for another face (patches of several faces: the curve between
                                // two faces; doubly periodic channels: the corner curve) keeps its first master
                                if (!S.perCurve.count(cs))
                                {
                                    found[cs] = {cm, rev};
                                    if (proj) foundProj.insert(cs);
                                }
                                break;
                            }
                    if (hit) break;
                }
                ok = hit;
                if (!ok) why = "egri " + std::to_string(cs) + " ana yuzde karsiligi yok";
            }
            if (!ok)
            {
                std::printf("[MIMESH] periyodik yuz %d (ana %d) kopyalanamadi: %s\n", sl, p.master, why.c_str());
                giveUp(sl, p.master);
                continue;
            }
            for (auto& [cs, mr] : found) S.perCurve[cs] = mr, S.perCurveFace[cs] = sl;
            S.perCurveProj.insert(foundProj.begin(), foundProj.end());
        }
        // a curve left to the back end on one side of a pair takes the whole pair along
        for (bool again = true; again;)
        {
            again = false;
            for (auto& [sl, p] : S.perSlave)
            {
                if (S.periodicFaces.count(sl)) continue;
                bool bad = false;
                for (int f : {sl, p.master})
                    for (int c : bound(f)) bad = bad || S.periodicCurves.count(c) || debugBack(1, c);
                if (!bad) continue;
                for (auto it = S.perCurve.begin(); it != S.perCurve.end();)
                    it = S.perCurveFace[it->first] == sl ? S.perCurve.erase(it) : std::next(it);
                std::printf("[MIMESH] periyodik yuz %d (ana %d) kopyalanamadi: egrisi kopyalanamayan bir ciftle ortak\n", sl, p.master);
                giveUp(sl, p.master), again = true;
            }
        }
    }

    // slave curves: transformed copies of their (already meshed) master curves
    int copyPeriodicCurves(std::size_t& next)
    {
        auto& S = M();
        int n = 0;
        // a master curve may itself be a copy (doubly periodic channel: the corner curve): passes until nothing changes
        for (int done = -1; done != 0;)
        {
          done = 0;
          for (auto& [cs, mr] : S.perCurve)
          {
            if (hasElements(1, cs)) continue;
            const int cm = mr.first;
            if (S.perCurve.count(cm) && !hasElements(1, cm)) continue; // its master is copied first
            const bool rev = mr.second;
            CurveMesh C;
            CurveNodes N;
            if (!readCurve(cm, C, N) || C.degenerate) continue; // the back end fills it (not periodic then: reported by the check)
            const auto& T = S.perSlave.at(S.perCurveFace.at(cs)).T;
            ParMap pm;
            parMap(cm, cs, rev, pm);
            kern::vectorpair vb;
            g_.getBoundary({{1, cs}}, vb, false, false, false);
            const std::size_t a = pointNode(std::abs(vb.front().second)), b = pointNode(std::abs(vb.back().second));
            if (!a || !b) continue;
            std::vector<std::size_t> ids;
            std::vector<double> xyz, par;
            const size_t m = C.t.size();
            for (size_t k = 1; k + 1 < m; ++k)
            {
                const size_t i = rev ? m - 1 - k : k; // slave runs from its v0: the master's v1 end when reversed
                const P3 x = xform(T, C.x[i]);
                ids.push_back(++next);
                xyz.insert(xyz.end(), x.begin(), x.end());
                par.push_back(pm(C.t[i]));
            }
            if (S.perCurveProj.count(cs) && !xyz.empty())
            {
                std::vector<double> cl, pp;
                g_.getClosestPoint(1, cs, xyz, cl, pp);
                if (pp.size() == par.size()) par = pp;
            }
            if (!ids.empty()) m_.addNodes(1, cs, ids, xyz, par);
            std::vector<std::size_t> conn;
            std::size_t prev = a;
            for (std::size_t id : ids) conn.push_back(prev), conn.push_back(id), prev = id;
            conn.push_back(prev), conn.push_back(b);
            m_.addElementsByType(cs, 1, {}, conn);
            M().ours.insert({1, cs});
            back_.setPeriodic(1, {cs}, {cm}, T); // after meshing: the back end records the node correspondence
            ++n, ++done;
          }
        }
        return n;
    }

    // slave face: transformed copy of the master face mesh; boundary nodes are the (copied) slave curve nodes
    bool copyPeriodicFace(int sl, std::size_t& next, std::size_t& nTri, std::string& why)
    {
        auto& S = M();
        const auto& P = S.perSlave.at(sl);
        std::vector<int> types;
        std::vector<std::vector<std::size_t>> et, en;
        m_.getElements(types, et, en, 2, P.master);
        if (types.size() != 1 || types[0] != 2) { why = "periyodik ana yuz agi ucgen degil"; return false; }
        std::vector<std::size_t> mt;
        std::vector<double> mx, mp;
        m_.getNodes(mt, mx, mp, 2, P.master, true, false);
        // slave boundary nodes, sorted along x for a window search
        std::vector<std::pair<P3, std::size_t>> sb;
        {
            kern::vectorpair b;
            g_.getBoundary({{2, sl}}, b, false, false, false);
            for (auto& [d, c] : b)
            {
                std::vector<std::size_t> nt;
                std::vector<double> x, p;
                m_.getNodes(nt, x, p, 1, std::abs(c), true, false);
                for (size_t i = 0; i < nt.size(); ++i) sb.push_back({{x[3 * i], x[3 * i + 1], x[3 * i + 2]}, nt[i]});
            }
        }
        std::sort(sb.begin(), sb.end(), [](auto& a, auto& b) { return a.first[0] < b.first[0]; });
        const double tol = 1000 * modelTol();
        std::map<std::size_t, std::size_t> id; // master node -> slave node
        std::vector<std::size_t> inner;
        std::vector<double> xyz;
        std::size_t nBnd = 0;
        for (size_t i = 0; i < mt.size(); ++i)
        {
            const P3 y = xform(P.T, {mx[3 * i], mx[3 * i + 1], mx[3 * i + 2]});
            auto lo = std::lower_bound(sb.begin(), sb.end(), y[0] - tol, [](auto& e, double v) { return e.first[0] < v; });
            std::size_t hit = 0;
            for (auto it = lo; it != sb.end() && it->first[0] <= y[0] + tol && !hit; ++it)
                if (dist(it->first, y) <= tol) hit = it->second;
            if (hit) id[mt[i]] = hit, ++nBnd;
            else id[mt[i]] = ++next, inner.push_back(next), xyz.insert(xyz.end(), y.begin(), y.end());
        }
        // every slave boundary node must be hit (else the boundaries do not match)
        std::set<std::size_t> sbn;
        for (auto& e : sb) sbn.insert(e.second);
        if (nBnd != sbn.size()) { why = "periyodik sinir dugumleri eslesmedi"; next -= inner.size(); return false; }
        std::vector<double> par, cl;
        if (!xyz.empty()) g_.getClosestPoint(2, sl, xyz, cl, par);
        if (par.size() != 2 * inner.size()) par.clear();
        // orientation: the slave triangles follow the slave face normal (like every MiMesh / back end face)
        const auto& conn0 = en[0];
        std::vector<std::size_t> conn;
        conn.reserve(conn0.size());
        for (std::size_t k : conn0) conn.push_back(id.at(k));
        bool flip = false;
        if (conn0.size() >= 3)
        {
            P3 v[3];
            for (int k = 0; k < 3; ++k)
            {
                const auto it = std::find(mt.begin(), mt.end(), conn0[k]);
                const size_t i = size_t(it - mt.begin());
                v[k] = xform(P.T, {mx[3 * i], mx[3 * i + 1], mx[3 * i + 2]});
            }
            const P3 u{v[1][0] - v[0][0], v[1][1] - v[0][1], v[1][2] - v[0][2]}, w{v[2][0] - v[0][0], v[2][1] - v[0][1], v[2][2] - v[0][2]};
            const P3 nt{u[1] * w[2] - u[2] * w[1], u[2] * w[0] - u[0] * w[2], u[0] * w[1] - u[1] * w[0]};
            std::vector<double> c{(v[0][0] + v[1][0] + v[2][0]) / 3, (v[0][1] + v[1][1] + v[2][1]) / 3, (v[0][2] + v[1][2] + v[2][2]) / 3}, cc, cp, nn;
            g_.getClosestPoint(2, sl, c, cc, cp);
            g_.getNormal(sl, cp, nn);
            flip = nn.size() >= 3 && nt[0] * nn[0] + nt[1] * nn[1] + nt[2] * nn[2] < 0;
        }
        if (flip)
            for (size_t k = 0; k + 2 < conn.size(); k += 3) std::swap(conn[k + 1], conn[k + 2]);
        if (!inner.empty()) m_.addNodes(2, sl, inner, xyz, par);
        m_.addElementsByType(sl, 2, {}, conn);
        M().ours.insert({2, sl});
        back_.setPeriodic(2, {sl}, {P.master}, P.T);
        nTri += conn.size() / 3;
        return true;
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
        std::map<int, CurveMesh> todo;
        for (auto& [d, c] : cs)
        {
            if (hasElements(1, c)) continue;
            if (M().periodicCurves.count(c) || debugBack(1, c)) { ++nBack; continue; }
            if (M().perCurve.count(c)) continue; // periodic copy of a master curve, below
            todo[c] = cm.mesh(c);
        }
        const int nBand = alignNarrowBands(g_, todo);
        for (auto& [c, C] : todo)
        {
            if (C.degenerate) { M().ours.insert({1, c}), ++nC; continue; } // pole: no elements (the faces use its point)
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
        const int nCopy = copyPeriodicCurves(next);
        nC += nCopy;
        if (nBack) backFill(1, std::to_string(nBack) + " egri: periyodik egri / uc noktasi agsiz");
        if (nC + nBack + nP == 0) return; // nothing was empty (e.g. the call before the tets)
        if (nBand) std::printf("[MIMESH] 1B: %d dar bant yuzunde karsi egri dugumleri hizalandi\n", nBand);
        std::printf("[MIMESH] 1B: %d egri MiMesh%s, %d nokta   %.2fs\n", nC, nBack ? (", " + std::to_string(nBack) + " egri arka uc (periyodik)").c_str() : "", nP,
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
        if (type == "Unknown" || type == "Degenerated")
        {
            // a pole: no mesh of its own (as in Gmsh), its one node is the CAD point's
            C.degenerate = true;
            if (const std::size_t p = pointNode(C.v0)) N.ids = {p};
            return true;
        }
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
    static void putFaceMesh(par::Buffer& b, const FaceMesh& F)
    {
        b.put<int>(F.tag), b.putVec(F.bnd), b.putVec(F.uv), b.putVec(F.x), b.putVec(F.tri), b.put<std::uint64_t>(F.nB), b.putStr(F.error);
    }
    static void getFaceMesh(par::Buffer& b, FaceMesh& F)
    {
        F.tag = b.get<int>(), b.getVec(F.bnd), b.getVec(F.uv), b.getVec(F.x), b.getVec(F.tri), F.nB = std::size_t(b.get<std::uint64_t>()), F.error = b.getStr();
    }
    void meshFaces()
    {
        const auto t0 = std::chrono::steady_clock::now();
        kern::vectorpair fs;
        g_.getEntities(fs, 2);
        std::map<int, CurveMesh> curves;
        std::map<int, CurveNodes> cnodes;
        std::map<std::string, int> why;
        std::map<std::string, std::string> whyTags; // faces of each reason (log)
        int nF = 0, nBack = 0;
        std::size_t nTri = 0;
        // the faces are meshed in parallel (threads, MPI ranks: mm_parallel.hpp) on a thread-safe geometry, then
        // stored in the face order: the same node and element numbers for any thread / rank count
        kern::Geom* pg = nullptr;
        if (auto* src = dynamic_cast<ParallelGeomSource*>(&g_)) pg = src->parallelGeom();
        SizeField sfPar(pg ? *pg : g_);
        sfPar.copyFrom(M().sf);
        FaceMesher fm(pg ? *pg : g_, sfPar);
        std::size_t next = maxNodeInUse();
        std::vector<int> slaves, todo;
        for (auto& [d, f] : fs)
        {
            if (hasElements(2, f)) continue;
            if (M().perSlave.count(f) && !M().periodicFaces.count(f)) { slaves.push_back(f); continue; } // after its master
            std::string reason;
            if (M().periodicFaces.count(f)) reason = "periyodik";
            else if (M().embeddedFaces.count(f)) reason = "gomulu nokta / egri";
            else if (debugBack(2, f)) reason = "MIMESH_ARKA_YUZ";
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
            if (!reason.empty())
            {
                ++nBack, why[reason]++, whyTags[reason] += " " + std::to_string(f);
                continue;
            }
            todo.push_back(f);
        }
        std::vector<FaceMesh> FM(todo.size());
        // cost estimate: boundary nodes of the face (dynamic schedule, largest first)
        std::vector<double> cost(todo.size(), 1.0);
        for (std::size_t i = 0; i < todo.size(); ++i)
        {
            kern::vectorpair b;
            g_.getBoundary({{2, todo[i]}}, b, false, false, false);
            double nb = 0;
            for (auto& [dd, c] : b) nb += double(cnodes[std::abs(c)].ids.size());
            cost[i] = nb * nb; // inner points grow with the square of the boundary nodes
        }
        par::Work W = par::work("2B", pg != nullptr);
        // MIMESH_YUZ_SURE=1 (diagnostics only): seconds of the preparation, the parallel loop and the store writes, and
        // the faces that took longest
        static const bool timing = std::getenv("MIMESH_YUZ_SURE") != nullptr;
        std::vector<double> sec(timing ? todo.size() : 0, 0.0);
        const auto t1 = std::chrono::steady_clock::now();
        par::run(W, todo.size(), cost, [&](std::size_t i) {
                     if (!timing) { FM[i] = fm.mesh(todo[i], curves, cnodes, faceOptions); return; }
                     const auto a = std::chrono::steady_clock::now();
                     FM[i] = fm.mesh(todo[i], curves, cnodes, faceOptions);
                     sec[i] = std::chrono::duration<double>(std::chrono::steady_clock::now() - a).count();
                 },
                 [&](std::size_t i, par::Buffer& b) { putFaceMesh(b, FM[i]); }, [&](std::size_t i, par::Buffer& b) { getFaceMesh(b, FM[i]); });
        const auto t2 = std::chrono::steady_clock::now();
        for (std::size_t k = 0; k < todo.size(); ++k)
        {
            const int f = todo[k];
            FaceMesh& F = FM[k];
            if (!F.error.empty())
            {
                ++nBack, why[F.error]++, whyTags[F.error] += " " + std::to_string(f);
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
        int nCopy = 0;
        for (int f : slaves)
        {
            std::string reason;
            if (copyPeriodicFace(f, next, nTri, reason)) ++nF, ++nCopy;
            else ++nBack, why[reason]++, whyTags[reason] += " " + std::to_string(f);
        }
        if (nBack)
        {
            std::string w;
            for (auto& [r, n] : why) w += (w.empty() ? "" : "; ") + r + ": yuz" + whyTags[r];
            backFill(2, w);
        }
        if (nF + nBack == 0) return;
        if (timing)
        {
            std::vector<std::size_t> o(todo.size());
            for (std::size_t i = 0; i < o.size(); ++i) o[i] = i;
            std::sort(o.begin(), o.end(), [&](std::size_t a, std::size_t b) { return sec[a] > sec[b]; });
            double sum = 0;
            for (double x : sec) sum += x;
            std::printf("[MIMESH] 2B sure: hazirlik %.3fs, yuz dongusu %.3fs (yuzlerin toplami %.3fs), depo + kopya %.3fs; en uzun yuzler:",
                        std::chrono::duration<double>(t1 - t0).count(), std::chrono::duration<double>(t2 - t1).count(), sum,
                        std::chrono::duration<double>(std::chrono::steady_clock::now() - t2).count());
            for (std::size_t k = 0; k < o.size() && k < 6; ++k) std::printf(" %d: %.3fs (%zu ucgen, maliyet sirasi %zu)", todo[o[k]], sec[o[k]], FM[o[k]].tri.size(),
                                                                          std::size_t(std::count_if(cost.begin(), cost.end(), [&](double c) { return c > cost[o[k]]; })));
            std::printf("\n");
        }
        std::printf("[MIMESH] 2B: %d yuz MiMesh%s (%zu ucgen)%s   %.2fs\n", nF, nCopy ? (", " + std::to_string(nCopy) + " periyodik kopya").c_str() : "", nTri, nBack ? (", " + std::to_string(nBack) + " yuz arka uc").c_str() : "",
                    std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
        for (auto& [r, n] : why) std::printf("[MIMESH]   arka uc nedeni: %s (%d yuz:%s)\n", r.c_str(), n, whyTags[r].c_str());
    }

    // -------------------------------------------------------------------------------- 3D (back end)
    // The back end would remesh entities it did not mesh itself; they are hidden for the call (Mesh.MeshOnlyVisible),
    // its tet mesher still uses their elements.
    // MIMESH_TET_HASAT=1: the tet core's input from the store, its Delaunay and the boundary conformity (mm_tet.hpp);
    // the mesh itself still comes from the back end
    void harvestTets()
    {
        static const bool on = [] {
            const char* v = std::getenv("MIMESH_TET_HASAT");
            return v && *v && std::string(v) != "0";
        }();
        if (!on) return;
        kern::vectorpair vols;
        g_.getEntities(vols, 3);
        std::vector<int> tags;
        for (auto& v : vols) tags.push_back(v.second);
        if (tags.empty()) return;
        try
        {
            const TetInput in = collectTetInput(g_, m_, tags, M().embeddedIn);
            if (const char* dump = std::getenv("MIMESH_TET_DOSYA")) saveTetInput(in, dump);
            const auto closed = checkClosed(in);
            const ConformityReport r = harvestConformity(in, false, true);
            printConformity(currentName().c_str(), r, closed);
        }
        catch (const std::exception& e)
        {
            std::fprintf(stderr, "[MIMESH-TET] hasat yapilamadi: %s\n", e.what());
        }
    }
    // MIMESH_TET=1: the volumes are meshed by MiMesh (mm_tetmesh.hpp; ODT rounds for polyMesher's dual); a volume
    // whose boundary cannot be recovered stays empty and goes to the back end below
    int ownTets()
    {
        static const bool on = [] {
            const char* v = std::getenv("MIMESH_TET");
            return v && *v && std::string(v) != "0";
        }();
        if (!on && !strict_) return 0;
        const auto t0 = std::chrono::steady_clock::now();
        kern::vectorpair vols;
        g_.getEntities(vols, 3);
        int nOwn = 0, nBack = 0;
        std::size_t nTet = 0, nWell = 0, nIn = 0, nNew = 0, nSplit = 0;
        std::string why, odtWhy;
        TetMeshOptions o;
        // poly-friendly defaults: Gmsh-like point density (circumradius > 1.2 h refined) and  4 in-place ODT rounds, no flips
        // (the flips leave non-Delaunay tets, whose dual cells are not orthogonal)
        o.odtRounds = 4, o.odtInPlace = true, o.qualityFlips = false, o.refine = 1.2, o.sliverFix = 0.3, o.sliverSplit = 0;
        o.fill = 1, o.latticeScale = 2.2, o.latticeGap = 0.9; // inner points at once from a graded grid
        // last resort of the caller (polyMesher: the core mesh holds a zero-volume tet of four boundary nodes): split it
        if (opt("MiMesh.FlatTetSplit", 0) != 0) o.flatSplit = 1e-9;
        // slivers the single flips leave between fixed points (layer cap nodes and their seed points): flip chains, then
        // a point inside an edge ring (mm_tet.hpp: chainFix, ringSplit). 0 turns them off
        o.sliverChain = 0.11, o.sliverRingSplit = 0.11; // polyMesher counts the tets below 0.1 (TETQ, capSeedMinTet)
        // a sliver with a seed point (an embedded point: on no boundary triangle) is repaired here only when it is FLAT
        // (zero volume to rounding: polyMesher takes all its cap seeds back for one of them); the merely poor ones are
        // polyMesher's (its local seed repair moves the seed), as before: flips in the cap / seed layer left cells below
        // the limits in the dual (tests/mimesh_kapi.sh, parcali_sektor). Slivers without a seed are all repaired here
        // a sliver held by a short boundary edge (a CAD sliver face far below the size) gets a point beside the edge
        // (mm_tet.hpp: needleSplit). Off by default (the dual's OQ count is not better everywhere); MIMESH_TET_IGNE=1: on
        o.sliverNeedleSplit = 0;
        if (const char* e = std::getenv("MIMESH_TET_IGNE")) o.sliverNeedleSplit = std::atof(e) > 0 ? (std::atof(e) == 1 ? 0.11 : std::atof(e)) : 0;
        o.sliverEmbeddedBelow = 1e-9;
        if (const char* e = std::getenv("MIMESH_TET_TOHUM_ALT")) o.sliverEmbeddedBelow = std::atof(e);
        if (const char* e = std::getenv("MIMESH_TET_HALKA_ALT")) o.sliverRingBelow = std::atof(e);
        if (const char* e = std::getenv("MIMESH_TET_ODT")) o.odtRounds = std::atoi(e), o.qualityFlips = o.odtRounds == 0;
        if (const char* e = std::getenv("MIMESH_TET_INCE")) o.refine = std::atof(e);
        if (const char* e = std::getenv("MIMESH_TET_SLIVER")) o.sliverFix = std::atof(e);
        if (const char* e = std::getenv("MIMESH_TET_BOLME")) o.sliverSplit = std::atof(e);
        if (const char* e = std::getenv("MIMESH_TET_IZGARA")) o.fill = std::atoi(e);
        if (const char* e = std::getenv("MIMESH_TET_ODT_IC")) o.odtInner = std::atoi(e);
        if (const char* e = std::getenv("MIMESH_TET_ODT_YERINDE")) o.odtInPlace = std::atoi(e) != 0;
        if (const char* e = std::getenv("MIMESH_TET_IZGARA_INCE")) o.fillRefinePasses = std::atoi(e);
        if (const char* e = std::getenv("MIMESH_TET_IZGARA_EKLE")) o.fillInsert = std::atoi(e) != 0;
        if (const char* e = std::getenv("MIMESH_TET_IZGARA_OLCEK")) o.latticeScale = std::atof(e);
        if (const char* e = std::getenv("MIMESH_TET_IZGARA_BOSLUK")) o.latticeGap = std::atof(e);
        // parallel insertion of the grid points in 8 fixed blocks (same mesh for every thread count).
        // MIMESH_TET_BLOK=1: one by one in BRIO order instead (meshTets): faster on one thread (Aerojet: 6.2 s
        // against 10.6 s) and without the per-block marks and slot allowance (the memory peak of the stage), slower
        // on four (7.1-8.1 s against 6.5 s), and another mesh.
        o.blocks = 8, o.threads = par::threads();
        if (const char* e = std::getenv("MIMESH_TET_BLOK")) o.blocks = std::atoi(e);
        int odtDone = o.odtRounds;
        // inputs from the store (one thread), meshes in parallel (threads, MPI ranks), stored in the volume order
        kern::Geom* pg = nullptr;
        if (auto* src = dynamic_cast<ParallelGeomSource*>(&g_)) pg = src->parallelGeom();
        SizeField sfPar(pg ? *pg : g_);
        sfPar.copyFrom(M().sf);
        std::vector<int> todo;
        std::vector<TetInput> ins;
        for (auto& [d, v] : vols)
        {
            if (hasElements(3, v)) continue;
            try
            {
                std::map<int, std::vector<std::pair<int, int>>> emb;
                auto it = M().embeddedIn.find(v);
                if (it != M().embeddedIn.end()) emb[v] = it->second;
                TetInput in = collectTetInput(g_, m_, {v}, emb);
                const int vv = v;
                in.size = [&sfPar, vv](double x, double y, double z) { return sfPar(3, vv, P3{x, y, z}, 0.0); };
                // debug: mesh another (dumped) boundary with this run's size field, e.g. one from another platform
                if (const char* f = std::getenv("MIMESH_TET_GIRDI_YERINE"))
                {
                    static int nLoad = 0;
                    TetInput alt;
                    const std::string file = std::string(f) + "_" + std::to_string(++nLoad) + "_v" + std::to_string(v) + ".tet";
                    if (loadTetInput(alt, file)) alt.size = in.size, in = std::move(alt), std::fprintf(stderr, "[MIMESH-TET] girdi dosyadan: %s\n", file.c_str());
                }
                // debug: every input of this run -> <prefix>_<n>_v<tag>.tet (the names MIMESH_TET_GIRDI_YERINE reads; the
                // tet core alone can then be rerun off-line on the real boundary + embedded points)
                if (const char* pre = std::getenv("MIMESH_TET_GIRDI_DOSYA"))
                {
                    static int nSave = 0;
                    const std::string file = std::string(pre) + "_" + std::to_string(++nSave) + "_v" + std::to_string(v) + ".tet";
                    saveTetInput(in, file);
                    if (FILE* fb = std::fopen((file + ".boy").c_str(), "w")) // the target size at every input point
                    {
                        for (std::size_t i = 0; i < in.numPoints(); ++i) std::fprintf(fb, "%.17g\n", in.size(in.xyz[3 * i], in.xyz[3 * i + 1], in.xyz[3 * i + 2]));
                        std::fclose(fb);
                    }
                }
                ins.push_back(std::move(in)), todo.push_back(v);
            }
            catch (const std::exception& e)
            {
                ++nBack, why = e.what();
            }
        }
        std::vector<TetOutput> outs(todo.size());
        std::vector<TetMeshReport> reps(todo.size());
        std::vector<double> cost(todo.size());
        for (std::size_t i = 0; i < todo.size(); ++i) cost[i] = double(ins[i].numPoints());
        par::run(par::work("3B", pg != nullptr), todo.size(), cost,
                 [&](std::size_t i) {
                     try
                     {
                         reps[i] = meshTets(ins[i], outs[i], o);
                     }
                     catch (const std::exception& e)
                     {
                         reps[i] = TetMeshReport{}, reps[i].why = e.what();
                     }
                 },
                 [&](std::size_t i, par::Buffer& b) {
                     const TetMeshReport& r = reps[i];
                     b.put<char>(r.ok), b.putStr(r.why), b.putStr(r.odtStop);
                     for (std::size_t x : {r.tets, r.newPoints, r.splits, r.odtRounds, r.wellCentred}) b.put<std::uint64_t>(x);
                     b.putVec(outs[i].newXyz), b.putVec(outs[i].newVolume), b.putVec(outs[i].tet), b.putVec(outs[i].tetVolume);
                 },
                 [&](std::size_t i, par::Buffer& b) {
                     TetMeshReport& r = reps[i];
                     r.ok = b.get<char>(), r.why = b.getStr(), r.odtStop = b.getStr();
                     for (std::size_t* x : {&r.tets, &r.newPoints, &r.splits, &r.odtRounds, &r.wellCentred}) *x = std::size_t(b.get<std::uint64_t>());
                     b.getVec(outs[i].newXyz), b.getVec(outs[i].newVolume), b.getVec(outs[i].tet), b.getVec(outs[i].tetVolume);
                 });
        for (std::size_t i = 0; i < todo.size(); ++i)
        {
            const int v = todo[i];
            const TetMeshReport& r = reps[i];
            if (!r.ok)
            {
                ++nBack, why = r.why;
                // failing input -> <prefix>_<n>_v<tag>.tet (reproduce off-line, e.g. on another platform)
                if (const char* pre = std::getenv("MIMESH_TET_HATA_DOSYA"))
                {
                    static int nDump = 0;
                    const std::string f = std::string(pre) + "_" + std::to_string(++nDump) + "_v" + std::to_string(v) + ".tet";
                    if (saveTetInput(ins[i], f)) std::fprintf(stderr, "[MIMESH-TET] basarisiz girdi yazildi: %s\n", f.c_str());
                }
                continue;
            }
            try
            {
                storeTetOutput(m_, ins[i], outs[i], maxNodeInUse());
            }
            catch (const std::exception& e)
            {
                ++nBack, why = e.what();
                continue;
            }
            nWell += r.wellCentred, nIn += ins[i].numPoints(), nNew += r.newPoints, nSplit += r.splits, odtDone = std::min(odtDone, int(r.odtRounds));
            if (!r.odtStop.empty()) odtWhy = r.odtStop;
            M().ours.insert({3, v}), ++nOwn, nTet += r.tets;
        }
        if (strict_ && nBack)
            throw std::runtime_error("MiMesh: 3B tet agi uretilemedi (" + std::to_string(nBack) + " hacim: " + why + "); mesher mimesh Gmsh'e dusmez");
        std::printf("[MIMESH] 3B: %d hacim MiMesh (%zu tet, %zu sinir/gomulu + %zu ic nokta (%zu ince tet bolme), cevrel %.3f, ODT %d/%d tur%s%s)%s   %.2fs\n", nOwn, nTet, nIn, nNew, nSplit,
                    nTet ? double(nWell) / double(nTet) : 0.0, nOwn ? odtDone : 0, o.odtRounds, odtWhy.empty() ? "" : ": ", odtWhy.c_str(),
                    nBack ? (", " + std::to_string(nBack) + " hacim arka uc (" + why + ")").c_str() : "",
                    std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
        return nOwn;
    }
    void meshVolumes()
    {
        harvestTets();
        ownTets();
        if (strict_)
        {
            if (std::getenv("MIMESH_DUAL_TAHMIN")) reportDual();
            return;
        }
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
        if (std::getenv("MIMESH_DUAL_TAHMIN")) reportDual();
    }
    // MIMESH_DUAL_TAHMIN=1: estimate of polyMesher's dual of each volume's tets (mm_dualest.hpp), MiMesh or Gmsh tets
    void reportDual()
    {
        std::vector<std::size_t> nt;
        std::vector<double> xyz, par;
        m_.getNodes(nt, xyz, par, -1, -1, true, false);
        std::unordered_map<std::size_t, int> idx;
        for (std::size_t i = 0; i < nt.size(); ++i) idx[nt[i]] = int(i);
        kern::vectorpair vols;
        g_.getEntities(vols, 3);
        for (auto& [d, v] : vols)
        {
            std::vector<int> types;
            std::vector<std::vector<std::size_t>> et, en;
            m_.getElements(types, et, en, 3, v);
            std::vector<int> T;
            for (std::size_t k = 0; k < types.size(); ++k)
                if (types[k] == 4)
                    for (std::size_t n : en[k]) T.push_back(idx.count(n) ? idx[n] : 0);
            if (T.empty()) continue;
            const DualStats ds = dualEstimate(xyz, T);
            // realised edge length / size field at the edge midpoint (median), over the edges of the tets
            std::set<std::pair<int, int>> E;
            for (std::size_t t = 0; 4 * t + 3 < T.size(); ++t)
                for (int i = 0; i < 4; ++i)
                    for (int j = i + 1; j < 4; ++j) E.insert(std::minmax(T[4 * t + std::size_t(i)], T[4 * t + std::size_t(j)]));
            std::vector<double> ratio;
            for (auto& [a, b] : E)
            {
                const double *A = &xyz[3 * std::size_t(a)], *B = &xyz[3 * std::size_t(b)];
                const double L = std::sqrt((A[0] - B[0]) * (A[0] - B[0]) + (A[1] - B[1]) * (A[1] - B[1]) + (A[2] - B[2]) * (A[2] - B[2]));
                const double h = M().sf(3, v, P3{(A[0] + B[0]) / 2, (A[1] + B[1]) / 2, (A[2] + B[2]) / 2}, 0.0);
                if (h > 0) ratio.push_back(L / h);
            }
            std::sort(ratio.begin(), ratio.end());
            const double med = ratio.empty() ? 0 : ratio[ratio.size() / 2];
            std::printf("[MIMESH] dual_tahmini hacim=%d kaynak=%s tet=%zu hucre=%zu cevrel=%.3f nonortho_ort=%.2f max=%.1f 40_ustu_yuzde=%.3f kenar/h_medyan=%.3f\n", v,
                        M().ours.count({3, v}) ? "mimesh" : "gmsh", T.size() / 4, ds.cells, ds.circ, ds.avg, ds.max, ds.over40, med);
        }
    }
};

// kern::Session of 'mesher mimesh': the back end's session, and the model life cycle reported to the HybridMesher
// Other listeners of the model life cycle (the OCCT geometry, mm_dualgeom.hpp) register with listen().
struct ModelListener
{
    virtual ~ModelListener() = default;
    virtual void modelAdded(const std::string& name) = 0;
    virtual void modelRemoved() = 0;
    virtual void allCleared() = 0;
    virtual void modelRenamed(const std::string& from, const std::string& to) = 0;
};

class HybridSession final : public kern::Session
{
  public:
    HybridSession(kern::Session& back, HybridMesher& h) : b_(back), h_(h) {}
    void listen(ModelListener* l) { more_.push_back(l); }
    void initialize(int argc = 0, char** argv = 0, const bool readConfigFiles = true, const bool run = false) override
    {
        cleared();
        b_.initialize(argc, argv, readConfigFiles, run);
    }
    void finalize() override { cleared(), b_.finalize(); }
    void clearAll() override { cleared(), b_.clearAll(); }
    void merge(const std::string& fileName) override
    {
        const std::string before = h_.currentModelName();
        b_.merge(fileName);
        const std::string after = h_.currentModelName();
        h_.modelRenamed(before, after);
        for (auto* l : more_) l->modelRenamed(before, after);
    }
    void write(const std::string& fileName) override { b_.write(fileName); }
    void logStart() override { b_.logStart(); }
    void logStop() override { b_.logStop(); }
    void logGet(std::vector<std::string>& log) override { b_.logGet(log); }
    void setOptionNumber(const std::string& name, const double value) override { b_.setOptionNumber(name, value); }
    void getOptionNumber(const std::string& name, double& value) override { b_.getOptionNumber(name, value); }
    void getOptionString(const std::string& name, std::string& value) override { b_.getOptionString(name, value); }
    void addModel(const std::string& name) override
    {
        h_.modelAdded(name);
        for (auto* l : more_) l->modelAdded(name);
        b_.addModel(name);
    }
    void removeModel() override
    {
        h_.modelRemoved();
        for (auto* l : more_) l->modelRemoved();
        b_.removeModel();
    }
    void setCurrentModel(const std::string& name) override { b_.setCurrentModel(name); }
    void getCurrentModel(std::string& name) override { b_.getCurrentModel(name); }

  private:
    kern::Session& b_;
    HybridMesher& h_;
    std::vector<ModelListener*> more_;
    void cleared()
    {
        h_.allCleared();
        for (auto* l : more_) l->allCleared();
    }
};
} // namespace pm::mimesh

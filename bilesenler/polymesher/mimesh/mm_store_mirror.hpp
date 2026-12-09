// mimesh/mm_store_mirror.hpp - MiMesh deposunun Gmsh deposuyla karsilastirmali dogrulamasi (MiMesh Faz 3a)
//
// 'mesher mimesh' + ortam degiskeni MIMESH_DEPO_DENETIM=1 ile etkin. polyMesher'in her depo cagrisi iki depoya gider:
// Gmsh deposu (sonuclar ondan doner, cikti degismez) ve MiMesh deposu (mm_store.hpp, golge). Her okumada iki sonuc
// karsilastirilir; farklar '[MIMESH-DEPO]' satirlariyla yazilir, ozet program sonunda verilir.
// Gmsh deposu ag uretimi (generate), periyodik tanimi, model degisimi ve geometri degisimiyle kendi kendine degisir; bu
// durumlarda golge Gmsh'ten bastan kurulur (dugum, eleman, periyodik varlik ciftleri) ve en buyuk numaralar Gmsh'ten alinir.
// Boylece denetlenen sey depo anlamidir: numara dagitimi, temizleme, kapanis sirasi, gruplama, gorev dilimleri, periyodik
// dugum eslemesi, parametre koordinatlari. Gmsh kodu kullanilmadi; yalniz API cagrilarinin sonuclari karsilastirilir.
#pragma once
#include "mm_store.hpp"

#include <cstdlib>
#include <mutex>

namespace pm { namespace mimesh {

class MirrorStore final : public kern::MeshStore
{
  public:
    MirrorStore(kern::Session& s, kern::Geom& gmshGeom, kern::Geom& geom, kern::MeshStore& gmsh) : s_(s), bg_(gmshGeom), g_(geom), b_(gmsh), m_(geom) {}
    ~MirrorStore() override { summary(); }

    void touch() { dirty_ = true; } // the Gmsh store may have changed by itself (mesher, model, geometry)

    void summary()
    {
        if (reported_) return;
        reported_ = true;
        std::fprintf(stderr, "[MIMESH-DEPO] ozet: %zu karsilastirma, %zu fark (%zu parametre), %zu yeniden kurma\n", nCmp_, nDiff_, nPar_, nSync_);
        std::string by;
        for (auto& [k, n] : byCall_) by += " " + k + "=" + std::to_string(n);
        if (!by.empty()) std::fprintf(stderr, "[MIMESH-DEPO] cagrilar:%s\n", by.c_str());
    }
    std::size_t differences() const { return nDiff_; }

    // ---- writing: both stores, then the tag counters must agree
    int addDiscreteEntity(const int dim, const int tag = -1, const std::vector<int>& boundary = std::vector<int>()) override
    {
        sync();
        // MiMesh first: its geometry may be the Gmsh model itself, which lists the new entity once Gmsh has added it
        const int u = m_.addDiscreteEntity(dim, tag, boundary);
        const int t = b_.addDiscreteEntity(dim, tag, boundary);
        cmp("addDiscreteEntity(" + std::to_string(dim) + ")", t == u, [&] {
            kern::vectorpair a, b;
            bg_.getEntities(a, dim), g_.getEntities(b, dim);
            return "Gmsh " + std::to_string(t) + ", MiMesh " + std::to_string(u) + " (varlik sayisi Gmsh " + std::to_string(a.size()) + ", geometri " +
                   std::to_string(b.size()) + ")";
        });
        kern::vectorpair e;
        bg_.getEntities(e, -1);
        nEnt_ = e.size(); // a later removeEntities changes the count again and triggers the resync
        return t;
    }
    void addNodes(const int dim, const int tag, const std::vector<std::size_t>& nodeTags, const std::vector<double>& coord,
                  const std::vector<double>& parametricCoord = std::vector<double>()) override
    {
        sync();
        b_.addNodes(dim, tag, nodeTags, coord, parametricCoord);
        m_.addNodes(dim, tag, nodeTags, coord, parametricCoord);
        checkMax("addNodes");
    }
    void addElementsByType(const int tag, const int elementType, const std::vector<std::size_t>& elementTags, const std::vector<std::size_t>& nodeTags) override
    {
        sync();
        b_.addElementsByType(tag, elementType, elementTags, nodeTags);
        m_.addElementsByType(tag, elementType, elementTags, nodeTags);
        checkMax("addElementsByType");
    }
    void setNode(const std::size_t nodeTag, const std::vector<double>& coord, const std::vector<double>& parametricCoord) override
    {
        sync();
        b_.setNode(nodeTag, coord, parametricCoord);
        try
        {
            m_.setNode(nodeTag, coord, parametricCoord);
        }
        catch (const std::exception& e)
        {
            cmp("setNode", false, [&] { return std::string(e.what()); });
            dirty_ = true;
        }
    }
    void clearMesh(const kern::vectorpair& dimTags = kern::vectorpair()) override
    {
        sync();
        b_.clearMesh(dimTags);
        m_.clearMesh(dimTags);
        checkMax("clearMesh");
    }
    void rebuildNodeCache(const bool o = true) override { b_.rebuildNodeCache(o); }
    void rebuildElementCache(const bool o = true) override { b_.rebuildElementCache(o); }

    // ---- reading: Gmsh's result is returned, MiMesh's is compared
    void getNodes(std::vector<std::size_t>& nodeTags, std::vector<double>& coord, std::vector<double>& parametricCoord, const int dim = -1, const int tag = -1,
                  const bool includeBoundary = false, const bool returnParametricCoord = true) override
    {
        b_.getNodes(nodeTags, coord, parametricCoord, dim, tag, includeBoundary, returnParametricCoord);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        m_.getNodes(t, x, p, dim, tag, includeBoundary, returnParametricCoord);
        const std::string where = "getNodes(" + std::to_string(dim) + "," + std::to_string(tag) + (includeBoundary ? ",sinir" : "") + ")";
        if (!cmp(where + " numaralar", t == nodeTags, [&] { return diffTags(nodeTags, t); })) return;
        cmp(where + " koordinat", closeTo(coord, x, 1e-12), [&] { return firstDiff(coord, x); });
        if (parametricCoord.size() != p.size() || !closeTo(parametricCoord, p, 1e-6))
        {
            ++nPar_;
            if (nPar_ <= 10)
                std::fprintf(stderr, "[MIMESH-DEPO] parametre farki %s: %s\n", where.c_str(),
                             parametricCoord.size() != p.size() ? ("boyut " + std::to_string(parametricCoord.size()) + " / " + std::to_string(p.size())).c_str()
                                                                 : firstDiff(parametricCoord, p).c_str());
        }
    }
    void getElements(std::vector<int>& elementTypes, std::vector<std::vector<std::size_t>>& elementTags, std::vector<std::vector<std::size_t>>& nodeTags, const int dim = -1,
                     const int tag = -1) override
    {
        b_.getElements(elementTypes, elementTags, nodeTags, dim, tag);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        std::vector<int> ty;
        std::vector<std::vector<std::size_t>> et, en;
        m_.getElements(ty, et, en, dim, tag);
        const std::string where = "getElements(" + std::to_string(dim) + "," + std::to_string(tag) + ")";
        cmp(where, ty == elementTypes && et == elementTags && en == nodeTags, [&] {
            std::string r = "turler";
            for (int v : elementTypes) r += " " + std::to_string(v);
            r += " /";
            for (int v : ty) r += " " + std::to_string(v);
            for (std::size_t i = 0; i < ty.size() && i < elementTypes.size(); ++i)
                if (et[i] != elementTags[i]) return r + "; tur " + std::to_string(ty[i]) + " numaralar: " + diffTags(elementTags[i], et[i]);
                else if (en[i] != nodeTags[i]) return r + "; tur " + std::to_string(ty[i]) + " dugumler: " + diffTags(nodeTags[i], en[i]);
            return r;
        });
    }
    void getElementsByType(const int elementType, std::vector<std::size_t>& elementTags, std::vector<std::size_t>& nodeTags, const int tag = -1, const std::size_t task = 0,
                           const std::size_t numTasks = 1) override
    {
        if (numTasks > 1)
        {
            // called from parallel threads on preallocated arrays: compare each task slice on a private copy
            std::vector<std::size_t> et = elementTags, en = nodeTags;
            b_.getElementsByType(elementType, elementTags, nodeTags, tag, task, numTasks);
            std::lock_guard<std::mutex> lk(mu_);
            sync();
            m_.getElementsByType(elementType, et, en, tag, task, numTasks);
            const std::string where = "getElementsByType(" + std::to_string(elementType) + "," + std::to_string(tag) + ", gorev " + std::to_string(task) + "/" +
                                      std::to_string(numTasks) + ")";
            cmp(where, et == elementTags && en == nodeTags, [&] { return et != elementTags ? diffTags(elementTags, et) : diffTags(nodeTags, en); });
            return;
        }
        std::vector<std::size_t> et = elementTags, en = nodeTags; // same preallocation as the caller's
        b_.getElementsByType(elementType, elementTags, nodeTags, tag, task, numTasks);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        m_.getElementsByType(elementType, et, en, tag, task, numTasks);
        const std::string where = "getElementsByType(" + std::to_string(elementType) + "," + std::to_string(tag) + ")";
        cmp(where, et == elementTags && en == nodeTags, [&] { return et != elementTags ? diffTags(elementTags, et) : diffTags(nodeTags, en); });
    }
    void preallocateElementsByType(const int elementType, const bool elementTag, const bool nodeTag, std::vector<std::size_t>& elementTags, std::vector<std::size_t>& nodeTags,
                                   const int tag = -1) override
    {
        b_.preallocateElementsByType(elementType, elementTag, nodeTag, elementTags, nodeTags, tag);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        std::vector<std::size_t> et, en;
        m_.preallocateElementsByType(elementType, elementTag, nodeTag, et, en, tag);
        cmp("preallocateElementsByType(" + std::to_string(elementType) + ")", et.size() == elementTags.size() && en.size() == nodeTags.size(),
            [&] { return std::to_string(elementTags.size()) + "/" + std::to_string(et.size()); });
    }
    void getMaxNodeTag(std::size_t& maxTag) override
    {
        b_.getMaxNodeTag(maxTag);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        std::size_t t;
        m_.getMaxNodeTag(t);
        cmp("getMaxNodeTag", t == maxTag, [&] { return std::to_string(maxTag) + " / " + std::to_string(t); });
    }
    void getMaxElementTag(std::size_t& maxTag) override
    {
        b_.getMaxElementTag(maxTag);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        std::size_t t;
        m_.getMaxElementTag(t);
        cmp("getMaxElementTag", t == maxTag, [&] { return std::to_string(maxTag) + " / " + std::to_string(t); });
    }
    void getPeriodic(const int dim, const std::vector<int>& tags, std::vector<int>& tagMaster) override
    {
        b_.getPeriodic(dim, tags, tagMaster);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        std::vector<int> t;
        m_.getPeriodic(dim, tags, t);
        cmp("getPeriodic(" + std::to_string(dim) + ")", t == tagMaster, [&] { return std::string("ana varliklar farkli"); });
    }
    void getPeriodicNodes(const int dim, const int tag, int& tagMaster, std::vector<std::size_t>& nodeTags, std::vector<std::size_t>& nodeTagsMaster,
                          std::vector<double>& affineTransform, const bool includeHighOrderNodes = false) override
    {
        b_.getPeriodicNodes(dim, tag, tagMaster, nodeTags, nodeTagsMaster, affineTransform, includeHighOrderNodes);
        std::lock_guard<std::mutex> lk(mu_);
        sync();
        int tm;
        std::vector<std::size_t> s, m;
        std::vector<double> T;
        m_.getPeriodicNodes(dim, tag, tm, s, m, T, includeHighOrderNodes);
        // pair order is not documented: compare as sets
        std::set<std::pair<std::size_t, std::size_t>> A, B;
        for (std::size_t i = 0; i < nodeTags.size(); ++i) A.insert({nodeTags[i], nodeTagsMaster[i]});
        for (std::size_t i = 0; i < s.size(); ++i) B.insert({s[i], m[i]});
        cmp("getPeriodicNodes(" + std::to_string(dim) + "," + std::to_string(tag) + ")", tm == tagMaster && A == B, [&] {
            std::size_t onlyG = 0, onlyM = 0;
            for (auto& p : A) onlyG += !B.count(p);
            for (auto& p : B) onlyM += !A.count(p);
            return "ana " + std::to_string(tagMaster) + "/" + std::to_string(tm) + ", cift " + std::to_string(A.size()) + "/" + std::to_string(B.size()) +
                   ", yalniz Gmsh " + std::to_string(onlyG) + ", yalniz MiMesh " + std::to_string(onlyM);
        });
    }

  private:
    kern::Session& s_;
    kern::Geom& bg_; // Gmsh's own geometry: entity list and types for the resync
    kern::Geom& g_;
    kern::MeshStore& b_;
    Store m_;
    std::mutex mu_;
    bool dirty_ = true, reported_ = false;
    std::string model_;
    std::size_t gmshMaxN_ = 0, gmshMaxE_ = 0, nEnt_ = 0;
    std::map<std::string, std::size_t> byCall_;
    std::size_t nCmp_ = 0, nDiff_ = 0, nPar_ = 0, nSync_ = 0;

    template <class F> bool cmp(const std::string& what, bool ok, F detail)
    {
        ++nCmp_;
        ++byCall_[what.substr(0, what.find_first_of("( "))];
        if (ok) return true;
        ++nDiff_;
        if (nDiff_ <= 20) std::fprintf(stderr, "[MIMESH-DEPO] fark %s: %s\n", what.c_str(), detail().c_str());
        dirty_ = true; // the next read starts from Gmsh again, so one difference is reported once
        return false;
    }
    void checkMax(const char* what)
    {
        std::size_t a, b, c, d;
        b_.getMaxNodeTag(a), m_.getMaxNodeTag(b), b_.getMaxElementTag(c), m_.getMaxElementTag(d);
        cmp(std::string(what) + " en buyuk numaralar", a == b && c == d,
            [&] { return "dugum " + std::to_string(a) + "/" + std::to_string(b) + ", eleman " + std::to_string(c) + "/" + std::to_string(d); });
        gmshMaxN_ = a, gmshMaxE_ = c;
    }
    // the Gmsh store changed without us: new model, mesher run, entities added or removed
    bool changed()
    {
        if (dirty_) return true;
        std::string n;
        s_.getCurrentModel(n);
        if (n != model_) return true;
        std::size_t a, c;
        b_.getMaxNodeTag(a), b_.getMaxElementTag(c);
        if (a != gmshMaxN_ || c != gmshMaxE_) return true;
        kern::vectorpair e;
        bg_.getEntities(e, -1);
        return e.size() != nEnt_;
    }
    void sync()
    {
        if (!changed()) return;
        ++nSync_;
        dirty_ = false;
        s_.getCurrentModel(model_);
        m_.reset();
        kern::vectorpair ents;
        bg_.getEntities(ents, -1);
        nEnt_ = ents.size();
        for (auto& [d, t] : ents)
        {
            std::string ty;
            try
            {
                bg_.getType(d, t, ty);
            }
            catch (...)
            {
                ty.clear();
            }
            if (ty.find("Discrete") != std::string::npos) m_.markDiscrete(d, t);
            std::vector<std::size_t> nt;
            std::vector<double> x, p;
            b_.getNodes(nt, x, p, d, t, false, true);
            if (p.size() != nt.size() * std::size_t(d) || d == 3) p.clear(); // Gmsh returns parameters only where it has them
            m_.loadNodes(d, t, nt, x, p);
            std::vector<int> types;
            std::vector<std::vector<std::size_t>> et, en;
            b_.getElements(types, et, en, d, t);
            for (std::size_t i = 0; i < types.size(); ++i) m_.loadElements(d, t, types[i], et[i], en[i]);
            if (d == 1 || d == 2)
            {
                int tm = t;
                std::vector<std::size_t> s, m;
                std::vector<double> T;
                b_.getPeriodicNodes(d, t, tm, s, m, T, false);
                if (tm != t && T.size() >= 12) m_.setPeriodic(d, {t}, {tm}, T);
            }
        }
        b_.getMaxNodeTag(gmshMaxN_), b_.getMaxElementTag(gmshMaxE_);
        m_.setMaxTags(gmshMaxN_, gmshMaxE_);
    }
    static bool closeTo(const std::vector<double>& a, const std::vector<double>& b, double rel)
    {
        if (a.size() != b.size()) return false;
        double s = 0;
        for (double v : a) s = std::max(s, std::abs(v));
        const double tol = rel * std::max(1.0, s);
        for (std::size_t i = 0; i < a.size(); ++i)
            if (!(std::abs(a[i] - b[i]) <= tol)) return false;
        return true;
    }
    static std::string firstDiff(const std::vector<double>& a, const std::vector<double>& b)
    {
        if (a.size() != b.size()) return "boyut " + std::to_string(a.size()) + " / " + std::to_string(b.size());
        for (std::size_t i = 0; i < a.size(); ++i)
            if (a[i] != b[i]) return "[" + std::to_string(i) + "] " + std::to_string(a[i]) + " / " + std::to_string(b[i]);
        return "-";
    }
    static std::string diffTags(const std::vector<std::size_t>& a, const std::vector<std::size_t>& b)
    {
        std::size_t i = 0;
        while (i < a.size() && i < b.size() && a[i] == b[i]) ++i;
        std::string r = "boyut " + std::to_string(a.size()) + " / " + std::to_string(b.size()) + ", ilk fark [" + std::to_string(i) + "]";
        if (i < a.size()) r += " Gmsh " + std::to_string(a[i]);
        if (i < b.size()) r += " MiMesh " + std::to_string(b[i]);
        return r;
    }
};

// forwards to the hybrid mesher; every call may change the Gmsh store, so the mirror resyncs before its next read
class MirrorMesher final : public kern::Mesher
{
  public:
    MirrorMesher(kern::Mesher& h, MirrorStore& m) : h_(h), m_(m) {}
    void generate(const int dim = 3) override { h_.generate(dim), m_.touch(); }
    void setSizeCallback(std::function<double(int, int, double, double, double, double)> cb) override { h_.setSizeCallback(cb); }
    void removeSizeCallback() override { h_.removeSizeCallback(); }
    void embed(const int dim, const std::vector<int>& tags, const int inDim, const int inTag) override { h_.embed(dim, tags, inDim, inTag), m_.touch(); }
    void removeEmbedded(const kern::vectorpair& dimTags, const int dim = -1) override { h_.removeEmbedded(dimTags, dim), m_.touch(); }
    void setPeriodic(const int dim, const std::vector<int>& tags, const std::vector<int>& masters, const std::vector<double>& T) override
    {
        h_.setPeriodic(dim, tags, masters, T), m_.touch();
    }
    int fieldAdd(const std::string& type, const int tag = -1) override { return h_.fieldAdd(type, tag); }
    void fieldSetNumber(const int tag, const std::string& o, const double v) override { h_.fieldSetNumber(tag, o, v); }
    void fieldSetNumbers(const int tag, const std::string& o, const std::vector<double>& v) override { h_.fieldSetNumbers(tag, o, v); }
    void fieldSetAsBackgroundMesh(const int tag) override { h_.fieldSetAsBackgroundMesh(tag); }

  private:
    kern::Mesher& h_;
    MirrorStore& m_;
};

inline bool storeAuditRequested()
{
    const char* v = std::getenv("MIMESH_DEPO_DENETIM");
    return v && *v && std::string(v) != "0";
}

}} // namespace pm::mimesh

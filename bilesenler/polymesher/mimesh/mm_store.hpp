// mimesh/mm_store.hpp - MiMesh ag deposu: pm::kern::MeshStore'un ozgun uygulamasi (MiMesh Faz 3a)
//
// Lisans: bagimsiz yazildi; Gmsh kodu kullanilmadi. Davranis Gmsh API belgesine gore ve Gmsh ile ayni girdide ciktilar
// karsilastirilarak kuruldu (MirrorStore, asagida; 'mesher mimesh' + MIMESH_DEPO_DENETIM=1):
//   - dugum ve eleman numaralari: verilmezse en buyuk numara + 1'den; en buyuk numara temizlemede kuculmez (Gmsh gibi)
//   - getNodes(dim, tag, includeBoundary): varligin kendi dugumleri ekleme sirasiyla; includeBoundary ile ardindan
//     kapanisi: boyut boyut asagi, her boyutta sinir sirasiyla ilk gorulen varliklar. dim < 0: butun varliklar (boyut,
//     numara sirasiyla), parametre yok
//   - getElements: tur numarasina gore artan, her turde varliklar (boyut, numara) sirasiyla
//   - getElementsByType(..., task, numTasks): numTasks > 1 ise cagiran preallocateElementsByType ile ayirir, her gorev
//     kendi dilimini doldurur (dilim siniri: i * N / numTasks)
// Varlik listesi geometri cekirdeginden (kern::Geom) ve addDiscreteEntity ile eklenenlerden gelir.
// Henuz kullanilmiyor: Gmsh tet ureticisi kendi deposuna yazdigi icin, uretimde depo tet cekirdegiyle (Faz 3) birlikte
// degisecek. Simdilik MirrorStore ile dogrulaniyor.
#pragma once
#include "../pm_kernel.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <cstdio>
#include <map>
#include <set>
#include <stdexcept>
#include <string>
#include <unordered_map>
#include <vector>

namespace pm { namespace mimesh {

// element type -> (nodes per element, dimension); Gmsh numbering of the first-order types (documented in its manual)
inline bool elementInfo(int type, int& nn, int& dim)
{
    switch (type)
    {
    case 15: nn = 1, dim = 0; return true; // point
    case 1: nn = 2, dim = 1; return true;  // line
    case 2: nn = 3, dim = 2; return true;  // triangle
    case 3: nn = 4, dim = 2; return true;  // quadrangle
    case 4: nn = 4, dim = 3; return true;  // tetrahedron
    case 5: nn = 8, dim = 3; return true;  // hexahedron
    case 6: nn = 6, dim = 3; return true;  // prism
    case 7: nn = 5, dim = 3; return true;  // pyramid
    default: return false;
    }
}

class Store final : public kern::MeshStore
{
  public:
    explicit Store(kern::Geom& g) : g_(g) {}

    struct Ent
    {
        std::vector<std::size_t> nodes;
        std::vector<double> xyz, par; // par: npar per node (0, 1 or 2)
        int npar = -1;
        std::map<int, std::pair<std::vector<std::size_t>, std::vector<std::size_t>>> el; // type -> (tags, connectivity)
    };

    // ---- writing
    int addDiscreteEntity(const int dim, const int tag = -1, const std::vector<int>& = std::vector<int>()) override
    {
        int t = tag;
        if (t < 0)
        {
            t = 0;
            for (auto& [d, x] : entities(dim)) t = std::max(t, x);
            t += 1;
        }
        discrete_.insert({dim, t});
        ents_[{dim, t}];
        return t;
    }
    void addNodes(const int dim, const int tag, const std::vector<std::size_t>& nodeTags, const std::vector<double>& coord,
                  const std::vector<double>& parametricCoord = std::vector<double>()) override
    {
        const std::size_t n = coord.size() / 3;
        if (!nodeTags.empty() && nodeTags.size() != n) throw std::runtime_error("MiMesh depo: addNodes dugum / koordinat sayisi farkli");
        Ent& e = ents_[{dim, tag}];
        const int np = n ? int(parametricCoord.size() / n) : 0;
        if (e.npar < 0 || e.nodes.empty()) e.npar = np;
        for (std::size_t i = 0; i < n; ++i)
        {
            const std::size_t t = nodeTags.empty() ? ++maxNode_ : nodeTags[i];
            maxNode_ = std::max(maxNode_, t);
            node_[t] = {dim, tag, e.nodes.size()};
            e.nodes.push_back(t);
            e.xyz.insert(e.xyz.end(), coord.begin() + long(3 * i), coord.begin() + long(3 * i + 3));
            for (int k = 0; k < e.npar; ++k) e.par.push_back(k < np ? parametricCoord[std::size_t(np) * i + std::size_t(k)] : 0.0);
        }
    }
    void addElementsByType(const int tag, const int elementType, const std::vector<std::size_t>& elementTags, const std::vector<std::size_t>& nodeTags) override
    {
        int nn, dim;
        if (!elementInfo(elementType, nn, dim)) throw std::runtime_error("MiMesh depo: eleman turu " + std::to_string(elementType) + " desteklenmiyor");
        const std::size_t n = nodeTags.size() / std::size_t(nn);
        auto& [tags, conn] = ents_[{dim, tag}].el[elementType];
        for (std::size_t i = 0; i < n; ++i)
        {
            const std::size_t t = elementTags.empty() ? ++maxElem_ : elementTags[i];
            maxElem_ = std::max(maxElem_, t);
            tags.push_back(t);
        }
        conn.insert(conn.end(), nodeTags.begin(), nodeTags.begin() + long(n * std::size_t(nn)));
    }
    void setNode(const std::size_t nodeTag, const std::vector<double>& coord, const std::vector<double>& parametricCoord) override
    {
        auto it = node_.find(nodeTag);
        if (it == node_.end()) throw std::runtime_error("MiMesh depo: dugum " + std::to_string(nodeTag) + " yok");
        Ent& e = ents_[{it->second.dim, it->second.tag}];
        for (int k = 0; k < 3 && k < int(coord.size()); ++k) e.xyz[3 * it->second.index + std::size_t(k)] = coord[std::size_t(k)];
        for (int k = 0; k < e.npar && k < int(parametricCoord.size()); ++k) e.par[std::size_t(e.npar) * it->second.index + std::size_t(k)] = parametricCoord[std::size_t(k)];
    }
    void clearMesh(const kern::vectorpair& dimTags = kern::vectorpair()) override
    {
        // Bellek: vector::clear() kapasiteyi, unordered_map::clear() kova dizisini tutar; ag birakilinca (polyMesher tet
        // cikarimindan sonra butun agi siler) bu bellek kosunun sonuna kadar bos dururdu. Bos kapla takas kapasiteyi de
        // geri verir; varligin kaydi (ents_ girdisi, npar = -1) eskisiyle aynidir.
        auto clearOne = [&](Ent& e, bool eraseNodes) {
            if (eraseNodes)
                for (std::size_t t : e.nodes) node_.erase(t);
            std::vector<std::size_t>().swap(e.nodes);
            std::vector<double>().swap(e.xyz);
            std::vector<double>().swap(e.par);
            e.el.clear(), e.npar = -1;
        };
        if (dimTags.empty())
        {
            for (auto& [k, e] : ents_) clearOne(e, false);
            std::unordered_map<std::size_t, NodeRef>().swap(node_);
            perNodes_.clear();
            return;
        }
        for (auto& dt : dimTags)
        {
            auto it = ents_.find(dt);
            if (it != ents_.end()) clearOne(it->second, true);
            perNodes_.erase(dt);
        }
    }
    void rebuildNodeCache(const bool = true) override {}
    void rebuildElementCache(const bool = true) override {}

    // ---- reading
    void getNodes(std::vector<std::size_t>& nodeTags, std::vector<double>& coord, std::vector<double>& parametricCoord, const int dim = -1, const int tag = -1,
                  const bool includeBoundary = false, const bool returnParametricCoord = true) override
    {
        nodeTags.clear(), coord.clear(), parametricCoord.clear();
        std::vector<std::pair<int, int>> list;
        if (dim < 0) list = allEntities();
        else if (tag < 0) list = entities(dim);
        else list = {{dim, tag}};
        const bool wantPar = returnParametricCoord && dim >= 1 && dim <= 2;
        for (auto& dt : list)
        {
            append(dt, nodeTags, coord, wantPar ? &parametricCoord : nullptr, dt.first);
            if (!includeBoundary) continue;
            for (auto& b : closure(dt))
            {
                const std::size_t from = nodeTags.size();
                append(b, nodeTags, coord, nullptr, dt.first);
                if (wantPar) reparam(dt, coord, from, nodeTags.size(), parametricCoord);
            }
        }
    }
    void getElements(std::vector<int>& elementTypes, std::vector<std::vector<std::size_t>>& elementTags, std::vector<std::vector<std::size_t>>& nodeTags, const int dim = -1,
                     const int tag = -1) override
    {
        elementTypes.clear(), elementTags.clear(), nodeTags.clear();
        std::vector<std::pair<int, int>> list = dim < 0 ? allEntities() : tag < 0 ? entities(dim) : std::vector<std::pair<int, int>>{{dim, tag}};
        std::map<int, std::pair<std::vector<std::size_t>, std::vector<std::size_t>>> by;
        for (auto& dt : list)
        {
            auto it = ents_.find(dt);
            if (it == ents_.end()) continue;
            for (auto& [type, tc] : it->second.el)
            {
                auto& o = by[type];
                o.first.insert(o.first.end(), tc.first.begin(), tc.first.end());
                o.second.insert(o.second.end(), tc.second.begin(), tc.second.end());
            }
        }
        for (auto& [type, tc] : by)
        {
            if (tc.first.empty()) continue;
            elementTypes.push_back(type), elementTags.push_back(std::move(tc.first)), nodeTags.push_back(std::move(tc.second));
        }
    }
    void getElementsByType(const int elementType, std::vector<std::size_t>& elementTags, std::vector<std::size_t>& nodeTags, const int tag = -1, const std::size_t task = 0,
                           const std::size_t numTasks = 1) override
    {
        int nn, dim;
        if (!elementInfo(elementType, nn, dim)) throw std::runtime_error("MiMesh depo: eleman turu " + std::to_string(elementType) + " desteklenmiyor");
        std::vector<std::size_t> et, en;
        for (auto& dt : tag < 0 ? entities(dim) : std::vector<std::pair<int, int>>{{dim, tag}})
        {
            auto it = ents_.find(dt);
            if (it == ents_.end()) continue;
            auto jt = it->second.el.find(elementType);
            if (jt == it->second.el.end()) continue;
            et.insert(et.end(), jt->second.first.begin(), jt->second.first.end());
            en.insert(en.end(), jt->second.second.begin(), jt->second.second.end());
        }
        // an output array of exactly the right size counts as preallocated and only those are filled (observed: a
        // preallocated node array leaves the tag array empty); if neither is, both are filled. numTasks > 1: each task
        // fills its slice i * N / numTasks of the preallocated arrays
        const std::size_t N = et.size();
        const bool pe = elementTags.size() == N, pn = nodeTags.size() == N * std::size_t(nn);
        if (numTasks <= 1 && !pe && !pn)
        {
            elementTags = std::move(et), nodeTags = std::move(en);
            return;
        }
        const std::size_t T = std::max<std::size_t>(numTasks, 1), a = task * N / T, b = (task + 1) * N / T;
        if (pe)
            for (std::size_t i = a; i < b; ++i) elementTags[i] = et[i];
        if (pn)
            for (std::size_t i = a * std::size_t(nn); i < b * std::size_t(nn); ++i) nodeTags[i] = en[i];
    }
    void preallocateElementsByType(const int elementType, const bool elementTag, const bool nodeTag, std::vector<std::size_t>& elementTags, std::vector<std::size_t>& nodeTags,
                                   const int tag = -1) override
    {
        int nn, dim;
        if (!elementInfo(elementType, nn, dim)) throw std::runtime_error("MiMesh depo: eleman turu " + std::to_string(elementType) + " desteklenmiyor");
        std::size_t n = 0;
        for (auto& dt : tag < 0 ? entities(dim) : std::vector<std::pair<int, int>>{{dim, tag}})
        {
            auto it = ents_.find(dt);
            if (it == ents_.end()) continue;
            auto jt = it->second.el.find(elementType);
            if (jt != it->second.el.end()) n += jt->second.first.size();
        }
        if (elementTag) elementTags.assign(n, 0);
        if (nodeTag) nodeTags.assign(n * std::size_t(nn), 0);
    }
    void getMaxNodeTag(std::size_t& maxTag) override { maxTag = maxNode_; }
    void getMaxElementTag(std::size_t& maxTag) override { maxTag = maxElem_; }

    // ---- periodicity: the entity pairs (set by the mesher), node pairs by position under the transformation
    void setPeriodic(int dim, const std::vector<int>& tags, const std::vector<int>& masters, const std::vector<double>& affine)
    {
        for (std::size_t i = 0; i < tags.size() && i < masters.size(); ++i) per_[{dim, tags[i]}] = {masters[i], affine}, perNodes_.erase({dim, tags[i]});
    }
    void getPeriodic(const int dim, const std::vector<int>& tags, std::vector<int>& tagMaster) override
    {
        tagMaster.clear();
        for (int t : tags)
        {
            auto it = per_.find({dim, t});
            tagMaster.push_back(it == per_.end() ? t : it->second.master);
        }
    }
    void getPeriodicNodes(const int dim, const int tag, int& tagMaster, std::vector<std::size_t>& nodeTags, std::vector<std::size_t>& nodeTagsMaster,
                          std::vector<double>& affineTransform, const bool = false) override
    {
        nodeTags.clear(), nodeTagsMaster.clear(), affineTransform.clear();
        auto it = per_.find({dim, tag});
        if (it == per_.end())
        {
            tagMaster = tag;
            return;
        }
        tagMaster = it->second.master, affineTransform = it->second.T;
        auto& pairs = perNodes_[{dim, tag}];
        if (pairs.empty()) pairs = matchNodes(dim, tag, it->second.master, it->second.T);
        for (auto& [s, m] : pairs) nodeTags.push_back(s), nodeTagsMaster.push_back(m);
    }

    // ---- loading a snapshot of another store (MirrorStore resync)
    void reset()
    {
        ents_.clear(), node_.clear(), discrete_.clear(), per_.clear(), perNodes_.clear();
        maxNode_ = maxElem_ = 0;
    }
    void loadNodes(int dim, int tag, const std::vector<std::size_t>& nodes, const std::vector<double>& xyz, const std::vector<double>& par)
    {
        Ent& e = ents_[{dim, tag}];
        e.npar = nodes.empty() ? -1 : int(par.size() / nodes.size());
        e.nodes = nodes, e.xyz = xyz, e.par = par;
        for (std::size_t i = 0; i < nodes.size(); ++i) node_[nodes[i]] = {dim, tag, i};
    }
    void loadElements(int dim, int tag, int type, const std::vector<std::size_t>& tags, const std::vector<std::size_t>& conn)
    {
        auto& tc = ents_[{dim, tag}].el[type];
        tc.first = tags, tc.second = conn;
    }
    // the geometry removed an entity (its mesh goes with it)
    void entityRemoved(int dim, int tag)
    {
        clearMesh({{dim, tag}});
        discrete_.erase({dim, tag}), ents_.erase({dim, tag}), per_.erase({dim, tag});
    }
    void markDiscrete(int dim, int tag) { discrete_.insert({dim, tag}), ents_[{dim, tag}]; }
    bool isDiscrete(int dim, int tag) const { return discrete_.count({dim, tag}) != 0; }
    std::vector<std::pair<int, int>> discreteEntities(int dim) const
    {
        std::vector<std::pair<int, int>> r;
        for (auto& d : discrete_)
            if (dim < 0 || d.first == dim) r.push_back(d);
        return r;
    }

    // ---- snapshot (Gmsh-free 'mesher mimesh': surfaceSave / surfaceLoad write and read the store itself). Binary,
    // machine-local (the reuse file is only read back by the same program on the same machine)
    std::string dump() const
    {
        std::string b;
        auto put = [&b](const void* p, std::size_t n) { b.append(static_cast<const char*>(p), n); };
        auto putU = [&](std::uint64_t v) { put(&v, 8); };
        auto putI = [&](std::int64_t v) { put(&v, 8); };
        auto putS = [&](const std::vector<std::size_t>& v) {
            putU(v.size());
            for (std::size_t x : v) putU(x);
        };
        auto putD = [&](const std::vector<double>& v) {
            putU(v.size());
            if (!v.empty()) put(v.data(), 8 * v.size());
        };
        b = "MIMESHDEPO1";
        putU(maxNode_), putU(maxElem_);
        putU(discrete_.size());
        for (auto& [d, t] : discrete_) putI(d), putI(t);
        putU(ents_.size());
        for (auto& [k, e] : ents_)
        {
            putI(k.first), putI(k.second), putI(e.npar);
            putS(e.nodes), putD(e.xyz), putD(e.par);
            putU(e.el.size());
            for (auto& [type, tc] : e.el) putI(type), putS(tc.first), putS(tc.second);
        }
        putU(per_.size());
        for (auto& [k, p] : per_) putI(k.first), putI(k.second), putI(p.master), putD(p.T);
        return b;
    }
    // merges a snapshot into the store (like merging a mesh file: the entities in it get its mesh)
    void load(const std::string& b)
    {
        std::size_t at = 0;
        auto need = [&](std::size_t n) {
            if (at + n > b.size()) throw std::runtime_error("MiMesh depo: kayit kisa / bozuk");
        };
        auto get = [&](void* p, std::size_t n) { need(n), std::memcpy(p, b.data() + at, n), at += n; };
        auto getU = [&] { std::uint64_t v; get(&v, 8); return v; };
        auto getI = [&] { std::int64_t v; get(&v, 8); return v; };
        auto getS = [&](std::vector<std::size_t>& v) {
            const std::uint64_t n = getU();
            need(8 * n), v.resize(n);
            for (auto& x : v) x = std::size_t(getU());
        };
        auto getD = [&](std::vector<double>& v) {
            const std::uint64_t n = getU();
            need(8 * n), v.resize(n);
            if (n) get(v.data(), 8 * n);
        };
        if (b.compare(0, 11, "MIMESHDEPO1") != 0) throw std::runtime_error("MiMesh depo: kayit bicimi taninmadi");
        at = 11;
        const std::size_t mn = std::size_t(getU()), me = std::size_t(getU());
        for (std::uint64_t n = getU(); n; --n)
        {
            const int d = int(getI()), t = int(getI());
            discrete_.insert({d, t});
        }
        for (std::uint64_t n = getU(); n; --n)
        {
            const std::pair<int, int> k{int(getI()), int(getI())};
            clearMesh({k});
            Ent& e = ents_[k];
            e.npar = int(getI());
            getS(e.nodes), getD(e.xyz), getD(e.par);
            for (std::size_t i = 0; i < e.nodes.size(); ++i) node_[e.nodes[i]] = {k.first, k.second, i};
            for (std::uint64_t m = getU(); m; --m)
            {
                const int type = int(getI());
                auto& tc = e.el[type];
                getS(tc.first), getS(tc.second);
            }
        }
        for (std::uint64_t n = getU(); n; --n)
        {
            const std::pair<int, int> k{int(getI()), int(getI())};
            Per p;
            p.master = int(getI());
            getD(p.T);
            per_[k] = p, perNodes_.erase(k);
        }
        maxNode_ = std::max(maxNode_, mn), maxElem_ = std::max(maxElem_, me);
    }
    void setMaxTags(std::size_t n, std::size_t e) { maxNode_ = n, maxElem_ = e; }

  private:
    struct NodeRef
    {
        int dim = 0, tag = 0;
        std::size_t index = 0;
    };
    struct Per
    {
        int master = 0;
        std::vector<double> T;
    };
    kern::Geom& g_;
    std::map<std::pair<int, int>, Ent> ents_;
    std::unordered_map<std::size_t, NodeRef> node_;
    std::set<std::pair<int, int>> discrete_;
    std::map<std::pair<int, int>, Per> per_;
    std::map<std::pair<int, int>, std::vector<std::pair<std::size_t, std::size_t>>> perNodes_;
    std::size_t maxNode_ = 0, maxElem_ = 0;

    std::vector<std::pair<int, int>> entities(int dim)
    {
        kern::vectorpair e;
        try
        {
            g_.getEntities(e, dim);
        }
        catch (...)
        {
            e.clear();
        }
        std::set<std::pair<int, int>> s(e.begin(), e.end());
        for (auto& d : discrete_)
            if (d.first == dim) s.insert(d);
        return {s.begin(), s.end()};
    }
    std::vector<std::pair<int, int>> allEntities()
    {
        std::vector<std::pair<int, int>> r;
        for (int d = 0; d <= 3; ++d)
            for (auto& e : entities(d)) r.push_back(e);
        return r;
    }
    // the boundary entities of dt, dimension by dimension downwards (observed Gmsh order): the direct boundary as the
    // geometry lists it, repeats kept (a seam curve twice, a closed curve's point twice); deeper levels each entity once,
    // in first-seen order, except the points, which come sorted by tag
    std::vector<std::pair<int, int>> closure(const std::pair<int, int>& dt)
    {
        std::vector<std::pair<int, int>> out, level{dt};
        for (int d = dt.first - 1; d >= 0; --d)
        {
            const bool first = d == dt.first - 1;
            std::vector<std::pair<int, int>> next;
            std::set<std::pair<int, int>> seen;
            for (auto& e : level)
            {
                if (discrete_.count(e)) continue;
                kern::vectorpair b;
                try
                {
                    g_.getBoundary({e}, b, false, false, false);
                }
                catch (...)
                {
                    continue;
                }
                for (auto& [bd, bt] : b)
                {
                    const std::pair<int, int> k{bd, std::abs(bt)};
                    if (bd == d && (seen.insert(k).second || first)) next.push_back(k);
                }
            }
            if (!first && d == 0) std::sort(next.begin(), next.end());
            out.insert(out.end(), next.begin(), next.end());
            // the next level starts from each entity once
            std::vector<std::pair<int, int>> uniq;
            std::set<std::pair<int, int>> u;
            for (auto& e : next)
                if (u.insert(e).second) uniq.push_back(e);
            level = std::move(uniq);
        }
        return out;
    }
    void append(const std::pair<int, int>& dt, std::vector<std::size_t>& tags, std::vector<double>& xyz, std::vector<double>* par, int dimOfQuery)
    {
        auto it = ents_.find(dt);
        if (it == ents_.end()) return;
        const Ent& e = it->second;
        tags.insert(tags.end(), e.nodes.begin(), e.nodes.end());
        xyz.insert(xyz.end(), e.xyz.begin(), e.xyz.end());
        if (!par) return;
        const int want = dimOfQuery;
        for (std::size_t i = 0; i < e.nodes.size(); ++i)
            for (int k = 0; k < want; ++k) par->push_back(k < e.npar ? e.par[std::size_t(e.npar) * i + std::size_t(k)] : 0.0);
    }
    void reparam(const std::pair<int, int>& dt, const std::vector<double>& xyz, std::size_t from, std::size_t to, std::vector<double>& par)
    {
        std::vector<double> c(xyz.begin() + long(3 * from), xyz.begin() + long(3 * to)), p;
        try
        {
            g_.getParametrization(dt.first, dt.second, c, p);
        }
        catch (...)
        {
            p.clear();
        }
        p.resize((to - from) * std::size_t(dt.first), 0.0);
        par.insert(par.end(), p.begin(), p.end());
    }
    std::vector<std::pair<std::size_t, std::size_t>> matchNodes(int dim, int slave, int master, const std::vector<double>& T)
    {
        std::vector<std::size_t> st, mt;
        std::vector<double> sx, mx, p;
        getNodes(st, sx, p, dim, slave, true, false);
        getNodes(mt, mx, p, dim, master, true, false);
        double lo[3] = {1e300, 1e300, 1e300}, hi[3] = {-1e300, -1e300, -1e300};
        for (std::size_t i = 0; i < sx.size(); ++i) lo[i % 3] = std::min(lo[i % 3], sx[i]), hi[i % 3] = std::max(hi[i % 3], sx[i]);
        const double tol = 1e-7 * std::max(1e-300, std::sqrt((hi[0] - lo[0]) * (hi[0] - lo[0]) + (hi[1] - lo[1]) * (hi[1] - lo[1]) + (hi[2] - lo[2]) * (hi[2] - lo[2])));
        std::vector<std::pair<double, std::size_t>> byX;
        for (std::size_t i = 0; i < st.size(); ++i) byX.push_back({sx[3 * i], i});
        std::sort(byX.begin(), byX.end());
        std::vector<std::pair<std::size_t, std::size_t>> r;
        std::set<std::size_t> used;
        for (std::size_t j = 0; j < mt.size(); ++j)
        {
            const double x = mx[3 * j], y = mx[3 * j + 1], z = mx[3 * j + 2];
            const double X = T[0] * x + T[1] * y + T[2] * z + T[3], Y = T[4] * x + T[5] * y + T[6] * z + T[7], Z = T[8] * x + T[9] * y + T[10] * z + T[11];
            auto lo2 = std::lower_bound(byX.begin(), byX.end(), std::make_pair(X - tol, std::size_t(0)));
            for (auto it = lo2; it != byX.end() && it->first <= X + tol; ++it)
            {
                const std::size_t i = it->second;
                if (std::abs(sx[3 * i + 1] - Y) <= tol && std::abs(sx[3 * i + 2] - Z) <= tol && used.insert(st[i]).second)
                {
                    r.push_back({st[i], mt[j]});
                    break;
                }
            }
        }
        return r;
    }
};

}} // namespace pm::mimesh

// pm_cellmerge.hpp - merges a collapsed cell of a finished polyhedral mesh into a face neighbour (standard library
// only; polyMesher runs it automatically after the point search of the [AUTO-BL] local repair, stage 2c).
//
// Why: some failing faces belong to a cell that no movement of its points can mend: a cell of two faces and three
// points (volume 0), or a sliver a thousand times smaller than the cells around it, wedged between them.  The point
// search (pm_localrepair.hpp) then stops with one to three invalid faces however many rings of points it may move.
// A polyhedral mesh does not need that cell: without the face(s) between it and one neighbour the two are one cell.
//
// How: the failing faces are grouped into clusters (faces with a common cell).  Every cluster is worked on in a small
// copy of the mesh around it.  The cells with the most failing faces are tried first, each with its face neighbours;
// a trial merges the pair, runs the point search around the merged cell and counts what still fails.  The first trial
// without a failing face is taken, otherwise the best one if it is better than before (at most 'maxRounds' merges per
// cluster).  Serial and in a fixed order: the same result for any thread count.
//   never merged  cells the caller marks (keep[c]: the layer cells, so no layer is lost), pairs whose merge would
//                 leave a point without faces or a cell that is not a simple closed surface.
// The caller applies the result to its mesh, runs its full check and rolls back when that is not better.
#ifndef PM_CELLMERGE_HPP
#define PM_CELLMERGE_HPP

#include "pm_localrepair.hpp"

#include <functional>
#include <map>

namespace pcm
{
using IntFaces = std::vector<std::vector<int>>;

struct Options
{
    int rings = 5;        // rings of cells around a cluster that are copied
    int freeRings = 3;    // points with every cell inside this many rings may move
    int maxRounds = 4;    // merges per cluster
    int maxCells = 4;     // cells tried per round
    int maxClusters = 200; // more clusters: not a local defect, not tried
};
struct Result
{
    std::vector<std::pair<int, int>> merges;       // (removed cell, cell it went into): ids of the input mesh
    std::vector<std::pair<int, plr::V>> moved;     // new positions of points
    int clusters = 0, mended = 0, trials = 0;      // mended: clusters left without a failing face
};

struct SubMesh
{
    std::vector<plr::V> pts;
    IntFaces faces;               // internal faces first
    std::vector<int> owner, neigh; // neigh.size() internal faces
    int nCells = 0;
    std::vector<int> cellId;      // -> cell of the full mesh
    std::vector<char> keep;       // cells that are never merged
    std::vector<char> fixed;
    std::vector<plr::OrderCon> cons;
    std::unordered_map<int, plr::V> slide;
};

inline std::vector<std::vector<int>> cellFaces(const SubMesh& m)
{
    std::vector<std::vector<int>> cf;
    cf.resize(size_t(m.nCells));
    for (size_t f = 0; f < m.faces.size(); ++f)
    {
        cf[size_t(m.owner[f])].push_back(int(f));
        if (f < m.neigh.size()) cf[size_t(m.neigh[f])].push_back(int(f));
    }
    return cf;
}

// The union of the cells a and b without the faces between them is one simple closed surface (every edge used twice,
// in opposite directions, Euler number 2) and no point of the removed faces is left without a face.
inline bool canMerge(const SubMesh& m, const std::vector<std::vector<int>>& cf, int a, int b)
{
    auto other = [&](int f, int c) { return size_t(f) >= m.neigh.size() ? -1 : m.owner[size_t(f)] == c ? m.neigh[size_t(f)] : m.owner[size_t(f)]; };
    std::vector<int> hull, gone;
    for (int f : cf[size_t(a)]) (other(f, a) == b ? gone : hull).push_back(f);
    if (gone.empty()) return false;
    const size_t nA = hull.size();
    for (int f : cf[size_t(b)])
        if (other(f, b) != a) hull.push_back(f);
    if (hull.size() < 4) return false;
    std::map<std::pair<int, int>, std::pair<int, int>> edge; // -> uses, sum of directions
    std::vector<int> v;
    for (size_t k = 0; k < hull.size(); ++k)
    {
        const auto& fv = m.faces[size_t(hull[k])];
        const bool out = m.owner[size_t(hull[k])] == (k < nA ? a : b);
        for (size_t i = 0; i < fv.size(); ++i)
        {
            const int p = fv[i], q = fv[i + 1 < fv.size() ? i + 1 : 0];
            auto& e = edge[{std::min(p, q), std::max(p, q)}];
            ++e.first, e.second += (p < q) == out ? 1 : -1;
            v.push_back(p);
        }
    }
    for (auto& e : edge)
        if (e.second.first != 2 || e.second.second != 0) return false;
    std::sort(v.begin(), v.end());
    v.erase(std::unique(v.begin(), v.end()), v.end());
    if (long(v.size()) - long(edge.size()) + long(hull.size()) != 2) return false;
    for (int f : gone)
        for (int p : m.faces[size_t(f)])
            if (!std::binary_search(v.begin(), v.end(), p)) return false;
    return true;
}

// cell a into b: the faces between them go, the ids above a move down by one.  faceMap: old face -> new (-1: gone)
inline void mergeCells(SubMesh& m, int a, int b, std::vector<int>& faceMap)
{
    const size_t nF = m.faces.size(), nI = m.neigh.size();
    auto id = [&](int c) {
        if (c == a) c = b;
        return c > a ? c - 1 : c;
    };
    faceMap.assign(nF, -1);
    IntFaces F;
    std::vector<int> O, N;
    F.reserve(nF), O.reserve(nF), N.reserve(nI);
    for (size_t f = 0; f < nF; ++f)
    {
        int o = id(m.owner[f]), n = f < nI ? id(m.neigh[f]) : -1;
        if (o == n) continue;
        faceMap[f] = int(F.size());
        F.push_back(std::move(m.faces[f]));
        if (n >= 0 && n < o) std::swap(o, n), std::reverse(F.back().begin(), F.back().end());
        O.push_back(o);
        if (n >= 0) N.push_back(n);
    }
    m.faces.swap(F), m.owner.swap(O), m.neigh.swap(N);
    m.cellId.erase(m.cellId.begin() + a), m.keep.erase(m.keep.begin() + a);
    --m.nCells;
}

// cells with fewer than 4 faces: invalid, and no movement of points mends them
inline int fewFaceCells(const SubMesh& m, std::vector<int>* facesOf = nullptr)
{
    std::vector<int> n(size_t(m.nCells), 0);
    for (size_t f = 0; f < m.faces.size(); ++f)
    {
        ++n[size_t(m.owner[f])];
        if (f < m.neigh.size()) ++n[size_t(m.neigh[f])];
    }
    if (facesOf) // the faces of these cells are added to the list
    {
        for (size_t f = 0; f < m.faces.size(); ++f)
            if (n[size_t(m.owner[f])] < 4 || (f < m.neigh.size() && n[size_t(m.neigh[f])] < 4)) facesOf->push_back(int(f));
        std::sort(facesOf->begin(), facesOf->end());
        facesOf->erase(std::unique(facesOf->begin(), facesOf->end()), facesOf->end());
    }
    return int(std::count_if(n.begin(), n.end(), [](int k) { return k < 4; }));
}

// left: faces that still fail (with every face of a cell with fewer than 4 faces); must: only the clusters with one of
// these faces are worked on (the invalid ones: a face merely beyond a limit is no reason to merge cells).  keep[c] != 0: the cell is never merged.  fixed / cons / slide / P: as given to
// plr::repair for the same mesh.
template <class Pt, class Faces>
inline Result run(const std::vector<Pt>& pts, const Faces& faces, const std::vector<int>& owner, const std::vector<int>& neigh, int nCells,
                  const std::vector<char>& keep, const std::vector<char>& fixed, const std::vector<plr::OrderCon>& cons,
                  const std::unordered_map<int, plr::V>& slide, const std::vector<int>& left,
                  const std::vector<int>& must, const plr::Params& P, const Options& O = Options())
{
    Result R;
    const int nF = int(faces.size()), nI = int(neigh.size());
    // ---- clusters: failing faces with a common cell (union-find over their cells)
    std::map<int, int> up;
    std::function<int(int)> root = [&](int c) { return up[c] == c ? c : up[c] = root(up[c]); };
    for (int f : left)
    {
        const int o = owner[size_t(f)], n = f < nI ? neigh[size_t(f)] : o;
        for (int c : {o, n}) up.insert({c, c});
        const int a = root(o), b = root(n);
        if (a != b) up[std::max(a, b)] = std::min(a, b);
    }
    std::map<int, std::vector<int>> clusters;
    for (int f : left) clusters[root(owner[size_t(f)])].push_back(f);
    {
        std::map<int, std::vector<int>> m;
        for (int f : must)
        {
            auto it = clusters.find(up.count(owner[size_t(f)]) ? root(owner[size_t(f)]) : -1);
            if (it != clusters.end()) m[it->first] = it->second;
        }
        clusters.swap(m);
    }
    R.clusters = int(clusters.size());
    if (clusters.empty() || R.clusters > O.maxClusters) return R;
    // ---- the clusters are taken one by one over a cell -> faces table of the neighbourhood of all of them
    std::vector<int> lab(size_t(nCells), -1);
    {
        std::vector<char> in(size_t(nCells), 0);
        for (auto& k : up) in[size_t(k.first)] = 1;
        for (int r = 0; r < O.rings; ++r)
        {
            std::vector<char> nx = in;
            for (int f = 0; f < nI; ++f)
                if (in[size_t(owner[size_t(f)])] || in[size_t(neigh[size_t(f)])]) nx[size_t(owner[size_t(f)])] = nx[size_t(neigh[size_t(f)])] = 1;
            in.swap(nx);
        }
        int n = 0;
        for (int c = 0; c < nCells; ++c)
            if (in[size_t(c)]) lab[size_t(c)] = n++;
        std::vector<std::vector<int>> cf;
        cf.resize(size_t(n));
        for (int f = 0; f < nF; ++f)
        {
            const int a = lab[size_t(owner[size_t(f)])], b = f < nI ? lab[size_t(neigh[size_t(f)])] : -1;
            if (a >= 0) cf[size_t(a)].push_back(f);
            if (b >= 0) cf[size_t(b)].push_back(f);
        }
        std::vector<char> gone(size_t(nCells), 0); // merged away or changed by an earlier cluster
        std::unordered_map<int, std::vector<int>> consAt; // constraints by their upper point
        std::vector<char> ptIn(pts.size(), 0);
        for (int f = 0; f < nF; ++f)
            if (lab[size_t(owner[size_t(f)])] >= 0 || (f < nI && lab[size_t(neigh[size_t(f)])] >= 0))
                for (int v : faces[size_t(f)]) ptIn[size_t(v)] = 1;
        for (size_t i = 0; i < cons.size(); ++i)
            if (ptIn[size_t(cons[i].hi)] && ptIn[size_t(cons[i].lo)]) consAt[cons[i].hi].push_back(int(i));
        for (auto& cl : clusters)
        {
            // ---- the copy
            std::map<int, int> rg;
            std::vector<int> front;
            for (int f : cl.second)
                for (int c : {owner[size_t(f)], f < nI ? neigh[size_t(f)] : owner[size_t(f)]})
                    if (rg.insert({c, 0}).second) front.push_back(c);
            for (int r = 1; r <= O.rings; ++r)
            {
                std::vector<int> nx;
                for (int c : front)
                    for (int f : cf[size_t(lab[size_t(c)])])
                    {
                        if (f >= nI) continue;
                        const int o = owner[size_t(f)] == c ? neigh[size_t(f)] : owner[size_t(f)];
                        if (rg.insert({o, r}).second) nx.push_back(o);
                    }
                front.swap(nx);
            }
            bool touched = false; // next to an earlier merge: the copy would be out of date (the next call sees it again)
            for (auto& k : rg) touched = touched || gone[size_t(k.first)];
            if (touched) continue;
            SubMesh S;
            std::map<int, int> cid;
            for (auto& k : rg) cid[k.first] = S.nCells++, S.cellId.push_back(k.first), S.keep.push_back(keep.empty() ? 0 : keep[size_t(k.first)]);
            std::vector<int> fl;
            for (auto& k : rg)
                for (int f : cf[size_t(lab[size_t(k.first)])]) fl.push_back(f);
            std::sort(fl.begin(), fl.end());
            fl.erase(std::unique(fl.begin(), fl.end()), fl.end());
            auto inside = [&](int f) { return f < nI && cid.count(owner[size_t(f)]) && cid.count(neigh[size_t(f)]); };
            std::stable_partition(fl.begin(), fl.end(), inside);
            std::map<int, int> pid;
            std::vector<int> pg;
            std::map<int, int> fid;
            for (int f : fl)
            {
                std::vector<int> fv;
                for (int v : faces[size_t(f)])
                {
                    auto it = pid.insert({v, int(pg.size())});
                    if (it.second) pg.push_back(v);
                    fv.push_back(it.first->second);
                }
                fid[f] = int(S.faces.size());
                const bool own = cid.count(owner[size_t(f)]) != 0;
                if (!own) std::reverse(fv.begin(), fv.end()); // outer face of the copy seen from its only cell
                S.faces.push_back(fv);
                S.owner.push_back(cid.at(own ? owner[size_t(f)] : neigh[size_t(f)]));
                if (inside(f)) S.neigh.push_back(cid.at(neigh[size_t(f)]));
            }
            S.fixed.assign(pg.size(), 0);
            for (size_t i = 0; i < pg.size(); ++i)
            {
                const auto& p = pts[size_t(pg[i])];
                S.pts.push_back({p.x, p.y, p.z});
                S.fixed[i] = fixed[size_t(pg[i])];
                if (S.fixed[i] == 3) S.fixed[i] = 2; // no moves of whole columns here (their far end may lie outside the copy)
                auto s = slide.find(pg[i]);
                if (s != slide.end()) S.slide[int(i)] = s->second;
            }
            for (auto& k : rg)
                if (k.second > O.freeRings)
                    for (int f : cf[size_t(lab[size_t(k.first)])])
                        for (int v : faces[size_t(f)]) S.fixed[size_t(pid.at(v))] = 1;
            for (size_t i = 0; i < pg.size(); ++i)
            {
                auto it = consAt.find(pg[i]);
                if (it == consAt.end()) continue;
                for (int k : it->second)
                {
                    auto lo = pid.find(cons[size_t(k)].lo);
                    if (lo == pid.end()) { S.fixed[i] = 1; continue; } // its order cannot be watched here
                    plr::OrderCon c = cons[size_t(k)];
                    c.lo = lo->second, c.hi = int(i);
                    S.cons.push_back(c);
                }
            }
            std::vector<int> bad;
            for (int f : cl.second) bad.push_back(fid.at(f));
            std::sort(bad.begin(), bad.end());
            // ---- merges
            auto score = [](const plr::Report& r, const SubMesh& m) { return 1000LL * (r.invAfter + fewFaceCells(m)) + r.facesAfter; };
            long long best = 0;
            {
                SubMesh T = S; // what fails now (the search from here, so that the comparison is a fair one)
                const plr::Report r = plr::repair(T.pts, T.faces, T.owner, T.neigh, T.nCells, T.fixed, T.cons, bad, P, &T.slide);
                best = score(r, T);
            }
            std::vector<std::pair<int, int>> done;
            bool ok = best == 0;
            for (int round = 0; round < O.maxRounds && !ok && !bad.empty(); ++round)
            {
                const auto scf = cellFaces(S);
                std::map<int, int> n;
                for (int f : bad)
                {
                    ++n[S.owner[size_t(f)]];
                    if (size_t(f) < S.neigh.size()) ++n[S.neigh[size_t(f)]];
                }
                std::vector<std::pair<int, int>> cand; // most failing faces first, then the smaller cell (fewer faces)
                for (auto& k : n)
                    if (!S.keep[size_t(k.first)]) cand.push_back({-k.second * 1000 + int(scf[size_t(k.first)].size()), k.first});
                std::sort(cand.begin(), cand.end());
                if (int(cand.size()) > O.maxCells) cand.resize(size_t(O.maxCells));
                SubMesh bestS;
                std::vector<int> bestBad;
                std::pair<int, int> bestPair{-1, -1};
                long long bestScore = best;
                const int few0 = fewFaceCells(S);
                bool step = false; // a trial without a failing face: taken at once (a cell with too few faces may be left)
                for (size_t i = 0; i < cand.size() && !step; ++i)
                {
                    const int a = cand[i].second;
                    std::vector<int> nb;
                    for (int f : scf[size_t(a)])
                        if (size_t(f) < S.neigh.size()) nb.push_back(S.owner[size_t(f)] == a ? S.neigh[size_t(f)] : S.owner[size_t(f)]);
                    std::sort(nb.begin(), nb.end());
                    nb.erase(std::unique(nb.begin(), nb.end()), nb.end());
                    for (int b : nb)
                    {
                        if (S.keep[size_t(b)] || !canMerge(S, scf, a, b)) continue;
                        SubMesh T = S;
                        std::vector<int> fm;
                        mergeCells(T, a, b, fm);
                        std::vector<int> tb;
                        for (int f : bad)
                            if (fm[size_t(f)] >= 0) tb.push_back(fm[size_t(f)]);
                        for (int c : {a, b})
                            for (int f : scf[size_t(c)])
                                if (fm[size_t(f)] >= 0) tb.push_back(fm[size_t(f)]);
                        std::sort(tb.begin(), tb.end());
                        tb.erase(std::unique(tb.begin(), tb.end()), tb.end());
                        const plr::Report r = plr::repair(T.pts, T.faces, T.owner, T.neigh, T.nCells, T.fixed, T.cons, tb, P, &T.slide);
                        ++R.trials;
                        const long long sc = score(r, T);
                        step = sc < bestScore && r.invAfter + r.facesAfter == 0 && fewFaceCells(T) < few0 + (few0 == 0);
                        if (sc < bestScore)
                            bestScore = sc, bestPair = {S.cellId[size_t(a)], S.cellId[size_t(b)]}, bestBad = r.left, bestS = std::move(T);
                        if (step) break;
                    }
                }
                if (bestPair.first < 0) break;
                done.push_back(bestPair);
                S = std::move(bestS), bad = std::move(bestBad), best = bestScore;
                ok = best == 0;
                fewFaceCells(S, &bad); // not failing for the point search, still to be mended
            }
            if (done.empty()) continue;
            R.mended += ok;
            for (auto& d : done) R.merges.push_back(d);
            for (auto& k : rg) gone[size_t(k.first)] = 1;
            for (size_t i = 0; i < pg.size(); ++i)
            {
                const auto& p = pts[size_t(pg[i])];
                const plr::V& x = S.pts[i];
                if (x.x != p.x || x.y != p.y || x.z != p.z) R.moved.push_back({pg[i], x});
            }
        }
    }
    return R;
}

// new cell ids after the merges: newId[old]; a removed cell gets the id of the cell it went into, the others keep
// their order.  Returns the new number of cells.
inline int cellIds(int nCells, const std::vector<std::pair<int, int>>& merges, std::vector<int>& newId)
{
    std::vector<int> into(size_t(nCells), -1);
    for (auto& m : merges) into[size_t(m.first)] = m.second;
    newId.assign(size_t(nCells), -1);
    int n = 0;
    for (int c = 0; c < nCells; ++c)
        if (into[size_t(c)] < 0) newId[size_t(c)] = n++;
    for (int c = 0; c < nCells; ++c)
    {
        int d = c;
        while (into[size_t(d)] >= 0) d = into[size_t(d)];
        newId[size_t(c)] = newId[size_t(d)];
    }
    return n;
}
} // namespace pcm

#endif

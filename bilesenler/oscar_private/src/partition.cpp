// OSCAR Private — İP-8p: ağ bölümleyici. Ayrıntı: partition.hpp
#include "partition.hpp"

#include <algorithm>
#include <cmath>
#include <limits>
#include <numeric>

namespace oscar {

namespace {

inline size_t z(label i) { return static_cast<size_t>(i); }

std::vector<double> weightsOf(const Mesh& m, const PartOptions& o) {
    if (o.cellWeights.empty()) return std::vector<double>(z(m.nCells), 1.0);
    if (label(o.cellWeights.size()) != m.nCells) throw Error("bölümleyici: hücre ağırlığı sayısı hücre sayısından farklı");
    for (double v : o.cellWeights)
        if (!(v > 0) || !std::isfinite(v)) throw Error("bölümleyici: hücre ağırlıkları pozitif ve sonlu olmalı");
    return o.cellWeights;
}

// -------------------------------------------------------------------------------------------- RCB
void rcbRec(const std::vector<Vec3>& c, const std::vector<double>& w, std::vector<label>& idx, size_t b, size_t e,
            int nP, int first, std::vector<int>& part) {
    if (nP == 1) {
        for (size_t i = b; i < e; ++i) part[z(idx[i])] = first;
        return;
    }
    Vec3 lo(GREAT, GREAT, GREAT), hi(-GREAT, -GREAT, -GREAT);
    double W = 0;
    for (size_t i = b; i < e; ++i) {
        const Vec3& p = c[z(idx[i])];
        for (int d = 0; d < 3; ++d) {
            lo[d] = std::min(lo[d], p[d]);
            hi[d] = std::max(hi[d], p[d]);
        }
        W += w[z(idx[i])];
    }
    int axis = 0;
    for (int d = 1; d < 3; ++d)
        if (hi[d] - lo[d] > hi[axis] - lo[axis]) axis = d;
    std::sort(idx.begin() + std::ptrdiff_t(b), idx.begin() + std::ptrdiff_t(e), [&](label a, label bb) {
        scalar ca = c[z(a)][axis], cb = c[z(bb)][axis];
        return ca < cb || (ca == cb && a < bb);
    });
    const int k1 = nP / 2, k2 = nP - k1;
    const double target = W * double(k1) / double(nP);
    // ayrım noktası s: [b,s) -> ilk k1 parça; her yanda en az k parça kadar hücre
    size_t sMin = b + size_t(k1), sMax = e - size_t(k2);
    double acc = 0;
    size_t s = sMin;
    double bestErr = std::numeric_limits<double>::max();
    for (size_t i = b; i <= sMax; ++i) {
        if (i >= sMin) {
            double err = std::fabs(acc - target);
            if (err < bestErr) { bestErr = err; s = i; }
            else if (acc > target) break;
        }
        if (i < e) acc += w[z(idx[i])];
    }
    rcbRec(c, w, idx, b, s, k1, first, part);
    rcbRec(c, w, idx, s, e, k2, first + k1, part);
}

// --------------------------------------------------------------------- ortak iyileştirme çekirdeği
// cells: işlenecek hücreler; mark[c]==mv olan hücreler "etkin" küme (komşuluk yalnız bunlar arasında sayılır).
// target[p]: parça hedef ağırlığı (yalnız kümede bulunan parça kimlikleri için anlamlı).
struct Refiner {
    const CellGraph& g;
    const std::vector<double>& w;
    std::vector<int>& part;
    int nParts;
    std::vector<double> conn;
    std::vector<int> touched;

    Refiner(const CellGraph& g_, const std::vector<double>& w_, std::vector<int>& p_, int n)
        : g(g_), w(w_), part(p_), nParts(n), conn(z(n), 0.0) {}

    // c için komşu parça bağlantılarını conn/touched'a yükler; dönüş: c sınır hücresi mi
    bool load(label c, const std::vector<int>& mark, int mv) {
        touched.clear();
        bool boundary = false;
        const int p = part[z(c)];
        for (label k = g.xadj[z(c)]; k < g.xadj[z(c) + 1]; ++k) {
            label nb = g.adj[z(k)];
            if (mark[z(nb)] != mv) continue;
            int q = part[z(nb)];
            if (conn[z(q)] == 0) touched.push_back(q);
            conn[z(q)] += 1;
            if (q != p) boundary = true;
        }
        return boundary;
    }
    void unload() {
        for (int q : touched) conn[z(q)] = 0;
        touched.clear();
    }

    label run(const std::vector<label>& cells, const std::vector<int>& mark, int mv, const std::vector<double>& target,
              double tol, int passes) {
        std::vector<double> Wp(z(nParts), 0.0), maxW(z(nParts), 0.0);
        std::vector<label> cnt(z(nParts), 0);
        for (label c : cells) {
            Wp[z(part[z(c)])] += w[z(c)];
            ++cnt[z(part[z(c)])];
        }
        for (int p = 0; p < nParts; ++p) maxW[z(p)] = target[z(p)] * (1.0 + tol);
        label total = 0;
        auto doMove = [&](label c, int p, int q) {
            part[z(c)] = q;
            Wp[z(p)] -= w[z(c)];
            Wp[z(q)] += w[z(c)];
            --cnt[z(p)];
            ++cnt[z(q)];
            ++total;
        };
        for (int pass = 0; pass < passes; ++pass) {
            label moved = 0;
            // 1) kazanç (kesilen yüz azalması) güdümlü taşımalar
            for (label c : cells) {
                const int p = part[z(c)];
                if (!load(c, mark, mv)) { unload(); continue; }
                const double internal = conn[z(p)];
                int best = -1;
                double bestGain = -std::numeric_limits<double>::max();
                for (int q : touched) {
                    if (q == p) continue;
                    if (Wp[z(q)] + w[z(c)] > maxW[z(q)]) continue;
                    double gain = conn[z(q)] - internal;
                    if (gain > bestGain || (gain == bestGain && Wp[z(q)] < Wp[z(best)])) { bestGain = gain; best = q; }
                }
                unload();
                if (best < 0 || cnt[z(p)] <= 1) continue;
                bool ok = bestGain > 0 || (bestGain == 0 && Wp[z(p)] - Wp[z(best)] > w[z(c)]);
                if (ok) { doMove(c, p, best); ++moved; }
            }
            // 2) denge: aşırı yüklü parçalardan en iyi kazançlı sınır hücrelerini hafif komşulara aktar
            bool anyOver = false;
            for (int p = 0; p < nParts; ++p)
                if (cnt[z(p)] > 0 && Wp[z(p)] > maxW[z(p)]) anyOver = true;
            if (anyOver) {
                struct Cand { double gain; label c; };
                std::vector<Cand> cand;
                for (label c : cells) {
                    const int p = part[z(c)];
                    if (Wp[z(p)] <= maxW[z(p)]) continue;
                    if (!load(c, mark, mv)) { unload(); continue; }
                    double best = -std::numeric_limits<double>::max();
                    for (int q : touched)
                        if (q != p) best = std::max(best, conn[z(q)] - conn[z(p)]);
                    unload();
                    cand.push_back({best, c});
                }
                std::stable_sort(cand.begin(), cand.end(), [](const Cand& a, const Cand& b) { return a.gain > b.gain; });
                for (const Cand& cd : cand) {
                    const label c = cd.c;
                    const int p = part[z(c)];
                    if (Wp[z(p)] <= maxW[z(p)] || cnt[z(p)] <= 1) continue;
                    if (!load(c, mark, mv)) { unload(); continue; }
                    int best = -1;
                    double bestGain = -std::numeric_limits<double>::max();
                    for (int q : touched) {
                        if (q == p || Wp[z(q)] + w[z(c)] > maxW[z(q)]) continue;
                        double gain = conn[z(q)] - conn[z(p)];
                        if (gain > bestGain || (gain == bestGain && Wp[z(q)] < Wp[z(best)])) { bestGain = gain; best = q; }
                    }
                    unload();
                    if (best >= 0) { doMove(c, p, best); ++moved; }
                }
            }
            if (moved == 0) break;
        }
        return total;
    }
};

// ------------------------------------------------------------------------ grafik büyütme (özyinelemeli)
struct Grower {
    const CellGraph& g;
    const std::vector<double>& w;
    std::vector<int>& part;
    int nPartsTotal;
    std::vector<int> mark;   // küme damgası
    int stamp = 0;
    std::vector<int> seen;   // BFS damgası
    int seenStamp = 0;
    std::vector<label> queue;

    Grower(const CellGraph& g_, const std::vector<double>& w_, std::vector<int>& p_, int n)
        : g(g_), w(w_), part(p_), nPartsTotal(n), mark(z(g_.nCells()), 0), seen(z(g_.nCells()), 0) {}

    // kümede BFS; dönüş: son ziyaret edilen hücre
    label bfsLast(label s) {
        ++seenStamp;
        queue.clear();
        queue.push_back(s);
        seen[z(s)] = seenStamp;
        for (size_t h = 0; h < queue.size(); ++h) {
            label c = queue[h];
            for (label k = g.xadj[z(c)]; k < g.xadj[z(c) + 1]; ++k) {
                label nb = g.adj[z(k)];
                if (mark[z(nb)] != stamp || seen[z(nb)] == seenStamp) continue;
                seen[z(nb)] = seenStamp;
                queue.push_back(nb);
            }
        }
        return queue.back();
    }

    void rec(std::vector<label> cells, int nP, int first) {
        if (nP == 1) {
            for (label c : cells) part[z(c)] = first;
            return;
        }
        const int k1 = nP / 2, k2 = nP - k1;
        const int idA = first, idB = first + k1;
        ++stamp;
        double W = 0;
        for (label c : cells) { mark[z(c)] = stamp; W += w[z(c)]; part[z(c)] = idB; }
        const double target = W * double(k1) / double(nP);
        // sözde çevresel tohum: iki BFS
        label seed = bfsLast(bfsLast(cells.front()));
        // BFS büyütme (bileşen biterse sıradaki ziyaret edilmemiş hücreden devam)
        ++seenStamp;
        double acc = 0;
        label nA = 0;
        size_t nextSeed = 0;
        queue.clear();
        size_t head = 0;
        queue.push_back(seed);
        seen[z(seed)] = seenStamp;
        const label maxA = label(cells.size()) - label(k2);
        while (acc < target && nA < maxA) {
            if (head == queue.size()) {
                while (nextSeed < cells.size() && seen[z(cells[nextSeed])] == seenStamp) ++nextSeed;
                if (nextSeed == cells.size()) break;
                label s = cells[nextSeed];
                seen[z(s)] = seenStamp;
                queue.push_back(s);
            }
            label c = queue[head++];
            if (acc + 0.5 * w[z(c)] > target && nA >= k1) break;
            part[z(c)] = idA;
            acc += w[z(c)];
            ++nA;
            for (label k = g.xadj[z(c)]; k < g.xadj[z(c) + 1]; ++k) {
                label nb = g.adj[z(k)];
                if (mark[z(nb)] != stamp || seen[z(nb)] == seenStamp) continue;
                seen[z(nb)] = seenStamp;
                queue.push_back(nb);
            }
        }
        // 2-yollu iyileştirme (küme içi)
        std::vector<double> tgt(z(nPartsTotal), 0.0);
        tgt[z(idA)] = target;
        tgt[z(idB)] = W - target;
        Refiner r(g, w, part, nPartsTotal);
        r.run(cells, mark, stamp, tgt, 0.005, 8);
        std::vector<label> A, B;
        for (label c : cells) (part[z(c)] == idA ? A : B).push_back(c);
        cells.clear();
        cells.shrink_to_fit();
        rec(std::move(A), k1, idA);
        rec(std::move(B), k2, idB);
    }
};

}  // namespace

// ------------------------------------------------------------------------------------------ genel API
PartMethod partMethodFromString(const std::string& s) {
    if (s == "rcb" || s == "RCB") return PartMethod::RCB;
    if (s == "graph" || s == "graphgrow" || s == "grow") return PartMethod::GraphGrow;
    throw Error("bölümleyici: bilinmeyen yöntem '" + s + "' (rcb | graph)");
}

const char* partMethodName(PartMethod m) { return m == PartMethod::RCB ? "rcb" : "graph"; }

CellGraph buildCellGraph(const Mesh& m) {
    CellGraph g;
    const label nI = m.nInternalFaces();
    g.xadj.assign(z(m.nCells) + 1, 0);
    for (label f = 0; f < nI; ++f) {
        ++g.xadj[z(m.owner[z(f)]) + 1];
        ++g.xadj[z(m.neighbour[z(f)]) + 1];
    }
    for (label c = 0; c < m.nCells; ++c) g.xadj[z(c) + 1] += g.xadj[z(c)];
    g.adj.assign(z(g.xadj.back()), 0);
    std::vector<label> pos(g.xadj.begin(), g.xadj.end() - 1);
    for (label f = 0; f < nI; ++f) {
        label o = m.owner[z(f)], n = m.neighbour[z(f)];
        g.adj[z(pos[z(o)]++)] = n;
        g.adj[z(pos[z(n)]++)] = o;
    }
    return g;
}

std::vector<Vec3> approxCellCentres(const Mesh& m) {
    if (label(m.C.size()) == m.nCells) return m.C;
    std::vector<Vec3> c(z(m.nCells));
    std::vector<label> n(z(m.nCells), 0);
    const label nI = m.nInternalFaces();
    for (label f = 0; f < m.nFaces(); ++f) {
        Vec3 pa;
        const label* fp = m.facePoints(f);
        const label ns = m.faceSize(f);
        for (label k = 0; k < ns; ++k) pa += m.points[z(fp[k])];
        pa /= scalar(ns);
        c[z(m.owner[z(f)])] += pa;
        ++n[z(m.owner[z(f)])];
        if (f < nI) {
            c[z(m.neighbour[z(f)])] += pa;
            ++n[z(m.neighbour[z(f)])];
        }
    }
    for (label i = 0; i < m.nCells; ++i) c[z(i)] /= scalar(std::max<label>(1, n[z(i)]));
    return c;
}

std::vector<int> partitionRCB(const std::vector<Vec3>& centres, const std::vector<double>& w, int nParts) {
    std::vector<label> idx(centres.size());
    std::iota(idx.begin(), idx.end(), label(0));
    std::vector<int> part(centres.size(), 0);
    rcbRec(centres, w, idx, 0, idx.size(), nParts, 0, part);
    return part;
}

std::vector<int> partitionGraphGrow(const CellGraph& g, const std::vector<double>& w, int nParts) {
    std::vector<int> part(z(g.nCells()), 0);
    Grower gr(g, w, part, nParts);
    std::vector<label> cells(z(g.nCells()));
    std::iota(cells.begin(), cells.end(), label(0));
    gr.rec(std::move(cells), nParts, 0);
    return part;
}

label refinePartition(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts,
                      double tol, int passes) {
    const label n = g.nCells();
    std::vector<label> cells(z(n));
    std::iota(cells.begin(), cells.end(), label(0));
    std::vector<int> mark(z(n), 1);
    double W = 0;
    for (double v : w) W += v;
    std::vector<double> tgt(z(nParts), W / double(nParts));
    Refiner r(g, w, part, nParts);
    return r.run(cells, mark, 1, tgt, tol, passes);
}

namespace {
// bileşen etiketleme (aynı parçadaki komşular üzerinden); dönüş: bileşen sayısı, comp[c]
label labelComponents(const CellGraph& g, const std::vector<int>& part, std::vector<label>& comp) {
    const label n = g.nCells();
    comp.assign(z(n), -1);
    std::vector<label> q;
    label nc = 0;
    for (label s = 0; s < n; ++s) {
        if (comp[z(s)] >= 0) continue;
        q.clear();
        q.push_back(s);
        comp[z(s)] = nc;
        for (size_t h = 0; h < q.size(); ++h) {
            label c = q[h];
            for (label k = g.xadj[z(c)]; k < g.xadj[z(c) + 1]; ++k) {
                label nb = g.adj[z(k)];
                if (comp[z(nb)] >= 0 || part[z(nb)] != part[z(c)]) continue;
                comp[z(nb)] = nc;
                q.push_back(nb);
            }
        }
        ++nc;
    }
    return nc;
}
}  // namespace

label repairConnectivity(const CellGraph& g, const std::vector<double>& w, std::vector<int>& part, int nParts) {
    label moved = 0;
    std::vector<label> comp;
    for (int it = 0; it < 50; ++it) {
        const label nc = labelComponents(g, part, comp);
        std::vector<double> cw(z(nc), 0.0);
        std::vector<int> cp(z(nc), -1);
        for (label c = 0; c < g.nCells(); ++c) {
            cw[z(comp[z(c)])] += w[z(c)];
            cp[z(comp[z(c)])] = part[z(c)];
        }
        std::vector<label> largest(z(nParts), -1);
        for (label k = 0; k < nc; ++k) {
            label& L = largest[z(cp[z(k)])];
            if (L < 0 || cw[z(k)] > cw[z(L)]) L = k;   // eşitlikte küçük kimlik kalır
        }
        // küçük bileşenler: komşu parçalarla paylaşılan yüz sayıları
        std::vector<std::vector<std::pair<int, label>>> nbrCount(z(nc));
        for (label c = 0; c < g.nCells(); ++c) {
            label k = comp[z(c)];
            if (largest[z(cp[z(k)])] == k) continue;
            for (label e = g.xadj[z(c)]; e < g.xadj[z(c) + 1]; ++e) {
                int q = part[z(g.adj[z(e)])];
                if (q == part[z(c)]) continue;
                auto& v = nbrCount[z(k)];
                auto itq = std::find_if(v.begin(), v.end(), [&](const std::pair<int, label>& a) { return a.first == q; });
                if (itq == v.end()) v.push_back({q, 1});
                else ++itq->second;
            }
        }
        std::vector<int> newPart(z(nc), -1);
        label changed = 0;
        for (label k = 0; k < nc; ++k) {
            if (largest[z(cp[z(k)])] == k || nbrCount[z(k)].empty()) continue;
            int bestQ = -1;
            label bestN = -1;
            for (auto& pr : nbrCount[z(k)])
                if (pr.second > bestN || (pr.second == bestN && pr.first < bestQ)) { bestN = pr.second; bestQ = pr.first; }
            newPart[z(k)] = bestQ;
            ++changed;
        }
        if (changed == 0) break;
        for (label c = 0; c < g.nCells(); ++c)
            if (newPart[z(comp[z(c)])] >= 0) part[z(c)] = newPart[z(comp[z(c)])];
        moved += changed;
    }
    return moved;
}

std::vector<int> componentsPerPart(const CellGraph& g, const std::vector<int>& part, int nParts) {
    std::vector<label> comp;
    const label nc = labelComponents(g, part, comp);
    std::vector<int> cp(z(nc), -1);
    for (label c = 0; c < g.nCells(); ++c) cp[z(comp[z(c)])] = part[z(c)];
    std::vector<int> r(z(nParts), 0);
    for (label k = 0; k < nc; ++k) ++r[z(cp[z(k)])];
    return r;
}

PartStats partitionStats(const CellGraph& g, const std::vector<double>& w, const std::vector<int>& part, int nParts) {
    PartStats s;
    s.nParts = nParts;
    s.weight.assign(z(nParts), 0.0);
    s.nCells.assign(z(nParts), 0);
    double W = 0;
    for (label c = 0; c < g.nCells(); ++c) {
        s.weight[z(part[z(c)])] += w[z(c)];
        ++s.nCells[z(part[z(c)])];
        W += w[z(c)];
    }
    double mx = *std::max_element(s.weight.begin(), s.weight.end());
    s.imbalance = mx / (W / double(nParts)) - 1.0;
    std::vector<std::vector<char>> nb(z(nParts), std::vector<char>(z(nParts), 0));
    label nEdges = 0;
    for (label c = 0; c < g.nCells(); ++c)
        for (label k = g.xadj[z(c)]; k < g.xadj[z(c) + 1]; ++k) {
            label d = g.adj[z(k)];
            if (d <= c) continue;
            ++nEdges;
            int p = part[z(c)], q = part[z(d)];
            if (p != q) { ++s.nCutFaces; nb[z(p)][z(q)] = nb[z(q)][z(p)] = 1; }
        }
    s.nInternalFaces = nEdges;
    s.cutRatio = nEdges > 0 ? double(s.nCutFaces) / double(nEdges) : 0.0;
    s.nNeighbours.assign(z(nParts), 0);
    for (int p = 0; p < nParts; ++p)
        for (int q = 0; q < nParts; ++q) s.nNeighbours[z(p)] += nb[z(p)][z(q)];
    s.nComponents = componentsPerPart(g, part, nParts);
    s.allConnected = true;
    for (int k : s.nComponents)
        if (k != 1) s.allConnected = false;
    std::vector<int> zero(z(g.nCells()), 0);
    std::vector<label> comp;
    s.graphComponents = int(labelComponents(g, zero, comp));
    return s;
}

std::vector<int> partition(const Mesh& m, int nParts, PartMethod method, const PartOptions& opt) {
    if (nParts < 1) throw Error("bölümleyici: parça sayısı >= 1 olmalı");
    if (label(nParts) > m.nCells) throw Error("bölümleyici: parça sayısı hücre sayısından büyük");
    const std::vector<double> w = weightsOf(m, opt);
    if (nParts == 1) return std::vector<int>(z(m.nCells), 0);
    const CellGraph g = buildCellGraph(m);
    std::vector<int> part = method == PartMethod::RCB ? partitionRCB(approxCellCentres(m), w, nParts)
                                                      : partitionGraphGrow(g, w, nParts);
    if (!opt.refine && !opt.repairConnectivity) return part;
    // iyileştirme payı: onarım dengeyi bozabileceği için iç tolerans sıkı tutulur
    const double innerTol = 0.5 * opt.imbalanceTol;
    for (int round = 0; round < opt.maxRounds; ++round) {
        if (opt.repairConnectivity) repairConnectivity(g, w, part, nParts);
        if (opt.refine) refinePartition(g, w, part, nParts, innerTol, opt.refinePasses);
        if (opt.repairConnectivity) repairConnectivity(g, w, part, nParts);
        PartStats s = partitionStats(g, w, part, nParts);
        bool conn = !opt.repairConnectivity || s.allConnected || s.graphComponents > 1;
        if (conn && s.imbalance <= opt.imbalanceTol) break;
        if (!opt.refine) break;
    }
    return part;
}

}  // namespace oscar

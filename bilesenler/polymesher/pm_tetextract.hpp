// pm_tetextract.hpp - tet list helpers shared by the candidate check of the seeded core (pm_captranshost.hpp) and the
// TETREFINE extraction (polyMesher.cpp): Gmsh node tag -> index table, multiplicity of the faces of a tet list, and the
// compact (first-seen) node numbering of a Gmsh tet list.  No Gmsh calls here (the Gmsh API is not thread safe: the
// callers fetch the arrays serially, the loops in this header only read them).
//
// Every parallel loop gives exactly the result of its serial counterpart for any thread count (the serial path is kept
// for one thread): counts and minima are integers, nothing here sums floating-point numbers.  Indices of tets, faces and
// array slots are int64_t (a long is 32 bit on Windows).  Thread counts are passed in by the caller (it owns the
// PM_THREADS / threads setting): n <= 1 runs the serial code.
#ifndef PM_TETEXTRACT_HPP
#define PM_TETEXTRACT_HPP

#include <algorithm>
#include <array>
#include <atomic>
#include <climits>
#include <cstddef>
#include <cstdint>
#include <memory>
#include <stdexcept>
#include <unordered_map>
#include <vector>

using Tri = std::array<int, 3>;

// Gmsh node tag -> index.  Gmsh numbers its nodes (almost) densely, so a plain table replaces the hash map of the
// extraction loops (four lookups per tet); tags far beyond the node count fall back to a map.  Same answers.
struct TagIndex
{
    std::vector<int> dense;
    std::unordered_map<std::size_t, int> sparse;
    explicit TagIndex(const std::vector<std::size_t>& tags)
    {
        std::size_t mx = 0;
        for (std::size_t t : tags) mx = std::max(mx, t);
        if (mx < 4 * tags.size() + 1000000)
        {
            dense.assign(mx + 1, -1);
            for (size_t i = 0; i < tags.size(); ++i) dense[tags[i]] = int(i);
        }
        else
        {
            sparse.reserve(tags.size() * 2);
            for (size_t i = 0; i < tags.size(); ++i) sparse[tags[i]] = int(i);
        }
    }
    int find(std::size_t tag) const // -1: unknown tag
    {
        if (!dense.empty() || sparse.empty()) return tag < dense.size() ? dense[tag] : -1;
        const auto it = sparse.find(tag);
        return it == sparse.end() ? -1 : it->second;
    }
    int at(std::size_t tag) const
    {
        const int i = find(tag);
        if (i < 0) throw std::out_of_range("TagIndex::at");
        return i;
    }
};

// the four values ascending (sorting network: no data dependent branches; the same result as std::sort)
static inline void sort4(std::array<int, 4>& q)
{
    auto cx = [&q](int i, int j) {
        const int a = q[i], b = q[j];
        q[i] = std::min(a, b), q[j] = std::max(a, b);
    };
    cx(0, 1), cx(2, 3), cx(0, 2), cx(1, 3), cx(1, 2);
}

// Multiplicity of the faces of a tet list without a hash table (conformity checks of the tet mesh): the sorted node
// triples of all tet faces are sorted, equal triples become neighbours.  Only counts (faces used once / more than
// twice) and membership tests are read from it - integers that do not depend on any order - so the checks give
// exactly what counting in an unordered_map gave, in a fraction of the time and memory.
// Layout (performance): the faces are bucketed by their smallest node (counting sort, O(faces)) and each bucket - the
// (middle, largest) pairs of one node, a few dozen - is sorted on its own.  Walking the buckets in node order gives the
// fully sorted face sequence, and a lookup is a binary search in one short bucket.
// Parallel build (nThreads > 1): the bucket sizes are counted with atomics (the tets of a thread are neighbours in
// space, so the threads rarely meet on a bucket), each face goes to a free slot of its bucket (slot order depends on
// the threads) and every bucket is then sorted - the sorted buckets, and so every count / lookup, are identical to
// the serial build.  The face array is allocated without zero filling (written once by the threads that sort it).
struct TetFaceCount
{
    std::vector<size_t> start;         // bucket of node a: rest[start[a] .. start[a + 1])
    std::unique_ptr<uint64_t[]> rest;  // (middle << 32 | largest), sorted within each bucket
    size_t nRest = 0;
    static uint64_t pair(int b, int c) { return uint64_t(uint32_t(b)) << 32 | uint32_t(c); }
    explicit TetFaceCount(size_t nNodes) : start(nNodes + 1, 0) {}
    const uint64_t* bucketBegin(size_t v) const { return rest.get() + start[v]; }

    // All tets at once.  Node ids must be >= 0; ids >= the node count given are accepted (the table grows, serial path).
    void build(const std::array<int, 4>* tets, size_t nTets, int nThreads)
    {
        const int64_t nT = int64_t(nTets);
        const int64_t nN0 = int64_t(start.size()) - 1;
        bool par = nThreads > 1 && nT > 0;
        std::vector<std::atomic<uint32_t>> cnt;
        if (par)
        {
            cnt = std::vector<std::atomic<uint32_t>>(static_cast<size_t>(nN0));
            std::atomic<int> bad{0}; // 1: id >= node count (serial path grows the table), 2: negative id
#pragma omp parallel for num_threads(nThreads) schedule(static)
            for (int64_t v = 0; v < nN0; ++v) cnt[size_t(v)].store(0, std::memory_order_relaxed);
#pragma omp parallel for num_threads(nThreads) schedule(static)
            for (int64_t i = 0; i < nT; ++i)
            {
                std::array<int, 4> q = tets[i];
                sort4(q);
                if (q[0] < 0 || int64_t(q[3]) >= nN0)
                {
                    bad.store(q[0] < 0 ? 2 : 1, std::memory_order_relaxed);
                    continue;
                }
                cnt[size_t(q[0])].fetch_add(3, std::memory_order_relaxed), cnt[size_t(q[1])].fetch_add(1, std::memory_order_relaxed);
            }
            if (bad.load() == 2) throw std::out_of_range("TetFaceCount: negative node id");
            if (bad.load() == 1) par = false;
            else
            {
                start[0] = 0;
                for (int64_t v = 0; v < nN0; ++v) start[size_t(v) + 1] = start[size_t(v)] + cnt[size_t(v)].load(std::memory_order_relaxed);
            }
        }
        if (!par)
        {
            start.assign(size_t(nN0) + 1, 0);
            for (int64_t i = 0; i < nT; ++i)
            {
                std::array<int, 4> q = tets[i];
                sort4(q);
                if (q[0] < 0) throw std::out_of_range("TetFaceCount: negative node id");
                if (size_t(q[3]) + 2 > start.size()) start.resize(size_t(q[3]) + 2, 0); // ids beyond the node count given (not expected)
                start[size_t(q[0]) + 1] += 3, start[size_t(q[1]) + 1] += 1;
            }
            for (size_t v = 0; v + 1 < start.size(); ++v) start[v + 1] += start[v];
        }
        const int64_t nN = int64_t(start.size()) - 1;
        nRest = start[size_t(nN)];
        rest.reset(new uint64_t[nRest]);
        if (par)
        {
#pragma omp parallel for num_threads(nThreads) schedule(static)
            for (int64_t v = 0; v < nN; ++v) cnt[size_t(v)].store(0, std::memory_order_relaxed);
            // The slots of a batch of tets are claimed first (atomics back to back), the faces are stored afterwards: a locked
            // instruction waits until the stores before it have left the store buffer, and these scattered stores miss the
            // cache - claiming and storing tet by tet made this loop several times slower than the serial one.
            constexpr int64_t kBatch = 32;
            const int64_t nBatch = (nT + kBatch - 1) / kBatch;
#pragma omp parallel for num_threads(nThreads) schedule(static)
            for (int64_t b = 0; b < nBatch; ++b)
            {
                const int64_t i0 = b * kBatch, n = std::min(kBatch, nT - i0);
                std::array<int, 4> q[kBatch];
                size_t slot0[kBatch], slot1[kBatch];
                for (int64_t m = 0; m < n; ++m)
                {
                    q[m] = tets[i0 + m];
                    sort4(q[m]);
                    slot0[m] = start[size_t(q[m][0])] + cnt[size_t(q[m][0])].fetch_add(3, std::memory_order_relaxed);
                    slot1[m] = start[size_t(q[m][1])] + cnt[size_t(q[m][1])].fetch_add(1, std::memory_order_relaxed);
                }
                for (int64_t m = 0; m < n; ++m)
                {
                    uint64_t* r = rest.get();
                    r[slot0[m]] = pair(q[m][1], q[m][2]), r[slot0[m] + 1] = pair(q[m][1], q[m][3]), r[slot0[m] + 2] = pair(q[m][2], q[m][3]);
                    r[slot1[m]] = pair(q[m][2], q[m][3]);
                }
            }
#pragma omp parallel for num_threads(nThreads) schedule(dynamic, 4096)
            for (int64_t v = 0; v < nN; ++v) std::sort(rest.get() + start[size_t(v)], rest.get() + start[size_t(v) + 1]);
        }
        else
        {
            std::vector<size_t> fill(start.begin(), start.end() - 1);
            for (int64_t i = 0; i < nT; ++i)
            {
                std::array<int, 4> q = tets[i];
                sort4(q);
                uint64_t* r = rest.get() + fill[size_t(q[0])];
                fill[size_t(q[0])] += 3;
                r[0] = pair(q[1], q[2]), r[1] = pair(q[1], q[3]), r[2] = pair(q[2], q[3]);
                rest[fill[size_t(q[1])]++] = pair(q[2], q[3]);
            }
            for (int64_t v = 0; v < nN; ++v) std::sort(rest.get() + start[size_t(v)], rest.get() + start[size_t(v) + 1]);
        }
    }
    int count(const Tri& t) const
    {
        if (t[0] < 0 || size_t(t[0]) + 1 >= start.size()) return 0;
        const auto r = std::equal_range(bucketBegin(size_t(t[0])), static_cast<const uint64_t*>(rest.get() + start[size_t(t[0]) + 1]), pair(t[1], t[2]));
        return int(r.second - r.first);
    }
    // fn(tri, multiplicity) for every distinct face, in ascending (sorted triple) order
    template <class F> void forEach(F&& fn) const
    {
        for (size_t a = 0; a + 1 < start.size(); ++a) forBucket(a, fn);
    }
    // the same split over node ranges, fn(tri, multiplicity) from several threads: for order-independent sums only
    template <class F> void forEachParallel(int nThreads, F&& fn) const
    {
        const int64_t nB = int64_t(start.size()) - 1;
#pragma omp parallel for num_threads(nThreads) schedule(dynamic, 4096)
        for (int64_t a = 0; a < nB; ++a) forBucket(size_t(a), fn);
    }

private:
    template <class F> void forBucket(size_t a, F& fn) const
    {
        const uint64_t* r = rest.get();
        for (size_t i = start[a], e = start[a + 1]; i < e;)
        {
            size_t j = i + 1;
            while (j < e && r[j] == r[i]) ++j;
            fn(Tri{int(a), int(r[i] >> 32), int(r[i] & 0xffffffffu)}, int(j - i));
            i = j;
        }
    }
};

// ------------------------------------------------------------------------------------------ compact numbering
// Raw (Gmsh table) index of every tet corner, tets[i][k] = raw.find(en[4 i + k]).  Returns false if a tag is unknown
// (the entries of that corner are then -1).
static inline bool tetRawIndex(const TagIndex& raw, const std::vector<std::size_t>& en, int nThreads, std::vector<std::array<int, 4>>& tets)
{
    const int64_t nT = int64_t(en.size() / 4);
    tets.resize(size_t(nT));
    int unknown = 0;
#pragma omp parallel for num_threads(nThreads) schedule(static) reduction(| : unknown)
    for (int64_t i = 0; i < nT; ++i)
        for (int k = 0; k < 4; ++k)
        {
            const int r = raw.find(en[size_t(4 * i + k)]);
            tets[size_t(i)][size_t(k)] = r;
            unknown |= r < 0;
        }
    return unknown == 0;
}

// The tets of a Gmsh element array in the numbering of first appearance (the nodes are numbered in the order in which
// the tets list them: tet 0 corner 0 is node 0, ...), the way the serial extraction loop numbered them:
//   tets[i][k]   new index of corner k of tet i (orient(tets[i], pts) may reorder it: the serial loop swapped corners 2, 3
//                of a negatively oriented tet right after the tet was numbered; it only reads the points)
//   pts          Pt{x, y, z} per new node, newId[raw] = new index of a raw node (-1: not in any tet)
//   tmNode       optional: tmNode[new] = surfNode(tag of the raw node) (e.g. surface-mesh node of the tag, -1 if none)
// Parallel (nThreads > 1): the first tet of every node is found with an atomic minimum (order independent), the new
// numbers follow from the number of first appearances per chunk of tets (prefix over chunks, then in tet / corner order
// inside a chunk): the same numbering as the serial loop, for any thread count.
// Throws std::out_of_range("TagIndex::at") for a tag that is not a node (as the serial raw.at did).
template <class Pt, class SurfNode, class Orient>
static void tetCompact(const TagIndex& raw, const std::vector<std::size_t>& nodeTags, const std::vector<double>& coord, const std::vector<std::size_t>& en,
                       int nThreads, std::vector<std::array<int, 4>>& tets, std::vector<Pt>& pts, std::vector<int>& newId, std::vector<int>* tmNode,
                       SurfNode&& surfNode, Orient&& orient)
{
    const int64_t nT = int64_t(en.size() / 4), nR = int64_t(nodeTags.size());
    newId.assign(size_t(nR), -1);
    pts.clear();
    if (tmNode) tmNode->clear();
    if (nThreads <= 1 || nT < 2 || nT >= INT_MAX)
    {
        tets.clear();
        tets.reserve(size_t(nT));
        for (int64_t i = 0; i < nT; ++i)
        {
            std::array<int, 4> t;
            for (int k = 0; k < 4; ++k)
            {
                const int r = raw.at(en[size_t(4 * i + k)]);
                if (newId[size_t(r)] < 0)
                {
                    newId[size_t(r)] = int(pts.size());
                    pts.push_back(Pt{coord[3 * size_t(r)], coord[3 * size_t(r) + 1], coord[3 * size_t(r) + 2]});
                    if (tmNode) tmNode->push_back(surfNode(nodeTags[size_t(r)]));
                }
                t[size_t(k)] = newId[size_t(r)];
            }
            orient(t, pts);
            tets.push_back(t);
        }
        return;
    }
    if (!tetRawIndex(raw, en, nThreads, tets)) throw std::out_of_range("TagIndex::at");
    // first tet of every raw node
    std::vector<std::atomic<int>> first(static_cast<size_t>(nR));
#pragma omp parallel for num_threads(nThreads) schedule(static)
    for (int64_t r = 0; r < nR; ++r) first[size_t(r)].store(INT_MAX, std::memory_order_relaxed);
#pragma omp parallel for num_threads(nThreads) schedule(static)
    for (int64_t i = 0; i < nT; ++i)
        for (int k = 0; k < 4; ++k)
        {
            std::atomic<int>& f = first[size_t(tets[size_t(i)][size_t(k)])];
            int cur = f.load(std::memory_order_relaxed);
            while (cur > int(i) && !f.compare_exchange_weak(cur, int(i), std::memory_order_relaxed)) {}
        }
    // new numbers: first appearances per chunk, prefix over the chunks, numbering inside each chunk in tet / corner order
    const int64_t chunk = 32768, nC = (nT + chunk - 1) / chunk;
    std::vector<int64_t> base(size_t(nC) + 1, 0);
#pragma omp parallel for num_threads(nThreads) schedule(static)
    for (int64_t c = 0; c < nC; ++c)
    {
        int64_t n = 0;
        for (int64_t i = c * chunk, e = std::min(nT, i + chunk); i < e; ++i)
            for (int k = 0; k < 4; ++k) n += first[size_t(tets[size_t(i)][size_t(k)])].load(std::memory_order_relaxed) == int(i);
        base[size_t(c) + 1] = n;
    }
    for (int64_t c = 0; c < nC; ++c) base[size_t(c) + 1] += base[size_t(c)];
    const int64_t nNew = base[size_t(nC)];
#pragma omp parallel for num_threads(nThreads) schedule(static)
    for (int64_t c = 0; c < nC; ++c)
    {
        int64_t id = base[size_t(c)];
        for (int64_t i = c * chunk, e = std::min(nT, i + chunk); i < e; ++i)
            for (int k = 0; k < 4; ++k)
            {
                const int r = tets[size_t(i)][size_t(k)];
                if (first[size_t(r)].load(std::memory_order_relaxed) == int(i)) newId[size_t(r)] = int(id++);
            }
    }
    std::vector<std::atomic<int>>().swap(first);
    pts.resize(size_t(nNew));
    if (tmNode) tmNode->resize(size_t(nNew));
#pragma omp parallel for num_threads(nThreads) schedule(static)
    for (int64_t r = 0; r < nR; ++r)
    {
        const int n = newId[size_t(r)];
        if (n < 0) continue;
        pts[size_t(n)] = Pt{coord[3 * size_t(r)], coord[3 * size_t(r) + 1], coord[3 * size_t(r) + 2]};
        if (tmNode) (*tmNode)[size_t(n)] = surfNode(nodeTags[size_t(r)]);
    }
#pragma omp parallel for num_threads(nThreads) schedule(static)
    for (int64_t i = 0; i < nT; ++i)
    {
        std::array<int, 4>& t = tets[size_t(i)];
        for (int k = 0; k < 4; ++k) t[size_t(k)] = newId[size_t(t[size_t(k)])];
        orient(t, pts);
    }
}

#endif

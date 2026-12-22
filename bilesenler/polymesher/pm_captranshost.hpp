// pm_captranshost.hpp - glue of pm_captrans.hpp to polyMesher.cpp (included after the mesh / BL types).
//   capSeedPlan / capSeedEmbed / capSeedRemove : offset layer of seeded tet nodes behind the BL cap (before generate(3))
//   capTopoBuild / capTopoRenumber / capReport : per-cap measurement of the FINAL mesh ([CAPTRANS] lines, CSV record)
// Documentation: docs/kap_gecisi.md.

static pct::V3 toC(const Vec3& v) { return {v.x, v.y, v.z}; }
static Vec3 fromC(const pct::V3& v) { return {v.x, v.y, v.z}; }

// ------------------------------------------------------------------------------------------------ Gmsh tet list
// The nodes and tets of the Gmsh mesh as flat arrays.  One fetch serves the candidate check of the seeded core and, if
// that candidate is kept, the TETREFINE extraction (the Gmsh mesh does not change in between: a local repair moves
// nodes through setNode and writes the same coordinates here): the two getNodes / getElementsByType calls (serial,
// they copy every element) are made once.  Whoever changes the Gmsh mesh must clear() it.
struct GmshTets
{
    std::vector<std::size_t> nodeTags, en; // node tags; tets as 4 node tags each
    std::vector<double> coord;             // 3 per node
    std::unique_ptr<TagIndex> raw;         // tag -> index into nodeTags
    bool valid = false;
    void fetch()
    {
        clear();
        std::vector<std::size_t> et;
        std::vector<double> par;
        {
            ScopedTimer t_("tet list: gmsh getNodes");
            pm::kern::store().getNodes(nodeTags, coord, par, -1, -1, false, false);
        }
        raw.reset(new TagIndex(nodeTags));
        {
            ScopedTimer t_("tet list: gmsh getElements (tets)");
            // Gmsh's own task split ("numTasks", C++ only): preallocate, then every task fills its slice of 'en' (the slices
            // are fixed index ranges of the element list, so the content equals the serial call for any thread count).
            // PM_GMSH_SERIAL_FETCH=1: the plain single call.  The element tags (et) are not read by any caller.
            std::vector<std::size_t> etDummy;
            pm::kern::store().preallocateElementsByType(4, false, true, etDummy, en);
            const std::size_t nTetFetch = en.size() / 4;
            const int nTf = std::getenv("PM_GMSH_SERIAL_FETCH") ? 1 : ompThreadsFor(long(std::min<std::size_t>(nTetFetch, std::size_t(1) << 30)), 100000);
            if (nTf <= 1) pm::kern::store().getElementsByType(4, et, en);
            else
            {
                ParScope ps(long(std::min<std::size_t>(nTetFetch, std::size_t(1) << 30)), 100000);
#pragma omp parallel for num_threads(nTf) schedule(static, 1)
                for (int task = 0; task < nTf; ++task) pm::kern::store().getElementsByType(4, etDummy, en, -1, std::size_t(task), std::size_t(nTf));
            }
        }
        valid = true;
    }
    void clear()
    {
        std::vector<std::size_t>().swap(nodeTags), std::vector<std::size_t>().swap(en);
        std::vector<double>().swap(coord);
        raw.reset();
        valid = false;
    }
};

// ------------------------------------------------------------------------------------------------ seeds
struct CapSeedHost
{
    GmshTets tets; // list of the last candidate mesh the check read (valid until the Gmsh mesh changes)
    bool planned = false, embedded = false, rolledBack = false;
    pct::SeedPlan plan;
    int volume = -1;
    int curve = -1;                    // discrete curve that carries the seeds and the cap -> seed segments
    bool pointMode = false;            // PM_CAPSEED_POINTS: bare points instead (comparison only)
    std::vector<int> pointEnts;        // point mode: discrete dim-0 entities, one per seed
    std::vector<std::size_t> nodeTags; // their mesh nodes
    long nFound = 0;                   // seeds that are nodes of the tet mesh
    std::string reason;                // why nothing was seeded / why it was rolled back
    std::string json = "{\"etkin\": false}";
    double renumberOption = 1;
    std::string tetJson = "{}"; // tet level of the interface (capTetLevel)
    int coreMeshings = 0;       // full generate(3) of the core in the TET stage (candidate loop included)
    long repairTets = 0, repairSeeds = 0, repairFixed = 0, repairLeft = 0; // local repair (capSeedRepair local), all rounds
    double repairQBefore = 1e300, repairQAfter = 1e300;                     // smallest poor-tet shape before / after it
    // PM_DIAG_SEED=1 (diagnostics only): geometric features per seed (index of plan.seeds), filled by capSeedPlan
    struct Feat
    {
        double hCap = 0, tN = 0, dCore = -1, height = 0, seedNear = 1e300, nodeNear = 1e300, normAng = 0, compression = 1;
        int limit = -1, nLayers = 0;
    };
    std::vector<Feat> feat;
    std::vector<int> featLimit; // per surface node: SeedHeight::limit
};
static bool capSeedDiag()
{
    static const bool on = std::getenv("PM_DIAG_SEED") != nullptr;
    return on;
}
static void capSeedFeatures(CapSeedHost& H, const BlFirst& B, const CapData& cd, const pct::Options& o)
{
    const bl::Surface& s = B.sm.s;
    const pct::SeedPlan& P = H.plan;
    std::vector<Vec3> sp, np;
    for (auto& sd : P.seeds) sp.push_back(fromC(sd.p));
    for (auto& c : cd.node) np.push_back(c.pos);
    KdTree ts, tn;
    ts.build(sp), tn.build(np);
    std::vector<std::vector<int>> nb(s.x.size());
    for (auto& t : s.tri)
        for (int k = 0; k < 3; ++k) nb[t[k]].push_back(t[(k + 1) % 3]), nb[t[k]].push_back(t[(k + 2) % 3]);
    H.feat.assign(P.seeds.size(), {});
    for (size_t i = 0; i < P.seeds.size(); ++i)
    {
        const pct::Seed& sd = P.seeds[i];
        const CapNode& c = cd.node[sd.node];
        CapSeedHost::Feat& f = H.feat[i];
        f.hCap = c.hCap, f.tN = c.tN, f.dCore = c.dCore, f.height = sd.height, f.compression = c.compression, f.nLayers = c.nLayers;
        f.limit = pct::seedHeight(c.tN, c.hCap, c.dCore, o).limit;
        const Vec3 p = sp[i];
        ts.radius(p, 3 * c.hCap, [&](int j) {
            if (j != int(i)) f.seedNear = std::min(f.seedNear, mag(sp[j] - p) / c.hCap);
        });
        tn.radius(p, 3 * sd.height, [&](int j) {
            if (j != sd.node) f.nodeNear = std::min(f.nodeNear, mag(np[j] - p) / sd.height);
        });
        for (int j : nb[sd.node])
            if (mag(cd.node[j].normal) > 0) f.normAng = std::max(f.normAng, std::acos(std::max(-1.0, std::min(1.0, dot(c.normal, cd.node[j].normal)))) * 180 / M_PI);
    }
}
static void capSeedDone(CapSeedHost& H)
{
    if (H.planned && H.renumberOption != 0) pm::kern::session().setOptionNumber("Mesh.Renumber", H.renumberOption);
}

// Eligible: node of a wall with layers, at least one layer built, a defined cap normal and ONLY layer-wall triangles
// around it (nodes shared with a boundary without layers stay on that boundary and get no seed).
static void capSeedPlan(CapSeedHost& H, const BlFirst& B, const CapData& cd, const pct::Options& o)
{
    ScopedTimer timer_("cap seeds: plan");
    const bl::Surface& s = B.sm.s;
    const int n = int(s.x.size());
    std::vector<char> mixed(n, 0), any(n, 0);
    for (size_t t = 0; t < s.tri.size(); ++t)
        for (int k = 0; k < 3; ++k)
        {
            any[s.tri[t][k]] = 1;
            if (!s.triBL[t]) mixed[s.tri[t][k]] = 1;
        }
    std::vector<pct::SeedNode> nodes(n);
    for (int i = 0; i < n; ++i)
    {
        const CapNode& c = cd.node[i];
        pct::SeedNode& q = nodes[i];
        q.pos = toC(c.pos), q.normal = toC(c.normal), q.tN = c.tN, q.hCap = c.hCap, q.dCore = c.dCore;
        q.eligible = any[i] && !mixed[i] && c.bl && c.nLayers > 0 && c.tN > 0 && mag(c.normal) > 0;
    }
    H.plan = pct::planSeeds(nodes, o, &s.tri);
    H.planned = true;
    if (capSeedDiag()) capSeedFeatures(H, B, cd, o);
    const pct::SeedPlan& P = H.plan;
    std::vector<double> dh, dt;
    for (int i = 0; i < n; ++i)
        if (P.nodeDelta[i] > 0) dh.push_back(P.nodeDelta[i] / cd.node[i].hCap), dt.push_back(P.nodeDelta[i] / cd.node[i].tN);
    std::sort(dh.begin(), dh.end()), std::sort(dt.begin(), dt.end());
    std::printf("[CAPTRANS] tohum plan q*=%g (capSeedRatio; delta = 2 q* t_N) en_boy=[%g, %g] x h_kap katman=%d buyume=%g aralik_hucresi=%g aciklik=%g "
                "tohum_araligi=%g\n", o.ratio, o.minAspect, o.maxAspect, o.layers, o.growth, o.gapCells, o.clearance, o.spacing);
    std::printf("[CAPTRANS] tohum dugum=%d", n);
    for (int r = 0; r < pct::rCount; ++r) std::printf(" %s=%ld", pct::reasonName(r), P.byReason[r]);
    std::printf(" | toplam_tohum=%zu | sinir: hedef=%ld alt_en_boy=%ld ust_en_boy=%ld aralikla_kisalan=%ld aralik_ortasi=%ld\n", P.seeds.size(), P.limit[0],
                P.limit[1], P.limit[2], P.limit[3], P.limit[6]);
    if (o.layers > 1)
    {
        std::printf("[CAPTRANS] tohum ust_katman_yerlesmeyen");
        for (int r = 1; r < pct::rCount; ++r) std::printf(" %s=%ld", pct::reasonName(r), P.outerDropped[r]);
        std::printf("\n");
    }
    if (std::getenv("PM_DIAG"))
    {
        double best = 1e300;
        size_t bi = 0, bj = 0;
        for (size_t i = 0; i < P.seeds.size(); ++i)
            for (size_t j = i + 1; j < P.seeds.size(); ++j)
            {
                const double d = pct::norm(P.seeds[i].p - P.seeds[j].p) / std::min(cd.node[P.seeds[i].node].hCap, cd.node[P.seeds[j].node].hCap);
                if (d < best) best = d, bi = i, bj = j;
            }
        if (std::FILE* f = std::fopen("pm_diag_seeds.txt", "wb"))
        {
            for (auto& sd : P.seeds) std::fprintf(f, "%.9g %.9g %.9g %d %.6g %.6g\n", sd.p.x, sd.p.y, sd.p.z, sd.node, sd.height, cd.node[sd.node].hCap);
            std::fclose(f);
        }
        if (!P.seeds.empty())
            std::printf("    PM_DIAG closest seed pair: %.4f x h_cap (nodes %d %d, h_cap %.4g %.4g, heights %.4g %.4g, at %.4f %.4f %.4f)\n", best, P.seeds[bi].node,
                        P.seeds[bj].node, cd.node[P.seeds[bi].node].hCap, cd.node[P.seeds[bj].node].hCap, P.seeds[bi].height, P.seeds[bj].height, P.seeds[bi].p.x,
                        P.seeds[bi].p.y, P.seeds[bi].p.z);
    }
    if (!dh.empty())
        std::printf("[CAPTRANS] tohum delta/h_kap p10=%.4f p50=%.4f p90=%.4f | delta/t_N p10=%.4f p50=%.4f p90=%.4f (ideal l_poly/t_N = delta/(2 t_N): p50 "
                    "%.4f)\n", pmv::percentileSorted(dh, 10), pmv::percentileSorted(dh, 50), pmv::percentileSorted(dh, 90), pmv::percentileSorted(dt, 10),
                    pmv::percentileSorted(dt, 50), pmv::percentileSorted(dt, 90), 0.5 * pmv::percentileSorted(dt, 50));
}

// The seeds enter the model as ONE discrete curve: its nodes are the seeds, its elements are the line segments from
// every cap node to its seed (and from seed to seed for further layers).  The curve is embedded in the volume, so the
// tet mesher keeps the seeds and the cap-normal edges below them (the prismatic arrangement of pm_captrans.hpp).
// Measured: seeds embedded as bare points (PM_CAPSEED_POINTS=1, kept for comparison) make Gmsh HXT insert its own
// nodes right next to some of them (node pairs 0.01 .. 0.07 apart at h_cap 0.55); with the segments it does not.
static void capSeedEmbed(CapSeedHost& H, const BlFirst& B, const pm::kern::vectorpair& vols)
{
    if (H.plan.seeds.empty())
    {
        H.reason = "tohum-yok";
        return;
    }
    if (vols.size() != 1)
    {
        H.reason = "birden-cok-hacim";
        std::printf("[CAPTRANS] tohum atlandi: %zu hacim (yalniz tek hacimde uygulanir)\n", vols.size());
        return;
    }
    ScopedTimer timer_("cap seeds: embed");
    H.volume = vols[0].second;
    std::size_t tag, etag;
    pm::kern::store().getMaxNodeTag(tag);
    pm::kern::store().getMaxElementTag(etag);
    const size_t n = H.plan.seeds.size();
    std::vector<double> xyz;
    xyz.reserve(3 * n);
    for (size_t i = 0; i < n; ++i)
    {
        H.nodeTags.push_back(tag + 1 + i);
        xyz.push_back(H.plan.seeds[i].p.x), xyz.push_back(H.plan.seeds[i].p.y), xyz.push_back(H.plan.seeds[i].p.z);
    }
    H.pointMode = std::getenv("PM_CAPSEED_POINTS") != nullptr;
    if (!H.pointMode)
    {
        // node below every seed: the cap node (layer 1) or the seed of the previous layer of the same node
        std::unordered_map<int, std::size_t> last;
        std::vector<std::size_t> conn;
        conn.reserve(2 * n);
        for (size_t i = 0; i < n; ++i)
        {
            const pct::Seed& sd = H.plan.seeds[i];
            const auto it = last.find(sd.node);
            conn.push_back(sd.layer == 1 || it == last.end() ? B.sm.tag[sd.node] : it->second);
            conn.push_back(H.nodeTags[i]);
            last[sd.node] = H.nodeTags[i];
        }
        H.curve = pm::kern::store().addDiscreteEntity(1);
        pm::kern::store().addNodes(1, H.curve, H.nodeTags, xyz);
        pm::kern::store().addElementsByType(H.curve, 1, {}, conn);
        pm::kern::mesher().embed(1, {H.curve}, 3, H.volume);
    }
    else
    {
        int ent = 0;
        pm::kern::vectorpair p0;
        pm::kern::geom().getEntities(p0, 0);
        for (auto& [d, t] : p0) ent = std::max(ent, t);
        for (size_t i = 0; i < n; ++i)
        {
            H.pointEnts.push_back(ent + 1 + int(i));
            pm::kern::store().addDiscreteEntity(0, H.pointEnts[i]);
            pm::kern::store().addNodes(0, H.pointEnts[i], {H.nodeTags[i]}, {xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]});
            pm::kern::store().addElementsByType(H.pointEnts[i], 15, {etag + 1 + i}, {H.nodeTags[i]});
        }
        pm::kern::mesher().embed(0, H.pointEnts, 3, H.volume);
    }
    pm::kern::session().getOptionNumber("Mesh.Renumber", H.renumberOption);
    pm::kern::session().setOptionNumber("Mesh.Renumber", 0); // keep the node tags of the surface mesh (restored by capSeedDone)
    H.embedded = true;
}

// rollback: the seeds leave the model completely (the next generate(3) is the unseeded mesh)
static void capSeedRemove(CapSeedHost& H, const pm::kern::vectorpair& vols, const std::string& why)
{
    if (!H.embedded) return;
    pm::kern::store().clearMesh(vols);
    pm::kern::mesher().removeEmbedded(vols, H.pointMode ? 0 : 1);
    pm::kern::vectorpair pts;
    for (int e : H.pointEnts) pts.push_back({0, e});
    if (H.curve >= 0) pts.push_back({1, H.curve});
    pm::kern::geom().removeEntities(pts);
    H.curve = -1;
    H.pointEnts.clear(), H.nodeTags.clear();
    H.embedded = false;
    if (why.empty()) return; // partial rollback: the caller embeds the remaining seeds again
    H.rolledBack = true, H.reason = why;
    std::printf("[CAPTRANS] tohum GERI ALINDI neden=%s (cekirdek tohumsuz yeniden orulur)\n", why.c_str());
}

// Candidate check of the seeded tet mesh (before anything is built on it): tets exist, every tet has a positive
// volume, the boundary faces of the tets are exactly the triangles of the core boundary, the tets fill the enclosed
// core volume.  Returns "" if the candidate is accepted, otherwise the reason (the caller rolls the seeds back).
// Local repair of the seeds in poor tets (pct::relaxNode): the seed nodes are moved in place (coord, Gmsh setNode);
// the seeds still in a tet below minTet afterwards are marked in dropNode (the caller removes them and meshes again).
static void capSeedRepairLocal(CapSeedHost& H, const std::vector<std::size_t>& nodeTags, std::vector<double>& coord, const TagIndex& raw,
                               const std::vector<std::size_t>& en, const std::vector<size_t>& poorTets, const std::unordered_map<std::size_t, int>& seedOfTag,
                               double minTet, std::vector<char>& dropNode, long& nPoor)
{
    ScopedTimer timer_("cap seeds: local repair");
    auto P = [&](int r) { return pct::V3{coord[3 * r], coord[3 * r + 1], coord[3 * r + 2]}; };
    auto shapeOf = [&](size_t t) {
        pct::V3 p[4];
        for (int k = 0; k < 4; ++k) p[k] = P(raw.at(en[4 * t + k]));
        return std::abs(pct::tetShapeSigned(p[0], p[1], p[2], p[3], 1.0));
    };
    // free nodes: the seeds of the poor tets, in raw index order (deterministic)
    std::vector<int> fr;
    std::vector<char> isFree(nodeTags.size(), 0);
    double qMin0 = 1e300;
    for (size_t t : poorTets)
    {
        qMin0 = std::min(qMin0, shapeOf(t));
        for (int k = 0; k < 4; ++k)
            if (seedOfTag.count(en[4 * t + k]))
            {
                const int r = raw.at(en[4 * t + k]);
                if (!isFree[r]) isFree[r] = 1, fr.push_back(r);
            }
    }
    std::sort(fr.begin(), fr.end());
    // balls of the free nodes (one pass over the tets), with the orientation of every tet
    std::unordered_map<int, std::vector<size_t>> ball;
    std::vector<size_t> touched;
    const size_t nt = en.size() / 4;
    for (size_t t = 0; t < nt; ++t)
    {
        bool any = false;
        for (int k = 0; k < 4; ++k)
        {
            const int r = raw.at(en[4 * t + k]);
            if (isFree[r]) ball[r].push_back(t), any = true;
        }
        if (any) touched.push_back(t);
    }
    std::unordered_map<size_t, double> sign;
    for (size_t t : touched)
    {
        pct::V3 p[4];
        for (int k = 0; k < 4; ++k) p[k] = P(raw.at(en[4 * t + k]));
        sign[t] = pct::dot(pct::cross(p[1] - p[0], p[2] - p[0]), p[3] - p[0]) >= 0 ? 1.0 : -1.0;
    }
    for (int r : fr)
    {
        std::vector<pct::BallTet> bt;
        double hs = 0;
        long ne = 0;
        for (size_t t : ball[r])
        {
            pct::BallTet b;
            for (int k = 0; k < 4; ++k)
            {
                const int q = raw.at(en[4 * t + k]);
                b.p[k] = P(q);
                if (q == r) b.k = k;
                else hs += pct::norm(P(q) - P(r)), ++ne;
            }
            b.sign = sign[t];
            bt.push_back(b);
        }
        if (!ne) continue;
        double q0, q1;
        const pct::V3 x = pct::relaxNode(bt, P(r), hs / ne, q0, q1);
        if (q1 > q0 && q1 > 0)
        {
            coord[3 * r] = x.x, coord[3 * r + 1] = x.y, coord[3 * r + 2] = x.z;
            pm::kern::store().setNode(nodeTags[r], {x.x, x.y, x.z}, {}); // the plan keeps the planned position (a re-mesh starts from it)
        }
    }
    // re-check every tet that touches a moved node: seeds still in a tet below minTet leave (full re-mesh)
    std::fill(dropNode.begin(), dropNode.end(), 0);
    nPoor = 0;
    double qMin1 = 1e300;
    for (size_t t : touched)
    {
        const double q = shapeOf(t);
        qMin1 = std::min(qMin1, q);
        if (q >= minTet) continue;
        bool any = false;
        for (int k = 0; k < 4; ++k)
        {
            const auto it = seedOfTag.find(en[4 * t + k]);
            if (it != seedOfTag.end()) dropNode[H.plan.seeds[it->second].node] = 1, any = true;
        }
        nPoor += any;
    }
    long left = 0;
    for (int r : fr)
        left += dropNode[H.plan.seeds[seedOfTag.at(nodeTags[r])].node] != 0;
    H.repairTets += long(poorTets.size()), H.repairSeeds += long(fr.size()), H.repairFixed += long(fr.size()) - left, H.repairLeft += left;
    H.repairQBefore = std::min(H.repairQBefore, qMin0), H.repairQAfter = std::min(H.repairQAfter, qMin1);
    std::printf("[CAPTRANS] tohum yerel_onarim kotu_tet=%zu tohum=%zu duzelen=%ld kalan=%ld kalan_kotu_tet=%ld en_kotu_sekil once=%.4f sonra=%.4f (yalniz tohum "
                "dugumu kendi tet yumagi icinde kaydirilir; baglanti ve sinir degismez)\n", poorTets.size(), fr.size(), long(fr.size()) - left, left, nPoor, qMin0,
                qMin1);
}

static std::string capSeedCheck(CapSeedHost& H, const BlFirst& B, double minTet, std::vector<char>& dropNode, long& nPoor, bool localRepair = false)
{
    ScopedTimer timer_("cap seeds: candidate check");
    // the tet list of this candidate; it stays in H.tets for the TETREFINE extraction if the candidate is kept (the caller
    // clears it before the Gmsh mesh changes)
    H.tets.fetch();
    const std::vector<std::size_t>& nodeTags = H.tets.nodeTags;
    const std::vector<std::size_t>& en = H.tets.en;
    std::vector<double>& coord = H.tets.coord;
    const TagIndex& raw = *H.tets.raw;
    if (en.empty()) return "tet-yok";
    std::unordered_map<std::size_t, int> seedOfTag;
    for (size_t i = 0; i < H.nodeTags.size(); ++i) seedOfTag[H.nodeTags[i]] = int(i);
    dropNode.assign(B.sm.s.x.size(), 0), nPoor = 0;
    std::vector<unsigned char> used(nodeTags.size(), 0);
    std::vector<size_t> poorTets; // tets below minTet with a seed node (local repair)
    double vTet = 0;
    long nZero = 0;
    // Tet corners as raw indices (parallel), then per tet volume / longest edge / shape in parallel in blocks of 2^20 tets
    // into per-tet slots.  Integer counts and minima are reduced in any order; the volume sum and the poor-tet list are
    // read serially in tet order (the same sequence as the earlier serial loop: exactly the same numbers).  The face
    // multiplicities are counted from the whole list at the end (parallel, TetFaceCount::build).
    const int64_t nTet = int64_t(en.size() / 4), blk = int64_t(1) << 20;
    const int nT = ompThreadsFor(long(std::min<int64_t>(nTet, int64_t(1) << 30)), 20000);
    std::vector<std::array<int, 4>> rawTets;
    {
        ParScope ps(long(std::min<int64_t>(nTet, int64_t(1) << 30)), 20000);
        ScopedTimer t_("cap seeds: check tet corners");
        if (!tetRawIndex(raw, en, nT, rawTets)) throw std::out_of_range("TagIndex::at"); // as the serial raw.at
    }
    {
        ScopedTimer t_("cap seeds: check tet volumes");
        std::vector<double> bV(size_t(std::min(nTet, blk))), bL(bV.size()), bQ(bV.size());
        for (int64_t b0 = 0; b0 < nTet; b0 += blk)
        {
            const int64_t nbk = std::min(blk, nTet - b0);
            int64_t nZeroBlk = 0;
            double qMinBlk = 1e300;
            {
                ParScope ps(long(std::min<int64_t>(nbk, int64_t(1) << 30)), 20000);
#pragma omp parallel for num_threads(nT) schedule(static) reduction(+ : nZeroBlk) reduction(min : qMinBlk)
                for (int64_t j = 0; j < nbk; ++j)
                {
                    const std::array<int, 4>& t = rawTets[size_t(b0 + j)];
                    Vec3 p[4];
                    for (int k = 0; k < 4; ++k)
                    {
                        const size_t r = size_t(t[size_t(k)]);
#pragma omp atomic write
                        used[r] = 1;
                        p[k] = {coord[3 * r], coord[3 * r + 1], coord[3 * r + 2]};
                    }
                    const double V = std::abs(dot(cross(p[1] - p[0], p[2] - p[0]), p[3] - p[0])) / 6;
                    double lmax = 0;
                    for (int a = 0; a < 4; ++a)
                        for (int b = a + 1; b < 4; ++b) lmax = std::max(lmax, mag(p[a] - p[b]));
                    bV[size_t(j)] = V, bL[size_t(j)] = lmax, bQ[size_t(j)] = 1;
                    nZeroBlk += !(V > 1e-14 * lmax * lmax * lmax);
                    if (minTet > 0)
                    {
                        double A = 0;
                        for (int k = 0; k < 4; ++k) A += 0.5 * mag(cross(p[(k + 1) % 4] - p[k], p[(k + 2) % 4] - p[k]));
                        bQ[size_t(j)] = 6 * std::sqrt(6.0) * V / (lmax * A);
                        qMinBlk = std::min(qMinBlk, bQ[size_t(j)]);
                    }
                }
            }
            nZero += long(nZeroBlk);
            for (int64_t j = 0; j < nbk; ++j) vTet += bV[size_t(j)];
            // PM_CAPSEED_DIAG (diagnostics only): the zero-volume tets with their seed nodes - whether the rollback
            // "sifir-hacimli-tet" comes from tets at the seeds (a local repair could take them) or from the mesher alone
            if (nZeroBlk > 0 && std::getenv("PM_CAPSEED_DIAG"))
                for (int64_t j = 0; j < nbk; ++j)
                {
                    const double l = bL[size_t(j)];
                    if (bV[size_t(j)] > 1e-14 * l * l * l) continue;
                    int nSeed = 0;
                    for (int k = 0; k < 4; ++k) nSeed += seedOfTag.count(en[size_t(4 * (b0 + j) + k)]) != 0;
                    const size_t r0 = size_t(rawTets[size_t(b0 + j)][0]);
                    std::printf("[CAPTRANS] tani sifir_hacim_tet=%lld tohum_dugumu=%d V/l^3=%.3e l=%.4g yer=(%.5g %.5g %.5g)\n", (long long)(b0 + j), nSeed,
                                bV[size_t(j)] / (l * l * l), l, coord[3 * r0], coord[3 * r0 + 1], coord[3 * r0 + 2]);
                }
            if (minTet > 0 && qMinBlk < minTet)
                for (int64_t j = 0; j < nbk; ++j)
                {
                    if (!(bQ[size_t(j)] < minTet)) continue;
                    const size_t i = size_t(4 * (b0 + j));
                    if (capSeedDiag())
                    {
                        std::printf("    PM_DIAG_SEED kotu_tet sekil=%.4f", bQ[size_t(j)]);
                        for (int k = 0; k < 4; ++k)
                        {
                            const auto it = seedOfTag.find(en[i + k]);
                            const auto sn = B.sm.id.find(en[i + k]);
                            if (it != seedOfTag.end())
                            {
                                const int si = it->second;
                                const CapSeedHost::Feat f = si < int(H.feat.size()) ? H.feat[si] : CapSeedHost::Feat{};
                                std::printf(" | tohum dugum=%d h_kap=%.4g t_N=%.4g D/h=%.3g z/h=%.3g tohum_yakin/h=%.3g sinir_yakin/z=%.3g normal_aci=%.1f sinir=%d "
                                            "katman=%d sikisma=%.3g", H.plan.seeds[si].node, f.hCap, f.tN, f.dCore / f.hCap, f.height / f.hCap, f.seedNear, f.nodeNear,
                                            f.normAng, f.limit, f.nLayers, f.compression);
                            }
                            else if (sn != B.sm.id.end()) std::printf(" | kap dugum=%d", sn->second);
                            else std::printf(" | ic");
                        }
                        std::printf("\n");
                    }
                    bool any = false;
                    for (int k = 0; k < 4; ++k)
                    {
                        const auto it = seedOfTag.find(en[i + k]);
                        if (it != seedOfTag.end()) dropNode[H.plan.seeds[it->second].node] = 1, any = true;
                    }
                    nPoor += any;
                    if (any) poorTets.push_back(size_t(b0 + j));
                }
        }
    }
    long nb = 0, nOver = 0;
    TetFaceCount fc(nodeTags.size()); // sorted face list instead of a hash map: same counts (see TetFaceCount)
    {
        ParScope ps(long(std::min<int64_t>(nTet, int64_t(1) << 30)), 20000);
        ScopedTimer t_("cap seeds: check face count");
        fc.build(rawTets.data(), size_t(nTet), nT);
        std::vector<std::array<int, 4>>().swap(rawTets);
        std::atomic<long> aNb{0}, aOver{0};
        fc.forEachParallel(nT, [&](const Tri&, int c) {
            if (c == 1) aNb.fetch_add(1, std::memory_order_relaxed);
            else if (c > 2) aOver.fetch_add(1, std::memory_order_relaxed);
        });
        nb = aNb, nOver = aOver;
    }
    long nMissing = 0;
    {
        const int64_t nS = int64_t(B.sm.s.tri.size());
        const int nTs = ompThreadsFor(long(std::min<int64_t>(nS, int64_t(1) << 30)), 20000);
        int64_t miss = 0;
#pragma omp parallel for num_threads(nTs) schedule(static) reduction(+ : miss)
        for (int64_t i = 0; i < nS; ++i)
        {
            const auto& q = B.sm.s.tri[size_t(i)];
            const int a = raw.find(B.sm.tag[q[0]]), b = raw.find(B.sm.tag[q[1]]), c = raw.find(B.sm.tag[q[2]]);
            miss += a < 0 || b < 0 || c < 0 ? 1 : fc.count(sortedTri(a, b, c)) != 1;
        }
        nMissing = long(miss);
    }
    double coreVol = 0;
    for (auto& t : B.sm.s.tri) coreVol += dot(toV(B.res.core[t[0]]), cross(toV(B.res.core[t[1]]), toV(B.res.core[t[2]]))) / 6.0;
    // the node tags of the core boundary must still name the same nodes (Gmsh renumbers the nodes after a generate
    // when Mesh.Renumber is on; the seeds are discrete points, so the renumbering is switched off for seeded runs)
    long nRetagged = 0;
    {
        const int64_t nS = int64_t(B.sm.tag.size());
        const int nTs = ompThreadsFor(long(std::min<int64_t>(nS, int64_t(1) << 30)), 20000);
        int64_t re = 0;
#pragma omp parallel for num_threads(nTs) schedule(static) reduction(+ : re)
        for (int64_t i = 0; i < nS; ++i)
        {
            const int r = raw.find(B.sm.tag[size_t(i)]);
            if (r < 0)
            {
                ++re;
                continue;
            }
            const blm::V3& c = B.res.core[size_t(i)];
            re += coord[3 * size_t(r)] != c.x || coord[3 * size_t(r) + 1] != c.y || coord[3 * size_t(r) + 2] != c.z;
        }
        nRetagged = long(re);
    }
    H.nFound = 0;
    for (std::size_t tg : H.nodeTags)
    {
        const int r = raw.find(tg);
        H.nFound += r >= 0 && used[size_t(r)];
    }
    std::printf("[CAPTRANS] tohum aday_denetimi tet=%zu tohum_dugumu=%ld/%zu sifir_hacim=%ld sinir_yuzu=%ld kisit_ucgeni=%zu eksik_kisit=%ld cok_paylasilan=%ld "
                "hacim_farki=%.2e tohumlu_kotu_tet=%ld (sekil < %g)\n", en.size() / 4, H.nFound, H.nodeTags.size(), nZero, nb, B.sm.s.tri.size(), nMissing, nOver,
                vTet / coreVol - 1, nPoor, minTet);
    if (nRetagged) return "dugum-kimligi-degisti";
    if (nZero) return "sifir-hacimli-tet";
    if (nOver) return "manifold-degil";
    if (nMissing || nb != long(B.sm.s.tri.size())) return "sinir-uyumu";
    if (std::abs(vTet / coreVol - 1) > 1e-6) return "hacim-farki";
    if (localRepair && nPoor > 0) capSeedRepairLocal(H, nodeTags, coord, raw, en, poorTets, seedOfTag, minTet, dropNode, nPoor);
    return "";
}

// Tet level of the interface (before the poly conversion): for every cap triangle of a wall with layers the tet that
// stands on it.  H = 3 V_tet / A (height of the tet over the cap triangle), tau_h = t_N / H (t_N: mean real last-layer
// thickness of the three cap nodes), q_tet = V_tet / (A t_N) = H / (3 t_N) = 1 / (3 tau_h), H / h_cap (h_cap: mean
// edge of the cap triangle).  'apex on the boundary': the fourth node is a node of the core boundary (no interior node
// behind the cap: narrow gaps, corners).
static std::string capTetLevel(const TetMesh& tm, const BlFirst& B, const CapData& cd)
{
    ScopedTimer timer_("cap transition: tet level");
    std::vector<double> Hh, tau, qt, HhInt;
    long nApexBnd = 0, nTri = 0;
    for (auto& t : tm.tets)
        for (int k = 0; k < 4; ++k)
        {
            const int a = t[(k + 1) % 4], b = t[(k + 2) % 4], c = t[(k + 3) % 4], d = t[k];
            const int sa = B.tmNode[a], sb = B.tmNode[b], sc = B.tmNode[c];
            if (sa < 0 || sb < 0 || sc < 0) continue;
            const auto it = tm.triInfo.find(sortedTri(a, b, c));
            if (it == tm.triInfo.end() || it->second.first < 0 || !B.patchBL[it->second.first]) continue;
            const CapNode &na = cd.node[sa], &nb = cd.node[sb], &nc = cd.node[sc];
            if (na.nLayers == 0 || nb.nLayers == 0 || nc.nLayers == 0) continue;
            const double A = 0.5 * mag(cross(tm.pts[b] - tm.pts[a], tm.pts[c] - tm.pts[a]));
            const double V = std::abs(dot(cross(tm.pts[b] - tm.pts[a], tm.pts[c] - tm.pts[a]), tm.pts[d] - tm.pts[a])) / 6.0;
            const double tN = (na.tN + nb.tN + nc.tN) / 3.0;
            const double h = (mag(tm.pts[a] - tm.pts[b]) + mag(tm.pts[b] - tm.pts[c]) + mag(tm.pts[c] - tm.pts[a])) / 3.0;
            if (!(A > 0) || !(tN > 0) || !(V > 0)) continue;
            const double H = 3.0 * V / A;
            ++nTri;
            Hh.push_back(H / h), tau.push_back(pct::tauH(tN, H)), qt.push_back(pct::tetPrismRatio(H, tN));
            if (B.tmNode[d] >= 0) ++nApexBnd;
            else HhInt.push_back(H / h);
        }
    if (std::getenv("PM_DIAG"))
    {
        // poor tets by node kind: b = core-boundary node, i = interior node
        std::map<std::string, int> kinds;
        for (auto& t : tm.tets)
        {
            const Vec3 p[4] = {tm.pts[t[0]], tm.pts[t[1]], tm.pts[t[2]], tm.pts[t[3]]};
            double V = dot(cross(p[1] - p[0], p[2] - p[0]), p[3] - p[0]) / 6, lmax = 0, lmin = 1e300, A = 0;
            for (int i = 0; i < 4; ++i)
                for (int j = i + 1; j < 4; ++j) lmax = std::max(lmax, mag(p[i] - p[j])), lmin = std::min(lmin, mag(p[i] - p[j]));
            for (int i = 0; i < 4; ++i) A += 0.5 * mag(cross(p[(i + 1) % 4] - p[i], p[(i + 2) % 4] - p[i]));
            const double ql = 6 * std::sqrt(6.0) * V / (lmax * A);
            if (ql >= 0.1) continue;
            int nb = 0;
            for (int k = 0; k < 4; ++k) nb += B.tmNode[t[k]] >= 0;
            kinds["b" + std::to_string(nb)]++;
            if (kinds.size() < 100 && ql < 0.06)
                std::printf("    PM_DIAG poor tet q=%.3f boundary nodes %d lmin/lmax %.3f at %.3f %.3f %.3f\n", ql, nb, lmin / lmax, p[0].x, p[0].y, p[0].z);
        }
        for (auto& [k, n] : kinds) std::printf("    PM_DIAG poor tets (q < 0.1) with %s boundary nodes: %d\n", k.c_str(), n);
    }
    if (nTri == 0) return "{}";
    const pct::Dist dH = pct::distribution(Hh), dT = pct::distribution(tau), dQ = pct::distribution(qt), dI = pct::distribution(HhInt);
    std::printf("[CAPTRANS] tet_duzeyi kap_ucgeni=%ld tepe_sinirda=%ld | H/h_kap p10=%.4f p50=%.4f p90=%.4f (tepe ic dugum: p10=%.4f p50=%.4f p90=%.4f; duzgun "
                "tet 0.8165) | tau_h=t_N/H p10=%.4f p50=%.4f p90=%.4f | q_tet=V_tet/V_BL=H/(3 t_N) p50=%.4f p90=%.4f p95=%.4f p99=%.4f max=%.4f ust_2=%ld "
                "ust_3=%ld\n", nTri, nApexBnd, dH.p10, dH.p50, dH.p90, dI.p10, dI.p50, dI.p90, dT.p10, dT.p50, dT.p90, dQ.p50, dQ.p90, dQ.p95, dQ.p99, dQ.max,
                dQ.above[1], dQ.above[2]);
    std::ostringstream o;
    o << "{\"kap_ucgeni\": " << nTri << ", \"tepe_sinirda\": " << nApexBnd << ", \"H_bolu_hkap\": " << pct::jsonDist(dH) << ", \"H_bolu_hkap_ic_tepe\": "
      << pct::jsonDist(dI) << ", \"tau_h\": " << pct::jsonDist(dT) << ", \"q_tet\": " << pct::jsonDist(dQ) << "}";
    return o.str();
}

// ------------------------------------------------------------------------------------------------ measurement
struct CapTopo
{
    bool active = false;
    std::vector<int> cellLayer, cellColumn; // per cell of the final mesh
    struct Col
    {
        int top = -1, core = -1, patch = -1, node = -1, nLayers = 0;
    };
    std::vector<Col> col; // per stack
};
static CapTopo capTopoBuild(const BlJoin& J)
{
    CapTopo T;
    T.active = true;
    T.cellLayer = J.cellLayer, T.cellColumn = J.cellColumn;
    T.col.resize(J.stacks.size());
    for (size_t i = 0; i < J.stacks.size(); ++i)
    {
        const auto& st = J.stacks[i];
        T.col[i].top = st.firstCell + st.nLayers - 1, T.col[i].core = st.coreCell, T.col[i].patch = st.patch, T.col[i].node = st.node;
        T.col[i].nLayers = st.nLayers;
    }
    return T;
}
static void capTopoRenumber(CapTopo& T, const std::vector<int>& newIdx)
{
    if (!T.active) return;
    std::vector<int> l(T.cellLayer.size()), c(T.cellColumn.size());
    for (size_t i = 0; i < l.size(); ++i) l[newIdx[i]] = T.cellLayer[i], c[newIdx[i]] = T.cellColumn[i];
    T.cellLayer.swap(l), T.cellColumn.swap(c);
    for (auto& k : T.col)
    {
        if (k.top >= 0) k.top = newIdx[k.top];
        if (k.core >= 0) k.core = newIdx[k.core];
    }
}

struct CapReport
{
    std::vector<pct::CapRecord> rec;
    std::vector<std::vector<int>> recFaces;
    std::string json;
};

// Per-cap measurement of the final mesh.  Volumes and face geometry: the definitions of the [VOLRATIO] report
// (signed fan weights), cell centres: volume centroids.
static CapReport capReport(const PolyMesh& pm, const CapTopo& T, const CapData& cd, const pct::Options& o, const std::string& file,
                           const CapSeedHost* seeds, const FaceGeomCache* gc = nullptr)
{
    ScopedTimer timer_("cap transition report");
    // PM_DIAG: wall seconds of the parts of the report (diagnostics only)
    static const bool diagT = std::getenv("PM_DIAG") != nullptr;
    auto tPrev = std::chrono::steady_clock::now();
    std::string diagLine;
    auto lap = [&](const char* what) {
        if (!diagT) return;
        const auto t = std::chrono::steady_clock::now();
        char b[96];
        std::snprintf(b, sizeof b, " %s %.3f", what, std::chrono::duration<double>(t - tPrev).count());
        diagLine += b, tPrev = t;
    };
    CapReport out;
    const int nF = int(pm.faces.size()), nI = pm.nInternal(), nC = pm.nCells;
    // face centres / areas and volumes of the volume report (volumeTransition) of the same mesh, when it left them (several threads)
    const bool shared = gc && gc->ok && int(gc->fC.size()) == nF && int(gc->vol.size()) == nC;
    std::vector<Vec3> fCown, fSown;
    if (!shared) fCown.resize(nF), fSown.resize(nF);
    const std::vector<Vec3>& fC = shared ? gc->fC : fCown;
    const std::vector<Vec3>& fS = shared ? gc->fS : fSown;
    std::vector<double> fFan(nF, 0);
    const int nT = ompThreadsFor(nF);
    (void)nT;
    {
        ParScope ps(nF);
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int f = 0; f < nF; ++f)
    {
        if (!shared) pmv::faceCentreArea(pm.pts, pm.faces[f], fCown[f], fSown[f]);
        const auto& v = pm.faces[f];
        Vec3 m;
        for (int p : v) m = m + pm.pts[p];
        m = (1.0 / double(v.size())) * m;
        double a = 0;
        for (size_t i = 0; i < v.size(); ++i) a += 0.5 * mag(cross(pm.pts[v[i]] - m, pm.pts[v[(i + 1) % v.size()]] - m));
        fFan[f] = a;
    }
    }
    // cell -> faces (ascending), also for the later passes of the report; the lists of the volume report when it kept them
    std::vector<int> cfS_own, cfL_own;
    const bool par = nT > 1;
    if (par && !(shared && !gc->cfS.empty())) cellFacesAscending(pm, cfS_own, cfL_own);
    const std::vector<int>& cfS = par && shared && !gc->cfS.empty() ? gc->cfS : cfS_own;
    const std::vector<int>& cfL = par && shared && !gc->cfS.empty() ? gc->cfL : cfL_own;
    const std::vector<double> vol = shared ? gc->vol : par ? pmv::cellVolumesCsr(nC, pm.owner, fC, fS, cfS, cfL, nT) : pmv::cellVolumes(nC, pm.owner, pm.neigh, fC, fS);
    std::vector<Vec3> cEst(nC), cC(nC);
    if (par)
    {
        // per cell, its faces in ascending order: the order in which the serial face loops below add into the cell
        ParScope ps(nC);
#pragma omp parallel for num_threads(nT) schedule(static)
        for (int c = 0; c < nC; ++c)
        {
            const int b = cfS[c], e = cfS[c + 1];
            Vec3 est;
            for (int i = b; i < e; ++i) est = est + fC[cfL[i]];
            est = (1.0 / std::max(1, e - b)) * est;
            cEst[c] = est;
            Vec3 acc;
            for (int i = b; i < e; ++i)
            {
                const int f = cfL[i];
                const bool own = pm.owner[f] == c && !(i > b && cfL[i - 1] == f);
                const double pv = own ? dot(fS[f], fC[f] - est) / 3.0 : -dot(fS[f], fC[f] - est) / 3.0;
                acc = acc + pv * (0.75 * fC[f] + 0.25 * est);
            }
            cC[c] = vol[c] > 0 ? (1.0 / vol[c]) * acc : est;
        }
    }
    else
    {
        std::vector<int> nf(nC, 0);
        for (int f = 0; f < nF; ++f)
        {
            cEst[pm.owner[f]] = cEst[pm.owner[f]] + fC[f], nf[pm.owner[f]]++;
            if (f < nI) cEst[pm.neigh[f]] = cEst[pm.neigh[f]] + fC[f], nf[pm.neigh[f]]++;
        }
        for (int c = 0; c < nC; ++c) cEst[c] = (1.0 / std::max(1, nf[c])) * cEst[c];
        for (int f = 0; f < nF; ++f)
        {
            const int ow = pm.owner[f];
            const double pv = dot(fS[f], fC[f] - cEst[ow]) / 3.0;
            cC[ow] = cC[ow] + pv * (0.75 * fC[f] + 0.25 * cEst[ow]);
            if (f < nI)
            {
                const int nb = pm.neigh[f];
                const double pn = -dot(fS[f], fC[f] - cEst[nb]) / 3.0;
                cC[nb] = cC[nb] + pn * (0.75 * fC[f] + 0.25 * cEst[nb]);
            }
        }
        for (int c = 0; c < nC; ++c) cC[c] = vol[c] > 0 ? (1.0 / vol[c]) * cC[c] : cEst[c];
    }
    lap("geom");
    // bottom faces of the top cell of every column: the face towards the layer below, or the wall face
    std::vector<std::vector<int>> bottom(T.col.size());
    std::vector<int> topOf(nC, -1); // cell -> column whose TOP cell it is
    for (size_t k = 0; k < T.col.size(); ++k)
        if (T.col[k].top >= 0 && T.col[k].top < nC) topOf[T.col[k].top] = int(k);
    long nMismatch = 0;
    for (size_t k = 0; k < T.col.size(); ++k)
    {
        const auto& c = T.col[k];
        if (c.top < 0 || c.top >= nC || c.core < 0 || c.core >= nC || T.cellLayer[c.top] != c.nLayers || T.cellColumn[c.top] != int(k) ||
            T.cellLayer[c.core] != 0)
            ++nMismatch;
    }
    // (blocks of faces in parallel, each its (column, face) list in face order; appended in block order: face order)
    auto collect = [&](long n, long minPer, auto&& fn) { // fn(i, out): appends the items of i; returns them in index order
        using Item = typename std::decay_t<decltype(fn)>::Item;
        const int nTb = ompThreadsFor(n, minPer);
        std::vector<std::vector<Item>> part(std::max(1, nTb));
        {
            ParScope ps(n, minPer);
            forBlocks(n, nTb, [&](int b, long i0, long i1) {
                for (long i = i0; i < i1; ++i) fn(int(i), part[b]);
            });
        }
        return part;
    };
    struct BottomOf
    {
        using Item = std::pair<int, int>;
        const PolyMesh& pm;
        const CapTopo& T;
        const std::vector<int>& topOf;
        int nI;
        void operator()(int f, std::vector<Item>& out) const
        {
            const int ow = pm.owner[f], nb = f < nI ? pm.neigh[f] : -1;
            for (int side = 0; side < 2; ++side)
            {
                const int b = side == 0 ? ow : nb, x = side == 0 ? nb : ow;
                if (b < 0 || topOf[b] < 0) continue;
                const int k = topOf[b];
                const bool isBottom = x >= 0 ? (T.cellColumn[x] == k && T.cellLayer[x] == T.cellLayer[b] - 1)
                                             : (T.cellLayer[b] == 1 && f >= nI);
                if (!isBottom) continue;
                if (x < 0)
                {
                    // wall face of the column: boundary face of the patch of the stack
                    int pa = -1;
                    for (size_t p = 0; p < pm.patches.size(); ++p)
                        if (f >= pm.patches[p].start && f < pm.patches[p].start + pm.patches[p].size) pa = int(p);
                    if (pa != T.col[k].patch) continue;
                }
                out.push_back({k, f});
            }
        }
    };
    for (const auto& part : collect(nF, 20000, BottomOf{pm, T, topOf, nI}))
        for (const auto& kf : part) bottom[kf.first].push_back(kf.second);
    lap("bottom");
    // contacts BL cell / core cell, grouped by the cell pair
    struct Group
    {
        int b, c;
        std::vector<int> faces;
    };
    std::vector<Group> groups;
    {
        // the BL / core faces (key: the cell pair) in face order, in blocks in parallel; sorted by (pair, face): runs of
        // one pair with ascending faces; the groups then in the order of their first face (= order of first appearance)
        struct Contact
        {
            using Item = std::pair<uint64_t, int>;
            const PolyMesh& pm;
            const CapTopo& T;
            void operator()(int f, std::vector<Item>& out) const
            {
                const int ow = pm.owner[f], nb = pm.neigh[f];
                const bool lo = T.cellLayer[ow] > 0, ln = T.cellLayer[nb] > 0;
                if (lo == ln) return;
                const int b = lo ? ow : nb, c = lo ? nb : ow;
                out.push_back({(uint64_t(uint32_t(b)) << 32) | uint32_t(c), f});
            }
        };
        std::vector<std::pair<uint64_t, int>> con;
        for (auto& part : collect(nI, 20000, Contact{pm, T})) con.insert(con.end(), part.begin(), part.end());
        std::sort(con.begin(), con.end());
        for (size_t i = 0; i < con.size();)
        {
            size_t j = i;
            Group g{int(con[i].first >> 32), int(uint32_t(con[i].first)), {}};
            for (; j < con.size() && con[j].first == con[i].first; ++j) g.faces.push_back(con[j].second);
            groups.push_back(std::move(g));
            i = j;
        }
        std::sort(groups.begin(), groups.end(), [](const Group& a, const Group& b) { return a.faces[0] < b.faces[0]; });
    }
    lap("groups");
    long nCapsOfCols = 0;
    std::vector<char> colHasCap(T.col.size(), 0);
    // every group on its own (in parallel), its records appended in group order
    const int nG = int(groups.size());
    std::vector<std::vector<pct::CapRecord>> recG(nG);
    std::vector<std::vector<std::vector<int>>> facesG(nG);
    {
        ParScope ps(nG, 200);
#pragma omp parallel num_threads(ompThreadsFor(nG, 200))
        {
            std::vector<int> botPts; // the points of the bottom faces of the column (sorted): the cap / side split
#pragma omp for schedule(dynamic, 64)
            for (int gi = 0; gi < nG; ++gi)
            {
                const Group& g = groups[gi];
                const int k = T.cellColumn[g.b];
                const bool pairIsCap = k >= 0 && k < int(T.col.size()) && T.col[k].top == g.b && T.col[k].core == g.c;
                std::vector<int> capF, sideF;
                if (pairIsCap)
                {
                    botPts.clear();
                    for (int f : bottom[k])
                        for (int p : pm.faces[f]) botPts.push_back(p);
                    std::sort(botPts.begin(), botPts.end());
                    botPts.erase(std::unique(botPts.begin(), botPts.end()), botPts.end());
                    std::vector<int> nShared(g.faces.size(), 0);
                    bool anyFree = false;
                    for (size_t i = 0; i < g.faces.size(); ++i)
                    {
                        for (int p : pm.faces[g.faces[i]]) nShared[i] += std::binary_search(botPts.begin(), botPts.end(), p);
                        anyFree = anyFree || nShared[i] == 0;
                    }
                    for (size_t i = 0; i < g.faces.size(); ++i) (anyFree && nShared[i] >= 2 ? sideF : capF).push_back(g.faces[i]);
                }
                else sideF = g.faces;
                for (int pass = 0; pass < 2; ++pass)
                {
                    const std::vector<int>& F = pass == 0 ? capF : sideF;
                    if (F.empty()) continue;
                    pct::CapRecord r;
                    r.kind = pass, r.blCell = g.b, r.coreCell = g.c, r.column = k, r.layer = T.cellLayer[g.b];
                    if (k >= 0 && k < int(T.col.size())) r.layersOfColumn = T.col[k].nLayers, r.patch = T.col[k].patch, r.node = T.col[k].node;
                    r.nFaces = int(F.size());
                    Vec3 S, cf;
                    double aMin = 1e300;
                    for (int f : F)
                    {
                        const double a = mag(fS[f]);
                        const double sgn = pm.owner[f] == g.b ? 1.0 : -1.0; // towards the core
                        r.area += a, S = S + sgn * fS[f], cf = cf + a * fC[f], aMin = std::min(aMin, a);
                        if (fFan[f] > 0) r.warp = std::max(r.warp, 1.0 - a / fFan[f]);
                    }
                    r.vBl = vol[g.b], r.vPoly = vol[g.c];
                    r.r = pct::capRatio(r.vPoly, r.vBl, r.area);
                    r.minFaceFrac = r.area > 0 ? aMin / r.area : 0;
                    const double sm = mag(S);
                    const Vec3 nrm = sm > 0 ? (1.0 / sm) * S : Vec3{};
                    const Vec3 d = cC[g.c] - cC[g.b];
                    r.a = pct::alignment(toC(d), toC(nrm));
                    r.nonOrthoDeg = std::acos(std::max(-1.0, std::min(1.0, r.a.cosine))) * 180.0 / M_PI;
                    r.hCap = 2 * std::sqrt(r.area / M_PI);
                    if (r.area > 0) cf = (1.0 / r.area) * cf;
                    r.centre = toC(cf);
                    if (pass == 0)
                    {
                        Vec3 cb;
                        double ab = 0;
                        for (int f : bottom[k]) cb = cb + mag(fS[f]) * fC[f], ab += mag(fS[f]);
                        if (ab > 0) r.tN = std::abs(dot(cf - (1.0 / ab) * cb, nrm));
                    }
                    if (r.node >= 0 && r.node < int(cd.node.size()))
                    {
                        const CapNode& cn = cd.node[r.node];
                        r.state = cn.state, r.compression = cn.compression;
                        r.narrow = cn.dCore > 0 && cn.dCore < o.narrowGap * cn.hCap;
                    }
                    recG[gi].push_back(r);
                    facesG[gi].push_back(F);
                }
            }
        }
    }
    for (int gi = 0; gi < nG; ++gi)
        for (size_t i = 0; i < recG[gi].size(); ++i)
        {
            const pct::CapRecord& r = recG[gi][i];
            if (r.kind == 0) colHasCap[r.column] = 1, ++nCapsOfCols;
            out.rec.push_back(r);
            out.recFaces.push_back(std::move(facesG[gi][i]));
        }
    long nColNoCap = 0;
    for (char h : colHasCap) nColNoCap += !h;
    {
        std::unordered_map<int, int> perNode;
        for (auto& r : out.rec)
            if (r.kind == 0 && r.node >= 0) perNode[r.node]++;
        for (auto& r : out.rec)
            if (r.kind == 0 && r.node >= 0) r.capsOfNode = perNode[r.node];
    }

    lap("records");
    // ------------------------------------------------------------------ report
    const auto& R = out.rec;
    long nCap = 0, nSide = 0, nonPos = 0;
    for (auto& r : R) (r.kind == 0 ? nCap : nSide)++, nonPos += !(r.vBl > 0) || !(r.vPoly > 0);
    std::printf("[CAPTRANS] tanim q = V_poly / V_BL = l_poly / t_BL_es (l_poly = V_poly / A_kap, t_BL_es = V_BL / A_kap); R = max(q, 1/q); kap = sutunun son "
                "katman hucresi ile ust yuzunun obur yanindaki cekirdek hucresi; yan = kap olmayan BL-cekirdek temasi (katman sonlanmasi cevresi); V <= 0 "
                "ayri sayilir\n");
    std::printf("[CAPTRANS] sayim sutun=%zu kap=%ld yan_temas=%ld kapsiz_sutun=%ld etiket_uyusmazligi=%ld pozitif_olmayan_hacim=%ld\n", T.col.size(), nCap, nSide,
                nColNoCap, nMismatch, nonPos);
    std::ostringstream js;
    js << "{\"sutun\": " << T.col.size() << ", \"kap\": " << nCap << ", \"yan_temas\": " << nSide << ", \"kapsiz_sutun\": " << nColNoCap
       << ", \"etiket_uyusmazligi\": " << nMismatch << ", \"pozitif_olmayan_hacim\": " << nonPos << ", \"kapsamlar\": {";
    // the summaries (independent, each sorts its own lists) in parallel, printed in the fixed order
    std::vector<std::pair<std::string, std::function<bool(const pct::CapRecord&)>>> scopes;
    scopes.push_back({"kap", [](const pct::CapRecord& r) { return r.kind == 0; }});
    scopes.push_back({"yan", [](const pct::CapRecord& r) { return r.kind == 1; }});
    scopes.push_back({"kap_duz", [](const pct::CapRecord& r) { return r.kind == 0 && r.capsOfNode == 1; }});   // one cap per surface node
    scopes.push_back({"kap_kenar", [](const pct::CapRecord& r) { return r.kind == 0 && r.capsOfNode > 1; }}); // sector polygons at feature edges
    scopes.push_back({"kap_dar", [](const pct::CapRecord& r) { return r.kind == 0 && r.narrow; }});
    scopes.push_back({"kap_genis", [](const pct::CapRecord& r) { return r.kind == 0 && !r.narrow; }});
    scopes.push_back({"kap_sikismis", [](const pct::CapRecord& r) { return r.kind == 0 && r.compression < 0.95; }});
    scopes.push_back({"kap_eksik_katman", [](const pct::CapRecord& r) { return r.kind == 0 && r.state == 2; }});
    for (size_t p = 0; p < pm.patches.size(); ++p)
        scopes.push_back({"kap_yama:" + pm.patches[p].name, [p](const pct::CapRecord& r) { return r.kind == 0 && r.patch == int(p); }});
    if (seeds && seeds->planned)
    {
        auto seeded = [seeds](const pct::CapRecord& r) {
            return r.node >= 0 && r.node < int(seeds->plan.nodeLayers.size()) && seeds->plan.nodeLayers[r.node] > 0;
        };
        scopes.push_back({"kap_tohumlu", [seeded](const pct::CapRecord& r) { return r.kind == 0 && seeded(r); }});
        scopes.push_back({"kap_tohumsuz", [seeded](const pct::CapRecord& r) { return r.kind == 0 && !seeded(r); }});
    }
    {
        const int nS = int(scopes.size());
        std::vector<pct::Summary> sum(nS);
        {
            const long nWork = long(R.size()) * nS;
            ParScope ps(nWork, 20000);
#pragma omp parallel for num_threads(std::min(nS, ompThreadsFor(nWork, 20000))) schedule(dynamic, 1)
            for (int i = 0; i < nS; ++i) sum[i] = pct::summarize(R, scopes[i].second);
        }
        bool first = true;
        for (int i = 0; i < nS; ++i)
        {
            if (sum[i].n == 0) continue;
            pct::printSummary(stdout, scopes[i].first.c_str(), sum[i]);
            js << (first ? "" : ", ") << "\"" << scopes[i].first << "\": " << pct::jsonSummary(sum[i]);
            first = false;
        }
    }
    js << "}";
    lap("summaries");
    // rings behind the TRUE caps: ring 1 = core cells of the cap records, ring k + 1 = unlabelled core cells sharing a face with ring k
    // (the faces in blocks in parallel; lists in face / cell order by appending the blocks in order; the distributions,
    // each sorting its own list, in parallel and printed in the fixed order)
    auto dists = [&](std::vector<std::vector<double>*>& lists) {
        const int n = int(lists.size());
        std::vector<pct::Dist> d(n);
        long nWork = 0;
        for (auto* l : lists) nWork += long(l->size());
        ParScope ps(nWork, 20000);
#pragma omp parallel for num_threads(std::max(1, std::min(n, ompThreadsFor(nWork, 20000)))) schedule(dynamic, 1)
        for (int i = 0; i < n; ++i) d[i] = pct::distribution(std::move(*lists[i]));
        return d;
    };
    {
        std::vector<int> ring(nC, 0);
        std::vector<char> narrowCell(nC, 0);
        for (auto& r : R)
            if (r.kind == 0) ring[r.coreCell] = 1, narrowCell[r.coreCell] = narrowCell[r.coreCell] || r.narrow;
        const int nRing = 6;
        struct RingAdd
        {
            using Item = int;
            const PolyMesh& pm;
            const CapTopo& T;
            const std::vector<int>& ring;
            int k;
            void operator()(int f, std::vector<int>& out) const
            {
                const int a = pm.owner[f], b = pm.neigh[f];
                if (T.cellLayer[a] > 0 || T.cellLayer[b] > 0) return;
                if (ring[a] == k && ring[b] == 0) out.push_back(b);
                if (ring[b] == k && ring[a] == 0) out.push_back(a);
            }
        };
        for (int k = 1; k <= nRing; ++k)
            for (const auto& part : collect(nI, 20000, RingAdd{pm, T, ring, k}))
                for (int c : part) ring[c] = k + 1;
        lap("ringBFS");
        js << ", \"halkalar\": [";
        // one pass over the cells and one over the faces fill the lists of all rings, each in cell / face order (the
        // order of the former per-ring passes; a face belongs to at most one ring k: ring pair (k, k) or (k, k + 1))
        struct RingLists
        {
            std::vector<double> v, rIn, rOut, rOutN, rOutW, qOut;
        };
        std::vector<RingLists> RL(nRing + 2);
        {
            const int nTc = ompThreadsFor(nC, 20000), nTf = ompThreadsFor(nI, 20000);
            std::vector<std::vector<RingLists>> part(std::max(nTc, nTf), std::vector<RingLists>(nRing + 2));
            {
                ParScope ps(nC, 20000);
                forBlocks(nC, nTc, [&](int t, long c0, long c1) {
                    for (long c = c0; c < c1; ++c)
                        if (ring[c] >= 1 && ring[c] <= nRing) part[t][ring[c]].v.push_back(vol[c]);
                });
            }
            for (int t = 0; t < nTc; ++t)
                for (int k = 1; k <= nRing; ++k) RL[k].v.insert(RL[k].v.end(), part[t][k].v.begin(), part[t][k].v.end());
            {
                ParScope ps(nI, 20000);
                forBlocks(nI, nTf, [&](int t, long f0, long f1) {
                    std::vector<RingLists>& P = part[t];
                    for (long f = f0; f < f1; ++f)
                    {
                        const int a = pm.owner[f], b = pm.neigh[f];
                        if (T.cellLayer[a] > 0 || T.cellLayer[b] > 0 || !(vol[a] > 0) || !(vol[b] > 0)) continue;
                        const int ra = ring[a], rb = ring[b];
                        int k = 0;
                        if (ra == rb) k = ra;
                        else if (rb == ra + 1) k = ra;
                        else if (ra == rb + 1) k = rb;
                        if (k < 1 || k > nRing) continue;
                        const double rr = std::max(vol[a] / vol[b], vol[b] / vol[a]);
                        if (ra == k && rb == k) P[k].rIn.push_back(rr);
                        else
                        {
                            const int in = ra == k ? a : b, outc = in == a ? b : a;
                            P[k].rOut.push_back(rr), P[k].qOut.push_back(vol[outc] / vol[in]);
                            if (k == 1) (narrowCell[in] ? P[k].rOutN : P[k].rOutW).push_back(rr);
                        }
                    }
                });
            }
            for (int t = 0; t < nTf; ++t)
                for (int k = 1; k <= nRing; ++k)
                {
                    RingLists &D = RL[k], &S = part[t][k];
                    D.rIn.insert(D.rIn.end(), S.rIn.begin(), S.rIn.end()), D.rOut.insert(D.rOut.end(), S.rOut.begin(), S.rOut.end());
                    D.rOutN.insert(D.rOutN.end(), S.rOutN.begin(), S.rOutN.end()), D.rOutW.insert(D.rOutW.end(), S.rOutW.begin(), S.rOutW.end());
                    D.qOut.insert(D.qOut.end(), S.qOut.begin(), S.qOut.end());
                }
        }
        std::vector<long> nV(nRing + 1, 0);
        std::vector<std::vector<double>*> lists;
        for (int k = 1; k <= nRing; ++k)
        {
            nV[k] = long(RL[k].v.size());
            lists.push_back(&RL[k].rIn), lists.push_back(&RL[k].rOut), lists.push_back(&RL[k].qOut), lists.push_back(&RL[k].v);
        }
        lists.push_back(&RL[1].rOutN), lists.push_back(&RL[1].rOutW);
        const std::vector<pct::Dist> D = dists(lists);
        for (int k = 1; k <= nRing; ++k)
        {
            const long n = nV[k];
            const pct::Dist &dIn = D[4 * (k - 1)], &dOut = D[4 * (k - 1) + 1], &dq = D[4 * (k - 1) + 2], &dv = D[4 * (k - 1) + 3];
            std::printf("[CAPTRANS] halka=%d cekirdek_hucre=%ld V_p50=%.6g | halka_ici R p50=%.4f p90=%.4f | sonraki_halkaya n=%ld R p50=%.4f p90=%.4f p99=%.4f "
                        "max=%.4f q(dis/ic) p50=%.4f ust_3=%ld ust_5=%ld ust_10=%ld\n", k, n, dv.p50, dIn.p50, dIn.p90, dOut.n, dOut.p50, dOut.p90, dOut.p99,
                        dOut.max, dq.p50, dOut.above[2], dOut.above[3], dOut.above[4]);
            js << (k > 1 ? ", " : "") << "{\"halka\": " << k << ", \"hucre\": " << n << ", \"V_p50\": " << dv.p50 << ", \"halka_ici_R\": " << pct::jsonDist(dIn)
               << ", \"sonraki_halkaya_R\": " << pct::jsonDist(dOut) << ", \"sonraki_halkaya_q\": " << pct::jsonDist(dq) << "}";
            if (k == 1)
            {
                const pct::Dist &dn = D[4 * nRing], &dw = D[4 * nRing + 1];
                std::printf("[CAPTRANS] halka=1 sonraki_halkaya bolge: dar n=%ld R p50=%.4f p90=%.4f | genis n=%ld R p50=%.4f p90=%.4f\n", dn.n, dn.p50, dn.p90,
                            dw.n, dw.p50, dw.p90);
            }
        }
        js << "]";
        lap("ringStats");
        // per-cell SC of the core rings (largest R over all face neighbours, BL neighbours included; a maximum: the same
        // in any order - per cell over its faces when the cell -> faces lists are there)
        std::vector<double> sc(nC, 0);
        if (par)
        {
            ParScope ps(nC);
#pragma omp parallel for num_threads(nT) schedule(static)
            for (int c = 0; c < nC; ++c)
            {
                if (!(ring[c] >= 1 && ring[c] <= nRing)) continue;
                double m = 0;
                for (int i = cfS[c]; i < cfS[c + 1]; ++i)
                {
                    const int f = cfL[i];
                    if (f >= nI) continue;
                    const int a = pm.owner[f], b = pm.neigh[f];
                    if (!(vol[a] > 0) || !(vol[b] > 0)) continue;
                    m = std::max(m, std::max(vol[a] / vol[b], vol[b] / vol[a]));
                }
                sc[c] = m;
            }
        }
        else
            for (int f = 0; f < nI; ++f)
            {
                const int a = pm.owner[f], b = pm.neigh[f];
                if (!(vol[a] > 0) || !(vol[b] > 0)) continue;
                const double rr = std::max(vol[a] / vol[b], vol[b] / vol[a]);
                sc[a] = std::max(sc[a], rr), sc[b] = std::max(sc[b], rr);
            }
        std::vector<std::vector<double>> scK(nRing + 1);
        for (int c = 0; c < nC; ++c)
            if (ring[c] >= 1 && ring[c] <= nRing) scK[ring[c]].push_back(sc[c]);
        std::vector<std::vector<double>*> scL;
        for (int k = 1; k <= nRing; ++k) scL.push_back(&scK[k]);
        const std::vector<pct::Dist> DS = dists(scL);
        js << ", \"SC_halka\": [";
        for (int k = 1; k <= nRing; ++k)
        {
            const pct::Dist& d = DS[k - 1];
            std::printf("[CAPTRANS] SC_hucre halka=%d n=%ld p50=%.4f p90=%.4f p99=%.4f max=%.4f\n", k, d.n, d.p50, d.p90, d.p99, d.max);
            js << (k > 1 ? ", " : "") << pct::jsonDist(d);
        }
        js << "]";
    }
    lap("scRings");
    if (!file.empty() && file != "off")
    {
        std::FILE* f = std::fopen(file.c_str(), "wb");
        if (f)
        {
            std::fprintf(f, "tur,bl_hucre,cekirdek_hucre,sutun,katman,sutun_katman,yama,yuz_sayisi,A_kap,V_BL,V_poly,l_poly,t_BL_es,q,R,gecerli,d_n,d_t,t_N,"
                            "h_kap,dik_olmama_derece,carpiklik,en_kucuk_yuz_orani,dar,durum,sikistirma,tohum_katmani,dugum,dugum_kap_sayisi,cx,cy,cz,yuzler\n");
            // the lines formatted in blocks of records in parallel (each block into its own text), written in order
            const long nR = long(R.size());
            const int nTb = ompThreadsFor(nR, 2000);
            std::vector<std::string> text(std::max(1, nTb));
            {
                ParScope ps(nR, 2000);
                forBlocks(nR, nTb, [&](int b, long i0, long i1) {
                    std::string& txt = text[b];
                    char buf[2048]; // one line without its patch name and face list: < 1 kB
                    for (long i = i0; i < i1; ++i)
                    {
                        const pct::CapRecord& r = R[i];
                        const int sl = seeds && seeds->planned && r.node >= 0 && r.node < int(seeds->plan.nodeLayers.size()) ? seeds->plan.nodeLayers[r.node] : 0;
                        // the same fields and formats as one fprintf of the line: up to the patch name, the name, the rest
                        int len = std::snprintf(buf, sizeof buf, "%s,%d,%d,%d,%d,%d,", r.kind == 0 ? "kap" : "yan", r.blCell, r.coreCell, r.column, r.layer,
                                                r.layersOfColumn);
                        txt.append(buf, size_t(len));
                        txt.append(r.patch >= 0 ? pm.patches[r.patch].name : std::string("-"));
                        len = std::snprintf(buf, sizeof buf, ",%d,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g,%.12g,%d,%.9g,%.9g,%.9g,%.9g,%.6g,%.6g,%.6g,%d,%d,%.6g,%d,%d,%d,%.9g,%.9g,"
                                            "%.9g,", r.nFaces, r.area, r.vBl, r.vPoly, r.r.lPoly, r.r.tEq, r.r.q, r.r.R,
                                            int(r.r.valid), r.a.dn, r.a.dt, r.tN, r.hCap, r.nonOrthoDeg, r.warp, r.minFaceFrac, r.narrow, r.state, r.compression, sl, r.node, r.capsOfNode,
                                            r.centre.x, r.centre.y, r.centre.z);
                        txt.append(buf, size_t(len));
                        const auto& fl = out.recFaces[i];
                        for (size_t k = 0; k < fl.size(); ++k)
                        {
                            const int m = std::snprintf(buf, sizeof buf, "%s%d", k ? ";" : "", fl[k]);
                            txt.append(buf, size_t(m));
                        }
                        txt.push_back('\n');
                    }
                });
            }
            for (const std::string& t : text) std::fwrite(t.data(), 1, t.size(), f);
            const std::string why = closeWritten(f); // disk full: a warning like a file that cannot be opened (diagnostic record)
            if (!why.empty()) std::printf("[CAPTRANS] uyari kayit dosyasi yazilamadi: %s: %s\n", file.c_str(), why.c_str());
            else
            {
                std::printf("[CAPTRANS] kayit %s (%zu satir; hucre ve yuz kimlikleri yazilan agin kimlikleridir)\n", file.c_str(), R.size());
                js << ", \"kayit\": \"" << jsonEscape(file) << "\"";
            }
        }
        else std::printf("[CAPTRANS] uyari kayit dosyasi yazilamadi: %s\n", file.c_str());
    }
    lap("csv");
    js << "}";
    out.json = js.str();
    if (diagT) std::printf("    PM_DIAG cap report parts s:%s\n", diagLine.c_str());
    return out;
}

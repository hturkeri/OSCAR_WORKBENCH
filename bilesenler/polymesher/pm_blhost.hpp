// pm_blhost.hpp - part of polyMesher.cpp (included once, after the mesh types, buildDual and the CAD helpers; it is
// not a stand-alone header).  Glue between the BL generator (pm_bl.hpp) and the mesher:
//   - explicit pipeline stages with dependencies, status, timing and the [STAGE] log markers
//   - surface triangulation of Gmsh -> bl::Surface (regions, walls, orientation)
//   - BL record before the tet mesh (bl_kayit.json), reproducibility record (polyMesher_kayit.json), VTK stage files
//   - BL / core join: the prism columns are dualised in the surface only (polygonal prisms stacked under the
//     boundary polygons of the core dual), so both sides of the BL / core interface use the same points
//   - re-measurement of the same columns on the final polyhedral mesh
#ifndef PM_BLHOST_HPP
#define PM_BLHOST_HPP

// Close a file written with fprintf and report a failed write (disk full, file locked): "" when everything reached the
// system, else the reason.  fprintf errors are sticky (ferror), so one check at the end covers every call.
static std::string closeWritten(std::FILE* f)
{
    errno = 0;
    const bool bad = std::ferror(f) != 0 || std::fflush(f) != 0;
    const int e1 = errno;
    errno = 0;
    const bool badClose = std::fclose(f) != 0;
    const int e = e1 ? e1 : errno;
    if (!bad && !badClose) return "";
    return e ? std::strerror(e) : "unknown reason (disk full?)";
}
// the same, thrown as the write error main() reports ("[STAGE] <AD> fail write error: cannot write <file>: <reason>")
static void closeWrittenOrThrow(std::FILE* f, const std::string& file)
{
    const std::string r = closeWritten(f);
    if (!r.empty()) throw std::runtime_error("write error: cannot write " + file + ": " + r);
}

// ------------------------------------------------------------------------------------------------------ SHA-256
static std::string sha256File(const std::string& file)
{
    std::ifstream in(file, std::ios::binary);
    if (!in) return "";
    static const uint32_t K[64] = {
        0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be,
        0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa,
        0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85,
        0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
        0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f,
        0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    auto rotr = [](uint32_t x, int n) { return (x >> n) | (x << (32 - n)); };
    auto block = [&](const unsigned char* p) {
        uint32_t w[64];
        for (int i = 0; i < 16; ++i) w[i] = uint32_t(p[4 * i]) << 24 | uint32_t(p[4 * i + 1]) << 16 | uint32_t(p[4 * i + 2]) << 8 | p[4 * i + 3];
        for (int i = 16; i < 64; ++i)
        {
            const uint32_t s0 = rotr(w[i - 15], 7) ^ rotr(w[i - 15], 18) ^ (w[i - 15] >> 3), s1 = rotr(w[i - 2], 17) ^ rotr(w[i - 2], 19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16] + s0 + w[i - 7] + s1;
        }
        uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
        for (int i = 0; i < 64; ++i)
        {
            const uint32_t S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25), ch = (e & f) ^ (~e & g), t1 = hh + S1 + ch + K[i] + w[i];
            const uint32_t S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22), mj = (a & b) ^ (a & c) ^ (b & c), t2 = S0 + mj;
            hh = g, g = f, f = e, e = d + t1, d = c, c = b, b = a, a = t1 + t2;
        }
        h[0] += a, h[1] += b, h[2] += c, h[3] += d, h[4] += e, h[5] += f, h[6] += g, h[7] += hh;
    };
    std::vector<unsigned char> buf(1 << 16);
    unsigned char tail[128];
    uint64_t total = 0;
    size_t nTail = 0;
    while (in)
    {
        in.read(reinterpret_cast<char*>(buf.data()), std::streamsize(buf.size()));
        const size_t n = size_t(in.gcount());
        total += n;
        size_t i = 0;
        for (; i + 64 <= n; i += 64) block(buf.data() + i);
        if (i < n) nTail = n - i, std::memcpy(tail, buf.data() + i, nTail); // only the last read can be partial
    }
    tail[nTail++] = 0x80;
    while (nTail % 64 != 56) tail[nTail++] = 0;
    const uint64_t bits = total * 8;
    for (int i = 7; i >= 0; --i) tail[nTail++] = static_cast<unsigned char>(bits >> (8 * i));
    for (size_t i = 0; i < nTail; i += 64) block(tail + i);
    char out[65];
    for (int i = 0; i < 8; ++i) std::snprintf(out + 8 * i, 9, "%08x", h[i]);
    return out;
}
static std::string jsonEscape(const std::string& s)
{
    std::string o;
    for (unsigned char ch : s)
    {
        if (ch == '"' || ch == '\\') o += '\\', o += char(ch);
        else if (ch == '\n') o += "\\n";
        else if (ch == '\r') o += "\\r";
        else if (ch == '\t') o += "\\t";
        else if (ch < 0x20) { char b[8]; std::snprintf(b, sizeof b, "\\u%04x", ch); o += b; }
        else o += char(ch);
    }
    return o;
}

// ------------------------------------------------------------------------------------------------- stages [1, 10]
// The mandatory order of the owner's specification, represented explicitly: every stage names the stages it
// depends on, its inputs and outputs.  begin() refuses to start a stage whose dependencies are not finished
// (done or skipped) - unless the legacy layer method runs, which is logged as violating the order.
struct StageDef
{
    const char *name, *deps, *inputs, *outputs;
};
static const StageDef kStages[] = {
    {"SURFACE", "", "CAD geometry, size field", "triangular surface mesh"},
    {"REGIONS", "SURFACE", "surface mesh, patches", "closed oriented surface, wall selection for layers"},
    {"BL", "REGIONS", "oriented surface, layer settings", "prism columns, BL top front, adapted side boundaries, BL record"},
    {"TET", "BL", "boundary of the core volume (BL top front + boundaries without layers), size field", "tetrahedra of the core"},
    {"TETREFINE", "TET", "core tetrahedra", "size-field conforming, optimised tetrahedra, tet quality"},
    {"POLY", "TETREFINE", "core tetrahedra", "polyhedral dual of the core"},
    {"BLJOIN", "POLY BL", "core dual, prism columns", "one conformal mesh: core polyhedra + polygonal prism layers"},
    {"POLYQUALITY", "BLJOIN", "joined mesh", "improved mesh, quality report"},
    {"PLANAR", "POLYQUALITY", "improved mesh, face planarity tolerance", "faces within the warp tolerance (points moved under the quality validation, remaining faces cut)"},
    {"AUTOREPAIR", "PLANAR", "planar mesh, quality limits", "mesh repaired only where it would fail the limits (layer-order lift, local repair; a failed pass may be built again)"},
    {"CHECK", "AUTOREPAIR", "final mesh", "topology / volume / quality / label / layer checks"},
    {"WRITE", "CHECK", "checked mesh", "OpenFOAM / Fluent files, records"}};
struct StageLog
{
    struct Entry
    {
        std::string status = "bekliyor", note; // bekliyor | calisiyor | tamam | atlandi | basarisiz
        double sec = 0;
        std::chrono::steady_clock::time_point t0;
    };
    std::vector<Entry> e{sizeof kStages / sizeof kStages[0]};
    // PM_PROF=1 (diagnostics only, no effect on the mesh): after every stage the timers that ran inside it
    // (self seconds, calls) and the resident memory (now / peak so far, from /proc/self/status; Linux only)
    std::vector<TimerEntry> profSnap;
    std::clock_t profCpu0 = 0;
    double profMain0 = 0, profProc0 = 0; // PM_PROF: main-thread and process CPU at the start of the stage
    ParProf parSnap;      // PM_PROF: parallel-region totals at the start of the running stage
    double cpu0 = 0;      // process CPU time at the start of the running stage (cpu_s= on the end line)
    void profEnd(const char* n) const
    {
        long rss, peak;
        profMemory(rss, peak);
        std::printf("[PROF] %s cpu=%.3fs bellek_MB=%.0f tepe_MB=%.0f ana_cpu=%.3f isci_cpu=%.3f\n", n, double(std::clock() - profCpu0) / CLOCKS_PER_SEC, rss / 1024.0,
                    peak / 1024.0, profThreadCpu() - profMain0, (profProcCpu() - profProc0) - (profThreadCpu() - profMain0));
        {
            // wall time of the stage inside parallel regions (ParScope) and outside them (serial code)
            const ParProf& p = parProf();
            const double par = p.par - parSnap.par, small = p.small - parSnap.small, wall = e[index(n)].sec;
            std::printf("[PROF] %s paralel_bolge_s=%.3f (%ld) kucuk_bolge_s=%.3f (%ld) seri_s=%.3f paralel_oran=%.3f is_parcacigi=%d\n", n, par,
                        p.nPar - parSnap.nPar, small, p.nSmall - parSnap.nSmall, std::max(0.0, wall - par - small), wall > 0 ? par / wall : 0.0,
                        ompThreads());
        }
        for (const TimerEntry& t : timerTable())
        {
            double self0 = 0, sec0 = 0, ser0 = 0;
            long calls0 = 0;
            for (const TimerEntry& o : profSnap)
                if (o.name == t.name) self0 = o.self, sec0 = o.sec, calls0 = o.calls, ser0 = o.selfSer;
            if (t.calls > calls0)
                std::printf("[PROF] %s   %-40s %7.3fs self %7.3fs (%ld) self_seri %7.3fs\n", n, t.name, t.sec - sec0, t.self - self0, t.calls - calls0,
                            t.selfSer - ser0);
        }
    }
    bool enforce = true; // false: legacy layer method (order violated on purpose, reported)
    int running = -1;
    static int index(const std::string& n)
    {
        for (size_t i = 0; i < sizeof kStages / sizeof kStages[0]; ++i)
            if (n == kStages[i].name) return int(i);
        throw std::runtime_error("internal error: unknown stage " + n);
    }
    void begin(const std::string& n)
    {
        const int i = index(n);
        if (enforce)
        {
            std::istringstream deps(kStages[i].deps);
            std::string d;
            while (deps >> d)
            {
                const Entry& p = e[index(d)];
                if (p.status != "tamam" && p.status != "atlandi")
                    throw std::runtime_error("internal error: stage " + n + " started before its dependency " + d + " finished (" + p.status + ")");
            }
        }
        if (profTimers()) profSnap = timerTable(), profCpu0 = std::clock(), parSnap = parProf(), profMain0 = profThreadCpu(), profProc0 = profProcCpu();
        cpu0 = cpuSeconds();
        e[i].status = "calisiyor", e[i].t0 = std::chrono::steady_clock::now(), running = i;
        std::printf("[STAGE] %s begin\n", n.c_str());
        std::fflush(stdout); // the Windows CRT has no line buffering (_IOLBF = full): a crash must not lose the log
    }
    void end(const std::string& n, const std::string& info = "")
    {
        const int i = index(n);
        e[i].sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - e[i].t0).count();
        e[i].status = "tamam", e[i].note = info;
        if (running == i) running = -1;
        // cpu_s: CPU seconds of the process during the stage (all threads; cpu_s / wall ~ cores in use),
        // is_parcacigi: threads of the program's own parallel loops (cfg 'threads' / PM_THREADS; Gmsh has its own)
        std::printf("[STAGE] %s end %.3fs%s%s cpu_s=%.3f is_parcacigi=%d\n", n.c_str(), e[i].sec, info.empty() ? "" : " ", info.c_str(),
                    cpuSeconds() - cpu0, ompThreads());
        memMark("stage", n.c_str()); // PM_MEM / PM_DIAG only
        if (profTimers()) profEnd(n.c_str());
        std::fflush(stdout);
    }
    void skip(const std::string& n, const std::string& reason)
    {
        const int i = index(n);
        e[i].status = "atlandi", e[i].note = reason;
        std::printf("[STAGE] %s skip %s\n", n.c_str(), reason.c_str());
        std::fflush(stdout);
    }
    std::string current() const { return running < 0 ? std::string() : std::string(kStages[running].name); }
    // the stage that was running when an error occurred; later stages stay "bekliyor": never reported as complete
    std::string fail(const std::string& reason)
    {
        if (running < 0) return "";
        Entry& x = e[running];
        x.sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - x.t0).count();
        x.status = "basarisiz", x.note = reason;
        std::string one = reason;
        std::replace(one.begin(), one.end(), '\n', ' ');
        std::printf("[STAGE] %s fail %s\n", kStages[running].name, one.c_str());
        std::fflush(stdout);
        const std::string n = kStages[running].name;
        running = -1;
        return n;
    }
};

// ---------------------------------------------------------------------------------- surface mesh of Gmsh [2]
struct SurfMesh
{
    bl::Surface s;
    std::vector<std::size_t> tag;             // Gmsh node tag of every surface node
    std::unordered_map<std::size_t, int> id;  // Gmsh node tag -> surface node
};
static blm::V3 toB(const Vec3& v) { return {v.x, v.y, v.z}; }
static Vec3 toV(const blm::V3& v) { return {v.x, v.y, v.z}; }

static SurfMesh extractSurface(const std::vector<CadFace>& faces, const std::vector<char>& patchBL)
{
    SurfMesh m;
    std::vector<std::vector<std::size_t>> faceTris(faces.size()); // node tags of the triangles of every face
    size_t nTri = 0;
    for (size_t i = 0; i < faces.size(); ++i)
    {
        std::vector<std::size_t> et;
        pm::kern::store().getElementsByType(2, et, faceTris[i], faces[i].tag);
        nTri += faceTris[i].size() / 3;
    }
    m.id.reserve(nTri / 2 + 1024); // closed surface: about one node per two triangles
    m.tag.reserve(nTri / 2 + 1024), m.s.x.reserve(nTri / 2 + 1024), m.s.nodeDim.reserve(nTri / 2 + 1024), m.s.nodeTag.reserve(nTri / 2 + 1024);
    m.s.tri.reserve(nTri), m.s.triPatch.reserve(nTri), m.s.triFace.reserve(nTri), m.s.triBL.reserve(nTri);
    for (int dim = 0; dim <= 2; ++dim)
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        for (auto& [d, t] : ents)
        {
            std::vector<std::size_t> nt;
            std::vector<double> c, p;
            pm::kern::store().getNodes(nt, c, p, dim, t, false, false);
            for (size_t i = 0; i < nt.size(); ++i)
            {
                if (!m.id.try_emplace(nt[i], int(m.tag.size())).second) continue;
                m.tag.push_back(nt[i]);
                m.s.x.push_back({c[3 * i], c[3 * i + 1], c[3 * i + 2]});
                m.s.nodeDim.push_back(dim), m.s.nodeTag.push_back(t);
            }
        }
    }
    for (size_t fi = 0; fi < faces.size(); ++fi)
    {
        const CadFace& f = faces[fi];
        const std::vector<std::size_t>& en = faceTris[fi];
        for (size_t i = 0; i + 2 < en.size(); i += 3)
        {
            m.s.tri.push_back({m.id.at(en[i]), m.id.at(en[i + 1]), m.id.at(en[i + 2])});
            m.s.triPatch.push_back(f.patch), m.s.triFace.push_back(f.tag);
            m.s.triBL.push_back(f.patch >= 0 && f.patch < int(patchBL.size()) ? patchBL[f.patch] : 0);
        }
    }
    return m;
}

// ------------------------------------------------------------------ repair of degenerate surface triangles [2]
// Runs only when the REGIONS check found degenerate triangles and nothing else (see bl::repairDegenerateTriangles).
// The collapses are planned on the extracted surface and then applied to the Gmsh model mesh itself, because the TET
// stage meshes the core from the Gmsh triangles (generate(3)) and reads patches, CAD faces and curve edges back from
// the Gmsh entities; the surface is extracted again afterwards, so B.sm, the node classification and the Gmsh mesh
// are one and the same mesh.

// mesh edges (line elements) of every CAD curve as surface node pairs
static std::vector<bl::CurveEdge> surfaceCurveEdges(const SurfMesh& m)
{
    std::vector<bl::CurveEdge> r;
    pm::kern::vectorpair ents;
    pm::kern::geom().getEntities(ents, 1);
    for (auto& [d, t] : ents)
    {
        std::vector<std::size_t> et, en;
        pm::kern::store().getElementsByType(1, et, en, t);
        for (size_t i = 0; i + 1 < en.size(); i += 2)
        {
            const auto a = m.id.find(en[i]), b = m.id.find(en[i + 1]);
            if (a != m.id.end() && b != m.id.end()) r.push_back({a->second, b->second, t});
        }
    }
    return r;
}

// Applies the node merges (removed surface node, kept surface node) to the Gmsh mesh: in every curve / face whose
// elements use a removed node the node is replaced by the kept one and the elements that then repeat a node are
// dropped; the removed nodes are deleted from their entities.  Gmsh has no call that deletes single nodes, so every
// entity involved is snapshot, cleared (faces before curves: a curve mesh can only be cleared when no face mesh uses
// it; the volume has no mesh yet) and re-added with the same node and element tags in the same order.  Periodic
// entities are refused (their node correspondence would break).  Returns "" or the reason why nothing was changed.
static std::string applyMergesToGmsh(const SurfMesh& m, const std::vector<std::pair<int, int>>& merged)
{
    std::unordered_map<std::size_t, std::size_t> to; // removed tag -> kept tag (chains resolved)
    for (auto& [b, a] : merged) to[m.tag[size_t(b)]] = m.tag[size_t(a)];
    auto mapTag = [&](std::size_t t) {
        for (auto it = to.find(t); it != to.end(); it = to.find(t)) t = it->second;
        return t;
    };
    std::set<std::pair<int, int>> S; // entities whose mesh is rebuilt
    for (auto& [b, a] : merged)
    {
        const int d = m.s.nodeDim[size_t(b)], t = m.s.nodeTag[size_t(b)];
        // a CAD vertex (dim 0) is removed only by the micro-feature cleanup ([AUTO-SURF], v32): its point entity keeps
        // no node and no point element; the curves using its node are found below
        if (d != 0 && d != 1 && d != 2) return "a removed node is not classified on a CAD vertex, a curve or a face";
        S.insert({d, t});
        if (d == 1)
        {
            std::vector<int> up, down;
            pm::kern::geom().getAdjacencies(1, t, up, down);
            for (int f : up) S.insert({2, f});
        }
    }
    for (int dim = 1; dim <= 2; ++dim) // every curve / face with an element that uses a removed node
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        for (auto& [d, t] : ents)
        {
            std::vector<int> types;
            std::vector<std::vector<std::size_t>> et, en;
            pm::kern::store().getElements(types, et, en, d, t);
            for (auto& v : en)
                for (std::size_t n : v)
                    if (to.count(n)) S.insert({d, t});
        }
    }
    for (int dim = 1; dim <= 2; ++dim) // periodic entities (slave or master) are not touched
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        std::vector<int> tags, master;
        for (auto& e : ents) tags.push_back(e.second);
        pm::kern::store().getPeriodic(dim, tags, master);
        for (size_t i = 0; i < tags.size() && i < master.size(); ++i)
            if (master[i] != tags[i] && (S.count({dim, tags[i]}) || S.count({dim, master[i]})))
                return "a CAD entity involved is periodic (" + std::to_string(dim) + ", " + std::to_string(tags[i]) + ")";
    }
    struct Snap
    {
        int dim, tag;
        std::vector<std::size_t> nodes;
        std::vector<double> xyz, par;
        std::vector<int> types;
        std::vector<std::vector<std::size_t>> et, en;
    };
    std::vector<Snap> snaps;
    for (auto& [d, t] : S) // ordered by dimension: curves first
    {
        Snap s{d, t, {}, {}, {}, {}, {}, {}};
        pm::kern::store().getNodes(s.nodes, s.xyz, s.par, d, t, false, true);
        pm::kern::store().getElements(s.types, s.et, s.en, d, t);
        for (int ty : s.types)
            if (ty != 1 && ty != 2 && ty != 15) return "an entity involved has elements other than linear lines / triangles";
        snaps.push_back(std::move(s));
    }
    for (int dim : {2, 1, 0})
    {
        pm::kern::vectorpair c;
        for (auto& s : snaps)
            if (s.dim == dim) c.push_back({s.dim, s.tag});
        if (!c.empty()) pm::kern::store().clearMesh(c);
        for (auto& [d, t] : c)
        {
            std::vector<std::size_t> nt;
            std::vector<double> x, p;
            pm::kern::store().getNodes(nt, x, p, d, t, false, false);
            std::vector<int> ty;
            std::vector<std::vector<std::size_t>> et, en;
            pm::kern::store().getElements(ty, et, en, d, t);
            if (!nt.empty() || !ty.empty())
                throw std::runtime_error("surface repair: the Gmsh mesh of entity (" + std::to_string(d) + ", " + std::to_string(t) + ") could not be cleared");
        }
    }
    for (auto& s : snaps)
    {
        std::vector<std::size_t> nt;
        std::vector<double> x, p;
        const size_t np = s.par.size() == size_t(s.dim) * s.nodes.size() ? size_t(s.dim) : 0;
        for (size_t i = 0; i < s.nodes.size(); ++i)
        {
            if (to.count(s.nodes[i])) continue; // the removed node
            nt.push_back(s.nodes[i]);
            x.insert(x.end(), s.xyz.begin() + long(3 * i), s.xyz.begin() + long(3 * i + 3));
            p.insert(p.end(), s.par.begin() + long(np * i), s.par.begin() + long(np * i + np));
        }
        if (!nt.empty()) pm::kern::store().addNodes(s.dim, s.tag, nt, x, p);
        for (size_t k = 0; k < s.types.size(); ++k)
        {
            const size_t nv = s.et[k].empty() ? 0 : s.en[k].size() / s.et[k].size();
            std::vector<std::size_t> et, en;
            for (size_t e = 0; e < s.et[k].size(); ++e)
            {
                std::vector<std::size_t> q(s.en[k].begin() + long(nv * e), s.en[k].begin() + long(nv * e + nv));
                if (s.dim == 0 && to.count(q[0])) continue; // point element of a removed CAD vertex node
                for (auto& v : q) v = mapTag(v);
                bool rep = false;
                for (size_t i = 0; i < nv; ++i)
                    for (size_t j = i + 1; j < nv; ++j) rep = rep || q[i] == q[j];
                if (rep) continue; // collapsed: the two triangles on the edge, the line element of the edge
                et.push_back(s.et[k][e]), en.insert(en.end(), q.begin(), q.end());
            }
            if (!et.empty()) pm::kern::store().addElementsByType(s.tag, s.types[k], et, en);
        }
    }
    pm::kern::store().rebuildNodeCache(false);
    pm::kern::store().rebuildElementCache(false);
    return "";
}

// [AUTO-SURF] (v33.1) the cap options of the host: the curve distance from Gmsh (getClosestPoint on the CAD curve) and
// the CAD curves / faces with a periodic mesh (master or slave: their mesh must not change)
static bl::CapOptions gmshCapOptions(double minSize)
{
    bl::CapOptions o;
    o.maxDist = 1e-2 * minSize;
    o.closest = [](int C, const blm::V3& x, blm::V3& P, double& par) {
        std::vector<double> cl, pr;
        try { pm::kern::geom().getClosestPoint(1, C, {x.x, x.y, x.z}, cl, pr); }
        catch (...) { return false; }
        if (cl.size() != 3 || pr.size() != 1) return false;
        P = blm::V3{cl[0], cl[1], cl[2]}, par = pr[0];
        return true;
    };
    for (int dim = 1; dim <= 2; ++dim)
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        std::vector<int> tags, master;
        for (auto& e : ents) tags.push_back(e.second);
        pm::kern::store().getPeriodic(dim, tags, master);
        for (size_t i = 0; i < tags.size() && i < master.size(); ++i)
            if (master[i] != tags[i]) (dim == 1 ? o.periodicCurves : o.periodicFaces).insert({tags[i], master[i]});
    }
    return o;
}

// [AUTO-SURF] cap triangles (v33.1, bl::findCaps): the edge split of one cap in the Gmsh mesh. The apex c (a node of the
// cap's CAD face F1) moves onto the curve C of the cap's curve edge (a, b) at parameter u (xyz = the curve point), the
// line element (p, q) of C becomes (p, c) (same tag) + (c, q) (new tag), the cap is deleted from F1 and the triangle
// (p', q', d) across (a, b) in face F2 becomes (p', c, d) (same tag) + (c, q', d) (new tag), both in its own vertex
// order (orientation kept). C and every face on C are snapshot, cleared and re-added as in applyMergesToGmsh.
static std::string applyCapSplitToGmsh(std::size_t ta, std::size_t tb, std::size_t tc, std::size_t td, int C, int F1, int F2, double u,
                                       const double xyz[3])
{
    std::set<std::pair<int, int>> S{{1, C}, {2, F1}, {2, F2}};
    {
        std::vector<int> up, down;
        pm::kern::geom().getAdjacencies(1, C, up, down);
        for (int f : up) S.insert({2, f});
    }
    for (int dim = 1; dim <= 2; ++dim)
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        std::vector<int> tags, master;
        for (auto& e : ents) tags.push_back(e.second);
        pm::kern::store().getPeriodic(dim, tags, master);
        for (size_t i = 0; i < tags.size() && i < master.size(); ++i)
            if (master[i] != tags[i] && (S.count({dim, tags[i]}) || S.count({dim, master[i]})))
                return "a CAD entity involved is periodic (" + std::to_string(dim) + ", " + std::to_string(tags[i]) + ")";
    }
    struct Snap
    {
        int dim, tag;
        std::vector<std::size_t> nodes;
        std::vector<double> xyz, par;
        std::vector<int> types;
        std::vector<std::vector<std::size_t>> et, en;
    };
    std::vector<Snap> snaps;
    for (auto& [d, t] : S)
    {
        Snap s{d, t, {}, {}, {}, {}, {}, {}};
        pm::kern::store().getNodes(s.nodes, s.xyz, s.par, d, t, false, true);
        pm::kern::store().getElements(s.types, s.et, s.en, d, t);
        for (int ty : s.types)
            if (ty != 1 && ty != 2) return "an entity involved has elements other than linear lines / triangles";
        snaps.push_back(std::move(s));
    }
    // the elements to change must exist exactly once: line (a, b) in C, cap (a, b, c) in F1, (a, b, d) in F2
    auto has = [](const std::vector<std::size_t>& q, std::size_t v) { return std::find(q.begin(), q.end(), v) != q.end(); };
    int nLine = 0, nCap = 0, nOpp = 0;
    bool cInF1 = false;
    for (auto& s : snaps)
    {
        if (s.dim == 2 && s.tag == F1) cInF1 = has(s.nodes, tc);
        for (size_t k = 0; k < s.types.size(); ++k)
        {
            const size_t nv = s.types[k] == 1 ? 2 : 3;
            for (size_t e = 0; e < s.et[k].size(); ++e)
            {
                std::vector<std::size_t> q(s.en[k].begin() + long(nv * e), s.en[k].begin() + long(nv * e + nv));
                const bool ab = has(q, ta) && has(q, tb);
                if (!ab) continue;
                if (s.dim == 1 && s.tag == C && nv == 2) ++nLine;
                else if (s.dim == 2 && s.tag == F1 && has(q, tc)) ++nCap;
                else if (s.dim == 2 && s.tag == F2 && has(q, td)) ++nOpp;
                else return "the curve edge of the cap has another element";
            }
        }
    }
    if (nLine != 1 || nCap != 1 || nOpp != 1 || !cInF1) return "the cap's elements are not as expected";
    std::size_t nextTag = 0;
    pm::kern::store().getMaxElementTag(nextTag);
    for (int dim : {2, 1})
    {
        pm::kern::vectorpair c;
        for (auto& s : snaps)
            if (s.dim == dim) c.push_back({s.dim, s.tag});
        if (!c.empty()) pm::kern::store().clearMesh(c);
    }
    for (auto& s : snaps) // curves first (std::set order: dim 1 before dim 2)
    {
        std::vector<std::size_t> nt;
        std::vector<double> x, p;
        const size_t np = s.par.size() == size_t(s.dim) * s.nodes.size() ? size_t(s.dim) : 0;
        for (size_t i = 0; i < s.nodes.size(); ++i)
        {
            if (s.dim == 2 && s.nodes[i] == tc) continue; // c leaves F1
            nt.push_back(s.nodes[i]);
            x.insert(x.end(), s.xyz.begin() + long(3 * i), s.xyz.begin() + long(3 * i + 3));
            p.insert(p.end(), s.par.begin() + long(np * i), s.par.begin() + long(np * i + np));
        }
        if (s.dim == 1 && s.tag == C) // c joins C
        {
            nt.push_back(tc);
            x.insert(x.end(), xyz, xyz + 3);
            if (np == 1) p.push_back(u);
        }
        if (!nt.empty()) pm::kern::store().addNodes(s.dim, s.tag, nt, x, p);
        for (size_t k = 0; k < s.types.size(); ++k)
        {
            const size_t nv = s.types[k] == 1 ? 2 : 3;
            std::vector<std::size_t> et, en;
            for (size_t e = 0; e < s.et[k].size(); ++e)
            {
                std::vector<std::size_t> q(s.en[k].begin() + long(nv * e), s.en[k].begin() + long(nv * e + nv));
                const bool ab = has(q, ta) && has(q, tb);
                if (ab && s.dim == 2 && s.tag == F1 && has(q, tc)) continue; // the cap
                if (ab && ((s.dim == 1 && s.tag == C) || (s.dim == 2 && s.tag == F2)))
                {
                    // rotate to (p, q[, d]) with p -> q the element's own direction of the edge
                    if (nv == 3)
                        while (q[2] == ta || q[2] == tb) q = {q[2], q[0], q[1]};
                    std::vector<std::size_t> q1 = q, q2 = q;
                    q1[1] = tc, q2[0] = tc;
                    et.push_back(s.et[k][e]), en.insert(en.end(), q1.begin(), q1.end());
                    et.push_back(++nextTag), en.insert(en.end(), q2.begin(), q2.end());
                    continue;
                }
                et.push_back(s.et[k][e]), en.insert(en.end(), q.begin(), q.end());
            }
            if (!et.empty()) pm::kern::store().addElementsByType(s.tag, s.types[k], et, en);
        }
    }
    pm::kern::store().rebuildNodeCache(false);
    pm::kern::store().rebuildElementCache(false);
    return "";
}

// ----------------------------------------------------------------------------------------------- BL-first state
struct BlFirst
{
    bool active = false;       // layers are generated before the tets
    bl::Params par;
    SurfMesh sm;
    bl::SurfaceCheck check;
    bl::Result res;
    std::vector<bl::PatchSummary> summary;
    std::vector<char> patchBL; // per patch: selected for layers
    long nRepairCollapses = 0; // REGIONS: edges collapsed by the repair of degenerate surface triangles (0: surface untouched)
    long nMicroFeatures = 0;   // REGIONS: CAD micro edges + fins of the surface before any repair ([AUTO-SURF], v32)
    std::vector<int> standingNodes; // REGIONS (v33.1, surfaceCleanup first): nodes of the standing triangles left (BL diagnosis)
    std::vector<int> pinchNodes;    // REGIONS (v33.9): nodes of the point contacts (CAD pinch points) left without layers
    std::vector<std::pair<int, int>> splitEdges; // surface node pairs: wall edges that split a polygon around a sharp solid edge
    std::string recordFile;
    // filled after the tets: surface node of every tet-mesh vertex (-1: interior)
    std::vector<int> tmNode;
    int nLevels() const { return par.N; }
    Vec3 levelPos(int surfNode, int k) const
    {
        const int c = res.colOf[surfNode];
        return toV(c >= 0 ? res.col[c].pos[k] : res.core[surfNode]);
    }
    int nOf(int surfNode) const
    {
        if (surfNode < 0) return 0; // tet node that is not a node of the surface mesh (tmNode == -1): no column
        const int c = res.colOf[surfNode];
        return c >= 0 ? res.col[c].n : 0;
    }
};

static const char* blDurum(const bl::Column& c, int N)
{
    if (c.n == 0) return "sonlandirildi";
    if (c.n < N) return "sonlandirildi";
    for (int k = 0; k < c.n; ++k)
        if (c.h[k] < c.hReq[k] * (1 - 1e-12)) return "sikistirildi";
    return "tam";
}

// [BL] lines of the log: per-patch summary of the prism stage
static void printBlSummary(const BlFirst& B, const std::vector<Patch>& patches)
{
    const int N = B.par.N;
    for (auto& s : B.summary)
    {
        const std::string& name = patches[s.patch].name;
        int nMin = N, nMax = 0;
        for (int n = 0; n <= N; ++n)
            if (s.nodesByLayers[n]) nMin = std::min(nMin, n), nMax = std::max(nMax, n);
        std::printf("[BL] patch=%s n_istenen=%d n_min=%d n_max=%d h1_istenen=%.6g T_istenen=%.6g sikistirilan=%ld sonlandirilan=%ld\n", name.c_str(), N,
                    nMin, nMax, s.h1ReqMed, s.totalReqMed, s.nCompressed, s.nTerminated);
        std::printf("    %s: %ld columns on %ld wall triangles; local base size L_b min/median/max %.4g / %.4g / %.4g\n", name.c_str(), s.nNodes,
                    s.nTris, s.LbMin, s.LbMed, s.LbMax);
        std::printf("      requested (median over columns): first height %.5g, total %.5g;  achieved: first %.5g, total %.5g (path lengths)\n",
                    s.h1ReqMed, s.totalReqMed, s.h1Med, s.totalMed);
        std::printf("      achieved layers per column:");
        for (int n = N; n >= 0; --n) std::printf(" %d: %ld%s", n, s.nodesByLayers[n], n ? "," : "");
        std::printf(";  as requested %ld, compressed %ld, terminated %ld\n", s.nFull, s.nCompressed, s.nTerminated);
        std::printf("      wall triangles: %ld with all %d layers on their three columns, %ld touched by compression / termination\n", s.trisFull, N,
                    s.trisAffected);
        bool any = false;
        for (int i = 0; i < bl::kNumReasons; ++i)
            if (s.reasons[i])
            {
                std::printf("%s %s %ld", any ? "," : "      reasons (columns):", bl::reasonText(1u << i).c_str(), s.reasons[i]);
                any = true;
            }
        if (any) std::printf("\n");
        if (!s.dMedFace.empty() && s.trisFull > 0)
        {
            std::printf("      layer path lengths, median over the full wall triangles of the per-triangle median:");
            for (double d : s.dMedFace) std::printf(" %.6g", d);
            std::printf(";  growth (median of per-column ratios):");
            for (double g : s.growthMed) std::printf(" %.4f", g);
            std::printf("\n");
        }
        std::printf("      directions: %ld columns on edges / corners (several normal groups), %ld with the extra direction candidate, %ld at junctions with "
                    "other boundaries, %ld low-valence fans; smallest compatibility q %.3f; smallest wall-normal step %.4g\n",
                    s.nMultiGroup, s.nMostVisible, s.nJunction, s.nLowValence, s.qMin, s.minNormalProj);
    }
}

// BL record after the prism stage and before any tet exists (schema polyMesher.bl_kayit/1 of docs/bl_kayit_semasi.md,
// plus the block "ek" with the diagnostic values of the specification's sections 11.3, 16 and 18)
// formatted output into a string (the format engine of fprintf: vsnprintf - the same bytes)
struct RecOut
{
    std::string s;
    void pf(const char* fmt, ...)
    {
        char buf[512];
        va_list ap;
        va_start(ap, fmt);
        const int k = std::vsnprintf(buf, sizeof buf, fmt, ap);
        va_end(ap);
        if (k > 0 && k < int(sizeof buf)) s.append(buf, size_t(k));
        else if (k > 0)
        {
            std::string big(size_t(k) + 1, '\0');
            va_start(ap, fmt);
            std::vsnprintf(&big[0], big.size(), fmt, ap);
            va_end(ap);
            s.append(big.data(), size_t(k));
        }
    }
};

static void writeBlRecord(const BlFirst& B, const Config& cfg, const std::vector<Patch>& patches, const std::string& file, const std::string& geoSha)
{
    namespace fs = std::filesystem;
    if (fs::path(file).has_parent_path()) fs::create_directories(fs::path(file).parent_path());
    std::FILE* f = std::fopen(file.c_str(), "wb");
    if (!f) throw std::runtime_error("cannot write the BL record " + file);
    const int N = B.par.N;
    const auto& col = B.res.col;
    std::vector<int> used; // patches with layers, in patch order
    std::vector<int> slot(patches.size(), -1);
    for (size_t p = 0; p < patches.size(); ++p)
        if (B.patchBL[p]) slot[p] = int(used.size()), used.push_back(int(p));
    std::fprintf(f, "{\n \"sema\": \"polyMesher.bl_kayit/1\",\n \"asama\": \"BL_SONRASI_TET_ONCESI\",\n \"birim\": \"CAD\",\n \"olcek\": %.17g,\n", cfg.scale);
    std::fprintf(f, " \"girdi\": {\"geometri\": \"%s\", \"sha256\": \"%s\"},\n", jsonEscape(cfg.geometry).c_str(), geoSha.c_str());
    std::fprintf(f, " \"istek\": {\"n\": %d, \"r\": %.17g, \"mod\": \"%s\", \"A1\": ", N, B.par.growth, bl::modeName(B.par.mode));
    if (B.par.mode == bl::Mode::AspectRatio) std::fprintf(f, "%.17g", B.par.value); else std::fprintf(f, "null");
    std::fprintf(f, ", \"h1\": ");
    if (B.par.mode == bl::Mode::FirstHeight) std::fprintf(f, "%.17g", B.par.value); else std::fprintf(f, "null");
    std::fprintf(f, ", \"transition\": ");
    if (B.par.mode == bl::Mode::Transition) std::fprintf(f, "%.17g", B.par.value); else std::fprintf(f, "null");
    std::fprintf(f, "},\n \"yamalar\": [");
    for (size_t i = 0; i < used.size(); ++i) std::fprintf(f, "%s\"%s\"", i ? ", " : "", jsonEscape(patches[used[i]].name).c_str());
    std::fprintf(f, "],\n \"sutunlar\": {\n");
    // every array is formatted in chunks of columns into strings (in parallel), then written in chunk order: the same
    // bytes as formatting straight into the file
    auto arr = [&](const char* key, const std::function<void(const bl::Column&, RecOut&)>& one, bool last = false) {
        std::fprintf(f, "  \"%s\": [", key);
        const int64_t n = int64_t(col.size()), chunk = 4096, nCh = (n + chunk - 1) / chunk;
        std::vector<RecOut> out(size_t(std::max<int64_t>(nCh, 1)));
        {
            const long nl = long(std::min<int64_t>(n, 1L << 30));
            ParScope ps_(nl, 2 * chunk);
#pragma omp parallel for num_threads(ompThreadsFor(nl, 2 * chunk)) schedule(dynamic, 1)
            for (int64_t k = 0; k < nCh; ++k)
                for (int64_t i = k * chunk; i < std::min(n, (k + 1) * chunk); ++i)
                {
                    if (i) out[size_t(k)].s += ',';
                    if (i % 16 == 0) out[size_t(k)].s += "\n   ";
                    one(col[size_t(i)], out[size_t(k)]);
                }
        }
        bl::blProf().lap("record: format");
        for (auto& o : out) std::fwrite(o.s.data(), 1, o.s.size(), f);
        bl::blProf().lap("record: write");
        std::fprintf(f, "]%s\n", last ? "" : ",");
    };
    arr("yama", [&](const bl::Column& c, RecOut& o) { o.pf("%d", slot[c.patches[0]]); });
    arr("dugum", [&](const bl::Column& c, RecOut& o) { o.pf("%d", c.node); });
    arr("n", [&](const bl::Column& c, RecOut& o) { o.pf("%d", c.n); });
    arr("xyz", [&](const bl::Column& c, RecOut& o) {
        o.s += '[';
        for (int k = 0; k <= N; ++k)
        {
            if (k) o.s += ',';
            if (k <= c.n) o.pf("[%.12g,%.12g,%.12g]", c.pos[k].x, c.pos[k].y, c.pos[k].z);
            else o.s += "null";
        }
        o.s += ']';
    });
    arr("n_duvar", [&](const bl::Column& c, RecOut& o) { o.pf("[%.9g,%.9g,%.9g]", c.cand.d.x, c.cand.d.y, c.cand.d.z); });
    arr("h_istenen", [&](const bl::Column& c, RecOut& o) { o.pf("%.10g", c.hReq[0]); });
    arr("L_b", [&](const bl::Column& c, RecOut& o) { o.pf("%.10g", c.base.Lb); });
    arr("durum", [&](const bl::Column& c, RecOut& o) { o.pf("\"%s\"", blDurum(c, N)); });
    arr("neden", [&](const bl::Column& c, RecOut& o) {
        if (c.reasons) o.pf("\"%s\"", bl::reasonText(c.reasons).c_str());
        else o.s += "null";
    });
    arr("son_yuz", [&](const bl::Column&, RecOut& o) { o.s += "null"; }, true);
    std::fprintf(f, " },\n \"ek\": {\n");
    std::fprintf(f, "  \"aciklama\": \"n_duvar = bolum 16 adayi (yumusatma oncesi); yon = ilerleme yonu; yol_katsayisi = yol uzunlugu / yukseklik; "
                    "q = min(n_i . yon); D, c, T_kendi, T_karsi, s = bolum 18 kaydi (karsi yuz secilmediyse D = -1); uzunluklar CAD birimi\",\n");
    std::fprintf(f, "  \"parametreler\": {\"grup_acisi_derece\": %g, \"yon_yumusatma_gecisi\": %d, \"mesafe_duzeltmesi\": %s, \"sonlandirma_acisi_derece\": %g, "
                    "\"emniyet_payi_c\": %s, \"emniyet_payi_orani_Lb\": %g, \"alt_sinir_h\": %s, \"alt_sinir_orani\": %g, \"ilk_yuksekligi_koru\": %s, "
                    "\"rampa_egimi\": %g, \"yerel_duzenleme\": %s},\n",
                 B.par.groupAngleDeg, B.par.smoothIter, B.par.offsetCorrection ? "true" : "false", B.par.terminateAngleDeg,
                 B.par.gapClearance >= 0 ? std::to_string(B.par.gapClearance).c_str() : "null", B.par.gapClearanceRel,
                 B.par.heightFloor >= 0 ? std::to_string(B.par.heightFloor).c_str() : "null", B.par.heightFloorRel,
                 B.par.keepFirstHeight ? "true" : "false", B.par.rampSlope, B.par.regularise ? "true" : "false");
    arr("n_istenen", [&](const bl::Column&, RecOut& o) { o.pf("%d", N); });
    arr("m", [&](const bl::Column& c, RecOut& o) { o.pf("%d", c.base.m); });
    arr("komsu_yuz", [&](const bl::Column& c, RecOut& o) { o.pf("%d", c.base.nFaces); });
    arr("grup", [&](const bl::Column& c, RecOut& o) { o.pf("%d", c.cand.nGroups); });
    arr("yon", [&](const bl::Column& c, RecOut& o) { o.pf("[%.9g,%.9g,%.9g]", c.dir.x, c.dir.y, c.dir.z); });
    arr("q", [&](const bl::Column& c, RecOut& o) { o.pf("%.6g", c.q); });
    arr("yol_katsayisi", [&](const bl::Column& c, RecOut& o) { o.pf("%.9g", c.pathFactor); });
    arr("h_gerceklesen", [&](const bl::Column& c, RecOut& o) {
        o.s += '[';
        for (int k = 0; k < N; ++k) o.pf("%s%.10g", k ? "," : "", c.h[k]);
        o.s += ']';
    });
    arr("yol", [&](const bl::Column& c, RecOut& o) { // d_i, t_i, totals [11.3]
        const bl::ColumnMeasure m = bl::measure(c.pos, c.cand.d);
        o.s += "{\"d\":[";
        for (int k = 0; k < N; ++k) o.pf("%s%.10g", k ? "," : "", m.path[k]);
        o.s += "],\"t\":[";
        for (int k = 0; k < N; ++k) o.pf("%s%.10g", k ? "," : "", m.normal[k]);
        o.pf("],\"yol_toplami\":%.10g,\"uctan_uca\":%.10g,\"duvar_normali_toplami\":%.10g}", m.pathTotal, m.endToEnd, m.normalTotal);
    });
    arr("aralik", [&](const bl::Column& c, RecOut& o) {
        o.pf("{\"D\":%.8g,\"c\":%.8g,\"T_kendi\":%.8g,\"T_karsi\":%.8g,\"s\":%.8g,\"karsi_dugumler\":[%d,%d,%d]}", c.D, c.c, c.Tself, c.Topp, c.s,
                     c.oppNodes[0], c.oppNodes[1], c.oppNodes[2]);
    }, true);
    std::fprintf(f, " }\n}\n");
    closeWrittenOrThrow(f, file);
}

// VTK (legacy ASCII) of the prism layers: wedges for full prisms, the degenerate (transition) prisms as the cells
// that remain when collapsed column edges are merged (pyramid / tetrahedron)
static void writePrismVtk(const BlFirst& B, const std::string& file)
{
    const auto& S = B.sm.s;
    const int N = B.par.N;
    std::vector<Vec3> pts;
    std::vector<std::vector<int>> lev(B.res.col.size());
    for (size_t ci = 0; ci < B.res.col.size(); ++ci)
    {
        const auto& c = B.res.col[ci];
        for (int k = 0; k <= N; ++k)
        {
            if (k > 0 && k > c.n) lev[ci].push_back(lev[ci].back());
            else lev[ci].push_back(int(pts.size())), pts.push_back(toV(c.pos[k]));
        }
    }
    std::vector<std::vector<int>> cells;
    std::vector<int> type, layer, patch;
    for (size_t t = 0; t < S.tri.size(); ++t)
    {
        if (!S.triBL[t]) continue;
        const int c[3] = {B.res.colOf[S.tri[t][0]], B.res.colOf[S.tri[t][1]], B.res.colOf[S.tri[t][2]]};
        for (int k = 1; k <= N; ++k)
        {
            std::vector<int> col; // corners with a real edge
            for (int i = 0; i < 3; ++i)
                if (lev[c[i]][k] != lev[c[i]][k - 1]) col.push_back(i);
            if (col.empty()) continue;
            // inward-pointing orientation: bottom triangle reversed (stored counter-clockwise seen from outside)
            const int lo[3] = {lev[c[0]][k - 1], lev[c[2]][k - 1], lev[c[1]][k - 1]}, up[3] = {lev[c[0]][k], lev[c[2]][k], lev[c[1]][k]};
            if (col.size() == 3) cells.push_back({lo[0], lo[1], lo[2], up[0], up[1], up[2]}), type.push_back(13);
            else if (col.size() == 2)
            {
                // pyramid: quad on the two real column edges, apex = collapsed corner
                const int a = col[0] == 0 ? 0 : 0, dummy = a;
                (void)dummy;
                int idx[3] = {0, 2, 1}; // lo/up order uses nodes (0, 2, 1)
                int pos[3];
                for (int i = 0; i < 3; ++i) pos[idx[i]] = i;
                const int i0 = pos[col[0]], i1 = pos[col[1]], ia = 3 - i0 - i1;
                cells.push_back({lo[i0], lo[i1], up[i1], up[i0], lo[ia]}), type.push_back(14);
            }
            else
            {
                int idx[3] = {0, 2, 1}, pos[3];
                for (int i = 0; i < 3; ++i) pos[idx[i]] = i;
                cells.push_back({lo[0], lo[1], lo[2], up[pos[col[0]]]}), type.push_back(10);
            }
            layer.push_back(k), patch.push_back(S.triPatch[t]);
        }
    }
    std::FILE* f = std::fopen(file.c_str(), "wb");
    if (!f) throw std::runtime_error("cannot write " + file);
    std::fprintf(f, "# vtk DataFile Version 3.0\npolyMesher boundary-layer prisms (before the core tet mesh)\nASCII\nDATASET UNSTRUCTURED_GRID\nPOINTS %zu double\n",
                 pts.size());
    for (auto& p : pts) std::fprintf(f, "%.10g %.10g %.10g\n", p.x, p.y, p.z);
    size_t tot = 0;
    for (auto& c : cells) tot += c.size() + 1;
    std::fprintf(f, "CELLS %zu %zu\n", cells.size(), tot);
    for (auto& c : cells)
    {
        std::fprintf(f, "%zu", c.size());
        for (int v : c) std::fprintf(f, " %d", v);
        std::fputc('\n', f);
    }
    std::fprintf(f, "CELL_TYPES %zu\n", cells.size());
    for (int t : type) std::fprintf(f, "%d\n", t);
    std::fprintf(f, "CELL_DATA %zu\nSCALARS layer int 1\nLOOKUP_TABLE default\n", cells.size());
    for (int v : layer) std::fprintf(f, "%d\n", v);
    std::fprintf(f, "SCALARS patch int 1\nLOOKUP_TABLE default\n");
    for (int v : patch) std::fprintf(f, "%d\n", v);
    closeWrittenOrThrow(f, file);
}
static void writeTetVtk(const TetMesh& tm, const std::string& file)
{
    std::FILE* f = std::fopen(file.c_str(), "wb");
    if (!f) throw std::runtime_error("cannot write " + file);
    std::fprintf(f, "# vtk DataFile Version 3.0\npolyMesher core tetrahedra\nASCII\nDATASET UNSTRUCTURED_GRID\nPOINTS %zu double\n", tm.pts.size());
    for (auto& p : tm.pts) std::fprintf(f, "%.10g %.10g %.10g\n", p.x, p.y, p.z);
    std::fprintf(f, "CELLS %zu %zu\n", tm.tets.size(), tm.tets.size() * 5);
    for (auto& t : tm.tets) std::fprintf(f, "4 %d %d %d %d\n", t[0], t[1], t[2], t[3]);
    std::fprintf(f, "CELL_TYPES %zu\n", tm.tets.size());
    for (size_t i = 0; i < tm.tets.size(); ++i) std::fputs("10\n", f);
    closeWrittenOrThrow(f, file);
}

// ------------------------------------------------------------------------------------------ BL / core join [6]
// Entity of the surface triangulation a boundary point of the dual stands for: a triangle (its centre), a feature
// edge (its middle) or a node.  The BL repeats every such point on every layer level.
struct BlEntity
{
    int type = 0;                // 0 triangle, 1 edge, 2 node
    int nd[3] = {-1, -1, -1};    // surface nodes
    int nNodes = 0;
    int nmax = 0;                // layers above the wall at this point (max over its nodes)
    Vec3 delta;                  // wall-level offset onto the CAD (applied on every level)
    int sideFace = -1;           // junction edge: CAD face of the neighbouring boundary (levels >= 1 are projected onto it)
    double guard = 0;            // largest accepted projection distance
    std::vector<int> lev;        // point id per level 0..N (levels >= nmax: the top point of the core dual)
};
// result of blSplitWarpedPolygons
struct BlWarpSplit
{
    long nFaces = 0, nPieces = 0, nLeft = 0; // polygons cut, their pieces, pieces still below the limit
};
struct BlJoin
{
    std::vector<int> entOf;         // per dual point: entity index or -1
    std::vector<BlEntity> ent;
    // result of the join
    std::vector<int> cellLayer;     // per cell: 0 core, k = layer k counted from the wall
    std::vector<int> cellColumn;    // per cell: stack index (-1 core)
    struct Stack
    {
        int patch = -1, nLayers = 0, wallFaceKey = -1, firstCell = -1;
        int coreCell = -1;     // core cell on the other side of the top (cap) face
        std::vector<int> ents; // entities of the polygon corners, in face order
        std::vector<int> wallPts; // points of the wall polygon (level 0)
        int node = -1;         // surface node the polygon belongs to (common node of its entities)
    };
    std::vector<Stack> stacks;      // one per boundary polygon of the core that carries layers
    long nBlCells = 0, nTransitionCells = 0, nInterfaceFaces = 0, nSideBoundaryFaces = 0, nWallFacesNoLayers = 0;
    std::vector<char> fixedPts;     // points of the layer structure (protected in the quality optimiser)
    // positions right after the join of the points that are read later: the entity level points and the points of
    // the wall polygons (stored only for these: memory, 4 bytes per mesh point + 24 per stored point instead of 24
    // per mesh point)
    struct SubsetPos
    {
        std::vector<int> slot; // per mesh point: index into pos (-1: not stored)
        std::vector<Vec3> pos;
        Vec3& operator[](int p) { return pos[size_t(slot[size_t(p)])]; }
        const Vec3& operator[](int p) const { return pos[size_t(slot[size_t(p)])]; }
        void add(int p, const Vec3& x)
        {
            if (p >= 0 && slot[size_t(p)] < 0) slot[size_t(p)] = int(pos.size()), pos.push_back(x);
        }
        // the points keep their stored position through a renumbering (newId[old] = new id, -1: gone)
        void remap(const std::vector<int>& newId, size_t nNew)
        {
            std::vector<int> o(nNew, -1);
            for (size_t p = 0; p < newId.size() && p < slot.size(); ++p)
                if (newId[p] >= 0) o[size_t(newId[p])] = slot[p];
            slot.swap(o);
        }
    };
    SubsetPos startPos;
    BlWarpSplit warpSplit;          // columns cut on warped wall polygons (layerWarpSplit)
    long nRepairedColumns = 0;      // point columns compressed by the local repair after the join
};

static Vec3 blEntityPoint(const BlFirst& B, const BlEntity& e, int k, const Projector& project)
{
    Vec3 p;
    for (int i = 0; i < e.nNodes; ++i) p = p + B.levelPos(e.nd[i], k);
    p = (1.0 / e.nNodes) * p;
    if (e.type == 2) return p;
    if (e.type == 1 && e.sideFace >= 0 && k > 0)
    {
        // the wall-level offset first, as on every other entity, then back onto the neighbouring boundary: without it
        // only the wall point left the chord, and where the chord height of the edge exceeds h_1 the first levels
        // lay behind the wall (nose of an aircraft at the symmetry plane: chord height 0.010, h_1 0.005)
        p = p + e.delta;
        Vec3 q = p;
        if (project && project(2, e.sideFace, q) && mag(q - p) < e.guard) p = q;
        return p;
    }
    return p + e.delta;
}

// After buildDual: identify the dual points that belong to the layer structure, give the raised ones their final
// position (level N of their entity) and remember the entities.  cadSurf / cadCurve: the CAD classification of the
// surface triangles / edges saved before it was masked for buildDual.
static BlJoin blPrepareJoin(const BlFirst& B, const TetMesh& tm, DualOut& d, const std::unordered_map<Tri, std::pair<int, int>, TriHash>& triInfo0,
                            const std::unordered_map<uint64_t, int>& edgeCurve0, const Projector& project)
{
    ScopedTimer timer_("BL join: entities of the core boundary");
    ProfMarks pmkT("blPrepareJoin");
    BlJoin J;
    const int N = B.par.N;
    J.entOf.assign(d.pts.size(), -1);
    (void)tm;
    auto sn = [&](int tmV) { return B.tmNode[tmV]; };
    // boundary triangles of the core.  In parallel: the surface information of every triangle and the feature edges
    // (index in d.featMid) among its edges; then the serial pass in triangle order (CAD projections, entity order)
    const int nBt = int(d.btri.size()), nFeat = int(d.featMid.size());
    std::vector<std::pair<uint64_t, int>> featSorted(size_t(nFeat), {0, 0});
    for (int k = 0; k < nFeat; ++k) featSorted[size_t(k)] = {d.featMid[size_t(k)].first, k};
    std::sort(featSorted.begin(), featSorted.end());
    std::vector<int> triPatch(size_t(nBt), -1), triSurf(size_t(nBt), -1), triFeat(size_t(nBt) * 3, -1);
    {
        ParScope ps(nBt, 5000);
#pragma omp parallel for num_threads(ompThreadsFor(nBt, 5000)) schedule(static)
        for (int i = 0; i < nBt; ++i)
        {
            const auto& t = d.btri[size_t(i)];
            const auto it = triInfo0.find(sortedTri(t[0], t[1], t[2]));
            if (it == triInfo0.end()) continue; // thrown in the serial pass
            triPatch[size_t(i)] = it->second.first, triSurf[size_t(i)] = it->second.second;
            for (int e = 0; e < 3; ++e)
            {
                const uint64_t key = edgeKey(t[e], t[(e + 1) % 3]);
                auto f = std::lower_bound(featSorted.begin(), featSorted.end(), std::make_pair(key, -1));
                if (f != featSorted.end() && f->first == key) triFeat[size_t(i) * 3 + size_t(e)] = f->second;
            }
        }
    }
    std::vector<std::vector<int>> featTris(static_cast<size_t>(nFeat)); // boundary triangles of every feature edge (BL: i, other: -1 - i)
    for (int i = 0; i < nBt; ++i)
    {
        const auto& t = d.btri[size_t(i)];
        if (triPatch[size_t(i)] < 0) throw std::runtime_error("internal error: core boundary triangle without surface information");
        const bool isBL = B.patchBL[triPatch[size_t(i)]];
        for (int e = 0; e < 3; ++e)
            if (triFeat[size_t(i) * 3 + size_t(e)] >= 0) featTris[size_t(triFeat[size_t(i) * 3 + size_t(e)])].push_back(isBL ? i : -1 - i);
        if (!isBL) continue;
        BlEntity en;
        en.type = 0, en.nNodes = 3;
        for (int k = 0; k < 3; ++k)
        {
            en.nd[k] = sn(t[k]);
            if (en.nd[k] < 0) throw std::runtime_error("internal error: boundary triangle node without a surface node");
            en.nmax = std::max(en.nmax, B.nOf(en.nd[k]));
        }
        if (en.nmax == 0) continue; // not raised: an ordinary wall point of the core dual (already projected onto the CAD)
        const Vec3 a = B.levelPos(en.nd[0], 0), b = B.levelPos(en.nd[1], 0), c = B.levelPos(en.nd[2], 0);
        const Vec3 cen = (1.0 / 3.0) * (a + b + c);
        Vec3 q = cen;
        if (project && project(2, triSurf[size_t(i)], q) && mag(q - cen) < 0.5 * std::sqrt(0.5 * mag(cross(b - a, c - a)))) en.delta = q - cen;
        J.entOf[d.nTet + i] = int(J.ent.size());
        J.ent.push_back(en);
    }
    std::vector<int>().swap(triFeat);
    pmkT.mark("ucgen varliklari");
    for (int fi = 0; fi < nFeat; ++fi)
    {
        const uint64_t key = d.featMid[size_t(fi)].first;
        const int pt = d.featMid[size_t(fi)].second;
        const int a = int(key >> 32), b = int(key & 0xffffffffu);
        // triangles listed under the first index of the key (a key may be listed twice: the same triangles)
        const int ci = std::lower_bound(featSorted.begin(), featSorted.end(), std::make_pair(key, -1))->second;
        const auto& adj = featTris[size_t(ci)];
        if (adj.empty()) throw std::runtime_error("internal error: feature edge without boundary triangles");
        int nBL = 0, other = -1;
        for (int t : adj)
            if (t >= 0) ++nBL;
            else other = -1 - t;
        if (!nBL) continue;
        BlEntity en;
        en.type = 1, en.nNodes = 2, en.nd[0] = sn(a), en.nd[1] = sn(b);
        if (en.nd[0] < 0 || en.nd[1] < 0) throw std::runtime_error("internal error: boundary feature edge node without a surface node");
        en.nmax = std::max(B.nOf(en.nd[0]), B.nOf(en.nd[1]));
        if (en.nmax == 0) continue;
        const Vec3 pa = B.levelPos(en.nd[0], 0), pb = B.levelPos(en.nd[1], 0), m = 0.5 * (pa + pb);
        en.guard = 0.25 * mag(pa - pb);
        Vec3 q = m;
        const auto ec = edgeCurve0.find(key);
        if (ec != edgeCurve0.end())
        {
            if (project && project(1, ec->second, q) && mag(q - m) < en.guard) en.delta = q - m;
        }
        else if (nBL == 2)
        {
            const auto& t = d.btri[adj[0] >= 0 ? adj[0] : adj[1]];
            const int surf = triInfo0.at(sortedTri(t[0], t[1], t[2])).second;
            if (project && project(2, surf, q) && mag(q - m) < en.guard) en.delta = q - m;
        }
        if (other >= 0)
        {
            const auto& t = d.btri[other];
            en.sideFace = triInfo0.at(sortedTri(t[0], t[1], t[2])).second;
        }
        J.entOf[pt] = int(J.ent.size());
        J.ent.push_back(en);
    }
    for (int v = 0; v < int(d.vertexPt.size()); ++v)
    {
        if (d.vertexPt[v] < 0 || sn(v) < 0 || B.res.colOf[sn(v)] < 0 || B.nOf(sn(v)) == 0) continue;
        BlEntity en;
        en.type = 2, en.nNodes = 1, en.nd[0] = sn(v), en.nmax = B.nOf(sn(v));
        J.entOf[d.vertexPt[v]] = int(J.ent.size());
        J.ent.push_back(en);
    }
    pmkT.mark("kenar + kose varliklari");
    // the raised points of the core dual sit on level N of their entity
    for (size_t p = 0; p < J.entOf.size(); ++p)
        if (J.entOf[p] >= 0) d.pts[p] = blEntityPoint(B, J.ent[J.entOf[p]], N, project);
    pmkT.mark("ust noktalar");
    return J;
}

// ---- warped wall polygons under thin layers (layerWarpSplit)
// A layer cell is the volume between two copies of a wall polygon, h apart along the column directions.  On a curved wall
// the polygon is not planar (warp w: millimetres at a leading edge) and the column directions turn over it, so the
// thickness seen along the mean normal varies by dt / t ~ theta^2 / 2.  The volume centroid is weighted with that
// thickness, the face centres are not: the centroid moves by ~ w dt / t along the normal, and once this exceeds h / 2 it
// lies outside the cell (negative face pyramid), however smooth the mesh is.  No point motion that keeps h_1 can repair
// it; a smaller polygon can.  In the same way a small difference of the thickness profile between two layers moves their
// centroids apart along the wall, by a fraction of the polygon size, and the face between them becomes non-orthogonal.  Such a column is cut along diagonals of its polygon, from the wall to the core: all its
// layers are kept, no point is added and the neighbouring columns do not change.

struct BlColumnMargin
{
    double centroid = 1; // smallest distance of the cell centroid to the two layer faces / half the cell thickness (< 0: outside)
    double ortho = 1;    // smallest cos(non-orthogonality) of the faces between two layers, 0 at the limit and 1 at 0 degrees
    double worst() const { return std::min(centroid, ortho); }
};
// The layer cells of a column.  level(k): points of the polygon at level k; cosMax: cosine of the non-orthogonality limit
template <class Level>
static BlColumnMargin blColumnMargin(const Level& level, int n, double cosMax, std::vector<Vec3>& P, std::vector<int>& id)
{
    BlColumnMargin worst;
    Vec3 cenBelow;
    for (int k = 1; k <= n; ++k)
    {
        P.clear();
        level(k - 1, P);
        const int m = int(P.size());
        level(k, P);
        std::array<Vec3, 2> C, S;
        Vec3 est;
        for (int side = 0; side < 2; ++side) // the layer faces, both with the orientation of the polygon
        {
            id.resize(size_t(m));
            for (int i = 0; i < m; ++i) id[size_t(i)] = side * m + i;
            faceGeom(P, id, C[size_t(side)], S[size_t(side)]);
            est = est + C[size_t(side)];
        }
        std::vector<std::pair<Vec3, Vec3>> lateral(static_cast<size_t>(m));
        for (int i = 0; i < m; ++i)
        {
            const int j = (i + 1) % m;
            id.assign({i, j, m + j, m + i});
            faceGeom(P, id, lateral[size_t(i)].first, lateral[size_t(i)].second);
            est = est + lateral[size_t(i)].first;
        }
        est = (1.0 / (m + 2)) * est;
        double vol = 0;
        Vec3 cen;
        auto add = [&](const Vec3& c, const Vec3& a) {
            const double pv = dot(a, c - est) / 3.0;
            vol += pv, cen = cen + pv * (0.75 * c + 0.25 * est);
        };
        // the polygon of a boundary face is oriented out of the core, i.e. from the last level towards the wall
        add(C[0], S[0]), add(C[1], -1.0 * S[1]);
        for (auto& l : lateral) add(l.first, -1.0 * l.second);
        if (!(vol > 0)) { worst.centroid = -1; return worst; }
        cen = (1.0 / vol) * cen;
        const double a0 = mag(S[0]), a1 = mag(S[1]), half = vol / (a0 + a1);
        if (!(a0 > 0) || !(a1 > 0)) { worst.centroid = -1; return worst; }
        const double here = std::min(dot(S[0], C[0] - cen) / a0, dot(S[1], cen - C[1]) / a1) / half;
        worst.centroid = std::min(worst.centroid, std::max(-1.0, here));
        double cosNow = 1;
        if (k > 1)
        {
            const Vec3 d = cenBelow - cen; // S points towards the wall
            const double l = mag(d) * a0;
            cosNow = l > 0 ? dot(d, S[0]) / l : -1.0;
            worst.ortho = std::min(worst.ortho, (cosNow - cosMax) / (1 - cosMax));
        }
        cenBelow = cen;
        if (k > 1 && here > 0.5 && cosNow > 0.9) break; // the layers above are thicker: the shifts do not grow with them
    }
    return worst;
}

// how compact a planar-like piece is: smallest cosine between an edge normal and the direction centre -> edge midpoint
static double blPieceShape(const std::vector<Vec3>& P)
{
    std::vector<int> id(P.size());
    std::iota(id.begin(), id.end(), 0);
    Vec3 C, S;
    faceGeom(P, id, C, S);
    if (!(mag(S) > 0)) return -1;
    double w = 1;
    for (size_t i = 0; i < P.size(); ++i)
    {
        const Vec3 &a = P[i], &b = P[(i + 1) % P.size()];
        const Vec3 nrm = cross(b - a, S), d = 0.5 * (a + b) - C;
        const double l = mag(nrm) * mag(d);
        w = std::min(w, l > 0 ? dot(nrm, d) / l : -1.0);
    }
    return w;
}

// Cuts the layer-carrying boundary polygons of the core dual 'base' whose thin layer cells would not contain their
// centroid, or whose layer faces would be beyond the non-orthogonality limit for the same reason.  Runs after the level points of the entities exist and before the stacks are built.
static BlWarpSplit blSplitWarpedPolygons(const BlFirst& B, PolyMesh& base, const BlJoin& J, const std::vector<Vec3>& pts, double maxNonOrtho)
{
    constexpr double minMargin = 0.1;
    const double cosMax = std::cos(maxNonOrtho * M_PI / 180);
    BlWarpSplit out;
    const int nI = base.nInternal(), nF = int(base.faces.size()), nB = nF - nI;
    const std::vector<int> fp = facePatchIds(base);
    std::vector<std::vector<std::vector<int>>> cut(static_cast<size_t>(nB)); // pieces of a polygon (empty: not cut)
    long nLeft = 0;
    {
        ParScope ps(nB, 2000);
#pragma omp parallel for num_threads(ompThreadsFor(nB, 2000)) schedule(dynamic, 256) reduction(+ : nLeft)
        for (int b = 0; b < nB; ++b)
        {
            const int f = nI + b;
            const FaceView v = base.faces[size_t(f)];
            if (!B.patchBL[size_t(fp[size_t(f)])] || v.size() < 4) continue;
            int n = -1;
            bool uniform = true; // every corner has its own point on every level (no collapsed edge, same layer count)
            for (int p : v)
            {
                const int e = p < int(J.entOf.size()) ? J.entOf[size_t(p)] : -1;
                if (e < 0 || J.ent[size_t(e)].lev.empty() || J.ent[size_t(e)].lev[0] < 0) { uniform = false; break; }
                if (n < 0) n = J.ent[size_t(e)].nmax;
                uniform = uniform && J.ent[size_t(e)].nmax == n;
            }
            if (!uniform || n < 1) continue;
            std::vector<Vec3> P;
            std::vector<int> id;
            auto margin = [&](const std::vector<int>& poly) {
                return blColumnMargin([&](int k, std::vector<Vec3>& q) {
                    for (int p : poly) q.push_back(pts[size_t(J.ent[size_t(J.entOf[size_t(p)])].lev[size_t(k)])]);
                }, n, cosMax, P, id);
            };
            auto wall = [&](const std::vector<int>& poly) {
                std::vector<Vec3> q;
                for (int p : poly) q.push_back(pts[size_t(J.ent[size_t(J.entOf[size_t(p)])].lev[0])]);
                return q;
            };
            std::vector<std::vector<int>> todo{std::vector<int>(v.begin(), v.end())}, done;
            const BlColumnMargin whole = margin(todo[0]);
            long left = 0;
            while (!todo.empty())
            {
                const std::vector<int> poly = std::move(todo.back());
                todo.pop_back();
                const double m0 = margin(poly).worst();
                const int m = int(poly.size());
                if (m0 >= minMargin) { done.push_back(poly); continue; }
                double best = -1e30;
                std::vector<int> b1, b2;
                for (int i = 0; i < m; ++i)
                    for (int j = i + 2; j < m; ++j)
                    {
                        if (i == 0 && j == m - 1) continue;
                        std::vector<int> p1(poly.begin() + i, poly.begin() + j + 1), p2(poly.begin() + j, poly.end());
                        p2.insert(p2.end(), poly.begin(), poly.begin() + i + 1);
                        const double shape = std::min(blPieceShape(wall(p1)), blPieceShape(wall(p2)));
                        if (!(shape > 0.1)) continue; // sliver, or a diagonal outside a concave polygon
                        const double mm = std::min(margin(p1).worst(), margin(p2).worst());
                        // first the validity (up to the limit), then the shape
                        const double score = shape + 2 * std::min(mm, minMargin);
                        if (score > best && mm > m0) best = score, b1 = p1, b2 = p2;
                    }
                if (b1.empty()) { done.push_back(poly), ++left; continue; }
                todo.push_back(std::move(b2)), todo.push_back(std::move(b1));
            }
            nLeft += left;
            // a leaning column (sharp edge) stays non-orthogonal however small its polygon is: then it is not cut
            if (left && whole.centroid >= minMargin) continue;
            if (done.size() > 1) cut[size_t(b)] = std::move(done);
        }
    }
    out.nLeft = nLeft;
    for (auto& c : cut)
        if (!c.empty()) ++out.nFaces, out.nPieces += long(c.size());
    if (!out.nFaces) return out;
    FaceList faces;
    std::vector<int> owner(base.owner.begin(), base.owner.begin() + nI);
    faces.reserve(size_t(nF + out.nPieces - out.nFaces), base.faces.nodeCount() + size_t(2 * (out.nPieces - out.nFaces)));
    for (int f = 0; f < nI; ++f) faces.push_back(base.faces[size_t(f)]);
    std::vector<int> newStart(static_cast<size_t>(nB) + 1); // new index of the first piece of every boundary face
    for (int b = 0; b < nB; ++b)
    {
        const int f = nI + b;
        newStart[size_t(b)] = int(faces.size());
        if (cut[size_t(b)].empty()) faces.push_back(base.faces[size_t(f)]), owner.push_back(base.owner[size_t(f)]);
        for (auto& c : cut[size_t(b)]) faces.push_back(c), owner.push_back(base.owner[size_t(f)]);
    }
    newStart[size_t(nB)] = int(faces.size());
    for (auto& p : base.patches)
    {
        const int e = p.start + p.size;
        p.start = newStart[size_t(p.start - nI)], p.size = newStart[size_t(e - nI)] - p.start;
    }
    base.faces.swap(faces), base.owner.swap(owner);
    return out;
}

// Stack the polygonal prism layers under the boundary polygons of the core dual.  'base' is the finished core
// (its boundary points are those of the dual: the raised ones are the BL top).  Returns the joined mesh.
// base: its points are taken over (moved; the caller discards 'base' afterwards), its faces only read.
static PolyMesh blJoin(const BlFirst& B, PolyMesh& base, BlJoin& J, const Projector& project, bool warpSplit, double maxNonOrtho)
{
    ScopedTimer timer_("BL join: polygonal prism layers");
    ProfMarks pmkT("blJoin");
    const int N = B.par.N, nI = base.nInternal(), nBasePts = int(base.pts.size());
    std::vector<Vec3> pts = std::move(base.pts);
    // level points of the entities
    for (auto& e : J.ent) e.lev.assign(N + 1, -1);
    std::vector<int> entTop(J.ent.size(), -1);
    for (size_t p = 0; p < J.entOf.size(); ++p)
        if (J.entOf[p] >= 0) entTop[J.entOf[p]] = int(p);
    {
        // new points in entity order, levels nmax-1 .. 0 (ids by prefix sums); computed in parallel except those of the
        // entities projected onto a CAD face (the CAD is queried from one thread only)
        const int nE = int(J.ent.size());
        std::vector<int> first(size_t(nE) + 1, int(pts.size()));
        for (int i = 0; i < nE; ++i) first[size_t(i) + 1] = first[size_t(i)] + (entTop[size_t(i)] < 0 ? 0 : std::max(0, std::min(J.ent[size_t(i)].nmax, N + 1)));
        pts.resize(size_t(first[size_t(nE)]));
        auto projected = [&](const BlEntity& e) { return e.type == 1 && e.sideFace >= 0; };
        auto levels = [&](int i) {
            BlEntity& e = J.ent[size_t(i)];
            int id = first[size_t(i)];
            for (int k = N; k >= 0; --k)
            {
                if (k >= e.nmax) e.lev[k] = entTop[size_t(i)];
                else e.lev[k] = id, pts[size_t(id)] = blEntityPoint(B, e, k, project), ++id;
            }
        };
        {
            ParScope ps(nE, 5000);
#pragma omp parallel for num_threads(ompThreadsFor(nE, 5000)) schedule(static)
            for (int i = 0; i < nE; ++i)
                if (entTop[size_t(i)] >= 0 && !projected(J.ent[size_t(i)])) levels(i);
        }
        for (int i = 0; i < nE; ++i)
            if (entTop[size_t(i)] >= 0 && projected(J.ent[size_t(i)])) levels(i);
    }
    pmkT.mark("seviye noktalari");
    if (warpSplit)
    {
        J.warpSplit = blSplitWarpedPolygons(B, base, J, pts, maxNonOrtho);
        pmkT.mark("bombeli duvar cokgenleri");
    }
    const int nF = int(base.faces.size());
    const std::vector<int> fp = facePatchIds(base);
    const std::vector<int64_t>& bs = base.faces.starts();
    const std::vector<int>& bn = base.faces.nodes();
    // The boundary polygons are processed in parallel with the result of the serial loop over them (faces in polygon
    // order; a layer side face is created by the first polygon producing it and gets the cell of the second one).
    // Polygon edges: occurrence o = position of the edge's first node in the boundary part of the face node array
    // (= the order of the serial loop), grouped by edge (rows of the smaller node, each sorted by (larger node, o)):
    // every edge sees all the polygons using it, in loop order.
    const int nB = nF - nI, nOcc = int(bs[nF] - bs[nI]); // boundary face vertices (below 2^31)
    const int64_t o0 = bs[nI];                            // (64-bit offset of the first boundary face, v33.3)
    std::vector<int> occFace(static_cast<size_t>(nOcc)), nLay(size_t(nB), 0); // face of an occurrence; layers of a polygon (0: none)
    {
        ParScope ps(nB, 2000);
#pragma omp parallel for num_threads(ompThreadsFor(nB, 2000)) schedule(static)
        for (int b = 0; b < nB; ++b)
        {
            const int f = nI + b;
            for (int o = int(bs[f] - o0); o < int(bs[f + 1] - o0); ++o) occFace[size_t(o)] = f;
            int n = 0;
            if (B.patchBL[fp[f]])
                for (int p : base.faces[f])
                    if (p < int(J.entOf.size()) && J.entOf[p] >= 0) n = std::max(n, J.ent[J.entOf[p]].nmax);
            nLay[size_t(b)] = n;
        }
    }
    auto occEdge = [&](int o, int& p, int& q) { // nodes of the polygon edge starting at occurrence o
        const int f = occFace[size_t(o)];
        const int64_t g = o0 + o;
        p = bn[size_t(g)], q = bn[size_t(g + 1 < bs[f + 1] ? g + 1 : bs[f])];
    };
    std::vector<int> oStart, oList, gB(static_cast<size_t>(nOcc)), gE(static_cast<size_t>(nOcc)); // group [gB, gE) of oList of every occurrence
    itemRows(nBasePts, nOcc, oStart, oList, [&](int o) {
        int p, q;
        occEdge(o, p, q);
        return std::min(p, q);
    });
    {
        const int nTh = ompThreadsFor(nOcc, 20000), nCh = nTh > 1 ? 16 * nTh : 1;
        const std::vector<int> rb = rowChunks(oStart, nBasePts, nCh);
        ParScope ps(nOcc, 20000);
        forChunks(nCh, nTh, [&](int ch) {
            std::vector<uint64_t> loc; // (larger node, occurrence)
            for (int r = rb[size_t(ch)]; r < rb[size_t(ch) + 1]; ++r)
            {
                const int s = oStart[size_t(r)], n = oStart[size_t(r) + 1] - s;
                loc.resize(size_t(n));
                for (int k = 0; k < n; ++k)
                {
                    int p, q;
                    occEdge(oList[size_t(s + k)], p, q);
                    loc[size_t(k)] = uint64_t(uint32_t(std::max(p, q))) << 32 | uint32_t(oList[size_t(s + k)]);
                }
                sortShort(loc.data(), n);
                for (int k = 0; k < n;)
                {
                    int j = k + 1;
                    while (j < n && (loc[size_t(j)] >> 32) == (loc[size_t(k)] >> 32)) ++j;
                    for (int h = k; h < j; ++h)
                    {
                        const int o = int(loc[size_t(h)] & 0xffffffffu);
                        oList[size_t(s + h)] = o, gB[size_t(o)] = s + k, gE[size_t(o)] = s + j;
                    }
                    k = j;
                }
            }
        });
    }
    std::vector<int>().swap(oStart);
    // stacks and their cells in polygon order
    std::vector<int> stackOf(size_t(nB), -1), firstCellOf(size_t(nB), -1);
    int nCells = base.nCells, nStacks = 0;
    for (int b = 0; b < nB; ++b)
        if (nLay[size_t(b)] > 0) stackOf[size_t(b)] = nStacks++, firstCellOf[size_t(b)] = nCells, nCells += nLay[size_t(b)];
    J.cellLayer.assign(size_t(nCells), 0), J.cellColumn.assign(size_t(nCells), -1);
    J.stacks.resize(size_t(nStacks));
    auto levelId = [&](int topPt, int k) {
        const int e = topPt < int(J.entOf.size()) ? J.entOf[topPt] : -1;
        return e < 0 ? topPt : J.ent[e].lev[k];
    };
    auto clean = [](std::vector<int>& v, std::vector<int>& o) {
        o.clear();
        for (int p : v)
            if (o.empty() || o.back() != p) o.push_back(p);
        while (o.size() > 1 && o.front() == o.back()) o.pop_back();
        v.swap(o);
        if (v.size() >= 3) pmd::despikeLoop(v); // spikes a-b-a (repeated point in non-consecutive positions)
    };
    const int nChunk = nB / 512 + 1;
    std::vector<RawFaces> chunkFaces(static_cast<size_t>(nChunk));
    // errors: of the loop (err1: the first one in polygon order is thrown) and of the side patches (err2: checked
    // after the whole loop, as the serial pass over the side faces did)
    std::vector<std::exception_ptr> err1(static_cast<size_t>(nChunk)), err2(static_cast<size_t>(nChunk));
    std::vector<long> cNoLayers(static_cast<size_t>(nChunk), 0), cTrans(static_cast<size_t>(nChunk), 0), cSideBnd(static_cast<size_t>(nChunk), 0);
    {
        ParScope ps(nB, 2000);
#pragma omp parallel num_threads(ompThreadsFor(nB, 2000))
        {
            std::vector<int> cap, quad, tmp;
#pragma omp for schedule(dynamic, 1)
            for (int ch = 0; ch < nChunk; ++ch)
            {
                RawFaces& out = chunkFaces[size_t(ch)];
                for (int b = int(int64_t(nB) * ch / nChunk); b < int(int64_t(nB) * (ch + 1) / nChunk) && !err1[size_t(ch)]; ++b)
                try
                {
                    const int f = nI + b, n = nLay[size_t(b)];
                    const FaceView v = base.faces[f];
                    if (n == 0)
                    {
                        out.push_back(v, base.owner[f], -1, fp[f]);
                        cNoLayers[size_t(ch)] += B.patchBL[fp[f]];
                        continue;
                    }
                    const int stackId = stackOf[size_t(b)];
                    BlJoin::Stack& st = J.stacks[size_t(stackId)];
                    st.patch = fp[f], st.nLayers = n, st.firstCell = firstCellOf[size_t(b)];
                    st.coreCell = base.owner[f];
                    for (int p : v) st.ents.push_back(p < int(J.entOf.size()) ? J.entOf[p] : -1);
                    auto cellOf = [&](int k) { return st.firstCell + (k - 1); };
                    bool transition = n < N;
                    for (int k = 1; k <= n; ++k) J.cellLayer[size_t(cellOf(k))] = k, J.cellColumn[size_t(cellOf(k))] = stackId;
                    // interface face: core cell -> top layer cell (same points on both sides)
                    out.push_back(v, base.owner[f], cellOf(n), -1);
                    for (int k = n - 1; k >= 0; --k)
                    {
                        cap.clear();
                        for (int p : v) cap.push_back(levelId(p, k));
                        clean(cap, tmp);
                        if (cap.size() < 3) throw std::runtime_error("internal error: degenerate layer cap in the BL / core join");
                        if (k > 0) out.push_back(cap, cellOf(k + 1), cellOf(k), -1);
                        else st.wallFaceKey = int(out.size()), st.wallPts = cap, out.push_back(cap, cellOf(1), -1, fp[f]); // chunk index: offset below
                    }
                    for (size_t i = 0; i < v.size(); ++i)
                    {
                        const int p = v[i], q = v[(i + 1) % v.size()], o = int(bs[f] - o0) + int(i);
                        for (int k = 1; k <= n; ++k)
                        {
                            quad.assign({levelId(p, k), levelId(q, k), levelId(q, k - 1), levelId(p, k - 1)});
                            clean(quad, tmp);
                            if (quad.size() < 3) continue;
                            if (quad.size() == 3) transition = true;
                            // the polygons producing this side (edge, k) - those with >= k layers: the same clean quad
                            // from either side - before this one, and the first one after it
                            int rank = 0, next = -1;
                            for (int g = gB[size_t(o)]; g < gE[size_t(o)]; ++g)
                            {
                                const int o2 = oList[size_t(g)];
                                if (o2 == o || nLay[size_t(occFace[size_t(o2)] - nI)] < k) continue;
                                if (o2 < o) ++rank;
                                else if (next < 0) next = o2;
                            }
                            if (rank >= 2) throw std::runtime_error("internal error: layer side face shared by more than two cells");
                            if (rank == 1) continue; // the side face of the first producer, which takes this cell
                            const int c1 = next >= 0 ? firstCellOf[size_t(occFace[size_t(next)] - nI)] + (k - 1) : -1;
                            int patch = -1;
                            if (c1 < 0) // without a neighbouring stack: on the boundary next to the layers, with its patch
                            {
                                // the polygons of the edge as the serial edge map kept them: the first and the last one
                                const int gb = gB[size_t(o)], ge = gE[size_t(o)];
                                const int s0 = occFace[size_t(oList[size_t(gb)])], s1 = ge - gb >= 2 ? occFace[size_t(oList[size_t(ge - 1)])] : -1;
                                int other = -1;
                                for (int g : {s0, s1})
                                    if (g >= 0 && nLay[size_t(g - nI)] == 0) other = g; // not raised
                                patch = -2;
                                if (err2[size_t(ch)]) {}
                                else if (other < 0)
                                    err2[size_t(ch)] = std::make_exception_ptr(std::runtime_error(
                                        "internal error: open side face in the boundary-layer stack (no neighbouring boundary)"));
                                else if (B.patchBL[fp[other]])
                                    err2[size_t(ch)] = std::make_exception_ptr(std::runtime_error("internal error: layer side face on a wall that carries layers"));
                                else patch = fp[other], cSideBnd[size_t(ch)]++;
                            }
                            out.push_back(quad, cellOf(k), c1, patch);
                        }
                    }
                    {
                        // the node of the polygon: the surface node common to all its layer entities (the smallest one
                        // counted nEnt times: the nodes sorted, runs counted - no map per stack)
                        tmp.clear();
                        int nEnt = 0;
                        for (int e : st.ents)
                            if (e >= 0)
                            {
                                ++nEnt;
                                for (int i = 0; i < J.ent[e].nNodes; ++i) tmp.push_back(J.ent[e].nd[i]);
                            }
                        std::sort(tmp.begin(), tmp.end());
                        for (size_t i = 0, j; i < tmp.size() && st.node < 0; i = j)
                        {
                            for (j = i + 1; j < tmp.size() && tmp[j] == tmp[i]; ++j) {}
                            if (int(j - i) == nEnt) st.node = tmp[i];
                        }
                    }
                    cTrans[size_t(ch)] += transition ? n : 0;
                }
                catch (...)
                {
                    err1[size_t(ch)] = std::current_exception();
                }
            }
        }
    }
    for (auto& e : err1)
        if (e) std::rethrow_exception(e);
    for (auto& e : err2)
        if (e) std::rethrow_exception(e);
    {
        // chunk-local wall face indices -> indices in the raw list (core internal faces, then the chunks)
        size_t off = size_t(nI);
        for (int ch = 0; ch < nChunk; ++ch)
        {
            for (int b = int(int64_t(nB) * ch / nChunk); b < int(int64_t(nB) * (ch + 1) / nChunk); ++b)
                if (stackOf[size_t(b)] >= 0) J.stacks[size_t(stackOf[size_t(b)])].wallFaceKey += int(off);
            off += chunkFaces[size_t(ch)].size();
            J.nWallFacesNoLayers += cNoLayers[size_t(ch)], J.nTransitionCells += cTrans[size_t(ch)], J.nSideBoundaryFaces += cSideBnd[size_t(ch)];
        }
    }
    J.nInterfaceFaces += nStacks;
    J.nBlCells = nCells - base.nCells;
    pmkT.mark("yigin sutunlari");
    J.fixedPts.assign(pts.size(), 0);
    for (auto& e : J.ent)
        for (int id : e.lev)
            if (id >= 0) J.fixedPts[id] = 1;
    J.startPos = BlJoin::SubsetPos();
    J.startPos.slot.assign(pts.size(), -1);
    for (auto& e : J.ent)
        for (int id : e.lev) J.startPos.add(id, id >= 0 ? pts[size_t(id)] : Vec3{});
    for (auto& st : J.stacks)
        for (int id : st.wallPts) J.startPos.add(id, pts[size_t(id)]);
    J.startPos.pos.shrink_to_fit();
    pmkT.mark("sabit noktalar + baslangic konumlari");
    // The joined mesh in assemble() order without copying the core into a raw list and sorting it again: the raw list
    // was the core internal faces (sorted by (owner, neighbour), all cells < nCore) followed by the chunk faces.  Every
    // new internal face has a layer cell (>= nCore) as its higher cell, so in (lower, higher, list index) order a new
    // face (lo, hi) follows all core faces with owner <= lo; only the new internal faces are sorted (key, list index).
    // Boundary faces (all new): by patch, list order within a patch (per chunk and patch counts, offsets).
    const int nCore = base.nCells, nChunkF = nChunk;
    std::vector<int64_t> chunkFirst(size_t(nChunkF) + 1, 0); // first raw index (minus nI) of every chunk
    for (int ch = 0; ch < nChunkF; ++ch) chunkFirst[size_t(ch) + 1] = chunkFirst[size_t(ch)] + int64_t(chunkFaces[size_t(ch)].size());
    const int nPatch = int(base.patches.size());
    std::vector<int64_t> nInC(size_t(nChunkF) + 1, 0), pc(size_t(nChunkF) * size_t(nPatch) + 1, 0);
    for (int ch = 0; ch < nChunkF; ++ch)
    {
        const RawFaces& F = chunkFaces[size_t(ch)];
        int64_t a = 0;
        for (size_t k = 0; k < F.size(); ++k)
            if (F.c1[k] >= 0) ++a;
            else pc[size_t(ch) * size_t(nPatch) + size_t(F.patch[k])]++;
        nInC[size_t(ch) + 1] = nInC[size_t(ch)] + a;
    }
    const int64_t nNew = nInC[size_t(nChunkF)];
    std::vector<std::pair<uint64_t, int>> NI(static_cast<size_t>(nNew)); // (lo, hi) key, raw index (minus nI)
    {
        ParScope ps(long(nNew), 20000);
#pragma omp parallel for num_threads(ompThreadsFor(long(nNew), 20000)) schedule(dynamic, 1)
        for (int ch = 0; ch < nChunkF; ++ch)
        {
            const RawFaces& F = chunkFaces[size_t(ch)];
            int64_t a = nInC[size_t(ch)];
            for (size_t k = 0; k < F.size(); ++k)
                if (F.c1[k] >= 0)
                {
                    const int lo = std::min(F.c0[k], F.c1[k]), hi = std::max(F.c0[k], F.c1[k]);
                    NI[size_t(a++)] = {uint64_t(uint32_t(lo)) << 32 | uint32_t(hi), int(chunkFirst[size_t(ch)] + int64_t(k))};
                }
        }
    }
    parallelSort(NI);
    const int64_t nIn = int64_t(nI) + nNew;
    std::vector<int64_t> pOff(size_t(nPatch) + 1, nIn);
    for (int p = 0; p < nPatch; ++p)
    {
        int64_t t = 0;
        for (int ch = 0; ch < nChunkF; ++ch) t += pc[size_t(ch) * size_t(nPatch) + size_t(p)];
        pOff[size_t(p) + 1] = pOff[size_t(p)] + t;
    }
    for (int p = 0; p < nPatch; ++p) // pc: first slot of (chunk, patch)
    {
        int64_t o = pOff[size_t(p)];
        for (int ch = 0; ch < nChunkF; ++ch)
        {
            int64_t& c = pc[size_t(ch) * size_t(nPatch) + size_t(p)];
            const int64_t n = c;
            c = o, o += n;
        }
    }
    const int64_t nAll = pOff[size_t(nPatch)];
    if (nAll > 0x7fffffff) throw std::length_error("too many faces");
    // final slot of every new face (raw order) and of every core internal face
    std::vector<int> slotNew(static_cast<size_t>(chunkFirst[size_t(nChunkF)]), -1);
    {
        const long nNI = long(nNew);
        ParScope ps(nNI, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nNI, 20000)) schedule(static)
        for (long i = 0; i < nNI; ++i)
        {
            const int lo = int(NI[size_t(i)].first >> 32);
            // core faces with owner <= lo (base.owner of the internal faces is ascending)
            const int64_t nCoreBefore = lo >= nCore ? nI : int64_t(std::upper_bound(base.owner.begin(), base.owner.begin() + nI, lo) - base.owner.begin());
            slotNew[size_t(NI[size_t(i)].second)] = int(int64_t(i) + nCoreBefore);
        }
        for (int ch = 0; ch < nChunkF; ++ch)
        {
            const RawFaces& F = chunkFaces[size_t(ch)];
            for (size_t k = 0; k < F.size(); ++k)
                if (F.c1[k] < 0) slotNew[size_t(chunkFirst[size_t(ch)]) + k] = int(pc[size_t(ch) * size_t(nPatch) + size_t(F.patch[k])]++);
        }
    }
    std::vector<int> slotCore(static_cast<size_t>(nI));
    {
        // + the new faces with lo < owner: blocks of core faces, a binary search at the block start, then a walk
        const int nTh = ompThreadsFor(nI, 20000);
        ParScope ps(nI, 20000);
        forBlocks(nI, nTh, [&](int, long f0, long f1) {
            if (f0 >= f1) return;
            size_t ptr = size_t(std::lower_bound(NI.begin(), NI.end(), std::make_pair(uint64_t(uint32_t(base.owner[size_t(f0)])) << 32, -1)) - NI.begin());
            for (long f = f0; f < f1; ++f)
            {
                const uint64_t lim = uint64_t(uint32_t(base.owner[size_t(f)])) << 32;
                while (ptr < NI.size() && NI[ptr].first < lim) ++ptr;
                slotCore[size_t(f)] = int(int64_t(f) + int64_t(ptr));
            }
        });
    }
    std::vector<std::pair<uint64_t, int>>().swap(NI);
    // sizes at the final slots, prefix sums (block totals, then each block from its offset), then every face copied
    std::vector<int64_t> start(static_cast<size_t>(nAll) + 1, 0); // 64-bit face offsets (v33.3)
    {
        ParScope ps(nI, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nI, 20000)) schedule(static)
        for (int f = 0; f < nI; ++f) start[size_t(slotCore[size_t(f)]) + 1] = bs[f + 1] - bs[f];
    }
    for (int ch = 0; ch < nChunkF; ++ch)
    {
        const RawFaces& F = chunkFaces[size_t(ch)];
        for (size_t k = 0; k < F.size(); ++k) start[size_t(slotNew[size_t(chunkFirst[size_t(ch)]) + k]) + 1] = F.v.faceSize(k);
    }
    {
        const int nTp = ompThreadsFor(long(nAll), 20000), nBk = std::max(1, nTp);
        std::vector<int64_t> blk(size_t(nBk) + 1, 0);
        forBlocks(long(nAll), nTp, [&](int b, long k0, long k1) {
            int64_t t = 0;
            for (long k = k0; k < k1; ++k) t += start[size_t(k) + 1];
            blk[size_t(b) + 1] = t;
        });
        for (int b = 0; b < nBk; ++b) blk[size_t(b) + 1] += blk[size_t(b)];
        forBlocks(long(nAll), nTp, [&](int b, long k0, long k1) {
            int64_t t = blk[size_t(b)];
            for (long k = k0; k < k1; ++k) t += start[size_t(k) + 1], start[size_t(k) + 1] = t;
        });
    }
    PolyMesh pm;
    pm.nCells = nCells;
    pm.patches = base.patches;
    for (int p = 0; p < nPatch; ++p) pm.patches[size_t(p)].start = int(pOff[size_t(p)]), pm.patches[size_t(p)].size = int(pOff[size_t(p) + 1] - pOff[size_t(p)]);
    std::vector<int> nodes(static_cast<size_t>(start[size_t(nAll)]));
    pm.owner.resize(static_cast<size_t>(nAll)), pm.neigh.resize(static_cast<size_t>(nIn));
    {
        ParScope ps(nI, 20000);
#pragma omp parallel for num_threads(ompThreadsFor(nI, 20000)) schedule(static)
        for (int f = 0; f < nI; ++f)
        {
            const int k = slotCore[size_t(f)];
            std::copy(bn.begin() + bs[f], bn.begin() + bs[f + 1], nodes.begin() + start[size_t(k)]);
            pm.owner[size_t(k)] = base.owner[size_t(f)], pm.neigh[size_t(k)] = base.neigh[size_t(f)];
        }
    }
    std::vector<int>().swap(slotCore);
    {
        ParScope ps(nB, 2000);
#pragma omp parallel for num_threads(ompThreadsFor(nB, 2000)) schedule(dynamic, 1)
        for (int ch = 0; ch < nChunkF; ++ch)
        {
            RawFaces& F = chunkFaces[size_t(ch)];
            for (size_t k = 0; k < F.size(); ++k)
            {
                const int s = slotNew[size_t(chunkFirst[size_t(ch)]) + k];
                const FaceView v = F.v[k];
                const bool sw = F.c1[k] >= 0 && F.c0[k] > F.c1[k];
                if (sw) std::reverse_copy(v.begin(), v.end(), nodes.begin() + start[size_t(s)]);
                else std::copy(v.begin(), v.end(), nodes.begin() + start[size_t(s)]);
                if (F.c1[k] >= 0) pm.owner[size_t(s)] = sw ? F.c1[k] : F.c0[k], pm.neigh[size_t(s)] = sw ? F.c0[k] : F.c1[k];
                else pm.owner[size_t(s)] = F.c0[k];
            }
            F.release();
        }
    }
    pm.faces.give(start, nodes);
    pm.pts = std::move(pts);
    return pm;
}

// Validation of the layer columns after a point relocation (specification sections 7, 11.4): for every column of
// layer points the order must be kept - each step keeps at least 10 % of its original length along its
// original direction - and no point may have moved by more than the column's original height.  A violating
// column is put back to its position after the BL / core join and frozen.  Returns the number of such columns;
// checkOnly: nothing is changed.
static bool g_blStrictNormal = false; // cfg layerStrictNormal
static long blValidateColumns(const BlJoin& J, PolyMesh& mesh, std::vector<char>& prot, bool checkOnly = false)
{
    long n = 0;
    const double kOrd = std::getenv("PM_KORD") ? std::atof(std::getenv("PM_KORD")) : 0.1, kMove = std::getenv("PM_KMOVE") ? std::atof(std::getenv("PM_KMOVE")) : 1.0;
    for (auto& e : J.ent)
    {
        if (e.lev.empty() || e.lev[0] < 0 || e.nmax == 0) continue;
        double height = 0;
        for (int k = 1; k <= e.nmax; ++k) height += mag(J.startPos[e.lev[k]] - J.startPos[e.lev[k - 1]]);
        bool bad = false;
        for (int k = 1; k <= e.nmax && !bad; ++k)
        {
            const Vec3 u = J.startPos[e.lev[k]] - J.startPos[e.lev[k - 1]], s2 = mesh.pts[e.lev[k]] - mesh.pts[e.lev[k - 1]];
            bad = !(dot(s2, u) >= kOrd * dot(u, u)) || mag(mesh.pts[e.lev[k]] - J.startPos[e.lev[k]]) > kMove * height;
        }
        if (!bad) continue;
        ++n;
        if (checkOnly) continue;
        for (int k = 0; k <= e.nmax; ++k) mesh.pts[e.lev[k]] = J.startPos[e.lev[k]], prot[e.lev[k]] = 1;
    }
    // option layerStrictNormal: every layer step that pointed into the fluid seen from its wall face (positive
    // projection on the inward normal of the wall polygon) must still do so
    if (!g_blStrictNormal) return n;
    std::vector<char> hit(J.ent.size(), 0);
    for (auto& st : J.stacks)
    {
        if (st.wallPts.size() < 3) continue;
        Vec3 C, Sv;
        std::vector<Vec3> wp; // the stored positions of the wall polygon, numbered 0 .. n-1 (same values as before)
        std::vector<int> wi;
        for (int id : st.wallPts) wi.push_back(int(wp.size())), wp.push_back(J.startPos[id]);
        faceGeom(wp, wi, C, Sv);
        if (!(mag(Sv) > 0)) continue;
        const Vec3 nIn = (-1.0 / mag(Sv)) * Sv;
        for (int ei : st.ents)
        {
            if (ei < 0 || hit[ei]) continue;
            const BlEntity& e = J.ent[ei];
            for (int k = 1; k <= e.nmax; ++k)
                if (dot(J.startPos[e.lev[k]] - J.startPos[e.lev[k - 1]], nIn) > 0 && !(dot(mesh.pts[e.lev[k]] - mesh.pts[e.lev[k - 1]], nIn) > 0)) hit[ei] = 1;
        }
    }
    for (size_t ei = 0; ei < J.ent.size(); ++ei)
    {
        if (!hit[ei]) continue;
        const BlEntity& e = J.ent[ei];
        bool moved = false;
        for (int k = 0; k <= e.nmax; ++k) moved = moved || mag(mesh.pts[e.lev[k]] - J.startPos[e.lev[k]]) > 0;
        if (!moved) continue;
        ++n;
        if (checkOnly) continue;
        for (int k = 0; k <= e.nmax; ++k) mesh.pts[e.lev[k]] = J.startPos[e.lev[k]], prot[e.lev[k]] = 1;
    }
    return n;
}

// Columns whose layer order is broken in the sense of the final check (blMeasureFinal: a step that does not point
// along its direction of the join any more, dot <= 0).  Such a mesh is reported invalid; the validation above uses a
// stricter test (10 % of the step) and is the one that puts columns back.  list: the entity indices (optional).
static long blOrderBroken(const BlJoin& J, const PolyMesh& mesh, std::vector<int>* list = nullptr)
{
    long n = 0;
    for (size_t i = 0; i < J.ent.size(); ++i)
    {
        const BlEntity& e = J.ent[i];
        if (e.lev.empty() || e.lev[0] < 0) continue;
        bool bad = false;
        for (int k = 1; k <= e.nmax && !bad; ++k)
            bad = !(dot(mesh.pts[e.lev[k]] - mesh.pts[e.lev[k - 1]], J.startPos[e.lev[k]] - J.startPos[e.lev[k - 1]]) > 0);
        if (!bad) continue;
        ++n;
        if (list) list->push_back(int(i));
    }
    return n;
}

// Smallest repair of a turned-over layer step: the step k of an entity whose projection on its direction of the join
// u = start(k) - start(k-1) fell below 10 % of |u|^2 (blValidateColumns' test) is lifted along u to exactly that; the
// points above it move by the same vector (their own steps unchanged), nothing else moves.  Only entities with a step
// that is really turned over (dot <= 0, blOrderBroken) are touched; their points are frozen (prot).  Returns the
// number of entities lifted.
static long blLiftTurned(const BlJoin& J, PolyMesh& mesh, std::vector<char>& prot)
{
    std::vector<int> list;
    blOrderBroken(J, mesh, &list);
    for (int ei : list)
    {
        const BlEntity& e = J.ent[ei];
        for (int k = 1; k <= e.nmax; ++k)
        {
            const Vec3 u = J.startPos[e.lev[k]] - J.startPos[e.lev[k - 1]];
            const double uu = dot(u, u);
            if (!(uu > 0)) continue;
            const double have = dot(mesh.pts[e.lev[k]] - mesh.pts[e.lev[k - 1]], u);
            if (have >= 0.1 * uu) continue;
            const Vec3 shift = ((0.1 * uu - have) / uu) * u;
            for (int m = k; m <= e.nmax; ++m) mesh.pts[e.lev[m]] = mesh.pts[e.lev[m]] + shift;
        }
        for (int k = 0; k <= e.nmax; ++k) prot[e.lev[k]] = 1;
    }
    return long(list.size());
}

// ---------------------------------------------------------------- re-measurement on the final mesh [6, 12, 14, 19]
// The same columns as in the BL record, identified by id (entity of the surface triangulation -> points of the
// final mesh), measured with the statistic of the specification's section 12: per wall face the median over its
// node paths of the layer path length, then the median over the faces (faces equally weighted); growth ratios from
// consecutive lengths of the same node path.
struct BlFinalPatch
{
    std::string name;
    long facesTotal = 0, facesFull = 0, facesTransition = 0, facesNone = 0;
    long facesSplit = -1;                // wall faces of layer cells beyond one per stack (pieces of a PLANAR cut); -1: not counted
    std::vector<double> dMed, growthMed; // per layer / per layer pair, over the full faces
    double totalMed = 0;                 // median over full faces of the sum of the per-face layer medians
    double minNormalProj = 0;            // smallest projection of a node step on the inward wall-face normal
    double maxMove = 0;                  // largest displacement of a layer point since the join (0: structure untouched)
    long orderViolations = 0;            // layer steps that lost their direction (must be 0)
    long nonPositiveProj = 0;            // node steps whose projection on the inward wall-face normal is not positive
    double step3DevMed = 0;              // median over faces of max |dx3 - r dx2| / |dx2| (N >= 3)
};
// cellIsBl (optional, per cell of the final mesh): a wall face whose cell is a layer cell is a layer face even when it
// is not the one face of its stack (a PLANAR cut splits a warped wall polygon into pieces of the same cell).
static std::vector<BlFinalPatch> blMeasureFinal(const BlFirst& B, const BlJoin& J, const PolyMesh& mesh, const std::vector<char>* cellIsBl = nullptr)
{
    const int N = B.par.N;
    std::map<int, BlFinalPatch> out;
    std::map<int, std::vector<std::vector<double>>> d, g;
    std::map<int, std::vector<double>> tot, dev;
    for (size_t p = 0; p < mesh.patches.size(); ++p)
        if (B.patchBL[p])
        {
            out[int(p)].name = mesh.patches[p].name, out[int(p)].facesTotal = mesh.patches[p].size, out[int(p)].minNormalProj = 1e300;
            d[int(p)].resize(N), g[int(p)].resize(std::max(0, N - 1));
        }
    for (auto& st : J.stacks)
    {
        BlFinalPatch& o = out[st.patch];
        // wall face normal (inward) from the level-0 polygon
        const std::vector<int>& wall = st.wallPts;
        if (st.nLayers < N) { o.facesTransition++; }
        else o.facesFull++;
        Vec3 C, Sv;
        if (wall.size() >= 3) faceGeom(mesh.pts, wall, C, Sv);
        const Vec3 nIn = mag(Sv) > 0 ? (-1.0 / mag(Sv)) * Sv : Vec3{};
        std::vector<std::vector<double>> len(N);
        double worst = 0;
        for (int e : st.ents)
        {
            if (e < 0) continue;
            const BlEntity& en = J.ent[e];
            std::vector<double> l;
            for (int k = 1; k <= en.nmax; ++k)
            {
                const Vec3 step = mesh.pts[en.lev[k]] - mesh.pts[en.lev[k - 1]];
                l.push_back(mag(step));
                len[k - 1].push_back(l.back());
                o.minNormalProj = std::min(o.minNormalProj, dot(step, nIn));
                o.nonPositiveProj += !(dot(step, nIn) > 0);
                const Vec3 u0 = J.startPos[en.lev[k]] - J.startPos[en.lev[k - 1]];
                o.orderViolations += !(dot(step, u0) > 0);
            }
            for (int k = 0; k <= N; ++k) o.maxMove = std::max(o.maxMove, mag(mesh.pts[en.lev[k]] - J.startPos[en.lev[k]]));
            if (st.nLayers == N && en.nmax == N)
            {
                for (int k = 0; k + 1 < N; ++k) g[st.patch][k].push_back(l[k + 1] / l[k]);
                if (N >= 3)
                {
                    const Vec3 d2 = mesh.pts[en.lev[2]] - mesh.pts[en.lev[1]], d3 = mesh.pts[en.lev[3]] - mesh.pts[en.lev[2]];
                    worst = std::max(worst, mag(d3 - B.par.growth * d2) / (mag(d2) + 1e-300));
                }
            }
        }
        if (st.nLayers == N)
        {
            double sum = 0;
            for (int k = 0; k < N; ++k)
            {
                const double m = bl::median(len[k]);
                d[st.patch][k].push_back(m), sum += m;
            }
            tot[st.patch].push_back(sum);
            if (N >= 3) dev[st.patch].push_back(worst);
        }
    }
    std::vector<BlFinalPatch> r;
    for (auto& [p, o] : out)
    {
        o.facesNone = o.facesTotal - o.facesFull - o.facesTransition;
        if (cellIsBl && cellIsBl->size() == size_t(mesh.nCells) && p >= 0 && size_t(p) < mesh.patches.size())
        {
            long onBl = 0;
            const Patch& pa = mesh.patches[size_t(p)];
            for (int f = pa.start; f < pa.start + pa.size; ++f) onBl += (*cellIsBl)[size_t(mesh.owner[size_t(f)])] != 0;
            o.facesSplit = std::max(0L, onBl - o.facesFull - o.facesTransition);
            o.facesNone = o.facesTotal - onBl;
        }
        for (auto& v : d[p]) o.dMed.push_back(bl::median(v));
        for (auto& v : g[p]) o.growthMed.push_back(bl::median(v));
        o.totalMed = bl::median(tot[p]), o.step3DevMed = bl::median(dev[p]);
        if (o.minNormalProj == 1e300) o.minNormalProj = 0;
        r.push_back(o);
    }
    return r;
}


// -------------------------------------------------------------------- polyhedral orthogonal quality (report only)
// Per cell: min over its faces of min( cos(A, f), cos(A, c) ), A = face area vector pointing out of the cell,
// f = cell centre -> face centre, c = cell centre -> neighbour cell centre (boundary faces: f only).  LARGER IS
// BETTER (1 best, <= 0 degenerate).  This is the polyhedron form of the Fluent "Orthogonal Quality"; it is a
// different quantity from the tet shape measure reported for the core tets and from OpenFOAM non-orthogonality.
struct OrthoQuality
{
    double min = 1;
    long below01 = 0, below02 = 0, below025 = 0;
    std::vector<double> cell;
    double pct[5] = {0, 0, 0, 0, 0}; // 1 %, 5 %, 25 %, 50 %, 75 % quantiles
};
static OrthoQuality orthogonalQuality(const PolyMesh& pm)
{
    ScopedTimer timer_("orthogonal quality report");
    const int nF = int(pm.faces.size()), nI = pm.nInternal(), nC = pm.nCells;
    std::vector<Vec3> fC(nF), fS(nF), cC(nC);
    // Per-face work (face centre / area vector) is independent of every other face: parallel into per-face slots.
    // Everything that accumulates into cells is done per cell from the cell -> faces CSR in ascending face order
    // (cellGeomExact: the same sequence of floating-point operations per cell as the former serial face-order scatter
    // loops), so the result is bit for bit the old one for any thread count.
    const int nT = ompThreadsFor(nF);
    (void)nT; // unused without OpenMP
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int f = 0; f < nF; ++f) faceGeom(pm.pts, pm.faces[f], fC[f], fS[f]);
    std::vector<int> cfS, cfL;
    cellFacesAscending(pm, cfS, cfL);
    const int nTc = ompThreadsFor(nC, 2000);
    (void)nTc;
    {
        ParScope ps(nC, 2000);
#pragma omp parallel for num_threads(nTc) schedule(static)
        for (int c = 0; c < nC; ++c)
        {
            Vec3 est;
            double vol;
            cellGeomExact(pm, cfS, cfL, fC, fS, c, est, vol, cC[c]);
        }
    }
    OrthoQuality q;
    q.cell.assign(nC, 1.0);
    auto cosv = [](const Vec3& a, const Vec3& b) { return dot(a, b) / (mag(a) * mag(b) + 1e-300); };
    std::vector<double> cOwn(nF), cCen(nI), cNb(nI); // owner-side, centre-to-centre and neighbour-side cosine of a face
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int f = 0; f < nF; ++f)
    {
        const int o = pm.owner[f];
        cOwn[f] = cosv(fS[f], fC[f] - cC[o]);
        if (f < nI)
        {
            const int n = pm.neigh[f];
            cCen[f] = cosv(fS[f], cC[n] - cC[o]);
            cNb[f] = cosv(-1.0 * fS[f], fC[f] - cC[n]);
        }
    }
    // Per cell, min over its faces in ascending face order (the order of the old face loop): the owner side takes the
    // owner-side and the centre-to-centre cosine, the neighbour side the centre-to-centre and the neighbour-side cosine
    // (a face listed twice: owner entry first).
    {
        ParScope ps(nC, 2000);
#pragma omp parallel for num_threads(nTc) schedule(static)
        for (int c = 0; c < nC; ++c)
        {
            double m = 1.0;
            const int* row = cfL.data() + cfS[c];
            const int n = cfS[c + 1] - cfS[c];
            for (int k = 0; k < n; ++k)
            {
                const int f = row[k];
                if (cellFaceSign(pm, row, k, c) > 0)
                {
                    m = std::min(m, cOwn[f]);
                    if (f < nI) m = std::min(m, cCen[f]);
                }
                else m = std::min({m, cCen[f], cNb[f]});
            }
            q.cell[c] = m;
        }
    }
    if (nC > 0)
    {
        // minimum and the 1 / 5 / 25 / 50 / 75 % quantiles by selection (the values at the sorted positions: the same
        // numbers a full sort gave), instead of a full serial sort
        std::vector<double> v = q.cell;
        const double qs[5] = {0.01, 0.05, 0.25, 0.5, 0.75};
        size_t idx[5];
        for (int i = 0; i < 5; ++i) idx[i] = size_t(qs[i] * double(v.size() - 1));
        size_t lo = 0;
        for (int i = 0; i < 5; ++i)
        {
            std::nth_element(v.begin() + lo, v.begin() + idx[i], v.end());
            q.pct[i] = v[idx[i]];
            lo = idx[i];
        }
        q.min = *std::min_element(v.begin(), v.end());
    }
    {
        long b1 = 0, b2 = 0, b3 = 0;
#pragma omp parallel for num_threads(nTc) schedule(static) reduction(+ : b1, b2, b3)
        for (int c = 0; c < nC; ++c)
        {
            const double x = q.cell[c];
            b1 += x < 0.1, b2 += x < 0.2, b3 += x < 0.25;
        }
        q.below01 = b1, q.below02 = b2, q.below025 = b3;
    }
    return q;
}

// ------------------------------------------------------------------------- reproducibility record [9, 10]
struct RunInfo
{
    std::string file, geoSha, cfgSha, cfgText, blMethod = "yok", tetMethod, polyMethod, result = "basarisiz";
    std::vector<std::pair<std::string, std::string>> settings; // key, JSON value
    std::vector<std::pair<std::string, std::string>> extra;    // key, raw JSON block written before "sonuc"
    double scale = 1;
    std::string geometry, cfgPath;
    std::string planar; // JSON object of the PLANAR stage ("": stage off)
};
static void writeRunRecord(const RunInfo& r, const StageLog& st)
{
    if (r.file.empty()) return;
    namespace fs = std::filesystem;
    std::error_code ec;
    if (fs::path(r.file).has_parent_path()) fs::create_directories(fs::path(r.file).parent_path(), ec);
    std::FILE* f = std::fopen(r.file.c_str(), "wb");
    if (!f) return;
    std::fprintf(f, "{\"sema\": \"polyMesher.kayit/1\",\n \"girdi\": {\"geometri\": \"%s\", \"sha256\": \"%s\"},\n", jsonEscape(r.geometry).c_str(), r.geoSha.c_str());
    std::fprintf(f, " \"cfg\": {\"yol\": \"%s\", \"sha256\": \"%s\", \"metin\": \"%s\"},\n", jsonEscape(r.cfgPath).c_str(), r.cfgSha.c_str(),
                 jsonEscape(r.cfgText).c_str());
    std::fprintf(f, " \"birim\": {\"cad\": \"%s\", \"olcek\": %.17g, \"aciklama\": \"uzunluklar geometri dosyasinin biriminde; olcek = metreye carpan; acilar derece\"},\n",
                 r.scale == 0.001 ? "mm" : r.scale == 1 ? "m" : r.scale == 0.01 ? "cm" : "geometri birimi", r.scale);
    std::fprintf(f, " \"ayarlar\": {");
    for (size_t i = 0; i < r.settings.size(); ++i) std::fprintf(f, "%s\"%s\": %s", i ? ", " : "", r.settings[i].first.c_str(), r.settings[i].second.c_str());
    std::fprintf(f, "},\n \"yontemler\": {\"bl\": \"%s\", \"tet\": \"%s\", \"poly\": \"%s\"},\n \"asamalar\": [\n", jsonEscape(r.blMethod).c_str(),
                 jsonEscape(r.tetMethod).c_str(), jsonEscape(r.polyMethod).c_str());
    const size_t n = sizeof kStages / sizeof kStages[0];
    for (size_t i = 0; i < n; ++i)
        std::fprintf(f, "  {\"ad\": \"%s\", \"sure_s\": %.3f, \"durum\": \"%s\", \"not\": \"%s\", \"bagimlilik\": \"%s\", \"girdi\": \"%s\", \"cikti\": \"%s\"}%s\n",
                     kStages[i].name, st.e[i].sec, st.e[i].status.c_str(), jsonEscape(st.e[i].note).c_str(), kStages[i].deps, kStages[i].inputs,
                     kStages[i].outputs, i + 1 < n ? "," : "");
    std::fprintf(f, " ],\n");
    if (!r.planar.empty()) std::fprintf(f, " \"duzlem\": %s,\n", r.planar.c_str());
    for (auto& [k, v] : r.extra) std::fprintf(f, " \"%s\": %s,\n", k.c_str(), v.c_str()); // raw JSON blocks (size field, volume transition)
    std::fprintf(f, " \"sonuc\": \"%s\"}\n", jsonEscape(r.result).c_str());
    const std::string why = closeWritten(f);
    if (!why.empty()) std::printf("[RECORD] uyari: kayit yazilamadi %s: %s\n", r.file.c_str(), why.c_str());
}

#endif

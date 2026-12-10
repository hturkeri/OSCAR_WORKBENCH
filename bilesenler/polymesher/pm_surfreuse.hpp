// pm_surfreuse.hpp - part of polyMesher.cpp (included once, after pm_blhost.hpp; not a stand-alone header).
// Re-use of a saved surface mesh: cfg keywords 'surfaceSave <file>' and 'surfaceLoad <file>' (docs/yuzey_yeniden_kullanim.md).
//
// What is saved and why it is sufficient
//   The SURFACE stage meshes the CAD faces twice: pass 1 (Gmsh curvature + background fields) gives the carrier of
//   the size field of pass 2 (per-face / per-curve sizes, graded sources, local field, BOI cap: all computed by our
//   code from the pass-1 mesh), pass 2 gives the final triangles.  A load run REPLACES pass 2 by the saved pass-2
//   mesh.  Pass 1 is as expensive as pass 2 on large models (its carrier is about as fine as the final mesh), and
//   after pass 2 only a few of its results are still read: the planar face set (cfg.gradedFaces), its log lines and,
//   for faceSizing uniform / graded, the carrier sizes of the volume (dim 3) size callback.  These are saved too
//   ("pass-1 record"), and a load run meshes a COARSE full 2D mesh instead of pass 1: Gmsh keeps entity-level state
//   from a 2D meshing that the tet mesher depends on (with only 1D meshed, or no mesh, the tet mesher hangs); any
//   complete 2D mesh gives that state (measured byte-identical: kutu, swirler, sw1m, periodic cases).  When the
//   coarse mesh is not complete (a face without triangles, a Gmsh error) or the file has no pass-1 record, pass 1
//   runs normally; when the load fails after the coarse mesh, pass 1 and pass 2 run normally.  Everything after
//   pass 2 (surfaceImprove, the tet size field, all later stages) runs unchanged on the loaded mesh.  The saved file
//   therefore contains:
//     - the Gmsh mesh right after pass 2 (before surfaceImprove), as Gmsh MSH 4.1 binary with parametric
//       coordinates (doubles bit-exact; node / element tags, per-entity order, CAD classification and the periodic
//       node correspondences come back identical through gmsh::merge onto the same imported STEP model),
//     - the largest node / element tag Gmsh had handed out after pass 2 (Gmsh numbers new nodes from there: the
//       tet stage gets the same tags),
//     - a digest of the mesh as the later stages read it (per CAD entity: node tags, coordinates, parametric
//       coordinates, element types / tags / nodes, periodic node pairs), checked after loading,
//     - the fingerprint (key = value lines) of everything that can change the pass-2 mesh,
//     - the pass-1 record (log lines, planar / graded face sets, carrier sizes for uniform / graded sizing).
//   A load run uses the file only if the fingerprint is equal, the embedded mesh is intact (SHA-256), and after the
//   merge the digest, the tag counters and Gmsh's model bounding box are those of the saving run.  Otherwise the
//   surface is meshed normally and the reason is logged:  [SURFACE] yeniden_kullanim=hayir neden="..."
#ifndef PM_SURFREUSE_HPP
#define PM_SURFREUSE_HPP

#ifdef _WIN32
// declared here instead of including <windows.h> (its near / far / min / max macros clash with this code)
extern "C" __declspec(dllimport) unsigned long __stdcall GetModuleFileNameW(void* module, wchar_t* name, unsigned long size);
#endif

// ------------------------------------------------------------------------------------------- streaming SHA-256
struct Sha256
{
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    unsigned char buf[64];
    size_t nBuf = 0;
    uint64_t total = 0;
    static uint32_t rotr(uint32_t x, int n) { return (x >> n) | (x << (32 - n)); }
    void block(const unsigned char* p)
    {
        static const uint32_t K[64] = {
            0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5, 0xd807aa98, 0x12835b01, 0x243185be,
            0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174, 0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa,
            0x5cb0a9dc, 0x76f988da, 0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967, 0x27b70a85,
            0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85, 0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3,
            0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070, 0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f,
            0x682e6ff3, 0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2};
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
    }
    void add(const void* data, size_t n)
    {
        const unsigned char* p = static_cast<const unsigned char*>(data);
        total += n;
        if (nBuf)
        {
            const size_t k = std::min(n, 64 - nBuf);
            std::memcpy(buf + nBuf, p, k), nBuf += k, p += k, n -= k;
            if (nBuf < 64) return;
            block(buf), nBuf = 0;
        }
        for (; n >= 64; p += 64, n -= 64) block(p);
        if (n) std::memcpy(buf, p, n), nBuf = n;
    }
    void add(const std::string& s) { add(s.data(), s.size()); }
    template <class T> void addVec(const std::vector<T>& v)
    {
        const uint64_t n = v.size();
        add(&n, sizeof n);
        if (n) add(v.data(), v.size() * sizeof(T));
    }
    std::string hex()
    {
        const uint64_t bits = total * 8;
        unsigned char pad[72] = {0x80};
        const size_t nPad = (nBuf < 56 ? 56 : 120) - nBuf;
        add(pad, nPad);
        unsigned char len[8];
        for (int i = 0; i < 8; ++i) len[i] = static_cast<unsigned char>(bits >> (8 * (7 - i)));
        add(len, 8);
        char out[65];
        for (int i = 0; i < 8; ++i) std::snprintf(out + 8 * i, 9, "%08x", h[i]);
        return out;
    }
};

// paths of the cfg are UTF-8 (Gmsh takes them as UTF-8 too); on Windows std::filesystem needs the wide form
static std::filesystem::path pmPath(const std::string& utf8) { return std::filesystem::u8path(utf8); }

static bool readWholeFile(const std::filesystem::path& p, std::string& out)
{
    std::ifstream in(p, std::ios::binary);
    if (!in) return false;
    std::ostringstream ss;
    ss << in.rdbuf();
    if (in.bad()) return false;
    out = ss.str();
    return true;
}

static std::string sha256Path(const std::filesystem::path& p)
{
    std::ifstream in(p, std::ios::binary);
    if (!in) return "";
    Sha256 s;
    std::vector<char> buf(1 << 16);
    while (in)
    {
        in.read(buf.data(), std::streamsize(buf.size()));
        if (in.gcount() > 0) s.add(buf.data(), size_t(in.gcount()));
    }
    return s.hex();
}

// the running executable itself: a new build never re-uses a surface saved by another build
static std::filesystem::path selfExePath(const char* argv0)
{
#ifdef _WIN32
    std::vector<wchar_t> buf(32768);
    const unsigned long n = GetModuleFileNameW(nullptr, buf.data(), static_cast<unsigned long>(buf.size()));
    if (n > 0 && n < buf.size()) return std::filesystem::path(std::wstring(buf.data(), n));
#elif defined(__linux__)
    std::error_code ec;
    const std::filesystem::path p = std::filesystem::read_symlink("/proc/self/exe", ec);
    if (!ec) return p;
#endif
    return std::filesystem::path(argv0 ? argv0 : "");
}

// ------------------------------------------------------------------------------------------------- fingerprint
// Everything that can change the pass-2 surface mesh, as effective values after readConfig (a default value and the
// same value written explicitly give the same fingerprint; comments, whitespace and the order of unrelated lines do
// not matter; the order of the patch / faceSize / bodySize / boi / boiBody / periodic lines does: later lines override
// earlier ones).  Derived from the code of the SURFACE stage (polyMesher.cpp 'stages.begin("SURFACE")' ...
// 'stages.end("SURFACE")', pm_surfhost.hpp, buildBoiRegion); see docs/yuzey_yeniden_kullanim.md for the list and for
// the keywords that are deliberately not in it.
using KeyList = std::vector<std::pair<std::string, std::string>>;
static std::string fpNum(double v)
{
    char b[64];
    std::snprintf(b, sizeof b, "%.17g", v);
    return b;
}
static KeyList surfaceFingerprint(const Config& c, const std::string& geoSha, const char* argv0)
{
    KeyList k;
    std::string ver;
    pm::kern::session().getOptionString("General.Version", ver);
    const std::string exeSha = sha256Path(selfExePath(argv0));
    k.push_back({"bicim", "polyMesher.yuzey/2"}); // 2: with the pass-1 record
    k.push_back({"program.sha256", exeSha.empty() ? "okunamadi" : exeSha});
    k.push_back({"program.gmsh", ver});
    if (c.mesher != "gmsh") k.push_back({"mesher", c.mesher}); // gmsh (default): the fingerprint of earlier files stays valid
    k.push_back({"geometry.sha256", geoSha.empty() ? "okunamadi" : geoSha});
    k.push_back({"scale", fpNum(c.scale)});
    k.push_back({"minSize", fpNum(c.minSize)});
    k.push_back({"maxSize", fpNum(c.maxSize)});
    k.push_back({"maxCellSize", c.cellLimitGiven ? fpNum(c.maxCellSize) : "-"});
    k.push_back({"growthRate", fpNum(c.growth)});
    k.push_back({"curvatureAngle", fpNum(c.curvatureAngle)});
    k.push_back({"faceSizing", c.localFaces ? "local" : c.uniformFaces ? "uniform" : c.autoFaces ? "auto" : "graded"});
    k.push_back({"faceSizeRatio", fpNum(c.faceSizeRatio)});
    k.push_back({"surfaceCurvature", c.surfCurvature ? "on" : "off"});
    k.push_back({"surfaceGrowth", fpNum(c.surfGrowth)});
    std::string gp;
    for (auto& p : c.gapPatches) gp += (gp.empty() ? "" : " ") + p;
    k.push_back({"gapCells", fpNum(c.gapCells) + (gp.empty() ? "" : " patches " + gp)});
    k.push_back({"gapAngle", fpNum(c.gapAngle)});
    k.push_back({"narrowFaceCells", fpNum(c.narrowFaceCells)});
    if (c.narrowSpread > 0) // off: the fingerprint of earlier saved files stays valid
        k.push_back({"narrowFaceSpread", std::to_string(c.narrowSpread) + " aspect " + fpNum(c.narrowAspect) + " maxGrowth " + fpNum(c.narrowMaxGrowth)});
    k.push_back({"surfaceImprove", c.surfImprove ? "on" : "off"});
    k.push_back({"surfaceImproveSweeps", std::to_string(c.surfImproveSweeps)});
    k.push_back({"surfaceImproveGain", fpNum(c.surfImproveMinGain)});
    k.push_back({"surfaceThreads", std::to_string(c.surfaceThreads)});
    // tetThreads is not a key: General.NumThreads = surfaceThreads during the surface passes (set to tetThreads only at
    // the TET stage); measured with the earlier code too: sahip/hxt surface with tetThreads 1 and 4 byte-identical
    k.push_back({"defaultPatch", c.defaultPatch});
    std::string s;
    for (auto& p : c.patches)
    {
        s += (s.empty() ? "" : " | ") + p.name + " type " + p.type;
        if (!p.faces.empty()) s += " faces";
        for (int f : p.faces) s += " " + std::to_string(f);
        if (!p.labels.empty()) s += " label";
        for (auto& l : p.labels) s += " " + l;
        for (auto& q : p.near) s += " near " + fpNum(q.x) + " " + fpNum(q.y) + " " + fpNum(q.z);
    }
    k.push_back({"patch", s});
    s.clear();
    for (auto& [n, v] : c.faceSizes) s += (s.empty() ? "" : " | ") + n + " " + fpNum(v);
    k.push_back({"faceSize", s});
    s.clear();
    for (auto& [n, v] : c.bodySizes) s += (s.empty() ? "" : " | ") + std::to_string(n) + " " + fpNum(v);
    k.push_back({"bodySize", s});
    s.clear();
    for (auto& b : c.bois)
        s += (s.empty() ? "" : " | ") + fpNum(b.lo.x) + " " + fpNum(b.lo.y) + " " + fpNum(b.lo.z) + " " + fpNum(b.hi.x) + " " + fpNum(b.hi.y) + " " +
             fpNum(b.hi.z) + " " + fpNum(b.size);
    k.push_back({"boi", s});
    if (c.boiBelowMinSize) k.push_back({"boiBelowMinSize", "on"}); // off: the fingerprint of earlier saved files stays valid
    s.clear();
    for (auto& b : c.boiBodies)
    {
        if (b.file.empty()) s += (s.empty() ? "" : " | ") + std::string("volume ") + std::to_string(b.volume) + " " + fpNum(b.size);
        else
        {
            const std::string h = sha256Path(pmPath(b.file));
            s += (s.empty() ? "" : " | ") + std::string("file sha256=") + (h.empty() ? "okunamadi" : h) + " " + fpNum(b.size);
        }
    }
    k.push_back({"boiBody", s});
    s.clear();
    for (auto& p : c.periodics)
    {
        s += (s.empty() ? "" : " | ") + p.a + " " + p.b;
        if (p.rotational)
            s += " rotational " + fpNum(p.origin.x) + " " + fpNum(p.origin.y) + " " + fpNum(p.origin.z) + " " + fpNum(p.axis.x) + " " + fpNum(p.axis.y) +
                 " " + fpNum(p.axis.z) + " " + fpNum(p.angleDeg);
        else s += " translational " + fpNum(p.shift.x) + " " + fpNum(p.shift.y) + " " + fpNum(p.shift.z);
    }
    k.push_back({"periodic", s});
    // the layer wall patches are checked against the periodic patches in the SURFACE stage (an error, not a mesh change)
    return k;
}

// --------------------------------------------------------------------------------------- mesh digest (Gmsh model)
// What the later stages read from the Gmsh surface mesh, per CAD entity of dimension 0..2 in Gmsh's order.
static std::string surfaceMeshDigest(size_t* nNodes = nullptr, size_t* nTris = nullptr)
{
    Sha256 s;
    size_t nn = 0, nt = 0;
    for (int dim = 0; dim <= 2; ++dim)
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        for (auto& [d, t] : ents)
        {
            const int32_t dt[2] = {d, t};
            s.add(dt, sizeof dt);
            std::vector<std::size_t> tags;
            std::vector<double> xyz, uv;
            pm::kern::store().getNodes(tags, xyz, uv, d, t, false, true);
            s.addVec(tags), s.addVec(xyz), s.addVec(uv);
            nn += tags.size();
            std::vector<int> types;
            std::vector<std::vector<std::size_t>> et, en;
            pm::kern::store().getElements(types, et, en, d, t);
            s.addVec(types);
            for (size_t i = 0; i < types.size(); ++i)
            {
                s.addVec(et[i]), s.addVec(en[i]);
                if (types[i] == 2) nt += et[i].size();
            }
            if (std::getenv("PM_YUZEY_TANI")) // diagnostics: per-entity summary
            {
                Sha256 e;
                e.addVec(tags), e.addVec(xyz), e.addVec(uv);
                for (size_t i = 0; i < types.size(); ++i) e.addVec(et[i]), e.addVec(en[i]);
                std::printf("[SURFACE] tani varlik=%d/%d dugum=%zu param=%zu tip=%zu ozet=%s ilk=%zu %.17g %.17g %.17g eleman=%zu\n", d, t, tags.size(), uv.size(), types.size(), e.hex().substr(0, 12).c_str(),
                            tags.empty() ? 0 : tags[0], xyz.empty() ? 0 : xyz[0], xyz.empty() ? 0 : xyz[1], xyz.empty() ? 0 : xyz[2], et.empty() || et[0].empty() ? 0 : et[0][0]);
            }
            if (d >= 1)
            {
                int master = t;
                std::vector<std::size_t> a, b;
                std::vector<double> aff;
                pm::kern::store().getPeriodicNodes(d, t, master, a, b, aff, false);
                { // Gmsh keeps the pairs in a map ordered by node address: sort them by tag
                    std::vector<std::pair<std::size_t, std::size_t>> pr(a.size());
                    for (size_t i = 0; i < a.size() && i < b.size(); ++i) pr[i] = {a[i], b[i]};
                    std::sort(pr.begin(), pr.end());
                    for (size_t i = 0; i < pr.size(); ++i) a[i] = pr[i].first, b[i] = pr[i].second;
                }
                if (master != t && std::getenv("PM_YUZEY_TANI"))
                {
                    Sha256 e;
                    e.addVec(a), e.addVec(b), e.addVec(aff);
                    std::printf("[SURFACE] tani periyodik=%d/%d ana=%d cift=%zu ozet=%s\n", d, t, master, a.size(), e.hex().substr(0, 12).c_str());
                }
                if (master != t)
                {
                    const int32_t m = master;
                    s.add(&m, sizeof m);
                    s.addVec(a), s.addVec(b), s.addVec(aff);
                }
            }
        }
    }
    if (nNodes) *nNodes = nn;
    if (nTris) *nTris = nt;
    return s.hex();
}

static void gmshBoundingBox(double bb[6])
{
    const char* n[6] = {"General.MinX", "General.MinY", "General.MinZ", "General.MaxX", "General.MaxY", "General.MaxZ"};
    for (int i = 0; i < 6; ++i) pm::kern::session().getOptionNumber(n[i], bb[i]);
}

// raise Gmsh's node / element tag counters to the values of the saving run (Gmsh only ever raises them: a discrete
// point entity with one node / element carrying these tags is added and removed again)
static bool raiseMaxTags(std::size_t node, std::size_t elem)
{
    std::size_t cn = 0, ce = 0;
    pm::kern::store().getMaxNodeTag(cn);
    pm::kern::store().getMaxElementTag(ce);
    if (cn > node || ce > elem) return false;
    if (cn < node && ce < elem)
    {
        const int e = pm::kern::store().addDiscreteEntity(0);
        pm::kern::store().addNodes(0, e, {node}, {0, 0, 0});
        pm::kern::store().addElementsByType(e, 15, {elem}, {node});
        pm::kern::geom().removeEntities({{0, e}});
    }
    else if (cn != node || ce != elem) return false; // only one of them below: cannot be raised alone
    pm::kern::store().getMaxNodeTag(cn);
    pm::kern::store().getMaxElementTag(ce);
    return cn == node && ce == elem;
}

// exact node table of every CAD entity (only for models with periodic entities: gmsh::merge of the $Periodic section
// recomputes the slave nodes as images of the master nodes, which differs in the last bits from the meshed nodes)
static std::string nodeTable()
{
    bool periodic = false;
    for (int dim = 1; dim <= 2 && !periodic; ++dim)
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        for (auto& [d, t] : ents)
        {
            int master = t;
            std::vector<std::size_t> a, b;
            std::vector<double> aff;
            pm::kern::store().getPeriodicNodes(d, t, master, a, b, aff, false);
            if (master != t) { periodic = true; break; }
        }
    }
    std::string out;
    if (!periodic) return out;
    auto put = [&](const void* p, size_t n) { out.append(static_cast<const char*>(p), n); };
    for (int dim = 0; dim <= 2; ++dim)
    {
        pm::kern::vectorpair ents;
        pm::kern::geom().getEntities(ents, dim);
        for (auto& [d, t] : ents)
        {
            std::vector<std::size_t> tags;
            std::vector<double> xyz, uv;
            pm::kern::store().getNodes(tags, xyz, uv, d, t, false, true);
            const int32_t dt[2] = {d, t};
            const uint64_t n = tags.size(), nuv = uv.size();
            put(dt, sizeof dt), put(&n, sizeof n), put(&nuv, sizeof nuv);
            if (n) put(tags.data(), n * sizeof(std::size_t)), put(xyz.data(), 3 * n * sizeof(double));
            if (nuv) put(uv.data(), nuv * sizeof(double));
        }
    }
    return out;
}
// put the nodes back to the saved coordinates / parameters; returns the number of nodes changed, -1: table does not fit
static long restoreNodeTable(const std::string& tab)
{
    long changed = 0;
    size_t pos = 0;
    auto get = [&](void* p, size_t n) {
        if (pos + n > tab.size()) return false;
        std::memcpy(p, tab.data() + pos, n), pos += n;
        return true;
    };
    while (pos < tab.size())
    {
        int32_t dt[2];
        uint64_t n, nuv;
        if (!get(dt, sizeof dt) || !get(&n, sizeof n) || !get(&nuv, sizeof nuv)) return -1;
        if (n > tab.size() || nuv > tab.size()) return -1;
        std::vector<std::size_t> tags(n);
        std::vector<double> xyz(3 * n), uv(nuv);
        if ((n && (!get(tags.data(), n * sizeof(std::size_t)) || !get(xyz.data(), 3 * n * sizeof(double)))) || (nuv && !get(uv.data(), nuv * sizeof(double))))
            return -1;
        std::vector<std::size_t> t2;
        std::vector<double> x2, u2;
        pm::kern::store().getNodes(t2, x2, u2, dt[0], dt[1], false, true);
        if (t2 != tags || u2.size() != uv.size()) return -1;
        const size_t per = n ? nuv / n : 0;
        for (size_t i = 0; i < n; ++i)
        {
            bool same = std::memcmp(&x2[3 * i], &xyz[3 * i], 3 * sizeof(double)) == 0;
            if (per) same = same && std::memcmp(&u2[per * i], &uv[per * i], per * sizeof(double)) == 0;
            if (same) continue;
            pm::kern::store().setNode(tags[i], {xyz[3 * i], xyz[3 * i + 1], xyz[3 * i + 2]},
                                       per ? std::vector<double>(uv.begin() + per * i, uv.begin() + per * (i + 1)) : std::vector<double>());
            ++changed;
        }
    }
    return changed;
}

// ------------------------------------------------------------------------------------------------ pass-1 record
// The lines printed by surface pass 1 and its size field go through surfLog: in a run that saves the surface they are
// also kept (g_surfLog), so that a load run prints the same lines without meshing pass 1.
static std::string* g_surfLog = nullptr;
static void surfLog(const char* fmt, ...)
{
    char buf[1024];
    va_list ap;
    va_start(ap, fmt);
    const int k = std::vsnprintf(buf, sizeof buf, fmt, ap);
    va_end(ap);
    if (k <= 0) return;
    std::string big;
    const char* text = buf;
    if (k >= int(sizeof buf))
    {
        big.assign(size_t(k) + 1, '\0');
        va_start(ap, fmt);
        std::vsnprintf(&big[0], big.size(), fmt, ap);
        va_end(ap);
        text = big.c_str();
    }
    std::fputs(text, stdout);
    if (g_surfLog) g_surfLog->append(text, size_t(k));
}

// what a load run needs from pass 1 (see the head of this file)
struct Pass1Record
{
    std::string log;            // lines printed by pass 1 and its size field
    std::vector<int> planar;    // planar CAD faces (auto / local sizing)
    std::vector<int> graded;    // cfg.gradedFaces after the size field
    std::vector<double> pts, h; // faceSizing uniform / graded: carrier nodes (x y z) and sizes of the volume callback
    std::string encode() const
    {
        std::string o = "PMGECIS1 1\n";
        auto put = [&](const void* p, size_t n) { o.append(static_cast<const char*>(p), n); };
        auto vec = [&](const auto& v) {
            const uint64_t n = v.size();
            put(&n, sizeof n);
            if (n) put(v.data(), size_t(n) * sizeof(v[0]));
        };
        const uint64_t nl = log.size();
        put(&nl, sizeof nl), put(log.data(), log.size());
        vec(planar), vec(graded), vec(pts), vec(h);
        return o;
    }
    bool decode(const std::string& b)
    {
        const std::string head = "PMGECIS1 1\n";
        if (b.compare(0, head.size(), head) != 0) return false;
        size_t pos = head.size();
        auto get = [&](void* p, size_t n) {
            if (n > b.size() - pos) return false;
            std::memcpy(p, b.data() + pos, n), pos += n;
            return true;
        };
        auto vec = [&](auto& v) {
            uint64_t n = 0;
            if (!get(&n, sizeof n) || n > b.size() / sizeof(v[0])) return false;
            v.resize(size_t(n));
            return n == 0 || get(v.data(), size_t(n) * sizeof(v[0]));
        };
        uint64_t nl = 0;
        if (!get(&nl, sizeof nl) || nl > b.size()) return false;
        log.resize(size_t(nl));
        if (nl && !get(&log[0], size_t(nl))) return false;
        return vec(planar) && vec(graded) && vec(pts) && vec(h) && pts.size() == 3 * h.size() && pos == b.size();
    }
};

// The coarse full 2D mesh that replaces pass 1 in a load run: every curve and face meshed at the size L (Gmsh
// clamps all its sizes - callback, curvature, background fields - to [MeshSizeMin, MeshSizeMax] = L).  Gmsh warnings
// of this mesh are not printed (they do not belong to the run's own meshes), its errors are.  Returns "" when the
// mesh is complete (no Gmsh error, triangles on every CAD face), else the reason - the mesh is then cleared and the
// caller runs pass 1.
static std::string coarseSurfaceMesh(const std::vector<int>& faceTags, double L, size_t& nTris)
{
    nTris = 0;
    const char* opt[3] = {"Mesh.MeshSizeMin", "Mesh.MeshSizeMax", "General.Verbosity"};
    double old[3];
    for (int i = 0; i < 3; ++i) pm::kern::session().getOptionNumber(opt[i], old[i]);
    pm::kern::session().setOptionNumber("Mesh.MeshSizeMin", L), pm::kern::session().setOptionNumber("Mesh.MeshSizeMax", L);
    pm::kern::session().setOptionNumber("General.Verbosity", std::min(old[2], 1.0));
    std::string why;
    pm::kern::session().logStart();
    try
    {
        pm::kern::mesher().generate(2);
    }
    catch (const std::exception& e)
    {
        why = std::string("Gmsh: ") + e.what();
    }
    std::vector<std::string> msg;
    pm::kern::session().logGet(msg);
    pm::kern::session().logStop();
    for (int i = 0; i < 3; ++i) pm::kern::session().setOptionNumber(opt[i], old[i]);
    for (auto& m : msg)
        if (why.empty() && m.compare(0, 5, "Error") == 0) why = "Gmsh hatasi: " + m.substr(0, 160);
    for (int tag : faceTags)
    {
        if (!why.empty()) break;
        std::vector<std::size_t> et, en;
        pm::kern::store().getElementsByType(2, et, en, tag);
        if (et.empty()) why = "yuz " + std::to_string(tag) + " ucgensiz kaldi";
        nTris += et.size();
    }
    if (!why.empty()) pm::kern::store().clearMesh(), nTris = 0;
    return why;
}

// ------------------------------------------------------------------------------------------------- saved file
//   PMYUZEY 1\n  then "key value" header lines, "anahtar <k>=<v>" fingerprint lines, "son\n", then the MSH bytes
struct SurfaceReuse
{
    std::string loadFile, saveFile;
    KeyList keys;            // fingerprint of this run
    bool requested = false;  // surfaceLoad given
    bool fileOk = false;     // header / fingerprint / embedded mesh checked: may be loaded
    bool used = false;       // the pass-2 mesh was loaded
    std::string reason;      // why it was not used (ASCII, short)
    std::string msh;         // embedded MSH bytes
    std::string table;       // exact node table (periodic models): reading the $Periodic section moves slave nodes
    std::string pass1;       // pass-1 record (Pass1Record::encode); empty in files of earlier versions
    std::size_t maxNode = 0, maxElem = 0;
    std::string digest;
    long savedNodes = 0, savedTris = 0;
};

static std::string reuseKeyDiff(const KeyList& now, const std::map<std::string, std::string>& saved)
{
    std::vector<std::string> diff;
    std::set<std::string> seen;
    for (auto& [k, v] : now)
    {
        seen.insert(k);
        auto it = saved.find(k);
        if (it == saved.end() || it->second != v) diff.push_back(k);
    }
    for (auto& [k, v] : saved)
        if (!seen.count(k) && k != "tetThreads") diff.push_back(k); // files of earlier versions carry tetThreads (no effect on the surface)
    std::string r;
    for (size_t i = 0; i < diff.size() && i < 8; ++i) r += (i ? "," : "") + diff[i];
    if (diff.size() > 8) r += ",...";
    return r;
}

// reads and checks the saved file against this run (no Gmsh call): sets fileOk or reason
static void surfaceReuseCheck(SurfaceReuse& R)
{
    R.fileOk = false;
    std::error_code ec;
    const std::filesystem::path p = pmPath(R.loadFile);
    if (!std::filesystem::exists(p, ec)) { R.reason = "dosya yok"; return; }
    std::string data;
    if (!readWholeFile(p, data)) { R.reason = "dosya okunamadi"; return; }
    std::istringstream in(data);
    std::string line;
    if (!std::getline(in, line) || line != "PMYUZEY 1") { R.reason = "dosya bicimi taninmadi"; return; }
    std::map<std::string, std::string> head, saved;
    bool end = false;
    while (std::getline(in, line))
    {
        if (line == "son") { end = true; break; }
        const size_t sp = line.find(' ');
        if (sp == std::string::npos) { R.reason = "dosya bozuk (baslik)"; return; }
        const std::string key = line.substr(0, sp), val = line.substr(sp + 1);
        if (key == "anahtar")
        {
            const size_t eq = val.find('=');
            if (eq == std::string::npos) { R.reason = "dosya bozuk (anahtar)"; return; }
            saved[val.substr(0, eq)] = val.substr(eq + 1);
        }
        else head[key] = val;
    }
    if (!end) { R.reason = "dosya bozuk (eksik baslik)"; return; }
    const std::streamoff off = in.tellg();
    try
    {
        const size_t nMsh = std::stoull(head.at("msh_bayt")), nTab = std::stoull(head.at("tablo_bayt"));
        const size_t nP1 = head.count("gecis1_bayt") ? size_t(std::stoull(head.at("gecis1_bayt"))) : 0;
        if (off < 0 || size_t(off) + nMsh + nTab + nP1 != data.size()) { R.reason = "dosya bozuk (kesik veya fazla veri)"; return; }
        R.msh = data.substr(size_t(off), nMsh);
        R.table = data.substr(size_t(off) + nMsh, nTab);
        R.pass1 = data.substr(size_t(off) + nMsh + nTab);
        R.maxNode = std::stoull(head.at("en_buyuk_dugum")), R.maxElem = std::stoull(head.at("en_buyuk_eleman"));
        R.digest = head.at("ag_ozeti");
        R.savedNodes = std::stol(head.at("dugum")), R.savedTris = std::stol(head.at("ucgen"));
        Sha256 s;
        s.add(R.msh), s.add(R.table), s.add(R.pass1);
        if (s.hex() != head.at("veri_sha256")) { R.msh.clear(), R.pass1.clear(); R.reason = "dosya bozuk (ag verisi SHA-256 tutmuyor)"; return; }
    }
    catch (const std::exception&)
    {
        R.msh.clear();
        R.reason = "dosya bozuk (baslik degeri)";
        return;
    }
    // fingerprint: name the keys that differ (program / geometry first, they explain everything else)
    auto savedOf = [&](const std::string& k) { auto it = saved.find(k); return it == saved.end() ? std::string("?") : it->second; };
    std::map<std::string, std::string> now(R.keys.begin(), R.keys.end());
    if (savedOf("bicim") != now["bicim"]) R.reason = "kayit bicimi farkli";
    else if (savedOf("program.sha256") != now["program.sha256"] || savedOf("program.gmsh") != now["program.gmsh"])
        R.reason = "program farkli (baska bir polyMesher / Gmsh surumuyle kaydedilmis)";
    else if (savedOf("geometry.sha256") != now["geometry.sha256"]) R.reason = "geometri dosyasi degismis";
    else
    {
        const std::string d = reuseKeyDiff(R.keys, saved);
        if (!d.empty()) R.reason = "ayar degismis: " + d;
    }
    if (!R.reason.empty()) { R.msh.clear(), R.pass1.clear(); return; }
    R.fileOk = true;
}

static bool writeFileAtomic(const std::filesystem::path& p, const std::string& head, const std::string& body)
{
    std::error_code ec;
    if (p.has_parent_path()) std::filesystem::create_directories(p.parent_path(), ec);
    std::filesystem::path tmp = p;
    tmp += ".~yaziliyor";
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        if (!out) return false;
        out.write(head.data(), std::streamsize(head.size()));
        out.write(body.data(), std::streamsize(body.size()));
        out.flush();
        if (!out) { out.close(); std::filesystem::remove(tmp, ec); return false; }
    }
    std::filesystem::remove(p, ec); // Windows: rename does not replace an existing file
    std::filesystem::rename(tmp, p, ec);
    if (ec) { std::filesystem::remove(tmp, ec); return false; }
    return true;
}

// a temporary .msh next to the saved file (Gmsh picks the format from the extension; the folder of the saved file is
// writable by construction), else in the system temp folder
static std::string tempMshName(const std::string& base, const char* tag)
{
    return base + "." + tag + ".msh";
}

// replace the (cleared) pass-2 mesh by the saved one; false: not loaded (reason set; the caller meshes normally)
static bool surfaceReuseLoad(SurfaceReuse& R)
{
    R.used = false;
    if (!R.fileOk) return false;
    std::string tmp = tempMshName(R.loadFile, "~yukle");
    std::error_code ec;
    bool written = writeFileAtomic(pmPath(tmp), "", R.msh);
    if (!written)
    {
        tmp = (std::filesystem::temp_directory_path(ec) / ("polyMesher_yuzey_" + std::to_string(std::chrono::steady_clock::now().time_since_epoch().count()) + ".msh")).u8string();
        written = !ec && writeFileAtomic(pmPath(tmp), "", R.msh);
    }
    if (!written) { R.reason = "gecici ag dosyasi yazilamadi"; return false; }
    double bb0[6], bb1[6];
    gmshBoundingBox(bb0);
    try
    {
        pm::kern::session().merge(tmp);
    }
    catch (const std::exception& e)
    {
        std::filesystem::remove(pmPath(tmp), ec);
        R.reason = std::string("ag okunamadi (") + e.what() + ")";
        return false;
    }
    std::filesystem::remove(pmPath(tmp), ec);
    std::string().swap(R.msh); // the bytes are in Gmsh now: no second copy for the rest of the run
    gmshBoundingBox(bb1);
    if (!std::equal(bb0, bb0 + 6, bb1)) { R.reason = "yukleme Gmsh model kutusunu degistirdi"; return false; }
    if (!R.table.empty() && restoreNodeTable(R.table) < 0) { R.reason = "dugum tablosu yuklenen aga uymuyor"; return false; }
    std::string().swap(R.table);
    if (!raiseMaxTags(R.maxNode, R.maxElem)) { R.reason = "dugum / eleman numara sayaci kayittakine getirilemedi"; return false; }
    size_t nn = 0, nt = 0;
    if (surfaceMeshDigest(&nn, &nt) != R.digest) { R.reason = "yuklenen ag kayittaki ozetle ayni degil"; return false; }
    R.used = true;
    R.reason = "ayarlar, geometri ve program ayni";
    return true;
}

// write the current (pass-2) mesh with the fingerprint and the pass-1 record; returns "" or an error text
static std::string surfaceReuseSave(const SurfaceReuse& R, const std::string& pass1, long& bytes, size_t& nNodes, size_t& nTris)
{
    std::size_t maxNode = 0, maxElem = 0;
    pm::kern::store().getMaxNodeTag(maxNode);
    pm::kern::store().getMaxElementTag(maxElem);
    const std::string digest = surfaceMeshDigest(&nNodes, &nTris);
    const char* opt[4] = {"Mesh.Binary", "Mesh.SaveParametric", "Mesh.MshFileVersion", "Mesh.SaveAll"};
    const double want[4] = {1, 1, 4.1, 1};
    double old[4];
    for (int i = 0; i < 4; ++i) pm::kern::session().getOptionNumber(opt[i], old[i]), pm::kern::session().setOptionNumber(opt[i], want[i]);
    const std::string tmp = tempMshName(R.saveFile, "~kayit");
    std::error_code ec;
    std::string err;
    try
    {
        std::filesystem::path pp = pmPath(tmp);
        if (pp.has_parent_path()) std::filesystem::create_directories(pp.parent_path(), ec);
        pm::kern::session().write(tmp);
    }
    catch (const std::exception& e)
    {
        err = std::string("Gmsh yazamadi: ") + e.what();
    }
    for (int i = 0; i < 4; ++i) pm::kern::session().setOptionNumber(opt[i], old[i]);
    std::string msh;
    if (err.empty() && !readWholeFile(pmPath(tmp), msh)) err = "gecici ag dosyasi okunamadi";
    std::filesystem::remove(pmPath(tmp), ec);
    if (!err.empty()) return err;
    if (surfaceMeshDigest() != digest) return "yazma Gmsh agini degistirdi"; // never expected; reported
    const std::string table = nodeTable();
    Sha256 s;
    s.add(msh), s.add(table), s.add(pass1);
    std::ostringstream h;
    h << "PMYUZEY 1\n";
    h << "msh_bayt " << msh.size() << "\ntablo_bayt " << table.size() << "\ngecis1_bayt " << pass1.size() << "\nveri_sha256 " << s.hex()
      << "\nen_buyuk_dugum " << maxNode << "\nen_buyuk_eleman " << maxElem << "\nag_ozeti " << digest << "\ndugum " << nNodes << "\nucgen " << nTris << "\n";
    for (auto& [k, v] : R.keys) h << "anahtar " << k << "=" << v << "\n";
    h << "son\n";
    if (!writeFileAtomic(pmPath(R.saveFile), h.str(), msh + table + pass1)) return "dosya yazilamadi";
    bytes = long(h.str().size() + msh.size() + table.size() + pass1.size());
    return "";
}

// surfaceSave in a run that loaded the saved surface: the loaded file is copied (same mesh, same fingerprint)
static std::string surfaceReuseCopy(const SurfaceReuse& R, long& bytes)
{
    std::error_code ec;
    const std::filesystem::path a = pmPath(R.loadFile), b = pmPath(R.saveFile);
    if (std::filesystem::exists(b, ec) && std::filesystem::equivalent(a, b, ec))
    {
        bytes = long(std::filesystem::file_size(a, ec));
        return "";
    }
    std::string data;
    if (!readWholeFile(a, data)) return "yuklenen dosya okunamadi";
    if (!writeFileAtomic(b, "", data)) return "dosya yazilamadi";
    bytes = long(data.size());
    return "";
}

#endif

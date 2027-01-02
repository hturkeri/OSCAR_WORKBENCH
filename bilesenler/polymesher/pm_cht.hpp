// pm_cht.hpp - cok bolgeli (CHT: akiskan + kati) ag: cfg 'region' satirlari varsa polyMesher'in yonetici yolu.
// Belge: docs/cht_cok_bolge.md.  polyMesher.cpp icinden bir kez eklenir (Config, cadFaces, closestPoint, Vec3 tanimli iken).
//
// Akis (tek bolgeli yol degismez; 'region' satiri yoksa bu dosyanin hicbir kodu kosmaz):
//   1. CAD hazirligi (pm_chtprep.hpp): bolgeler ortak yuzlu .brep dosyalarina ayrilir, kismi ortusen yuzler bolunur.
//   2. Her katinin istedigi yuzey boyu (egrilik, bolge boyu, kalinlik) kendi yuzey gecis-1 kaydindan alinir (sizeRecordOnly);
//      ortak duvar iki tarafin isteginin KUCUGUYLE aglanir.
//   3. Bolgeler sirayla bu programin alt surecleriyle aglanir: once akiskanlar (ortak duvarda sinir tabakasi serbest),
//      sonra katilar.  Onceki bolge ortak duvari '.pmif' kaydina yazar, sonraki ayni yuzleri okur (interface... wall).
//   4. Agdan okunarak yapilan bagimsiz denetim: ortak yuzler bire bir, alan esit, normal ters; sonra constant/<bolge>/polyMesh,
//      mappedWall ciftleri, constant/regionProperties ve constant/cht_ag.json yazilir.
#pragma once
#include "pm_chtprep.hpp"
#include "pm_yerelboyut.hpp"

#ifdef PM_OCCT
namespace pmcht {
namespace fs = std::filesystem;

struct Group // iki bolge arasindaki ortak yuzlerin bir yama cifti
{
    int a = -1, b = -1;        // a: once aglanan (yazan), b: okuyan bolge
    std::string ua, ub;        // iki taraftaki kullanici yamasi ("" = verilmedi)
    std::string nameA, nameB;  // son yama adlari
    std::vector<int> facesA, facesB; // bolge CAD'indeki yuz numaralari (1'den)
    double area = 0, dCentre = 0, dArea = 0, dNormal = 0; // denetim sonucu
    long long n = 0;
};
struct Across // kati agda ortak duvardan karsi yuze kadar gecilen hucreler (alan agirlikli, yazilan agdan olculur)
{
    int r = -1, other = -1;          // kati bolge, duvarin arkasindaki bolge
    std::string patch;
    double share = 0;                // karsisinda yuz bulunan duvar alaninin payi
    double thickness = 0;            // ortanca kalinlik (m)
    int p10 = 0, p50 = 0;            // hucre sayisi: duvarin %10'unda en cok p10, yarisinda en cok p50
    double reached = 1;              // thicknessCells'i saglayan pay (istenmediyse 1)
};

inline std::vector<std::string> words(const std::string& l)
{
    std::istringstream s(l);
    std::vector<std::string> w;
    for (std::string x; s >> x;) w.push_back(x);
    return w;
}
inline std::string num(double v)
{
    char b[40];
    std::snprintf(b, sizeof b, "%.17g", v);
    return b;
}
inline void writeText(const fs::path& p, const std::string& s)
{
    std::ofstream o(p, std::ios::binary | std::ios::trunc);
    o << s;
    o.flush();
    if (!o) throw std::runtime_error("region: cannot write " + p.string());
}
inline std::string readText(const fs::path& p)
{
    std::ifstream i(p, std::ios::binary);
    if (!i) throw std::runtime_error("region: cannot read " + p.string());
    std::ostringstream s;
    s << i.rdbuf();
    return s.str();
}

// ---------------------------------------------------------------- yazilan agin denetim icin okunmasi (ascii / ikili)
struct DiskMesh
{
    struct P { std::string name, type; long long start = 0, n = 0; };
    std::vector<Vec3> pts;
    std::vector<long long> off, node; // yuz dugumleri (CSR)
    std::vector<P> patches;
    std::string boundary; // boundary dosyasinin metni
};
class FoamList // bir polyMesh dosyasi: basliktan sonra ardisik listeler
{
  public:
    explicit FoamList(const fs::path& p) : name_(p.string()), s_(readText(p))
    {
        const size_t e = s_.find('}');
        if (e == std::string::npos) fail();
        const std::string h = s_.substr(0, e);
        bin_ = h.find("binary;") != std::string::npos;
        wide_ = h.find("label=64") != std::string::npos;
        i_ = e + 1;
    }
    bool binary() const { return bin_; }
    long long integer()
    {
        while (i_ < s_.size() && !std::isdigit((unsigned char)s_[i_]) && s_[i_] != '-') ++i_;
        char* e = nullptr;
        const long long v = std::strtoll(s_.c_str() + i_, &e, 10);
        if (e == s_.c_str() + i_) fail();
        i_ = size_t(e - s_.c_str());
        return v;
    }
    double real()
    {
        while (i_ < s_.size() && (std::isspace((unsigned char)s_[i_]) || s_[i_] == '(' || s_[i_] == ')')) ++i_;
        char* e = nullptr;
        const double v = std::strtod(s_.c_str() + i_, &e);
        if (e == s_.c_str() + i_) fail();
        i_ = size_t(e - s_.c_str());
        return v;
    }
    std::vector<long long> labels() // ikili etiket listesi
    {
        const long long n = open();
        const size_t w = wide_ ? 8 : 4;
        std::vector<long long> v(static_cast<size_t>(n));
        if (n) need(size_t(n) * w);
        for (size_t k = 0; k < v.size(); ++k)
            if (wide_) std::memcpy(&v[k], s_.data() + i_ + 8 * k, 8);
            else { int32_t x; std::memcpy(&x, s_.data() + i_ + 4 * k, 4); v[k] = x; }
        i_ += v.size() * w;
        return v;
    }
    std::vector<Vec3> vectors() // ikili nokta listesi
    {
        const long long n = open();
        std::vector<Vec3> v(static_cast<size_t>(n));
        if (n) need(size_t(n) * 24);
        for (size_t k = 0; k < v.size(); ++k)
        {
            double x[3];
            std::memcpy(x, s_.data() + i_ + 24 * k, 24);
            v[k] = {x[0], x[1], x[2]};
        }
        i_ += v.size() * 24;
        return v;
    }

  private:
    long long open()
    {
        const long long n = integer();
        if (n < 0) fail();
        if (n) { i_ = s_.find('(', i_); if (i_ == std::string::npos) fail(); ++i_; }
        return n;
    }
    void need(size_t k) const { if (i_ + k > s_.size()) fail(); }
    [[noreturn]] void fail() const { throw std::runtime_error("region: damaged mesh file " + name_); }
    std::string name_, s_;
    size_t i_ = 0;
    bool bin_ = false, wide_ = false;
};
inline DiskMesh readMesh(const fs::path& dir)
{
    DiskMesh M;
    {
        FoamList f(dir / "points");
        if (f.binary()) M.pts = f.vectors();
        else
        {
            M.pts.resize(size_t(f.integer()));
            for (auto& p : M.pts) p.x = f.real(), p.y = f.real(), p.z = f.real();
        }
    }
    {
        FoamList f(dir / "faces");
        if (f.binary()) M.off = f.labels(), M.node = f.labels();
        else
        {
            const long long n = f.integer();
            M.off.push_back(0);
            for (long long k = 0; k < n; ++k)
            {
                const long long m = f.integer();
                for (long long j = 0; j < m; ++j) M.node.push_back(f.integer());
                M.off.push_back((long long)M.node.size());
            }
        }
    }
    M.boundary = readText(dir / "boundary");
    const size_t b0 = M.boundary.find('(', M.boundary.find('}'));
    DiskMesh::P p;
    std::string prev;
    std::istringstream s(b0 == std::string::npos ? "" : M.boundary.substr(b0 + 1));
    bool in = false;
    for (std::string w; s >> w;)
    {
        std::string v;
        if (w == "{") p = {}, p.name = prev, in = true;
        else if (w == "}") M.patches.push_back(p), in = false;
        else if (in && w == "type") s >> p.type, p.type = p.type.substr(0, p.type.find(';'));
        else if (in && w == "nFaces") s >> v, p.n = std::atoll(v.c_str());
        else if (in && w == "startFace") s >> v, p.start = std::atoll(v.c_str());
        else prev = w;
    }
    for (auto& q : M.patches)
        if (q.start < 0 || q.n < 0 || q.start + q.n >= (long long)M.off.size()) throw std::runtime_error("region: damaged boundary file in " + dir.string());
    return M;
}
inline std::vector<long long> readLabels(const fs::path& p) // owner / neighbour
{
    FoamList f(p);
    if (f.binary()) return f.labels();
    std::vector<long long> v(static_cast<size_t>(f.integer()));
    for (auto& x : v) x = f.integer();
    return v;
}
struct FaceGeo { Vec3 c, s; }; // alan agirlikli merkez, alan vektoru
inline FaceGeo faceGeo(const DiskMesh& M, long long f)
{
    const long long a = M.off[size_t(f)], b = M.off[size_t(f) + 1];
    auto P = [&](long long k) -> const Vec3& { return M.pts[size_t(M.node[size_t(k)])]; };
    Vec3 m{0, 0, 0};
    for (long long k = a; k < b; ++k) m = m + P(k);
    m = (1.0 / double(b - a)) * m;
    FaceGeo g{{0, 0, 0}, {0, 0, 0}};
    double w = 0;
    for (long long k = a; k < b; ++k)
    {
        const Vec3 &p = P(k), &q = P(k + 1 < b ? k + 1 : a);
        const Vec3 n = 0.5 * cross(p - m, q - m);
        const double l = mag(n);
        g.s = g.s + n, g.c = g.c + (l / 3.0) * (p + q + m), w += l;
    }
    g.c = w > 0 ? (1.0 / w) * g.c : m;
    return g;
}
// Duvar yuzlerinin merkezinden iceri dogru isin: hucre hucre karsi sinira kadar.  Karsi yuz duvara yaklasik paralel degilse
// (chtThickness ile ayni sinir: ~45 derece) o isin kalinlik sayilmaz.  Buyuk yamalarda esit aralikli en cok maxRays yuz.
inline void measureAcross(const DiskMesh& M, const std::vector<long long>& own, const std::vector<long long>& nei, int nWanted, Across& A)
{
    constexpr long long maxRays = 20000;
    constexpr int maxCells = 1000;
    const DiskMesh::P* P = nullptr;
    for (auto& p : M.patches) if (p.name == A.patch) P = &p;
    if (!P || P->n == 0) return;
    const size_t nF = own.size(), nI = nei.size();
    if (nF + 1 != M.off.size() || nI > nF) throw std::runtime_error("region: owner / neighbour do not fit the faces");
    long long nC = 0;
    for (long long c : own) nC = std::max(nC, c + 1);
    for (long long c : nei) nC = std::max(nC, c + 1);
    std::vector<long long> start(size_t(nC) + 1, 0), face(nF + nI);
    for (long long c : own) ++start[size_t(c) + 1];
    for (long long c : nei) ++start[size_t(c) + 1];
    for (size_t c = 0; c < size_t(nC); ++c) start[c + 1] += start[c];
    {
        auto at = start;
        for (size_t f = 0; f < nF; ++f) face[size_t(at[size_t(own[f])]++)] = (long long)f;
        for (size_t f = 0; f < nI; ++f) face[size_t(at[size_t(nei[f])]++)] = (long long)f;
    }
    struct Ray { double t, area; int n; };
    std::vector<Ray> ray;
    double all = 0, hit = 0, good = 0;
    const long long step = std::max(1LL, (P->n + maxRays - 1) / maxRays);
    for (long long f0 = P->start; f0 < P->start + P->n; f0 += step)
    {
        const FaceGeo g = faceGeo(M, f0);
        const double a = std::sqrt(dot(g.s, g.s));
        if (!(a > 0)) continue;
        all += a;
        const Vec3 d = (-1 / a) * g.s;
        Vec3 x = g.c;
        long long c = own[size_t(f0)], last = f0;
        double t = 0;
        for (int n = 1; n <= maxCells; ++n)
        {
            double best = 1e300, facing = 0;
            long long out = -1;
            for (long long k = start[size_t(c)]; k < start[size_t(c) + 1]; ++k)
            {
                const long long f = face[size_t(k)];
                if (f == last) continue;
                const FaceGeo q = faceGeo(M, f);
                const Vec3 nrm = (own[size_t(f)] == c ? 1.0 : -1.0) * q.s; // hucreden disari
                const double nd = dot(nrm, d), len = std::sqrt(dot(nrm, nrm));
                if (!(nd > 1e-9 * len)) continue;
                const double h = std::max(0.0, dot(nrm, q.c - x) / nd);
                if (h < best) best = h, out = f, facing = nd / len;
            }
            if (out < 0) break;
            t += best, x = x + best * d, last = out;
            if (size_t(out) >= nI)
            {
                if (facing > 0.7)
                {
                    ray.push_back({t, a, n});
                    hit += a;
                    if (n >= nWanted) good += a;
                }
                break;
            }
            c = own[size_t(out)] == c ? nei[size_t(out)] : own[size_t(out)];
        }
    }
    if (!(hit > 0)) return;
    A.share = hit / all, A.reached = good / hit;
    auto at = [&](double q) -> const Ray& {
        double s = 0;
        for (auto& y : ray) if ((s += y.area) >= q * hit) return y;
        return ray.back();
    };
    std::sort(ray.begin(), ray.end(), [](const Ray& p, const Ray& q) { return p.t < q.t; });
    A.thickness = at(0.5).t;
    std::sort(ray.begin(), ray.end(), [](const Ray& p, const Ray& q) { return p.n < q.n; });
    A.p10 = at(0.1).n, A.p50 = at(0.5).n;
}
// ortak duvar denetimi: iki yama bire bir, merkezler ust uste, alanlar esit, normaller ters.  Hata metni bos = gecti
inline std::string checkPair(const DiskMesh& A, const DiskMesh& B, Group& G)
{
    auto patch = [](const DiskMesh& M, const std::string& n) -> const DiskMesh::P* {
        for (auto& p : M.patches)
            if (p.name == n) return &p;
        return nullptr;
    };
    const auto *pa = patch(A, G.nameA), *pb = patch(B, G.nameB);
    if (!pa || !pb) return "yama agda yok";
    if (pa->n != pb->n || !pa->n) return "yuz sayisi farkli: " + std::to_string(pa->n) + " / " + std::to_string(pb->n);
    G.n = pa->n;
    std::vector<FaceGeo> gb;
    std::vector<int> ord;
    for (long long k = 0; k < pb->n; ++k) gb.push_back(faceGeo(B, pb->start + k)), ord.push_back(int(k));
    std::sort(ord.begin(), ord.end(), [&](int x, int y) { return gb[size_t(x)].c.x < gb[size_t(y)].c.x; });
    std::vector<char> used(gb.size(), 0);
    for (long long k = 0; k < pa->n; ++k)
    {
        const FaceGeo a = faceGeo(A, pa->start + k);
        const double S = mag(a.s), L = std::sqrt(S), tol = 1e-6 * L;
        auto it = std::lower_bound(ord.begin(), ord.end(), a.c.x - tol, [&](int x, double v) { return gb[size_t(x)].c.x < v; });
        int best = -1;
        double bd = tol;
        for (; it != ord.end() && gb[size_t(*it)].c.x <= a.c.x + tol; ++it)
            if (const double d = mag(gb[size_t(*it)].c - a.c); d <= bd) bd = d, best = *it;
        if (best < 0) return "karsiligi olmayan yuz (merkez " + num(a.c.x) + " " + num(a.c.y) + " " + num(a.c.z) + ")";
        if (used[size_t(best)]++) return "bir yuz iki kez eslesti";
        const FaceGeo& b = gb[size_t(best)];
        G.area += S;
        G.dCentre = std::max(G.dCentre, L > 0 ? bd / L : 0.0);
        G.dArea = std::max(G.dArea, S > 0 ? std::abs(mag(b.s) - S) / S : 0.0);
        G.dNormal = std::max(G.dNormal, S > 0 ? mag(a.s + b.s) / S : 0.0);
    }
    if (G.dArea > 1e-6) return "alan farki " + num(G.dArea);
    if (G.dNormal > 1e-6) return "normaller ters degil (fark " + num(G.dNormal) + ")";
    return "";
}

// ---------------------------------------------------------------- yonetici
struct Runner
{
    Config& cfg;
    fs::path cfgPath, caseDir, work;
    std::vector<std::vector<std::string>> lines; // cfg satirlari (yorumsuz sozcukler)
    std::vector<std::string> rawLines;
    std::vector<Config::Region> reg;              // aglama sirasinda: once akiskanlar
    std::map<int, std::string> userPatch;         // asil yuz -> cfg 'patch' adi (defaultPatch degil)
    std::map<std::string, std::string> patchType;
    std::vector<std::pair<int, std::string>> boi; // boiBody volume: hacim -> dosya
    pm::mimesh::ChtPrepResult prep;
    std::vector<Group> groups;
    std::vector<std::map<std::string, std::vector<int>>> outer;               // bolge: ortak olmayan yama -> yuzler
    std::vector<std::map<std::string, std::vector<std::string>>> nameOf;      // bolge: kullanici adi -> bolgedeki yama adlari
    std::vector<std::vector<std::string>> layered;                             // bolge: sinir tabakasi konan yamalar
    double hMin = 0, hMax = 0;
    struct Done { std::string result; long long cells = 0; double nonOrtho = 0, skew = 0, sec = 0; };
    std::vector<Done> done;
    std::vector<std::string> childFlags;

    explicit Runner(Config& c) : cfg(c) {}
    fs::path dir(size_t r) const { return work / reg[r].name; }
    double maxOf(size_t r) const { return reg[r].hMax > 0 ? reg[r].hMax : hMax; }
    double minOf(size_t r) const { return std::min(reg[r].hMin > 0 ? reg[r].hMin : hMin, maxOf(r)); }

    void check()
    {
        if (cfg.mesher != "mimesh") throw std::runtime_error("region: multi-region meshing needs 'mesher mimesh'");
        if (cfg.foamCase.empty()) throw std::runtime_error("region: multi-region meshing needs 'output openfoam <case>'");
        if (!cfg.surfaceOnly.empty()) throw std::runtime_error("region: not with surfaceOnly");
        if (!cfg.ifaceRead.empty() || !cfg.ifaceWrite.empty()) throw std::runtime_error("region: not together with interfaceWrite / interfaceRead");
        if (!cfg.fluentFile.empty()) std::printf("UYARI: cok bolgeli agda Fluent .msh yazilmaz ('output fluent' atlandi)\n");
        if (!cfg.surfaceLoad.empty() || !cfg.surfaceSave.empty()) std::printf("UYARI: surfaceLoad / surfaceSave cok bolgeli agda kullanilmaz (atlandi)\n");
        if (cfg.nLayers > 0 && !cfg.layerPatches.empty() && !cfg.layerFirst) throw std::runtime_error("region: needs layerMethod first");
        int nf = 0, ns = 0;
        std::set<std::string> names;
        std::map<int, std::string> of;
        for (auto& r : cfg.regions)
        {
            (r.fluid ? nf : ns)++;
            if (!names.insert(r.name).second) throw std::runtime_error("region " + r.name + ": defined twice");
            for (int v : r.volumes)
                if (!of.insert({v, r.name}).second) throw std::runtime_error("region " + r.name + ": volume " + std::to_string(v) + " already belongs to " + of[v]);
        }
        if (!nf || !ns) throw std::runtime_error("region: at least one fluid and one solid region are needed");
    }

    void geometry()
    {
        pm::kern::vectorpair imp, vols;
        auto& G = pm::kern::geom();
        G.importShapes(cfg.geometry, imp);
        G.synchronize();
        G.getEntities(vols, 3);
        std::set<int> have, boiV;
        for (auto& [d, v] : vols) have.insert(v);
        for (auto& b : cfg.boiBodies)
            if (b.file.empty()) boiV.insert(b.volume);
        for (auto& r : cfg.regions)
            for (int v : r.volumes)
            {
                if (!have.count(v)) throw std::runtime_error("region " + r.name + ": the geometry has no volume " + std::to_string(v) + " (see polyMesher --list)");
                if (boiV.count(v)) throw std::runtime_error("region " + r.name + ": volume " + std::to_string(v) + " is a boiBody volume");
                have.erase(v);
            }
        for (int v : boiV) have.erase(v);
        if (!have.empty())
        {
            std::string s;
            for (int v : have) s += " " + std::to_string(v);
            throw std::runtime_error("region: volume(s)" + s + " belong to no region (give every volume to a 'region' line, or use 'boiBody volume')");
        }
        // cfg 'patch' satirlari: faces | label | near, tek bolgeli yolla ayni anlam (sonraki satir kazanir)
        std::vector<CadFace> faces = cadFaces();
        std::set<int> tags;
        for (auto& f : faces) tags.insert(f.tag);
        for (auto& pd : cfg.patches)
        {
            if (!patchType.count(pd.name)) patchType[pd.name] = pd.type;
            for (int t : pd.faces)
            {
                if (!tags.count(t)) throw std::runtime_error("patch " + pd.name + ": no face " + std::to_string(t));
                userPatch[t] = pd.name;
            }
            for (auto& lab : pd.labels)
                for (auto& f : faces)
                    if (f.name.find(lab) != std::string::npos) userPatch[f.tag] = pd.name;
            for (Vec3 q : pd.near)
            {
                int best = 0;
                double bd = 1e300;
                for (auto& f : faces)
                {
                    Vec3 c = q;
                    if (closestPoint(2, f.tag, c) && mag(c - q) < bd) bd = mag(c - q), best = f.tag;
                }
                if (!best) throw std::runtime_error("patch " + pd.name + ": 'near' found no face");
                userPatch[best] = pd.name;
            }
        }
        double b[6];
        G.getBoundingBox(-1, -1, b[0], b[1], b[2], b[3], b[4], b[5]);
        const double bb = std::max({b[3] - b[0], b[4] - b[1], b[5] - b[2]});
        hMax = cfg.maxSize > 0 ? cfg.maxSize : bb / 40, hMin = cfg.minSize > 0 ? cfg.minSize : bb / 1024; // tek bolgeli yolun varsayilanlari

        std::error_code ec;
        fs::remove_all(work, ec); // yalniz bu programin calisma dizini
        fs::create_directories(work);
        for (int v : boiV) boi.push_back({v, (work / ("boi_" + std::to_string(v) + ".brep")).string()});
        for (bool fluid : {true, false})
            for (auto& r : cfg.regions)
                if (r.fluid == fluid) reg.push_back(r);
        std::vector<pm::mimesh::ChtPrepRegion> in;
        for (size_t r = 0; r < reg.size(); ++r)
        {
            fs::create_directories(dir(r));
            in.push_back({reg[r].name, reg[r].volumes, (dir(r) / "bolge.brep").string(), !reg[r].fluid});
        }
        std::string err;
        if (!pm::mimesh::chtPrepare(cfg.geometry, in, boi, cfg.regionTol, prep, err)) throw std::runtime_error("region: " + err);
        if (!prep.split.empty())
        {
            std::string s;
            for (int t : prep.split) s += " " + std::to_string(t);
            std::printf("[CHT] kismen ortusen yuzler bolundu (asil yuz):%s\n", s.c_str());
        }
    }

    void name()
    {
        const size_t nR = reg.size();
        auto user = [&](int f) { auto it = userPatch.find(f); return it == userPatch.end() ? std::string() : it->second; };
        outer.assign(nR, {}), nameOf.assign(nR, {});
        std::map<std::tuple<int, int, std::string, std::string>, size_t> id;
        std::vector<std::map<std::string, std::set<int>>> where(nR); // bolge: kullanici adi -> {grup | -1: ortak degil}
        for (size_t r = 0; r < nR; ++r)
            for (size_t i = 0; i < prep.faces[r].size(); ++i)
            {
                const auto& f = prep.faces[r][i];
                const std::string u = user(f.origin);
                if (f.other < 0)
                {
                    const std::string n = u.empty() ? cfg.defaultPatch : u;
                    outer[r][n].push_back(int(i) + 1), where[r][n].insert(-1);
                    continue;
                }
                if (f.other < int(r)) continue; // yazan taraftan eklenir
                if (reg[r].fluid && reg[size_t(f.other)].fluid)
                    throw std::runtime_error("region: fluid regions " + reg[r].name + " and " + reg[size_t(f.other)].name + " touch each other; make them one region or put a solid between");
                const std::string u2 = user(prep.faces[size_t(f.other)][size_t(f.otherFace)].origin);
                const auto [it, isNew] = id.insert({{int(r), f.other, u, u2}, groups.size()});
                if (isNew) groups.push_back({int(r), f.other, u, u2, "", "", {}, {}, 0, 0, 0, 0, 0});
                Group& G = groups[it->second];
                G.facesA.push_back(int(i) + 1), G.facesB.push_back(f.otherFace + 1);
                if (!u.empty()) where[r][u].insert(int(it->second));
                if (!u2.empty()) where[size_t(f.other)][u2].insert(int(it->second));
            }
        // adlar: kullanici yamasi yalniz bu ortak duvardaysa kendi adi, degilse <ad>_to_<bolge>; ad verilmediyse <bolge>_to_<bolge>
        std::vector<std::set<std::string>> taken(nR);
        for (size_t r = 0; r < nR; ++r)
            for (auto& [n, l] : outer[r]) taken[r].insert(n);
        for (size_t k = 0; k < groups.size(); ++k)
            for (int side = 0; side < 2; ++side)
            {
                Group& G = groups[k];
                const size_t r = size_t(side ? G.b : G.a), q = size_t(side ? G.a : G.b);
                const std::string &u = side ? G.ub : G.ua, &u2 = side ? G.ua : G.ub;
                std::string n = u.empty() ? reg[r].name + "_to_" + reg[q].name : where[r][u].size() == 1 ? u : u + "_to_" + reg[q].name;
                if (taken[r].count(n) && !u2.empty()) n += "_" + u2;
                const std::string base = n;
                for (int j = 2; taken[r].count(n); ++j) n = base + "_" + std::to_string(j);
                taken[r].insert(n);
                (side ? G.nameB : G.nameA) = n;
                for (auto& pd : cfg.periodics)
                    if (!u.empty() && (pd.a == u || pd.b == u))
                        throw std::runtime_error("region: a face of the periodic patch " + u + " touches region " + reg[q].name + " (the shared wall cannot be periodic)");
            }
        for (size_t r = 0; r < nR; ++r)
        {
            for (auto& [n, l] : outer[r]) nameOf[r][n].push_back(n);
            for (auto& G : groups)
                for (int side = 0; side < 2; ++side)
                    if ((side ? G.b : G.a) == int(r))
                    {
                        const std::string &u = side ? G.ub : G.ua, &n = side ? G.nameB : G.nameA;
                        nameOf[r][u.empty() ? cfg.defaultPatch : u].push_back(n); // ad verilmeyen yuzler tek bolgeli yoldaki gibi defaultPatch sayilir
                        if (n != u) nameOf[r][n].push_back(n);
                    }
        }
        for (auto& p : cfg.layerPatches)
        {
            bool fl = false, so = false;
            for (size_t r = 0; r < nR; ++r)
                if (nameOf[r].count(p)) (reg[r].fluid ? fl : so) = true;
            if (!fl && !so) throw std::runtime_error("layers: unknown patch '" + p + "' (patches of the regions: see the [CHT] lines)");
            if (!fl) std::printf("UYARI: layers: %s yalniz kati bolgede; katilara sinir tabakasi konmaz\n", p.c_str());
        }
        layers();
        for (size_t r = 0; r < nR; ++r)
        {
            std::printf("[CHT] bolge %s: %s, hacim", reg[r].name.c_str(), reg[r].fluid ? "akiskan" : "kati");
            for (int v : reg[r].volumes) std::printf(" %d", v);
            std::printf(", %zu yuz, V=%g, minSize %g, maxSize %g\n", prep.faces[r].size(), prep.volume[r], minOf(r), maxOf(r));
        }
        for (auto& G : groups)
        {
            double a = 0, t = 1e300;
            for (size_t i = 0; i < G.facesA.size(); ++i)
            {
                a += prep.faces[size_t(G.a)][size_t(G.facesA[i] - 1)].area;
                if (const double x = prep.faces[size_t(G.b)][size_t(G.facesB[i] - 1)].thickness; x > 0) t = std::min(t, x);
            }
            std::printf("[CHT] ortak duvar %s.%s <-> %s.%s: %zu yuz, alan %g", reg[size_t(G.a)].name.c_str(), G.nameA.c_str(), reg[size_t(G.b)].name.c_str(),
                        G.nameB.c_str(), G.facesA.size(), a);
            if (t < 1e299) std::printf(", %s kalinligi en az %g", reg[size_t(G.b)].name.c_str(), t);
            std::printf("\n");
        }
    }

    // Sinir tabakasi konan yamalar.  Tabakali bir duvara komsu tabakasiz duvarda katman sutunlarinin yan yuzleri durur; kati
    // tarafin orada bu yuzlerin karsiligi yoktur.  Bu yuzden tabakali duvara degen ortak duvarlar da tabaka alir.
    void layers()
    {
        layered.assign(reg.size(), {});
        if (cfg.nLayers <= 0) return;
        for (size_t r = 0; r < reg.size(); ++r)
        {
            if (!reg[r].fluid) continue;
            std::vector<std::string> L = mapNames(r, cfg.layerPatches, 0);
            if (L.empty()) continue;
            std::map<std::string, std::set<int>> edges; // yama -> sinir kenarlari
            auto add = [&](const std::string& n, const std::vector<int>& f) {
                for (int t : f) edges[n].insert(prep.faces[r][size_t(t - 1)].edges.begin(), prep.faces[r][size_t(t - 1)].edges.end());
            };
            for (auto& [n, f] : outer[r]) add(n, f);
            std::vector<std::string> shared;
            for (auto& G : groups)
                if (G.a == int(r)) add(G.nameA, G.facesA), shared.push_back(G.nameA);
            for (size_t k = 0; k < L.size(); ++k) // L buyurken
                for (auto& n : shared)
                {
                    if (std::find(L.begin(), L.end(), n) != L.end()) continue;
                    const auto& e = edges[L[k]];
                    if (std::none_of(edges[n].begin(), edges[n].end(), [&](int x) { return e.count(x) > 0; })) continue;
                    L.push_back(n);
                    std::printf("[CHT] bolge %s: %s tabakali %s duvarina komsu, ona da sinir tabakasi kondu (ortak duvarda tabaka yarida kesilemez)\n",
                                reg[r].name.c_str(), n.c_str(), L[k].c_str());
                }
            layered[r] = L;
        }
    }

    std::vector<std::string> mapNames(size_t r, const std::vector<std::string>& w, size_t from) const
    {
        std::vector<std::string> o;
        for (size_t i = from; i < w.size(); ++i)
            if (auto it = nameOf[r].find(w[i]); it != nameOf[r].end())
                for (auto& n : it->second)
                    if (std::find(o.begin(), o.end(), n) == o.end()) o.push_back(n);
        return o;
    }
    static std::string join(const std::vector<std::string>& w, size_t a, size_t b)
    {
        std::string s;
        for (size_t i = a; i < b && i < w.size(); ++i) s += (i > a ? " " : "") + w[i];
        return s;
    }

    // bolgenin cfg metni; sizeOnly: yalniz boyut kaydi (ortak duvar anahtarlari ve cikti yok)
    std::string regionCfg(size_t r, bool sizeOnly) const
    {
        static const std::set<std::string> skip = {"geometry", "output", "patch", "periodic", "defaultPatch", "region", "regionTolerance", "regionCheck", "regionName",
            "interfaceWrite", "interfaceRead", "a0InterfaceWrite", "a0InterfaceRead", "interfaceSnap", "surfaceLoad", "surfaceSave", "surfaceOnly", "blRecord",
            "runRecord", "capRecord", "debugFile", "minSize", "maxSize", "sizeRecordRead", "sizeRecordWrite", "sizeRecordOnly"};
        std::ostringstream o;
        o << "# polyMesher (region " << reg[r].name << "): otomatik yazildi, elle duzenlemeyin; asil cfg " << cfgPath.filename().string() << "\ngeometry bolge.brep\n";
        std::set<std::string> have;
        for (size_t i = 0; i < lines.size(); ++i)
        {
            const auto& w = lines[i];
            const std::string& k = w[0];
            if (skip.count(k)) continue;
            if (k == "maxCellSize" && reg[r].hCell > 0) continue;
            if (k == "layers")
            {
                size_t p = 0;
                while (p < w.size() && w[p] != "patches") ++p;
                const auto& n = layered[r];
                if (!n.empty()) o << join(w, 0, p) << " patches " << join(n, 0, n.size()) << "\n";
                continue;
            }
            if (k == "faceSize" && w.size() == 3)
            {
                for (auto& n : mapNames(r, {w[1]}, 0)) o << "faceSize " << n << " " << w[2] << "\n";
                continue;
            }
            if (k == "gapCells")
            {
                const auto p = size_t(std::find(w.begin(), w.end(), "patches") - w.begin());
                const auto n = mapNames(r, w, p + 1);
                if (p == w.size()) o << join(w, 0, p) << "\n";
                else if (!n.empty()) o << join(w, 0, p) << " patches " << join(n, 0, n.size()) << "\n";
                continue;
            }
            if (k == "boiBody")
            {
                if (w.size() == 4 && w[1] == "volume")
                    for (auto& [v, f] : boi)
                    {
                        if (std::to_string(v) == w[2]) o << "boiBody file \"" << fs::absolute(f).generic_string() << "\" " << w[3] << "\n";
                    }
                continue; // 'boiBody file': asagida, cozulmus yolla
            }
            if (k == "bodySize" && w.size() == 3)
            {
                if (std::find(reg[r].volumes.begin(), reg[r].volumes.end(), std::atoi(w[1].c_str())) == reg[r].volumes.end()) continue;
                if (prep.nSolids[r] != 1 || reg[r].volumes.size() != 1)
                    throw std::runtime_error("region " + reg[r].name + ": bodySize needs a region of one volume (use 'maxSize' on the region line)");
                o << "bodySize 1 " << w[2] << "\n";
                continue;
            }
            o << rawLines[i] << "\n";
        }
        for (auto& b : cfg.boiBodies)
            if (!b.file.empty()) o << "boiBody file \"" << fs::absolute(b.file).generic_string() << "\" " << num(b.size) << "\n";
        o << "minSize " << num(minOf(r)) << "\nmaxSize " << num(maxOf(r)) << "\n";
        if (reg[r].hCell > 0) o << "maxCellSize " << num(reg[r].hCell) << "\n";
        auto patch = [&](const std::string& n, const std::string& type, const std::vector<int>& f) {
            o << "patch " << n << " type " << type << " faces";
            for (int t : f) o << " " << t;
            o << "\n";
            have.insert(n);
        };
        for (auto& [n, f] : outer[r]) patch(n, patchType.count(n) ? patchType.at(n) : "wall", f);
        for (auto& G : groups)
            if (G.a == int(r)) patch(G.nameA, "wall", G.facesA);
            else if (G.b == int(r)) patch(G.nameB, "wall", G.facesB);
        o << "defaultPatch " << cfg.defaultPatch << "\n";
        for (size_t i = 0; i < lines.size(); ++i)
            if (lines[i][0] == "periodic" && lines[i].size() > 2)
            {
                const bool a = have.count(lines[i][1]), b = have.count(lines[i][2]);
                if (a != b) throw std::runtime_error("region " + reg[r].name + ": only one side of the periodic pair " + lines[i][1] + " / " + lines[i][2] + " lies on this region");
                if (a) o << rawLines[i] << "\n";
            }
        o << "regionName " << reg[r].name << "\n";
        if (sizeOnly)
        {
            o << "sizeRecordWrite istek.pmb\nsizeRecordOnly on\noutput openfoam vaka\n";
            return o.str();
        }
        if (fs::exists(dir(r) / "boyut.pmb")) o << "sizeRecordRead boyut.pmb\n";
        for (size_t k = 0; k < groups.size(); ++k)
            if (groups[k].a == int(r)) o << "interfaceWrite " << groups[k].nameA << " ../ortak_" << k + 1 << ".pmif wall\n";
            else if (groups[k].b == int(r)) o << "interfaceRead " << groups[k].nameB << " ../ortak_" << k + 1 << ".pmif wall\n";
        o << "output openfoam vaka\n";
        return o.str();
    }

    int child(size_t r, const std::string& cfgName) const
    {
        std::fflush(stdout);
        std::vector<std::string> a{cfgName};
        a.insert(a.end(), childFlags.begin(), childFlags.end());
        const int rc = pm::mimesh::chtRunSelf(a, fs::absolute(dir(r)).string());
        if (rc == -1) throw std::runtime_error("region " + reg[r].name + ": the child process could not be started");
        return rc;
    }

    // kalinlik istegi (n hucre): h <= 0.85 t / (n - 1).  Kati agi her yuzde bir yari hucreyle baslar (n = 2 kendiliginden
    // saglanir); katsayi 1 mm levhada olculdu (docs/cht_cok_bolge.md): n = 3 her yerde, n = 4 ve 5 isinlarin %90'inda
    double thicknessLimit(size_t r, size_t face) const
    {
        const double t = prep.faces[r][face].thickness;
        return reg[r].nThick >= 3 && t > 0 ? 0.85 * t / (reg[r].nThick - 1) : 0;
    }

    void sizes()
    {
        const size_t nR = reg.size();
        std::vector<std::map<int, double>> own(nR); // bolge: yuz -> kendi istedigi boy
        std::vector<std::map<int, double>> lim(nR); // bolge: yuz -> en buyuk boy (komsunun ve kalinligin istegi)
        auto put = [&](size_t r, int f, double h) {
            auto [it, isNew] = lim[r].insert({f, h});
            if (!isNew) it->second = std::min(it->second, h);
        };
        const bool record = !cfg.localFaces && (cfg.uniformFaces || cfg.autoFaces);
        for (size_t r = 0; r < nR; ++r)
        {
            std::map<int, double> want;
            double hThin = 1e300;
            for (size_t i = 0; i < prep.faces[r].size(); ++i)
                if (const double h = thicknessLimit(r, i); h > 0) want[int(i) + 1] = h, hThin = std::min(hThin, h);
            double floor = minOf(r);
            for (auto& G : groups)
                if (G.b == int(r)) floor = std::max(floor, minOf(size_t(G.a)));
            if (hThin < floor)
                std::printf("[CHT] bolge %s: en ince yerde thicknessCells %d icin yuzey boyu %.3g gerekir, minSize %.3g ile sinirli; ulasilan hucre sayisi agdan olculup sonda yazilir\n",
                            reg[r].name.c_str(), reg[r].nThick, hThin, floor);
            bool reads = false, writes = false;
            for (auto& G : groups) reads = reads || G.b == int(r), writes = writes || G.a == int(r);
            if ((reads || writes) && record)
            {
                std::printf("\n[CHT] bolge %s: kendi yuzey boylari\n", reg[r].name.c_str());
                writeText(dir(r) / "istek.cfg", regionCfg(r, true));
                if (const int rc = child(r, "istek.cfg")) throw std::runtime_error("region " + reg[r].name + ": the surface size request failed (exit code " + std::to_string(rc) + ", see above)");
                for (auto& [f, h] : pmyerel::boyutOku((dir(r) / "istek.pmb").string()).faceH)
                {
                    const auto it = want.find(f);
                    want[f] = it == want.end() ? h : std::min(it->second, h);
                    own[r][f] = h;
                }
            }
            else if (reads)
                for (size_t i = 0; i < prep.faces[r].size(); ++i)
                    want[int(i) + 1] = want.count(int(i) + 1) ? std::min(want[int(i) + 1], maxOf(r)) : maxOf(r);
            for (auto& [f, h] : want)
            {
                const auto& x = prep.faces[r][size_t(f - 1)];
                if (x.other >= 0 && x.other < int(r)) put(size_t(x.other), x.otherFace + 1, h); // ortak duvari yazan taraf
                if (thicknessLimit(r, size_t(f - 1)) > 0) put(r, f, h);
            }
        }
        for (size_t r = 0; r < nR; ++r)
        {
            // bolgenin kendi boyundan kucuk olmayan sinir yazilmaz: komsusu daha ince istemeyen bolge, tek basina aglandigindaki agi alir
            for (auto it = lim[r].begin(); it != lim[r].end();)
            {
                const auto o = own[r].find(it->first);
                it = o != own[r].end() && it->second >= 0.95 * o->second ? lim[r].erase(it) : std::next(it);
            }
            if (lim[r].empty()) continue;
            std::string s = "PMBOYUT 1\n";
            for (auto& [f, h] : lim[r]) s += "M " + std::to_string(f) + " " + num(h) + "\n";
            writeText(dir(r) / "boyut.pmb", s + "end\n");
        }
    }

    void mesh()
    {
        done.resize(reg.size());
        for (size_t r = 0; r < reg.size(); ++r)
        {
            std::printf("\n[CHT] bolge %zu/%zu aglaniyor: %s (%s)\n", r + 1, reg.size(), reg[r].name.c_str(), reg[r].fluid ? "akiskan" : "kati");
            writeText(dir(r) / "bolge.cfg", regionCfg(r, false));
            const auto t0 = std::chrono::steady_clock::now();
            const int rc = child(r, "bolge.cfg");
            Done& d = done[r];
            d.sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
            // gecersiz ag cikis kodu 1 verir ama yazilir: incelenebilsin diye devam edilir, sonuc 'MESH INVALID' olur
            const fs::path res = dir(r) / "vaka" / "sonuc.txt";
            if (rc && !(rc == 1 && fs::exists(res)))
                throw std::runtime_error("region " + reg[r].name + ": meshing failed (exit code " + std::to_string(rc) + ", see the messages above)");
            std::istringstream s(readText(res)); // <durum> <hucre> <nonOrtho> <skewness>
            if (!(s >> d.result >> d.cells >> d.nonOrtho >> d.skew)) throw std::runtime_error("region " + reg[r].name + ": no result file");
        }
    }

    // bolge aglarini vakaya yerlestirir; donus: butun ortak duvarlar bire bir
    bool finish()
    {
        const size_t nR = reg.size();
        std::vector<DiskMesh> M;
        for (size_t r = 0; r < nR; ++r) M.push_back(readMesh(dir(r) / "vaka" / "constant" / "polyMesh"));
        bool ok = true;
        std::printf("\n[CHT] ortak duvar denetimi (yazilan aglardan)\n");
        for (auto& G : groups)
        {
            const std::string e = checkPair(M[size_t(G.a)], M[size_t(G.b)], G);
            std::printf("[CHT] %s.%s <-> %s.%s: ", reg[size_t(G.a)].name.c_str(), G.nameA.c_str(), reg[size_t(G.b)].name.c_str(), G.nameB.c_str());
            if (e.empty())
                std::printf("%lld / %lld yuz bire bir, alan %.6g m2, en buyuk fark: merkez %.2g, alan %.2g, normal %.2g (goreli) - GECTI\n", G.n, G.n, G.area, G.dCentre, G.dArea,
                            G.dNormal);
            else std::printf("KALDI: %s\n", e.c_str()), ok = false;
        }
        std::vector<Across> across;
        for (size_t r = 0; r < nR; ++r)
        {
            if (reg[r].fluid) continue;
            const fs::path pm = dir(r) / "vaka" / "constant" / "polyMesh";
            const auto own = readLabels(pm / "owner"), nei = readLabels(pm / "neighbour");
            for (auto& G : groups)
                if (G.a == int(r) || G.b == int(r))
                {
                    Across A;
                    A.r = int(r), A.other = G.a == int(r) ? G.b : G.a, A.patch = G.a == int(r) ? G.nameA : G.nameB;
                    measureAcross(M[r], own, nei, reg[r].nThick, A);
                    across.push_back(A);
                }
        }
        if (!across.empty()) std::printf("\n[CHT] kati kalinligi boyunca hucre sayisi (yazilan agdan)\n");
        for (auto& A : across)
        {
            const auto& R = reg[size_t(A.r)];
            if (!(A.share > 0)) { std::printf("[CHT] %s.%s: karsisinda yuz yok, kalinlik olculmedi\n", R.name.c_str(), A.patch.c_str()); continue; }
            std::printf("[CHT] %s.%s: ortanca kalinlik %.3g m, hucre ortanca %d, alanin %%10'unda en cok %d; olculen alan %%%.0f", R.name.c_str(), A.patch.c_str(), A.thickness, A.p50, A.p10,
                        100 * A.share);
            if (R.nThick) std::printf("; en az %d hucre: alanin %%%.1f'i", R.nThick, 100 * A.reached);
            std::printf("\n");
            if (R.nThick && A.reached < 0.9)
                std::printf("UYARI: bolge %s, duvar %s: thicknessCells %d olculen alanin %%%.1f'inde saglanamadi (minSize ya da maxSize'i kucultun)\n", R.name.c_str(), A.patch.c_str(), R.nThick,
                            100 * (1 - A.reached));
        }
        const fs::path con = caseDir / "constant";
        fs::create_directories(con);
        std::error_code ec;
        for (size_t r = 0; r < nR; ++r)
        {
            std::string b = M[r].boundary;
            auto rep = [&](const std::string& from, const std::string& to, size_t at) {
                const size_t p = b.find(from, at);
                if (p == std::string::npos) throw std::runtime_error("region " + reg[r].name + ": unexpected boundary file");
                b.replace(p, from.size(), to);
            };
            rep("\"constant/polyMesh\"", "\"constant/" + reg[r].name + "/polyMesh\"", 0);
            for (auto& G : groups)
                for (int side = 0; side < 2; ++side)
                    if ((side ? G.b : G.a) == int(r))
                    {
                        const std::string &own = side ? G.nameB : G.nameA, &oth = side ? G.nameA : G.nameB;
                        const size_t p = b.find("\n    " + own + "\n");
                        if (p == std::string::npos) throw std::runtime_error("region " + reg[r].name + ": patch " + own + " is not in the mesh");
                        rep("wall;", "mappedWall;\n        sampleMode      nearestPatchFace;\n        sampleRegion    " +
                                         reg[size_t(side ? G.a : G.b)].name + ";\n        samplePatch     " + oth + ";", p);
                    }
            const fs::path from = dir(r) / "vaka" / "constant" / "polyMesh", to = con / reg[r].name / "polyMesh";
            writeText(from / "boundary", b);
            fs::create_directories(to.parent_path());
            fs::remove_all(to, ec);
            fs::rename(from, to);
            for (const char* f : {"duzlem_parcalar.json", "polymesher_tani.json", "polyMesher_kayit.json"}) // agin yan dosyalari
            {
                const fs::path src = dir(r) / "vaka" / f, dst = con / reg[r].name / f;
                fs::remove(dst, ec);
                if (fs::exists(src)) fs::rename(src, dst);
            }
        }
        if (fs::exists(con / "polyMesh")) // onceki tek bolgeli kosunun agi: cozucu ve arayuzler onu guncel ag sanmasin
        {
            fs::remove_all(con / "polyMesh.onceki", ec);
            fs::rename(con / "polyMesh", con / "polyMesh.onceki");
            std::printf("[CHT] onceki tek bolgeli ag constant/polyMesh.onceki olarak saklandi\n");
        }
        std::string fl, so;
        for (auto& r : reg) (r.fluid ? fl : so) += (((r.fluid ? fl : so).empty()) ? "" : " ") + r.name;
        writeText(con / "regionProperties", "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       dictionary;\n    location    \"constant\";\n"
                                            "    object      regionProperties;\n}\n\nregions\n(\n    fluid       (" + fl + ")\n    solid       (" + so + ")\n);\n");
        std::ostringstream o;
        auto js = [](const std::string& x) { return "\"" + jsonEscape(x) + "\""; };
        o << "{\n  \"schema\": \"polymesher-cht/1\",\n  \"program\": \"polyMesher-v" << kPolyMesherVersion << "\",\n  \"cfg\": " << js(fs::absolute(cfgPath).generic_string())
          << ",\n  \"regions\": [";
        for (size_t r = 0; r < nR; ++r)
        {
            o << (r ? ",\n" : "\n") << "    {\"name\": " << js(reg[r].name) << ", \"type\": \"" << (reg[r].fluid ? "fluid" : "solid") << "\", \"mesh\": "
              << js("constant/" + reg[r].name + "/polyMesh") << ", \"result\": " << js(done[r].result) << ", \"cells\": " << done[r].cells << ", \"maxNonOrtho\": "
              << num(done[r].nonOrtho) << ", \"maxSkewness\": " << num(done[r].skew) << ", \"seconds\": " << num(done[r].sec) << ",\n     \"patches\": [";
            for (size_t k = 0; k < M[r].patches.size(); ++k)
            {
                const auto& p = M[r].patches[k];
                bool shared = false;
                for (auto& G : groups) shared = shared || (G.a == int(r) && G.nameA == p.name) || (G.b == int(r) && G.nameB == p.name);
                o << (k ? ", " : "") << "{\"name\": " << js(p.name) << ", \"type\": " << js(shared ? "mappedWall" : p.type) << ", \"faces\": " << p.n << "}";
            }
            o << "]}";
        }
        o << "\n  ],\n  \"interfaces\": [";
        for (size_t k = 0; k < groups.size(); ++k)
        {
            const Group& G = groups[k];
            o << (k ? ",\n" : "\n") << "    {\"region\": " << js(reg[size_t(G.a)].name) << ", \"patch\": " << js(G.nameA) << ", \"neighbourRegion\": " << js(reg[size_t(G.b)].name)
              << ", \"neighbourPatch\": " << js(G.nameB) << ", \"faces\": " << G.n << ", \"area\": " << num(G.area) << ", \"maxCentreDiff\": " << num(G.dCentre)
              << ", \"maxAreaDiff\": " << num(G.dArea) << ", \"maxNormalDiff\": " << num(G.dNormal) << "}";
        }
        o << "\n  ],\n  \"solidThickness\": [";
        for (size_t k = 0; k < across.size(); ++k)
        {
            const Across& A = across[k];
            o << (k ? ",\n" : "\n") << "    {\"region\": " << js(reg[size_t(A.r)].name) << ", \"patch\": " << js(A.patch) << ", \"neighbourRegion\": " << js(reg[size_t(A.other)].name)
              << ", \"measuredShare\": " << num(A.share);
            if (A.share > 0) o << ", \"thicknessMedian\": " << num(A.thickness) << ", \"cellsP10\": " << A.p10 << ", \"cellsMedian\": " << A.p50;
            if (A.share > 0 && reg[size_t(A.r)].nThick) o << ", \"cellsWanted\": " << reg[size_t(A.r)].nThick << ", \"reachedShare\": " << num(A.reached);
            o << "}";
        }
        o << "\n  ],\n  \"conformal\": " << (ok ? "true" : "false") << "\n}\n";
        writeText(con / "cht_ag.json", o.str());
        return ok;
    }

    int run()
    {
        const auto t0 = std::chrono::steady_clock::now();
        caseDir = cfg.foamCase, cfgPath = cfg.cfgFile, work = caseDir / "cht_bolge";
        {
            std::ifstream in(cfg.cfgFile);
            for (std::string l; std::getline(in, l);)
            {
                l = l.substr(0, l.find('#'));
                while (!l.empty() && std::isspace((unsigned char)l.back())) l.pop_back();
                if (auto w = words(l); !w.empty()) lines.push_back(w), rawLines.push_back(l);
            }
        }
        check();
        std::printf("[CHT] cok bolgeli ag: %zu bolge, CAD hazirligi\n", cfg.regions.size());
        geometry();
        name();
        if (cfg.regionCheck)
        {
            // arayuzler icin: CHTWALL <bolge> <yama> <komsu bolge> <komsu yama> <alan> <kalinlik | 0> yuzler <asil yuzler> komsu <asil yuzler>
            for (auto& G : groups)
            {
                double a = 0, t = 0;
                std::set<int> fa, fb;
                for (size_t i = 0; i < G.facesA.size(); ++i)
                {
                    const auto &x = prep.faces[size_t(G.a)][size_t(G.facesA[i] - 1)], &y = prep.faces[size_t(G.b)][size_t(G.facesB[i] - 1)];
                    a += x.area, fa.insert(x.origin), fb.insert(y.origin);
                    if (y.thickness > 0) t = t > 0 ? std::min(t, y.thickness) : y.thickness;
                }
                std::printf("CHTWALL %s %s %s %s %.6g %.6g yuzler", reg[size_t(G.a)].name.c_str(), G.nameA.c_str(), reg[size_t(G.b)].name.c_str(), G.nameB.c_str(), a, t);
                for (int f : fa) std::printf(" %d", f);
                std::printf(" komsu");
                for (int f : fb) std::printf(" %d", f);
                std::printf("\n");
            }
            std::printf("RESULT: region check finished, no mesh made\n");
            return 0;
        }
        sizes();
        mesh();
        const bool conform = finish();
        bool valid = conform, pass = conform;
        long long cells = 0;
        std::string bad;
        std::printf("\n[CHT] ozet\n");
        for (size_t r = 0; r < reg.size(); ++r)
        {
            const Done& d = done[r];
            std::printf("[CHT]   %-16s %-7s hucre %lld, non-orthogonality en buyuk %.1f, skewness en buyuk %.2f, %s, %.1f s\n", reg[r].name.c_str(), reg[r].fluid ? "akiskan" : "kati",
                        d.cells, d.nonOrtho, d.skew, d.result == "gecti" ? "sinirlar icinde" : d.result == "gecerli" ? "gecerli, kalite siniri asilan hucre var" : "GECERSIZ", d.sec);
            cells += d.cells;
            valid = valid && d.result != "gecersiz", pass = pass && d.result == "gecti";
            if (d.result == "gecersiz") bad += (bad.empty() ? " (region " : ", ") + reg[r].name;
        }
        if (!bad.empty()) bad += ")";
        if (!conform) bad += " (region walls do not match one to one)";
        std::printf("[CHT]   toplam hucre %lld; vaka %s (constant/<bolge>/polyMesh, constant/regionProperties)\n", cells, cfg.foamCase.c_str());
        const double sec = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        std::printf("RESULT: %s  (%.1fs)\n", (pass ? std::string("mesh valid, all quality limits met") : valid ? std::string("mesh valid, some cells exceed the quality limits") : "MESH INVALID" + bad).c_str(), sec);
        return valid ? 0 : 1;
    }
};

} // namespace pmcht
#endif

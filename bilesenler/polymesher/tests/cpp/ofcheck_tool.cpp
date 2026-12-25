// ofcheck_tool.cpp - stand-alone run of pm_ofcheck.hpp on a written OpenFOAM polyMesh (binary or ascii, label 32,
// scalar 64), for comparison with 'checkMesh -allGeometry'.  Cyclic patches: face i of a patch is coupled to face i of
// its neighbourPatch; the rotation is taken from the boundary file (rotationAxis / rotationCentre / rotationAngle) or,
// if absent, the translation (separationVector).
// Build: g++ -O2 -std=c++17 -fopenmp -I../.. ofcheck_tool.cpp -o ofcheck_tool
// Usage: ofcheck_tool <case>/constant/polyMesh
#include "pm_ofcheck.hpp"

#include <cstdio>
#include <cstring>
#include <fstream>
#include <map>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>

static std::string slurp(const std::string& p)
{
    std::ifstream f(p, std::ios::binary);
    if (!f) throw std::runtime_error("cannot open " + p);
    std::ostringstream s;
    s << f.rdbuf();
    return s.str();
}
// position after the FoamFile header
static size_t afterHeader(const std::string& d)
{
    size_t p = d.find("FoamFile");
    if (p == std::string::npos) return 0;
    return d.find('}', p) + 1;
}
static bool isBinary(const std::string& d) { return d.find("format      binary") != std::string::npos || d.find("format binary") != std::string::npos; }
// next list: count, then '(' ; returns position of first byte after '('
static size_t listStart(const std::string& d, size_t pos, long& n)
{
    size_t i = pos;
    for (;;)
    {
        while (i < d.size() && std::isspace((unsigned char)d[i])) ++i;
        if (d.compare(i, 2, "//") == 0) { i = d.find('\n', i); continue; }
        break;
    }
    size_t j = i;
    while (j < d.size() && std::isdigit((unsigned char)d[j])) ++j;
    n = std::stol(d.substr(i, j - i));
    size_t k = d.find('(', j);
    return k + 1;
}
template <class T> static std::vector<T> readBin(const std::string& d, size_t& pos, long count)
{
    std::vector<T> v(static_cast<size_t>(count));
    std::memcpy(v.data(), d.data() + pos, sizeof(T) * size_t(count));
    pos += sizeof(T) * size_t(count) + 1;
    return v;
}
struct P3
{
    double x, y, z;
};
static std::vector<P3> readPoints(const std::string& path)
{
    const std::string d = slurp(path);
    long n;
    size_t p = listStart(d, afterHeader(d), n);
    std::vector<P3> pts(static_cast<size_t>(n));
    if (isBinary(d)) std::memcpy(pts.data(), d.data() + p, 24 * size_t(n));
    else
    {
        const char* s = d.c_str() + p;
        char* e;
        for (long i = 0; i < n; ++i)
        {
            while (*s && *s != '(') ++s;
            ++s;
            pts[size_t(i)].x = std::strtod(s, &e), s = e;
            pts[size_t(i)].y = std::strtod(s, &e), s = e;
            pts[size_t(i)].z = std::strtod(s, &e), s = e;
            while (*s && *s != ')') ++s;
            ++s;
        }
    }
    return pts;
}
static std::vector<int> readLabels(const std::string& path)
{
    const std::string d = slurp(path);
    long n;
    size_t p = listStart(d, afterHeader(d), n);
    if (isBinary(d)) return readBin<int>(d, p, n);
    std::vector<int> v(static_cast<size_t>(n));
    const char* s = d.c_str() + p;
    char* e;
    for (long i = 0; i < n; ++i) v[size_t(i)] = int(std::strtol(s, &e, 10)), s = e;
    return v;
}
static void readFaces(const std::string& path, std::vector<int>& off, std::vector<int>& fv)
{
    const std::string d = slurp(path);
    if (!isBinary(d)) throw std::runtime_error("faces: only binary faceCompactList is supported by this tool");
    long n;
    size_t p = listStart(d, afterHeader(d), n);
    off = readBin<int>(d, p, n);
    long m;
    p = listStart(d, p, m);
    fv = readBin<int>(d, p, m);
}
struct Patch
{
    std::string name, type, nbr;
    long n = 0, start = 0;
    double axis[3] = {0, 0, 0}, centre[3] = {0, 0, 0}, angle = 0, sep[3] = {0, 0, 0};
    bool rot = false;
};
static std::vector<Patch> readBoundary(const std::string& path)
{
    const std::string d = slurp(path);
    std::vector<Patch> out;
    std::regex blk(R"((\w+)\s*\{([^}]*)\})");
    for (auto it = std::sregex_iterator(d.begin() + long(afterHeader(d)), d.end(), blk); it != std::sregex_iterator(); ++it)
    {
        Patch p;
        p.name = (*it)[1];
        const std::string b = (*it)[2];
        std::smatch m;
        if (!std::regex_search(b, m, std::regex(R"(nFaces\s+(\d+))"))) continue;
        p.n = std::stol(m[1]);
        std::regex_search(b, m, std::regex(R"(startFace\s+(\d+))")), p.start = std::stol(m[1]);
        if (std::regex_search(b, m, std::regex(R"(type\s+(\w+))"))) p.type = m[1];
        if (std::regex_search(b, m, std::regex(R"(neighbourPatch\s+(\w+))"))) p.nbr = m[1];
        auto vec = [&](const char* key, double* v) {
            std::smatch mm;
            if (std::regex_search(b, mm, std::regex(std::string(key) + R"(\s*\(\s*(\S+)\s+(\S+)\s+(\S+)\s*\))")))
            {
                v[0] = std::stod(mm[1]), v[1] = std::stod(mm[2]), v[2] = std::stod(mm[3]);
                return true;
            }
            return false;
        };
        p.rot = vec("rotationAxis", p.axis);
        vec("rotationCentre", p.centre);
        vec("separationVector", p.sep);
        if (std::regex_search(b, m, std::regex(R"(rotationAngle\s+(\S+);)"))) p.angle = std::stod(m[1]);
        out.push_back(p);
    }
    return out;
}

int main(int argc, char** argv)
{
    if (argc < 2) { std::fprintf(stderr, "usage: ofcheck_tool <polyMesh dir>\n"); return 2; }
    const std::string d = argv[1];
    const auto pts = readPoints(d + "/points");
    std::vector<int> off, fv;
    readFaces(d + "/faces", off, fv);
    const auto own = readLabels(d + "/owner");
    const auto nei = readLabels(d + "/neighbour");
    const auto bnd = readBoundary(d + "/boundary");
    const long nF = long(own.size()), nI = long(nei.size());
    int nC = 0;
    for (int o : own) nC = std::max(nC, o + 1);
    for (int o : nei) nC = std::max(nC, o + 1);
    std::vector<ofc::Coupled> cpl;
    std::map<std::string, const Patch*> byName;
    for (auto& p : bnd) byName[p.name] = &p;
    for (auto& p : bnd)
    {
        if (p.type != "cyclic" || !byName.count(p.nbr)) continue;
        const Patch& q = *byName[p.nbr];
        // map from the neighbour side onto this side: inverse of the neighbour's own transform
        double R[3][3] = {{1, 0, 0}, {0, 1, 0}, {0, 0, 1}};
        ofc::V t;
        const Patch& src = q.rot ? q : p;
        const double sgn = q.rot ? 1.0 : -1.0; // q's transform maps q -> p? OpenFOAM: rotationAngle of a patch maps it onto its neighbour
        if (src.rot)
        {
            double ax[3] = {src.axis[0], src.axis[1], src.axis[2]};
            const double l = std::sqrt(ax[0] * ax[0] + ax[1] * ax[1] + ax[2] * ax[2]);
            for (double& a : ax) a /= l;
            const double ang = sgn * src.angle * 3.14159265358979323846 / 180.0, c = std::cos(ang), s = std::sin(ang), C = 1 - c;
            const double x = ax[0], y = ax[1], z = ax[2];
            const double M[3][3] = {{c + x * x * C, x * y * C - z * s, x * z * C + y * s},
                                    {y * x * C + z * s, c + y * y * C, y * z * C - x * s},
                                    {z * x * C - y * s, z * y * C + x * s, c + z * z * C}};
            std::memcpy(R, M, sizeof R);
            const ofc::V o{src.centre[0], src.centre[1], src.centre[2]};
            const ofc::V Ro{R[0][0] * o.x + R[0][1] * o.y + R[0][2] * o.z, R[1][0] * o.x + R[1][1] * o.y + R[1][2] * o.z,
                            R[2][0] * o.x + R[2][1] * o.y + R[2][2] * o.z};
            t = o - Ro;
        }
        if (src.rot && std::abs(src.angle) == 0) // no rotationAngle in the file: OpenFOAM derives it from the patch geometry
        {
            auto meanC = [&](const Patch& pp) {
                ofc::V c;
                for (long i = 0; i < pp.n; ++i)
                    for (int j = off[size_t(pp.start + i)]; j < off[size_t(pp.start + i) + 1]; ++j)
                        c = c + ofc::V{pts[size_t(fv[size_t(j)])].x, pts[size_t(fv[size_t(j)])].y, pts[size_t(fv[size_t(j)])].z};
                return c;
            };
            ofc::V ax{src.axis[0], src.axis[1], src.axis[2]};
            ax = (1.0 / ofc::mag(ax)) * ax;
            const ofc::V o{src.centre[0], src.centre[1], src.centre[2]};
            ofc::V a = meanC(q) - (double(q.n) * 0 + 1) * o, b = meanC(p) - o; // directions only: scale irrelevant
            a = a - ofc::dot(a, ax) * ax, b = b - ofc::dot(b, ax) * ax;
            const double ang = std::atan2(ofc::dot(ofc::cross(a, b), ax), ofc::dot(a, b)); // rotation q -> p
            const double c = std::cos(ang), s = std::sin(ang), C = 1 - c, x = ax.x, y = ax.y, z = ax.z;
            const double M[3][3] = {{c + x * x * C, x * y * C - z * s, x * z * C + y * s},
                                    {y * x * C + z * s, c + y * y * C, y * z * C - x * s},
                                    {z * x * C - y * s, z * y * C + x * s, c + z * z * C}};
            std::memcpy(R, M, sizeof R);
            const ofc::V Ro{R[0][0] * o.x + R[0][1] * o.y + R[0][2] * o.z, R[1][0] * o.x + R[1][1] * o.y + R[1][2] * o.z,
                            R[2][0] * o.x + R[2][1] * o.y + R[2][2] * o.z};
            t = o - Ro;
            std::printf("%s <- %s: rotation %.6g deg from the patch geometry\n", p.name.c_str(), q.name.c_str(), ang * 180 / 3.14159265358979323846);
        }
        for (long i = 0; i < p.n; ++i)
        {
            ofc::Coupled k;
            k.face = int(p.start + i), k.partner = int(q.start + i);
            std::memcpy(k.R, R, sizeof R);
            k.t = t;
            cpl.push_back(k);
        }
    }
    // check the coupling direction on the first pair: the mapped partner face centre must sit on this face
    auto par = [](long n, auto fn) {
        const int nt = 4;
#pragma omp parallel for num_threads(nt) schedule(static, 1)
        for (int t = 0; t < nt; ++t) fn(n * t / nt, n * (t + 1) / nt);
    };
    auto fvf = [&](long f, std::vector<int>& out) { out.assign(fv.begin() + off[size_t(f)], fv.begin() + off[size_t(f) + 1]); };
    if (!cpl.empty())
    {
        auto cen = [&](int f) {
            ofc::V c;
            for (int i = off[size_t(f)]; i < off[size_t(f) + 1]; ++i) c = c + ofc::V{pts[size_t(fv[size_t(i)])].x, pts[size_t(fv[size_t(i)])].y, pts[size_t(fv[size_t(i)])].z};
            return (1.0 / (off[size_t(f) + 1] - off[size_t(f)])) * c;
        };
        long bad = 0;
        for (auto& k : cpl)
        {
            const ofc::V c = cen(k.partner);
            const ofc::V m{k.R[0][0] * c.x + k.R[0][1] * c.y + k.R[0][2] * c.z + k.t.x, k.R[1][0] * c.x + k.R[1][1] * c.y + k.R[1][2] * c.z + k.t.y,
                           k.R[2][0] * c.x + k.R[2][1] * c.y + k.R[2][2] * c.z + k.t.z};
            if (ofc::mag(m - cen(k.face)) > 1e-6) ++bad;
        }
        if (bad) // the other direction
            for (auto& k : cpl)
            {
                double T[3][3];
                for (int i = 0; i < 3; ++i)
                    for (int j = 0; j < 3; ++j) T[i][j] = k.R[j][i];
                const ofc::V t{-(T[0][0] * k.t.x + T[0][1] * k.t.y + T[0][2] * k.t.z), -(T[1][0] * k.t.x + T[1][1] * k.t.y + T[1][2] * k.t.z),
                               -(T[2][0] * k.t.x + T[2][1] * k.t.y + T[2][2] * k.t.z)};
                std::memcpy(k.R, T, sizeof T);
                k.t = t;
            }
        std::printf("coupled faces %zu (direction %s)\n", cpl.size(), bad ? "flipped" : "as read");
    }
    const ofc::Result r = ofc::check(pts, nF, nI, nC, fvf, own.data(), nei.data(), cpl, ofc::Limits{}, par);
    std::printf("cells %ld faces %ld\n", r.nCells, r.nFaces);
    std::printf("cell determinant min %.8g avg %.8g ; cells < 0.001: %ld\n", r.detMin, r.detAvg, r.nUnderDetermined);
    std::printf("concave cells (face planes): %ld\n", r.nConcaveCells);
    std::printf("face interpolation weight min %.8g avg %.8g ; faces < 0.05: %ld\n", r.weightMin, r.weightAvg, r.nLowWeight);
    std::printf("faces with concave angle > 10 deg: %ld ; max concave angle %.6g\n", r.nConcaveFaces, r.concaveAngleMax);
    return 0;
}

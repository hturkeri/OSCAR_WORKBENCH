// pm_ifacefmt.hpp - .pmif v1 (frozen region interface) text format: exact hex-float codec, record structures, writer,
// reader with section SHA-256.  Stand-alone header (C++17, no Gmsh / polyMesher types): included by pm_iface.hpp and by
// tests/cpp/iface_tests.cpp.  Contract: docs/bolgeli_ag_sozlesmesi.md (section 2).  A1 (experimental, v33.6).
//
// File (UTF-8 / ASCII text, '\n' line ends, one record per line, fields separated by one space):
//   PMIF 1
//   program <text>                 informative
//   interface <id>                 interface id of bolgeler.json (patch 'arayuz_<id>' -> '<id>')
//   patch <name>                   patch name in the writing region
//   region <name>                  writing region (its cells own the recorded face orientation)
//   geometry_sha256 <hex>          STEP of the writing region (informative: the reading region has its own STEP)
//   cfg_sha256 <hex>               cfg of the writing region (informative)
//   scale <hexfloat>               cfg 'scale' of the writer; the reader must use the same scale (checked)
//   transform identity             v1: the reader meshes in the same coordinates (rotated copies: bolgeler.json)
//   section surface <nEnt>         Gmsh mesh of the interface CAD faces, their curves and points (writer, after SURFACE)
//     E <dim> <tag> <nNodes> <nBnd> <bnd...> <nConn> <periodicMaster>
//     N <nodeTag> <x> <y> <z>      (nNodes lines)
//     C <conn...>                  (one line; lines: 2 per element, triangles: 3)
//   section bl <nNodes> <N>        BL-first stage: final core-boundary position of every interface surface node and the
//     B <bx> <by> <bz> <cx> <cy> <cz> <n> [h_0 .. h_(N-1)] [p_0 .. p_N (x y z)]
//                                  b = surface position (key, bit-exact), c = core boundary position, n = layers of its
//                                  column (-1: no column; then no h / p fields)
//   section poly <nPts> <nFaces>   final poly faces of the patch in writer order (cycle seen from the writer's cell)
//     P <x> <y> <z> <kind>         kind 0: inside the patch, 1: on the patch border
//     F <n> <v0> .. <v(n-1)>
//   sha256 <section> <hex>         one line per section present: SHA-256 of the section text (its header line included)
//   end
// Unknown 'section <name>' blocks are skipped by the reader (forward compatible; their sha256 line is checked).
// Doubles: C99 hex floats, canonical form of hexd() below ("0x1.<hex>p<exp>", trailing zeros dropped; zero 0x0p+0;
// subnormal 0x0.<13 hex>p-1022) - bit-exact, independent of the C library (MinGW / glibc / MSVC) and of the locale;
// Python: float.fromhex.
#ifndef PM_IFACEFMT_HPP
#define PM_IFACEFMT_HPP

#include <cerrno>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <map>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

namespace pmif
{
// --------------------------------------------------------------------------------------------- exact hex floats
inline std::string hexd(double v)
{
    uint64_t b;
    std::memcpy(&b, &v, 8);
    const bool neg = b >> 63;
    const int e = int((b >> 52) & 0x7ff);
    uint64_t m = b & ((uint64_t(1) << 52) - 1);
    if (e == 0x7ff) throw std::runtime_error("pmif: inf / nan cannot be written");
    std::string s = neg ? "-0x" : "0x";
    if (e == 0 && m == 0) return s + "0p+0";
    static const char* H = "0123456789abcdef";
    std::string frac;
    for (int k = 12; k >= 0; --k) frac.push_back(H[(m >> (4 * k)) & 15]);
    if (e == 0) return s + "0." + frac + "p-1022"; // subnormal: all 13 digits (no trimming: one form only)
    while (!frac.empty() && frac.back() == '0') frac.pop_back();
    s += frac.empty() ? "1" : "1." + frac;
    s += "p";
    const int ex = e - 1023;
    s += ex < 0 ? "-" : "+";
    s += std::to_string(ex < 0 ? -ex : ex);
    return s;
}

// parses exactly the forms hexd() writes; anything else -> exception (no silent rounding)
inline double parseHex(const std::string& s)
{
    size_t i = 0;
    bool neg = false;
    if (i < s.size() && (s[i] == '-' || s[i] == '+')) neg = s[i] == '-', ++i;
    if (s.compare(i, 2, "0x") != 0) throw std::runtime_error("pmif: not a hex float: '" + s + "'");
    i += 2;
    if (i >= s.size() || (s[i] != '0' && s[i] != '1')) throw std::runtime_error("pmif: not a hex float: '" + s + "'");
    const int lead = s[i++] - '0';
    uint64_t m = 0;
    int nd = 0;
    if (i < s.size() && s[i] == '.')
    {
        for (++i; i < s.size() && s[i] != 'p'; ++i, ++nd)
        {
            const char c = s[i];
            int d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : c >= 'A' && c <= 'F' ? c - 'A' + 10 : -1;
            if (d < 0 || nd >= 13) throw std::runtime_error("pmif: not a hex float: '" + s + "'");
            m = m << 4 | uint64_t(d);
        }
        if (nd == 0) throw std::runtime_error("pmif: not a hex float: '" + s + "'");
    }
    m <<= 4 * (13 - nd);
    if (i >= s.size() || s[i] != 'p') throw std::runtime_error("pmif: not a hex float: '" + s + "'");
    ++i;
    if (i >= s.size() || (s[i] != '+' && s[i] != '-')) throw std::runtime_error("pmif: not a hex float: '" + s + "'");
    const bool eneg = s[i++] == '-';
    if (i >= s.size()) throw std::runtime_error("pmif: not a hex float: '" + s + "'");
    long ex = 0;
    for (; i < s.size(); ++i)
    {
        if (s[i] < '0' || s[i] > '9' || ex > 100000) throw std::runtime_error("pmif: not a hex float: '" + s + "'");
        ex = ex * 10 + (s[i] - '0');
    }
    if (eneg) ex = -ex;
    uint64_t b;
    if (lead == 0)
    {
        if (m == 0 && ex == 0) b = 0;                       // 0x0p+0
        else if (ex == -1022) b = m;                        // subnormal
        else throw std::runtime_error("pmif: non-canonical hex float: '" + s + "'");
    }
    else
    {
        if (ex < -1022 || ex > 1023) throw std::runtime_error("pmif: hex float exponent out of range: '" + s + "'");
        b = uint64_t(ex + 1023) << 52 | m;
    }
    if (neg) b |= uint64_t(1) << 63;
    double v;
    std::memcpy(&v, &b, 8);
    return v;
}

// --------------------------------------------------------------------------------------------- SHA-256 (FIPS 180-4)
struct Sha
{
    uint32_t h[8] = {0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19};
    unsigned char buf[64];
    size_t nb = 0;
    uint64_t tot = 0;
    static uint32_t r(uint32_t x, int n) { return x >> n | x << (32 - n); }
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
            w[i] = w[i - 16] + (r(w[i - 15], 7) ^ r(w[i - 15], 18) ^ (w[i - 15] >> 3)) + w[i - 7] + (r(w[i - 2], 17) ^ r(w[i - 2], 19) ^ (w[i - 2] >> 10));
        uint32_t a = h[0], b = h[1], c = h[2], d = h[3], e = h[4], f = h[5], g = h[6], hh = h[7];
        for (int i = 0; i < 64; ++i)
        {
            const uint32_t t1 = hh + (r(e, 6) ^ r(e, 11) ^ r(e, 25)) + ((e & f) ^ (~e & g)) + K[i] + w[i];
            const uint32_t t2 = (r(a, 2) ^ r(a, 13) ^ r(a, 22)) + ((a & b) ^ (a & c) ^ (b & c));
            hh = g, g = f, f = e, e = d + t1, d = c, c = b, b = a, a = t1 + t2;
        }
        h[0] += a, h[1] += b, h[2] += c, h[3] += d, h[4] += e, h[5] += f, h[6] += g, h[7] += hh;
    }
    void add(const void* data, size_t n)
    {
        const unsigned char* p = static_cast<const unsigned char*>(data);
        tot += n;
        while (n)
        {
            const size_t k = n < 64 - nb ? n : 64 - nb;
            std::memcpy(buf + nb, p, k), nb += k, p += k, n -= k;
            if (nb == 64) block(buf), nb = 0;
        }
    }
    void add(const std::string& s) { add(s.data(), s.size()); }
    std::string hex()
    {
        const uint64_t bits = tot * 8;
        const unsigned char one = 0x80, zero = 0;
        add(&one, 1);
        while (nb != 56) add(&zero, 1);
        unsigned char len[8];
        for (int i = 0; i < 8; ++i) len[i] = static_cast<unsigned char>(bits >> (8 * (7 - i)));
        add(len, 8);
        char out[65];
        for (int i = 0; i < 8; ++i) std::snprintf(out + 8 * i, 9, "%08x", h[i]);
        return std::string(out, 64);
    }
};
inline std::string sha256(const std::string& s)
{
    Sha h;
    h.add(s);
    return h.hex();
}

// --------------------------------------------------------------------------------------------- record
struct Ent
{
    int dim = 0, tag = 0, periodicMaster = 0; // periodicMaster: Gmsh periodic master tag (0: none)
    std::vector<std::size_t> nodes;
    std::vector<double> xyz;
    std::vector<int> bnd;          // curve: its points; face: its curves (writer tags)
    std::vector<std::size_t> conn; // dim 1: lines (2 / element), dim 2: triangles (3 / element)
};
struct BlNode
{
    double b[3] = {0, 0, 0}, c[3] = {0, 0, 0};
    int n = -1;              // layers of the column (-1: the node has no column)
    std::vector<double> h;   // N heights (column only)
    std::vector<double> p;   // 3 (N + 1) level coordinates (column only)
};
struct Record
{
    int version = 1;
    std::string program = "polyMesher", iface, patch, region, geoSha = "-", cfgSha = "-", transform = "identity";
    double scale = 1;
    std::vector<Ent> ents;
    bool hasBl = false;
    int blLevels = 0;
    std::vector<BlNode> bl;
    bool hasFeat = false;             // wall interface (CHT): feature edges of the writer's dual inside the patch
    std::vector<double> feat;         // 6 per edge: the coordinates of its two surface nodes
    std::vector<double> pts;          // 3 per point
    std::vector<int> ptKind;
    std::vector<std::vector<int>> faces;
    std::map<std::string, std::string> sha; // section -> SHA-256 (as written / as recomputed by the reader)
    size_t nPts() const { return pts.size() / 3; }
};

inline std::string token(const std::string& s) // a header value: one word, no spaces
{
    if (s.empty()) return "-";
    std::string t = s;
    for (auto& ch : t)
        if (ch == ' ' || ch == '\t' || ch == '\n' || ch == '\r') ch = '_';
    return t;
}

inline std::string surfaceText(const Record& R)
{
    std::string s = "section surface " + std::to_string(R.ents.size()) + "\n";
    for (auto& e : R.ents)
    {
        s += "E " + std::to_string(e.dim) + ' ' + std::to_string(e.tag) + ' ' + std::to_string(e.nodes.size()) + ' ' + std::to_string(e.bnd.size());
        for (int b : e.bnd) s += ' ' + std::to_string(b);
        s += ' ' + std::to_string(e.conn.size()) + ' ' + std::to_string(e.periodicMaster) + "\n";
        for (size_t i = 0; i < e.nodes.size(); ++i)
            s += "N " + std::to_string(e.nodes[i]) + ' ' + hexd(e.xyz[3 * i]) + ' ' + hexd(e.xyz[3 * i + 1]) + ' ' + hexd(e.xyz[3 * i + 2]) + "\n";
        s += "C";
        for (auto c : e.conn) s += ' ' + std::to_string(c);
        s += "\n";
    }
    return s;
}
inline std::string blText(const Record& R)
{
    std::string s = "section bl " + std::to_string(R.bl.size()) + ' ' + std::to_string(R.blLevels) + "\n";
    for (auto& b : R.bl)
    {
        s += "B";
        for (double v : b.b) s += ' ' + hexd(v);
        for (double v : b.c) s += ' ' + hexd(v);
        s += ' ' + std::to_string(b.n);
        if (b.n >= 0)
        {
            for (double v : b.h) s += ' ' + hexd(v);
            for (double v : b.p) s += ' ' + hexd(v);
        }
        s += "\n";
    }
    return s;
}
// wall interface: which edges of the shared surface mesh separate two wall polygons of one node (written by the fluid side)
inline std::string featText(const Record& R)
{
    std::string s = "section feature " + std::to_string(R.feat.size() / 6) + "\n";
    for (size_t i = 0; i + 5 < R.feat.size(); i += 6)
    {
        s += "S";
        for (size_t k = 0; k < 6; ++k) s += ' ' + hexd(R.feat[i + k]);
        s += "\n";
    }
    return s;
}
inline std::string polyText(const Record& R)
{
    std::string s = "section poly " + std::to_string(R.nPts()) + ' ' + std::to_string(R.faces.size()) + "\n";
    for (size_t i = 0; i < R.nPts(); ++i)
        s += "P " + hexd(R.pts[3 * i]) + ' ' + hexd(R.pts[3 * i + 1]) + ' ' + hexd(R.pts[3 * i + 2]) + ' ' +
             std::to_string(i < R.ptKind.size() ? R.ptKind[i] : 0) + "\n";
    for (auto& f : R.faces)
    {
        s += "F " + std::to_string(f.size());
        for (int v : f) s += ' ' + std::to_string(v);
        s += "\n";
    }
    return s;
}

// writes <file>.tmp, then renames (a reader never sees a half-written file)
inline void writeRecord(const std::string& file, Record& R)
{
    std::string s = "PMIF 1\n";
    s += "program " + token(R.program) + "\n";
    s += "interface " + token(R.iface) + "\npatch " + token(R.patch) + "\nregion " + token(R.region) + "\n";
    s += "geometry_sha256 " + token(R.geoSha) + "\ncfg_sha256 " + token(R.cfgSha) + "\n";
    s += "scale " + hexd(R.scale) + "\ntransform " + token(R.transform) + "\n";
    std::vector<std::pair<std::string, std::string>> sec = {{"surface", surfaceText(R)}};
    if (R.hasBl) sec.push_back({"bl", blText(R)});
    if (R.hasFeat) sec.push_back({"feature", featText(R)});
    sec.push_back({"poly", polyText(R)});
    for (auto& [n, t] : sec) s += t;
    for (auto& [n, t] : sec) s += "sha256 " + n + ' ' + (R.sha[n] = sha256(t)) + "\n";
    s += "end\n";
    const std::string tmp = file + ".tmp";
    {
        std::ofstream os(tmp, std::ios::binary | std::ios::trunc);
        if (!os) throw std::runtime_error("interfaceWrite: cannot write " + tmp);
        os.write(s.data(), std::streamsize(s.size()));
        if (!os) throw std::runtime_error("interfaceWrite: cannot write " + tmp);
    }
    std::remove(file.c_str());
    if (std::rename(tmp.c_str(), file.c_str()) != 0) throw std::runtime_error("interfaceWrite: cannot rename " + tmp + " -> " + file);
}

// reader: every value is checked; a damaged / truncated / foreign file stops with the line number
inline Record readRecord(const std::string& file)
{
    std::ifstream is(file, std::ios::binary);
    if (!is) throw std::runtime_error("interfaceRead: cannot open " + file);
    std::vector<std::string> L;
    for (std::string l; std::getline(is, l);)
    {
        if (!l.empty() && l.back() == '\r') throw std::runtime_error("interfaceRead: " + file + ": CR line ends (the file was changed by a text tool)");
        L.push_back(l);
    }
    size_t li = 0;
    auto err = [&](const std::string& m) { return std::runtime_error("interfaceRead: " + file + ":" + std::to_string(li + 1) + ": " + m); };
    auto words = [](const std::string& l) {
        std::vector<std::string> w;
        std::istringstream ss(l);
        for (std::string x; ss >> x;) w.push_back(x);
        return w;
    };
    auto toL = [&](const std::string& x) -> long long {
        char* e = nullptr;
        errno = 0;
        const long long v = std::strtoll(x.c_str(), &e, 10);
        if (x.empty() || *e || errno) throw err("integer expected, got '" + x + "'");
        return v;
    };
    auto toD = [&](const std::string& x) {
        try
        {
            return parseHex(x);
        }
        catch (const std::exception& e)
        {
            throw err(e.what());
        }
    };
    Record R;
    if (L.empty() || L[0] != "PMIF 1") throw err("not a PMIF 1 file (first line '" + (L.empty() ? std::string() : L[0]) + "')");
    ++li;
    std::map<std::string, std::string> hdr;
    while (li < L.size() && L[li].rfind("section ", 0) != 0 && L[li].rfind("sha256 ", 0) != 0 && L[li] != "end")
    {
        const auto w = words(L[li]);
        if (w.size() != 2) throw err("header line '<key> <value>' expected");
        hdr[w[0]] = w[1];
        ++li;
    }
    for (const char* k : {"interface", "patch", "region", "scale", "transform"})
        if (!hdr.count(k)) throw err(std::string("header key '") + k + "' missing");
    R.program = hdr.count("program") ? hdr["program"] : "-";
    R.iface = hdr["interface"], R.patch = hdr["patch"], R.region = hdr["region"], R.transform = hdr["transform"];
    R.geoSha = hdr.count("geometry_sha256") ? hdr["geometry_sha256"] : "-", R.cfgSha = hdr.count("cfg_sha256") ? hdr["cfg_sha256"] : "-";
    R.scale = toD(hdr["scale"]);
    std::map<std::string, std::string> secText;
    bool haveSurface = false, havePoly = false;
    while (li < L.size() && L[li].rfind("section ", 0) == 0)
    {
        const auto w = words(L[li]);
        if (w.size() < 2) throw err("'section <name> ...' expected");
        const std::string name = w[1];
        if (secText.count(name)) throw err("section '" + name + "' twice");
        std::string& text = secText[name];
        text = L[li] + "\n";
        ++li;
        auto next = [&]() -> std::vector<std::string> {
            if (li >= L.size()) throw err("truncated in section '" + name + "'");
            text += L[li] + "\n";
            return words(L[li++]);
        };
        auto need = [&](size_t n, const std::vector<std::string>& v, const char* tag) {
            if (v.size() < n || v[0] != tag) throw err(std::string("'") + tag + "' line expected in section '" + name + "'");
        };
        if (name == "surface")
        {
            if (w.size() != 3) throw err("'section surface <nEnt>'");
            const long long nE = toL(w[2]);
            for (long long k = 0; k < nE; ++k)
            {
                const auto e = next();
                need(6, e, "E");
                Ent en;
                en.dim = int(toL(e[1])), en.tag = int(toL(e[2]));
                const long long nN = toL(e[3]), nB = toL(e[4]);
                if (nN < 0 || nB < 0 || e.size() != size_t(7 + nB)) throw err("bad 'E' line");
                for (long long b = 0; b < nB; ++b) en.bnd.push_back(int(toL(e[size_t(5 + b)])));
                const long long nC = toL(e[size_t(5 + nB)]);
                en.periodicMaster = int(toL(e[size_t(6 + nB)]));
                for (long long i = 0; i < nN; ++i)
                {
                    const auto n = next();
                    need(5, n, "N");
                    if (n.size() != 5) throw err("bad 'N' line");
                    en.nodes.push_back(std::size_t(toL(n[1])));
                    for (int j = 0; j < 3; ++j) en.xyz.push_back(toD(n[size_t(2 + j)]));
                }
                const auto c = next();
                if (c.empty() || c[0] != "C" || c.size() != size_t(1 + nC)) throw err("bad 'C' line");
                for (long long i = 0; i < nC; ++i) en.conn.push_back(std::size_t(toL(c[size_t(1 + i)])));
                R.ents.push_back(std::move(en));
            }
            haveSurface = true;
        }
        else if (name == "bl")
        {
            if (w.size() != 4) throw err("'section bl <nNodes> <N>'");
            const long long n = toL(w[2]);
            R.blLevels = int(toL(w[3]));
            R.hasBl = true;
            for (long long k = 0; k < n; ++k)
            {
                const auto b = next();
                need(8, b, "B");
                BlNode bn;
                for (int j = 0; j < 3; ++j) bn.b[j] = toD(b[size_t(1 + j)]), bn.c[j] = toD(b[size_t(4 + j)]);
                bn.n = int(toL(b[7]));
                if (bn.n < 0)
                {
                    if (b.size() != 8) throw err("bad 'B' line (no column: 7 values)");
                }
                else
                {
                    const size_t N = size_t(R.blLevels);
                    if (bn.n > R.blLevels || b.size() != 8 + N + 3 * (N + 1)) throw err("bad 'B' line (column)");
                    for (size_t j = 0; j < N; ++j) bn.h.push_back(toD(b[8 + j]));
                    for (size_t j = 0; j < 3 * (N + 1); ++j) bn.p.push_back(toD(b[8 + N + j]));
                }
                R.bl.push_back(std::move(bn));
            }
        }
        else if (name == "feature")
        {
            if (w.size() != 3) throw err("'section feature <nEdges>'");
            const long long n = toL(w[2]);
            R.hasFeat = true;
            for (long long k = 0; k < n; ++k)
            {
                const auto e = next();
                need(7, e, "S");
                if (e.size() != 7) throw err("bad 'S' line");
                for (size_t j = 0; j < 6; ++j) R.feat.push_back(toD(e[1 + j]));
            }
        }
        else if (name == "poly")
        {
            if (w.size() != 4) throw err("'section poly <nPts> <nFaces>'");
            const long long nP = toL(w[2]), nF = toL(w[3]);
            for (long long i = 0; i < nP; ++i)
            {
                const auto p = next();
                need(5, p, "P");
                if (p.size() != 5) throw err("bad 'P' line");
                for (int j = 0; j < 3; ++j) R.pts.push_back(toD(p[size_t(1 + j)]));
                R.ptKind.push_back(int(toL(p[4])));
            }
            for (long long i = 0; i < nF; ++i)
            {
                const auto f = next();
                need(2, f, "F");
                const long long n = toL(f[1]);
                if (n < 3 || f.size() != size_t(2 + n)) throw err("bad 'F' line");
                std::vector<int> v;
                for (long long j = 0; j < n; ++j)
                {
                    const long long x = toL(f[size_t(2 + j)]);
                    if (x < 0 || x >= nP) throw err("face point index out of range");
                    v.push_back(int(x));
                }
                R.faces.push_back(std::move(v));
            }
            havePoly = true;
        }
        else // unknown section (newer writer): skipped up to the next 'section' / 'sha256' line, its SHA still checked
            while (li < L.size() && L[li].rfind("section ", 0) != 0 && L[li].rfind("sha256 ", 0) != 0) text += L[li++] + "\n";
    }
    std::map<std::string, std::string> shaGiven;
    while (li < L.size() && L[li].rfind("sha256 ", 0) == 0)
    {
        const auto w = words(L[li]);
        if (w.size() != 3) throw err("'sha256 <section> <hex>' expected");
        shaGiven[w[1]] = w[2];
        ++li;
    }
    if (li >= L.size() || L[li] != "end") throw err("no 'end' line (incomplete file: was the writing run finished?)");
    if (!haveSurface || !havePoly) throw err("sections 'surface' and 'poly' are required");
    for (auto& [n, t] : secText)
    {
        const std::string h = sha256(t);
        if (!shaGiven.count(n)) throw err("no sha256 line for section '" + n + "'");
        if (shaGiven[n] != h) throw err("section '" + n + "' damaged (SHA-256 " + h + ", file says " + shaGiven[n] + ")");
        R.sha[n] = h;
    }
    return R;
}

// interface id from the patch name: 'arayuz_<id>' -> '<id>', any other name -> the name
inline std::string idFromPatch(const std::string& patch)
{
    return patch.rfind("arayuz_", 0) == 0 && patch.size() > 7 ? patch.substr(7) : patch;
}
} // namespace pmif

#endif

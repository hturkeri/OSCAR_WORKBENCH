// foam_oku.hpp - ASCII/ikili polyMesh okuyucu ve hucre/yuz geometrisi (deneysel araclar icin; uretim kodu degil)
#ifndef FOAM_OKU_HPP
#define FOAM_OKU_HPP
#include <cctype>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
namespace foam
{
struct V { double x = 0, y = 0, z = 0; };
inline V operator+(V a, V b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
inline V operator-(V a, V b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
inline V operator*(double s, V a) { return {s * a.x, s * a.y, s * a.z}; }
inline double dot(V a, V b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline V cross(V a, V b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
inline double mag(V a) { return std::sqrt(dot(a, a)); }
struct Yama { std::string ad, tip; int bas = 0, n = 0; };
struct Mesh { std::vector<V> pts; std::vector<int64_t> fs; std::vector<int> fv, owner, neigh; std::vector<Yama> yama; int nCells = 0; };
inline std::string dosya(const std::string& f) { std::ifstream i(f, std::ios::binary); if (!i) throw std::runtime_error("acilamadi: " + f); std::stringstream s; s << i.rdbuf(); return s.str(); }
struct Tok // baslik (FoamFile) atlanmis metin; yalniz ASCII bicim
{
    std::string s; const char* p; bool ikili = false;
    explicit Tok(const std::string& f) : s(dosya(f))
    {
        ikili = s.substr(0, 900).find("binary;") != std::string::npos;
        if (ikili && s.substr(0, 900).find("label=64") != std::string::npos) throw std::runtime_error("64 bit etiketli polyMesh desteklenmiyor: " + f);
        size_t k = s.find('}'); p = s.c_str() + (k == std::string::npos ? 0 : k + 1);
        for (;;) { while (std::isspace((unsigned char)*p)) ++p; if (p[0] == '/' && p[1] == '/') while (*p && *p != '\n') ++p; else break; }
    }
    void bekle(char c) { while (std::isspace((unsigned char)*p)) ++p; if (*p != c) throw std::runtime_error(std::string("bicim: beklenen ") + c); ++p; }
    long i() { char* e; long v = std::strtol(p, &e, 10); p = e; return v; }
    template <class T> std::vector<T> blok() // ikili liste: n\n( baytlar )
    {
        const long n = i(); std::vector<T> v(static_cast<size_t>(n));
        if (n) { bekle('('); std::memcpy(v.data(), p, size_t(n) * sizeof(T)); p += size_t(n) * sizeof(T); bekle(')'); }
        return v;
    }
    double d() { char* e; double v = std::strtod(p, &e); p = e; return v; }
};
inline Mesh oku(std::string d)
{
    if (d.back() != '/') d += '/';
    Mesh m;
    { Tok t(d + "points"); if (t.ikili) m.pts = t.blok<V>(); else { long n = t.i(); t.bekle('('); m.pts.resize(size_t(n)); for (V& v : m.pts) { t.bekle('('); v.x = t.d(), v.y = t.d(), v.z = t.d(); t.bekle(')'); } } }
    { Tok t(d + "faces"); if (t.ikili) { const std::vector<int> a = t.blok<int>(); m.fs.assign(a.begin(), a.end()), m.fv = t.blok<int>(); } else { long n = t.i(); t.bekle('('); m.fs.assign(1, 0); for (long f = 0; f < n; ++f) { long k = t.i(); t.bekle('('); while (k--) m.fv.push_back(int(t.i())); t.bekle(')'); m.fs.push_back(int64_t(m.fv.size())); } } }
    { Tok t(d + "owner"); if (t.ikili) m.owner = t.blok<int>(); else { long n = t.i(); t.bekle('('); m.owner.resize(size_t(n)); for (int& o : m.owner) o = int(t.i()); } for (int o : m.owner) m.nCells = std::max(m.nCells, o + 1); }
    { Tok t(d + "neighbour"); if (t.ikili) m.neigh = t.blok<int>(); else { long n = t.i(); t.bekle('('); m.neigh.resize(size_t(n)); for (int& o : m.neigh) o = int(t.i()); } for (int o : m.neigh) m.nCells = std::max(m.nCells, o + 1); }
    { // boundary
        std::string s = dosya(d + "boundary"); size_t k = s.find('}'); std::string g = s.substr(k + 1); size_t p = g.find('(') + 1;
        for (;;) { size_t a = g.find('{', p); if (a == std::string::npos) break; std::istringstream ns(g.substr(p, a - p)); Yama y; ns >> y.ad; size_t e = g.find('}', a); std::string b = g.substr(a, e - a);
            auto al = [&](const char* key) { size_t q = b.find(key); if (q == std::string::npos) return std::string(); std::istringstream x(b.substr(q + std::strlen(key))); std::string w; x >> w; while (!w.empty() && w.back() == ';') w.pop_back(); return w; };
            y.tip = al("type "); y.n = std::atoi(al("nFaces").c_str()), y.bas = std::atoi(al("startFace").c_str()); m.yama.push_back(y); p = e + 1; }
    }
    return m;
}
} // namespace foam
#endif

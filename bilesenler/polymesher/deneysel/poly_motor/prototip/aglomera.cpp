// aglomera <polyMesh> <cikti kasasi> [--kip kuyruk|acgozlu] [--hedef oran] [--maxyuz 30] [--maxhacim 2.5] [--no 65] [--sk 3.5]
//          [--icbukey 0|1] [--kucuk r]  : kalite kisitli hucre birlestirme (yuz geometrisi degismez, yalniz ortak yuzler kalkar).
//   --kucuk r : yalniz hacmi, komsularinin ortanca hacminin r katindan kucuk hucreler tohum olur (artik/minik hucre temizligi)
// Korunan: duvar yamalarina degen hucreler ve onlarin prizma sutunlari (BL), yama tanimlari, sinir yuzleri.
// Kabul: birlesim tek basit kapali yuzey (her kenar iki kez, Euler 2), pozitif hacim ve piramitler, aci / carpiklik / hacim orani / yuz
// sayisi sinirlari, icbukey hucre olusmamasi (iki parcadan biri zaten icbukeyse serbest). Kuyruk: en iyi aday once, tembel gecersizleme.
#include "foam_yaz.hpp"
#include "olcut.hpp"
#include <chrono>
#include <map>
#include <queue>
#include <set>
using namespace foam;
struct Ag
{
    Mesh& m; Geo g; std::vector<std::vector<int>> cf; std::vector<int> surum; std::vector<char> koru, canli, icb; double maxHac, noS, skS; int maxYuz; bool icSerbest;
    std::map<std::string, long> red;
    int kom(int f, int c) const { return size_t(f) >= m.neigh.size() ? -1 : m.owner[size_t(f)] == c ? m.neigh[size_t(f)] : m.owner[size_t(f)]; }
    double yon(int f, int c) const { return m.owner[size_t(f)] == c ? 1 : -1; }
    explicit Ag(Mesh& mm) : m(mm), g(geo(mm)), cf(size_t(mm.nCells)), surum(size_t(mm.nCells), 0), koru(size_t(mm.nCells), 0), canli(size_t(mm.nCells), 1), icb(size_t(mm.nCells), 0)
    {
        for (int c = 0; c < m.nCells; ++c) cf[size_t(c)].assign(g.cf.begin() + g.cs[size_t(c)], g.cf.begin() + g.cs[size_t(c) + 1]), icb[size_t(c)] = icbukey(m, g, c);
    }
    // duvar yuzunden baslayan prizma sutunu: karsi yuz = giris yuzuyle hic ortak noktasi olmayan, ayni kose sayili tek yuz ve oteki butun yuzler dortgen
    int katmanlariKoru()
    {
        int n = 0;
        for (const Yama& y : m.yama) if (y.tip == "wall") for (int f0 = y.bas; f0 < y.bas + y.n; ++f0)
        {
            int f = f0, c = m.owner[size_t(f0)]; koru[size_t(c)] = 1;
            for (int k = 0; k < 200; ++k)
            {
                const std::set<int> P(m.fv.begin() + m.fs[size_t(f)], m.fv.begin() + m.fs[size_t(f) + 1]); int kars = -1, say = 0; bool priz = true;
                for (int h : cf[size_t(c)]) if (h != f) { int o = 0; for (int64_t i = m.fs[size_t(h)]; i < m.fs[size_t(h) + 1]; ++i) o += int(P.count(m.fv[size_t(i)])); if (!o) kars = h, ++say; else if (o < 2) priz = false; }
                if (say != 1 || !priz || m.fs[size_t(kars) + 1] - m.fs[size_t(kars)] != int64_t(P.size()) || cf[size_t(c)].size() > P.size() * 2 + 2) break;
                koru[size_t(c)] = 1, ++n; f = kars, c = kom(f, c); if (c < 0) break;
            }
        }
        return n;
    }
    double yuzAciV(V S, V o, V n) const { const V d = n - o; return std::acos(std::max(-1.0, std::min(1.0, dot(d, S) / (mag(d) * mag(S) + 1e-300)))) * 57.29577951308232; }
    double carp(int f, V o, V n, bool ic) const
    {
        const V Cf = g.fC[size_t(f)], S = g.fS[size_t(f)], Cpf = Cf - o; V d = n - o; if (!ic) { const V u = (1 / (mag(S) + 1e-300)) * S; d = dot(u, Cpf) * u; }
        const V sv = Cpf - (dot(S, Cpf) / (dot(S, d) + 1e-300)) * d; const double sm = mag(sv); const V sh = (1 / (sm + 1e-300)) * sv; double fd = (ic ? 0.2 : 0.4) * mag(d) + 1e-300;
        for (int64_t k = m.fs[size_t(f)]; k < m.fs[size_t(f) + 1]; ++k) fd = std::max(fd, std::fabs(dot(sh, m.pts[size_t(m.fv[size_t(k)])] - Cf)));
        return sm / fd;
    }
    // birlesim a U b: puan (buyuk iyi) ya da -1 (ret, neden sayilir)
    double dene(int a, int b, std::vector<int>* kabuk = nullptr, V* mk = nullptr, double* vk = nullptr)
    {
        auto ret = [&](const char* n) { ++red[n]; return -1.0; };
        if (koru[size_t(a)] || koru[size_t(b)]) return ret("korunan katman");
        std::vector<int> K; std::vector<double> s; int ort = 0; double A0 = 0; const double v = g.vol[size_t(a)] + g.vol[size_t(b)];
        for (int f : cf[size_t(a)]) if (kom(f, a) == b) ++ort, A0 += mag(g.fS[size_t(f)]); else K.push_back(f), s.push_back(yon(f, a));
        for (int f : cf[size_t(b)]) if (kom(f, b) != a) K.push_back(f), s.push_back(yon(f, b));
        if (!ort || int(K.size()) > maxYuz) return ret("yuz sayisi");
        { std::vector<double> kv; for (int c : {a, b}) for (int f : cf[size_t(c)]) if (const int k = kom(f, c); k >= 0 && k != a && k != b) kv.push_back(g.vol[size_t(k)]); if (kv.empty() || v > maxHac * yuzdelik(kv, .5)) return ret("hacim"); } // yerel boyut alani: komsularin ortancasi
        const V M = (1 / v) * (g.vol[size_t(a)] * g.cC[size_t(a)] + g.vol[size_t(b)] * g.cC[size_t(b)]); double kotu = 0, S = 0;
        for (size_t k = 0; k < K.size(); ++k)
        {
            const int f = K[k]; const V Sf = s[k] * g.fS[size_t(f)]; S += mag(Sf); if (!(dot(Sf, g.fC[size_t(f)] - M) > 0)) return ret("negatif piramit");
            const int c = kom(f, kom(f, a) >= 0 && (m.owner[size_t(f)] == a || m.neigh[size_t(f)] == a) ? a : b); const bool ic = size_t(f) < m.neigh.size();
            if (ic) { const V n = g.cC[size_t(c)]; const double q = yuzAciV(Sf, M, n); if (q > noS) return ret("aci"); kotu = std::max(kotu, q / noS); }
            const V o1 = !ic || s[k] > 0 ? M : g.cC[size_t(c)], n1 = !ic ? M : s[k] > 0 ? g.cC[size_t(c)] : M; const double sk = carp(f, o1, n1, ic); if (sk > skS) return ret("carpiklik"); kotu = std::max(kotu, sk / skS);
        }
        if (!(icSerbest || icb[size_t(a)] || icb[size_t(b)]))
            for (size_t i = 0; i < K.size(); ++i) { const V n = (s[i] / (mag(g.fS[size_t(K[i])]) + 1e-300)) * g.fS[size_t(K[i])]; for (size_t j = 0; j < K.size(); ++j) if (j != i) { const V r = g.fC[size_t(K[j])] - g.fC[size_t(K[i])]; if (dot(r, n) > -1e-6 * mag(r)) return ret("icbukey"); } }
        std::map<std::pair<int, int>, std::pair<int, int>> E; std::set<int> P; // topoloji
        for (size_t k = 0; k < K.size(); ++k) { const int64_t b0 = m.fs[size_t(K[k])], e0 = m.fs[size_t(K[k]) + 1]; for (int64_t i = b0; i < e0; ++i) { const int p = m.fv[size_t(i)], q = m.fv[size_t(i + 1 < e0 ? i + 1 : b0)]; auto& e = E[std::minmax(p, q)]; ++e.first, e.second += (p < q) == (s[k] > 0) ? 1 : -1; P.insert(p); } }
        for (auto& e : E) if (e.second.first != 2 || e.second.second) return ret("topoloji");
        if (long(P.size()) - long(E.size()) + long(K.size()) != 2) return ret("topoloji");
        for (int f : cf[size_t(a)]) if (kom(f, a) == b) for (int64_t i = m.fs[size_t(f)]; i < m.fs[size_t(f) + 1]; ++i) if (!P.count(m.fv[size_t(i)])) return ret("bosta nokta");
        if (kabuk) *kabuk = K, *mk = M, *vk = v;
        return 36 * 3.14159265358979 * v * v / (S * S * S) + (1 - kotu) + A0 / S; // yuvarlaklik + sinirlara uzaklik + ortak alan payi
    }
    void birlestir(int a, int b) // b, a'ya katilir
    {
        std::vector<int> K; V M; double v; dene(a, b, &K, &M, &v);
        for (int f : cf[size_t(b)]) { if (m.owner[size_t(f)] == b) m.owner[size_t(f)] = a; if (size_t(f) < m.neigh.size() && m.neigh[size_t(f)] == b) m.neigh[size_t(f)] = a; }
        cf[size_t(a)] = K, cf[size_t(b)].clear(), g.cC[size_t(a)] = M, g.vol[size_t(a)] = v, canli[size_t(b)] = 0;
        ++surum[size_t(a)], ++surum[size_t(b)]; for (int f : K) if (const int c = kom(f, a); c >= 0) ++surum[size_t(c)];
        bool q = false; for (size_t i = 0; i < K.size() && !q; ++i) { const V n = (yon(K[i], a) / (mag(g.fS[size_t(K[i])]) + 1e-300)) * g.fS[size_t(K[i])]; for (size_t j = 0; j < K.size(); ++j) if (j != i) { const V r = g.fC[size_t(K[j])] - g.fC[size_t(K[i])]; if (dot(r, n) > -1e-6 * mag(r)) { q = true; break; } } }
        icb[size_t(a)] = q;
    }
};
int main(int ac, char** av)
{
    auto se = [&](const char* k, const char* v) { for (int i = 3; i + 1 < ac; ++i) if (!std::strcmp(av[i], k)) return std::string(av[i + 1]); return std::string(v); }; auto sd = [&](const char* k, const char* v) { return std::atof(se(k, v).c_str()); };
    Mesh m = oku(av[1]); const Ozet once = olc(m, geo(m)); const auto t0 = std::chrono::steady_clock::now();
    Ag A(m); A.maxYuz = int(sd("--maxyuz", "30")), A.maxHac = sd("--maxhacim", "2.5"), A.noS = sd("--no", "65"), A.skS = sd("--sk", "3.5"), A.icSerbest = sd("--icbukey", "0") > 0; const int nBL = A.katmanlariKoru(); const double hedef = sd("--hedef", "0"), kr = sd("--kucuk", "0");
    int hucre = m.nCells, nb = 0; const int N = m.nCells; long atilan = 0;
    auto tohum = [&](int c) { if (!A.canli[size_t(c)] || A.koru[size_t(c)]) return false; if (kr <= 0) return true; std::vector<double> v; for (int f : A.cf[size_t(c)]) if (const int k = A.kom(f, c); k >= 0) v.push_back(A.g.vol[size_t(k)]); return !v.empty() && A.g.vol[size_t(c)] < kr * yuzdelik(v, .5); };
    auto eniyi = [&](int c, double& p) { std::set<int> K; for (int f : A.cf[size_t(c)]) if (const int k = A.kom(f, c); k >= 0) K.insert(k); int e = -1; p = 0; for (int k : K) if (const double q = A.dene(c, k); q > p) p = q, e = k; return e; };
    if (se("--kip", "kuyruk") == "acgozlu") { for (int c = 0; c < N && hucre > hedef * N; ++c) if (tohum(c)) { double p; if (const int k = eniyi(c, p); k >= 0) A.birlestir(std::min(c, k), std::max(c, k)), --hucre, ++nb; } }
    else
    {
        struct K { double p; int a, b, sa, sb; bool operator<(const K& o) const { return p != o.p ? p < o.p : std::tie(a, b) > std::tie(o.a, o.b); } }; std::priority_queue<K> Q;
        auto ekle = [&](int c) { if (!tohum(c)) return; double p; if (const int k = eniyi(c, p); k >= 0) Q.push({p, c, k, A.surum[size_t(c)], A.surum[size_t(k)]}); };
        for (int c = 0; c < N; ++c) ekle(c);
        while (!Q.empty() && hucre > hedef * N) { const K k = Q.top(); Q.pop(); if (!A.canli[size_t(k.a)]) continue; if (!A.canli[size_t(k.b)] || k.sa != A.surum[size_t(k.a)] || k.sb != A.surum[size_t(k.b)]) { ++atilan; ekle(k.a); continue; } A.birlestir(std::min(k.a, k.b), std::max(k.a, k.b)), --hucre, ++nb; ekle(std::min(k.a, k.b)); }
    }
    const double sn = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
    Mesh y; y.pts = m.pts, y.fs.assign(1, 0); std::vector<int> yeni(static_cast<size_t>(N), -1); for (int c = 0; c < N; ++c) if (A.canli[size_t(c)]) yeni[size_t(c)] = y.nCells++;
    const int nI = int(m.neigh.size()); for (int f = 0; f < int(m.owner.size()); ++f) { if (f < nI && m.owner[size_t(f)] == m.neigh[size_t(f)]) continue; y.owner.push_back(yeni[size_t(m.owner[size_t(f)])]); if (f < nI) y.neigh.push_back(yeni[size_t(m.neigh[size_t(f)])]); y.fv.insert(y.fv.end(), m.fv.begin() + m.fs[size_t(f)], m.fv.begin() + m.fs[size_t(f) + 1]), y.fs.push_back(int64_t(y.fv.size())); }
    y.yama = m.yama; const int kay = nI - int(y.neigh.size()); for (Yama& t : y.yama) t.bas -= kay;
    sirala(y), yaz(y, av[2]);
    std::printf("{\"korunanKatman\":%d,\"birlesme\":%d,\"bayat\":%ld,\"sure_s\":%.3f,\"ret\":{", nBL, nb, atilan, sn); bool ilk = true; for (auto& r : A.red) std::printf("%s\"%s\":%ld", ilk ? "" : ",", r.first.c_str(), r.second), ilk = false; std::printf("},\n\"once\":"); yaz(once); std::printf(",\"sonra\":"); yaz(olc(y, geo(y))); std::printf("}\n");
}

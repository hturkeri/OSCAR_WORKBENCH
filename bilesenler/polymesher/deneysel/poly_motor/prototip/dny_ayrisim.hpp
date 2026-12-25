// dny_ayrisim.hpp - DENEYSEL: poly ag ayrisim onbellegi (yuz merkezi/alan vektoru, hucre merkezi/hacmi/determinanti,
// icbukeylik, yuz bitleri) - quality/engine.cpp Metrics (review20 'measure') icin surumlu, artimli ve paralel karsilik.
//
// 'measure' her cagrida BUTUN agi seri olarak yeniden kurar; ayni yuzun geometrisi 5 kez (iki hucre x {geometri, icbukey} + yuz)
// ve her seferinde yigin (heap) ayirmasiyla hesaplanir. Burada:
//   anahtar     topoloji imzasi (sayilar + offset/nokta/sahip/komsu dizilerinin 64 bit karmasi) + nokta koordinatlarinin KOPYASI
//   gecersizleme  topoloji imzasi degisti -> her sey yeniden. Aynisi: koordinati BIT BIT degisen noktalar -> onlarin yuzleri ->
//               o yuzlerin hucreleri -> o hucrelerin butun yuzleri (yuz bitleri iki hucre merkezine baglidir)
//   sonuc       'measure' ile ayni islemler ayni sirayla: cikti bit bit ayni (PM_ONBELLEK_DENETLE=1 her cagrida karsilastirir)
//   bellek      yuz basina 57, hucre basina 41, nokta basina 25 bayt (rapor: bytes())
// PM_AYRISIM: eski (uretim yolu) | paralel (onbelleksiz, paralel) | onbellek (varsayilan)
#ifndef DNY_AYRISIM_HPP
#define DNY_AYRISIM_HPP
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <vector>
#ifdef _OPENMP
#include <omp.h>
#endif
// 'transition20' ad alani icinde (V, Face, Mesh tanimlarindan sonra) icerilir.
struct Ayrisim
{
    enum Kip { ESKI, PARALEL, ONBELLEK };
    static Kip kip()
    {
        static const Kip k = [] { const char* e = std::getenv("PM_AYRISIM"); return e && !std::strcmp(e, "eski") ? ESKI : e && !std::strcmp(e, "paralel") ? PARALEL : ONBELLEK; }();
        return k;
    }
    uint64_t imza = 0; bool dolu = false;
    vector<V> P, fc, fs, cx; vector<double> cv, cd; vector<unsigned char> sound, conc, pd, fd, cd1; vector<int> fb;
    long nTam = 0, nArtim = 0; double sn = 0, eskiYuz = 0; long yuzHesap = 0, yuzToplam = 0;
    static int is(long n) { int t = 1;
#ifdef _OPENMP
        t = omp_in_parallel() ? 1 : std::max(1, std::min<int>(omp_get_max_threads(), int(n / 2000) + 1));
#endif
        (void)n; return t; }
    size_t bytes() const { return P.capacity() * 24 + fc.capacity() * 48 + cx.capacity() * 24 + cv.capacity() * 16 + sound.capacity() + conc.capacity() + pd.capacity() + fd.capacity() + cd1.capacity() + fb.capacity() * 4; }
    static uint64_t karma(const int* x, long n, uint64_t h) // blok karmalarinin sirali birlesimi: is parcacigi sayisindan bagimsiz
    {
        const long B = 1 << 16, nb = (n + B - 1) / B; vector<uint64_t> p(static_cast<size_t>(nb));
#pragma omp parallel for num_threads(is(n / 8)) schedule(static)
        for (long b = 0; b < nb; ++b) { uint64_t k = 0x9E3779B97F4A7C15ull ^ uint64_t(b); for (long i = b * B, e = std::min(n, (b + 1) * B); i < e; ++i) { k ^= uint32_t(x[i]); k *= 0xff51afd7ed558ccdull; k ^= k >> 32; } p[size_t(b)] = k; }
        for (uint64_t k : p) { h ^= k; h *= 0xc4ceb9fe1a85ec53ull; h ^= h >> 29; }
        return h ^ uint64_t(n);
    }
    int olc(int ni, int nc, const V* p, const int* a, const int* v, const int* o, const int* n, const int* row, const int* list, double* vol, double* det, int* mask, int* bits)
    {
        const auto t0 = std::chrono::steady_clock::now();
        int nf = 0; // yuz sayisi: hucre listesindeki girdiler = nf + ni
        nf = row[nc] - ni; const int np = [&] { int m = -1; for (long i = 0; i < a[nf]; ++i) m = std::max(m, v[i]); return m + 1; }();
        uint64_t h = karma(a, nf + 1L, uint64_t(ni) << 32 ^ uint64_t(nc)); h = karma(v, a[nf], h), h = karma(o, nf, h), h = karma(n, ni, h);
        const bool tam = kip() == PARALEL || !dolu || h != imza || P.size() != size_t(np);
        if (tam)
        {
            ++nTam; dolu = false; P.assign(p, p + np), fc.resize(size_t(nf)), fs.resize(size_t(nf)), cx.resize(size_t(nc)), cv.resize(size_t(nc)), cd.resize(size_t(nc));
            sound.resize(size_t(nf)), conc.resize(size_t(nc)), fb.resize(size_t(ni)), pd.assign(size_t(np), 1), fd.assign(size_t(nf), 1), cd1.assign(size_t(nc), 1);
        }
        else
        {
            ++nArtim;
#pragma omp parallel for num_threads(is(np)) schedule(static)
            for (int i = 0; i < np; ++i) { pd[size_t(i)] = std::memcmp(&P[size_t(i)], &p[i], sizeof(V)) != 0; if (pd[size_t(i)]) P[size_t(i)] = p[i]; }
#pragma omp parallel for num_threads(is(nf)) schedule(static)
            for (int f = 0; f < nf; ++f) { unsigned char d = 0; for (int k = a[f]; k < a[f + 1] && !d; ++k) d = pd[size_t(v[k])]; fd[size_t(f)] = d; }
#pragma omp parallel for num_threads(is(nc)) schedule(static)
            for (int c = 0; c < nc; ++c) { unsigned char d = 0; for (int k = row[c]; k < row[c + 1] && !d; ++k) d = fd[size_t(list[k])]; cd1[size_t(c)] = d; }
        }
        long yh = 0;
#pragma omp parallel for num_threads(is(nf)) schedule(dynamic, 1024) reduction(+ : yh)
        for (int f = 0; f < nf; ++f) if (fd[size_t(f)]) yuz(p, v + a[f], a[f + 1] - a[f], f), ++yh;
        yuzHesap += yh, yuzToplam += nf;
#pragma omp parallel for num_threads(is(nc)) schedule(dynamic, 256)
        for (int c = 0; c < nc; ++c) if (cd1[size_t(c)]) hucre(ni, o, row, list, c);
#pragma omp parallel for num_threads(is(ni)) schedule(dynamic, 1024)
        for (int f = 0; f < ni; ++f) if (cd1[size_t(o[f])] || cd1[size_t(n[f])]) fb[size_t(f)] = yuzBit(p, v + a[f], a[f + 1] - a[f], f, cx[size_t(o[f])], cx[size_t(n[f])]);
#pragma omp parallel for num_threads(is(nc)) schedule(static)
        for (int c = 0; c < nc; ++c)
        {
            vol[c] = cv[size_t(c)], det[c] = cd[size_t(c)]; int m = (cd[size_t(c)] < .001 ? 4 : 0) + (conc[size_t(c)] ? 8 : 0);
            for (int k = row[c]; k < row[c + 1]; ++k) if (list[k] < ni) m |= fb[size_t(list[k])] & 3; // 'measure': iki hucreye de b
            mask[c] = m;
        }
        std::copy(fb.begin(), fb.end(), bits);
        imza = h, dolu = true; sn += std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
        return 0;
    }
private:
    void yuz(const V* p, const int* r, int n, int f) // transition20::Face kurucusu
    {
        V avg; for (int i = 0; i < n; ++i) avg = avg + p[r[i]];
        avg = avg / double(size_t(n)); V c, s; double area = 0;
        for (int j = 0; j < n; ++j) { V x = p[r[j]] - avg, y = p[r[j + 1 == n ? 0 : j + 1]] - avg, t = cross(x, y) * .5; double q = mag(t); s = s + t, c = c + (x + y) * (q / 3.), area += q; }
        c = avg + c / std::max(area, 1e-80); fc[size_t(f)] = c, fs[size_t(f)] = s;
        bool ok = true;
        if (n != 3) for (int i = 0; i < n && ok; ++i) { V x = p[r[i]] - p[r[(i + n - 1) % n]], y = p[r[(i + 1) % n]] - p[r[i]]; if (dot(cross(x, y), s) <= 0 && mag(cross(x, y)) > .17364817766693 * mag(x) * mag(y)) ok = false; }
        sound[size_t(f)] = ok;
    }
    void hucre(int ni, const int* o, const int* row, const int* list, int id) // Mesh::geometry + Mesh::concave
    {
        const int b = row[id], e = row[id + 1]; V mean, r; double vol = 0., A = 0, B = 0, C = 0, D = 0, E = 0, F = 0, W = 0, N = 0;
        for (int k = b; k < e; ++k) mean = mean + fc[size_t(list[k])];
        mean = mean / double(size_t(e - b));
        for (int k = b; k < e; ++k)
        {
            const int f = list[k]; V q = fc[size_t(f)] - mean, s = fs[size_t(f)]; double w = dot(q, s) * (o[f] == id ? 1. : -1.); r = r + q * (.75 * w); vol += w;
            if (f >= ni) continue;
            A += s.x * s.x; B += s.x * s.y; C += s.x * s.z; D += s.y * s.y; E += s.y * s.z; F += s.z * s.z; W += mag(s); N++;
        }
        cd[size_t(id)] = std::abs(A * (D * F - E * E) - B * (B * F - C * E) + C * (B * E - C * D)) * std::pow(N / W, 6) / 8.;
        cx[size_t(id)] = mean + r / vol, cv[size_t(id)] = vol / 3.;
        bool cc = false;
        for (int i = b; i < e && !cc; ++i)
        {
            const V fcI = fc[size_t(list[i])]; const V u = fs[size_t(list[i])] * ((o[list[i]] == id ? 1. : -1.) / mag(fs[size_t(list[i])]));
            for (int j = b; j < e; ++j) if (j != i) { const V d = fc[size_t(list[j])] - fcI; if (dot(d, u) > -1.0e-6 * mag(d)) { cc = true; break; } }
        }
        conc[size_t(id)] = cc;
    }
    int yuzBit(const V* p, const int* r, int n, int f, V x, V y) const
    {
        const V c = fc[size_t(f)], s = fs[size_t(f)]; const double ms = mag(s), md = mag(y - x), ds = dot(s, y - x);
        int b = (!tets(p, r, n, c, x, y) ? 1 : 0) + (ds <= .42261826174069944 * ms * md ? 2 : 0); double wt = 0, sk = quality(p, r, n, c, s, x, y, wt); const bool err = !(ds > .342073 * ms * md);
        return b + (!sound[size_t(f)] ? 4 : 0) + (err ? 8 : 0) + (!err && wt < .05 ? 16 : 0) + (!err && sk >= 3.49796 ? 32 : 0);
    }
    static bool tets(const V* p, const int* r, int n, V c, V x, V y)
    {
        for (int i = 0; i < n; i++) { V t = cross(p[r[i]] - c, p[r[i + 1 == n ? 0 : i + 1]] - c); if (dot(t, c - x) <= 0. || dot(t, y - c) <= 0.) return false; }
        if (n == 3) return true;
        for (int j = 0; j < n; j++)
        {
            V base = p[r[j]]; bool ok = true;
            for (int k = 1; k < n - 1; k++) { V t = cross(p[r[(j + k) % n]] - base, p[r[(j + k + 1) % n]] - base); if (dot(t, base - x) <= 0. || dot(t, y - base) <= 0.) { ok = false; break; } }
            if (ok) return true;
        }
        return false;
    }
    static double quality(const V* p, const int* r, int n, V c, V s, V x, V y, double& weight)
    {
        V d = y - x; double l = mag(d), dn = dot(s, d); if (!(dn > .34215 * l * mag(s))) return 100;
        double t = dot(s, c - x) / dn; weight = std::min(t, 1. - t); if (!(weight > 0)) return 100;
        V sk = c - x - d * t; double m = mag(sk); if (m == 0.) return 0.;
        double w = .2 * l * m; for (int j = 0; j < n; ++j) w = std::max(w, std::abs(dot(sk, p[r[j]] - c))); return m * m / w;
    }
};
// 'measure' yerine cagrilir. Onbellek cagiranin nesnesidir (genel durum yok): omru bir optimize() cagrisi.
inline int measureOnbellek(Ayrisim& A, int ni, int nc, V* p, const int* a, const int* v, const int* o, const int* n, const int* row, const int* list, const int* flag, double* vol, double* det, int* mask, int* bits)
{
    if (Ayrisim::kip() == Ayrisim::ESKI)
    {
        const auto t0 = std::chrono::steady_clock::now(); const int rc = measure(ni, nc, p, a, v, o, n, row, list, flag, vol, det, mask, bits);
        ++A.nTam, A.sn += std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(); return rc;
    }
    A.olc(ni, nc, p, a, v, o, n, row, list, vol, det, mask, bits);
    static const bool den = std::getenv("PM_ONBELLEK_DENETLE") != nullptr;
    if (den)
    {
        vector<double> V1(static_cast<size_t>(nc)), D1(static_cast<size_t>(nc)); vector<int> M1(static_cast<size_t>(nc)), B1(static_cast<size_t>(ni));
        const int rc = measure(ni, nc, p, a, v, o, n, row, list, flag, V1.data(), D1.data(), M1.data(), B1.data());
        const bool es = !rc && !std::memcmp(V1.data(), vol, size_t(nc) * 8) && !std::memcmp(D1.data(), det, size_t(nc) * 8) && !std::memcmp(M1.data(), mask, size_t(nc) * 4) && !std::memcmp(B1.data(), bits, size_t(ni) * 4);
        std::printf("[DENEY] ayrisim denetimi: %s\n", es ? "bit bit ayni" : "FARKLI");
        if (!es) throw std::runtime_error("ayrisim onbellegi farkli");
    }
    return 0;
}
#endif

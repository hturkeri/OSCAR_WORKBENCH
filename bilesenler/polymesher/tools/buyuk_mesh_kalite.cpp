// Kullanim: buyuk_mesh_kalite <polyMesh dizini> <olcek (m->mm: 1000)> <A1|A2|B|C> <calisma dizini> [sure_butcesi_s]
// Asamalar: A1 noktalar, A2 yuzler/owner/neighbour ikili onbellege (ikisi de "done" yazana kadar tekrarlanir),
// B hucre geometrisi, C olcumler (JSON stdout). MQ_WHERE=1: bozuk ayrisma tetli yuzlerin konumu stderr.
// mq.cpp - streaming OpenFOAM ascii polyMesh quality checker for very large meshes (low memory).
// Geometry as OpenFOAM primitiveMeshTools: face centre/area by fan triangles about the vertex average
// (area weighted), cell centre/volume by pyramids about the face-centre average.
// Reports: non-orthogonality, skewness (OpenFOAM-9 definition), neighbour volume ratio, orthogonal quality
// (Fluent-style, min over faces), concave (negative) face pyramids, face flatness, and the face-centre
// decomposition tets used for Lagrangian particle tracking: tet (cellCentre, faceCentre, p_i, p_i+1),
// signed volume relative to the face orientation seen from the cell, normalised q = 6*sqrt(2)*V / l_rms^3.
// Also: same statistics by axial region (x in mm) and for cells next to walls.
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <cmath>
#include <vector>
#include <string>
#include <algorithm>
#include <sys/mman.h>
#include <sys/stat.h>
#include <fcntl.h>
#include <unistd.h>
#include <chrono>
struct V3 { double x, y, z; };
static inline V3 operator+(V3 a, V3 b) { return {a.x + b.x, a.y + b.y, a.z + b.z}; }
static inline V3 operator-(V3 a, V3 b) { return {a.x - b.x, a.y - b.y, a.z - b.z}; }
static inline V3 operator*(double s, V3 a) { return {s * a.x, s * a.y, s * a.z}; }
static inline double dot(V3 a, V3 b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
static inline V3 cross(V3 a, V3 b) { return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x}; }
static inline double mag(V3 a) { return std::sqrt(dot(a, a)); }

struct MFile { const char* p; const char* e; size_t n; };
static MFile mapf(const std::string& fn) {
    int fd = open(fn.c_str(), O_RDONLY); if (fd < 0) { perror(fn.c_str()); exit(1); }
    struct stat st; fstat(fd, &st);
    void* m = mmap(nullptr, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0); close(fd);
    madvise(m, st.st_size, MADV_SEQUENTIAL);
    return {(const char*)m, (const char*)m + st.st_size, (size_t)st.st_size};
}
// skip FoamFile header and comments; position after the list count and '('
static const char* listStart(const char* p, const char* e, long& n) {
    // header block "FoamFile { ... }"
    const char* h = strstr(p, "FoamFile");
    if (h) { const char* b = strchr(h, '}'); p = b + 1; }
    while (p < e) {
        if (p[0] == '/' && p[1] == '/') { while (p < e && *p != '\n') ++p; continue; }
        if (p[0] == '/' && p[1] == '*') { p = strstr(p, "*/") + 2; continue; }
        if (*p >= '0' && *p <= '9') break;
        ++p;
    }
    n = strtol(p, (char**)&p, 10);
    while (*p != '(') ++p;
    return p + 1;
}
static inline long rdInt(const char*& p) {
    while (*p < '0' || *p > '9') { if (*p == '-') break; ++p; }
    bool neg = false; if (*p == '-') { neg = true; ++p; }
    long v = 0; while (*p >= '0' && *p <= '9') v = v * 10 + (*p++ - '0');
    return neg ? -v : v;
}
static inline double rdD(const char*& p) {
    while (!((*p >= '0' && *p <= '9') || *p == '-' || *p == '+' || *p == '.')) ++p;
    char* q; double v = strtod(p, &q); p = q; return v;
}
// histogram helper (linear bins) for percentiles
struct Hist {
    double lo, hi; std::vector<long> b; long n = 0; double mx = -1e300, mn = 1e300;
    Hist(double l, double h, int nb) : lo(l), hi(h), b(nb, 0) {}
    void add(double v) {
        n++; mx = std::max(mx, v); mn = std::min(mn, v);
        int i = int((v - lo) / (hi - lo) * b.size()); i = std::max(0, std::min(int(b.size()) - 1, i)); b[i]++;
    }
    double pct(double q) const {
        long t = (long)std::ceil(q * n); long c = 0;
        for (size_t i = 0; i < b.size(); ++i) { c += b[i]; if (c >= t) return lo + (i + 1) * (hi - lo) / b.size(); }
        return hi;
    }
};
struct LHist { // log10 bins
    Hist h; LHist(double l, double hh, int nb) : h(l, hh, nb) {}
    void add(double v) { h.n++; h.mx = std::max(h.mx, v); h.mn = std::min(h.mn, v);
        double lv = std::log10(std::max(v, 1e-300)); int i = int((lv - h.lo) / (h.hi - h.lo) * h.b.size());
        i = std::max(0, std::min(int(h.b.size()) - 1, i)); h.b[i]++; }
    double pct(double q) const { return std::pow(10.0, h.pct(q)); }
};


// ---- staged driver (each stage fits a short time budget; binary cache in W) ----
static std::string W;
static void wr(const std::string& n, const void* p, size_t b) { FILE* f = fopen((W + "/" + n).c_str(), "wb"); if (!f || fwrite(p, 1, b, f) != b) { perror(n.c_str()); exit(2); } fclose(f); }
template <class T> static std::vector<T> rdv(const std::string& n) {
    FILE* f = fopen((W + "/" + n).c_str(), "rb"); if (!f) { perror(n.c_str()); exit(2); }
    fseek(f, 0, SEEK_END); long b = ftell(f); fseek(f, 0, SEEK_SET); std::vector<T> v(b / sizeof(T));
    if (fread(v.data(), 1, b, f) != (size_t)b) exit(2); fclose(f); return v; }

int main(int argc, char** argv) {
    std::string d = argv[1]; const double scale = atof(argv[2]); std::string mode = argv[3]; W = argv[4];
    // A1 / A2 are resumable: each call works for at most `budget` seconds, appends to the cache files and
    // stores where it stopped in A1.state / A2.state; the caller repeats until "done" is printed.
    const double budget = argc > 5 ? atof(argv[5]) : 150.0;
    auto t0 = std::chrono::steady_clock::now();
    auto elapsed = [&] { return std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count(); };
    if (mode == "A1") {
        MFile fp = mapf(d + "/points"); long nP; const char* p0 = listStart(fp.p, fp.e, nP);
        long i = 0, off = p0 - fp.p; { FILE* s = fopen((W + "/A1.state").c_str(), "rb"); if (s) { if (fread(&i, 8, 1, s) != 1 || fread(&off, 8, 1, s) != 1) exit(2); fclose(s); } }
        if (i >= nP) { fprintf(stderr, "A1 done\n"); return 0; }
        const char* p = fp.p + off; FILE* out = fopen((W + "/points.bin").c_str(), i ? "ab" : "wb");
        std::vector<V3> buf; buf.reserve(1 << 20);
        while (i < nP) {
            V3 v; v.x = rdD(p) * scale; v.y = rdD(p) * scale; v.z = rdD(p) * scale; while (*p != ')') ++p; ++p; buf.push_back(v); ++i;
            if (buf.size() == (1u << 20)) { fwrite(buf.data(), sizeof(V3), buf.size(), out); buf.clear(); if (elapsed() > budget) break; }
        }
        fwrite(buf.data(), sizeof(V3), buf.size(), out); fclose(out);
        off = p - fp.p; FILE* s = fopen((W + "/A1.state").c_str(), "wb"); fwrite(&i, 8, 1, s); fwrite(&off, 8, 1, s); fclose(s);
        fprintf(stderr, i >= nP ? "A1 done %ld\n" : "A1 partial %ld\n", i); return 0;
    }
    if (mode == "A2") {
        MFile ff = mapf(d + "/faces"), fo = mapf(d + "/owner"), fn = mapf(d + "/neighbour");
        long nF, nO, nN; const char* q0 = listStart(ff.p, ff.e, nF); const char* qo0 = listStart(fo.p, fo.e, nO); const char* qn0 = listStart(fn.p, fn.e, nN);
        long f = 0, o1 = q0 - ff.p, o2 = qo0 - fo.p, o3 = qn0 - fn.p;
        { FILE* s = fopen((W + "/A2.state").c_str(), "rb"); if (s) { long t[4]; if (fread(t, 8, 4, s) != 4) exit(2); fclose(s); f = t[0]; o1 = t[1]; o2 = t[2]; o3 = t[3]; } }
        if (f >= nF) { fprintf(stderr, "A2 done\n"); return 0; }
        const char *q = ff.p + o1, *qo = fo.p + o2, *qn = fn.p + o3; const char* md = f ? "ab" : "wb";
        FILE *fnod = fopen((W + "/fnodes.bin").c_str(), md), *fsz = fopen((W + "/fsize.bin").c_str(), md),
             *fow = fopen((W + "/own.bin").c_str(), md), *fne = fopen((W + "/nei.bin").c_str(), md);
        std::vector<int> nb, ob, eb; std::vector<unsigned char> sb;
        auto flush = [&] { fwrite(nb.data(), 4, nb.size(), fnod); fwrite(sb.data(), 1, sb.size(), fsz); fwrite(ob.data(), 4, ob.size(), fow);
                           fwrite(eb.data(), 4, eb.size(), fne); nb.clear(); sb.clear(); ob.clear(); eb.clear(); };
        while (f < nF) {
            long n = rdInt(q); while (*q != '(') ++q; ++q; sb.push_back((unsigned char)n);
            for (long k = 0; k < n; ++k) nb.push_back((int)rdInt(q)); while (*q != ')') ++q; ++q;
            ob.push_back((int)rdInt(qo)); if (f < nN) eb.push_back((int)rdInt(qn)); ++f;
            if (sb.size() == (1u << 20)) { flush(); if (elapsed() > budget) break; }
        }
        flush(); fclose(fnod); fclose(fsz); fclose(fow); fclose(fne);
        long t[4] = {f, q - ff.p, qo - fo.p, qn - fn.p}; FILE* s = fopen((W + "/A2.state").c_str(), "wb"); fwrite(t, 8, 4, s); fclose(s);
        fprintf(stderr, f >= nF ? "A2 done %ld\n" : "A2 partial %ld\n", f); return 0;
    }
    std::vector<V3> X = rdv<V3>("points.bin"); long nP = X.size();
    std::vector<unsigned char> sz = rdv<unsigned char>("fsize.bin"); std::vector<int> own = rdv<int>("own.bin"), nei = rdv<int>("nei.bin");
    long nF = sz.size(), nI = nei.size(); long nC = 0; for (int o : own) nC = std::max<long>(nC, o + 1);
    MFile fnm = mapf(W + "/fnodes.bin"); const int* FN = (const int*)fnm.p;
    std::vector<int> fv; fv.reserve(256);
    auto faceGeom = [&](V3& Cf, V3& Sf, double& sumA) {
        int n = fv.size(); V3 a{0, 0, 0}; for (int k : fv) a = a + X[k]; a = (1.0 / n) * a;
        V3 S{0, 0, 0}, C{0, 0, 0}; double w = 0; sumA = 0;
        for (int i = 0; i < n; ++i) {
            V3 p1 = X[fv[i]], p2 = X[fv[(i + 1) % n]];
            V3 c = cross(p1 - a, p2 - a); double ta = 0.5 * mag(c);
            S = S + 0.5 * c; C = C + ta * ((1.0 / 3.0) * (p1 + p2 + a)); w += ta; sumA += ta;
        }
        Cf = w > 0 ? (1.0 / w) * C : a; Sf = S;
    };
    if (mode == "B") {
        std::vector<V3> cE(nC, V3{0, 0, 0}); std::vector<int> cN(nC, 0);
        { long off = 0; for (long f = 0; f < nF; ++f) { fv.assign(FN + off, FN + off + sz[f]); off += sz[f]; V3 Cf, Sf; double sa; faceGeom(Cf, Sf, sa);
            cE[own[f]] = cE[own[f]] + Cf; cN[own[f]]++; if (f < nI) { cE[nei[f]] = cE[nei[f]] + Cf; cN[nei[f]]++; } } }
        for (long c = 0; c < nC; ++c) cE[c] = (1.0 / cN[c]) * cE[c];
        std::vector<double> Vc(nC, 0.0); std::vector<V3> Cc(nC, V3{0, 0, 0}); long negPyr = 0; std::vector<char> concave(nC, 0);
        { long off = 0; for (long f = 0; f < nF; ++f) { fv.assign(FN + off, FN + off + sz[f]); off += sz[f]; V3 Cf, Sf; double sa; faceGeom(Cf, Sf, sa);
            long o = own[f]; double pv = dot(Sf, Cf - cE[o]) / 3.0; if (pv <= 0) { negPyr++; concave[o] = 1; }
            Vc[o] += pv; Cc[o] = Cc[o] + pv * (0.75 * Cf + 0.25 * cE[o]);
            if (f < nI) { long nb = nei[f]; double pn = -dot(Sf, Cf - cE[nb]) / 3.0; if (pn <= 0) { negPyr++; concave[nb] = 1; }
              Vc[nb] += pn; Cc[nb] = Cc[nb] + pn * (0.75 * Cf + 0.25 * cE[nb]); } } }
        long negV = 0, conc = 0; for (long c = 0; c < nC; ++c) { if (Vc[c] <= 0) negV++; conc += concave[c]; Cc[c] = (1.0 / Vc[c]) * Cc[c]; }
        wr("vol.bin", Vc.data(), nC * 8); wr("cc.bin", Cc.data(), nC * sizeof(V3));
        long st[3] = {negV, negPyr, conc}; wr("stB.bin", st, sizeof st);
        fprintf(stderr, "B done cells %ld\n", nC); return 0;
    }
    // mode C
    std::vector<double> Vc = rdv<double>("vol.bin"); std::vector<V3> Cc = rdv<V3>("cc.bin"); std::vector<long> stB = rdv<long>("stB.bin");
    long negV = stB[0], negPyr = stB[1], conc = stB[2];
    // pass 3: face metrics
    Hist hNO(0, 90, 9000), hSk(0, 10, 10000), hBSk(0, 10, 10000), hFlat(0, 1, 1000), hOQ(0, 1, 1000);
    LHist hVR(0, 4, 4000), hTq(-6, 1, 7000), hTqW(-6, 1, 7000);
    std::vector<float> oq(nC, 1.0f); std::vector<char> wallCell(nC, 0);
    long tetNeg = 0, tetLt1e3 = 0, tetLt1e2 = 0, faceTetBad = 0, faceTetBad2 = 0;
    // regional (axial x in mm) non-ortho / skew
    const int NR = 6; double xr[NR + 1] = {-1e9, 0, 13, 25, 60, 120, 1e9};
    std::vector<Hist> rNO(NR, Hist(0, 90, 900)); std::vector<Hist> rSk(NR, Hist(0, 10, 1000));
    long nb0 = 0;
    // boundary patch starts from boundary file are not needed: boundary faces are f >= nI
    { long off = 0;
      for (long f = 0; f < nF; ++f) {
        fv.assign(FN + off, FN + off + sz[f]); off += sz[f]; V3 Cf, Sf; double sumA; faceGeom(Cf, Sf, sumA);
        long o = own[f]; long nb = f < nI ? nei[f] : -1;
        double A = mag(Sf); hFlat.add(sumA > 0 ? A / sumA : 1);
        int n = fv.size();
        // decomposition tets for owner and neighbour
        double worstFace = 1e300;
        for (int side = 0; side < (nb >= 0 ? 2 : 1); ++side) {
          long c = side == 0 ? o : nb; double sgn = side == 0 ? 1.0 : -1.0; V3 P = Cc[c];
          for (int i = 0; i < n; ++i) {
            V3 a = X[fv[i]], b = X[fv[(i + 1) % n]];
            // tet (P, Cf, a, b): orientation so that a regular tet seen from the owner side is positive
            double vol = sgn * dot(cross(a - Cf, b - Cf), Cf - P) / 6.0;
            double l2 = (dot(P - Cf, P - Cf) + dot(P - a, P - a) + dot(P - b, P - b) + dot(Cf - a, Cf - a) + dot(Cf - b, Cf - b) + dot(a - b, a - b)) / 6.0;
            double qv = 6.0 * std::sqrt(2.0) * vol / std::pow(l2, 1.5);
            worstFace = std::min(worstFace, qv);
            if (qv <= 0) tetNeg++; else if (qv < 1e-3) tetLt1e3++; else if (qv < 1e-2) tetLt1e2++;
          }
        }
        hTq.add(worstFace); if (worstFace <= 0) faceTetBad++; if (worstFace < 1e-3) faceTetBad2++;
        if (worstFace <= 0 && std::getenv("MQ_WHERE"))
            fprintf(stderr, "BADTET f=%ld x=%.3f y=%.3f z=%.3f r=%.3f q=%.4f %s hO=%.4f\n", f, Cf.x, Cf.y, Cf.z, std::hypot(Cf.y, Cf.z), worstFace,
                    nb < 0 ? "boundary" : "internal", std::cbrt(Vc[o]));
        if (nb >= 0) {
          V3 dd = Cc[nb] - Cc[o]; double dm = mag(dd);
          double co = std::fabs(dot(dd, Sf)) / (dm * A + 1e-300); double no = std::acos(std::min(1.0, co)) * 180 / M_PI; hNO.add(no);
          // OpenFOAM-9 skewness
          V3 Cpf = Cf - Cc[o]; V3 sv = Cpf - (dot(Sf, Cpf) / (dot(Sf, dd) + 1e-300)) * dd; double svm = mag(sv);
          V3 svh = (1.0 / (svm + 1e-300)) * sv; double fd = 0.2 * dm;
          for (int k : fv) fd = std::max(fd, std::fabs(dot(svh, X[k] - Cf)));
          double sk = svm / (fd + 1e-300); hSk.add(sk);
          double vr = std::max(Vc[o] / Vc[nb], Vc[nb] / Vc[o]); hVR.add(std::log10(vr) >= 0 ? vr : 1);
          // orthogonal quality terms (Fluent): A.d_f and A.d_n
          V3 dfo = Cf - Cc[o], dfn = Cf - Cc[nb];
          double q1 = dot(Sf, dfo) / (A * mag(dfo) + 1e-300), q2 = -dot(Sf, dfn) / (A * mag(dfn) + 1e-300), q3 = co;
          float qo = (float)std::min({q1, q3}), qn = (float)std::min({q2, q3});
          oq[o] = std::min(oq[o], qo); oq[nb] = std::min(oq[nb], qn);
          double xm = 0.5 * (Cc[o].x + Cc[nb].x);
          for (int r = 0; r < NR; ++r) if (xm > xr[r] && xm <= xr[r + 1]) { rNO[r].add(no); rSk[r].add(sk); }
        } else {
          V3 Cpf = Cf - Cc[o]; V3 nrm = (1.0 / A) * Sf; V3 dd = dot(nrm, Cpf) * nrm;
          V3 sv = Cpf - dd; double svm = mag(sv); V3 svh = (1.0 / (svm + 1e-300)) * sv; double fd = 0.4 * mag(dd);
          for (int k : fv) fd = std::max(fd, std::fabs(dot(svh, X[k] - Cf)));
          hBSk.add(svm / (fd + 1e-300));
          double q1 = dot(Sf, Cpf) / (A * mag(Cpf) + 1e-300); oq[o] = std::min(oq[o], (float)q1);
          wallCell[o] = 1; nb0++;
        }
        if (f % 10000000 == 0) fprintf(stderr, "pass3 %ld\n", f);
      } }
    for (long c = 0; c < nC; ++c) hOQ.add(std::max(0.0f, oq[c]));
    // cell size stats by region
    Hist hH(0, 10, 10000); std::vector<Hist> rH(NR, Hist(0, 10, 2000)); std::vector<long> rN(NR, 0);
    double vmin = 1e300; for (long c = 0; c < nC; ++c) { double h = std::cbrt(Vc[c]); hH.add(h); vmin = std::min(vmin, Vc[c]);
      for (int r = 0; r < NR; ++r) if (Cc[c].x > xr[r] && Cc[c].x <= xr[r + 1]) { rH[r].add(h); rN[r]++; } }
    printf("{\n \"nodes\": %ld, \"faces\": %ld, \"internal\": %ld, \"cells\": %ld,\n", nP, nF, nI, nC);
    printf(" \"cell_volume_nonpositive\": %ld, \"negative_face_pyramids\": %ld, \"cells_with_negative_pyramid\": %ld,\n", negV, negPyr, conc);
    printf(" \"V_min_mm3\": %.6g, \"h_cell_mm_p01_p50_p99_max\": [%.4g, %.4g, %.4g, %.4g],\n", vmin, hH.pct(0.01), hH.pct(0.5), hH.pct(0.99), hH.mx);
    printf(" \"nonortho_p50_p95_p99_p999_max\": [%.3f, %.3f, %.3f, %.3f, %.3f],\n",
           hNO.pct(.5), hNO.pct(.95), hNO.pct(.99), hNO.pct(.999), hNO.mx);
    long g65 = 0, g70 = 0; for (size_t i = 0; i < hNO.b.size(); ++i) { double v = (i + 1) * 90.0 / hNO.b.size(); if (v > 65) g65 += hNO.b[i]; if (v > 70) g70 += hNO.b[i]; }
    printf(" \"nonortho_gt65_hist\": %ld, \"nonortho_gt70_hist\": %ld,\n", g65, g70);
    printf(" \"skew_p95_p99_max\": [%.4f, %.4f, %.4f], \"bskew_p99_max\": [%.4f, %.4f],\n", hSk.pct(.95), hSk.pct(.99), hSk.mx, hBSk.pct(.99), hBSk.mx);
    long vr10 = 0, vr50 = 0; for (size_t i = 0; i < hVR.h.b.size(); ++i) { double v = std::pow(10.0, (i + 1) * 4.0 / hVR.h.b.size()); if (v > 10) vr10 += hVR.h.b[i]; if (v > 50) vr50 += hVR.h.b[i]; }
    printf(" \"volratio_p95_p99_max\": [%.4f, %.4f, %.4f], \"volratio_gt10\": %ld, \"volratio_gt50\": %ld,\n", hVR.pct(.95), hVR.pct(.99), hVR.h.mx, vr10, vr50);
    long oq01 = 0, oq02 = 0; for (size_t i = 0; i < hOQ.b.size(); ++i) { double v = (i + 1) / 1000.0; if (v <= 0.1) oq01 += hOQ.b[i]; if (v <= 0.2) oq02 += hOQ.b[i]; }
    printf(" \"orthoQ_min_p01_p1_p50\": [%.4f, %.4f, %.4f, %.4f], \"orthoQ_le0.1\": %ld, \"orthoQ_le0.2\": %ld,\n", hOQ.mn, hOQ.pct(.0001), hOQ.pct(.01), hOQ.pct(.5), oq01, oq02);
    printf(" \"flatness_min_p001\": [%.4f, %.4f],\n", hFlat.mn, hFlat.pct(.00001));
    printf(" \"decomp_tets_nonpositive\": %ld, \"decomp_tets_q_lt_1e-3\": %ld, \"decomp_tets_q_lt_1e-2\": %ld,\n", tetNeg, tetLt1e3, tetLt1e2);
    printf(" \"faces_with_nonpositive_decomp_tet\": %ld, \"faces_with_decomp_tet_q_lt_1e-3\": %ld, \"face_worst_tet_q_min\": %.4g,\n", faceTetBad, faceTetBad2, hTq.h.mn);
    printf(" \"regions_x_mm\": [\n");
    for (int r = 0; r < NR; ++r)
      printf("  {\"x\": [%g, %g], \"cells\": %ld, \"h_p10_p50_p90\": [%.4g, %.4g, %.4g], \"nonortho_p50_p95_p99_max\": [%.2f, %.2f, %.2f, %.2f], \"skew_p99_max\": [%.3f, %.3f]}%s\n",
             xr[r], xr[r + 1], rN[r], rH[r].pct(.1), rH[r].pct(.5), rH[r].pct(.9), rNO[r].pct(.5), rNO[r].pct(.95), rNO[r].pct(.99), rNO[r].mx, rSk[r].pct(.99), rSk[r].mx, r + 1 < NR ? "," : "");
    printf(" ]\n}\n");
    return 0;
}

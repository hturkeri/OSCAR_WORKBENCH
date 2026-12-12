// OSCAR Private — AoS / SoA ölçümü (mimari 7. adım kararı için): Vec3-yoğun çekirdekler, kutu ağında.
// Derleme: g++ -std=c++17 -O2 -ffp-contract=off -I src -o soa_olcum tests/soa_olcum_main.cpp src/mesh/mesh.cpp src/core/json.cpp
// Kullanım: ./soa_olcum [n]   (n^3 hücre; varsayılan 100). "denetim 0" = iki düzen bit düzeyinde aynı sonuç.
#include <algorithm>
#include <chrono>
#include <cstdio>
#include <vector>
#include "core/json.hpp"
#include "mesh/mesh.hpp"
#include "mesh/CellFaceAddressing.hpp"
using namespace oscar;
template <class F> double best(F f, int rep = 15) {
    double b = 1e30;
    for (int r = 0; r < rep; ++r) {
        auto t0 = std::chrono::steady_clock::now(); f();
        b = std::min(b, std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count());
    }
    return b;
}
int main(int argc, char** argv) {
    int n = argc > 1 ? atoi(argv[1]) : 100;
    Json spec = Json::parse("{\"n\":[" + std::to_string(n) + "," + std::to_string(n) + "," + std::to_string(n) + "],\"min\":[0,0,0],\"max\":[1,1,1]}");
    Mesh m = makeBoxMesh(spec);
    m.computeGeometry();
    const label nC = m.nCells, nI = m.nInternalFaces();
    CellFaceAddressing A; A.build(m);
    std::vector<double> phi(nC); for (label c = 0; c < nC; ++c) phi[c] = 0.3 * m.C[c].x + std::sin(m.C[c].y);
    std::vector<double> Sx(m.nFaces()), Sy(m.nFaces()), Sz(m.nFaces());
    for (label f = 0; f < m.nFaces(); ++f) { Sx[f] = m.Sf[f].x; Sy[f] = m.Sf[f].y; Sz[f] = m.Sf[f].z; }
    std::vector<Vec3> U(nC); std::vector<double> Ux(nC), Uy(nC), Uz(nC);
    for (label c = 0; c < nC; ++c) { U[c] = Vec3(1 + m.C[c].x, m.C[c].y, 0.1); Ux[c] = U[c].x; Uy[c] = U[c].y; Uz[c] = U[c].z; }
    std::vector<Vec3> g(nC); std::vector<double> gx(nC), gy(nC), gz(nC), flux(nI), pf(m.nFaces());
    double chk = 0;
    // 1) saçma (scatter) Green-Gauss, iç yüzler
    double tA = best([&] {
        std::fill(g.begin(), g.end(), Vec3());
        for (label f = 0; f < nI; ++f) { const label o = m.owner[f], nb = m.neighbour[f];
            const double v = m.w[f] * phi[o] + (1 - m.w[f]) * phi[nb]; const Vec3 s = v * m.Sf[f]; g[o] += s; g[nb] -= s; } });
    double tS = best([&] {
        std::fill(gx.begin(), gx.end(), 0.0); std::fill(gy.begin(), gy.end(), 0.0); std::fill(gz.begin(), gz.end(), 0.0);
        for (label f = 0; f < nI; ++f) { const label o = m.owner[f], nb = m.neighbour[f];
            const double v = m.w[f] * phi[o] + (1 - m.w[f]) * phi[nb];
            const double sx = v * Sx[f], sy = v * Sy[f], sz = v * Sz[f];
            gx[o] += sx; gy[o] += sy; gz[o] += sz; gx[nb] -= sx; gy[nb] -= sy; gz[nb] -= sz; } });
    for (label c = 0; c < nC; ++c) chk += g[c].x - gx[c];
    // 2) toplama (gather) Green-Gauss: yüz değeri önce, hücre başına CSR
    for (label f = 0; f < nI; ++f) pf[f] = m.w[f] * phi[m.owner[f]] + (1 - m.w[f]) * phi[m.neighbour[f]];
    double tAg = best([&] {
        for (label c = 0; c < nC; ++c) { Vec3 a;
            for (label q = A.start[c]; q < A.start[c + 1]; ++q) { const label f = A.face[q]; if (f >= nI) continue;
                a += (A.sign[q] * pf[f]) * m.Sf[f]; } g[c] = a; } });
    double tSg = best([&] {
        for (label c = 0; c < nC; ++c) { double ax = 0, ay = 0, az = 0;
            for (label q = A.start[c]; q < A.start[c + 1]; ++q) { const label f = A.face[q]; if (f >= nI) continue;
                const double v = A.sign[q] * pf[f]; ax += v * Sx[f]; ay += v * Sy[f]; az += v * Sz[f]; }
            gx[c] = ax; gy[c] = ay; gz[c] = az; } });
    for (label c = 0; c < nC; ++c) chk += g[c].x - gx[c];
    // 3) yüz akısı phi_f = (w U_o + (1-w) U_n) . S_f
    double tAf = best([&] {
        for (label f = 0; f < nI; ++f) { const label o = m.owner[f], nb = m.neighbour[f];
            flux[f] = dot(m.w[f] * U[o] + (1 - m.w[f]) * U[nb], m.Sf[f]); } });
    double tSf = best([&] {
        for (label f = 0; f < nI; ++f) { const label o = m.owner[f], nb = m.neighbour[f]; const double w = m.w[f];
            flux[f] = (w * Ux[o] + (1 - w) * Ux[nb]) * Sx[f] + (w * Uy[o] + (1 - w) * Uy[nb]) * Sy[f] + (w * Uz[o] + (1 - w) * Uz[nb]) * Sz[f]; } });
    // 4) hücre başı akış (eksen ayrık, vektörleşebilir): U += a * g
    double tAc = best([&] { for (label c = 0; c < nC; ++c) U[c] += 1e-9 * g[c]; });
    double tSc = best([&] { for (label c = 0; c < nC; ++c) { Ux[c] += 1e-9 * gx[c]; Uy[c] += 1e-9 * gy[c]; Uz[c] += 1e-9 * gz[c]; } });
    std::printf("hücre %ld  (denetim %.3g)\n", nC, chk);
    std::printf("%-34s %9s %9s %7s\n", "çekirdek", "AoS ms", "SoA ms", "SoA/AoS");
    auto row = [](const char* a, double x, double y) { std::printf("%-34s %9.2f %9.2f %7.3f\n", a, 1e3 * x, 1e3 * y, y / x); };
    row("Green-Gauss saçma (yüz döngüsü)", tA, tS);
    row("Green-Gauss toplama (hücre CSR)", tAg, tSg);
    row("yüz akısı (U_f . S_f)", tAf, tSf);
    row("hücre güncellemesi (U += a g)", tAc, tSc);
}

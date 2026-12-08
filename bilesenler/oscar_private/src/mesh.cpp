#include "mesh.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <sstream>
#include <utility>

namespace oscar {

label Mesh::patchOfFace(label f) const {
    for (size_t p = 0; p < patches.size(); ++p)
        if (f >= patches[p].start && f < patches[p].start + patches[p].size) return label(p);
    return -1;
}

int Mesh::patchIndex(const std::string& name) const {
    for (size_t p = 0; p < patches.size(); ++p)
        if (patches[p].name == name) return int(p);
    return -1;
}

bool Mesh::hasEmpty() const {
    for (auto& p : patches)
        if (p.isEmpty() && p.size > 0) return true;
    return false;
}

void Mesh::scale(scalar s) {
    if (s == 1.0) return;
    for (auto& p : points) p *= s;
}

void Mesh::check() const {
    const label nF = nFaces(), nI = nInternalFaces();
    if (label(faceOffsets.size()) != nF + 1) throw Error("ağ: yüz ofsetleri sayısı tutarsız");
    if (nI > nF) throw Error("ağ: komşu sayısı yüz sayısından büyük");
    if (nCells <= 0) throw Error("ağ: hücre yok");
    const label nP = label(points.size());
    for (label v : faceConn)
        if (v < 0 || v >= nP) throw Error("ağ: yüz geçersiz nokta indisine başvuruyor");
    for (label f = 0; f < nF; ++f) {
        if (faceSize(f) < 3) throw Error("ağ: 3'ten az noktalı yüz (" + std::to_string(f) + ")");
        if (owner[f] < 0 || owner[f] >= nCells) throw Error("ağ: geçersiz sahip hücre");
    }
    for (label f = 0; f < nI; ++f) {
        if (neighbour[f] < 0 || neighbour[f] >= nCells) throw Error("ağ: geçersiz komşu hücre");
        if (neighbour[f] <= owner[f]) throw Error("ağ: iç yüzde komşu <= sahip (üst üçgen sıra bozuk)");
    }
    label covered = nI;
    for (auto& p : patches) {
        if (p.start != covered) throw Error("ağ: yama '" + p.name + "' başlangıç yüzü sıralı değil");
        covered += p.size;
    }
    if (covered != nF) throw Error("ağ: sınır yamaları tüm sınır yüzlerini kapsamıyor");
}

namespace {

// Tek yüzün geometrisi; pt(k) global nokta sırasındaki k. noktanın indisini verir. Formül İP-8g1 öncesiyle aynı
// (aynı işlem sırası) -> seride bit aynı.
template <class PointIndex>
void faceGeometry(const std::vector<Vec3>& points, label n, PointIndex pt, Vec3& Cf, Vec3& Sf) {
    if (n == 3) {
        const Vec3 &a = points[static_cast<size_t>(pt(0))], &b = points[static_cast<size_t>(pt(1))],
                   &c = points[static_cast<size_t>(pt(2))];
        Cf = (a + b + c) / 3.0;
        Sf = 0.5 * cross(b - a, c - a);
        return;
    }
    Vec3 pAvg;
    for (label k = 0; k < n; ++k) pAvg += points[static_cast<size_t>(pt(k))];
    pAvg /= scalar(n);
    Vec3 sumN, sumAc;
    scalar sumA = 0;
    for (label k = 0; k < n; ++k) {
        const Vec3& p0 = points[static_cast<size_t>(pt(k))];
        const Vec3& p1 = points[static_cast<size_t>(pt((k + 1) % n))];
        sumN += cross(p1 - p0, pAvg - p0);
    }
    scalar nm = mag(sumN);
    Vec3 nh = nm > VSMALL ? sumN / nm : Vec3();
    for (label k = 0; k < n; ++k) {
        const Vec3& p0 = points[static_cast<size_t>(pt(k))];
        const Vec3& p1 = points[static_cast<size_t>(pt((k + 1) % n))];
        Vec3 c = p0 + p1 + pAvg;
        scalar a = dot(cross(p1 - p0, pAvg - p0), nh);   // işaretli alan (çarpık yüzde sağlam)
        sumA += a;
        sumAc += a * c;
    }
    Cf = std::fabs(sumA) > VSMALL ? sumAc / (3.0 * sumA) : pAvg;
    Sf = 0.5 * sumN;
}

}  // namespace

void Mesh::buildCanonicalCellFaces() {
    const label nF = nFaces(), nI = nInternalFaces();
    std::vector<label> nCellFaces(static_cast<size_t>(nCells), 0);
    for (label f = 0; f < nF; ++f) ++nCellFaces[static_cast<size_t>(owner[static_cast<size_t>(f)])];
    for (label f = 0; f < nI; ++f) ++nCellFaces[static_cast<size_t>(neighbour[static_cast<size_t>(f)])];
    cellFaces.assign(static_cast<size_t>(nCells), {});
    for (label c = 0; c < nCells; ++c) cellFaces[static_cast<size_t>(c)].reserve(static_cast<size_t>(nCellFaces[static_cast<size_t>(c)]));
    for (label f = 0; f < nF; ++f) cellFaces[static_cast<size_t>(owner[static_cast<size_t>(f)])].push_back(f);
    for (label f = 0; f < nI; ++f) cellFaces[static_cast<size_t>(neighbour[static_cast<size_t>(f)])].push_back(f);
    // Seri ağ: yukarıdaki sıra zaten kanonik (global-sahip rolü f artan, sonra global-komşu rolü f artan).
    if (!hasGlobalFaceInfo()) return;
    // Alt ağ: rol global yöne göre belirlenir (ters yüzde yerel sahip = global komşu), sonra global yüz artan.
    for (label c = 0; c < nCells; ++c) {
        auto& cf = cellFaces[static_cast<size_t>(c)];
        auto key = [&](label f) {
            const bool localOwner = owner[static_cast<size_t>(f)] == c;
            const bool globalOwnerRole = localOwner == (faceGlobalFlip[static_cast<size_t>(f)] > 0);
            return std::make_pair(globalOwnerRole ? 0 : 1, faceGlobalId[static_cast<size_t>(f)]);
        };
        std::sort(cf.begin(), cf.end(), [&](label a, label b) { return key(a) < key(b); });
    }
}

void Mesh::computeGeometry() {
    const label nF = nFaces(), nI = nInternalFaces();
    const bool sub = hasGlobalFaceInfo();
    if (sub && (label(faceGlobalId.size()) != nF || label(faceGlobalFlip.size()) != nF))
        throw Error("ağ: faceGlobalId/faceGlobalFlip boyutu yüz sayısından farklı");
    Sf.assign(nF, Vec3());
    magSf.assign(nF, 0.0);
    Cf.assign(nF, Vec3());
    for (label f = 0; f < nF; ++f) {
        const label n = faceSize(f);
        const label* fp = facePoints(f);
        if (sub && faceGlobalFlip[static_cast<size_t>(f)] < 0) {
            // yerel sıra [q0, q(n-1) ... q1] -> global sıra q_k = yerel[(n-k) mod n]
            faceGeometry(points, n, [fp, n](label k) { return fp[k == 0 ? 0 : n - k]; }, Cf[f], Sf[f]);
            Sf[f] = -Sf[f];
        } else {
            faceGeometry(points, n, [fp](label k) { return fp[k]; }, Cf[f], Sf[f]);
        }
        magSf[f] = mag(Sf[f]);
    }

    // hücre merkezleri ve hacimleri (piramit ayrıştırması), KANONİK hücre yüz sırasıyla
    buildCanonicalCellFaces();
    std::vector<Vec3> cEst(nCells);
    for (label c = 0; c < nCells; ++c) {
        const auto& cf = cellFaces[static_cast<size_t>(c)];
        for (label f : cf) cEst[c] += Cf[f];
        cEst[c] /= scalar(std::max<label>(1, label(cf.size())));
    }
    C.assign(nCells, Vec3());
    V.assign(nCells, 0.0);
    for (label c = 0; c < nCells; ++c) {
        // yerel sahip: +1 (yerel Sf dışarı); yerel komşu: -1. Ters yüzde yerel Sf = -Sf_global olduğundan
        // +1 * dot(-S, d) = -1 * dot(S, d) bit aynı (IEEE işaret simetrisi).
        for (label f : cellFaces[static_cast<size_t>(c)]) {
            const scalar sign = owner[f] == c ? 1.0 : -1.0;
            scalar pv = sign * dot(Sf[f], Cf[f] - cEst[c]);
            Vec3 pc = 0.75 * Cf[f] + 0.25 * cEst[c];
            C[c] += pv * pc;
            V[c] += pv;
        }
    }
    for (label c = 0; c < nCells; ++c) {
        if (std::fabs(V[c]) > VSMALL) C[c] /= V[c];
        else C[c] = cEst[c];
        V[c] /= 3.0;
    }

    // ağırlıklar, delta katsayıları, düzeltme vektörleri
    w.assign(nI, 0.5);
    deltaCoeff.assign(nF, 0.0);
    corrVec.assign(nI, Vec3());
    skewVec.assign(nI, Vec3());
    wallDist.assign(nF, 0.0);
    for (label f = 0; f < nI; ++f) {
        const Vec3 n = Sf[f] / std::max(magSf[f], VSMALL);
        scalar dO = dot(n, Cf[f] - C[owner[f]]);
        scalar dN = dot(n, C[neighbour[f]] - Cf[f]);
        scalar den = dO + dN;
        w[f] = std::fabs(den) > VSMALL ? dN / den : 0.5;
        w[f] = std::min(std::max(w[f], 0.05), 0.95);
        Vec3 d = C[neighbour[f]] - C[owner[f]];
        scalar nd = std::max(dot(n, d), 0.05 * mag(d));
        deltaCoeff[f] = 1.0 / std::max(nd, VSMALL);
        corrVec[f] = n - d * deltaCoeff[f];
        const Vec3 k = Cf[f] - (C[owner[f]] + (1.0 - w[f]) * d);
        if (mag(k) > 1e-8 * mag(d)) skewVec[f] = k;
    }
    for (label f = nI; f < nF; ++f) {
        const Vec3 n = Sf[f] / std::max(magSf[f], VSMALL);
        Vec3 d = Cf[f] - C[owner[f]];
        scalar nd = std::max(dot(n, d), 0.05 * mag(d));
        wallDist[f] = std::max(nd, VSMALL);
        deltaCoeff[f] = 1.0 / wallDist[f];
    }

}

MeshQuality Mesh::quality() const {
    MeshQuality q;
    const label nI = nInternalFaces();
    q.minVolume = GREAT;
    q.maxVolume = -GREAT;
    for (label c = 0; c < nCells; ++c) {
        q.minVolume = std::min(q.minVolume, V[c]);
        q.maxVolume = std::max(q.maxVolume, V[c]);
        q.totalVolume += V[c];
        if (V[c] <= 0) ++q.nNegativeVolume;
    }
    scalar sumAngle = 0;
    for (label f = 0; f < nI; ++f) {
        Vec3 d = C[neighbour[f]] - C[owner[f]];
        scalar cs = dot(d, Sf[f]) / std::max(mag(d) * magSf[f], VSMALL);
        cs = std::min(1.0, std::max(-1.0, cs));
        scalar ang = std::acos(cs) * 180.0 / 3.14159265358979323846;
        sumAngle += ang;
        q.maxNonOrthDeg = std::max(q.maxNonOrthDeg, ang);
        if (ang > 70) ++q.nHighNonOrth;
        // çarpıklık: yüz merkezinin P-N doğrusu üzerindeki kesişme noktasından uzaklığı / |d|
        scalar dn = dot(d, Sf[f]);
        if (std::fabs(dn) > VSMALL) {
            scalar t = dot(Cf[f] - C[owner[f]], Sf[f]) / dn;
            Vec3 xi = C[owner[f]] + t * d;
            q.maxSkewness = std::max(q.maxSkewness, mag(Cf[f] - xi) / std::max(mag(d), VSMALL));
        }
    }
    q.avgNonOrthDeg = nI ? sumAngle / scalar(nI) : 0;
    q.bbMin = Vec3(GREAT, GREAT, GREAT);
    q.bbMax = Vec3(-GREAT, -GREAT, -GREAT);
    for (auto& p : points)
        for (int i = 0; i < 3; ++i) {
            q.bbMin[i] = std::min(q.bbMin[i], p[i]);
            q.bbMax[i] = std::max(q.bbMax[i], p[i]);
        }
    return q;
}

std::string Mesh::info() const {
    std::ostringstream s;
    s << "Ağ: " << points.size() << " nokta, " << nFaces() << " yüz (" << nInternalFaces() << " iç), " << nCells
      << " hücre, " << patches.size() << " yama";
    return s.str();
}

// ------------------------------------------------------------------------------------------------- kutu ağı
namespace {

std::vector<scalar> gradedCoords(scalar a, scalar b, label n, scalar ratio) {
    // ratio = son hücre / ilk hücre boyu
    std::vector<scalar> x(static_cast<size_t>(n + 1));
    if (n == 1 || std::fabs(ratio - 1.0) < 1e-12) {
        for (label i = 0; i <= n; ++i) x[size_t(i)] = a + (b - a) * scalar(i) / scalar(n);
        return x;
    }
    scalar r = std::pow(ratio, 1.0 / scalar(n - 1));
    scalar sum = 0, dx = 1;
    for (label i = 0; i < n; ++i) { sum += dx; dx *= r; }
    scalar h = (b - a) / sum;
    x[0] = a;
    dx = h;
    for (label i = 1; i <= n; ++i) { x[size_t(i)] = x[size_t(i - 1)] + dx; dx *= r; }
    x[size_t(n)] = b;
    return x;
}

}  // namespace

Mesh makeBoxMesh(const Json& spec) {
    Mesh m;
    const Json& nj = spec["n"];
    if (!nj.isArray() || nj.size() != 3) throw Error("kutu ağı: \"n\": [nx, ny, nz] gerekli");
    const label nx = label(nj[0].num()), ny = label(nj[1].num()), nz = label(nj[2].num());
    if (nx < 1 || ny < 1 || nz < 1) throw Error("kutu ağı: hücre sayıları >= 1 olmalı");
    Vec3 lo = spec.vec("min", Vec3(0, 0, 0)), hi = spec.vec("max", Vec3(1, 1, 1));
    Vec3 gr = spec.vec("grading", Vec3(1, 1, 1));
    auto xs = gradedCoords(lo.x, hi.x, nx, gr.x);
    auto ys = gradedCoords(lo.y, hi.y, ny, gr.y);
    auto zs = gradedCoords(lo.z, hi.z, nz, gr.z);
    auto pid = [&](label i, label j, label k) { return i + (nx + 1) * (j + (ny + 1) * k); };
    auto cid = [&](label i, label j, label k) { return i + nx * (j + ny * k); };
    m.points.resize(static_cast<size_t>((nx + 1) * (ny + 1) * (nz + 1)));
    for (label k = 0; k <= nz; ++k)
        for (label j = 0; j <= ny; ++j)
            for (label i = 0; i <= nx; ++i) m.points[size_t(pid(i, j, k))] = Vec3(xs[i], ys[j], zs[k]);
    // İsteğe bağlı belirlenimci çarpıtma ("skew": a, 0 <= a <= 0.9): iç düğümler x ekseni boyunca, yerel hücre boyunun
    // a katı genlikli, y'de tek dalgalı sinüsle kaydırılır:
    //   x += a Δx_i sin(2π η_j) r(ξ_i),  η = (y - y_min)/L_y,  ξ = (x - x_min)/L_x,  (0 < i < nx)
    // r(ξ) = sin²(π/2 · min(1, ξ/0.1, (1-ξ)/0.1)): x-sınırlarına bitişik %10'luk bölgede düzgün (C¹) geçiş; böylece
    // giriş/çıkış sütunlarında kırık oluşmaz. Kayma yalnız i ve j'ye bağlı (k'den bağımsız): yüzler düzlemsel, sınır
    // düzlemleri düz (y/z sınırlarındaki düğümler yalnız kendi düzlemlerinde kayar), 2B ekstrüzyon bozulmaz. Düşey ağ
    // çizgilerinin eğimi en çok 2π a Δx/L_y, yani x-yüzü non-ortogonalliği atan(2π a Δx/L_y) (100x20, 1x0.1 kanalda
    // a = 0.75 -> 25.2°). a < 1 hücre ters dönmesini önler. Δx_i: düğüme komşu iki hücre boyunun küçüğü.
    const scalar skew = spec.num("skew", 0.0);
    if (!std::isfinite(skew) || skew < 0.0 || skew > 0.9) throw Error("mesh.skew: 0 ile 0.9 arasında olmalı");
    // İsteğe bağlı zikzak çarpıtma ("zigzag": a derece, 0 <= a <= 45): y = sabit ağ çizgileri x (akış) yönünde 2 hücre
    // periyotlu zikzak olur. İç düğüm satırları (0 < j < ny) tek i'de +s_i, çift i'de -s_i kayar (y yönünde),
    //   s_i = 0.5 tan(a) Δx_i,   Δx_i: düğüme komşu hücre boylarının küçüğü (uçlarda tek komşu).
    // Düzgün x aralığında her y-yüzü x eksenine ±a eğimli (non-ortogonallik a), x-yüzleri dik kalır ama yüz merkezi P-N
    // doğrusundan s kadar kayar (çarpıklık s/Δx = 0.5 tan a). Duvar satırları (j = 0, ny) kaymaz: duvara bitişik hücreler
    // yamuk olur. Bir sütundaki tüm iç düğümler aynı kaydığı için iç hücreler paralelkenardır; ters dönme yalnız duvar
    // satırında olabilir, bu yüzden s_i < 0.9 min(Δy_ilk, Δy_son) şartı aranır. Kayma k'den bağımsız (2B ekstrüzyon korunur).
    const scalar zigzag = spec.num("zigzag", 0.0);
    if (!std::isfinite(zigzag) || zigzag < 0.0 || zigzag > 45.0) throw Error("mesh.zigzag: 0 ile 45 derece arasında olmalı");
    if (zigzag > 0 && skew > 0) throw Error("mesh.zigzag ve mesh.skew birlikte verilemez");
    if (zigzag > 0 && ny > 1) {
        const scalar tg = std::tan(zigzag * 3.14159265358979323846 / 180.0);
        const scalar dyMin = std::min(ys[1] - ys[0], ys[size_t(ny)] - ys[size_t(ny - 1)]);
        for (label i = 0; i <= nx; ++i) {
            scalar dx = i == 0 ? xs[1] - xs[0] : (i == nx ? xs[size_t(nx)] - xs[size_t(nx - 1)]
                                                          : std::min(xs[size_t(i)] - xs[size_t(i - 1)], xs[size_t(i + 1)] - xs[size_t(i)]));
            const scalar s = 0.5 * tg * dx;
            if (s >= 0.9 * dyMin)
                throw Error("mesh.zigzag: açı bu ağ en-boy oranı için çok büyük (duvar hücresi ters döner); açıyı küçültün");
            for (label k = 0; k <= nz; ++k)
                for (label j = 1; j < ny; ++j) m.points[size_t(pid(i, j, k))].y += (i % 2 ? s : -s);
        }
    }
    if (skew > 0) {
        const scalar twoPi = 6.283185307179586;
        const scalar Lx = std::max(hi.x - lo.x, VSMALL), Ly = std::max(hi.y - lo.y, VSMALL);
        auto loc = [](const std::vector<scalar>& v, label i) {
            return std::min(v[size_t(i)] - v[size_t(i - 1)], v[size_t(i + 1)] - v[size_t(i)]);
        };
        for (label k = 0; k <= nz; ++k)
            for (label j = 0; j <= ny; ++j)
                for (label i = 0; i <= nx; ++i) {
                    Vec3& P = m.points[size_t(pid(i, j, k))];
                    if (i == 0 || i == nx) continue;
                    const scalar xi = (xs[size_t(i)] - lo.x) / Lx;
                    const scalar ramp = std::sin(0.25 * twoPi * std::min(1.0, std::min(xi, 1.0 - xi) / 0.1));
                    P.x += skew * loc(xs, i) * std::sin(twoPi * (ys[size_t(j)] - lo.y) / Ly) * ramp * ramp;
                }
    }
    m.nCells = nx * ny * nz;

    // yüz noktaları: yön 0:x 1:y 2:z, düzlem indisi (i/j/k), hücre (a,b) ; dış normal +eksen yönünde sıralı
    auto quad = [&](int dir, label i, label j, label k) {
        std::vector<label> q;
        if (dir == 0) q = {pid(i, j, k), pid(i, j + 1, k), pid(i, j + 1, k + 1), pid(i, j, k + 1)};
        else if (dir == 1) q = {pid(i, j, k), pid(i, j, k + 1), pid(i + 1, j, k + 1), pid(i + 1, j, k)};
        else q = {pid(i, j, k), pid(i + 1, j, k), pid(i + 1, j + 1, k), pid(i, j + 1, k)};
        return q;  // normal +dir
    };
    auto addFace = [&](std::vector<label> q, bool flip, label own, label nei) {
        if (flip) std::reverse(q.begin(), q.end());
        m.faceConn.insert(m.faceConn.end(), q.begin(), q.end());
        m.faceOffsets.push_back(label(m.faceConn.size()));
        m.owner.push_back(own);
        if (nei >= 0) m.neighbour.push_back(nei);
    };
    m.faceOffsets.push_back(0);
    for (label k = 0; k < nz; ++k)
        for (label j = 0; j < ny; ++j)
            for (label i = 0; i < nx; ++i) {
                label c = cid(i, j, k);
                if (i + 1 < nx) addFace(quad(0, i + 1, j, k), false, c, cid(i + 1, j, k));
                if (j + 1 < ny) addFace(quad(1, i, j + 1, k), false, c, cid(i, j + 1, k));
                if (k + 1 < nz) addFace(quad(2, i, j, k + 1), false, c, cid(i, j, k + 1));
            }
    const Json& faces = spec["faces"];
    const Json& types = spec["types"];
    const char* sides[6] = {"xmin", "xmax", "ymin", "ymax", "zmin", "zmax"};
    std::vector<std::string> order;
    std::map<std::string, std::vector<int>> sidesOf;
    for (int s = 0; s < 6; ++s) {
        std::string nm = faces.str(sides[s], sides[s]);
        if (!sidesOf.count(nm)) order.push_back(nm);
        sidesOf[nm].push_back(s);
    }
    for (auto& nm : order) {
        Patch p;
        p.name = nm;
        p.type = types.str(nm, "patch");
        p.start = label(m.owner.size());
        for (int s : sidesOf[nm]) {
            int dir = s / 2;
            bool maxSide = s % 2 == 1;
            if (dir == 0) {
                label i = maxSide ? nx : 0;
                for (label k = 0; k < nz; ++k)
                    for (label j = 0; j < ny; ++j) addFace(quad(0, i, j, k), !maxSide, cid(maxSide ? nx - 1 : 0, j, k), -1);
            } else if (dir == 1) {
                label j = maxSide ? ny : 0;
                for (label k = 0; k < nz; ++k)
                    for (label i = 0; i < nx; ++i) addFace(quad(1, i, j, k), !maxSide, cid(i, maxSide ? ny - 1 : 0, k), -1);
            } else {
                label k = maxSide ? nz : 0;
                for (label j = 0; j < ny; ++j)
                    for (label i = 0; i < nx; ++i) addFace(quad(2, i, j, k), !maxSide, cid(i, j, maxSide ? nz - 1 : 0), -1);
            }
        }
        p.size = label(m.owner.size()) - p.start;
        m.patches.push_back(p);
    }
    return m;
}

}  // namespace oscar

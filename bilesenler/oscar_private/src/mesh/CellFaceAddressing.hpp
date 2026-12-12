// OSCAR Private — hücre -> yüz adreslemesi (CSR), "yüz-hesapla, hücre-topla" montajı için.
//
// Atomiksiz montaj: yüz döngüsü yüz başına katkıyı bir diziye yazar; hücre döngüsü hücrenin yüzlerini bu listedeki
// SABİT sırayla toplar. Hiçbir iki iş parçacığı aynı hücreye yazmaz (atomik gerekmez) ve toplama sırası sabit
// olduğundan sonuç iş parçacığı / GPU blok sayısından bağımsız BİT AYNIDIR.
//
// Hücre c'nin yüzleri: face[start[c] .. start[c+1]); sign = +1 hücre yüzün sahibi, -1 komşusu.
// Seri sıra (build): her hücrede yüz numarası f artan; iç yüzler [0,nI) sınır yüzlerinden önce gelir. Bu, eski
// "yüz döngüsünde saçma" (for f: a[owner[f]] += ..., a[neighbour[f]] += ...) yolunun hücreye ekleme sırasıyla aynıdır;
// bu yüzden saçmadan toplamaya geçiş sonucu bit düzeyinde değiştirmez.
// Paralelde aynı görünüm ParContext'in kanonik CSR'ından (global yüz artan) alınır (bkz. Solver::gatherCsr).
#pragma once

#include <vector>

#include "core/core.hpp"
#include "mesh/MeshTopology.hpp"

namespace oscar {

class CellFaceAddressing {
public:
    std::vector<label> start;          // nCells+1
    std::vector<label> face;           // hücre başına yüzler
    std::vector<signed char> sign;     // +1 sahip, -1 komşu

    void build(const MeshTopology& m) {
        const label nC = m.nCells, nI = m.nInternalFaces(), nF = m.nFaces();
        auto z = [](label i) { return static_cast<size_t>(i); };
        start.assign(z(nC) + 1, 0);
        for (label f = 0; f < nF; ++f) ++start[z(m.owner[z(f)]) + 1];
        for (label f = 0; f < nI; ++f) ++start[z(m.neighbour[z(f)]) + 1];
        for (label c = 0; c < nC; ++c) start[z(c) + 1] += start[z(c)];
        face.assign(z(start.back()), 0);
        sign.assign(z(start.back()), 1);
        std::vector<label> pos(start.begin(), start.end() - 1);
        for (label f = 0; f < nF; ++f) {   // f artan -> her hücrenin listesi f artan
            const label o = m.owner[z(f)];
            face[z(pos[z(o)])] = f;
            sign[z(pos[z(o)]++)] = 1;
            if (f < nI) {
                const label n = m.neighbour[z(f)];
                face[z(pos[z(n)])] = f;
                sign[z(pos[z(n)]++)] = -1;
            }
        }
    }
};

}  // namespace oscar

// OSCAR Private — ağ topolojisi (MeshTopology): noktalar, yüzler, sahip/komşu adresleme, yamalar.
//
// Yalnız "kim kime bağlı" bilgisini taşır; hiçbir geometrik büyüklük (alan, hacim, merkez) burada yoktur
// (bkz. MeshGeometry). Tüm diziler düz (SoA) dizilerdir: GPU'ya ya da başka bir rank'a doğrudan kopyalanabilir.
//
// Yüz düzeni (polyMesher çıktısıyla aynı sözleşme; kod özgündür):
//   [0, nInternalFaces)          iç yüzler, sahip < komşu, üst üçgen sırada
//   [nInternalFaces, nFaces)     sınır yüzleri, yamalara göre gruplu (Patch::start, Patch::size)
#pragma once

#include <string>
#include <vector>

#include "core/core.hpp"

namespace oscar {

struct Patch {
    std::string name;
    std::string type;   // patch | wall | empty | symmetry | symmetryPlane | ...
    label start = 0;
    label size = 0;
    bool isEmpty() const { return type == "empty"; }
    label end() const { return start + size; }   // [start, end) yamanın yüzleri
};

class MeshTopology {
public:
    std::vector<Vec3> points;
    std::vector<label> faceOffsets;   // nFaces+1: yüz f'nin noktaları faceConn[faceOffsets[f] .. faceOffsets[f+1])
    std::vector<label> faceConn;
    std::vector<label> owner;         // nFaces
    std::vector<label> neighbour;     // nInternalFaces
    std::vector<Patch> patches;
    label nCells = 0;

    // İP-8g1: alt ağ (işlemci parçası) bilgisi. İkisi de BOŞ ise seri/global ağdır (yerel yüz f = global yüz f, yön aynı).
    // Doluysa (nFaces boyutlu): faceGlobalId[f] = global yüz numarası; faceGlobalFlip[f] = +1 yerel yüz global yüzle aynı
    // yönde, -1 ters (yerel nokta sırası [p0, p(n-1) ... p1], yani global sıranın ilk noktası korunmuş tersi).
    // computeGeometry bu bilgiyle yüz geometrisini global nokta sırasıyla hesaplar ve hücre birikimlerini kanonik sırada
    // yapar -> alt ağda C/V/Cf global ağla bit aynı, ters yüzde Sf tam olarak -Sf_global.
    std::vector<label> faceGlobalId;
    std::vector<signed char> faceGlobalFlip;
    bool hasGlobalFaceInfo() const { return !faceGlobalId.empty(); }
    label globalFace(label f) const { return faceGlobalId.empty() ? f : faceGlobalId[static_cast<size_t>(f)]; }
    signed char globalFlip(label f) const { return faceGlobalFlip.empty() ? 1 : faceGlobalFlip[static_cast<size_t>(f)]; }

    label nFaces() const { return label(owner.size()); }
    label nInternalFaces() const { return label(neighbour.size()); }
    label faceSize(label f) const { return faceOffsets[f + 1] - faceOffsets[f]; }
    const label* facePoints(label f) const { return faceConn.data() + faceOffsets[f]; }
    // sınır yüzü -> yama indisi (yoksa -1)
    label patchOfFace(label f) const {
        for (size_t p = 0; p < patches.size(); ++p)
            if (f >= patches[p].start && f < patches[p].start + patches[p].size) return label(p);
        return -1;
    }
    int patchIndex(const std::string& name) const {
        for (size_t p = 0; p < patches.size(); ++p)
            if (patches[p].name == name) return int(p);
        return -1;
    }
    bool hasEmpty() const {
        for (auto& p : patches)
            if (p.isEmpty() && p.size > 0) return true;
        return false;
    }
};

}  // namespace oscar

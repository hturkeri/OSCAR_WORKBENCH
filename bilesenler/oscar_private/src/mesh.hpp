// OSCAR Private — yüz tabanlı (polihedral) sonlu hacim ağı.
// Adresleme OpenFOAM polyMesh ile aynı sözleşmeyi izler (yüz sahibi/komşusu, iç yüzler üst üçgen sırada,
// sınır yüzleri yamalara göre gruplu); böylece polyMesher çıktısı doğrudan okunur. Kod tamamen özgündür.
#pragma once

#include <map>
#include <string>
#include <vector>

#include "core.hpp"
#include "json.hpp"

namespace oscar {

struct Patch {
    std::string name;
    std::string type;   // patch | wall | empty | symmetry | symmetryPlane | ...
    label start = 0;
    label size = 0;
    bool isEmpty() const { return type == "empty"; }
};

struct MeshQuality {
    scalar maxNonOrthDeg = 0, avgNonOrthDeg = 0, maxSkewness = 0;
    scalar minVolume = 0, maxVolume = 0, totalVolume = 0;
    label nNegativeVolume = 0, nHighNonOrth = 0;
    Vec3 bbMin, bbMax;
};

class Mesh {
public:
    // topoloji
    std::vector<Vec3> points;
    std::vector<label> faceOffsets;   // nFaces+1
    std::vector<label> faceConn;
    std::vector<label> owner;         // nFaces
    std::vector<label> neighbour;     // nInternalFaces
    std::vector<Patch> patches;
    label nCells = 0;

    // geometri
    std::vector<Vec3> Sf;        // yüz alan vektörü (sahipten dışarı)
    std::vector<scalar> magSf;
    std::vector<Vec3> Cf;        // yüz merkezi
    std::vector<Vec3> C;         // hücre merkezi
    std::vector<scalar> V;       // hücre hacmi
    std::vector<scalar> w;       // iç yüz enterpolasyon ağırlığı (sahip için)
    std::vector<scalar> deltaCoeff;  // 1/(n·d) (iç ve sınır)
    std::vector<Vec3> corrVec;       // aşırı gevşetilmiş non-ortogonal düzeltme vektörü n - d/(n·d) (iç yüzler)
    // iç yüz çarpıklık vektörü k = Cf - x_i,  x_i = C_O + (1-w) d: doğrusal enterpolasyonun değerlendirildiği P-N
    // doğrusu üzerindeki nokta (yüz düzlemi üzerinde). Yüz merkezindeki değer = enterpole değer + k·(∇φ)_f.
    // Sayısal gürültü düzeyindeki (|k| <= 1e-8 |d|) vektörler tam sıfırlanır (dik/düzgün ağlarda sonuç bitbit aynı).
    std::vector<Vec3> skewVec;
    std::vector<scalar> wallDist;    // sınır yüzü: n·d (hücre merkezinden normal uzaklık)
    // hücre -> yüzler, KANONİK HÜCRE YÜZ SIRASIYLA (bkz. computeGeometry): önce hücrenin global-sahip rolündeki yüzleri
    // global yüz numarası artan, sonra global-komşu rolündeki yüzleri global yüz numarası artan.
    std::vector<std::vector<label>> cellFaces;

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
    label patchOfFace(label f) const;   // sınır yüzü -> yama indisi
    int patchIndex(const std::string& name) const;
    bool hasEmpty() const;

    void scale(scalar s);
    // Geometri. Tanım (seri ve alt ağ için ortak, bit düzeyinde belirlenimli):
    //  * Yüz: global nokta sırası q0..q(n-1) ile (ters yüzde yerel [p0, p(n-1) ... p1] dizisi geri çevrilerek) üçgen ya da
    //    ortalama-noktalı üçgen yelpazesi formülü; Cf aynen, Sf ters yüzde işaret çevrilerek alınır (IEEE'de tam).
    //  * Hücre: cEst (yüz merkezleri ortalaması), piramit toplamları (V, C) KANONİK HÜCRE YÜZ SIRASIYLA birikir
    //    (cellFaces; önce global-sahip rolü global yüz artan, sonra global-komşu rolü global yüz artan). Seride bu sıra
    //    "önce sahip olduğu yüzler f artan, sonra komşu olduğu yüzler f artan" sırasıdır (İP-8g1 öncesi döngü sırası).
    void computeGeometry();
    // Kanonik hücre yüz sırasını (cellFaces) kurar; computeGeometry bunu çağırır.
    void buildCanonicalCellFaces();
    MeshQuality quality() const;
    void check() const;   // tutarlılık denetimi (Error fırlatır)

    std::string info() const;
};

// polyMesh dizinini oku (ascii / binary; faceList / faceCompactList). path: vaka dizini, constant/ ya da polyMesh/
Mesh readPolyMesh(const std::string& path);
// polyMesh yaz (ascii) — kutu ağını polyMesher/OpenFOAM araçlarıyla incelemek için
void writePolyMesh(const Mesh& m, const std::string& dir);
// Kartezyen kutu ağı (doğrulama vakaları için): {"n":[nx,ny,nz],"min":[..],"max":[..],"grading":[..],
//   "faces":{"xmin":"inlet",...},"types":{"wall":"wall","frontBack":"empty"}}
// İsteğe bağlı doğrulama çarpıtmaları: "skew" (sinüs, bkz. mesh.cpp) ya da "zigzag" (derece; y-çizgileri x boyunca
// 2 hücre periyotlu zikzak). İkisi birlikte verilemez.
Mesh makeBoxMesh(const Json& spec);

}  // namespace oscar

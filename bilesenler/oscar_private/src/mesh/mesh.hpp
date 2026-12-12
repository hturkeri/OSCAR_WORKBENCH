// OSCAR Private — yüz tabanlı (polihedral) sonlu hacim ağı.
// Adresleme OpenFOAM polyMesh ile aynı sözleşmeyi izler (yüz sahibi/komşusu, iç yüzler üst üçgen sırada,
// sınır yüzleri yamalara göre gruplu); böylece polyMesher çıktısı doğrudan okunur. Kod tamamen özgündür.
#pragma once

#include <map>
#include <string>
#include <vector>

#include "core/core.hpp"
#include "core/json.hpp"
#include "mesh/MeshGeometry.hpp"
#include "mesh/MeshTopology.hpp"

namespace oscar {

struct MeshQuality {
    scalar maxNonOrthDeg = 0, avgNonOrthDeg = 0, maxSkewness = 0;
    scalar minVolume = 0, maxVolume = 0, totalVolume = 0;
    label nNegativeVolume = 0, nHighNonOrth = 0;
    Vec3 bbMin, bbMax;
};

// Mesh = topoloji + geometri. Ayrım (Faz 0 madde 8, 1. adım): yalnız adresleme gereken kod MeshTopology'yi, yalnız
// geometri gereken kod MeshGeometry'yi kullanabilir; eski kod Mesh üzerinden ikisine de aynı adlarla erişir.
class Mesh : public MeshTopology, public MeshGeometry {
public:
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
// .ocas.h5 (HDF5 vaka dosyası) -> global ağ (seri okuma; mesh.type = "ocas"). Geometri hesaplanmaz.
// Tanımı io/output/OscarH5.cpp; HDF5'siz derlemede açık hata verir.
Mesh readOcasMesh(const std::string& path);
// polyMesh yaz (ascii) — kutu ağını polyMesher/OpenFOAM araçlarıyla incelemek için
void writePolyMesh(const Mesh& m, const std::string& dir);
// Kartezyen kutu ağı (doğrulama vakaları için): {"n":[nx,ny,nz],"min":[..],"max":[..],"grading":[..],
//   "faces":{"xmin":"inlet",...},"types":{"wall":"wall","frontBack":"empty"}}
// İsteğe bağlı doğrulama çarpıtmaları: "skew" (sinüs, bkz. mesh.cpp) ya da "zigzag" (derece; y-çizgileri x boyunca
// 2 hücre periyotlu zikzak). İkisi birlikte verilemez.
Mesh makeBoxMesh(const Json& spec);

}  // namespace oscar

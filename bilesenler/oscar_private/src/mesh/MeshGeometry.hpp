// OSCAR Private — ağ geometrisi (MeshGeometry): yüz alan vektörleri, merkezler, hacimler, enterpolasyon ağırlıkları.
//
// Topolojiden (MeshTopology) türetilir: Mesh::computeGeometry() doldurur. Tüm büyüklükler hücre ya da yüz indisli
// düz dizilerdir. Vec3 büyüklükleri şimdilik yapı dizisi (AoS: x,y,z yan yana) olarak tutulur; bileşen dizilerine
// (SoA) geçiş hız ölçümüyle ayrı bir adımda yapılacaktır (bkz. docs/MIMARI.md).
#pragma once

#include <vector>

#include "core/core.hpp"

namespace oscar {

class MeshGeometry {
public:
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
    // hücre -> yüzler, KANONİK HÜCRE YÜZ SIRASIYLA (bkz. Mesh::computeGeometry): önce hücrenin global-sahip rolündeki
    // yüzleri global yüz numarası artan, sonra global-komşu rolündeki yüzleri global yüz numarası artan.
    std::vector<std::vector<label>> cellFaces;
};

}  // namespace oscar

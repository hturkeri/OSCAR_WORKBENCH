// OpenFOAM polyMesh dosya biçimi — akışlı okuyucu/yazıcı seçenekleri ve labelIOList (özgün uygulama; yalnız dosya biçimi).
// mesh.hpp'deki readPolyMesh(yol) / writePolyMesh(ağ, dizin) aynen kalır; bu başlık yeni işlevleri ekler.
#pragma once

#include <cstddef>
#include <string>
#include <vector>

#include "mesh/mesh.hpp"

namespace oscar {

struct PolyMeshReadOptions {
    // ascii listelerde ayrıştırma iş parçacığı sayısı (points, owner, neighbour, faceCompactList). 1 = tek iş parçacığı,
    // 0 = donanım iş parçacığı sayısı. Sonuç iş parçacığı sayısından bağımsızdır (bit aynı). İkili okumada etkisizdir.
    int threads = 1;
    // ascii okumada pencere (tampon) boyutu; dosyanın tamamı değil yalnız bu kadarı bellekte tutulur.
    std::size_t blockBytes = std::size_t(16) << 20;
};

// polyMesh dizinini oku. Biçim: format ascii|binary, arch "LSB;label=32|64;scalar=32|64", faces: faceCompactList | faceList
// (ikili faceList yok: OpenFOAM ve polyMesher ikilide yalnız faceCompactList yazar). gzip'li dosyada açık HATA.
// İkili listeler doğrudan hedef diziye okunur (dosya ayrıca belleğe alınmaz).
Mesh readPolyMesh(const std::string& path, const PolyMeshReadOptions& opt);

struct PolyMeshWriteOptions {
    bool binary = true;        // false: ascii (faces faceList; asciiCompactFaces ile faceCompactList)
    int labelBits = 64;        // ikili: 64 | 32 | 0 (0 = tüm sayılar 2^31'den küçükse 32, değilse 64)
    int asciiPrecision = 17;   // ascii koordinat basamağı (17 = gidiş-dönüşte bit aynı)
    bool asciiCompactFaces = false;
    std::string location = "constant/polyMesh";   // FoamFile 'location' girdisi
};

// polyMesh yaz: points, faces, owner, neighbour (ikili ya da ascii) + boundary (ascii; ikili başlıkla). Her dosya akışlı yazılır
// (tamponlu, bütün dizi kopyalanmaz); önce <ad>.tmp'ye yazılıp hepsi tamamlanınca yeniden adlandırılır (yarım dosya kalmaz).
void writePolyMesh(const Mesh& m, const std::string& dir, const PolyMeshWriteOptions& opt);

// labelIOList (faceProcAddressing, cellProcAddressing, pointProcAddressing, boundaryProcAddressing, ...).
// Değerler İŞARETLİDİR (faceProcAddressing: 1 tabanlı, ters yönlü yüz negatif); label=32 yazımda aralık denetlenir.
struct LabelListOptions {
    bool binary = true;
    int labelBits = 64;                      // 64 | 32 | 0 (otomatik)
    std::string cls = "labelList";            // FoamFile class (OpenFOAM v1912 labelIOList dosyalarını "labelList" başlığıyla yazar)
    std::string object;                      // boş: dosya adı
    std::string location = "constant/polyMesh";
    std::string note;                        // boş: yazılmaz
};
void writeLabelList(const std::string& file, const std::vector<label>& v, const LabelListOptions& opt = LabelListOptions());
std::vector<label> readLabelList(const std::string& file, const PolyMeshReadOptions& opt = PolyMeshReadOptions());

// faceProcAddressing kodlaması: değer = (genel yüz indisi + 1), yön ters ise işareti negatif.
inline label encodeFaceProc(label globalFace, bool flipped) { return flipped ? -(globalFace + 1) : globalFace + 1; }
inline void decodeFaceProc(label v, label& globalFace, bool& flipped) {
    flipped = v < 0;
    globalFace = (flipped ? -v : v) - 1;
}

}  // namespace oscar

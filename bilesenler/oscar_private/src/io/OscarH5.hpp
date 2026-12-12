// OSCAR Private — HDF5 tabanlı vaka (.ocas.h5) ve veri (.odat.h5) dosyaları, restart, XDMF eki.
//
// Şema (sürüm 1) ve kullanım: docs/KAYIT_HDF5.md. Kısaca:
//   .ocas.h5  /mesh/{points, faces, faces_offsets, owner, neighbour, patch_*, xdmf_topology[_offsets]}, /case/settings_json
//   .odat.h5  /cells/{U, p, T, gradP, k, omega, mut, <model alanları>}, /boundary/{...}, /faces/phi, /solver/history
// Tüm diziler GLOBAL sıradadır; dosya yazıldığı rank sayısından bağımsız olarak her rank sayısıyla (seri, --np N,
// --comm tcp|mpi) açılır. Kök öznitelikleri: biçim, şema sürümü, OSCAR sürümü + git commit, HDF5 sürümü, yazan rank
// sayısı, ağ boyutları ve ağ topolojisi sağlamaları (restart'ın aynı ağa yapıldığı bunlarla denetlenir).
//
// H5Session bir koşunun kayıt / restart oturumudur. Paralelde tüm çağrıları TOPLUDUR (tüm rank'lar aynı sırada).
#pragma once

#include <memory>
#include <string>

namespace oscar {

class Solver;
class ParContext;
class Mesh;
struct CaseSpec;

// main.cpp: sürüm ve derleme commit'i (kök özniteliklerine yazılır)
void setBuildInfo(const std::string& version, const std::string& commit);

class H5Session {
public:
    // TOPLU. par == nullptr: seri.
    H5Session(Solver& s, CaseSpec& cs, ParContext* par);
    ~H5Session();
    H5Session(const H5Session&) = delete;
    H5Session& operator=(const H5Session&) = delete;

    // vaka restart istiyor mu (restart.file / --restart)
    bool restartRequested() const;
    // TOPLU: restart dosyasından alanları yükler (Solver kurulduktan sonra, run()'dan önce). Ağ / model uyuşmazlığında
    // ya da bozuk dosyada tüm rank'larda aynı Error.
    void restart();
    // TOPLU: output.hdf5 açıksa .ocas.h5'i yazar ve ara kayıt kancasını Solver::onIteration'a zincirler.
    void begin();
    // TOPLU: son .odat.h5 (+ .xmf). output.hdf5 kapalıysa hiçbir şey yapmaz.
    void finish();
    bool enabled() const;
    std::string summaryLine() const;   // "HDF5 kayıt: <yol> ..." (rank 0'da basılır)

private:
    struct Impl;
    std::unique_ptr<Impl> d_;
};

// .ocas.h5'ten global ağ (seri okuma; mesh.type = "ocas"). Geometri hesaplanmaz.
Mesh readOcasMesh(const std::string& path);

}  // namespace oscar

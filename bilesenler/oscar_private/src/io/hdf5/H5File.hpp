// OSCAR Private — HDF5 dosya katmanı (ince RAII sarmalayıcı).
//
// Bu dosya, sıfır bağımlılık kuralının TEK istisnası olan HDF5 C kütüphanesinin (ve onun kullandığı zlib'in) çözücüye
// açılan TEK kapısıdır: <hdf5.h> yalnız H5File.cpp'de, yalnız OSCAR_WITH_HDF5 tanımlıyken içerilir. Kütüphane statik
// bağlanır (ucuncu_taraf/hdf5_derle.sh). OSCAR_WITH_HDF5 tanımlı değilse tüm işlemler açık bir Error fırlatır ve
// available() false döner; çözücünün geri kalanı HDF5'ten habersizdir.
//
// İş parçacığı güvenliği: HDF5 iş parçacığı güvenli derlenmez. Bu sınıfın her çağrısı süreç genelindeki tek bir
// kilitle sıraya sokulur; masaüstü --np kipinde (rank'lar iş parçacığıdır) aynı anda tek rank kütüphaneye girer.
//
// Veri kümeleri: satır düzenlidir. ncomp == 1 ise tek boyutlu [rows], ncomp > 1 ise [rows][ncomp]. Sıkıştırma
// (shuffle + deflate) ve Fletcher-32 sağlama filtresi parça (chunk) başınadır; okumada HDF5 sağlamayı kendisi doğrular.
#pragma once

#include <cstdint>
#include <memory>
#include <string>
#include <utility>
#include <vector>

namespace oscar {
namespace h5 {

enum class DType { F64, I64, I32, U8 };
std::size_t dtypeBytes(DType t);

// Bu ikili HDF5 desteğiyle mi derlendi
bool available();
// "HDF5 1.14.6" ya da "yok"
std::string libraryVersion();

class File {
public:
    File();
    ~File();
    File(File&& o) noexcept;
    File& operator=(File&& o) noexcept;
    File(const File&) = delete;
    File& operator=(const File&) = delete;

    static File create(const std::string& path);   // varsa üzerine yazar
    // Paralel HDF5 (MPI-IO): yalnız OSCAR_HDF5_PARALLEL derlemesinde (derle_mpi.sh + hdf5_derle.sh --hedef mpi).
    // Tüm rank'lar TOPLU çağırır; mpiComm: MPI_Comm* (void* olarak; bu başlık mpi.h'ye bağımlı olmasın). Bu dosyada
    // veri kümesi oluşturma ve writeRowsCollective TOPLUDUR.
    static bool parallelAvailable();
    static File createParallel(const std::string& path, void* mpiComm);
    void writeRowsCollective(const std::string& path, DType t, std::int64_t row0, std::int64_t nRows, int ncomp, const void* buf);
    static File openReadWrite(const std::string& path);
    static File openReadOnly(const std::string& path);
    bool isOpen() const;
    void close();
    const std::string& path() const { return path_; }

    // gruplar ("/a/b": ara gruplar da kurulur)
    void ensureGroup(const std::string& path);
    bool exists(const std::string& path) const;

    // veri kümeleri
    void createDataset(const std::string& path, DType t, std::int64_t rows, int ncomp, int compression);
    void writeRows(const std::string& path, DType t, std::int64_t row0, std::int64_t nRows, int ncomp, const void* buf);
    void readRows(const std::string& path, DType t, std::int64_t row0, std::int64_t nRows, int ncomp, void* buf) const;
    std::int64_t rows(const std::string& path) const;
    int ncomp(const std::string& path) const;

    // UTF-8 değişken uzunluklu dizge veri kümeleri (vaka JSON metni, kalıntı geçmişi)
    void writeStrings(const std::string& path, const std::vector<std::string>& v, int compression);
    std::vector<std::string> readStrings(const std::string& path) const;

    // öznitelikler (objPath: "/" kök, ya da grup / veri kümesi yolu)
    void setAttr(const std::string& objPath, const std::string& name, const std::string& v);
    void setAttr(const std::string& objPath, const std::string& name, std::int64_t v);
    void setAttr(const std::string& objPath, const std::string& name, double v);
    bool hasAttr(const std::string& objPath, const std::string& name) const;
    std::string attrString(const std::string& objPath, const std::string& name) const;
    std::int64_t attrInt(const std::string& objPath, const std::string& name) const;
    double attrDouble(const std::string& objPath, const std::string& name) const;

private:
    std::int64_t id_ = -1;   // hid_t
    std::string path_;
};

}  // namespace h5
}  // namespace oscar

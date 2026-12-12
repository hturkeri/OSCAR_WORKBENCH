// OSCAR Private — HDF5 dosya katmanı (bkz. H5File.hpp). <hdf5.h> yalnız burada içerilir.
#include "io/output/hdf5/H5File.hpp"

#include <algorithm>
#include <mutex>

#include "core/core.hpp"

#ifdef OSCAR_WITH_HDF5
#include <hdf5.h>
#endif

namespace oscar {
namespace h5 {

std::size_t dtypeBytes(DType t) {
    switch (t) {
        case DType::F64: return 8;
        case DType::I64: return 8;
        case DType::I32: return 4;
        case DType::U8: return 1;
    }
    return 1;
}

#ifndef OSCAR_WITH_HDF5

namespace {
[[noreturn]] void noHdf5() {
    throw Error("bu OSCAR Private ikilisi HDF5 desteği olmadan derlendi (kayıt/restart dosyaları .ocas.h5/.odat.h5 "
                "kullanılamaz). Önce 'bash ucuncu_taraf/hdf5_derle.sh', sonra 'bash derle.sh' çalıştırın.");
}
}  // namespace

bool available() { return false; }
std::string libraryVersion() { return "yok"; }
File::File() = default;
File::~File() = default;
File::File(File&& o) noexcept : id_(o.id_), path_(std::move(o.path_)) { o.id_ = -1; }
File& File::operator=(File&& o) noexcept {
    id_ = o.id_;
    path_ = std::move(o.path_);
    o.id_ = -1;
    return *this;
}
File File::create(const std::string&) { noHdf5(); }
bool File::parallelAvailable() { return false; }
File File::createParallel(const std::string&, void*) { noHdf5(); }
void File::writeRowsCollective(const std::string&, DType, std::int64_t, std::int64_t, int, const void*) { noHdf5(); }
File File::openReadWrite(const std::string&) { noHdf5(); }
File File::openReadOnly(const std::string&) { noHdf5(); }
bool File::isOpen() const { return false; }
void File::close() {}
void File::ensureGroup(const std::string&) { noHdf5(); }
bool File::exists(const std::string&) const { noHdf5(); }
void File::createDataset(const std::string&, DType, std::int64_t, int, int) { noHdf5(); }
void File::writeRows(const std::string&, DType, std::int64_t, std::int64_t, int, const void*) { noHdf5(); }
void File::readRows(const std::string&, DType, std::int64_t, std::int64_t, int, void*) const { noHdf5(); }
std::int64_t File::rows(const std::string&) const { noHdf5(); }
int File::ncomp(const std::string&) const { noHdf5(); }
void File::writeStrings(const std::string&, const std::vector<std::string>&, int) { noHdf5(); }
std::vector<std::string> File::readStrings(const std::string&) const { noHdf5(); }
void File::setAttr(const std::string&, const std::string&, const std::string&) { noHdf5(); }
void File::setAttr(const std::string&, const std::string&, std::int64_t) { noHdf5(); }
void File::setAttr(const std::string&, const std::string&, double) { noHdf5(); }
bool File::hasAttr(const std::string&, const std::string&) const { noHdf5(); }
std::string File::attrString(const std::string&, const std::string&) const { noHdf5(); }
std::int64_t File::attrInt(const std::string&, const std::string&) const { noHdf5(); }
double File::attrDouble(const std::string&, const std::string&) const { noHdf5(); }

#else  // OSCAR_WITH_HDF5

namespace {

// Süreç genelinde tek kilit: HDF5 iş parçacığı güvenli derlenmez (--np kipinde rank'lar iş parçacığıdır).
std::recursive_mutex& lib() {
    static std::recursive_mutex m;
    return m;
}
using Lock = std::lock_guard<std::recursive_mutex>;

// HDF5 hata yığınının ilk iletisi (Error metnine eklenir); otomatik yazdırma kapatılır.
herr_t walkFirst(unsigned n, const H5E_error2_t* e, void* data) {
    if (n == 0 && e && e->desc) *static_cast<std::string*>(data) = e->desc;
    return 0;
}
void quietOnce() {
    static bool done = false;
    if (done) return;
    done = true;
    H5Eset_auto2(H5E_DEFAULT, nullptr, nullptr);
}
[[noreturn]] void fail(const std::string& what, const std::string& path) {
    std::string d;
    H5Ewalk2(H5E_DEFAULT, H5E_WALK_UPWARD, walkFirst, &d);
    H5Eclear2(H5E_DEFAULT);
    throw Error("HDF5: " + what + " başarısız ('" + path + "')" + (d.empty() ? "" : ": " + d));
}

// hid_t kapsam bekçisi
struct Hid {
    hid_t id = -1;
    herr_t (*closer)(hid_t) = nullptr;
    Hid(hid_t i, herr_t (*c)(hid_t)) : id(i), closer(c) {}
    ~Hid() {
        if (id >= 0 && closer) closer(id);
    }
    Hid(const Hid&) = delete;
    Hid& operator=(const Hid&) = delete;
    operator hid_t() const { return id; }
};

hid_t memType(DType t) {
    switch (t) {
        case DType::F64: return H5T_NATIVE_DOUBLE;
        case DType::I64: return H5T_NATIVE_INT64;
        case DType::I32: return H5T_NATIVE_INT32;
        case DType::U8: return H5T_NATIVE_UINT8;
    }
    return H5T_NATIVE_DOUBLE;
}
// dosyada taşınabilir (küçük endian) türler
hid_t fileType(DType t) {
    switch (t) {
        case DType::F64: return H5T_IEEE_F64LE;
        case DType::I64: return H5T_STD_I64LE;
        case DType::I32: return H5T_STD_I32LE;
        case DType::U8: return H5T_STD_U8LE;
    }
    return H5T_IEEE_F64LE;
}

hid_t fapl() {
    hid_t p = H5Pcreate(H5P_FILE_ACCESS);
    // en eski biçim yerine 1.10 ve sonrası (büyük veri kümelerinde hızlı üstveri); okuyucu en az HDF5 1.10 ister
    H5Pset_libver_bounds(p, H5F_LIBVER_V110, H5F_LIBVER_LATEST);
    // ağ dosya sistemlerinde (NFS / Lustre) flock desteklenmeyebilir: kilit yoksa yok say
    H5Pset_file_locking(p, false, true);
    return p;
}

hid_t utf8String() {
    hid_t t = H5Tcopy(H5T_C_S1);
    H5Tset_size(t, H5T_VARIABLE);
    H5Tset_cset(t, H5T_CSET_UTF8);
    return t;
}

}  // namespace

bool available() { return true; }
std::string libraryVersion() {
    // H5get_libversion de kütüphaneyi başlatıp serbest liste ayırabilir: diğer çağrılar gibi kilit altında
    // (--np kipinde rank iş parçacıkları aynı anda çağırır; kilitsiz hâli Windows'ta yığın bozulmasıydı).
    Lock lk(lib());
    unsigned a = 0, b = 0, c = 0;
    H5get_libversion(&a, &b, &c);
    return "HDF5 " + std::to_string(a) + "." + std::to_string(b) + "." + std::to_string(c);
}

File::File() = default;
File::~File() {
    try {
        close();
    } catch (...) {
    }
}
File::File(File&& o) noexcept : id_(o.id_), path_(std::move(o.path_)) { o.id_ = -1; }
File& File::operator=(File&& o) noexcept {
    if (this != &o) {
        try {
            close();
        } catch (...) {
        }
        id_ = o.id_;
        path_ = std::move(o.path_);
        o.id_ = -1;
    }
    return *this;
}

File File::create(const std::string& path) {
    Lock lk(lib());
    quietOnce();
    Hid fa(fapl(), H5Pclose);
    File f;
    f.id_ = H5Fcreate(path.c_str(), H5F_ACC_TRUNC, H5P_DEFAULT, fa);
    if (f.id_ < 0) fail("dosya oluşturma", path);
    f.path_ = path;
    return f;
}

bool File::parallelAvailable() {
#ifdef OSCAR_HDF5_PARALLEL
    return true;
#else
    return false;
#endif
}

File File::createParallel(const std::string& path, void* mpiComm) {
#ifdef OSCAR_HDF5_PARALLEL
    Lock lk(lib());
    quietOnce();
    Hid fa(fapl(), H5Pclose);
    H5Pset_fapl_mpio(fa, *static_cast<MPI_Comm*>(mpiComm), MPI_INFO_NULL);
    File f;
    f.id_ = H5Fcreate(path.c_str(), H5F_ACC_TRUNC, H5P_DEFAULT, fa);
    if (f.id_ < 0) fail("paralel dosya oluşturma (MPI-IO)", path);
    f.path_ = path;
    return f;
#else
    (void)mpiComm;
    throw Error("HDF5: bu ikili paralel HDF5 (MPI-IO) ile derlenmedi ('" + path + "')");
#endif
}

void File::writeRowsCollective(const std::string& path, DType t, std::int64_t row0, std::int64_t nRows, int ncomp,
                               const void* buf) {
#ifdef OSCAR_HDF5_PARALLEL
    Lock lk(lib());
    Hid d(H5Dopen2(id_, path.c_str(), H5P_DEFAULT), H5Dclose);
    if (d < 0) fail("veri kümesi açma", path_ + ":" + path);
    Hid fs(H5Dget_space(d), H5Sclose);
    const int rank = H5Sget_simple_extent_ndims(fs);
    hsize_t start[2] = {hsize_t(row0), 0}, count[2] = {hsize_t(nRows > 0 ? nRows : 1), hsize_t(ncomp > 1 ? ncomp : 1)};
    Hid ms(H5Screate_simple(rank, count, nullptr), H5Sclose);
    if (nRows > 0) {
        if (H5Sselect_hyperslab(fs, H5S_SELECT_SET, start, nullptr, count, nullptr) < 0) fail("seçim", path_ + ":" + path);
    } else {   // bu rank yazmaz ama toplu çağrıya katılır
        H5Sselect_none(fs);
        H5Sselect_none(ms);
    }
    Hid dx(H5Pcreate(H5P_DATASET_XFER), H5Pclose);
    H5Pset_dxpl_mpio(dx, H5FD_MPIO_COLLECTIVE);
    static const double dummy[3] = {0, 0, 0};
    if (H5Dwrite(d, memType(t), ms, fs, dx, nRows > 0 ? buf : dummy) < 0) fail("toplu yazma (MPI-IO)", path_ + ":" + path);
#else
    (void)t, (void)row0, (void)nRows, (void)ncomp, (void)buf;
    throw Error("HDF5: bu ikili paralel HDF5 (MPI-IO) ile derlenmedi ('" + path + "')");
#endif
}

File File::openReadWrite(const std::string& path) {
    Lock lk(lib());
    quietOnce();
    Hid fa(fapl(), H5Pclose);
    File f;
    f.id_ = H5Fopen(path.c_str(), H5F_ACC_RDWR, fa);
    if (f.id_ < 0) fail("dosyayı yazmak için açma", path);
    f.path_ = path;
    return f;
}

File File::openReadOnly(const std::string& path) {
    Lock lk(lib());
    quietOnce();
    Hid fa(fapl(), H5Pclose);
    File f;
    f.id_ = H5Fopen(path.c_str(), H5F_ACC_RDONLY, fa);
    if (f.id_ < 0) fail("dosyayı okumak için açma", path);
    f.path_ = path;
    return f;
}

bool File::isOpen() const { return id_ >= 0; }

void File::close() {
    if (id_ < 0) return;
    Lock lk(lib());
    const herr_t r = H5Fclose(id_);
    id_ = -1;
    if (r < 0) fail("dosya kapatma", path_);
}

bool File::exists(const std::string& path) const {
    Lock lk(lib());
    if (path.empty() || path == "/") return true;
    // ara bileşenleri sırayla sına (H5Lexists ara bileşen yoksa hata verir)
    std::string cur;
    size_t pos = 1;
    while (pos <= path.size()) {
        size_t nx = path.find('/', pos);
        if (nx == std::string::npos) nx = path.size();
        cur = path.substr(0, nx);
        const htri_t e = H5Lexists(id_, cur.c_str(), H5P_DEFAULT);
        if (e <= 0) {
            H5Eclear2(H5E_DEFAULT);
            return false;
        }
        pos = nx + 1;
    }
    return true;
}

void File::ensureGroup(const std::string& path) {
    Lock lk(lib());
    size_t pos = 1;
    while (pos <= path.size()) {
        size_t nx = path.find('/', pos);
        if (nx == std::string::npos) nx = path.size();
        const std::string cur = path.substr(0, nx);
        if (!exists(cur)) {
            hid_t g = H5Gcreate2(id_, cur.c_str(), H5P_DEFAULT, H5P_DEFAULT, H5P_DEFAULT);
            if (g < 0) fail("grup oluşturma", path_ + ":" + cur);
            H5Gclose(g);
        }
        pos = nx + 1;
    }
}

void File::createDataset(const std::string& path, DType t, std::int64_t rows, int ncomp, int compression) {
    Lock lk(lib());
    const size_t slash = path.rfind('/');
    if (slash != std::string::npos && slash > 0) ensureGroup(path.substr(0, slash));
    const int rank = ncomp > 1 ? 2 : 1;
    hsize_t dims[2] = {hsize_t(rows), hsize_t(ncomp > 1 ? ncomp : 1)};
    Hid space(H5Screate_simple(rank, dims, nullptr), H5Sclose);
    Hid dcpl(H5Pcreate(H5P_DATASET_CREATE), H5Pclose);
    if (rows > 0) {
        // parça: ~1 MiB satır bloğu (sıkıştırma ve sağlama filtresi parça başınadır)
        const std::int64_t rowBytes = std::int64_t(dtypeBytes(t)) * (ncomp > 1 ? ncomp : 1);
        std::int64_t cr = std::max<std::int64_t>(1, (std::int64_t(1) << 20) / rowBytes);
        cr = std::min<std::int64_t>(cr, rows);
        hsize_t chunk[2] = {hsize_t(cr), dims[1]};
        H5Pset_chunk(dcpl, rank, chunk);
        if (compression > 0) {
            H5Pset_shuffle(dcpl);
            H5Pset_deflate(dcpl, unsigned(std::min(compression, 9)));
        }
        H5Pset_fletcher32(dcpl);
    }
    hid_t d = H5Dcreate2(id_, path.c_str(), fileType(t), space, H5P_DEFAULT, dcpl, H5P_DEFAULT);
    if (d < 0) fail("veri kümesi oluşturma", path_ + ":" + path);
    H5Dclose(d);
}

void File::writeRows(const std::string& path, DType t, std::int64_t row0, std::int64_t nRows, int ncomp,
                     const void* buf) {
    if (nRows <= 0) return;
    Lock lk(lib());
    Hid d(H5Dopen2(id_, path.c_str(), H5P_DEFAULT), H5Dclose);
    if (d < 0) fail("veri kümesi açma", path_ + ":" + path);
    Hid fs(H5Dget_space(d), H5Sclose);
    const int rank = H5Sget_simple_extent_ndims(fs);
    hsize_t start[2] = {hsize_t(row0), 0}, count[2] = {hsize_t(nRows), hsize_t(ncomp > 1 ? ncomp : 1)};
    if (H5Sselect_hyperslab(fs, H5S_SELECT_SET, start, nullptr, count, nullptr) < 0) fail("seçim", path_ + ":" + path);
    Hid ms(H5Screate_simple(rank, count, nullptr), H5Sclose);
    if (H5Dwrite(d, memType(t), ms, fs, H5P_DEFAULT, buf) < 0) fail("yazma", path_ + ":" + path);
}

void File::readRows(const std::string& path, DType t, std::int64_t row0, std::int64_t nRows, int ncomp,
                    void* buf) const {
    if (nRows <= 0) return;
    Lock lk(lib());
    Hid d(H5Dopen2(id_, path.c_str(), H5P_DEFAULT), H5Dclose);
    if (d < 0) fail("veri kümesi açma", path_ + ":" + path);
    Hid fs(H5Dget_space(d), H5Sclose);
    const int rank = H5Sget_simple_extent_ndims(fs);
    hsize_t start[2] = {hsize_t(row0), 0}, count[2] = {hsize_t(nRows), hsize_t(ncomp > 1 ? ncomp : 1)};
    if (H5Sselect_hyperslab(fs, H5S_SELECT_SET, start, nullptr, count, nullptr) < 0) fail("seçim", path_ + ":" + path);
    Hid ms(H5Screate_simple(rank, count, nullptr), H5Sclose);
    if (H5Dread(d, memType(t), ms, fs, H5P_DEFAULT, buf) < 0) fail("okuma (bozuk ya da eksik dosya?)", path_ + ":" + path);
}

std::int64_t File::rows(const std::string& path) const {
    Lock lk(lib());
    Hid d(H5Dopen2(id_, path.c_str(), H5P_DEFAULT), H5Dclose);
    if (d < 0) fail("veri kümesi açma", path_ + ":" + path);
    Hid fs(H5Dget_space(d), H5Sclose);
    hsize_t dims[2] = {0, 0};
    H5Sget_simple_extent_dims(fs, dims, nullptr);
    return std::int64_t(dims[0]);
}

int File::ncomp(const std::string& path) const {
    Lock lk(lib());
    Hid d(H5Dopen2(id_, path.c_str(), H5P_DEFAULT), H5Dclose);
    if (d < 0) fail("veri kümesi açma", path_ + ":" + path);
    Hid fs(H5Dget_space(d), H5Sclose);
    hsize_t dims[2] = {0, 1};
    const int rank = H5Sget_simple_extent_dims(fs, dims, nullptr);
    return rank > 1 ? int(dims[1]) : 1;
}

void File::writeStrings(const std::string& path, const std::vector<std::string>& v, int compression) {
    Lock lk(lib());
    const size_t slash = path.rfind('/');
    if (slash != std::string::npos && slash > 0) ensureGroup(path.substr(0, slash));
    Hid st(utf8String(), H5Tclose);
    hsize_t dims[1] = {hsize_t(v.size())};
    Hid space(H5Screate_simple(1, dims, nullptr), H5Sclose);
    Hid dcpl(H5Pcreate(H5P_DATASET_CREATE), H5Pclose);
    if (!v.empty()) {
        hsize_t chunk[1] = {hsize_t(std::min<size_t>(v.size(), 4096))};
        H5Pset_chunk(dcpl, 1, chunk);
        if (compression > 0) H5Pset_deflate(dcpl, unsigned(std::min(compression, 9)));
    }
    Hid d(H5Dcreate2(id_, path.c_str(), st, space, H5P_DEFAULT, dcpl, H5P_DEFAULT), H5Dclose);
    if (d < 0) fail("dizge veri kümesi oluşturma", path_ + ":" + path);
    if (v.empty()) return;
    std::vector<const char*> p(v.size());
    for (size_t i = 0; i < v.size(); ++i) p[i] = v[i].c_str();
    if (H5Dwrite(d, st, H5S_ALL, H5S_ALL, H5P_DEFAULT, p.data()) < 0) fail("dizge yazma", path_ + ":" + path);
}

std::vector<std::string> File::readStrings(const std::string& path) const {
    Lock lk(lib());
    Hid d(H5Dopen2(id_, path.c_str(), H5P_DEFAULT), H5Dclose);
    if (d < 0) fail("veri kümesi açma", path_ + ":" + path);
    Hid fs(H5Dget_space(d), H5Sclose);
    hsize_t dims[1] = {0};
    H5Sget_simple_extent_dims(fs, dims, nullptr);
    std::vector<std::string> out(static_cast<size_t>(dims[0]));
    if (out.empty()) return out;
    Hid st(utf8String(), H5Tclose);
    std::vector<char*> p(out.size(), nullptr);
    if (H5Dread(d, st, H5S_ALL, H5S_ALL, H5P_DEFAULT, p.data()) < 0) fail("dizge okuma", path_ + ":" + path);
    for (size_t i = 0; i < out.size(); ++i) out[i] = p[i] ? p[i] : "";
    H5Treclaim(st, fs, H5P_DEFAULT, p.data());
    return out;
}

namespace {
hid_t openObj(hid_t file, const std::string& objPath) { return H5Oopen(file, objPath.empty() ? "/" : objPath.c_str(), H5P_DEFAULT); }
void dropAttr(hid_t o, const std::string& name) {
    if (H5Aexists(o, name.c_str()) > 0) H5Adelete(o, name.c_str());
}
}  // namespace

void File::setAttr(const std::string& objPath, const std::string& name, const std::string& v) {
    Lock lk(lib());
    Hid o(openObj(id_, objPath), H5Oclose);
    if (o < 0) fail("nesne açma", path_ + ":" + objPath);
    dropAttr(o, name);
    Hid st(utf8String(), H5Tclose);
    Hid sp(H5Screate(H5S_SCALAR), H5Sclose);
    Hid a(H5Acreate2(o, name.c_str(), st, sp, H5P_DEFAULT, H5P_DEFAULT), H5Aclose);
    if (a < 0) fail("öznitelik oluşturma " + name, path_ + ":" + objPath);
    const char* p = v.c_str();
    if (H5Awrite(a, st, &p) < 0) fail("öznitelik yazma " + name, path_ + ":" + objPath);
}

void File::setAttr(const std::string& objPath, const std::string& name, std::int64_t v) {
    Lock lk(lib());
    Hid o(openObj(id_, objPath), H5Oclose);
    if (o < 0) fail("nesne açma", path_ + ":" + objPath);
    dropAttr(o, name);
    Hid sp(H5Screate(H5S_SCALAR), H5Sclose);
    Hid a(H5Acreate2(o, name.c_str(), H5T_STD_I64LE, sp, H5P_DEFAULT, H5P_DEFAULT), H5Aclose);
    if (a < 0 || H5Awrite(a, H5T_NATIVE_INT64, &v) < 0) fail("öznitelik yazma " + name, path_ + ":" + objPath);
}

void File::setAttr(const std::string& objPath, const std::string& name, double v) {
    Lock lk(lib());
    Hid o(openObj(id_, objPath), H5Oclose);
    if (o < 0) fail("nesne açma", path_ + ":" + objPath);
    dropAttr(o, name);
    Hid sp(H5Screate(H5S_SCALAR), H5Sclose);
    Hid a(H5Acreate2(o, name.c_str(), H5T_IEEE_F64LE, sp, H5P_DEFAULT, H5P_DEFAULT), H5Aclose);
    if (a < 0 || H5Awrite(a, H5T_NATIVE_DOUBLE, &v) < 0) fail("öznitelik yazma " + name, path_ + ":" + objPath);
}

bool File::hasAttr(const std::string& objPath, const std::string& name) const {
    Lock lk(lib());
    Hid o(openObj(id_, objPath), H5Oclose);
    if (o < 0) {
        H5Eclear2(H5E_DEFAULT);
        return false;
    }
    return H5Aexists(o, name.c_str()) > 0;
}

std::string File::attrString(const std::string& objPath, const std::string& name) const {
    Lock lk(lib());
    Hid o(openObj(id_, objPath), H5Oclose);
    if (o < 0) fail("nesne açma", path_ + ":" + objPath);
    Hid a(H5Aopen(o, name.c_str(), H5P_DEFAULT), H5Aclose);
    if (a < 0) fail("öznitelik açma " + name, path_ + ":" + objPath);
    Hid st(utf8String(), H5Tclose);
    char* p = nullptr;
    if (H5Aread(a, st, &p) < 0) fail("öznitelik okuma " + name, path_ + ":" + objPath);
    std::string s = p ? p : "";
    Hid sp(H5Aget_space(a), H5Sclose);
    H5Treclaim(st, sp, H5P_DEFAULT, &p);
    return s;
}

std::int64_t File::attrInt(const std::string& objPath, const std::string& name) const {
    Lock lk(lib());
    Hid o(openObj(id_, objPath), H5Oclose);
    if (o < 0) fail("nesne açma", path_ + ":" + objPath);
    Hid a(H5Aopen(o, name.c_str(), H5P_DEFAULT), H5Aclose);
    std::int64_t v = 0;
    if (a < 0 || H5Aread(a, H5T_NATIVE_INT64, &v) < 0) fail("öznitelik okuma " + name, path_ + ":" + objPath);
    return v;
}

double File::attrDouble(const std::string& objPath, const std::string& name) const {
    Lock lk(lib());
    Hid o(openObj(id_, objPath), H5Oclose);
    if (o < 0) fail("nesne açma", path_ + ":" + objPath);
    Hid a(H5Aopen(o, name.c_str(), H5P_DEFAULT), H5Aclose);
    double v = 0;
    if (a < 0 || H5Aread(a, H5T_NATIVE_DOUBLE, &v) < 0) fail("öznitelik okuma " + name, path_ + ":" + objPath);
    return v;
}

#endif  // OSCAR_WITH_HDF5

}  // namespace h5
}  // namespace oscar

// SPDX-License-Identifier: GPL-3.0-or-later
// OSCAR canlı alan kanalı: adlandırılmış paylaşımlı bellek (dosya değil).
//
// Windows: sayfa dosyası destekli CreateFileMapping (Local\<ad>).
// Linux  : shm_open (/dev/shm, RAM dosya sistemi).
//
// Bellek düzeni (küçük uçlu) — Python karşılığı: foamstudio/core/live_fields.py
//
// Kontrol bloğu  "OSCAR-live-<token>-ctl"  (sabit 65536 bayt)
//    0  char[8]  "OSCLCTL1"
//    8  u32      sürüm (1)
//   12  u32      işlemci (rank) sayısı
//   16  u32      çözücü kimliği (runId = ana işlemin pid'i)
//   20  u32      durum (1 koşuyor, 2 bitti)
//   24  u64      istekSıra   (GUI yazar: isteği yazdıktan sonra artırır)
//   32  u32      istekUzunluk
//   40  u64      onaySıra    (çözücü: son uygulanan istek)
//   48  u64      veriNesil   (geçerli veri bloklarının nesli; 0 = yok)
//   56  u64      yayınSayısı
//   64  i64      zaman adımı indeksi
//   72  f64      zaman
//   80  u32      durumMetniUzunluk
//   84  u32      aralık (geçerli yayın aralığı, zaman adımı)
// 1024  char[]   durum / hata metni (en çok 3072)
// 4096  char[]   istek metni (OpenFOAM sözlük sözdizimi, en çok 61440)
//
// Veri bloğu  "OSCAR-live-<token>-<runId>-r<rank>-g<nesil>"
//    0  char[8]  "OSCLDAT1"
//    8  u32      sürüm (1)
//   12  u32      rank
//   16  u64      nesil
//   24  u64      toplam boyut
//   32  u64      sıra (seqlock; tek = yazılıyor)
//   40  i64      zaman adımı indeksi
//   48  f64      zaman
//   56  u64      dizin ofseti
//   64  u64      dizin uzunluğu (JSON)
//   72  u64      dizi tabanı (dizindeki ofsetler buna göredir)
//  128  ...      dizin (JSON), sonra 8 bayta hizalı float32 / int32 diziler
#ifndef oscarLiveShm_H
#define oscarLiveShm_H

#include <cstddef>
#include <cstdint>
#include <cstring>
#include <string>

#ifdef _WIN32
// windows.h makrolarını OpenFOAM başlıklarından uzak tut.
namespace OscarLiveWin
{
using HANDLE = void*;
using DWORD = unsigned long;
extern "C" {
__declspec(dllimport) HANDLE __stdcall CreateFileMappingA(HANDLE, void*, DWORD, DWORD, DWORD, const char*);
__declspec(dllimport) void* __stdcall MapViewOfFile(HANDLE, DWORD, DWORD, DWORD, std::size_t);
__declspec(dllimport) int __stdcall UnmapViewOfFile(const void*);
__declspec(dllimport) int __stdcall CloseHandle(HANDLE);
}
}
#else
#include <fcntl.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <unistd.h>
#endif

namespace OscarLive
{

constexpr std::size_t ctlSize = 65536;
constexpr std::size_t ctlStatusOffset = 1024;
constexpr std::size_t ctlStatusMax = 3072;
constexpr std::size_t ctlRequestOffset = 4096;
constexpr std::size_t ctlRequestMax = ctlSize - ctlRequestOffset;
constexpr std::size_t dataHeaderSize = 128;

inline std::string ctlName(const std::string& token)
{
    return "OSCAR-live-" + token + "-ctl";
}

inline std::string dataName(const std::string& token, unsigned runId, int rank, std::uint64_t gen)
{
    return "OSCAR-live-" + token + "-" + std::to_string(runId) + "-r" + std::to_string(rank)
        + "-g" + std::to_string(gen);
}

inline std::size_t align8(std::size_t n) { return (n + 7) & ~std::size_t(7); }

//- Adlandırılmış paylaşımlı bellek bölgesi (oluşturan taraf)
class Segment
{
    char* view_ = nullptr;
    std::size_t size_ = 0;
    std::string name_;
#ifdef _WIN32
    OscarLiveWin::HANDLE mapping_ = nullptr;
#endif

public:
    Segment() = default;
    Segment(const Segment&) = delete;
    Segment& operator=(const Segment&) = delete;
    ~Segment() { close(); }

    bool valid() const { return view_ != nullptr; }
    char* data() const { return view_; }
    std::size_t size() const { return size_; }
    const std::string& name() const { return name_; }

    //- Oluştur (varsa aynı adlı bölgeyi yeniden kullanır). Başarısızsa false.
    bool create(const std::string& name, std::size_t size)
    {
        close();
#ifdef _WIN32
        using namespace OscarLiveWin;
        const std::string full = "Local\\" + name;
        const std::uint64_t n = size;
        mapping_ = CreateFileMappingA
        (
            reinterpret_cast<HANDLE>(static_cast<std::intptr_t>(-1)), nullptr, 4 /*PAGE_READWRITE*/,
            DWORD(n >> 32), DWORD(n & 0xffffffffu), full.c_str()
        );
        if (!mapping_) return false;
        view_ = static_cast<char*>(MapViewOfFile(mapping_, 0xf001f /*FILE_MAP_ALL_ACCESS*/, 0, 0, size));
        if (!view_) { CloseHandle(mapping_); mapping_ = nullptr; return false; }
#else
        const std::string full = "/" + name;
        const int fd = ::shm_open(full.c_str(), O_CREAT | O_RDWR, 0600);
        if (fd < 0) return false;
        if (::ftruncate(fd, off_t(size)) != 0) { ::close(fd); ::shm_unlink(full.c_str()); return false; }
        void* p = ::mmap(nullptr, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        ::close(fd);
        if (p == MAP_FAILED) { ::shm_unlink(full.c_str()); return false; }
        view_ = static_cast<char*>(p);
#endif
        size_ = size;
        name_ = name;
        return true;
    }

    //- Kapat; Linux'ta adı da kaldırır (bağlı okuyucuların eşlemesi geçerli kalır).
    void close()
    {
        if (!view_) return;
#ifdef _WIN32
        OscarLiveWin::UnmapViewOfFile(view_);
        if (mapping_) OscarLiveWin::CloseHandle(mapping_);
        mapping_ = nullptr;
#else
        ::munmap(view_, size_);
        ::shm_unlink(("/" + name_).c_str());
#endif
        view_ = nullptr;
        size_ = 0;
    }

    template<class T> T get(std::size_t offset) const
    {
        T v;
        std::memcpy(&v, view_ + offset, sizeof(T));
        return v;
    }

    template<class T> void put(std::size_t offset, T v)
    {
        std::memcpy(view_ + offset, &v, sizeof(T));
    }

    //- 8 bayt hizalı u64 sayaçlar: atomik oku / yaz
    std::uint64_t load64(std::size_t offset) const
    {
        return __atomic_load_n(reinterpret_cast<const std::uint64_t*>(view_ + offset), __ATOMIC_SEQ_CST);
    }

    void store64(std::size_t offset, std::uint64_t v)
    {
        __atomic_store_n(reinterpret_cast<std::uint64_t*>(view_ + offset), v, __ATOMIC_SEQ_CST);
    }
};

} // namespace OscarLive

#endif

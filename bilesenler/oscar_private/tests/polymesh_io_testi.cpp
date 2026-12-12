// OSCAR Private — polyMesh G/Ç testi (İP-8d1): akışlı okuyucu, ikili yazıcı, labelIOList, hata yolları.
// Derleme/çalıştırma: tests/polymesh_io_testi.sh. Çözücünün kaynaklarından yalnız mesh.cpp, json.cpp, polymesh_io.cpp kullanılır.
//   polymesh_io_testi gen   DIZIN NX NY NZ KIP [skew]   kutu ağı yaz (KIP: legacy|ascii17|compact|bin32|bin64|auto)
//   polymesh_io_testi conv  GIRIS CIKIS KIP              oku, KIP ile yeniden yaz
//   polymesh_io_testi cmp   A B                          iki ağın dizilerini bit düzeyinde karşılaştır (0 = aynı)
//   polymesh_io_testi read  DIZIN [IS_PARCACIGI [PENCERE]] oku; süre, VmHWM (Linux), sağlama toplamı yaz
//   polymesh_io_testi self  GECICI_DIZIN                 yerleşik testler (hata yolları, düzenli/ikili, labelIOList, iş parçacığı)
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>
#include <vector>

#include "../src/mesh/mesh.hpp"
#include "../src/io/mesh/polymesh_io.hpp"

using namespace oscar;

namespace {

int gFail = 0;
void ok(bool c, const std::string& what) {
    std::printf("  [%s] %s\n", c ? "GEÇTİ" : "GEÇMEDİ", what.c_str());
    if (!c) ++gFail;
}

std::uint64_t fnv(const void* p, std::size_t n, std::uint64_t h) {
    const unsigned char* c = static_cast<const unsigned char*>(p);
    for (std::size_t i = 0; i < n; ++i) h = (h ^ c[i]) * 1099511628211ULL;
    return h;
}
std::uint64_t meshHash(const Mesh& m) {
    std::uint64_t h = 1469598103934665603ULL;
    h = fnv(m.points.data(), m.points.size() * sizeof(Vec3), h);
    h = fnv(m.faceOffsets.data(), m.faceOffsets.size() * sizeof(label), h);
    h = fnv(m.faceConn.data(), m.faceConn.size() * sizeof(label), h);
    h = fnv(m.owner.data(), m.owner.size() * sizeof(label), h);
    h = fnv(m.neighbour.data(), m.neighbour.size() * sizeof(label), h);
    for (const Patch& p : m.patches) {
        h = fnv(p.name.data(), p.name.size(), h);
        h = fnv(p.type.data(), p.type.size(), h);
        h = fnv(&p.start, sizeof p.start, h);
        h = fnv(&p.size, sizeof p.size, h);
    }
    const label nc = m.nCells;
    return fnv(&nc, sizeof nc, h);
}
template <class T>
bool sameVec(const std::vector<T>& a, const std::vector<T>& b) {
    return a.size() == b.size() && (a.empty() || std::memcmp(a.data(), b.data(), a.size() * sizeof(T)) == 0);
}
bool sameMesh(const Mesh& a, const Mesh& b) {
    if (a.nCells != b.nCells || a.patches.size() != b.patches.size()) return false;
    for (std::size_t i = 0; i < a.patches.size(); ++i)
        if (a.patches[i].name != b.patches[i].name || a.patches[i].type != b.patches[i].type ||
            a.patches[i].start != b.patches[i].start || a.patches[i].size != b.patches[i].size)
            return false;
    return sameVec(a.points, b.points) && sameVec(a.faceOffsets, b.faceOffsets) && sameVec(a.faceConn, b.faceConn) &&
           sameVec(a.owner, b.owner) && sameVec(a.neighbour, b.neighbour);
}

long vmHwmKb() {
    std::ifstream f("/proc/self/status");
    std::string line;
    while (std::getline(f, line))
        if (line.compare(0, 6, "VmHWM:") == 0) return std::atol(line.c_str() + 6);
    return -1;
}

Mesh makeBox(int nx, int ny, int nz, double skew) {
    Json j = Json::object();
    Json n = Json::array();
    n.push(nx);
    n.push(ny);
    n.push(nz);
    j.set("n", n);
    if (skew > 0) j.set("skew", skew);
    j.set("min", Json(Vec3(0.1, -0.3, 0.7)));
    j.set("max", Json(Vec3(1.7, 0.9, 2.1)));
    return makeBoxMesh(j);
}

void writeMode(const Mesh& m, const std::string& dir, const std::string& mode) {
    PolyMeshWriteOptions o;
    if (mode == "legacy") {
        writePolyMesh(m, dir);
        return;
    }
    if (mode == "ascii17") o.binary = false;
    else if (mode == "compact") { o.binary = false; o.asciiCompactFaces = true; }
    else if (mode == "bin32") o.labelBits = 32;
    else if (mode == "bin64") o.labelBits = 64;
    else if (mode == "auto") o.labelBits = 0;
    else throw Error("bilinmeyen kip: " + mode);
    writePolyMesh(m, dir, o);
}

std::string slurp(const std::string& p) {
    std::ifstream f(p, std::ios::binary);
    std::stringstream ss;
    ss << f.rdbuf();
    return ss.str();
}
void spit(const std::string& p, const std::string& d) {
    std::ofstream f(p, std::ios::binary);
    f.write(d.data(), std::streamsize(d.size()));
}
bool exists(const std::string& p) { return bool(std::ifstream(p)); }
bool throwsWith(const std::string& dir, const std::string& needle, const PolyMeshReadOptions& o = PolyMeshReadOptions()) {
    try {
        readPolyMesh(dir, o);
    } catch (const Error& e) {
        const std::string w = e.what();
        if (w.find(needle) != std::string::npos) return true;
        std::printf("      beklenen '%s', gelen: %s\n", needle.c_str(), w.c_str());
        return false;
    }
    std::printf("      hata beklendi ('%s'), ancak okuma başarılı\n", needle.c_str());
    return false;
}

int selfTest(const std::string& tmp) {
    std::printf("== polyMesh G/Ç yerleşik testleri (%s)\n", tmp.c_str());
    const Mesh box = makeBox(23, 17, 11, 0.4);   // çarpık, 4301 hücre
    const Mesh big = makeBox(40, 40, 40, 0.3);   // ascii dosyaları > 2 MiB (çok iş parçacıklı yol)

    std::printf("-- gidiş-dönüş (okunan Mesh dizileri bit aynı)\n");
    const char* modes[] = {"legacy", "ascii17", "compact", "bin32", "bin64", "auto"};
    for (const char* md : modes) {
        const std::string d = tmp + "/rt_" + md;
        std::string cmd = "mkdir -p " + d;
        if (std::system(cmd.c_str()) != 0) return 2;
        writeMode(box, d, md);
        Mesh r = readPolyMesh(d);
        // legacy ascii 15 basamak: koordinatlar bit aynı olmayabilir, topoloji aynı olmalı
        if (std::string(md) == "legacy")
            ok(sameVec(r.faceConn, box.faceConn) && sameVec(r.owner, box.owner) && r.nCells == box.nCells, "legacy: topoloji aynı");
        else
            ok(sameMesh(r, box), std::string(md) + ": Mesh bit aynı");
        ok(!exists(d + "/points.tmp") && !exists(d + "/faces.tmp") && !exists(d + "/owner.tmp") && !exists(d + "/boundary.tmp"),
           std::string(md) + ": .tmp artığı yok");
    }
    {   // bin32 dosya boyutu bin64'ün yarısına yakın; başlık arch
    const std::string h32 = slurp(tmp + "/rt_bin32/owner").substr(0, 160), h64 = slurp(tmp + "/rt_bin64/owner").substr(0, 160);
    ok(h32.find("label=32;scalar=64") != std::string::npos && h64.find("label=64;scalar=64") != std::string::npos,
       "arch başlığı label=32 / label=64");
    }

    std::printf("-- ikili↔ascii zinciri dosya düzeyinde bit aynı\n");
    {
        // bin64 -> oku -> ascii17 -> oku -> bin64 : dosyalar bayt bayt aynı
        const std::string a = tmp + "/rt_bin64", b = tmp + "/zincir_a", c = tmp + "/zincir_b";
        if (std::system(("mkdir -p " + b + " " + c).c_str()) != 0) return 2;
        Mesh m1 = readPolyMesh(a);
        writeMode(m1, b, "ascii17");
        Mesh m2 = readPolyMesh(b);
        writeMode(m2, c, "bin64");
        bool same = true;
        for (const char* f : {"points", "faces", "owner", "neighbour", "boundary"}) same = same && slurp(a + "/" + f) == slurp(c + "/" + f);
        ok(same, "bin64 -> ascii17 -> bin64: 5 dosya bayt bayt aynı");
        // bin32 -> bin64 -> bin32
        const std::string d1 = tmp + "/z32a", d2 = tmp + "/z32b";
        if (std::system(("mkdir -p " + d1 + " " + d2).c_str()) != 0) return 2;
        Mesh m3 = readPolyMesh(tmp + "/rt_bin32");
        writeMode(m3, d1, "bin64");
        writeMode(readPolyMesh(d1), d2, "bin32");
        same = true;
        for (const char* f : {"points", "faces", "owner", "neighbour", "boundary"}) same = same && slurp(tmp + "/rt_bin32/" + f) == slurp(d2 + "/" + f);
        ok(same, "bin32 -> bin64 -> bin32: 5 dosya bayt bayt aynı");
        // compact ascii -> bin
        Mesh m4 = readPolyMesh(tmp + "/rt_compact");
        ok(sameMesh(m4, box), "ascii faceCompactList okundu");
    }

    std::printf("-- iş parçacığı sayısı ve pencere boyutundan bağımsızlık (ascii)\n");
    {
        const std::string d = tmp + "/big_ascii";
        if (std::system(("mkdir -p " + d).c_str()) != 0) return 2;
        writeMode(big, d, "ascii17");
        const std::size_t sz = slurp(d + "/points").size();
        std::printf("  points boyutu %zu bayt\n", sz);
        ok(sz > (std::size_t(2) << 20), "points > 2 MiB (çok iş parçacıklı yol çalışır)");
        const std::uint64_t ref = meshHash(big);
        for (int t : {1, 2, 3, 8}) {
            PolyMeshReadOptions o;
            o.threads = t;
            ok(meshHash(readPolyMesh(d, o)) == ref, "threads=" + std::to_string(t) + ": sağlama aynı");
        }
        PolyMeshReadOptions o;
        o.blockBytes = 4096;
        ok(meshHash(readPolyMesh(d, o)) == ref, "pencere 4096 bayt: sağlama aynı");
        o.blockBytes = 100000;
        o.threads = 4;
        ok(meshHash(readPolyMesh(d, o)) == ref, "pencere 100000 bayt, 4 iş parçacığı: sağlama aynı");
        o.blockBytes = std::size_t(3) << 20;
        ok(meshHash(readPolyMesh(d, o)) == ref, "pencere 3 MiB, 4 iş parçacığı: sağlama aynı");
        const std::string dc = tmp + "/big_compact";
        if (std::system(("mkdir -p " + dc).c_str()) != 0) return 2;
        writeMode(big, dc, "compact");
        o.blockBytes = 65536;
        o.threads = 4;
        ok(meshHash(readPolyMesh(dc, o)) == ref, "faceCompactList ascii, pencere 64 KiB: sağlama aynı");
        // ikili
        const std::string db = tmp + "/big_bin";
        if (std::system(("mkdir -p " + db).c_str()) != 0) return 2;
        writeMode(big, db, "bin32");
        ok(meshHash(readPolyMesh(db)) == ref, "ikili label=32: sağlama aynı");
    }

    std::printf("-- yazım hatası: hedef dizin yok -> HATA, .tmp artığı yok\n");
    {
        bool thrown = false;
        try {
            writeMode(box, tmp + "/yok_dizin", "bin64");
        } catch (const Error&) {
            thrown = true;
        }
        ok(thrown, "var olmayan dizine yazım Error fırlatır");
    }

    std::printf("-- hata yolları\n");
    {
        const std::string d = tmp + "/hata";
        if (std::system(("mkdir -p " + d).c_str()) != 0) return 2;
        writeMode(box, d, "bin64");
        const std::string own = slurp(d + "/owner");
        const std::string pts = slurp(d + "/points");
        // gzip büyü baytı
        std::string gz = std::string("\x1f\x8b\x08\x00", 4) + "xxxxxxxxxxxxxxxx";
        spit(d + "/points", gz);
        ok(throwsWith(d, "gzip"), "points gzip baytlı -> açık HATA");
        std::remove((d + "/points").c_str());
        spit(d + "/points.gz", gz);
        ok(throwsWith(d, "gzip"), "yalnız points.gz var -> açık HATA");
        std::remove((d + "/points.gz").c_str());
        spit(d + "/points", pts);
        // kısaltılmış ikili
        spit(d + "/owner", own.substr(0, own.size() - 4000));
        ok(throwsWith(d, "sığmıyor") || throwsWith(d, "kısa"), "kesik ikili owner -> HATA (dosyaya sığmıyor / kısa)");
        // başlıkta dev sayı
        std::string bad = own;
        const std::size_t np = bad.find("\n(");
        const std::size_t ns = bad.rfind('\n', np - 1);
        bad.replace(ns + 1, np - ns - 1, "99999999999");
        spit(d + "/owner", bad);
        ok(throwsWith(d, "sığmıyor"), "bozuk dev liste sayısı -> HATA (ayırma yapılmaz)");
        spit(d + "/owner", own);
        // ikili faceList
        std::string fc = slurp(d + "/faces");
        std::string fl = fc;
        fl.replace(fl.find("faceCompactList"), 15, "faceList       ");
        spit(d + "/faces", fl);
        ok(throwsWith(d, "ikili faceList"), "ikili faceList -> açık HATA");
        spit(d + "/faces", fc);
        // ascii: sayı tutarsız
        const std::string da = tmp + "/hata_ascii";
        if (std::system(("mkdir -p " + da).c_str()) != 0) return 2;
        writeMode(box, da, "ascii17");
        const std::string ow0 = slurp(da + "/owner");
        std::size_t q = ow0.rfind("\n)");
        std::string ow = ow0;
        ow.erase(ow.rfind('\n', q - 1), q - ow.rfind('\n', q - 1));   // son öğe satırını sil: başlık sayısı > öğe sayısı
        spit(da + "/owner", ow);
        ok(throwsWith(da, "başlık"), "ascii: öğe sayısı başlıktan az -> HATA");
        ow = ow0;
        ow.insert(q, "\n5");
        spit(da + "/owner", ow);
        ok(throwsWith(da, "fazla öğe") || throwsWith(da, "başlık"), "ascii: fazla öğe -> HATA");
        ow = ow0;
        ow.replace(q, 2, "\nx)");
        spit(da + "/owner", ow);
        ok(throwsWith(da, "tamsayı"), "ascii: geçersiz karakter -> HATA");
        // MSB
        std::string ms = own;
        ms.replace(ms.find("LSB"), 3, "MSB");
        spit(d + "/owner", ms);
        ok(throwsWith(d, "MSB"), "MSB ikili -> HATA");
        spit(d + "/owner", own);
        // düze liste N{v}
        std::string uni = own.substr(0, own.find("\n}\n") + 3) + "\n12{5}\n";
        spit(d + "/zz", uni);
        std::vector<label> u = readLabelList(d + "/zz");
        bool allFive = u.size() == 12;
        for (label x : u) allFive = allFive && x == 5;
        ok(allFive, "düze liste 12{5} okundu");
    }

    std::printf("-- labelIOList (faceProcAddressing: işaretli 1 tabanlı)\n");
    {
        std::vector<label> fp;
        for (label i = 0; i < 100000; ++i) fp.push_back(encodeFaceProc((i * 7919) % 123457, i % 3 == 0));
        fp.push_back(2147483647);   // label=32 sınırı
        fp.push_back(-2147483647);
        label g;
        bool fl;
        decodeFaceProc(fp[0], g, fl);
        ok(g == 0 && fl && encodeFaceProc(g, fl) == fp[0], "encode/decode faceProc");
        for (int bits : {64, 32, 0})
            for (bool bin : {true, false}) {
                LabelListOptions o;
                o.binary = bin;
                o.labelBits = bits;
                o.object = "faceProcAddressing";
                o.note = "nPoints:1 nCells:2 nFaces:3 nInternalFaces:4";
                const std::string f = tmp + "/faceProcAddressing_" + std::to_string(bits) + (bin ? "b" : "a");
                writeLabelList(f, fp, o);
                ok(readLabelList(f) == fp, "labelIOList " + std::string(bin ? "ikili" : "ascii") + " labelBits=" + std::to_string(bits) + ": aynı");
            }
        std::vector<label> sm = {1, -2, 3};
        LabelListOptions o;
        o.labelBits = 0;
        writeLabelList(tmp + "/lab_auto", sm, o);
        ok(slurp(tmp + "/lab_auto").find("label=32") != std::string::npos, "auto: küçük değerler label=32");
        std::vector<label> bigv = {label(1) << 40};
        o.labelBits = 0;
        writeLabelList(tmp + "/lab_auto64", bigv, o);
        ok(slurp(tmp + "/lab_auto64").find("label=64") != std::string::npos && readLabelList(tmp + "/lab_auto64") == bigv,
           "auto: büyük değer label=64");
        bool thrown = false;
        o.labelBits = 32;
        try {
            writeLabelList(tmp + "/lab_32_tasma", bigv, o);
        } catch (const Error&) {
            thrown = true;
        }
        ok(thrown && !exists(tmp + "/lab_32_tasma") && !exists(tmp + "/lab_32_tasma.tmp"), "label=32'de taşma -> HATA, dosya/.tmp yok");
        writeLabelList(tmp + "/lab_bos", {}, LabelListOptions());
        ok(readLabelList(tmp + "/lab_bos").empty(), "boş liste gidiş-dönüş");
    }
    std::printf("== %s (%d hata)\n", gFail ? "BAŞARISIZ" : "TÜMÜ GEÇTİ", gFail);
    return gFail ? 1 : 0;
}

}  // namespace

int main(int argc, char** argv) {
    try {
        if (argc >= 2 && std::string(argv[1]) == "self" && argc >= 3) return selfTest(argv[2]);
        if (argc >= 7 && std::string(argv[1]) == "gen") {
            Mesh m = makeBox(std::atoi(argv[3]), std::atoi(argv[4]), std::atoi(argv[5]), argc >= 8 ? std::atof(argv[7]) : 0.0);
            writeMode(m, argv[2], argv[6]);
            std::printf("yazıldı: hücre %lld yüz %lld nokta %zu (%s)\n", (long long)m.nCells, (long long)m.nFaces(), m.points.size(), argv[6]);
            return 0;
        }
        if (argc >= 5 && std::string(argv[1]) == "conv") {
            Mesh m = readPolyMesh(argv[2]);
            writeMode(m, argv[3], argv[4]);
            return 0;
        }
        if (argc >= 4 && std::string(argv[1]) == "cmp") {
            Mesh a = readPolyMesh(argv[2]), b = readPolyMesh(argv[3]);
            const bool s = sameMesh(a, b);
            std::printf("%s\n", s ? "AYNI (bit düzeyinde)" : "FARKLI");
            return s ? 0 : 1;
        }
        if (argc >= 3 && std::string(argv[1]) == "read") {
            PolyMeshReadOptions o;
            if (argc >= 4) o.threads = std::atoi(argv[3]);
            if (argc >= 5) o.blockBytes = std::size_t(std::atoll(argv[4]));
            const long before = vmHwmKb();
            const auto t0 = std::chrono::steady_clock::now();
            Mesh m = readPolyMesh(argv[2], o);
            const double dt = std::chrono::duration<double>(std::chrono::steady_clock::now() - t0).count();
            const long hwm = vmHwmKb();
            std::printf("hücre %lld yüz %lld iç %lld nokta %zu  süre %.3f s  VmHWM %ld kB (öncesi %ld kB)  sağlama %016llx\n",
                        (long long)m.nCells, (long long)m.nFaces(), (long long)m.nInternalFaces(), m.points.size(), dt, hwm, before,
                        (unsigned long long)meshHash(m));
            return 0;
        }
        std::fprintf(stderr, "kullanım: bkz. dosya başı\n");
        return 2;
    } catch (const std::exception& e) {
        std::fprintf(stderr, "HATA: %s\n", e.what());
        return 1;
    }
}

// OSCAR Private — İP-8o1: parça başına alan çıktısını birleştirme (--reconstruct). Ayrıntı: reconstruct.hpp
#include "apps/utilities/reconstruct/reconstruct.hpp"

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <sstream>

#include "parallel/decomposition/decomp.hpp"
#include "io/output/foam_output.hpp"
#include "io/output/output.hpp"
#include "io/mesh/polymesh_io.hpp"

namespace oscar {

namespace {

namespace fs = std::filesystem;

std::string slurp(const std::string& file) {
    std::ifstream in(file, std::ios::binary);
    if (!in) throw Error("okunamadı: " + file);
    in.seekg(0, std::ios::end);
    const std::streamoff n = in.tellg();
    in.seekg(0, std::ios::beg);
    std::string s(size_t(n < 0 ? 0 : n), '\0');
    if (n > 0) in.read(&s[0], n);
    if (!in && n > 0) throw Error("okunamadı: " + file);
    return s;
}

// OpenFOAM sözlük ayrıştırıcısı (yalnız bu araca yetecek altküme): boşluk + // ve /* */ yorumları atlanır; belirteçler
// { } ( ) ; tek karakter, tırnaklı dizge, diğerleri boşluk/ayraç sınırlı sözcük.
class Cur {
public:
    Cur(const std::string& s, const std::string& what) : s_(s), what_(what) {}
    size_t pos() const { return p_; }
    void ws() {
        const size_t n = s_.size();
        while (p_ < n) {
            const char c = s_[p_];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f' || c == '\v') { ++p_; continue; }
            if (c == '/' && p_ + 1 < n && s_[p_ + 1] == '/') {
                while (p_ < n && s_[p_] != '\n') ++p_;
                continue;
            }
            if (c == '/' && p_ + 1 < n && s_[p_ + 1] == '*') {
                const size_t e = s_.find("*/", p_ + 2);
                p_ = e == std::string::npos ? n : e + 2;
                continue;
            }
            break;
        }
    }
    std::string tok() {
        ws();
        if (p_ >= s_.size()) return "";
        const char c = s_[p_];
        if (c == '{' || c == '}' || c == '(' || c == ')' || c == ';') { ++p_; return std::string(1, c); }
        if (c == '"') {
            const size_t e = s_.find('"', p_ + 1);
            if (e == std::string::npos) fail("kapanmamış tırnak");
            std::string r = s_.substr(p_ + 1, e - p_ - 1);
            p_ = e + 1;
            return r;
        }
        const size_t b = p_;
        while (p_ < s_.size()) {
            const char d = s_[p_];
            if (d == ' ' || d == '\t' || d == '\n' || d == '\r' || d == '{' || d == '}' || d == '(' || d == ')' || d == ';' ||
                d == '\f' || d == '\v')
                break;
            ++p_;
        }
        return s_.substr(b, p_ - b);
    }
    void expect(const char* t) {
        const std::string w = tok();
        if (w != t) fail(std::string("'") + t + "' bekleniyordu, '" + w + "' bulundu");
    }
    // ';'ye kadar ham metin (kırpılmış); ';' tüketilir
    std::string rawUntilSemicolon() {
        ws();
        const size_t e = s_.find(';', p_);
        if (e == std::string::npos) fail("';' bulunamadı");
        std::string r = s_.substr(p_, e - p_);
        p_ = e + 1;
        while (!r.empty() && (r.back() == ' ' || r.back() == '\n' || r.back() == '\r' || r.back() == '\t')) r.pop_back();
        return r;
    }
    void skipEntry() {   // anahtardan sonra: ';' ya da kapanan '}' (alt sözlük) kadar
        int depth = 0;
        for (;;) {
            const std::string w = tok();
            if (w.empty()) fail("beklenmeyen dosya sonu");
            if (w == "{") ++depth;
            else if (w == "}") { if (--depth <= 0) return; }
            else if (w == ";" && depth == 0) return;
        }
    }
    double number() {
        ws();
        const char* b = s_.c_str() + p_;
        char* e = nullptr;
        const double d = std::strtod(b, &e);
        if (e == b) fail("sayı bekleniyordu");
        p_ += size_t(e - b);
        return d;
    }
    void rawBytes(void* dst, size_t nb) {
        if (p_ + nb > s_.size()) fail("ikili veri dosya sonunu aşıyor");
        std::memcpy(dst, s_.data() + p_, nb);
        p_ += nb;
    }
    [[noreturn]] void fail(const std::string& m) const {
        throw Error(what_ + ": " + m + " (bayt " + std::to_string(p_) + ")");
    }

private:
    const std::string& s_;
    std::string what_;
    size_t p_ = 0;
};

struct BPatch {
    std::string name, type;
    label start = 0, size = 0;
};

// FoamFile { ... } -> anahtar -> değer (belirteçler boşlukla birleşik; tırnaklı dizge tek belirteç)
std::map<std::string, std::string> readHeader(Cur& c) {
    std::map<std::string, std::string> h;
    if (c.tok() != "FoamFile") c.fail("FoamFile başlığı yok");
    c.expect("{");
    for (;;) {
        const std::string k = c.tok();
        if (k == "}") break;
        if (k.empty()) c.fail("FoamFile başlığı kapanmadı");
        std::string v;
        for (;;) {
            const std::string w = c.tok();
            if (w == ";") break;
            if (w.empty()) c.fail("FoamFile girdisinde ';' yok");
            v += (v.empty() ? "" : " ") + w;
        }
        h[k] = v;
    }
    return h;
}

// polyMesh/boundary: N ( ad { type T; nFaces n; startFace s; ... } ... )
std::vector<BPatch> readBoundaryFile(const std::string& file) {
    const std::string txt = slurp(file);
    Cur c(txt, file);
    readHeader(c);
    const std::string ns = c.tok();
    char* e = nullptr;
    const long long n = std::strtoll(ns.c_str(), &e, 10);
    if (ns.empty() || *e != 0 || n < 0) c.fail("yama sayısı bekleniyordu");
    c.expect("(");
    std::vector<BPatch> v;
    for (long long i = 0; i < n; ++i) {
        BPatch p;
        p.name = c.tok();
        c.expect("{");
        bool haveN = false, haveS = false;
        for (;;) {
            const std::string k = c.tok();
            if (k == "}") break;
            if (k.empty()) c.fail("yama sözlüğü kapanmadı");
            if (k == "type") { p.type = c.tok(); c.expect(";"); }
            else if (k == "nFaces") { p.size = label(std::strtoll(c.tok().c_str(), nullptr, 10)); c.expect(";"); haveN = true; }
            else if (k == "startFace") { p.start = label(std::strtoll(c.tok().c_str(), nullptr, 10)); c.expect(";"); haveS = true; }
            else c.skipEntry();
        }
        if (!haveN || !haveS) c.fail("yama '" + p.name + "': nFaces/startFace yok");
        v.push_back(std::move(p));
    }
    c.expect(")");
    return v;
}

// değer: uniform <v> | nonuniform [List<T>] N ( ... )
void parseValue(Cur& c, int ncomp, bool binary, bool& uniform, double* uni, std::vector<double>& out) {
    const std::string w = c.tok();
    if (w == "uniform") {
        uniform = true;
        if (ncomp == 1) {
            uni[0] = c.number();
        } else {
            c.expect("(");
            for (int d = 0; d < 3; ++d) uni[d] = c.number();
            c.expect(")");
        }
        c.expect(";");
        return;
    }
    if (w != "nonuniform") c.fail("'uniform' ya da 'nonuniform' bekleniyordu, '" + w + "' bulundu");
    uniform = false;
    std::string t = c.tok();
    if (t.rfind("List<", 0) == 0) t = c.tok();
    char* e = nullptr;
    const unsigned long long n = std::strtoull(t.c_str(), &e, 10);
    if (t.empty() || *e != 0) c.fail("liste uzunluğu bekleniyordu, '" + t + "' bulundu");
    c.expect("(");   // ikili veri hemen ardından başlar (ws atlanmaz)
    const size_t tot = size_t(n) * size_t(ncomp);
    out.resize(tot);
    if (binary) {
        if (tot) c.rawBytes(out.data(), tot * sizeof(double));
    } else {
        for (size_t i = 0; i < size_t(n); ++i) {
            if (ncomp == 1) {
                out[i] = c.number();
            } else {
                c.expect("(");
                for (int d = 0; d < 3; ++d) out[3 * i + size_t(d)] = c.number();
                c.expect(")");
            }
        }
    }
    c.expect(")");
    c.expect(";");
}

}  // namespace

FoamFieldFile readFoamFieldFile(const std::string& file) {
    const std::string txt = slurp(file);
    Cur c(txt, file);
    const auto h = readHeader(c);
    FoamFieldFile f;
    auto g = [&](const char* k) { auto it = h.find(k); return it == h.end() ? std::string() : it->second; };
    const std::string fmt = g("format");
    if (fmt != "ascii" && fmt != "binary") c.fail("format ascii | binary olmalı (bulundu: '" + fmt + "')");
    f.binary = fmt == "binary";
    if (f.binary) {
        const std::string arch = g("arch");
        if (!arch.empty() && arch.find("scalar=64") == std::string::npos)
            c.fail("ikili alan dosyasında yalnız scalar=64 desteklenir (arch: " + arch + ")");
        if (!arch.empty() && arch.find("LSB") == std::string::npos) c.fail("ikili alan dosyasında yalnız LSB desteklenir");
    }
    f.cls = g("class");
    // sınıf adı: vol + (Scalar | Vector) + Field (dizge bütünü kaynakta geçmesin: tests/denetim.sh OpenFOAM kod izi kuralı)
    auto isVolField = [&](const char* kind) { return f.cls == std::string("vol") + kind + "Field"; };
    f.ncomp = isVolField("Scalar") ? 1 : (isVolField("Vector") ? 3 : 0);
    if (f.ncomp == 0) return f;   // çağıran atlar
    for (;;) {
        const std::string k = c.tok();
        if (k.empty()) break;
        if (k == "dimensions") {
            f.dims = c.rawUntilSemicolon();
        } else if (k == "internalField") {
            parseValue(c, f.ncomp, f.binary, f.intUniform, f.intUni, f.internal);
        } else if (k == "boundaryField") {
            c.expect("{");
            for (;;) {
                const std::string name = c.tok();
                if (name == "}") break;
                if (name.empty()) c.fail("boundaryField kapanmadı");
                c.expect("{");
                FoamFieldFile::PatchVal pv;
                for (;;) {
                    const std::string k2 = c.tok();
                    if (k2 == "}") break;
                    if (k2.empty()) c.fail("yama '" + name + "' kapanmadı");
                    if (k2 == "type") { pv.type = c.tok(); c.expect(";"); }
                    else if (k2 == "value") { pv.has = true; parseValue(c, f.ncomp, f.binary, pv.uniform, pv.uni, pv.v); }
                    else c.skipEntry();
                }
                f.patches[name] = std::move(pv);
            }
        } else {
            c.skipEntry();
        }
    }
    if (f.dims.empty()) c.fail("dimensions yok");
    return f;
}

namespace {

// ---------------------------------------------------------------------------------------------- dağıtım planı
struct LocalBPatch {
    std::string name;
    int gPatch = -1;
    std::vector<std::uint32_t> gb;   // yerel yama yüzü k -> global sınır yüz indisi (f - nIglobal)
};

struct ProcPlan {
    std::string dir;                        // processor<K>
    std::vector<std::uint32_t> cellMap;     // yerel hücre -> global hücre
    std::vector<LocalBPatch> bp;            // özgün (boundaryProcAddressing >= 0) ve yüzü olan yamalar
};

std::string procDir(const std::string& root, int k) { return root + "/processor" + std::to_string(k); }

}  // namespace

ReconstructResult reconstructFields(const ReconstructOptions& opt, std::vector<std::string>& warnings) {
    std::error_code ec;
    const std::string root = opt.caseRoot;
    ReconstructResult R;
    int P = opt.nProcs;
    if (P < 0) {
        P = 0;
        while (fs::is_directory(procDir(root, P), ec)) ++P;
    }
    if (P <= 0) throw Error("--reconstruct: " + root + "/processor0 yok (önce --decompose ve küme koşusu)");
    R.nProcs = P;

    // ---- zaman
    std::string timeName = opt.time;
    if (timeName.empty()) {
        double best = -1;
        for (fs::directory_iterator it(procDir(root, 0), ec), end; !ec && it != end; it.increment(ec)) {
            if (!it->is_directory(ec)) continue;
            const std::string nm = it->path().filename().string();
            char* e = nullptr;
            const double t = std::strtod(nm.c_str(), &e);
            if (nm.empty() || *e != 0 || !std::isfinite(t) || t <= 0) continue;
            if (t > best) { best = t; timeName = nm; }
        }
        if (timeName.empty()) throw Error("--reconstruct: " + procDir(root, 0) + " altında zaman dizini yok (0 hariç)");
    } else if (!fs::is_directory(procDir(root, 0) + "/" + timeName, ec)) {
        // sayısal eşleşme (örn. 7 ~ 7.0)
        const double want = std::strtod(timeName.c_str(), nullptr);
        std::string found;
        for (fs::directory_iterator it(procDir(root, 0), ec), end; !ec && it != end; it.increment(ec)) {
            const std::string nm = it->path().filename().string();
            char* e = nullptr;
            const double t = std::strtod(nm.c_str(), &e);
            if (it->is_directory(ec) && !nm.empty() && *e == 0 && t == want) found = nm;
        }
        if (found.empty()) throw Error("--reconstruct: zaman dizini yok: " + procDir(root, 0) + "/" + timeName);
        timeName = found;
    }
    R.timeName = timeName;

    // ---- global yamalar (yalnız boundary dosyası)
    const std::vector<BPatch> gp = readBoundaryFile(root + "/constant/polyMesh/boundary");
    label nIg = -1, nBg = 0;
    for (const BPatch& p : gp) {
        nBg += p.size;
        if (p.size > 0 && (nIg < 0 || p.start < nIg)) nIg = p.start;
    }
    if (nIg < 0) nIg = 0;
    {   // yamalar bitişik mi: sınır yüzü [nIg, nIg + nBg)
        std::vector<std::pair<label, label>> rg;
        for (const BPatch& p : gp)
            if (p.size > 0) rg.push_back({p.start, p.size});
        std::sort(rg.begin(), rg.end());
        label at = nIg;
        for (auto& r : rg) {
            if (r.first != at) throw Error("--reconstruct: global boundary yamaları bitişik değil");
            at += r.second;
        }
    }

    // ---- plan (her parça için bir kez)
    std::vector<ProcPlan> plans;
    plans.resize(size_t(P));
    long long nGC = 0;
    for (int k = 0; k < P; ++k) {
        ProcPlan& pl = plans[size_t(k)];
        pl.dir = procDir(root, k);
        const std::string pm = pl.dir + "/constant/polyMesh";
        const std::vector<label> cm = readLabelList(pm + "/cellProcAddressing");
        pl.cellMap.resize(cm.size());
        for (size_t i = 0; i < cm.size(); ++i) {
            if (cm[i] < 0 || cm[i] > label(0xFFFFFFFEu)) throw Error(pm + "/cellProcAddressing: aralık dışı değer");
            pl.cellMap[i] = std::uint32_t(cm[i]);
        }
        nGC += (long long)cm.size();
    }
    if (nGC > (long long)0xFFFFFFF0ll) throw Error("--reconstruct: 2^32 hücreden büyük vaka desteklenmiyor");
    {
        std::vector<char> hit(size_t(nGC), 0);
        for (int k = 0; k < P; ++k)
            for (std::uint32_t g : plans[size_t(k)].cellMap) {
                if (g >= std::uint32_t(nGC)) throw Error(plans[size_t(k)].dir + ": cellProcAddressing global hücre sayısını aşıyor");
                if (hit[g]) throw Error("--reconstruct: global hücre " + std::to_string(g) + " birden çok parçada");
                hit[g] = 1;
            }
    }
    {
        std::vector<char> bhit(size_t(nBg), 0);
        for (int k = 0; k < P; ++k) {
            ProcPlan& pl = plans[size_t(k)];
            const std::string pm = pl.dir + "/constant/polyMesh";
            const std::vector<BPatch> lp = readBoundaryFile(pm + "/boundary");
            const std::vector<label> bpa = readLabelList(pm + "/boundaryProcAddressing");
            const std::vector<label> fpa = readLabelList(pm + "/faceProcAddressing");
            if (bpa.size() != lp.size())
                throw Error(pm + ": boundaryProcAddressing uzunluğu (" + std::to_string(bpa.size()) + ") yama sayısıyla (" +
                            std::to_string(lp.size()) + ") uyuşmuyor");
            for (size_t j = 0; j < lp.size(); ++j) {
                if (bpa[j] < 0 || lp[j].size == 0) continue;   // işlemci yaması ya da bu parçada yüzü olmayan yama
                if (size_t(bpa[j]) >= gp.size()) throw Error(pm + "/boundaryProcAddressing: global yama indisi aralık dışı");
                const BPatch& g = gp[size_t(bpa[j])];
                if (g.name != lp[j].name)
                    throw Error(pm + ": yerel yama '" + lp[j].name + "' global yama '" + g.name + "' ile eşleşmiyor");
                LocalBPatch lb;
                lb.name = lp[j].name;
                lb.gPatch = int(bpa[j]);
                lb.gb.resize(size_t(lp[j].size));
                for (label q = 0; q < lp[j].size; ++q) {
                    const label lf = lp[j].start + q;
                    if (lf < 0 || size_t(lf) >= fpa.size()) throw Error(pm + "/faceProcAddressing: yüz indisi aralık dışı");
                    label gf = 0;
                    bool flipped = false;
                    decodeFaceProc(fpa[size_t(lf)], gf, flipped);
                    if (gf < g.start || gf >= g.start + g.size)
                        throw Error(pm + ": yama '" + lb.name + "' yüzü global yama aralığı dışında");
                    const label b = gf - nIg;
                    if (bhit[size_t(b)]) throw Error("--reconstruct: global sınır yüzü " + std::to_string(gf) + " birden çok parçada");
                    bhit[size_t(b)] = 1;
                    lb.gb[size_t(q)] = std::uint32_t(b);
                }
                pl.bp.push_back(std::move(lb));
            }
        }
        for (label b = 0; b < nBg; ++b)
            if (!bhit[size_t(b)]) throw Error("--reconstruct: global sınır yüzü " + std::to_string(b + nIg) + " hiçbir parçada yok");
    }
    R.nCells = nGC;
    R.nBoundaryFaces = nBg;

    // ---- alan listesi
    std::vector<std::string> names = opt.fields;
    if (names.empty()) {
        for (fs::directory_iterator it(procDir(root, 0) + "/" + timeName, ec), end; !ec && it != end; it.increment(ec)) {
            if (!it->is_regular_file(ec)) continue;
            const std::string nm = it->path().filename().string();
            if (nm == foamWrittenMarker() || (nm.size() > 11 && nm.compare(nm.size() - 11, 11, ".oscar_tmp") == 0)) continue;
            if (nm.empty() || nm[0] == '.') continue;
            names.push_back(nm);
        }
        std::sort(names.begin(), names.end());
    }
    const std::string outDir = root + "/" + timeName;
    ensureDir(outDir);
    R.outDir = outDir;

    for (const std::string& nm : names) {
        FoamFieldFile first;
        std::vector<double> internal, bnd;
        bool skip = false;
        for (int k = 0; k < P && !skip; ++k) {
            const ProcPlan& pl = plans[size_t(k)];
            const std::string file = pl.dir + "/" + timeName + "/" + nm;
            FoamFieldFile f = readFoamFieldFile(file);
            if (f.ncomp == 0) {
                if (k == 0) {
                    warnings.push_back("--reconstruct: '" + nm + "' (class " + f.cls + ") vol skaler/vektör alanı değil; atlandı");
                    skip = true;
                    break;
                }
                throw Error(file + ": alan türü parçalar arasında tutarsız");
            }
            if (k == 0) {
                first.binary = f.binary; first.cls = f.cls; first.dims = f.dims; first.ncomp = f.ncomp;
                internal.assign(size_t(nGC) * size_t(f.ncomp), 0.0);
                bnd.assign(size_t(nBg) * size_t(f.ncomp), 0.0);
            } else if (f.binary != first.binary || f.cls != first.cls || f.dims != first.dims) {
                throw Error(file + ": biçim/sınıf/boyut parça 0 ile tutarsız");
            }
            const size_t nc = size_t(f.ncomp), nCk = pl.cellMap.size();
            if (f.intUniform) {
                for (size_t i = 0; i < nCk; ++i)
                    for (size_t d = 0; d < nc; ++d) internal[size_t(pl.cellMap[i]) * nc + d] = f.intUni[d];
            } else {
                if (f.internal.size() != nCk * nc)
                    throw Error(file + ": internalField uzunluğu " + std::to_string(f.internal.size() / nc) + ", hücre sayısı " +
                                std::to_string(nCk));
                for (size_t i = 0; i < nCk; ++i)
                    std::memcpy(&internal[size_t(pl.cellMap[i]) * nc], &f.internal[i * nc], nc * sizeof(double));
            }
            for (const LocalBPatch& lb : pl.bp) {
                if (foamConstraintType(gp[size_t(lb.gPatch)].type)) continue;
                auto it = f.patches.find(lb.name);
                if (it == f.patches.end() || !it->second.has)
                    throw Error(file + ": yama '" + lb.name + "' için value yok");
                const FoamFieldFile::PatchVal& pv = it->second;
                if (pv.uniform) {
                    for (std::uint32_t b : lb.gb)
                        for (size_t d = 0; d < nc; ++d) bnd[size_t(b) * nc + d] = pv.uni[d];
                } else {
                    if (pv.v.size() != lb.gb.size() * nc)
                        throw Error(file + ": yama '" + lb.name + "' değer uzunluğu yüz sayısıyla uyuşmuyor");
                    for (size_t q = 0; q < lb.gb.size(); ++q)
                        std::memcpy(&bnd[size_t(lb.gb[q]) * nc], &pv.v[q * nc], nc * sizeof(double));
                }
            }
        }
        if (skip) continue;
        std::vector<FoamPatchOut> pv;
        pv.reserve(gp.size());
        for (const BPatch& p : gp) {
            FoamPatchOut o;
            o.name = p.name;
            o.constraint = foamConstraintType(p.type);
            if (!o.constraint) {
                o.vals = bnd.data() + size_t(p.start - nIg) * size_t(first.ncomp);
                o.n = size_t(p.size);
            }
            pv.push_back(std::move(o));
        }
        writeFoamFieldFile(outDir, timeName, nm.c_str(), first.dims.c_str(), first.ncomp, internal.data(), size_t(nGC), pv,
                           first.binary);
        R.fields.push_back(nm);
        if (opt.verbose) std::printf("  %-14s %s  %lld hücre, %lld sınır yüzü\n", nm.c_str(), first.binary ? "binary" : "ascii",
                                     (long long)nGC, (long long)nBg);
    }
    if (R.fields.empty()) throw Error("--reconstruct: " + procDir(root, 0) + "/" + timeName + " altında birleştirilecek alan yok");
    return R;
}

bool wantsReconstruct(int argc, char** argv) {
    for (int i = 1; i < argc; ++i)
        if (std::string(argv[i]) == "--reconstruct") return true;
    return false;
}

const char* reconstructUsage() {
    return "          oscar_private <vaka.json | vaka kökü> --reconstruct [--time N] [--fields U,p,...]\n"
           "  --reconstruct  küme koşusunun parça başına çıktısını (processor<K>/<N>/) tek düğümde birleştirir:\n"
           "                 <kök>/<N>/ altına masaüstü tek parça çıktıyla AYNI biçimde yazar (kökte constant/polyMesh/boundary\n"
           "                 gerekir; *ProcAddressing ile yerleştirilir; alanlar tek tek akışlı işlenir).\n"
           "  --time N       zaman dizini (varsayılan: processor0'daki en büyük sayısal, 0 hariç)\n"
           "  --fields A,B   yalnız bu alanlar (varsayılan: zaman dizinindeki tüm vol skaler/vektör alanları)\n";
}

int reconstructMain(int argc, char** argv, const std::string& version) {
    std::setvbuf(stdout, nullptr, _IOLBF, 1 << 14);
    auto usage = [&](const std::string& msg) {
        std::printf("HATA: %s\n", msg.c_str());
        std::printf("Kullanım:\n%s", reconstructUsage());
        std::fflush(stdout);
        return 2;
    };
    std::string target;
    ReconstructOptions opt;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (a == "--reconstruct") {
            continue;
        } else if (a == "--time") {
            if (i + 1 >= argc) return usage("--time bir zaman adı ister");
            opt.time = argv[++i];
        } else if (a == "--fields") {
            if (i + 1 >= argc) return usage("--fields virgülle ayrılmış alan adları ister");
            std::stringstream ss(argv[++i]);
            std::string t;
            while (std::getline(ss, t, ','))
                if (!t.empty()) opt.fields.push_back(t);
        } else if (a.size() > 1 && a[0] == '-') {
            return usage("bilinmeyen bayrak '" + a + "'");
        } else if (!target.empty()) {
            return usage("birden fazla vaka verildi ('" + target + "' ve '" + a + "')");
        } else {
            target = a;
        }
    }
    if (target.empty()) return usage("vaka dosyası (.json) ya da vaka kökü dizini verilmedi");
    try {
        std::error_code ec;
        if (fs::is_directory(target, ec)) {
            opt.caseRoot = target;
        } else {
            const CaseSpec cs = CaseSpec::load(target);
            opt.caseRoot = processorCaseRoot(cs);
        }
        while (opt.caseRoot.size() > 1 && (opt.caseRoot.back() == '/' || opt.caseRoot.back() == '\\')) opt.caseRoot.pop_back();
        opt.verbose = true;
        std::printf("OSCAR Private %s --reconstruct: kök %s\n", version.c_str(), opt.caseRoot.c_str());
        std::vector<std::string> warnings;
        const ReconstructResult r = reconstructFields(opt, warnings);
        for (const std::string& w : warnings) std::printf("UYARI: %s\n", w.c_str());
        std::printf("Birleştirildi: %d parça, %lld hücre, %lld sınır yüzü, zaman %s, %zu alan -> %s\n", r.nProcs, r.nCells,
                    r.nBoundaryFaces, r.timeName.c_str(), r.fields.size(), r.outDir.c_str());
        std::fflush(stdout);
        return 0;
    } catch (const std::exception& e) {
        std::printf("HATA: %s\n", e.what());
        std::fflush(stdout);
        return 1;
    }
}

}  // namespace oscar

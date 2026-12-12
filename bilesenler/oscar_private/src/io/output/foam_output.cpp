// OSCAR Private — OpenFOAM biçiminde alan çıktısı (İP-F1). Özgün kod; dosya biçimi:
//   FoamFile başlığı (version/format/[arch]/class/location/object), dimensions, internalField nonuniform List<T>,
//   boundaryField (yama sırası ve adları polyMesh/boundary ile aynı).
// ascii: sayılar 15 anlamlı basamakla. binary: liste "N\n(" + ham küçük-endian double baytları + ")".
#include "io/output/foam_output.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>
#else
#include <sys/stat.h>
#endif

#include "io/output/output.hpp"
#include "parallel/context/parctx.hpp"

namespace oscar {

namespace {

bool isAbsPath(const std::string& p) {
    return !p.empty() && (p[0] == '/' || p[0] == '\\' || (p.size() > 1 && p[1] == ':'));
}

#ifdef _WIN32
bool isDir(const std::string& p) {
    const DWORD a = GetFileAttributesA(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && (a & FILE_ATTRIBUTE_DIRECTORY);
}

bool isFile(const std::string& p) {
    const DWORD a = GetFileAttributesA(p.c_str());
    return a != INVALID_FILE_ATTRIBUTES && !(a & FILE_ATTRIBUTE_DIRECTORY);
}
#else
bool isDir(const std::string& p) {
    struct stat st;
    return ::stat(p.c_str(), &st) == 0 && S_ISDIR(st.st_mode);
}

bool isFile(const std::string& p) {
    struct stat st;
    return ::stat(p.c_str(), &st) == 0 && S_ISREG(st.st_mode);
}
#endif

std::string stripSep(std::string p) {
    while (p.size() > 1 && (p.back() == '/' || p.back() == '\\') && !(p.size() == 3 && p[1] == ':')) p.pop_back();
    return p;
}

std::string parentOf(const std::string& p0) {
    const std::string p = stripSep(p0);
    const size_t s = p.find_last_of("/\\");
    if (s == std::string::npos) return p == "." || p == ".." ? p + "/.." : ".";
    if (s == 0) return p.substr(0, 1);
    return p.substr(0, s);
}

std::string baseOf(const std::string& p0) {
    const std::string p = stripSep(p0);
    const size_t s = p.find_last_of("/\\");
    return s == std::string::npos ? p : p.substr(s + 1);
}

// ---------------------------------------------------------------------------------------------- yazıcı
// Akışlı yazıcı: bayt düzeni (İP-F1'den beri DEĞİŞMEDİ) tek yerde; geçici dosyaya tamponlu yazar, bitince yeniden adlandırır.
class FoamWriter {
public:
    FoamWriter(const std::string& file, bool binary) : bin_(binary), file_(file), tmp_(file + ".oscar_tmp") {
        out_.open(tmp_, std::ios::binary | std::ios::trunc);
        if (!out_) throw Error("yazılamadı: " + tmp_);
        o_.reserve(kFlush + (1u << 16));
    }
    ~FoamWriter() {
        if (!done_) {
            if (out_.is_open()) out_.close();
            std::remove(tmp_.c_str());
        }
    }
    FoamWriter(const FoamWriter&) = delete;
    FoamWriter& operator=(const FoamWriter&) = delete;

    void header(const char* cls, const std::string& location, const char* object) {
        o_ += "/*--------------------------------*- C++ -*----------------------------------*\\\n"
              "  OSCAR Private (TEI MTAG) - OpenFOAM format field file\n"
              "\\*---------------------------------------------------------------------------*/\n"
              "FoamFile\n{\n    version     2.0;\n";
        o_ += bin_ ? "    format      binary;\n    arch        \"LSB;label=32;scalar=64\";\n"
                   : "    format      ascii;\n";
        o_ += std::string("    class       ") + cls + ";\n";
        o_ += "    location    \"" + location + "\";\n";
        o_ += std::string("    object      ") + object + ";\n}\n";
        o_ += "// * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * * //\n\n";
    }
    void raw(const std::string& s) { o_ += s; maybeFlush(); }

    // "nonuniform List<scalar> N (...)" (anahtar sözcükten sonra) + ";\n"
    void list(const double* v, size_t n, int ncomp) {
        o_ += ncomp == 1 ? "nonuniform List<scalar> " : "nonuniform List<vector> ";
        if (n == 0) {   // boş liste her iki biçimde de "0()" (OpenFOAM ikili okuyucusu da kabul eder)
            o_ += "0()";
        } else if (bin_) {
            o_ += "\n" + std::to_string(n) + "\n(";
            const size_t nb = n * size_t(ncomp) * sizeof(double);
            flush();
            // ana makine küçük-endian (x86-64) varsayılır: başlıkta LSB
            out_.write(reinterpret_cast<const char*>(v), std::streamsize(nb));
            o_ += ")";
        } else {
            o_ += "\n" + std::to_string(n) + "\n(\n";
            char buf[96];
            for (size_t i = 0; i < n; ++i) {
                int k;
                if (ncomp == 1)
                    k = std::snprintf(buf, sizeof buf, "%.15g\n", v[i]);
                else
                    k = std::snprintf(buf, sizeof buf, "(%.15g %.15g %.15g)\n", v[3 * i], v[3 * i + 1], v[3 * i + 2]);
                o_.append(buf, size_t(std::max(k, 0)));
                if (o_.size() >= kFlush) flush();
            }
            o_ += ")";
        }
        o_ += ";\n";
        maybeFlush();
    }
    // bitir: tamponu boşalt, kapat, atomik yeniden adlandır
    void commit() {
        flush();
        out_.flush();
        if (!out_) {
            out_.close();
            throw Error("yazılamadı (disk dolu olabilir): " + tmp_);
        }
        out_.close();
#ifdef _WIN32
        const bool ok = MoveFileExA(tmp_.c_str(), file_.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0;
#else
        const bool ok = std::rename(tmp_.c_str(), file_.c_str()) == 0;
#endif
        if (!ok) throw Error("yeniden adlandırılamadı: " + tmp_ + " -> " + file_);
        done_ = true;
    }

private:
    static constexpr size_t kFlush = size_t(4) << 20;
    void maybeFlush() {
        if (o_.size() >= kFlush) flush();
    }
    void flush() {
        if (!o_.empty()) out_.write(o_.data(), std::streamsize(o_.size()));
        o_.clear();
    }
    bool bin_;
    std::string file_, tmp_, o_;
    std::ofstream out_;
    bool done_ = false;
};

void atomicWriteString(const std::string& file, const std::string& data) {
    const std::string tmp = file + ".oscar_tmp";
    {
        std::ofstream o(tmp, std::ios::binary | std::ios::trunc);
        if (!o) throw Error("yazılamadı: " + tmp);
        o.write(data.data(), std::streamsize(data.size()));
        o.flush();
        if (!o) {
            o.close();
            std::remove(tmp.c_str());
            throw Error("yazılamadı (disk dolu olabilir): " + tmp);
        }
    }
#ifdef _WIN32
    const bool ok = MoveFileExA(tmp.c_str(), file.c_str(), MOVEFILE_REPLACE_EXISTING | MOVEFILE_WRITE_THROUGH) != 0;
#else
    const bool ok = std::rename(tmp.c_str(), file.c_str()) == 0;
#endif
    if (!ok) {
        std::remove(tmp.c_str());
        throw Error("yeniden adlandırılamadı: " + tmp + " -> " + file);
    }
}

void putVec(std::vector<double>& a, size_t i, const Vec3& v) {
    a[3 * i] = v.x; a[3 * i + 1] = v.y; a[3 * i + 2] = v.z;
}

struct FieldDef {
    const char* name;
    const char* dims;
    int ncomp;
    std::vector<double> cell;   // nCells * ncomp
    std::vector<double> bnd;    // nBoundaryFaces * ncomp (yama sırasıyla, sınır yüz indisi f - nI)
};

// yerel (seri ya da alt ağ) ağ için alan listesi; nPhys: fiziksel sınır yüzü sonu ([nI, nPhys) yüzleri; seride nFaces)
std::vector<FieldDef> buildFields(const Solver& s, const CaseSpec& cs, label nPhys, int nOrig) {
    const Mesh& m = s.mesh();
    const size_t nC = size_t(m.nCells);
    const label nI = m.nInternalFaces(), nF = m.nFaces();
    const size_t nB = size_t(nF - nI);
    const scalar rho = cs.fluid.rho, mu = cs.fluid.mu;
    const bool turb = cs.flow && s.turbulent();
    auto isWallFace = [&](label f) {
        const label pi = m.patchOfFace(f);
        return pi >= 0 && pi < nOrig && cs.boundaries[size_t(pi)].flow == FlowBc::Wall;
    };

    std::vector<FieldDef> fields;
    if (cs.flow) {
        FieldDef U{"U", "[0 1 -1 0 0 0 0]", 3, std::vector<double>(3 * nC), std::vector<double>(3 * nB)};
        for (size_t c = 0; c < nC; ++c) putVec(U.cell, c, s.U[c]);
        for (size_t b = 0; b < nB; ++b) putVec(U.bnd, b, s.Ub[b]);
        fields.push_back(std::move(U));

        const bool absP = cs.foam.absolutePressure;
        const scalar sc = absP ? 1.0 : 1.0 / rho, add = absP ? cs.foam.operatingPressure : 0.0;
        FieldDef p{"p", absP ? "[1 -1 -2 0 0 0 0]" : "[0 2 -2 0 0 0 0]", 1, std::vector<double>(nC), std::vector<double>(nB)};
        for (size_t c = 0; c < nC; ++c) p.cell[c] = s.p[c] * sc + add;
        for (size_t b = 0; b < nB; ++b) p.bnd[b] = s.pb[b] * sc + add;
        fields.push_back(std::move(p));
    }
    if (turb) {
        FieldDef k{"k", "[0 2 -2 0 0 0 0]", 1, std::vector<double>(s.k.begin(), s.k.end()),
                   std::vector<double>(s.kb.begin(), s.kb.end())};
        FieldDef om{"omega", "[0 0 -1 0 0 0 0]", 1, std::vector<double>(s.omega.begin(), s.omega.end()),
                    std::vector<double>(s.omegab.begin(), s.omegab.end())};
        FieldDef nut{"nut", "[0 2 -1 0 0 0 0]", 1, std::vector<double>(nC), std::vector<double>(nB)};
        for (size_t c = 0; c < nC; ++c) nut.cell[c] = s.mut[c] / rho;
        for (size_t b = 0; b < nB; ++b) nut.bnd[b] = s.mutb[b] / rho;
        fields.push_back(std::move(k));
        fields.push_back(std::move(om));
        fields.push_back(std::move(nut));
    }
    if (cs.energy) {
        FieldDef T{"T", "[0 0 0 1 0 0 0]", 1, std::vector<double>(s.T.begin(), s.T.end()),
                   std::vector<double>(s.Tb.begin(), s.Tb.end())};
        fields.push_back(std::move(T));
    }
    if (cs.flow) {
        // y+: türbülanslıda duvar fonksiyonunun y+'sı; laminerde duvar kayma gerilmesinden y+ = y u_tau / nu
        FieldDef yp{"yPlus", "[0 0 0 0 0 0 0]", 1, std::vector<double>(nC, 0.0), std::vector<double>(nB, 0.0)};
        for (label f = nI; f < nPhys; ++f) {
            if (!isWallFace(f)) continue;
            const size_t b = size_t(f - nI);
            if (turb) {
                yp.bnd[b] = s.yPlusb[b];
            } else {
                const Vec3 n = m.Sf[f] / std::max(m.magSf[f], VSMALL);
                Vec3 du = s.U[size_t(m.owner[f])] - s.Ub[b];
                du -= dot(du, n) * n;
                const scalar y = m.wallDist[f];
                const scalar tau = mu * mag(du) / std::max(y, VSMALL);
                yp.bnd[b] = y * std::sqrt(tau / rho) * rho / mu;
            }
        }
        fields.push_back(std::move(yp));
    }
    if (cs.energy) {
        // duvardan akışkana ısı akısı [W/m2]; duvar dışı yamalarda ve iç alanda 0
        FieldDef q{"wallHeatFlux", "[1 0 -3 0 0 0 0]", 1, std::vector<double>(nC, 0.0), std::vector<double>(nB, 0.0)};
        for (label f = nI; f < nPhys; ++f)
            if (isWallFace(f)) q.bnd[size_t(f - nI)] = s.qWall[size_t(f - nI)];
        fields.push_back(std::move(q));
    }
    return fields;
}

}  // namespace

const char* foamConstraintType(const std::string& t) {
    if (t == "empty") return "empty";
    if (t == "symmetry") return "symmetry";
    if (t == "symmetryPlane") return "symmetryPlane";
    if (t == "wedge") return "wedge";
    return nullptr;
}

void writeFoamFieldFile(const std::string& timeDir, const std::string& timeName, const char* fieldName, const char* dims,
                        int ncomp, const double* internal, size_t nCells, const std::vector<FoamPatchOut>& patches,
                        bool binary) {
    FoamWriter w(timeDir + "/" + fieldName, binary);
    w.header(ncomp == 1 ? "volScalarField" : "volVectorField", timeName, fieldName);
    w.raw(std::string("dimensions      ") + dims + ";\n\n");
    w.raw("internalField   ");
    w.list(internal, nCells, ncomp);
    w.raw("\nboundaryField\n{\n");
    for (const FoamPatchOut& p : patches) {
        w.raw("    " + p.name + "\n    {\n");
        if (p.constraint) {
            w.raw(std::string("        type            ") + p.constraint + ";\n");
        } else if (p.processor) {
            w.raw("        type            processor;\n        value           ");
            w.list(p.vals, p.n, ncomp);
        } else {
            w.raw("        type            calculated;\n        value           ");
            w.list(p.vals, p.n, ncomp);
        }
        w.raw("    }\n");
    }
    w.raw("}\n\n\n// ************************************************************************* //\n");
    w.commit();
}

namespace {

void writeField(const Mesh& m, const FieldDef& fd, const std::string& timeDir, const std::string& timeName,
                bool binary) {
    const label nI = m.nInternalFaces();
    std::vector<FoamPatchOut> pv;
    pv.reserve(m.patches.size());
    for (const Patch& p : m.patches) {
        FoamPatchOut o;
        o.name = p.name;
        o.constraint = foamConstraintType(p.type);
        if (!o.constraint) {
            o.vals = fd.bnd.data() + size_t(p.start - nI) * size_t(fd.ncomp);
            o.n = size_t(p.size);
        }
        pv.push_back(std::move(o));
    }
    writeFoamFieldFile(timeDir, timeName, fd.name, fd.dims, fd.ncomp, fd.cell.data(), size_t(m.nCells), pv, binary);
}

void writeMarker(const std::string& timeDir, const std::vector<FieldDef>& fields) {
    std::string t;
    for (const FieldDef& fd : fields) t += std::string(fd.name) + "\n";
    atomicWriteString(timeDir + "/" + foamWrittenMarker(), t);
}

}  // namespace

std::vector<std::string> pruneFoamTimes(const std::string& parent, int keep) {
    std::vector<std::string> removed;
    if (keep <= 0) return removed;
    namespace fs = std::filesystem;
    std::error_code ec;
    struct T { double t; std::string name; };
    std::vector<T> times;
    for (fs::directory_iterator it(parent, ec), end; !ec && it != end; it.increment(ec)) {
        if (!it->is_directory(ec)) continue;
        const std::string nm = it->path().filename().string();
        char* e = nullptr;
        const double t = std::strtod(nm.c_str(), &e);
        if (nm.empty() || !e || *e != 0 || !std::isfinite(t)) continue;
        if (!fs::is_regular_file(it->path() / foamWrittenMarker(), ec)) continue;
        times.push_back({t, nm});
    }
    std::sort(times.begin(), times.end(), [](const T& a, const T& b) { return a.t > b.t; });
    for (size_t i = size_t(keep); i < times.size(); ++i) {
        const fs::path d = fs::path(parent) / times[i].name;
        std::ifstream in((d / foamWrittenMarker()).string());
        std::string line;
        while (std::getline(in, line)) {
            while (!line.empty() && (line.back() == '\r' || line.back() == ' ')) line.pop_back();
            // yalnız düz dosya adları (yol ayracı içeren satır yok sayılır: marker bozuksa dışarı çıkılmaz)
            if (line.empty() || line.find_first_of("/\\") != std::string::npos || line == "." || line == "..") continue;
            fs::remove(d / line, ec);
        }
        in.close();
        fs::remove(d / foamWrittenMarker(), ec);
        fs::remove(d, ec);   // yalnız boşsa kalkar (içinde başka dosya varsa kalır)
        removed.push_back(times[i].name);
    }
    return removed;
}

std::string foamCaseRoot(const CaseSpec& cs) {
    if (!cs.foam.caseDir.empty()) return stripSep(cs.foam.caseDir);
    const Json& mj = cs.raw["mesh"];
    if (mj.str("type", "polyMesh") != "polyMesh") return "";
    std::string p = mj.str("path", "constant/polyMesh");
    if (!isAbsPath(p)) p = cs.caseDir + "/" + p;
    p = stripSep(p);
    if (isFile(p + "/constant/polyMesh/boundary")) return p;           // vaka kökü verilmiş
    if (baseOf(p) == "polyMesh") return parentOf(parentOf(p));          // …/constant/polyMesh
    if (isFile(p + "/polyMesh/boundary")) return parentOf(p);           // …/constant
    return parentOf(parentOf(p));
}

std::string processorCaseRoot(const CaseSpec& cs) {
    const std::string r = foamCaseRoot(cs);
    return r.empty() ? stripSep(cs.caseDir) : r;
}

std::string writeFoamFields(const Solver& s, const CaseSpec& cs, std::vector<std::string>& warnings) {
    if (s.parContext() && s.parContext()->parallel()) return writeFoamFieldsParallel(s, cs, warnings);
    const std::string root = foamCaseRoot(cs);
    if (root.empty()) {
        warnings.push_back("output.foam: vaka kökü çözülemedi (kutu ağı için output.foam.case_dir verin); "
                           "OpenFOAM biçiminde alanlar yazılmadı");
        return "";
    }
    if (!isDir(root + "/0")) {
        warnings.push_back("output.foam: vaka kökünde 0/ dizini yok (" + root + "); OpenFOAM biçiminde alanlar yazılmadı");
        return "";
    }
    const int N = s.iterationsDone();
    if (N <= 0) {
        warnings.push_back("output.foam: iterasyon yapılmadı; 0/ dizinine yazılmaz, alanlar yazılmadı");
        return "";
    }
    const std::string timeName = std::to_string(N);
    const std::string timeDir = root + "/" + timeName;
    ensureDir(timeDir);
    if (!isDir(timeDir)) throw Error("output.foam: zaman dizini oluşturulamadı: " + timeDir);

    const Mesh& m = s.mesh();
    const std::vector<FieldDef> fields = buildFields(s, cs, m.nFaces(), int(cs.boundaries.size()));
    for (const FieldDef& fd : fields) writeField(m, fd, timeDir, timeName, cs.foam.binary);
    if (cs.foam.keep > 0) {
        writeMarker(timeDir, fields);
        pruneFoamTimes(root, cs.foam.keep);
    }
    return timeDir;
}

std::string writeFoamFieldsParallel(const Solver& s, const CaseSpec& cs, std::vector<std::string>& warnings) {
    ParContext* X = s.parContext();
    if (!X) return writeFoamFields(s, cs, warnings);   // seri: tek parça yazım
    const int rank = X->rank();
    const std::string root = processorCaseRoot(cs);   // tüm rank'larda aynı (vaka dosyası/case_dir)
    const int N = s.iterationsDone();                 // tüm rank'larda aynı
    const bool master = X->master();
    if (N <= 0) {
        if (master) warnings.push_back("output.foam: iterasyon yapılmadı; alanlar yazılmadı");
        return "";
    }
    // processor<K> dizini her rank'ta var mı (toplu karar; kimse tek başına yazmayı bırakmaz)
    const std::string pdir = processorDir(root, rank);
    const scalar haveDir = X->gMin(isDir(pdir) ? 1.0 : 0.0);
    if (haveDir < 0.5) {
        if (master)
            warnings.push_back("output.foam: " + root + "/processor<K> dizinleri eksik (önce --decompose); "
                               "OpenFOAM biçiminde alanlar yazılmadı");
        return "";
    }
    if (master && !cs.foam.binary && X->nGlobalCells() >= 1000000)
        warnings.push_back("output.foam: kümede output.foam.format=\"binary\" önerilir (ascii " +
                           std::to_string(X->nGlobalCells()) + " hücrede çok yavaş/büyüktür)");

    const std::string timeName = std::to_string(N);
    const std::string timeDir = pdir + "/" + timeName;
    std::string err;
    std::string result;
    std::vector<FieldDef> fields;
    try {
        const label nPhys = X->nPhysFaces();
        const int nOrig = X->nOrigPatches();
        fields = buildFields(s, cs, nPhys, nOrig);
    } catch (const std::exception& e) {
        err = e.what();
    }
    // TOPLU: işlemci yaması yüz değerleri için hücre değerlerinin halo'su (tüm alanlar tek iletide; hata olsa da katılınır)
    const size_t nF = fields.size();
    std::vector<std::vector<double>> haloS(nF);
    std::vector<std::vector<Vec3>> cellV(nF), haloV(nF);
    {
        HaloPack hp(*X, partag::kOutput);
        for (size_t i = 0; i < nF; ++i) {
            if (fields[i].ncomp == 1) {
                hp.add(fields[i].cell, haloS[i]);
            } else {
                const size_t nc = fields[i].cell.size() / 3;
                cellV[i].resize(nc);
                for (size_t c = 0; c < nc; ++c)
                    cellV[i][c] = Vec3(fields[i].cell[3 * c], fields[i].cell[3 * c + 1], fields[i].cell[3 * c + 2]);
                hp.add(cellV[i], haloV[i]);
            }
        }
        if (nF) hp.exchange();
    }
    if (err.empty()) {
        try {
            ensureDir(timeDir);
            if (!isDir(timeDir)) throw Error("output.foam: zaman dizini oluşturulamadı: " + timeDir);
            const Mesh& m = s.mesh();
            const label nPhys = X->nPhysFaces(), nI = m.nInternalFaces();
            const int nOrig = X->nOrigPatches();
            for (size_t i = 0; i < nF; ++i) {
                const FieldDef& fd = fields[i];
                const int nc = fd.ncomp;
                // işlemci yaması yüz değeri (OpenFOAM processorFvPatchField::evaluate ile aynı tanım): global yönde
                // w * sahip + (1 - w) * komşu; iki rank da AYNI bitleri bulur
                std::vector<std::vector<double>> procVals;
                for (size_t pi = size_t(nOrig); pi < m.patches.size(); ++pi) {
                    const Patch& p = m.patches[pi];
                    std::vector<double> v(size_t(p.size) * size_t(nc));
                    for (label k = 0; k < p.size; ++k) {
                        const label pf = p.start + k - nPhys;
                        const ProcFaceGeom& g = X->procGeom(pf);
                        const size_t c = size_t(X->procFaceCell()[size_t(pf)]);
                        for (int d = 0; d < nc; ++d) {
                            const double loc = fd.cell[c * size_t(nc) + size_t(d)];
                            const double nb = nc == 1 ? haloS[i][size_t(pf)] : haloV[i][size_t(pf)][d];
                            const double own = g.sign > 0 ? loc : nb, ngb = g.sign > 0 ? nb : loc;
                            v[size_t(k) * size_t(nc) + size_t(d)] = g.w * own + (1.0 - g.w) * ngb;
                        }
                    }
                    procVals.push_back(std::move(v));
                }
                std::vector<FoamPatchOut> pv;
                pv.reserve(m.patches.size());
                for (size_t pi = 0; pi < m.patches.size(); ++pi) {
                    const Patch& p = m.patches[pi];
                    FoamPatchOut o;
                    o.name = p.name;
                    o.n = size_t(p.size);
                    if (int(pi) < nOrig) {
                        o.constraint = foamConstraintType(p.type);
                        if (!o.constraint) o.vals = fd.bnd.data() + size_t(p.start - nI) * size_t(nc);
                    } else {
                        o.processor = true;
                        o.vals = procVals[pi - size_t(nOrig)].data();
                    }
                    pv.push_back(std::move(o));
                }
                writeFoamFieldFile(timeDir, timeName, fd.name, fd.dims, nc, fd.cell.data(), size_t(m.nCells), pv,
                                   cs.foam.binary);
            }
            if (cs.foam.keep > 0) {
                writeMarker(timeDir, fields);
                pruneFoamTimes(pdir, cs.foam.keep);
            }
            result = timeDir;
        } catch (const std::exception& e) {
            err = e.what();
        }
    }
    const scalar anyFail = X->gMax(err.empty() ? 0.0 : 1.0);
    if (anyFail > 0.5) {
        if (!err.empty()) throw Error("output.foam (rank " + std::to_string(rank) + "): " + err);
        throw Error("output.foam: başka bir rank'ta yazım hatası");
    }
    return result;
}

}  // namespace oscar

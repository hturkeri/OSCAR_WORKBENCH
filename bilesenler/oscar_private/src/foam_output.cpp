// OSCAR Private — OpenFOAM biçiminde alan çıktısı (İP-F1). Özgün kod; dosya biçimi:
//   FoamFile başlığı (version/format/[arch]/class/location/object), dimensions, internalField nonuniform List<T>,
//   boundaryField (yama sırası ve adları polyMesh/boundary ile aynı).
// ascii: sayılar 15 anlamlı basamakla. binary: liste "N\n(" + ham küçük-endian double baytları + ")".
#include "foam_output.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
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

#include "output.hpp"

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
class FoamWriter {
public:
    explicit FoamWriter(bool binary) : bin_(binary) {}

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
    void raw(const std::string& s) { o_ += s; }

    // "nonuniform List<scalar> N (...)" (anahtar sözcükten sonra) + ";\n"
    void list(const double* v, size_t n, int ncomp) {
        o_ += ncomp == 1 ? "nonuniform List<scalar> " : "nonuniform List<vector> ";
        if (n == 0) {   // boş liste her iki biçimde de "0()" (OpenFOAM ikili okuyucusu da kabul eder)
            o_ += "0()";
        } else if (bin_) {
            o_ += "\n" + std::to_string(n) + "\n(";
            const size_t nb = n * size_t(ncomp) * sizeof(double);
            const size_t at = o_.size();
            o_.resize(at + nb);
            std::memcpy(&o_[at], v, nb);   // ana makine küçük-endian (x86-64) varsayılır: başlıkta LSB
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
            }
            o_ += ")";
        }
        o_ += ";\n";
    }
    const std::string& str() const { return o_; }

private:
    bool bin_;
    std::string o_;
};

// geçici dosya + yeniden adlandırma
void atomicWrite(const std::string& file, const std::string& data) {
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

// yama alan tipi: polyMesh kısıt tipleri (empty, symmetry, symmetryPlane, wedge) değersiz yazılır; diğerleri
// calculated + gerçek yüz değerleri
const char* constraintType(const Patch& p) {
    if (p.type == "empty") return "empty";
    if (p.type == "symmetry") return "symmetry";
    if (p.type == "symmetryPlane") return "symmetryPlane";
    if (p.type == "wedge") return "wedge";
    return nullptr;
}

struct FieldDef {
    const char* name;
    const char* dims;
    int ncomp;
    std::vector<double> cell;   // nCells * ncomp
    std::vector<double> bnd;    // nBoundaryFaces * ncomp (yama sırasıyla, sınır yüz indisi f - nI)
};

void writeField(const Mesh& m, const FieldDef& fd, const std::string& timeDir, const std::string& timeName,
                bool binary) {
    FoamWriter w(binary);
    w.header(fd.ncomp == 1 ? "volScalarField" : "volVectorField", timeName, fd.name);
    w.raw(std::string("dimensions      ") + fd.dims + ";\n\n");
    w.raw("internalField   ");
    w.list(fd.cell.data(), size_t(m.nCells), fd.ncomp);
    w.raw("\nboundaryField\n{\n");
    const label nI = m.nInternalFaces();
    for (const Patch& p : m.patches) {
        w.raw("    " + p.name + "\n    {\n");
        if (const char* ct = constraintType(p)) {
            w.raw(std::string("        type            ") + ct + ";\n");
        } else {
            w.raw("        type            calculated;\n        value           ");
            const size_t off = size_t(p.start - nI) * size_t(fd.ncomp);
            w.list(fd.bnd.data() + off, size_t(p.size), fd.ncomp);
        }
        w.raw("    }\n");
    }
    w.raw("}\n\n\n// ************************************************************************* //\n");
    atomicWrite(timeDir + "/" + fd.name, w.str());
}

void putVec(std::vector<double>& a, size_t i, const Vec3& v) {
    a[3 * i] = v.x; a[3 * i + 1] = v.y; a[3 * i + 2] = v.z;
}

}  // namespace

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

std::string writeFoamFields(const Solver& s, const CaseSpec& cs, std::vector<std::string>& warnings) {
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
    const size_t nC = size_t(m.nCells);
    const label nI = m.nInternalFaces(), nF = m.nFaces();
    const size_t nB = size_t(nF - nI);
    const scalar rho = cs.fluid.rho, mu = cs.fluid.mu;
    const bool turb = cs.flow && s.turbulent();
    auto isWallFace = [&](label f) {
        const label pi = m.patchOfFace(f);
        return pi >= 0 && cs.boundaries[size_t(pi)].flow == FlowBc::Wall;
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
        for (label f = nI; f < nF; ++f) {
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
        for (label f = nI; f < nF; ++f)
            if (isWallFace(f)) q.bnd[size_t(f - nI)] = s.qWall[size_t(f - nI)];
        fields.push_back(std::move(q));
    }
    for (const FieldDef& fd : fields) writeField(m, fd, timeDir, timeName, cs.foam.binary);
    return timeDir;
}

}  // namespace oscar

// OSCAR Private — iterasyon başına rapor çıktısı (İP-F2). Özgün kod; dosya biçimi:
//   '#' ile başlayan başlık satırları; son başlık satırı "# Time<boşluk>\t<sütun>..."; veri satırı
//   "<iterasyon, 16 karaktere sola yaslı>\t<değer>..."; skaler "%.14e", vektör "(x y z)".
// Birimler ve işaret: phi yüz akısı dışarı doğru +; output.foam.pressure = kinematic ise phi hacimsel [m3/s] ve
// p kinematik [m2/s2] (p/ρ), absolute ise phi kütlesel [kg/s] ve p mutlak [Pa] (gösterge + operating_pressure).
// Kuvvet her iki kipte de N: basınç parçası gösterge basıncıyla (summary.json 'force' ile aynı tanım).
#include "foam_reports.hpp"

#include <algorithm>
#include <cmath>
#include <cstdio>

#include "foam_output.hpp"
#include "output.hpp"

namespace oscar {

namespace {

enum class Op {
    Area, AreaAverage, MassAverage, Sum, Integral, Min, Max, FacetAverage, Uniformity,   // yüzey
    VolAverage, VolIntegral, VolMassAverage, VolMin, VolMax,                             // hacim
    Force
};

Op opOf(const ReportSpec& r) {
    const std::string& o = r.operation;
    if (r.kind == "force") return Op::Force;
    if (r.kind == "volume") {
        if (o == "volume-integral") return Op::VolIntegral;
        if (o == "mass-weighted-average") return Op::VolMassAverage;
        if (o == "min") return Op::VolMin;
        if (o == "max") return Op::VolMax;
        return Op::VolAverage;
    }
    if (o == "area") return Op::Area;
    if (o == "mass-weighted-average") return Op::MassAverage;
    if (o == "mass-flow-rate" || o == "volume-flow-rate" || o == "sum") return Op::Sum;
    if (o == "integral") return Op::Integral;
    if (o == "min") return Op::Min;
    if (o == "max") return Op::Max;
    if (o == "facet-average") return Op::FacetAverage;
    if (o == "uniformity-index") return Op::Uniformity;
    return Op::AreaAverage;
}

// sütun başlığı (OpenFOAM işlem adı + "(alan)")
std::string columnOf(Op op, const std::string& f) {
    switch (op) {
        case Op::Area: return "area";
        case Op::AreaAverage: return "areaAverage(" + f + ")";
        case Op::MassAverage: return "weightedAverage(" + f + ")";
        case Op::Sum: return "sum(" + f + ")";
        case Op::Integral: return "areaIntegrate(" + f + ")";
        case Op::Min: case Op::VolMin: return "min(" + f + ")";
        case Op::Max: case Op::VolMax: return "max(" + f + ")";
        case Op::FacetAverage: return "average(" + f + ")";
        case Op::Uniformity: return "uniformity(" + f + ")";
        case Op::VolAverage: return "volAverage(" + f + ")";
        case Op::VolIntegral: return "volIntegrate(" + f + ")";
        case Op::VolMassAverage: return "weightedVolAverage(" + f + ")";
        case Op::Force: return "(total_x total_y total_z)\t(pressure_x pressure_y pressure_z)\t(viscous_x viscous_y viscous_z)";
    }
    return f;
}

std::string num(double v) {
    char b[48];
    std::snprintf(b, sizeof b, "%.14e", v);
    return b;
}

std::string vec(const Vec3& v) { return "(" + num(v.x) + " " + num(v.y) + " " + num(v.z) + ")"; }

// "# <anahtar 14 karaktere>: <değer>"
std::string headerLine(const std::string& key, const std::string& value) {
    std::string k = key;
    if (k.size() < 14) k.append(14 - k.size(), ' ');
    return "# " + k + ": " + value + "\n";
}

std::string timeCell(int it) {
    std::string t = std::to_string(it);
    if (t.size() < 16) t.append(16 - t.size(), ' ');
    return t;
}

// skaler ya da vektör değer
struct Val {
    double v[3] = {0, 0, 0};
    int n = 1;
};

}  // namespace

struct ReportWriter::Item {
    ReportSpec spec;
    Op op = Op::AreaAverage;
    std::vector<int> patches;   // ağ yama indisleri
    int ncomp = 1;
    std::ofstream out;
};

std::string reportsRoot(const CaseSpec& cs) {
    const std::string r = foamCaseRoot(cs);
    return r.empty() ? cs.outputDir : r;
}

void bindReports(CaseSpec& cs, const Mesh& m, std::vector<std::string>& warnings) {
    std::vector<ReportSpec> kept;
    for (ReportSpec r : cs.reports) {
        const std::string where = "output.reports '" + r.name + "'";
        std::vector<std::string> ok;
        for (const std::string& p : r.patches) {
            const int pi = m.patchIndex(p);
            if (pi < 0) {
                warnings.push_back(where + ": yama '" + p + "' ağda yok");
                continue;
            }
            if (r.kind == "force" && cs.boundaries[size_t(pi)].flow != FlowBc::Wall)
                warnings.push_back(where + ": yama '" + p + "' duvar değil; kuvvet katkısı 0 (summary.json 'force' tanımı)");
            ok.push_back(p);
        }
        if (r.kind != "volume" && ok.empty()) {
            warnings.push_back(where + ": geçerli yama yok; rapor yazılmayacak");
            continue;
        }
        r.patches = ok;
        kept.push_back(r);
    }
    cs.reports = kept;
}

ReportWriter::ReportWriter(const Solver& s, const CaseSpec& cs) : s_(s), cs_(cs) {
    dir_ = reportsRoot(cs) + "/postProcessing";
    const Mesh& m = s.mesh();
    for (const ReportSpec& r : cs.reports) {
        auto it = std::make_unique<Item>();
        it->spec = r;
        it->op = opOf(r);
        for (const std::string& p : r.patches) it->patches.push_back(m.patchIndex(p));
        it->ncomp = (r.field == "U" && it->op != Op::Uniformity) || it->op == Op::Force ? 3 : 1;
        const std::string d = dir_ + "/" + r.name + "/0";
        ensureDir(d);
        const char* fname = r.kind == "force" ? "force.dat" : (r.kind == "volume" ? "volFieldValue.dat" : "surfaceFieldValue.dat");
        const std::string file = d + "/" + fname;
        it->out.open(file, std::ios::out | std::ios::trunc | std::ios::binary);
        if (!it->out) throw Error("rapor dosyası açılamadı: " + file);
        std::string h;
        if (r.kind == "surface") {
            const Patch& pt = m.patches[size_t(it->patches[0])];
            scalar area = 0;
            for (label f = pt.start; f < pt.start + pt.size; ++f) area += m.magSf[f];
            h += "# Region type : patch " + pt.name + "\n";
            h += headerLine("Faces", std::to_string(pt.size));
            h += headerLine("Area", num(area));
            h += headerLine("Scale factor", num(1.0));
        } else if (r.kind == "volume") {
            scalar vol = 0;
            for (label c = 0; c < m.nCells; ++c) vol += m.V[size_t(c)];
            h += "# Region type : all\n";
            h += headerLine("Cells", std::to_string(m.nCells));
            h += headerLine("Volume", num(vol));
            h += headerLine("Scale factor", num(1.0));
        } else {
            std::string pl;
            for (const std::string& p : r.patches) pl += (pl.empty() ? "" : " ") + p;
            h += "# Force\n";
            h += headerLine("CofR", vec(Vec3()));
            h += headerLine("Patches", "(" + pl + ")");
            h += "#\n";
        }
        h += "# Time          \t" + columnOf(it->op, r.field) + "\n";
        it->out << h;
        it->out.flush();
        if (!it->out) throw Error("rapor dosyası yazılamadı: " + file);
        items_.push_back(std::move(it));
    }
}

ReportWriter::~ReportWriter() = default;

void ReportWriter::write(int iteration) {
    const Mesh& m = s_.mesh();
    const label nI = m.nInternalFaces();
    const scalar rho = cs_.fluid.rho;
    const bool absP = cs_.foam.absolutePressure;
    const scalar pSc = absP ? 1.0 : 1.0 / rho, pAdd = absP ? cs_.foam.operatingPressure : 0.0;
    const scalar phiSc = absP ? 1.0 : 1.0 / rho;

    auto faceVal = [&](const std::string& f, label face) {
        const size_t b = size_t(face - nI);
        Val v;
        if (f == "p") v.v[0] = s_.pb[b] * pSc + pAdd;
        else if (f == "T") v.v[0] = s_.Tb[b];
        else if (f == "k") v.v[0] = s_.kb[b];
        else if (f == "omega") v.v[0] = s_.omegab[b];
        else if (f == "nut") v.v[0] = s_.mutb[b] / rho;
        else if (f == "phi") v.v[0] = s_.phi[size_t(face)] * phiSc;
        else if (f == "U") {
            const Vec3& u = s_.Ub[b];
            v.v[0] = u.x; v.v[1] = u.y; v.v[2] = u.z; v.n = 3;
        }
        return v;
    };
    auto cellVal = [&](const std::string& f, size_t c) {
        Val v;
        if (f == "p") v.v[0] = s_.p[c] * pSc + pAdd;
        else if (f == "T") v.v[0] = s_.T[c];
        else if (f == "k") v.v[0] = s_.k[c];
        else if (f == "omega") v.v[0] = s_.omega[c];
        else if (f == "nut") v.v[0] = s_.mut[c] / rho;
        else if (f == "U") {
            const Vec3& u = s_.U[c];
            v.v[0] = u.x; v.v[1] = u.y; v.v[2] = u.z; v.n = 3;
        }
        return v;
    };

    std::vector<PatchReport> pr;
    bool havePr = false;
    for (auto& itp : items_) {
        Item& it = *itp;
        const std::string& fld = it.spec.field;
        std::string line = timeCell(iteration);
        if (it.op == Op::Force) {
            if (!havePr) { pr = s_.reports(); havePr = true; }
            Vec3 tot, fp, fv;
            for (int pi : it.patches) {
                tot += pr[size_t(pi)].force;
                fp += pr[size_t(pi)].forcePressure;
                fv += pr[size_t(pi)].forceViscous;
            }
            line += "\t" + vec(tot) + "\t" + vec(fp) + "\t" + vec(fv);
        } else {
            const int nc = it.ncomp;
            double acc[3] = {0, 0, 0}, wsum = 0, mn[3], mx[3];
            for (int i = 0; i < 3; ++i) { mn[i] = GREAT; mx[i] = -GREAT; }
            label nItems = 0;
            if (it.spec.kind == "surface") {
                const Patch& pt = m.patches[size_t(it.patches[0])];
                double area = 0, wphi = 0, accA[3] = {0, 0, 0};
                for (label f = pt.start; f < pt.start + pt.size; ++f) {
                    const scalar A = m.magSf[f];
                    area += A;
                    ++nItems;
                    if (it.op == Op::Area) continue;
                    Val v = faceVal(fld, f);
                    if (it.op == Op::Uniformity && v.n == 3) {   // vektör: yüz normali bileşeni
                        const Vec3 n = m.Sf[f] / std::max(A, VSMALL);
                        v.v[0] = v.v[0] * n.x + v.v[1] * n.y + v.v[2] * n.z;
                        v.n = 1;
                    }
                    for (int i = 0; i < nc; ++i) {
                        switch (it.op) {
                            case Op::AreaAverage: case Op::Integral: case Op::Uniformity: acc[i] += v.v[i] * A; break;
                            case Op::MassAverage: acc[i] += s_.phi[size_t(f)] * v.v[i]; accA[i] += v.v[i] * A; break;
                            case Op::Sum: case Op::FacetAverage: acc[i] += v.v[i]; break;
                            case Op::Min: mn[i] = std::min(mn[i], v.v[i]); break;
                            case Op::Max: mx[i] = std::max(mx[i], v.v[i]); break;
                            default: break;
                        }
                    }
                    if (it.op == Op::MassAverage) wphi += s_.phi[size_t(f)];
                }
                double res[3] = {0, 0, 0};
                for (int i = 0; i < nc; ++i) {
                    switch (it.op) {
                        case Op::AreaAverage: res[i] = area > 0 ? acc[i] / area : 0.0; break;
                        case Op::Integral: case Op::Sum: res[i] = acc[i]; break;
                        case Op::FacetAverage: res[i] = nItems ? acc[i] / double(nItems) : 0.0; break;
                        case Op::MassAverage:   // kütle akısı ağırlıklı (işaretli); akı ~0 ise alan ortalaması
                            res[i] = std::fabs(wphi) > 1e-300 ? acc[i] / wphi : (area > 0 ? accA[i] / area : 0.0);
                            break;
                        case Op::Min: res[i] = nItems ? mn[i] : 0.0; break;
                        case Op::Max: res[i] = nItems ? mx[i] : 0.0; break;
                        default: break;
                    }
                }
                if (it.op == Op::Area) {
                    res[0] = area;
                } else if (it.op == Op::Uniformity) {   // γ = 1 - Σ|φ-φ̄|A / (2 |φ̄| ΣA),  φ̄ alan ortalaması
                    const double mean = area > 0 ? acc[0] / area : 0.0;
                    double dev = 0;
                    for (label f = pt.start; f < pt.start + pt.size; ++f) {
                        Val v = faceVal(fld, f);
                        double sv = v.v[0];
                        if (v.n == 3) {
                            const Vec3 n = m.Sf[f] / std::max(m.magSf[f], VSMALL);
                            sv = v.v[0] * n.x + v.v[1] * n.y + v.v[2] * n.z;
                        }
                        dev += std::fabs(sv - mean) * m.magSf[f];
                    }
                    res[0] = 1.0 - dev / (2.0 * std::fabs(mean * area) + 1e-300);
                }
                if (nc == 3) line += "\t" + vec(Vec3(res[0], res[1], res[2]));
                else line += "\t" + num(res[0]);
            } else {   // hacim
                double vol = 0;
                for (size_t c = 0; c < size_t(m.nCells); ++c) {
                    const scalar V = m.V[c];
                    const Val v = cellVal(fld, c);
                    ++nItems;
                    for (int i = 0; i < nc; ++i) {
                        switch (it.op) {
                            case Op::VolAverage: case Op::VolIntegral: acc[i] += v.v[i] * V; break;
                            case Op::VolMassAverage: acc[i] += rho * v.v[i] * V; break;
                            case Op::VolMin: mn[i] = std::min(mn[i], v.v[i]); break;
                            case Op::VolMax: mx[i] = std::max(mx[i], v.v[i]); break;
                            default: break;
                        }
                    }
                    vol += V;
                    wsum += rho * V;
                }
                double res[3] = {0, 0, 0};
                for (int i = 0; i < nc; ++i) {
                    switch (it.op) {
                        case Op::VolAverage: res[i] = vol > 0 ? acc[i] / vol : 0.0; break;
                        case Op::VolIntegral: res[i] = acc[i]; break;
                        case Op::VolMassAverage: res[i] = wsum > 0 ? acc[i] / wsum : 0.0; break;
                        case Op::VolMin: res[i] = nItems ? mn[i] : 0.0; break;
                        case Op::VolMax: res[i] = nItems ? mx[i] : 0.0; break;
                        default: break;
                    }
                }
                if (nc == 3) line += "\t" + vec(Vec3(res[0], res[1], res[2]));
                else line += "\t" + num(res[0]);
            }
        }
        line += "\n";
        it.out << line;
        it.out.flush();
        if (!it.out) throw Error("rapor dosyası yazılamadı (disk dolu olabilir): " + dir_ + "/" + it.spec.name);
    }
}

}  // namespace oscar

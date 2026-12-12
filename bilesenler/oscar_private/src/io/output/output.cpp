#include "io/output/output.hpp"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <map>
#include <sstream>

#include "parallel/context/parctx.hpp"

#ifdef _WIN32
#include <direct.h>
#else
#include <sys/stat.h>
#endif

namespace oscar {

void ensureDir(const std::string& dir) {
    std::string cur;
    for (size_t i = 0; i <= dir.size(); ++i) {
        if (i == dir.size() || dir[i] == '/' || dir[i] == '\\') {
            if (!cur.empty() && cur != "." && !(cur.size() == 2 && cur[1] == ':')) {
#ifdef _WIN32
                _mkdir(cur.c_str());
#else
                mkdir(cur.c_str(), 0755);
#endif
            }
        }
        if (i < dir.size()) cur += dir[i];
    }
}

namespace {

// ham ekli (appended raw) VTK XML veri blokları
class Appended {
public:
    template <class T>
    std::string add(const std::vector<T>& v, const char* type, const char* name, int ncomp) {
        std::ostringstream h;
        h << "<DataArray type=\"" << type << "\"";
        if (name && *name) h << " Name=\"" << name << "\"";
        if (ncomp > 1) h << " NumberOfComponents=\"" << ncomp << "\"";
        h << " format=\"appended\" offset=\"" << data_.size() << "\"/>\n";
        std::uint64_t nb = std::uint64_t(v.size() * sizeof(T));
        data_.append(reinterpret_cast<const char*>(&nb), 8);
        if (!v.empty()) data_.append(reinterpret_cast<const char*>(v.data()), size_t(nb));
        return h.str();
    }
    const std::string& data() const { return data_; }

private:
    std::string data_;
};

std::vector<double> flat(const std::vector<Vec3>& v) {
    std::vector<double> o(v.size() * 3);
    for (size_t i = 0; i < v.size(); ++i) { o[3 * i] = v[i].x; o[3 * i + 1] = v[i].y; o[3 * i + 2] = v[i].z; }
    return o;
}

void writeFile(const std::string& file, const std::string& xmlHead, const std::string& xmlTail, const Appended& ap) {
    std::ofstream o(file, std::ios::binary);
    if (!o) throw Error("yazılamadı: " + file);
    o << xmlHead << "  <AppendedData encoding=\"raw\">\n   _";
    o.write(ap.data().data(), std::streamsize(ap.data().size()));
    o << "\n  </AppendedData>\n" << xmlTail;
}

// fiziksel sınır yüzü sonu: seride nFaces; paralelde (ParContext) işlemci yüzlerinden önceki son
label physFaceEnd(const Solver& s) {
    return s.parContext() ? s.parContext()->nPhysFaces() : s.mesh().nFaces();
}

bool isEmptyFace(const Solver& s, const CaseSpec& cs, label f) {
    const Mesh& m = s.mesh();
    label p = m.patchOfFace(f);
    return p >= 0 && cs.boundaries[size_t(p)].flow == FlowBc::Empty;
}

}  // namespace

void writeVtu(const Solver& s, const CaseSpec& cs, const std::string& file) {
    const Mesh& m = s.mesh();
    const label nC = m.nCells, nI = m.nInternalFaces(), nP = label(m.points.size());
    std::vector<std::int64_t> conn, offs, faces, faceOffs;
    std::vector<std::uint8_t> types(static_cast<size_t>(nC), 42);
    std::vector<label> mark(static_cast<size_t>(nP), -1);
    conn.reserve(static_cast<size_t>(nC) * 10);
    for (label c = 0; c < nC; ++c) {
        faces.push_back(std::int64_t(m.cellFaces[c].size()));
        for (label f : m.cellFaces[c]) {
            const label n = m.faceSize(f);
            const label* fp = m.facePoints(f);
            faces.push_back(n);
            bool own = m.owner[f] == c;
            for (label k = 0; k < n; ++k) {
                label v = own ? fp[k] : fp[(n - k) % n];   // dışa dönük
                faces.push_back(v);
                if (mark[v] != c) { mark[v] = c; conn.push_back(v); }
            }
        }
        offs.push_back(std::int64_t(conn.size()));
        faceOffs.push_back(std::int64_t(faces.size()));
    }
    // nokta verisi: hücre değerlerinin ters-uzaklık ortalaması; sınır noktalarında sınır yüz değerleri
    std::vector<double> wsum(static_cast<size_t>(nP), 0.0), pP(static_cast<size_t>(nP), 0.0), TP(static_cast<size_t>(nP), 0.0);
    std::vector<Vec3> UP(static_cast<size_t>(nP));
    std::vector<label> seen(static_cast<size_t>(nP), -1);
    for (label c = 0; c < nC; ++c)
        for (label f : m.cellFaces[c])
            for (label k = 0; k < m.faceSize(f); ++k) {
                label v = m.facePoints(f)[k];
                if (seen[v] == c) continue;
                seen[v] = c;
                double w = 1.0 / std::max(mag(m.points[v] - m.C[c]), 1e-300);
                wsum[v] += w; pP[v] += w * s.p[c]; TP[v] += w * s.T[c]; UP[v] += w * s.U[c];
            }
    std::vector<double> bw(static_cast<size_t>(nP), 0.0), bp(static_cast<size_t>(nP), 0.0), bT(static_cast<size_t>(nP), 0.0);
    std::vector<Vec3> bU(static_cast<size_t>(nP));
    const label nPhys = physFaceEnd(s);   // İP-8o1: işlemci yüzleri fiziksel sınır değildir
    for (label f = nI; f < nPhys; ++f) {
        if (isEmptyFace(s, cs, f)) continue;
        const size_t bf = size_t(f - nI);
        for (label k = 0; k < m.faceSize(f); ++k) {
            label v = m.facePoints(f)[k];
            double w = m.magSf[f];
            bw[v] += w; bp[v] += w * s.pb[bf]; bT[v] += w * s.Tb[bf]; bU[v] += w * s.Ub[bf];
        }
    }
    for (label v = 0; v < nP; ++v) {
        if (bw[v] > 0) { pP[v] = bp[v] / bw[v]; TP[v] = bT[v] / bw[v]; UP[v] = bU[v] / bw[v]; }
        else if (wsum[v] > 0) { pP[v] /= wsum[v]; TP[v] /= wsum[v]; UP[v] /= wsum[v]; }
    }
    std::vector<double> pc(s.p.begin(), s.p.end()), Tc(s.T.begin(), s.T.end()), vol(m.V.begin(), m.V.end());
    std::vector<double> magU(static_cast<size_t>(nC));
    for (label c = 0; c < nC; ++c) magU[c] = mag(s.U[c]);
    auto divv = s.divPhiCell();

    Appended ap;
    std::ostringstream x;
    x << "<?xml version=\"1.0\"?>\n<VTKFile type=\"UnstructuredGrid\" version=\"1.0\" byte_order=\"LittleEndian\" "
         "header_type=\"UInt64\">\n <UnstructuredGrid>\n  <Piece NumberOfPoints=\""
      << nP << "\" NumberOfCells=\"" << nC << "\">\n";
    x << "   <PointData Scalars=\"p\" Vectors=\"U\">\n";
    x << "    " << ap.add(pP, "Float64", "p", 1);
    x << "    " << ap.add(flat(UP), "Float64", "U", 3);
    if (cs.energy) x << "    " << ap.add(TP, "Float64", "T", 1);
    x << "   </PointData>\n   <CellData Scalars=\"p\" Vectors=\"U\">\n";
    x << "    " << ap.add(pc, "Float64", "p", 1);
    x << "    " << ap.add(flat(s.U), "Float64", "U", 3);
    x << "    " << ap.add(magU, "Float64", "magU", 1);
    if (cs.energy) x << "    " << ap.add(Tc, "Float64", "T", 1);
    x << "    " << ap.add(vol, "Float64", "cellVolume", 1);
    if (cs.turb.on()) {
        std::vector<double> nut(static_cast<size_t>(nC));
        for (label c = 0; c < nC; ++c) nut[c] = s.mut[c] / cs.fluid.rho;
        x << "    " << ap.add(std::vector<double>(s.k.begin(), s.k.end()), "Float64", "k", 1);
        x << "    " << ap.add(std::vector<double>(s.omega.begin(), s.omega.end()), "Float64", "omega", 1);
        x << "    " << ap.add(nut, "Float64", "nut", 1);
        x << "    " << ap.add(std::vector<double>(s.yWall.begin(), s.yWall.end()), "Float64", "wallDistance", 1);
    }
    x << "    " << ap.add(std::vector<double>(divv.begin(), divv.end()), "Float64", "massImbalance", 1);
    x << "   </CellData>\n   <Points>\n    " << ap.add(flat(m.points), "Float64", "Points", 3) << "   </Points>\n";
    x << "   <Cells>\n";
    x << "    " << ap.add(conn, "Int64", "connectivity", 1);
    x << "    " << ap.add(offs, "Int64", "offsets", 1);
    x << "    " << ap.add(types, "UInt8", "types", 1);
    x << "    " << ap.add(faces, "Int64", "faces", 1);
    x << "    " << ap.add(faceOffs, "Int64", "faceoffsets", 1);
    x << "   </Cells>\n  </Piece>\n </UnstructuredGrid>\n";
    writeFile(file, x.str(), "</VTKFile>\n", ap);
}

void writeBoundaryVtp(const Solver& s, const CaseSpec& cs, const std::string& file) {
    const Mesh& m = s.mesh();
    const label nI = m.nInternalFaces(), nF = physFaceEnd(s);   // İP-8o1: işlemci yüzleri fiziksel sınır değildir
    std::vector<label> pmap(m.points.size(), -1);
    std::vector<Vec3> pts;
    std::vector<std::int64_t> conn, offs;
    std::vector<std::int32_t> patchId;
    std::vector<double> pv, Tv, qv, magTau, ypv;
    std::vector<Vec3> Uv, tau;
    for (label f = nI; f < nF; ++f) {
        if (isEmptyFace(s, cs, f)) continue;
        const size_t bf = size_t(f - nI);
        for (label k = 0; k < m.faceSize(f); ++k) {
            label v = m.facePoints(f)[k];
            if (pmap[v] < 0) { pmap[v] = label(pts.size()); pts.push_back(m.points[v]); }
            conn.push_back(pmap[v]);
        }
        offs.push_back(std::int64_t(conn.size()));
        label pi = m.patchOfFace(f);
        patchId.push_back(std::int32_t(pi));
        pv.push_back(s.pb[bf]);
        Tv.push_back(s.Tb[bf]);
        qv.push_back(s.qWall[bf]);
        Uv.push_back(s.Ub[bf]);
        Vec3 t;
        if (cs.boundaries[size_t(pi)].flow == FlowBc::Wall) {
            const Vec3 n = m.Sf[f] / std::max(m.magSf[f], 1e-300);
            Vec3 du = s.U[m.owner[f]] - s.Ub[bf];
            du -= dot(du, n) * n;
            t = (cs.fluid.mu + (cs.turb.on() ? s.mutb[bf] : 0.0)) / m.wallDist[f] * du;
        }
        ypv.push_back(cs.turb.on() ? s.yPlusb[bf] : 0.0);
        tau.push_back(t);
        magTau.push_back(mag(t));
    }
    Appended ap;
    std::ostringstream x;
    x << "<?xml version=\"1.0\"?>\n<VTKFile type=\"PolyData\" version=\"1.0\" byte_order=\"LittleEndian\" "
         "header_type=\"UInt64\">\n <PolyData>\n  <Piece NumberOfPoints=\""
      << pts.size() << "\" NumberOfVerts=\"0\" NumberOfLines=\"0\" NumberOfStrips=\"0\" NumberOfPolys=\""
      << offs.size() << "\">\n";
    x << "   <CellData Scalars=\"p\">\n";
    x << "    " << ap.add(patchId, "Int32", "patchId", 1);
    x << "    " << ap.add(pv, "Float64", "p", 1);
    x << "    " << ap.add(flat(Uv), "Float64", "U", 3);
    x << "    " << ap.add(flat(tau), "Float64", "wallShearStress", 3);
    x << "    " << ap.add(magTau, "Float64", "magWallShearStress", 1);
    if (cs.turb.on()) x << "    " << ap.add(ypv, "Float64", "yPlus", 1);
    if (cs.energy) {
        x << "    " << ap.add(Tv, "Float64", "T", 1);
        x << "    " << ap.add(qv, "Float64", "wallHeatFlux", 1);
    }
    x << "   </CellData>\n   <Points>\n    " << ap.add(flat(pts), "Float64", "Points", 3) << "   </Points>\n";
    x << "   <Polys>\n    " << ap.add(conn, "Int64", "connectivity", 1);
    x << "    " << ap.add(offs, "Int64", "offsets", 1) << "   </Polys>\n  </Piece>\n </PolyData>\n";
    writeFile(file, x.str(), "</VTKFile>\n", ap);
}

namespace {

std::string pvtuText(const CaseSpec& cs, const std::vector<std::string>& pieces) {
    std::ostringstream x;
    auto arr = [&](const char* type, const char* name, int nc) {
        x << "   <PDataArray type=\"" << type << "\" Name=\"" << name << "\"";
        if (nc > 1) x << " NumberOfComponents=\"" << nc << "\"";
        x << "/>\n";
    };
    x << "<?xml version=\"1.0\"?>\n<VTKFile type=\"PUnstructuredGrid\" version=\"1.0\" byte_order=\"LittleEndian\" "
         "header_type=\"UInt64\">\n <PUnstructuredGrid GhostLevel=\"0\">\n  <PPointData Scalars=\"p\" Vectors=\"U\">\n";
    arr("Float64", "p", 1);
    arr("Float64", "U", 3);
    if (cs.energy) arr("Float64", "T", 1);
    x << "  </PPointData>\n  <PCellData Scalars=\"p\" Vectors=\"U\">\n";
    arr("Float64", "p", 1);
    arr("Float64", "U", 3);
    arr("Float64", "magU", 1);
    if (cs.energy) arr("Float64", "T", 1);
    arr("Float64", "cellVolume", 1);
    if (cs.turb.on()) {
        arr("Float64", "k", 1);
        arr("Float64", "omega", 1);
        arr("Float64", "nut", 1);
        arr("Float64", "wallDistance", 1);
    }
    arr("Float64", "massImbalance", 1);
    x << "  </PCellData>\n  <PPoints>\n";
    arr("Float64", "Points", 3);
    x << "  </PPoints>\n";
    for (const std::string& p : pieces) x << "  <Piece Source=\"" << p << "\"/>\n";
    x << " </PUnstructuredGrid>\n</VTKFile>\n";
    return x.str();
}

std::string pvtpText(const CaseSpec& cs, const std::vector<std::string>& pieces) {
    std::ostringstream x;
    auto arr = [&](const char* type, const char* name, int nc) {
        x << "   <PDataArray type=\"" << type << "\" Name=\"" << name << "\"";
        if (nc > 1) x << " NumberOfComponents=\"" << nc << "\"";
        x << "/>\n";
    };
    x << "<?xml version=\"1.0\"?>\n<VTKFile type=\"PPolyData\" version=\"1.0\" byte_order=\"LittleEndian\" "
         "header_type=\"UInt64\">\n <PPolyData GhostLevel=\"0\">\n  <PCellData Scalars=\"p\">\n";
    arr("Int32", "patchId", 1);
    arr("Float64", "p", 1);
    arr("Float64", "U", 3);
    arr("Float64", "wallShearStress", 3);
    arr("Float64", "magWallShearStress", 1);
    if (cs.turb.on()) arr("Float64", "yPlus", 1);
    if (cs.energy) {
        arr("Float64", "T", 1);
        arr("Float64", "wallHeatFlux", 1);
    }
    x << "  </PCellData>\n  <PPoints>\n";
    arr("Float64", "Points", 3);
    x << "  </PPoints>\n";
    for (const std::string& p : pieces) x << "  <Piece Source=\"" << p << "\"/>\n";
    x << " </PPolyData>\n</VTKFile>\n";
    return x.str();
}

void writeTextFile(const std::string& file, const std::string& t) {
    std::ofstream o(file, std::ios::binary);
    if (!o) throw Error("yazılamadı: " + file);
    o << t;
}

}  // namespace

void writeVtuParallel(const Solver& s, const CaseSpec& cs, const std::string& dir, bool boundary) {
    ParContext* X = s.parContext();
    if (!X || !X->parallel()) {
        ensureDir(dir);
        writeVtu(s, cs, dir + "/result.vtu");
        if (boundary) writeBoundaryVtp(s, cs, dir + "/boundary.vtp");
        return;
    }
    const int P = X->nRanks(), K = X->rank();
    const Mesh& m = s.mesh();
    label nb = 0;
    for (label f = m.nInternalFaces(); f < X->nPhysFaces(); ++f)
        if (!isEmptyFace(s, cs, f)) ++nb;
    std::string err;
    try {
        ensureDir(dir);
        if (m.nCells > 0) writeVtu(s, cs, dir + "/result_" + std::to_string(K) + ".vtu");
        if (boundary && nb > 0) writeBoundaryVtp(s, cs, dir + "/boundary_" + std::to_string(K) + ".vtp");
    } catch (const std::exception& e) {
        err = e.what();
    }
    std::vector<scalar> cnt(size_t(2 * P), 0.0);
    cnt[size_t(K)] = double(m.nCells);
    cnt[size_t(P + K)] = double(nb);
    cnt.push_back(err.empty() ? 0.0 : 1.0);
    X->gSum(cnt);
    if (cnt.back() > 0.5) {
        if (!err.empty()) throw Error("VTU (rank " + std::to_string(K) + "): " + err);
        throw Error("VTU: başka bir rank'ta yazım hatası");
    }
    if (X->master()) {
        std::vector<std::string> pu, pp;
        for (int r = 0; r < P; ++r) {
            if (cnt[size_t(r)] > 0) pu.push_back("result_" + std::to_string(r) + ".vtu");
            if (cnt[size_t(P + r)] > 0) pp.push_back("boundary_" + std::to_string(r) + ".vtp");
        }
        writeTextFile(dir + "/result.pvtu", pvtuText(cs, pu));
        if (boundary && !pp.empty()) writeTextFile(dir + "/boundary.pvtp", pvtpText(cs, pp));
    }
}

void writeHistory(const Solver& s, const std::string& file) {
    std::ofstream o(file, std::ios::binary);   // Windows'ta da yalnız "\n" (CRLF yok)
    if (!o) throw Error("yazılamadı: " + file);
    // "Iter N  Ux a  Uy b ..." satırlarını CSV'ye çevir
    bool header = false;
    for (const auto& line : s.history()) {
        std::istringstream is(line);
        std::string tok, it;
        is >> tok >> it;
        std::vector<std::pair<std::string, std::string>> kv;
        std::string k, v;
        while (is >> k >> v) kv.emplace_back(k, v);
        if (!header) {
            o << "iteration";
            for (auto& p : kv) o << "," << p.first;
            o << "\n";
            header = true;
        }
        o << it;
        for (auto& p : kv) o << "," << p.second;
        o << "\n";
    }
}

// İP-8b7: seri giriş. Ağ istatistikleri ve yama raporları yerel ağ/Solver::reports()'tan (seride global); paralel sürücü
// SummaryGlobals'ı kendisi (toplu) doldurup aşağıdaki aşırı yüklemeyi çağırır. Seride çıktı İP-8b7 öncesiyle bayt aynıdır.
void writeSummary(const Solver& s, const CaseSpec& cs, const std::string& file, int status, double seconds,
                  const std::vector<std::string>& warnings) {
    const Mesh& m = s.mesh();
    SummaryGlobals g;
    MeshQuality q = m.quality();
    g.cells = double(m.nCells);
    g.faces = double(m.nFaces());
    g.points = double(m.points.size());
    g.volume = q.totalVolume;
    g.maxNonOrthDeg = q.maxNonOrthDeg;
    g.maxSkewness = q.maxSkewness;
    g.minVolume = q.minVolume;
    g.reports = s.reports();
    if (cs.energy) {
        scalar src = 0;
        for (label c = 0; c < m.nCells; ++c) src += cs.heatSource * m.V[c];
        g.heatSourceTotal = src;
    }
    if (cs.writeVtu) {
        g.volumeFile = "result.vtu";
        g.boundaryFile = "boundary.vtp";
    }
    writeSummary(s, cs, file, status, seconds, warnings, g);
}

void writeSummary(const Solver& s, const CaseSpec& cs, const std::string& file, int status, double seconds,
                  const std::vector<std::string>& warnings, const SummaryGlobals& gl) {
    Json j = Json::object();
    j.set("schema", "oscar-private-result/1");
    j.set("solver", "OSCAR Private");
    j.set("status", status == 0 ? "converged" : (status == 2 ? "stopped" : "max_iterations"));
    j.set("converged", s.converged());
    j.set("iterations", s.iterationsDone());
    j.set("turbulence", cs.turb.model);
    j.set("energy", cs.energy);
    j.set("elapsed_s", seconds);
    const Residuals& r = s.lastResiduals();
    Json res = Json::object();
    if (cs.flow) {
        res.set("Ux", r.U[0]); res.set("Uy", r.U[1]); res.set("Uz", r.U[2]);
        res.set("p", r.p); res.set("continuity", r.cont);
        if (cs.turb.on()) { res.set("k", r.k); res.set("omega", r.omega); }
    }
    if (cs.energy) res.set("T", r.T);
    j.set("residuals", res);
    Json mj = Json::object();
    mj.set("cells", gl.cells);
    mj.set("faces", gl.faces);
    mj.set("points", gl.points);
    mj.set("volume", gl.volume);
    mj.set("max_non_orthogonality_deg", gl.maxNonOrthDeg);
    mj.set("max_skewness", gl.maxSkewness);
    mj.set("min_volume", gl.minVolume);
    j.set("mesh", mj);

    const std::vector<PatchReport>& reps = gl.reports;
    Json pa = Json::array();
    scalar inA = 0, inP = 0, outA = 0, outP = 0, netM = 0, netQ = 0, inMass = 0;
    for (size_t i = 0; i < reps.size(); ++i) {
        const auto& rp = reps[i];
        Json o = Json::object();
        o.set("name", rp.name);
        o.set("type", rp.type);
        o.set("faces", double(rp.nFaces));
        o.set("area", rp.area);
        if (cs.flow) {
            o.set("mass_flow", rp.massFlow);
            o.set("p_avg", rp.pAvg);
            o.set("U_avg", rp.Uavg);
            o.set("force", rp.force);
            if (cs.turb.on() && rp.type.rfind("wall", 0) == 0) {
                o.set("yplus_avg", rp.yPlusAvg);
                o.set("yplus_max", rp.yPlusMax);
            }
        }
        if (cs.energy) {
            o.set("T_avg_area", rp.TAvgArea);
            o.set("T_avg_mass", rp.TAvgMass);
            o.set("heat_rate", rp.heatRate);
        }
        pa.push(o);
        const BoundarySpec& b = cs.boundaries[i];
        if (b.flow == FlowBc::Empty) continue;
        netM += rp.massFlow;
        netQ += rp.heatRate;
        if (b.flow == FlowBc::VelocityInlet || b.flow == FlowBc::MassFlowInlet) {
            inA += rp.area; inP += rp.pAvg * rp.area; inMass += -rp.massFlow;
        } else if (b.flow == FlowBc::Pressure) {
            outA += rp.area; outP += rp.pAvg * rp.area;
        }
    }
    j.set("patches", pa);
    Json g = Json::object();
    if (cs.flow) {
        g.set("mass_imbalance", netM);
        g.set("mass_imbalance_rel", inMass > 0 ? netM / inMass : 0.0);
        g.set("inlet_mass_flow", inMass);
        if (inA > 0) g.set("p_inlet_avg", inP / inA);
        if (outA > 0) g.set("p_outlet_avg", outP / outA);
        if (inA > 0 && outA > 0) g.set("pressure_drop", inP / inA - outP / outA);
    }
    if (cs.energy) {
        const scalar src = gl.heatSourceTotal;
        g.set("heat_imbalance", netQ + src);
        g.set("heat_source_total", src);
    }
    j.set("global", g);
    Json w = Json::array();
    for (auto& s2 : warnings) w.push(s2);
    j.set("warnings", w);
    Json files = Json::object();
    if (!gl.volumeFile.empty()) files.set("volume", gl.volumeFile);
    if (!gl.boundaryFile.empty()) files.set("boundary", gl.boundaryFile);
    files.set("history", "residuals.csv");
    j.set("files", files);

    std::ofstream o(file, std::ios::binary);
    if (!o) throw Error("yazılamadı: " + file);
    o << j.dump(1) << "\n";
}

void writeErrorSummary(const std::string& file, const std::string& message) {
    Json j = Json::object();
    j.set("schema", "oscar-private-result/1");
    j.set("status", "error");
    j.set("message", message);
    std::ofstream o(file, std::ios::binary);
    if (!o) throw Error("yazılamadı: " + file);
    o << j.dump(1) << "\n";
}

}  // namespace oscar

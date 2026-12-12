// OSCAR Private — HDF5 vaka / veri dosyaları, restart ve XDMF eki (bkz. OscarH5.hpp, docs/KAYIT_HDF5.md).
#include "io/output/OscarH5.hpp"

#include <algorithm>
#include <chrono>
#include <cstdio>
#include <ctime>
#include <deque>
#include <fstream>
#include <functional>
#include <sstream>

#include "io/case/case.hpp"
#include "io/output/GlobalIo.hpp"
#include "io/output/output.hpp"
#include "parallel/context/parctx.hpp"
#include "solvers/simple/solver.hpp"

namespace oscar {

namespace {

static_assert(sizeof(Vec3) == 3 * sizeof(scalar), "Vec3 3 bitişik double olmalı (satır olarak yazılır)");

constexpr std::int64_t kSchemaVersion = 1;
const char* const kFormat = "OSCAR-H5";

std::string g_version = "?";
std::string g_commit = "unknown";

std::string utcNow() {
    const std::time_t t = std::time(nullptr);
    std::tm tm{};
#ifdef _WIN32
    gmtime_s(&tm, &t);
#else
    gmtime_r(&t, &tm);
#endif
    char b[32];
    std::strftime(b, sizeof b, "%Y-%m-%dT%H:%M:%SZ", &tm);
    return b;
}

std::string baseName(const std::string& p) {
    const size_t s = p.find_last_of("/\\");
    return s == std::string::npos ? p : p.substr(s + 1);
}

bool exists(const std::string& p) {
    std::ifstream f(p);
    return bool(f);
}

void replaceFile(const std::string& from, const std::string& to) {
    std::remove(to.c_str());   // Windows: rename hedef varsa başarısız olur
    if (std::rename(from.c_str(), to.c_str()) != 0) throw Error("kayıt dosyası yeniden adlandırılamadı: '" + from + "' -> '" + to + "'");
}

// rank'larda aynı hata (toplu karar): err boş değilse en küçük numaralı hatalı rank'ın iletisiyle tüm rank'lar fırlatır
void agree(Comm* comm, const std::string& err) {
    if (!comm || comm->size() == 1) {
        if (!err.empty()) throw Error(err);
        return;
    }
    const int P = comm->size();
    const long long first = comm->allreduceMin(err.empty() ? (long long)P : (long long)comm->rank());
    if (first >= P) return;
    std::vector<char> msg(err.begin(), err.end());
    comm->broadcastVec(msg, int(first));
    throw Error(std::string(msg.begin(), msg.end()));
}

// ağ topolojisi sağlamaları: sahip / komşu dizilerinin (global) "oscar_checksum" değerleri ile aynı tanım
void meshHashesLocal(const IoLayout& L, const Mesh& m, std::uint64_t& ho, std::uint64_t& hn) {
    ho = hn = 0;
    for (label f : L.ownedFaces) {
        const std::int64_t gf = L.face(f), go = L.globalOwner(m, f);
        ho += rowHash(gf, &go, 8);
        if (gf < L.nInternal) {
            const std::int64_t gn = L.globalNeighbour(m, f);
            hn += rowHash(gf, &gn, 8);
        }
    }
}

}  // namespace

void setBuildInfo(const std::string& version, const std::string& commit) {
    g_version = version;
    g_commit = commit.empty() ? "unknown" : commit;
}

// ================================================================================================= oturum
struct H5Session::Impl {
    Solver& S;
    CaseSpec& cs;
    ParContext* par;
    IoLayout L;
    bool lead = true;
    std::string casePath, dataPath, xmfPath;
    int lastWritten = -1;
    std::deque<std::string> numbered;   // bu koşunun ara kayıtları (keep > 0)
    std::uint64_t hOwner = 0, hNbr = 0;  // ağ topolojisi sağlamaları (global)
    bool hashesReady = false;
    std::string info;
    std::string writerMode;

    Impl(Solver& s, CaseSpec& c, ParContext* p) : S(s), cs(c), par(p), L(p ? IoLayout::parallelLayout(*p) : IoLayout::serialLayout(s.mesh())) {
        lead = !p || p->master();
        const std::string base = cs.outputDir + "/" + cs.h5.name;
        casePath = base + ".ocas.h5";
        dataPath = base + ".odat.h5";
        xmfPath = base + ".xmf";
    }
    const Mesh& m() const { return S.mesh(); }

    void ensureHashes() {   // TOPLU
        if (hashesReady) return;
        std::uint64_t ho, hn;
        meshHashesLocal(L, m(), ho, hn);
        const auto r = reduceHashes(L.comm, {ho, hn});
        hOwner = r[0];
        hNbr = r[1];
        hashesReady = true;
    }

    std::vector<std::int64_t> cellGids() const {
        std::vector<std::int64_t> g(static_cast<size_t>(L.nLocalCells));
        for (label c = 0; c < L.nLocalCells; ++c) g[size_t(c)] = L.cell(c);
        return g;
    }
    // fiziksel sınır yüzleri: global sınır numarası (global yüz - global iç yüz sayısı)
    std::vector<std::int64_t> boundaryGids() const {
        std::vector<std::int64_t> g;
        g.reserve(static_cast<size_t>(L.nLocalPhys - L.nLocalInternal));
        for (label f = L.nLocalInternal; f < L.nLocalPhys; ++f) g.push_back(L.face(f) - L.nInternal);
        return g;
    }
    // sınır dizisinin fiziksel kısmı (yerel sınır indisi f - nI; işlemci yüzleri sonda, alınmaz)
    template <class T>
    std::vector<T> physPart(const std::vector<T>& b) const {
        const size_t n = size_t(L.nLocalPhys - L.nLocalInternal);
        if (b.size() < n) throw Error("kayıt: sınır dizisi boyutu (" + std::to_string(b.size()) + ") fiziksel sınır yüzü sayısından az");
        return std::vector<T>(b.begin(), b.begin() + std::ptrdiff_t(n));
    }

    void rootAttrs(GlobalWriter& w, const char* kind) {
        w.attr("/", "format", std::string(kFormat));
        w.attr("/", "kind", std::string(kind));
        w.attr("/", "schema_version", kSchemaVersion);
        w.attr("/", "oscar_version", g_version);
        w.attr("/", "git_commit", g_commit);
        w.attr("/", "hdf5_library", h5::libraryVersion());
        w.attr("/", "created_utc", utcNow());
        w.attr("/", "writer_ranks", std::int64_t(L.nRanks));
        w.attr("/", "n_cells", L.nCells);
        w.attr("/", "n_faces", L.nFaces);
        w.attr("/", "n_internal_faces", L.nInternal);
        w.attr("/", "n_points", L.nPoints);
        w.attr("/", "mesh_owner_checksum", hashHex(hOwner));
        w.attr("/", "mesh_neighbour_checksum", hashHex(hNbr));
    }

    WriterOptions wopts() const {
        WriterOptions o;
        o.compression = cs.h5.compression;
        o.aggregators = cs.h5.aggregators;
        return o;
    }

    // ------------------------------------------------------------------------------------- .ocas.h5
    void writeCase() {   // TOPLU
        ensureHashes();
        const Mesh& M = m();
        if (lead) ensureDir(cs.outputDir);
        if (L.comm) L.comm->barrier();
        GlobalWriter w(casePath, L, wopts());
        writerMode = w.modeName();
        rootAttrs(w, "case");
        // noktalar (yinelenen noktalar bit düzeyinde aynı)
        std::vector<std::int64_t> pg(static_cast<size_t>(L.nLocalPoints));
        for (label p = 0; p < L.nLocalPoints; ++p) pg[size_t(p)] = L.point(p);
        w.writeRows("/mesh/points", h5::DType::F64, L.nPoints, 3, pg, M.points.data(), true);
        // yüzler: sahip olunan yüzler, global yönde (sahip olunan yüzde yerel yön = global yön), nokta numaraları global
        std::vector<std::int64_t> fg, off{0}, vals, own, ng, nb;
        fg.reserve(L.ownedFaces.size());
        for (label f : L.ownedFaces) {
            fg.push_back(L.face(f));
            const label* fp = M.facePoints(f);
            for (label k = 0; k < M.faceSize(f); ++k) vals.push_back(L.point(fp[k]));
            off.push_back(std::int64_t(vals.size()));
            own.push_back(L.globalOwner(M, f));
            if (L.face(f) < L.nInternal) {
                ng.push_back(L.face(f));
                nb.push_back(L.globalNeighbour(M, f));
            }
        }
        w.writeVarRows("/mesh/faces", L.nFaces, fg, off, vals);
        w.writeRows("/mesh/owner", h5::DType::I64, L.nFaces, 1, fg, own.data());
        w.writeRows("/mesh/neighbour", h5::DType::I64, L.nInternal, 1, ng, nb.data());
        // yamalar (özgün yamalar; global boyut ve başlangıç)
        const int nP = S.nOrigPatches_;
        std::vector<double> sz(static_cast<size_t>(nP), 0.0);
        for (int i = 0; i < nP; ++i) sz[size_t(i)] = double(M.patches[size_t(i)].size);
        if (L.comm) L.comm->allreduce(sz, ReduceOp::Sum);
        std::vector<std::int64_t> pidx, pstart, psize;
        std::vector<std::string> names, types;
        std::int64_t start = L.nInternal;
        for (int i = 0; i < nP; ++i) {
            names.push_back(M.patches[size_t(i)].name);
            types.push_back(M.patches[size_t(i)].type);
            if (lead) {
                pidx.push_back(i);
                pstart.push_back(start);
                psize.push_back(std::int64_t(sz[size_t(i)]));
            }
            start += std::int64_t(sz[size_t(i)]);
        }
        w.writeRows("/mesh/patch_start", h5::DType::I64, nP, 1, pidx, pstart.data());
        w.writeRows("/mesh/patch_size", h5::DType::I64, nP, 1, pidx, psize.data());
        w.strings("/mesh/patch_names", names);
        w.strings("/mesh/patch_types", types);
        // XDMF karışık topolojisi: hücre başına [16, yüz sayısı, (n, p1..pn) ...]; yüzler hücreden dışarı yönlü.
        // Rank sayısından bağımsız (bit aynı) olsun diye: hücrenin yüzleri global yüz numarası artan sırada, her yüz global
        // nokta sırasıyla (hücre global komşuysa tam ters sırada) yazılır.
        if (cs.h5.xdmf) {
            std::vector<std::int64_t> cg = cellGids(), coff{0}, cv, gpts;
            std::vector<label> fs;
            for (label c = 0; c < L.nLocalCells; ++c) {
                fs.assign(M.cellFaces[static_cast<size_t>(c)].begin(), M.cellFaces[static_cast<size_t>(c)].end());
                std::sort(fs.begin(), fs.end(), [&](label a, label b) { return L.face(a) < L.face(b); });
                cv.push_back(16);
                cv.push_back(std::int64_t(fs.size()));
                for (label f : fs) {
                    const label n = M.faceSize(f);
                    const label* fp = M.facePoints(f);
                    gpts.clear();
                    if (L.flip(f) > 0)
                        for (label k = 0; k < n; ++k) gpts.push_back(L.point(fp[k]));
                    else {   // yerel [q0, q(n-1) ... q1] -> global [q0, q1 ... q(n-1)]
                        gpts.push_back(L.point(fp[0]));
                        for (label k = n - 1; k >= 1; --k) gpts.push_back(L.point(fp[k]));
                    }
                    const bool globalOwner = M.owner[static_cast<size_t>(f)] == c && L.flip(f) > 0;
                    cv.push_back(n);
                    if (globalOwner) cv.insert(cv.end(), gpts.begin(), gpts.end());
                    else cv.insert(cv.end(), gpts.rbegin(), gpts.rend());
                }
                coff.push_back(std::int64_t(cv.size()));
            }
            w.writeVarRows("/mesh/xdmf_topology", L.nCells, cg, coff, cv);
        }
        // vaka ayarları (JSON metni) ve kaynağı
        w.strings("/case/settings_json", {cs.raw.dump()});
        w.attr("/case", "case_file", cs.caseFile);
        w.close();
    }

    // ------------------------------------------------------------------------------------- .odat.h5
    void writeData(const std::string& finalPath) {   // TOPLU
        ensureHashes();
        const std::string tmp = finalPath + ".tmp";
        {
            GlobalWriter w(tmp, L, wopts());
            rootAttrs(w, "data");
            w.attr("/", "iteration", std::int64_t(S.iterationsDone()));
            w.attr("/", "converged", std::int64_t(S.converged() ? 1 : 0));
            w.attr("/", "case_file", baseName(casePath));
            w.attr("/", "flow", std::int64_t(cs.flow ? 1 : 0));
            w.attr("/", "energy", std::int64_t(cs.energy ? 1 : 0));
            w.attr("/", "turbulence_model", cs.turb.model);
            const std::vector<std::int64_t> cg = cellGids(), bg = boundaryGids();
            const std::int64_t nB = L.nBoundary();
            auto cellS = [&](const char* nm, const std::vector<scalar>& v) {
                w.writeRows(std::string("/cells/") + nm, h5::DType::F64, L.nCells, 1, cg, v.data());
            };
            auto cellV = [&](const char* nm, const std::vector<Vec3>& v) {
                w.writeRows(std::string("/cells/") + nm, h5::DType::F64, L.nCells, 3, cg, v.data());
            };
            auto bndS = [&](const std::string& nm, const std::vector<scalar>& v) {
                const std::vector<scalar> pv = physPart(v);
                w.writeRows("/boundary/" + nm, h5::DType::F64, nB, 1, bg, pv.data());
            };
            cellV("U", S.U);
            cellS("p", S.p);
            cellS("T", S.T);
            cellV("gradP", S.gradP_);
            {
                const std::vector<Vec3> ub = physPart(S.Ub);
                w.writeRows("/boundary/U", h5::DType::F64, nB, 3, bg, ub.data());
            }
            bndS("p", S.pb);
            bndS("T", S.Tb);
            bndS("qWall", S.qWall);
            if (S.turbulent()) {
                cellS("k", S.k);
                cellS("omega", S.omega);
                cellS("mut", S.mut);
                bndS("k", S.kb);
                bndS("omega", S.omegab);
                bndS("mut", S.mutb);
                bndS("yPlus", S.yPlusb);
                bndS("kWall", S.kWall_);
                for (CellField<scalar>* F : S.turbModel_->restartFields()) {
                    w.writeRows("/cells/" + F->name(), h5::DType::F64, L.nCells, 1, cg, F->internal().data());
                    bndS(F->name(), F->boundary());
                }
            }
            // kütle akısı: sahip olunan yüzler (global yön = yerel yön)
            {
                std::vector<std::int64_t> fg;
                std::vector<scalar> ph;
                for (label f : L.ownedFaces) {
                    fg.push_back(L.face(f));
                    ph.push_back(S.phi[size_t(f)]);
                }
                w.writeRows("/faces/phi", h5::DType::F64, L.nFaces, 1, fg, ph.data());
            }
            // çözücü durumu (global değerler her rank'ta aynı; rank 0 yazar)
            const Residuals& r = S.lastResiduals();
            w.attr("/solver", "inflow_mass", S.inflowMass_);
            w.attr("/solver", "residual_Ux", r.U[0]);
            w.attr("/solver", "residual_Uy", r.U[1]);
            w.attr("/solver", "residual_Uz", r.U[2]);
            w.attr("/solver", "residual_p", r.p);
            w.attr("/solver", "residual_T", r.T);
            w.attr("/solver", "residual_continuity", r.cont);
            w.attr("/solver", "residual_k", r.k);
            w.attr("/solver", "residual_omega", r.omega);
            w.attr("/solver", "pressure_iterations", std::int64_t(r.pIters));
            w.strings("/solver/history", S.history());
            w.close();
        }
        std::string err;
        if (lead) {
            try {
                replaceFile(tmp, finalPath);
            } catch (const std::exception& e) {
                err = e.what();
            }
        }
        agree(L.comm, err);
        lastWritten = S.iterationsDone();
        if (cs.h5.xdmf && finalPath == dataPath) {
            err.clear();
            if (lead) {
                try {
                    writeXdmf();
                } catch (const std::exception& e) {
                    err = e.what();
                }
            }
            agree(L.comm, err);
        }
    }

    // ------------------------------------------------------------------------------------- XDMF (rank 0)
    void writeXdmf() {
        std::int64_t topoLen = 0;
        {
            h5::File f = h5::File::openReadOnly(casePath);
            if (!f.exists("/mesh/xdmf_topology")) return;   // vaka dosyası xdmf=false ile yazılmış
            topoLen = f.rows("/mesh/xdmf_topology");
        }
        const std::string cf = baseName(casePath), df = baseName(dataPath);
        std::ostringstream o;
        o << "<?xml version=\"1.0\" ?>\n";
        o << "<!-- OSCAR Private " << g_version << " (" << g_commit << "): ağ " << cf << ", alanlar " << df << " -->\n";
        o << "<Xdmf Version=\"3.0\">\n <Domain>\n  <Grid Name=\"" << cs.h5.name << "\" GridType=\"Uniform\">\n";
        o << "   <Time Value=\"" << S.iterationsDone() << "\"/>\n";
        o << "   <Topology TopologyType=\"Mixed\" NumberOfElements=\"" << L.nCells << "\">\n";
        o << "    <DataItem Dimensions=\"" << topoLen << "\" NumberType=\"Int\" Precision=\"8\" Format=\"HDF\">" << cf
          << ":/mesh/xdmf_topology</DataItem>\n   </Topology>\n";
        o << "   <Geometry GeometryType=\"XYZ\">\n    <DataItem Dimensions=\"" << L.nPoints
          << " 3\" NumberType=\"Float\" Precision=\"8\" Format=\"HDF\">" << cf << ":/mesh/points</DataItem>\n   </Geometry>\n";
        auto attr = [&](const std::string& name, const std::string& dset, bool vec) {
            o << "   <Attribute Name=\"" << name << "\" AttributeType=\"" << (vec ? "Vector" : "Scalar") << "\" Center=\"Cell\">\n";
            o << "    <DataItem Dimensions=\"" << L.nCells << (vec ? " 3" : "") << "\" NumberType=\"Float\" Precision=\"8\" Format=\"HDF\">"
              << df << ":" << dset << "</DataItem>\n   </Attribute>\n";
        };
        attr("U", "/cells/U", true);
        attr("p", "/cells/p", false);
        if (cs.energy) attr("T", "/cells/T", false);
        if (S.turbulent()) {
            attr("k", "/cells/k", false);
            attr("omega", "/cells/omega", false);
            attr("mut", "/cells/mut", false);
            for (CellField<scalar>* F : S.turbModel_->restartFields()) attr(F->name(), "/cells/" + F->name(), false);
        }
        o << "  </Grid>\n </Domain>\n</Xdmf>\n";
        const std::string tmp = xmfPath + ".tmp";
        {
            std::ofstream f(tmp, std::ios::binary);
            if (!f) throw Error("XDMF dosyası yazılamadı: " + tmp);
            f << o.str();
        }
        replaceFile(tmp, xmfPath);
    }

    // ------------------------------------------------------------------------------------- restart
    void restart() {   // TOPLU
        ensureHashes();
        const std::string& path = cs.restartFile;
        const Mesh& M = m();
        const bool turb = S.turbulent();
        std::vector<CellField<scalar>*> extras = turb ? S.turbModel_->restartFields() : std::vector<CellField<scalar>*>{};
        // 1) okuma (iletişimsiz; hata toplu karara)
        std::string err;
        std::vector<std::string> names;          // sağlaması denetlenecek veri kümeleri
        std::vector<std::uint64_t> partial;      // katkı satırlarının kısmi sağlamaları
        std::vector<std::string> expected;
        // okunan değerler (atama sağlama denetiminden sonra)
        std::vector<Vec3> U, gradP, Ub;
        std::vector<scalar> p, T, pb, Tb, qW, k, om, mut, kb, omb, mutb, ypb, kW, phi;
        std::vector<std::vector<scalar>> exC(extras.size()), exB(extras.size());
        std::int64_t iteration = 0, writerRanks = 0;
        std::string writerCommit;
        double inflow = 0;
        Residuals res;
        std::vector<std::string> history;
        try {
            if (!exists(path)) throw Error("restart dosyası bulunamadı: '" + path + "'");
            GlobalReader R(path, L);
            const h5::File& F = R.file();
            auto need = [&](const char* a) {
                if (!F.hasAttr("/", a)) throw Error("restart: '" + path + "' bir OSCAR veri dosyası değil (kök özniteliği '" + a + "' yok)");
            };
            need("format");
            if (F.attrString("/", "format") != kFormat) throw Error("restart: '" + path + "' biçimi " + kFormat + " değil");
            need("kind");
            if (F.attrString("/", "kind") != "data")
                throw Error("restart: '" + path + "' bir veri dosyası (.odat.h5) değil (tür: " + F.attrString("/", "kind") + ")");
            need("schema_version");
            const std::int64_t sv = F.attrInt("/", "schema_version");
            if (sv > kSchemaVersion)
                throw Error("restart: '" + path + "' şema sürümü " + std::to_string(sv) + "; bu ikili en çok " + std::to_string(kSchemaVersion) +
                            " okur (daha yeni OSCAR Private ile yazılmış)");
            auto chkN = [&](const char* a, std::int64_t want) {
                need(a);
                const std::int64_t v = F.attrInt("/", a);
                if (v != want)
                    throw Error("restart: ağ uyuşmuyor: dosyada " + std::string(a) + " = " + std::to_string(v) + ", bu vakada " + std::to_string(want));
            };
            chkN("n_cells", L.nCells);
            chkN("n_faces", L.nFaces);
            chkN("n_internal_faces", L.nInternal);
            need("mesh_owner_checksum");
            if (F.attrString("/", "mesh_owner_checksum") != hashHex(hOwner) || F.attrString("/", "mesh_neighbour_checksum") != hashHex(hNbr))
                throw Error("restart: ağ topolojisi uyuşmuyor (sahip/komşu sağlaması farklı): kayıt başka bir ağla yazılmış");
            const std::string fm = F.hasAttr("/", "turbulence_model") ? F.attrString("/", "turbulence_model") : "?";
            if (fm != cs.turb.model)
                throw Error("restart: türbülans modeli uyuşmuyor (dosya: " + fm + ", vaka: " + cs.turb.model +
                            "). Model değiştirmek için restart'sız başlatın ya da aynı modelle sürdürün.");
            iteration = F.attrInt("/", "iteration");
            writerRanks = F.hasAttr("/", "writer_ranks") ? F.attrInt("/", "writer_ranks") : 0;
            writerCommit = F.hasAttr("/", "git_commit") ? F.attrString("/", "git_commit") : "?";
            // okuma yardımcıları: değerler yerel sırada; kısmi sağlama katkı satırlarıyla
            const std::vector<std::int64_t> cg = cellGids(), bg = boundaryGids();
            auto rd = [&](const std::string& dset, int nc, const std::vector<std::int64_t>& g, void* out) {
                if (!F.exists(dset)) throw Error("restart: '" + path + "' içinde '" + dset + "' yok");
                R.readRows(dset, h5::DType::F64, nc, g, out);
                names.push_back(dset);
                partial.push_back(partialHash(g, out, size_t(nc) * 8));
                expected.push_back(R.expectedHash(dset));
            };
            const size_t nC = size_t(L.nLocalCells), nBp = bg.size();
            U.resize(nC);
            gradP.resize(nC);
            p.resize(nC);
            T.resize(nC);
            Ub.resize(nBp);
            pb.resize(nBp);
            Tb.resize(nBp);
            qW.resize(nBp);
            rd("/cells/U", 3, cg, U.data());
            rd("/cells/p", 1, cg, p.data());
            rd("/cells/T", 1, cg, T.data());
            rd("/cells/gradP", 3, cg, gradP.data());
            rd("/boundary/U", 3, bg, Ub.data());
            rd("/boundary/p", 1, bg, pb.data());
            rd("/boundary/T", 1, bg, Tb.data());
            rd("/boundary/qWall", 1, bg, qW.data());
            if (turb) {
                k.resize(nC);
                om.resize(nC);
                mut.resize(nC);
                kb.resize(nBp);
                omb.resize(nBp);
                mutb.resize(nBp);
                ypb.resize(nBp);
                kW.resize(nBp);
                rd("/cells/k", 1, cg, k.data());
                rd("/cells/omega", 1, cg, om.data());
                rd("/cells/mut", 1, cg, mut.data());
                rd("/boundary/k", 1, bg, kb.data());
                rd("/boundary/omega", 1, bg, omb.data());
                rd("/boundary/mut", 1, bg, mutb.data());
                rd("/boundary/yPlus", 1, bg, ypb.data());
                rd("/boundary/kWall", 1, bg, kW.data());
                for (size_t e = 0; e < extras.size(); ++e) {
                    exC[e].resize(nC);
                    exB[e].resize(nBp);
                    rd("/cells/" + extras[e]->name(), 1, cg, exC[e].data());
                    rd("/boundary/" + extras[e]->name(), 1, bg, exB[e].data());
                }
            }
            {   // phi: tüm yerel yüzler okunur (işlemci yüzleri iki tarafta); sağlama yalnız sahip olunan yüzlerle
                std::vector<std::int64_t> fg(static_cast<size_t>(L.nLocalFaces));
                for (label f = 0; f < L.nLocalFaces; ++f) fg[size_t(f)] = L.face(f);
                if (!F.exists("/faces/phi")) throw Error("restart: '" + path + "' içinde '/faces/phi' yok");
                std::vector<scalar> gv(fg.size());
                R.readRows("/faces/phi", h5::DType::F64, 1, fg, gv.data());
                phi.resize(fg.size());
                std::vector<std::int64_t> og;
                std::vector<scalar> ov;
                for (label f = 0; f < L.nLocalFaces; ++f) phi[size_t(f)] = L.flip(f) > 0 ? gv[size_t(f)] : -gv[size_t(f)];
                for (label f : L.ownedFaces) {
                    og.push_back(fg[size_t(f)]);
                    ov.push_back(gv[size_t(f)]);
                }
                names.push_back("/faces/phi");
                partial.push_back(partialHash(og, ov.data(), 8));
                expected.push_back(R.expectedHash("/faces/phi"));
            }
            inflow = F.attrDouble("/solver", "inflow_mass");
            res.U[0] = F.attrDouble("/solver", "residual_Ux");
            res.U[1] = F.attrDouble("/solver", "residual_Uy");
            res.U[2] = F.attrDouble("/solver", "residual_Uz");
            res.p = F.attrDouble("/solver", "residual_p");
            res.T = F.attrDouble("/solver", "residual_T");
            res.cont = F.attrDouble("/solver", "residual_continuity");
            res.k = F.attrDouble("/solver", "residual_k");
            res.omega = F.attrDouble("/solver", "residual_omega");
            res.pIters = int(F.attrInt("/solver", "pressure_iterations"));
            history = F.readStrings("/solver/history");
        } catch (const std::exception& e) {
            err = e.what();
        }
        agree(L.comm, err);
        // 2) sağlamalar (TOPLU)
        const std::vector<std::uint64_t> tot = reduceHashes(L.comm, partial);
        for (size_t i = 0; i < names.size(); ++i)
            if (!expected[i].empty() && expected[i] != hashHex(tot[i]))
                throw Error("restart: '" + path + ":" + names[i] + "' sağlaması uyuşmuyor (dosya " + expected[i] + ", okunan " +
                            hashHex(tot[i]) + "): dosya bozuk");
        // 3) atama
        S.U = std::move(U);
        S.gradP_ = std::move(gradP);
        S.p = std::move(p);
        S.T = std::move(T);
        const label nIl = L.nLocalInternal;
        for (label f = nIl; f < L.nLocalPhys; ++f) {
            const size_t bl = size_t(f - nIl);
            S.Ub[bl] = Ub[bl];
            S.pb[bl] = pb[bl];
            S.Tb[bl] = Tb[bl];
            S.qWall[bl] = qW[bl];
            if (turb) {
                S.kb[bl] = kb[bl];
                S.omegab[bl] = omb[bl];
                S.mutb[bl] = mutb[bl];
                S.yPlusb[bl] = ypb[bl];
                S.kWall_[bl] = kW[bl];
                for (size_t e = 0; e < extras.size(); ++e) extras[e]->boundary()[bl] = exB[e][bl];
            }
        }
        if (turb) {
            S.k = std::move(k);
            S.omega = std::move(om);
            S.mut = std::move(mut);
            for (size_t e = 0; e < extras.size(); ++e) extras[e]->internal() = std::move(exC[e]);
        }
        S.phi = std::move(phi);
        S.inflowMass_ = inflow;
        S.res_ = res;
        S.history_ = std::move(history);
        S.iterStart_ = int(iteration);
        S.iter_ = int(iteration);
        S.converged_ = false;
        S.restarted_ = true;
        if (par) par->haloCells(S.mut, S.haloMut_, partag::kTurbulence);   // H0 ile aynı (TOPLU; laminerde mut = 0)
        (void)M;
        info = "Restart: " + path + " (iterasyon " + std::to_string(iteration) + "; " + std::to_string(writerRanks) +
               " rank'la yazılmış, commit " + writerCommit + "; bu koşu " + std::to_string(L.nRanks) + " rank)";
    }
};

H5Session::H5Session(Solver& s, CaseSpec& cs, ParContext* par) : d_(new Impl(s, cs, par)) {}
H5Session::~H5Session() = default;

bool H5Session::restartRequested() const { return !d_->cs.restartFile.empty(); }
bool H5Session::enabled() const { return d_->cs.h5.enabled; }

void H5Session::restart() {
    if (!restartRequested()) return;
    d_->restart();
    if (d_->lead) {
        std::printf("%s\n", d_->info.c_str());
        std::fflush(stdout);
    }
}

void H5Session::begin() {
    if (!enabled()) return;
    d_->writeCase();
    Impl* d = d_.get();
    const int every = d->cs.h5.writeInterval;
    if (every > 0) {
        std::function<void(int)> prev = d->S.onIteration;
        d->S.onIteration = [d, prev, every](int it) {
            if (prev) prev(it);
            if (it % every != 0) return;
            if (d->cs.h5.keep > 0) {
                char num[32];
                std::snprintf(num, sizeof num, "-%06d", it);
                const std::string p = d->cs.outputDir + "/" + d->cs.h5.name + num + ".odat.h5";
                d->writeData(p);
                d->numbered.push_back(p);
                while (int(d->numbered.size()) > d->cs.h5.keep) {
                    if (d->lead) std::remove(d->numbered.front().c_str());   // yalnız bu koşunun yazdığı ara kayıtlar
                    d->numbered.pop_front();
                }
            } else {
                d->writeData(d->dataPath);
            }
        };
    }
    if (d_->lead) {
        std::printf("HDF5 kayıt: %s (vaka), %s (veri%s; yazım: %s)\n", d_->casePath.c_str(), d_->dataPath.c_str(),
                    every > 0 ? (", her " + std::to_string(every) + " iterasyonda").c_str() : ", koşu sonunda",
                    d_->writerMode.c_str());
        std::fflush(stdout);
    }
}

void H5Session::finish() {
    if (!enabled()) return;
    if (d_->lastWritten == d_->S.iterationsDone() && d_->cs.h5.keep == 0) return;   // son iterasyon zaten yazıldı
    d_->writeData(d_->dataPath);
}

std::string H5Session::summaryLine() const { return d_->info; }

// ================================================================================================= .ocas.h5 -> Mesh
Mesh readOcasMesh(const std::string& path) {
    h5::File f = h5::File::openReadOnly(path);
    if (!f.hasAttr("/", "format") || f.attrString("/", "format") != kFormat || f.attrString("/", "kind") != "case")
        throw Error("mesh: '" + path + "' bir OSCAR vaka dosyası (.ocas.h5) değil");
    if (f.attrInt("/", "schema_version") > kSchemaVersion) throw Error("mesh: '" + path + "' şema sürümü bu ikiliden yeni");
    Mesh m;
    const std::int64_t nP = f.rows("/mesh/points"), nF = f.rows("/mesh/owner"), nI = f.rows("/mesh/neighbour");
    m.points.resize(static_cast<size_t>(nP));
    f.readRows("/mesh/points", h5::DType::F64, 0, nP, 3, m.points.data());
    std::vector<std::int64_t> off(static_cast<size_t>(nF) + 1);
    f.readRows("/mesh/faces_offsets", h5::DType::I64, 0, nF + 1, 1, off.data());
    std::vector<std::int64_t> conn(static_cast<size_t>(off.back()));
    f.readRows("/mesh/faces", h5::DType::I64, 0, off.back(), 1, conn.data());
    m.faceOffsets.assign(off.begin(), off.end());
    m.faceConn.assign(conn.begin(), conn.end());
    m.owner.resize(static_cast<size_t>(nF));
    f.readRows("/mesh/owner", h5::DType::I64, 0, nF, 1, m.owner.data());
    m.neighbour.resize(static_cast<size_t>(nI));
    f.readRows("/mesh/neighbour", h5::DType::I64, 0, nI, 1, m.neighbour.data());
    const std::vector<std::string> names = f.readStrings("/mesh/patch_names"), types = f.readStrings("/mesh/patch_types");
    const std::int64_t np = std::int64_t(names.size());
    std::vector<std::int64_t> st(static_cast<size_t>(np)), sz(static_cast<size_t>(np));
    f.readRows("/mesh/patch_start", h5::DType::I64, 0, np, 1, st.data());
    f.readRows("/mesh/patch_size", h5::DType::I64, 0, np, 1, sz.data());
    for (std::int64_t i = 0; i < np; ++i) {
        Patch pt;
        pt.name = names[size_t(i)];
        pt.type = types[size_t(i)];
        pt.start = st[size_t(i)];
        pt.size = sz[size_t(i)];
        m.patches.push_back(pt);
    }
    m.nCells = label(f.attrInt("/", "n_cells"));
    // sağlamalar (seri: tüm satırlar)
    auto chk = [&](const char* dset, const std::vector<label>& v) {
        std::vector<std::int64_t> g(v.size());
        for (size_t i = 0; i < g.size(); ++i) g[i] = std::int64_t(i);
        const std::string want = f.hasAttr(dset, "oscar_checksum") ? f.attrString(dset, "oscar_checksum") : "";
        if (!want.empty() && want != hashHex(partialHash(g, v.data(), 8)))
            throw Error("mesh: '" + path + ":" + dset + "' sağlaması uyuşmuyor (dosya bozuk)");
    };
    chk("/mesh/owner", m.owner);
    chk("/mesh/neighbour", m.neighbour);
    return m;
}

}  // namespace oscar

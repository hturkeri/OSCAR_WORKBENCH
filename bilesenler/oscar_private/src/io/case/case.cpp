#include "io/case/case.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <initializer_list>

#include "linearAlgebra/amg.hpp"   // İP-8a2: Gamg::setProcessDefaults
#include "models/turbulence/TurbulenceModel.hpp"   // kayıtlı model adları
#include "models/turbulence/wallTreatments/WallTreatment.hpp"

namespace oscar {

const char* flowBcName(FlowBc b) {
    switch (b) {
        case FlowBc::Wall: return "wall";
        case FlowBc::VelocityInlet: return "velocity-inlet";
        case FlowBc::MassFlowInlet: return "mass-flow-inlet";
        case FlowBc::Pressure: return "pressure";
        case FlowBc::Symmetry: return "symmetry";
        case FlowBc::Empty: return "empty";
    }
    return "?";
}

const char* thermalBcName(ThermalBc b) {
    switch (b) {
        case ThermalBc::Adiabatic: return "adiabatic";
        case ThermalBc::FixedTemperature: return "temperature";
        case ThermalBc::HeatFlux: return "heat-flux";
        case ThermalBc::Convection: return "convection";
    }
    return "?";
}

namespace {

std::string dirOf(const std::string& f) {
    size_t s = f.find_last_of("/\\");
    return s == std::string::npos ? std::string(".") : f.substr(0, s);
}

bool isAbs(const std::string& p) {
    return !p.empty() && (p[0] == '/' || p[0] == '\\' || (p.size() > 1 && p[1] == ':'));
}

std::string lower(std::string s) {
    for (auto& c : s) c = char(std::tolower((unsigned char)c));
    return s;
}

// bilinmeyen anahtar uyarısı (nesne değilse sessiz)
void checkKeys(const Json& j, const std::string& path, std::initializer_list<const char*> known,
               std::vector<std::string>& w) {
    if (!j.isObject()) return;
    for (auto& kv : j.items()) {
        bool ok = false;
        for (const char* k : known)
            if (kv.first == k) { ok = true; break; }
        if (!ok)
            w.push_back("bilinmeyen anahtar '" + (path.empty() ? kv.first : path + "." + kv.first) + "' (yok sayıldı)");
    }
}

// tamsayı anahtar: aralık denetimi (aralık dışı/NaN -> HATA); tamsayı olmayan değer kesilir (uyarı)
int getInt(const Json& j, const char* path, const char* key, int dflt, long long lo, long long hi,
           std::vector<std::string>& w) {
    if (!j.has(key)) return dflt;
    const double v = j[key].num(double(dflt));
    char buf[64];
    std::snprintf(buf, sizeof buf, "%.12g", v);
    if (!std::isfinite(v) || v < double(lo) || v > double(hi))
        throw Error(std::string(path) + "." + key + ": " + std::to_string(lo) + " ile " + std::to_string(hi) +
                    " arasında bir tamsayı olmalı (verilen: " + buf + ")");
    if (v != std::floor(v))
        w.push_back(std::string(path) + "." + key + " tamsayı olmalı; " + buf + " değeri " +
                    std::to_string((long long)v) + " olarak kesildi");
    return int(v);
}

const std::initializer_list<const char*> kBoundaryKeys = {
    "type", "velocity_magnitude", "vel_mag", "velocity", "mass_flow", "pressure", "gauge_pressure", "wall_velocity",
    "temperature", "thermal", "wall_temperature", "heat_flux", "htc", "free_stream_temperature", "t_inf",
    "turbulent_intensity", "turb_intensity_frac", "turb_intensity", "length_scale", "hydraulic_diameter",
    "viscosity_ratio", "k_value", "omega_value", "temperature_bc", "temperature_bc_params", "velocity_bc",
    "velocity_bc_params", "pressure_bc", "pressure_bc_params", "k_bc", "k_bc_params",
    "omega_bc", "omega_bc_params", "epsilon_bc", "epsilon_bc_params"};

BoundarySpec parseBoundary(const std::string& name, const Json& j) {
    BoundarySpec b;
    b.name = name;
    std::string t = lower(j.str("type", "wall"));
    if (t == "wall") b.flow = FlowBc::Wall;
    else if (t == "velocity-inlet" || t == "inlet") b.flow = FlowBc::VelocityInlet;
    else if (t == "mass-flow-inlet") b.flow = FlowBc::MassFlowInlet;
    else if (t == "pressure-outlet" || t == "outlet" || t == "pressure-inlet" || t == "pressure" || t == "opening")
        b.flow = FlowBc::Pressure;
    else if (t == "symmetry" || t == "symmetryplane") b.flow = FlowBc::Symmetry;
    else if (t == "empty") b.flow = FlowBc::Empty;
    else throw Error("sınır '" + name + "': bilinmeyen tip '" + t + "'");

    if (j.has("velocity")) {
        b.normalVelocity = false;
        b.velocity = j.vec("velocity", Vec3());
    }
    b.velocityMagnitude = j.num("velocity_magnitude", j.num("vel_mag", 0.0));
    if (j.has("velocity_magnitude") || j.has("vel_mag")) b.normalVelocity = true;
    b.massFlow = j.num("mass_flow", 0.0);
    b.pressure = j.num("pressure", j.num("gauge_pressure", 0.0));
    b.wallVelocity = j.vec("wall_velocity", Vec3());
    b.temperature = j.num("temperature", 300.0);
    b.turbIntensity = j.num("turbulent_intensity", j.num("turb_intensity_frac", -1.0));
    if (j.has("turb_intensity")) b.turbIntensity = j.num("turb_intensity", 5.0) / 100.0;   // yüzde cinsinden
    b.turbLength = j.num("length_scale", -1.0);
    if (b.turbLength < 0 && j.has("hydraulic_diameter")) b.turbLength = 0.07 * j.num("hydraulic_diameter", 0.1);
    // İP-F2: viskozite oranı ve doğrudan k / ω değerleri (verilirse pozitif ve sonlu olmalı)
    auto positive = [&](const char* key) {
        if (!j.has(key)) return -1.0;
        const double v = j[key].num(-1.0);
        if (!std::isfinite(v) || !(v > 0.0))
            throw Error("sınır '" + name + "': " + key + " pozitif bir sayı olmalı");
        return v;
    };
    b.viscosityRatio = positive("viscosity_ratio");
    b.kValue = positive("k_value");
    b.omegaValue = positive("omega_value");

    b.temperatureBc = j.str("temperature_bc", "");   // model adı: harfe duyarlı (kayıtlı adla birebir)
    b.velocityBc = j.str("velocity_bc", "");
    b.pressureBc = j.str("pressure_bc", "");
    b.kBc = j.str("k_bc", "");
    b.omegaBc = j.str("omega_bc", "");
    b.epsilonBc = j.str("epsilon_bc", "");
    auto params = [&](const char* key, Json& dst) {   // kullanıcı modelinin serbest parametre nesnesi
        if (!j.has(key)) return;
        if (!j[key].isObject()) throw Error("sınır '" + name + "': " + key + " bir JSON nesnesi ({...}) olmalı");
        dst = j[key];
    };
    params("temperature_bc_params", b.temperatureBcParams);
    params("velocity_bc_params", b.velocityBcParams);
    params("pressure_bc_params", b.pressureBcParams);
    params("k_bc_params", b.kBcParams);
    params("omega_bc_params", b.omegaBcParams);
    params("epsilon_bc_params", b.epsilonBcParams);
    std::string th = lower(j.str("thermal", ""));
    if (b.flow == FlowBc::Wall) {
        if (th.empty() || th == "adiabatic") b.thermal = ThermalBc::Adiabatic;
        else if (th == "temperature" || th == "fixed-temperature") {
            b.thermal = ThermalBc::FixedTemperature;
            b.temperature = j.num("wall_temperature", b.temperature);
        } else if (th == "heat-flux") {
            b.thermal = ThermalBc::HeatFlux;
            b.heatFlux = j.num("heat_flux", 0.0);
        } else if (th == "convection") {
            b.thermal = ThermalBc::Convection;
            b.htc = j.num("htc", 10.0);
            b.tInf = j.num("free_stream_temperature", j.num("t_inf", 300.0));
        } else {
            throw Error("sınır '" + name + "': bilinmeyen ısıl koşul '" + th + "'");
        }
        // heat-flux 0 ile adyabatik aynıdır
    } else if (b.flow == FlowBc::VelocityInlet || b.flow == FlowBc::MassFlowInlet) {
        b.thermal = ThermalBc::FixedTemperature;
    } else {
        b.thermal = ThermalBc::Adiabatic;   // basınç: çıkışta sıfır gradyan, geri akışta 'temperature'
    }
    return b;
}

bool oneOf(const std::string& v, std::initializer_list<const char*> set) {
    for (const char* k : set)
        if (v == k) return true;
    return false;
}

// İP-F2: output.reports = [{name, kind, operation, field, patch | patches}]
void parseReports(const Json& arr, CaseSpec& c, std::vector<std::string>& lw) {
    if (arr.isNull()) return;
    if (!arr.isArray()) throw Error("output.reports: dizi ([{...}, ...]) olmalı");
    for (size_t i = 0; i < arr.size(); ++i) {
        const Json& j = arr[i];
        const std::string path = "output.reports[" + std::to_string(i) + "]";
        if (!j.isObject()) throw Error(path + ": nesne olmalı");
        checkKeys(j, path, {"name", "kind", "operation", "field", "patch", "patches"}, lw);
        ReportSpec rs;
        rs.name = j.str("name", "");
        if (rs.name.empty() || rs.name == "." || rs.name == ".." ||
            rs.name.find_first_of("/\\:*?\"<>|") != std::string::npos)
            throw Error(path + ".name: boş olmayan, yol ayırıcısı içermeyen bir ad olmalı (dizin adı olur)");
        for (const ReportSpec& o : c.reports)
            if (lower(o.name) == lower(rs.name)) throw Error(path + ".name: '" + rs.name + "' adı birden çok raporda");
        const std::string where = path + " ('" + rs.name + "')";
        rs.kind = lower(j.str("kind", "surface"));
        rs.operation = lower(j.str("operation", rs.kind == "force" ? "force" : ""));
        if (rs.kind == "surface") {
            if (!oneOf(rs.operation, {"area-weighted-average", "mass-weighted-average", "mass-flow-rate",
                                      "volume-flow-rate", "integral", "sum", "min", "max", "facet-average",
                                      "uniformity-index", "area"}))
                throw Error(where + ".operation: yüzey işlemi tanınmadı: '" + rs.operation + "'");
        } else if (rs.kind == "volume") {
            if (!oneOf(rs.operation, {"volume-average", "volume-integral", "mass-weighted-average", "min", "max"}))
                throw Error(where + ".operation: hacim işlemi tanınmadı: '" + rs.operation + "'");
        } else if (rs.kind == "force") {
            if (rs.operation != "force") throw Error(where + ".operation: kuvvet raporunda yalnız 'force'");
        } else {
            throw Error(where + ".kind: surface | volume | force");
        }
        // yamalar
        if (j.has("patch")) {
            if (!j["patch"].isString() || j["patch"].str("").empty()) throw Error(where + ".patch: yama adı olmalı");
            rs.patches.push_back(j["patch"].str(""));
        }
        if (j.has("patches")) {
            const Json& pj = j["patches"];
            if (!pj.isArray()) throw Error(where + ".patches: yama adları dizisi olmalı");
            for (const Json& e : pj.elements()) {
                if (!e.isString() || e.str("").empty()) throw Error(where + ".patches: yama adları dizisi olmalı");
                if (std::find(rs.patches.begin(), rs.patches.end(), e.str("")) == rs.patches.end())
                    rs.patches.push_back(e.str(""));
            }
        }
        if (rs.kind == "surface" && rs.patches.size() != 1)
            throw Error(where + ": yüzey raporu tek bir yama ister ('patch')");
        if (rs.kind == "force" && rs.patches.empty()) throw Error(where + ": kuvvet raporu en az bir yama ister ('patches')");
        if (rs.kind == "volume" && !rs.patches.empty()) {
            lw.push_back(where + ": hacim raporunda patch/patches yok sayıldı (tüm hacim)");
            rs.patches.clear();
        }
        // alan
        const std::string fld = j.str("field", "");
        if (rs.kind == "force" || rs.operation == "area") {
            if (!fld.empty()) lw.push_back(where + ": '" + rs.operation + "' işleminde field yok sayıldı");
        } else if (rs.operation == "mass-flow-rate" || rs.operation == "volume-flow-rate") {
            if (!fld.empty() && fld != "phi") lw.push_back(where + ": debi işlemi phi üzerinden; field '" + fld + "' yok sayıldı");
            rs.field = "phi";
        } else {
            if (fld.empty()) throw Error(where + ".field: alan adı gerekli (p | U | T | k | omega | nut | phi)");
            if (!oneOf(fld, {"p", "U", "T", "k", "omega", "nut", "phi"}))
                throw Error(where + ".field: tanınmayan alan '" + fld + "' (p | U | T | k | omega | nut | phi)");
            if (fld == "phi" && rs.kind == "volume") throw Error(where + ".field: phi yüz alanıdır; hacim raporunda kullanılamaz");
            rs.field = fld;
        }
        // alanın bu fizikte bulunup bulunmadığı: yoksa rapor atlanır (uyarı)
        const std::string& f = rs.field;
        const char* why = nullptr;
        if ((f == "p" || f == "U" || f == "phi" || rs.kind == "force") && !c.flow) why = "akış kapalı";
        else if (f == "T" && !c.energy) why = "enerji kapalı (T yok)";
        else if ((f == "k" || f == "omega" || f == "nut") && !c.turb.on()) why = "laminer akış (türbülans alanı yok)";
        if (why) {
            lw.push_back(where + ": " + why + "; rapor yazılmayacak");
            continue;
        }
        c.reports.push_back(rs);
    }
}

}  // namespace

std::string CaseSpec::peekOutputDir(const std::string& file) {
    try {
        Json j = Json::parseFile(file);
        if (!j.isObject()) return "";
        std::string d = j["output"].str("dir", "results");
        if (d.empty()) d = "results";
        return isAbs(d) ? d : dirOf(file) + "/" + d;
    } catch (...) {
        return "";
    }
}

CaseSpec CaseSpec::load(const std::string& file) {
    CaseSpec c;
    c.raw = Json::parseFile(file);
    c.caseDir = dirOf(file);
    c.caseFile = file;
    const Json& r = c.raw;
    if (!r.isObject()) throw Error("vaka dosyasının kökü bir JSON nesnesi olmalı ({ ... }): " + file);
    std::vector<std::string>& lw = c.loadWarnings;
    // bilinen anahtar kümelerine göre bilinmeyen anahtar denetimi (iç içe bloklar dahil)
    checkKeys(r, "", {"schema", "mesh", "physics", "fluid", "turbulence", "initial", "boundaries", "numerics",
                      "control", "output", "restart"}, lw);
    checkKeys(r["restart"], "restart", {"file"}, lw);
    checkKeys(r["mesh"], "mesh", {"type", "scale", "path", "n", "min", "max", "grading", "faces", "types", "skew", "zigzag"}, lw);
    checkKeys(r["mesh"]["faces"], "mesh.faces", {"xmin", "xmax", "ymin", "ymax", "zmin", "zmax"}, lw);
    checkKeys(r["physics"], "physics", {"flow", "energy", "heat_source", "turbulence"}, lw);
    checkKeys(r["fluid"], "fluid", {"rho", "mu", "cp", "k"}, lw);
    checkKeys(r["turbulence"], "turbulence", {"intensity", "length_scale", "prt", "E", "kappa", "wall_strain_correction",
                                              "wall_function", "omega_wall", "wall_distance", "model_params",
                                              "wall_treatment", "production_limiter"}, lw);
    checkKeys(r["initial"], "initial", {"velocity", "pressure", "temperature", "k", "omega"}, lw);
    checkKeys(r["numerics"], "numerics", {"algorithm", "convection", "limit_gradients", "relax", "non_orth_correctors",
                                          "pressure_solver", "p_rel_tol", "skew_correction",
                                          "amg_aggregation", "amg_coarse_scaling", "amg_smoother"}, lw);   // İP-8a2/İP-8t: amg_*
    checkKeys(r["numerics"]["skew_correction"], "numerics.skew_correction", {"enabled", "limit", "bound"}, lw);
    checkKeys(r["numerics"]["relax"], "numerics.relax", {"U", "p", "T", "turbulence", "k"}, lw);
    checkKeys(r["control"], "control", {"iterations", "tolerance", "write_interval", "log_interval"}, lw);
    checkKeys(r["control"]["tolerance"], "control.tolerance", {"U", "p", "T", "continuity", "turbulence", "k"}, lw);
    checkKeys(r["output"], "output", {"dir", "vtu", "foam", "reports", "hdf5"}, lw);
    checkKeys(r["output"]["hdf5"], "output.hdf5", {"enabled", "name", "write_interval", "xdmf", "compression", "aggregators", "keep"}, lw);
    checkKeys(r["output"]["foam"], "output.foam", {"enabled", "format", "pressure", "operating_pressure", "case_dir", "keep"}, lw);
    if (r["boundaries"].isObject())
        for (auto& kv : r["boundaries"].items()) {
            checkKeys(kv.second, "boundaries." + kv.first, kBoundaryKeys, lw);
            const Json& bj = kv.second;
            if (bj.has("viscosity_ratio") && (bj.has("length_scale") || bj.has("hydraulic_diameter")))
                lw.push_back("boundaries." + kv.first + ": viscosity_ratio verildi; length_scale/hydraulic_diameter "
                             "ω için kullanılmaz");
            if (bj.has("k_value") && (bj.has("turb_intensity") || bj.has("turbulent_intensity") || bj.has("turb_intensity_frac")))
                lw.push_back("boundaries." + kv.first + ": k_value verildi; türbülans şiddeti k için kullanılmaz");
        }
    std::string schema = r.str("schema", "oscar-private-case/1");
    if (schema.rfind("oscar-private-case/", 0) != 0) throw Error("vaka şeması tanınmadı: " + schema);

    const Json& ph = r["physics"];
    c.flow = ph.boolean("flow", true);
    c.energy = ph.boolean("energy", false);
    c.heatSource = ph.num("heat_source", 0.0);
    c.turb.model = ph.str("turbulence", "laminar");
    if (c.turb.model == "kOmegaSST" || c.turb.model == "sst" || c.turb.model == "k-omega") c.turb.model = "k-omega-sst";
    if (c.turb.model != "laminar" && !ModelRegistry<TurbulenceModel>::has(c.turb.model)) {
        std::string list = "laminar";   // kayıtlı türbülans modelleri (turbulence/<model>/)
        for (const auto& n : ModelRegistry<TurbulenceModel>::names()) list += " | " + n;
        throw Error("physics.turbulence: " + list);
    }
    const Json& tu = r["turbulence"];
    c.turb.intensity = tu.num("intensity", c.turb.intensity);
    c.turb.lengthScale = tu.num("length_scale", c.turb.lengthScale);
    c.turb.prt = tu.num("prt", c.turb.prt);
    c.turb.E = tu.num("E", c.turb.E);
    c.turb.kappa = tu.num("kappa", c.turb.kappa);
    c.turb.wallStrainCorrection = tu.boolean("wall_strain_correction", c.turb.wallStrainCorrection);
    c.turb.wallFunction = lower(tu.str("wall_function", c.turb.wallFunction));
    c.turb.omegaWall = lower(tu.str("omega_wall", c.turb.omegaWall));
    c.turb.wallDistance = lower(tu.str("wall_distance", c.turb.wallDistance));
    c.turb.productionLimiter = tu.boolean("production_limiter", c.turb.productionLimiter);
    c.turb.wallTreatment = lower(tu.str("wall_treatment", c.turb.wallTreatment));
    if (c.turb.wallTreatment == "standard" || c.turb.wallTreatment == "swf") c.turb.wallTreatment = "standard-wall-functions";
    if (c.turb.wallTreatment == "enhanced" || c.turb.wallTreatment == "ewt") c.turb.wallTreatment = "enhanced-wall-treatment";
    if (!ModelRegistry<WallTreatment>::has(c.turb.wallTreatment)) {
        std::string list;   // kayıtlı duvar işlemleri (turbulence/wallTreatments/)
        for (const auto& n : ModelRegistry<WallTreatment>::names()) list += (list.empty() ? "" : " | ") + n;
        throw Error("turbulence.wall_treatment: " + list);
    }
    if (tu.has("model_params")) {
        if (!tu["model_params"].isObject()) throw Error("turbulence.model_params bir JSON nesnesi ({...}) olmalı");
        c.turb.params = tu["model_params"];
    }
    if (!(c.turb.E > 1.0) || !std::isfinite(c.turb.E)) throw Error("turbulence.E: 1'den büyük olmalı");
    if (!(c.turb.kappa > 0.0) || !std::isfinite(c.turb.kappa)) throw Error("turbulence.kappa: pozitif olmalı");
    if (c.turb.wallFunction != "spalding" && c.turb.wallFunction != "standard")
        throw Error("turbulence.wall_function: spalding | standard");
    if (c.turb.omegaWall != "wall-function" && c.turb.omegaWall != "menter")
        throw Error("turbulence.omega_wall: wall-function | menter");
    if (c.turb.wallDistance != "exact" && c.turb.wallDistance != "meshwave")
        throw Error("turbulence.wall_distance: exact | meshwave");

    const Json& fl = r["fluid"];
    c.fluid.rho = fl.num("rho", c.fluid.rho);
    c.fluid.mu = fl.num("mu", c.fluid.mu);
    c.fluid.cp = fl.num("cp", c.fluid.cp);
    c.fluid.k = fl.num("k", c.fluid.k);
    if (c.fluid.rho <= 0 || c.fluid.mu <= 0 || c.fluid.cp <= 0 || c.fluid.k <= 0)
        throw Error("malzeme özellikleri pozitif olmalı (rho, mu, cp, k)");

    const Json& in = r["initial"];
    c.U0 = in.vec("velocity", Vec3());
    c.p0 = in.num("pressure", 0.0);
    c.T0 = in.num("temperature", 300.0);
    c.k0 = in.num("k", -1.0);
    c.omega0 = in.num("omega", -1.0);

    const Json& nu = r["numerics"];
    c.num.convection = nu.str("convection", c.num.convection);
    if (c.num.convection != "upwind" && c.num.convection != "linearUpwind")
        throw Error("numerics.convection: upwind | linearUpwind");
    c.num.limitGradients = nu.boolean("limit_gradients", true);
    {
        const std::string alg = nu.str("algorithm", "SIMPLE");
        if (alg == "SIMPLEC" || alg == "simplec") c.num.simplec = true;
        else if (alg != "SIMPLE" && alg != "simple") throw Error("numerics.algorithm: SIMPLE | SIMPLEC");
        if (c.num.simplec) {
            c.num.relaxU = 0.9;
            c.num.relaxP = 1.0;
            c.num.relaxTurb = 0.9;
        }
    }
    const Json& rl = nu["relax"];
    c.num.relaxU = rl.num("U", c.num.relaxU);
    c.num.relaxP = rl.num("p", c.num.relaxP);
    c.num.relaxT = rl.num("T", c.num.relaxT);
    c.num.relaxTurb = rl.num("turbulence", rl.num("k", c.num.relaxTurb));
    if (nu.has("non_orth_correctors") && nu["non_orth_correctors"].isString()) {
        if (nu["non_orth_correctors"].str() != "auto")
            throw Error("numerics.non_orth_correctors: 0..50 tamsayı ya da \"auto\"");
        c.num.nonOrthCorrectors = -1;
    } else {
        c.num.nonOrthCorrectors = getInt(nu, "numerics", "non_orth_correctors", c.num.nonOrthCorrectors, 0, 50, lw);
    }
    c.num.pressureSolver = nu.str("pressure_solver", c.num.pressureSolver);
    c.num.solP.relTol = nu.num("p_rel_tol", c.num.solP.relTol);
    if (nu.has("skew_correction")) {   // İP-3z2: isteğe bağlı; yoksa varsayılanlar (açık, limit 0.5, bound neighbours)
        const Json& sk = nu["skew_correction"];
        if (!sk.isObject()) throw Error("numerics.skew_correction: nesne olmalı ({enabled, limit, bound})");
        c.num.skewCorrection = sk.boolean("enabled", c.num.skewCorrection);
        c.num.skewLimit = sk.num("limit", c.num.skewLimit);
        if (!std::isfinite(c.num.skewLimit) || c.num.skewLimit <= 0.0 || c.num.skewLimit > 10.0)
            throw Error("numerics.skew_correction.limit: 0 < limit <= 10 olmalı");
        c.num.skewBound = sk.str("bound", c.num.skewBound);
        if (c.num.skewBound != "none" && c.num.skewBound != "cell" && c.num.skewBound != "neighbours")
            throw Error("numerics.skew_correction.bound: none | cell | neighbours");
    }

    // İP-8a2: GAMG kümeleme kipi ve kaba seviye ölçeklemesi (isteğe bağlı). Değerler süreç varsayılanı olarak
    // Gamg'ye verilir (setOptions çağrılmamış tüm Gamg nesneleri; her load() yeniden ayarlar).
    c.num.amgAggregation = nu.str("amg_aggregation", c.num.amgAggregation);
    if (c.num.amgAggregation != "pair" && c.num.amgAggregation != "quad")
        throw Error("numerics.amg_aggregation: pair | quad");
    c.num.amgCoarseScaling = nu.boolean("amg_coarse_scaling", c.num.amgCoarseScaling);
    c.num.amgSmoother = nu.str("amg_smoother", c.num.amgSmoother);
    if (c.num.amgSmoother != "gauss-seidel" && c.num.amgSmoother != "multicolor")
        throw Error("numerics.amg_smoother: gauss-seidel | multicolor");
    {
        GamgOptions go;
        go.quadAggregation = c.num.amgAggregation == "quad";
        go.coarseScaling = c.num.amgCoarseScaling;
        go.multicolor = c.num.amgSmoother == "multicolor";
        Gamg::setProcessDefaults(go);
    }

    const Json& ct = r["control"];
    c.ctl.iterations = getInt(ct, "control", "iterations", c.ctl.iterations, 1, 100000000, lw);
    const Json& tl = ct["tolerance"];
    c.ctl.tolU = tl.num("U", c.ctl.tolU);
    c.ctl.tolP = tl.num("p", c.ctl.tolP);
    c.ctl.tolT = tl.num("T", c.ctl.tolT);
    c.ctl.tolCont = tl.num("continuity", c.ctl.tolCont);
    c.ctl.tolTurb = tl.num("turbulence", tl.num("k", c.ctl.tolTurb));
    c.ctl.writeInterval = getInt(ct, "control", "write_interval", 0, 0, 1000000000, lw);
    c.ctl.logInterval = std::max(1, getInt(ct, "control", "log_interval", 1, -1000000000, 1000000000, lw));

    const Json& out = r["output"];
    c.outputDir = out.str("dir", "results");
    if (!isAbs(c.outputDir)) c.outputDir = c.caseDir + "/" + c.outputDir;
    c.writeVtu = out.boolean("vtu", true);
    c.vtuExplicit = out.has("vtu");
    // İP-F1: output.foam = {enabled, format, pressure, operating_pressure, case_dir} (ya da true/false kısaltması)
    const Json& fo = out["foam"];
    if (fo.isBool()) {
        c.foam.enabled = fo.boolean(false);
    } else if (fo.isObject()) {
        c.foam.enabled = fo.boolean("enabled", true);
        const std::string fmt = lower(fo.str("format", "ascii"));
        if (fmt != "ascii" && fmt != "binary") throw Error("output.foam.format: ascii | binary");
        c.foam.binary = fmt == "binary";
        const std::string pm = lower(fo.str("pressure", "kinematic"));
        if (pm != "kinematic" && pm != "absolute") throw Error("output.foam.pressure: kinematic | absolute");
        c.foam.absolutePressure = pm == "absolute";
        c.foam.operatingPressure = fo.num("operating_pressure", c.foam.operatingPressure);
        if (!std::isfinite(c.foam.operatingPressure)) throw Error("output.foam.operating_pressure: sonlu bir sayı olmalı");
        if (fo.has("operating_pressure") && !c.foam.absolutePressure)
            lw.push_back("output.foam.operating_pressure yalnız pressure=\"absolute\" ile kullanılır (yok sayıldı)");
        std::string cd = fo.str("case_dir", "");
        if (!cd.empty() && !isAbs(cd)) cd = c.caseDir + "/" + cd;
        c.foam.caseDir = cd;
        c.foam.keep = getInt(fo, "output.foam", "keep", 0, 0, 1000000, lw);
    } else if (!fo.isNull()) {
        throw Error("output.foam: nesne ({\"enabled\": true, ...}) ya da true/false olmalı");
    }
    parseReports(out["reports"], c, lw);
    // HDF5 kayıt dosyaları (output.hdf5 = {enabled, name, write_interval, xdmf, compression, aggregators, keep} | true/false)
    const Json& ho = out["hdf5"];
    c.h5.writeInterval = c.ctl.writeInterval;
    if (ho.isBool()) {
        c.h5.enabled = ho.boolean(false);
    } else if (ho.isObject()) {
        c.h5.enabled = ho.boolean("enabled", true);
        c.h5.name = ho.str("name", c.h5.name);
        if (c.h5.name.empty() || c.h5.name.find_first_of("/\\:") != std::string::npos)
            throw Error("output.hdf5.name: boş olmayan, dizin ayırıcısı içermeyen bir ad olmalı (örn. \"oscar\")");
        c.h5.writeInterval = getInt(ho, "output.hdf5", "write_interval", c.ctl.writeInterval, 0, 1000000000, lw);
        c.h5.xdmf = ho.boolean("xdmf", c.h5.xdmf);
        c.h5.compression = getInt(ho, "output.hdf5", "compression", c.h5.compression, 0, 9, lw);
        c.h5.aggregators = getInt(ho, "output.hdf5", "aggregators", 0, 0, 100000, lw);
        c.h5.keep = getInt(ho, "output.hdf5", "keep", 0, 0, 1000000, lw);
    } else if (!ho.isNull()) {
        throw Error("output.hdf5: nesne ({\"enabled\": true, ...}) ya da true/false olmalı");
    }
    if (c.ctl.writeInterval > 0 && !c.h5.enabled)
        lw.push_back("control.write_interval yalnız output.hdf5 açıkken ara kayıt yazar (yok sayıldı)");
    // restart: {"file": "<yol>.odat.h5"} (komut satırındaki --restart buna üstün gelir)
    const Json& rs = r["restart"];
    if (rs.isObject() && rs.has("file")) {
        std::string rf = rs.str("file", "");
        if (!rf.empty() && !isAbs(rf)) rf = c.caseDir + "/" + rf;
        c.restartFile = rf;
    } else if (!rs.isNull() && !rs.isObject()) {
        throw Error("restart: {\"file\": \"results/oscar.odat.h5\"} biçiminde nesne olmalı");
    }
    return c;
}

Mesh CaseSpec::loadMesh() const {
    const Json& mj = raw["mesh"];
    std::string type = mj.str("type", "polyMesh");
    Mesh m;
    if (type == "box") {
        const Json& nj = mj["n"];
        if (!nj.isArray() || nj.size() != 3) throw Error("mesh.n: [nx, ny, nz] biçiminde 3 tamsayı gerekli (box ağı)");
        double prod = 1;
        for (size_t i = 0; i < 3; ++i) {
            const double v = nj[i].num(0.0);
            if (!std::isfinite(v) || v < 1 || v > 1e6 || v != std::floor(v))
                throw Error("mesh.n[" + std::to_string(i) + "]: 1 ile 1000000 arasında tamsayı olmalı (verilen: " +
                            nj[i].str("?") + ")");
            prod *= v;
        }
        if (prod > 3e8) throw Error("mesh.n: toplam hücre sayısı çok büyük (en çok 300 milyon)");
        m = makeBoxMesh(mj);
    } else if (type == "polyMesh") {
        std::string p = mj.str("path", "constant/polyMesh");
        if (!isAbs(p)) p = caseDir + "/" + p;
        m = readPolyMesh(p);
    } else if (type == "ocas") {   // HDF5 vaka dosyası (.ocas.h5; output.hdf5 ile yazılır): ağ global sırada
        std::string p = mj.str("path", "");
        if (p.empty()) throw Error("mesh.path: .ocas.h5 dosyasının yolu gerekli (mesh.type = \"ocas\")");
        if (!isAbs(p)) p = caseDir + "/" + p;
        m = readOcasMesh(p);
    } else {
        throw Error("mesh.type: polyMesh | box | ocas");
    }
    m.scale(mj.num("scale", 1.0));
    m.check();
    m.computeGeometry();
    return m;
}

void CaseSpec::bind(const Mesh& m, std::vector<std::string>& warnings) {
    const Json& bj = raw["boundaries"];
    boundaries.clear();
    for (auto& p : m.patches) {
        BoundarySpec b;
        if (bj.has(p.name)) {
            b = parseBoundary(p.name, bj[p.name]);
        } else if (p.type == "empty") {
            b.name = p.name;
            b.flow = FlowBc::Empty;
        } else if (p.type == "symmetry" || p.type == "symmetryPlane") {
            b.name = p.name;
            b.flow = FlowBc::Symmetry;
        } else if (bj.has("default")) {
            b = parseBoundary(p.name, bj["default"]);
            warnings.push_back("sınır '" + p.name + "' için koşul yok; \"default\" kullanıldı (" + flowBcName(b.flow) + ")");
        } else {
            b.name = p.name;
            b.flow = FlowBc::Wall;
            if (p.size > 0) warnings.push_back("sınır '" + p.name + "' için koşul yok; adyabatik kaymaz duvar varsayıldı");
        }
        if (p.type == "empty" && b.flow != FlowBc::Empty) {
            warnings.push_back("yama '" + p.name + "' ağda 'empty'; koşul empty'e çevrildi");
            b.flow = FlowBc::Empty;
        }
        if (b.flow == FlowBc::Empty && p.type != "empty" && p.size > 0)
            warnings.push_back("yama '" + p.name + "' empty sayılıyor (2B): yüzleri denkleme katılmaz");
        boundaries.push_back(b);
    }
    for (auto& kv : bj.items())
        if (kv.first != "default" && m.patchIndex(kv.first) < 0)
            warnings.push_back("vakadaki sınır '" + kv.first + "' ağda yok (yok sayıldı)");
}

}  // namespace oscar

#include "case.hpp"

#include <algorithm>
#include <cctype>
#include <cmath>
#include <cstdio>
#include <initializer_list>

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
    "turbulent_intensity", "turb_intensity_frac", "turb_intensity", "length_scale", "hydraulic_diameter"};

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
    const Json& r = c.raw;
    if (!r.isObject()) throw Error("vaka dosyasının kökü bir JSON nesnesi olmalı ({ ... }): " + file);
    std::vector<std::string>& lw = c.loadWarnings;
    // bilinen anahtar kümelerine göre bilinmeyen anahtar denetimi (iç içe bloklar dahil)
    checkKeys(r, "", {"schema", "mesh", "physics", "fluid", "turbulence", "initial", "boundaries", "numerics",
                      "control", "output"}, lw);
    checkKeys(r["mesh"], "mesh", {"type", "scale", "path", "n", "min", "max", "grading", "faces", "types", "skew"}, lw);
    checkKeys(r["mesh"]["faces"], "mesh.faces", {"xmin", "xmax", "ymin", "ymax", "zmin", "zmax"}, lw);
    checkKeys(r["physics"], "physics", {"flow", "energy", "heat_source", "turbulence"}, lw);
    checkKeys(r["fluid"], "fluid", {"rho", "mu", "cp", "k"}, lw);
    checkKeys(r["turbulence"], "turbulence", {"intensity", "length_scale", "prt", "E", "kappa", "wall_strain_correction",
                                              "wall_function", "omega_wall"}, lw);
    checkKeys(r["initial"], "initial", {"velocity", "pressure", "temperature", "k", "omega"}, lw);
    checkKeys(r["numerics"], "numerics", {"convection", "limit_gradients", "relax", "non_orth_correctors",
                                          "pressure_solver", "p_rel_tol"}, lw);
    checkKeys(r["numerics"]["relax"], "numerics.relax", {"U", "p", "T", "turbulence", "k"}, lw);
    checkKeys(r["control"], "control", {"iterations", "tolerance", "write_interval", "log_interval"}, lw);
    checkKeys(r["control"]["tolerance"], "control.tolerance", {"U", "p", "T", "continuity", "turbulence", "k"}, lw);
    checkKeys(r["output"], "output", {"dir", "vtu"}, lw);
    if (r["boundaries"].isObject())
        for (auto& kv : r["boundaries"].items()) checkKeys(kv.second, "boundaries." + kv.first, kBoundaryKeys, lw);
    std::string schema = r.str("schema", "oscar-private-case/1");
    if (schema.rfind("oscar-private-case/", 0) != 0) throw Error("vaka şeması tanınmadı: " + schema);

    const Json& ph = r["physics"];
    c.flow = ph.boolean("flow", true);
    c.energy = ph.boolean("energy", false);
    c.heatSource = ph.num("heat_source", 0.0);
    c.turb.model = ph.str("turbulence", "laminar");
    if (c.turb.model == "kOmegaSST" || c.turb.model == "sst" || c.turb.model == "k-omega") c.turb.model = "k-omega-sst";
    if (c.turb.model != "laminar" && c.turb.model != "k-omega-sst")
        throw Error("physics.turbulence: laminar | k-omega-sst");
    const Json& tu = r["turbulence"];
    c.turb.intensity = tu.num("intensity", c.turb.intensity);
    c.turb.lengthScale = tu.num("length_scale", c.turb.lengthScale);
    c.turb.prt = tu.num("prt", c.turb.prt);
    c.turb.E = tu.num("E", c.turb.E);
    c.turb.kappa = tu.num("kappa", c.turb.kappa);
    c.turb.wallStrainCorrection = tu.boolean("wall_strain_correction", c.turb.wallStrainCorrection);
    c.turb.wallFunction = lower(tu.str("wall_function", c.turb.wallFunction));
    c.turb.omegaWall = lower(tu.str("omega_wall", c.turb.omegaWall));
    if (!(c.turb.E > 1.0) || !std::isfinite(c.turb.E)) throw Error("turbulence.E: 1'den büyük olmalı");
    if (!(c.turb.kappa > 0.0) || !std::isfinite(c.turb.kappa)) throw Error("turbulence.kappa: pozitif olmalı");
    if (c.turb.wallFunction != "spalding" && c.turb.wallFunction != "standard")
        throw Error("turbulence.wall_function: spalding | standard");
    if (c.turb.omegaWall != "wall-function" && c.turb.omegaWall != "menter")
        throw Error("turbulence.omega_wall: wall-function | menter");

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
    const Json& rl = nu["relax"];
    c.num.relaxU = rl.num("U", c.num.relaxU);
    c.num.relaxP = rl.num("p", c.num.relaxP);
    c.num.relaxT = rl.num("T", c.num.relaxT);
    c.num.relaxTurb = rl.num("turbulence", rl.num("k", c.num.relaxTurb));
    c.num.nonOrthCorrectors = getInt(nu, "numerics", "non_orth_correctors", c.num.nonOrthCorrectors, 0, 50, lw);
    c.num.pressureSolver = nu.str("pressure_solver", c.num.pressureSolver);
    c.num.solP.relTol = nu.num("p_rel_tol", c.num.solP.relTol);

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
    } else {
        throw Error("mesh.type: polyMesh | box");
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

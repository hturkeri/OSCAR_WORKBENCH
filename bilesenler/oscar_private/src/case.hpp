// OSCAR Private — vaka tanımı (JSON "oscar-private-case/1" şeması).
#pragma once

#include <string>
#include <vector>

#include "core.hpp"
#include "json.hpp"
#include "linsolve.hpp"
#include "mesh.hpp"

namespace oscar {

enum class FlowBc { Wall, VelocityInlet, MassFlowInlet, Pressure, Symmetry, Empty };
enum class ThermalBc { Adiabatic, FixedTemperature, HeatFlux, Convection };

struct BoundarySpec {
    std::string name;
    FlowBc flow = FlowBc::Wall;
    // hız girişi
    bool normalVelocity = true;      // true: |U| yüze dik içeri; false: vektör
    scalar velocityMagnitude = 0;
    Vec3 velocity;
    scalar massFlow = 0;             // kg/s (kütle debisi girişi)
    scalar pressure = 0;             // Pa (gauge) — basınç sınırı
    Vec3 wallVelocity;               // hareketli duvar
    // ısıl
    ThermalBc thermal = ThermalBc::Adiabatic;
    scalar temperature = 300;        // giriş / sabit sıcaklık / geri akış sıcaklığı
    scalar heatFlux = 0;             // W/m² (akışkana doğru +)
    scalar htc = 0, tInf = 300;      // taşınım: h [W/m²K], T∞
    // türbülans (giriş ve geri akış değerleri): şiddet [-], uzunluk ölçeği [m]; <0: vaka varsayılanı
    scalar turbIntensity = -1, turbLength = -1;
};

struct Turbulence {
    std::string model = "laminar";   // laminar | k-omega-sst
    scalar intensity = 0.05, lengthScale = 0.01, prt = 0.85;
    // duvar fonksiyonu sabitleri ve seçenekleri (İP-3)
    scalar E = 9.8, kappa = 0.41;               // log-yasası u+ = ln(E y+)/κ
    bool wallStrainCorrection = true;           // duvar hücresinde S'e log-yasası duvar-normal türevi
    std::string wallFunction = "spalding";      // spalding | standard (iki katmanlı: y+_lam altı laminer)
    std::string omegaWall = "wall-function";    // wall-function | menter (duvara kadar çözümlü: yüzde 60ν/(β1 y²))
    bool on() const { return model != "laminar"; }
};

struct Fluid {
    scalar rho = 1.225, mu = 1.7894e-5, cp = 1006.43, k = 0.0242;
};

struct Numerics {
    std::string convection = "linearUpwind";   // upwind | linearUpwind
    bool limitGradients = true;
    scalar relaxU = 0.7, relaxP = 0.3, relaxT = 0.9, relaxTurb = 0.8;
    int nonOrthCorrectors = 1;
    std::string pressureSolver = "GAMG";   // GAMG | PCG
    SolverControls solU{"PBiCGStab", 1e-10, 0.1, 200};
    SolverControls solP{"PCG", 1e-9, 0.05, 2000};
    SolverControls solT{"PBiCGStab", 1e-12, 0.1, 200};
};

struct Controls {
    int iterations = 500;
    scalar tolU = 1e-5, tolP = 1e-4, tolT = 1e-6, tolCont = 1e-6, tolTurb = 1e-4;
    int writeInterval = 0;      // 0: yalnız sonda
    int logInterval = 1;
};

struct CaseSpec {
    std::string caseDir;           // vaka dosyasının dizini (göreli yollar buna göre)
    Json raw;
    bool flow = true, energy = false;
    Fluid fluid;
    Turbulence turb;
    std::vector<BoundarySpec> boundaries;   // ağ yamalarıyla aynı sırada (bind sonrası)
    Vec3 U0;
    scalar p0 = 0, T0 = 300, heatSource = 0;
    scalar k0 = -1, omega0 = -1;     // <0: ilk girişten türetilir
    Numerics num;
    Controls ctl;
    std::string outputDir = "results";
    bool writeVtu = true;
    std::vector<std::string> loadWarnings;   // load() uyarıları (bilinmeyen anahtar vb.); main stdout/summary'ye yazar

    // JSON okunabiliyorsa çıktı dizinini (mutlak/vaka dizinine göre çözülmüş) döndürür; yoksa "" (hata summary'si için)
    static std::string peekOutputDir(const std::string& file);
    static CaseSpec load(const std::string& file);
    Mesh loadMesh() const;
    // yamalara sınır koşullarını eşle (eksikler için ad/tip ipuçları); uyarılar log'a
    void bind(const Mesh& m, std::vector<std::string>& warnings);
};

const char* flowBcName(FlowBc b);
const char* thermalBcName(ThermalBc b);

}  // namespace oscar

// OSCAR Private — vaka tanımı (JSON "oscar-private-case/1" şeması).
#pragma once

#include <string>
#include <vector>

#include "core/core.hpp"
#include "core/json.hpp"
#include "linearAlgebra/linsolve.hpp"
#include "mesh/mesh.hpp"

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
    // İP-F2: türbülans viskozite oranı ν_t/ν (ω = k/(ν·oran)) ve doğrudan değerler; <0: verilmedi
    scalar viscosityRatio = -1, kValue = -1, omegaValue = -1;
    // Sıcaklık sınır koşulu modelinin kayıtlı adı (boundaries.<ad>.temperature_bc). Boş: tip ve 'thermal'den seçilir
    // (bkz. discretisation/boundaryConditions/temperature/temperatureBcSelect.cpp). Kullanıcının eklediği modeller
    // de bu adla seçilir (docs/MODEL_EKLEME.md).
    std::string temperatureBc;
    // Kullanıcı modelinin kendi parametreleri (boundaries.<ad>.temperature_bc_params; serbest JSON nesnesi, denetlenmez)
    Json temperatureBcParams;
    // Hız sınır koşulu modelinin kayıtlı adı (boundaries.<ad>.velocity_bc) ve parametreleri; boş: tipten seçilir
    // (bkz. discretisation/boundaryConditions/velocity/velocityBcSelect.cpp).
    std::string velocityBc;
    Json velocityBcParams;
    // Basınç sınır koşulu modelinin kayıtlı adı (boundaries.<ad>.pressure_bc) ve parametreleri; boş: tipten seçilir.
    std::string pressureBc;
    Json pressureBcParams;
    // k ve ω sınır koşulu modellerinin kayıtlı adları (boundaries.<ad>.k_bc / omega_bc) ve parametreleri
    std::string kBc, omegaBc;
    Json kBcParams, omegaBcParams;
    std::string epsilonBc;   // ε sınır koşulu adı (k-ε ailesi; boşsa tipten)
    Json epsilonBcParams;
};

// İP-F2: rapor tanımı (output.reports[]): her iterasyonda postProcessing/<name>/0/<dosya>.dat'a bir satır
struct ReportSpec {
    std::string name;
    std::string kind;        // surface | volume | force
    std::string operation;   // bkz. SOZLESME.md (e2)
    std::string field;       // p | U | T | k | omega | nut | phi ("" : area / force)
    std::vector<std::string> patches;   // surface: tek yama; force: bir ya da daha çok yama; volume: boş
};

struct Turbulence {
    std::string model = "laminar";   // laminar | kayıtlı türbülans modeli adı (turbulence/<model>/; örn. k-omega-sst)
    Json params;                     // turbulence.model_params: kullanıcı modelinin serbest parametre nesnesi
    scalar intensity = 0.05, lengthScale = 0.01, prt = 0.85;
    // duvar fonksiyonu sabitleri ve seçenekleri (İP-3)
    scalar E = 9.8, kappa = 0.41;               // log-yasası u+ = ln(E y+)/κ
    bool wallStrainCorrection = true;           // duvar hücresinde S'e log-yasası duvar-normal türevi
    std::string wallFunction = "spalding";      // spalding | standard (iki katmanlı: y+_lam altı laminer)
    std::string omegaWall = "wall-function";    // wall-function | menter (duvara kadar çözümlü: yüzde 60ν/(β1 y²))
    // k-ε ailesinin duvar işlemi (turbulence/wallTreatments/): standard-wall-functions | enhanced-wall-treatment
    std::string wallTreatment = "standard-wall-functions";
    // k-ε ailesi üretim sınırlayıcısı G <= 10 ρ ε (Menter 1994): durgunluk noktası ve keskin köşelerde k birikimini
    // önler; denge akışlarında (G ~ ε) etkisizdir
    bool productionLimiter = true;
    std::string wallDistance = "exact";         // İP-8b4: exact (kesin, P'den bağımsız) | meshwave (eski yayılım)
    bool on() const { return model != "laminar"; }
};

struct Fluid {
    scalar rho = 1.225, mu = 1.7894e-5, cp = 1006.43, k = 0.0242;
};

struct Numerics {
    std::string convection = "linearUpwind";   // upwind | linearUpwind
    bool limitGradients = true;
    scalar relaxU = 0.7, relaxP = 0.3, relaxT = 0.9, relaxTurb = 0.8;
    // Basınç-hız bağlaması: false = SIMPLE (varsayılan) | true = SIMPLEC (numerics.algorithm). SIMPLEC'te gevşetme
    // varsayılanları U 0.9, p 1.0, türbülans 0.9 (anahtar verilmişse o geçerli).
    bool simplec = false;
    // -1 = otomatik (varsayılan): Solver kurulumda ağın en büyük non-ortogonalliğine bakar; <= kNonOrthAutoDeg ise 0,
    // aksi halde 1 düzeltici. Kurulumdan sonra bu alan çözülmüş değeri (0 / 1) taşır.
    int nonOrthCorrectors = -1;
    static constexpr double kNonOrthAutoDeg = 5.0;
    std::string pressureSolver = "GAMG";   // GAMG | PCG
    // İP-3z2: Rhie–Chow (HbyA)_f çarpıklık düzeltmesi k·(∇U)_f ve sınırlayıcısı (numerics.skew_correction).
    // skewLimit: |k| <= skewLimit·|d| kırpması (k yönü korunur); skewBound: none | cell | neighbours
    // (düzeltilmiş yüz U değeri P,N [cell] ya da P,N ve yüz komşuları [neighbours] aralığına, bileşen bazında).
    // Varsayılan (ölçümle seçildi, bkz. docs/SOZLESME.md numerics): kırpma 0.5 + neighbours sınırı.
    bool skewCorrection = true;
    scalar skewLimit = 0.5;
    std::string skewBound = "neighbours";
    // İP-8a2: GAMG seçenekleri (isteğe bağlı anahtarlar; yoksa eski davranış, bit uyumlu).
    // amgAggregation: pair (ikili, varsayılan) | quad (iki kez ikili eşleme, ~4 hücrelik küme)
    // amgCoarseScaling: false -> paralelde kaba dağıtık seviyelerde düzeltme ölçeklemesi yok (α = 1)
    std::string amgAggregation = "quad";   // 2026-12-12: varsayılan quad (1M basınç çözümü ~%24 kısa)
    bool amgCoarseScaling = true;
    // İP-8t: GAMG düzleştirici: gauss-seidel (varsayılan, doğal sıra) | multicolor (çok renkli GS, iş parçacığıyla ölçeklenir)
    std::string amgSmoother = "gauss-seidel";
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

// İP-F1: OpenFOAM biçiminde alan çıktısı (output.foam). Anahtar yoksa enabled=false: davranış değişmez.
struct FoamOutputSpec {
    bool enabled = false;
    bool binary = false;              // format: ascii | binary
    bool absolutePressure = false;    // pressure: kinematic (p/rho, m2/s2) | absolute (Pa, + operating_pressure)
    scalar operatingPressure = 101325;
    std::string caseDir;              // açık vaka kökü (çözülmüş); "" ise mesh.path'in iki üstü
    // İP-8o1: output.foam.keep = k > 0 ise zaman dizini yazıldıktan sonra ÇÖZÜCÜNÜN KENDİ yazdığı (içinde
    // oscar_written.lst işaret dosyası olan) en yeni k zaman dizini kalır, daha eskilerinin yalnız çözücünün yazdığı dosyaları
    // kaldırılır. 0 (varsayılan) = hiçbir şey silinmez. Kullanıcının/OpenFOAM'ın dizinleri (işaretsiz; 0/ dahil) asla silinmez.
    int keep = 0;
};

// HDF5 kayıt dosyaları (output.hdf5; bkz. docs/KAYIT_HDF5.md). Anahtar yoksa enabled=false: davranış değişmez.
//   <output.dir>/<name>.ocas.h5   vaka: ağ (global sıra) + vaka JSON metni + sürüm/commit/sağlama (koşu başında bir kez)
//   <output.dir>/<name>.odat.h5   veri: çözüm alanları + kalıntı geçmişi (her write_interval'da ve sonda; atomik değiştirme)
//   <output.dir>/<name>.xmf       XDMF eki (ParaView): ağı .ocas.h5'ten, alanları .odat.h5'ten okur
struct Hdf5OutputSpec {
    bool enabled = false;
    std::string name = "oscar";
    int writeInterval = 0;   // 0: yalnız sonda; anahtar yoksa control.write_interval
    bool xdmf = true;
    int compression = 1;     // 0..9 (deflate)
    int aggregators = 0;     // 0: otomatik (min(rank, 8)); birleştirici rank sayısı (MPI'sız kiplerde sırayla yazarlar)
    int keep = 0;            // > 0: ara kayıtlar <name>-<iterasyon>.odat.h5 olarak tutulur, bu koşunun en yeni 'keep' tanesi kalır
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
    bool vtuExplicit = false;   // İP-8o1: output.vtu anahtarı vakada AÇIKÇA verildi (kümede VTU varsayılanı kapalıdır)
    FoamOutputSpec foam;
    std::vector<ReportSpec> reports;          // İP-F2: output.reports (yoksa boş: davranış değişmez)
    Hdf5OutputSpec h5;                        // output.hdf5
    std::string restartFile;                  // restart.file ya da --restart (çözülmüş yol; "" = restart yok)
    std::string caseFile;                     // load() edilen vaka dosyası (kayıt dosyasına yazılır)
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

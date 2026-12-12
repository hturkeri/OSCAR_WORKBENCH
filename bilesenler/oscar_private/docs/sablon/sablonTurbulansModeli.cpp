// OSCAR Private — ŞABLON: kullanıcı tanımlı türbülans modeli (bkz. docs/MODEL_EKLEME.md, "Türbülans modeli").
//
// Örnek model "sablonKarisimUzunlugu": Prandtl karışım uzunluğu modeli (cebirsel, denklem çözmez),
//     ν_t = l_m² |S|,   |S| = √(2 S_ij S_ij),   l_m = min(κ y, λ δ)
// y: en yakın duvara uzaklık, δ: sınır tabaka kalınlığı (ya da kanal yarı yüksekliği), κ = 0.41, λ = 0.09.
// Parametreler vaka dosyasında:
//     "physics": {"turbulence": "sablonKarisimUzunlugu"},
//     "turbulence": {"model_params": {"delta": 0.05}}
// Duvar yüzlerinde duvar ν_t'si 0 alınır (duvara kadar çözümlü ağ varsayımı). k ve ω bu modelde çözülmez; başlangıç
// değerlerinde kalır (çıktıda bilgi amaçlı).
//
// Kullanım: bu dosyayı src/turbulence/<modelAdı>/ altına kopyalayın, sınıf adını ve kayıt adını (OSCAR_REGISTER_MODEL
// satırı ve typeName) değiştirin, derleyin (bash derle.sh ...). Çözücü koduna dokunulmaz.
#include <algorithm>
#include <cmath>
#include <vector>

#include "parallel/context/parctx.hpp"
#include "solvers/simple/solver.hpp"
#include "models/turbulence/TurbulenceModel.hpp"

namespace oscar {

class SablonKarisimUzunlugu : public TurbulenceModel {
public:
    // Kurucu: parametreler burada BİR KEZ okunur (turbulence.model_params)
    explicit SablonKarisimUzunlugu(Solver& solver) : TurbulenceModel(solver) {
        delta_ = cs.turb.params.num("delta", 0.05);
        kappa_ = cs.turb.params.num("kappa", 0.41);
        lambda_ = cs.turb.params.num("lambda", 0.09);
    }

    // Vaka dosyasındaki ad ile aynı olmalı
    const char* typeName() const override { return "sablonKarisimUzunlugu"; }

    // 1. Başlangıç: mut (iterasyonlar başlamadan; hız alanı başlangıç değerinde)
    void initialise() override { computeMut(); }

    // 2. Her iterasyonda: model denklemleri (burada yok) ve mut
    void correct() override { computeMut(); }

    // 3. Duvar yüzleri: k, ω yüz değerleri (sıfır gradyan), duvar ν_t'si ve y+
    void updateWallValues() override {
        const label nI = mesh.nInternalFaces();
        for (label f = nI; f < S.nPhys_; ++f) {
            const size_t bf = size_t(f - nI);
            if (cs.boundaries[size_t(S.faceBc_[bf])].flow != FlowBc::Wall) continue;
            const label c = mesh.owner[f];
            S.kb[bf] = S.k[c];
            S.omegab[bf] = S.omega[c];
            S.mutb[bf] = 0.0;
            S.yPlusb[bf] = 0.0;
        }
    }

    // Duvara kadar çözümlü işlem: ısıl duvar fonksiyonu yok
    bool thermalWallFunction() const override { return false; }

private:
    void computeMut() {
        const label nC = mesh.nCells;
        const scalar rho = cs.fluid.rho;
        // hız gradyanı ∇U_i (Green–Gauss); paralelde komşu rank değerleri halodan
        std::vector<Vec3> gU[3];
        std::vector<scalar> uc(static_cast<size_t>(nC)), ub(S.Ub.size()), uh;
        std::vector<Vec3> UH;
        if (S.par_) S.par_->haloCells(S.U, UH, partag::kTurbulence);
        for (int i = 0; i < 3; ++i) {
            for (label c = 0; c < nC; ++c) uc[size_t(c)] = S.U[size_t(c)][i];
            for (size_t bf = 0; bf < ub.size(); ++bf) ub[bf] = S.Ub[bf][i];
            if (!S.par_) S.gradGauss(uc, ub, gU[i]);
            else {
                uh.resize(UH.size());
                for (size_t pf = 0; pf < UH.size(); ++pf) uh[pf] = UH[pf][i];
                S.gradGauss(uc, ub, uh, gU[i]);
            }
        }
        for (label c = 0; c < nC; ++c) {
            scalar s2 = 0;   // S_ij S_ij
            for (int i = 0; i < 3; ++i)
                for (int j = 0; j < 3; ++j) {
                    const scalar sij = 0.5 * (gU[i][size_t(c)][j] + gU[j][size_t(c)][i]);
                    s2 += sij * sij;
                }
            const scalar lm = std::min(kappa_ * S.yWall[size_t(c)], lambda_ * delta_);
            S.mut[size_t(c)] = rho * lm * lm * std::sqrt(2.0 * s2);
        }
    }

    scalar delta_ = 0.05, kappa_ = 0.41, lambda_ = 0.09;
};

OSCAR_REGISTER_MODEL(TurbulenceModel, SablonKarisimUzunlugu, "sablonKarisimUzunlugu")

}  // namespace oscar

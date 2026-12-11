// OSCAR Private — ŞABLON: kullanıcı tanımlı sıcaklık sınır koşulu (bkz. docs/MODEL_EKLEME.md).
//
// Örnek model "sablonDuvarSicakligi": duvar sıcaklığı x boyunca doğrusal değişir,
//     T_duvar(x) = T0 + dTdx * (x - x0)
// Parametreler vaka dosyasında:
//     "walls": {"type": "wall", "temperature_bc": "sablonDuvarSicakligi",
//               "temperature_bc_params": {"T0": 300, "dTdx": 50, "x0": 0}}
//
// Kullanım: bu dosyayı src/discretisation/boundaryConditions/temperature/ altına kopyalayın, sınıf adını ve kayıt adını
// (en alttaki OSCAR_REGISTER_MODEL satırı) değiştirin, derleyin (bash derle.sh ...). Çözücü koduna dokunulmaz.
#include <algorithm>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

class SablonDuvarSicakligi : public BoundaryCondition<scalar> {
public:
    // Kurucu: yama ve vaka dosyasındaki sınır tanımı. Parametreler burada BİR KEZ okunur.
    SablonDuvarSicakligi(const Patch& patch, const BoundarySpec& spec) : BoundaryCondition<scalar>(patch, spec) {
        const Json& p = spec.temperatureBcParams;
        T0_ = p.num("T0", spec.temperature);
        dTdx_ = p.num("dTdx", 0.0);
        x0_ = p.num("x0", 0.0);
    }

    // Vaka dosyasındaki ad ile aynı olmalı
    const char* typeName() const override { return "sablonDuvarSicakligi"; }

    // 1. Yüz değeri ve duvardan akışkana ısı akısı [W/m²]
    void updateValues(const TransportBcContext<scalar>& ctx, std::vector<scalar>& Tb,
                      std::vector<scalar>& q) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar y = ctx.mesh.wallDist[f];                    // hücre merkezinden duvara normal uzaklık
            const scalar Tc = ctx.cellValues[ctx.mesh.owner[f]];      // duvar komşusu hücrenin sıcaklığı
            Tb[bf] = wallTemperature(ctx.mesh.Cf[f].x);
            q[bf] = ctx.wallConductivity[bf] * (Tb[bf] - Tc) / y;
        });
    }

    // 2. Enerji matrisine katkı: a_P += diag, b_P += source (Dirichlet: D = Γ |S| / (n·d))
    void matrixCoeffs(const TransportBcContext<scalar>& ctx, std::vector<BcMatrixCoeffs>& a) const override {
        forFaces(ctx, [&](label f, size_t bf) {
            const scalar D = ctx.gammaWall(bf) * ctx.mesh.magSf[f] * ctx.mesh.deltaCoeff[f];
            a[bf].hasDiag = a[bf].hasSource = true;
            a[bf].diag = D;
            a[bf].source = D * wallTemperature(ctx.mesh.Cf[f].x);
        });
    }

private:
    scalar wallTemperature(scalar x) const { return T0_ + dTdx_ * (x - x0_); }
    scalar T0_ = 300, dTdx_ = 0, x0_ = 0;
};

// Kayıt: bu satır modeli "sablonDuvarSicakligi" adıyla vaka dosyasından seçilebilir yapar
OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, SablonDuvarSicakligi, "sablonDuvarSicakligi")

}  // namespace oscar

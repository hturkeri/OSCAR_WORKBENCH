// OSCAR Private — sınır koşulu taban sınıfı (BoundaryCondition<Type>).
//
// Her alanın (ör. sıcaklık T) her fiziksel yamasında bir sınır koşulu nesnesi vardır. Nesne iki iş yapar:
//   1. updateValues : yama yüzlerindeki alan değerini (ve sınırdan geçen akıyı, ör. duvar ısı akısı) günceller.
//   2. matrixCoeffs : taşınım-yayınım denkleminin matrisine yama yüzlerinin katkısını (köşegen + sağ taraf) verir.
// Hangi yamada hangi koşulun kullanılacağı vaka dosyasından ADLA seçilir; adlar ModelRegistry'ye kayıtlıdır
// (OSCAR_REGISTER_MODEL). Yeni bir sınır koşulu eklemek için çözücü koduna dokunulmaz: docs/MODEL_EKLEME.md.
//
// İndisler: f = global (yerel ağ) yüz numarası; bf = f - nInternalFaces = sınır yüzü indisi (faceValues, faceFlux,
// coeffs ve bağlamdaki sınır dizileri bf ile indislenir). Bir koşul YALNIZ kendi yamasının yüzlerine yazar; bu yüzden
// yamalar ve yüzler birbirinden bağımsızdır (forRange ile paralelleşebilir).
#pragma once

#include <memory>
#include <string>
#include <vector>

#include "case.hpp"
#include "core.hpp"
#include "core/ModelRegistry.hpp"
#include "core/forRange.hpp"
#include "mesh.hpp"

namespace oscar {

// Bir sınır yüzünün taşınım-yayınım matrisine katkısı:  a_P += diag (hasDiag),  b_P += source (hasSource).
// Bayraklar, "eklenmeyen katkı" ile "0 eklenen katkı"yı ayırır (eski kodla aynı işlem dizisi -> bit aynı sonuç).
struct BcMatrixCoeffs {
    bool hasDiag = false, hasSource = false;
    scalar diag = 0, source = 0;
};

// Taşınım-yayınım denklemi sınır bağlamı: bir sınır koşulunun okuyabileceği her şey (salt okunur).
// Şimdilik enerji denklemi (T) bunu doldurur; ileride k, ω ve türler aynı bağlamı kendi katsayılarıyla kullanır.
template <class Type>
struct TransportBcContext {
    const Mesh& mesh;
    const std::vector<Type>& cellValues;          // hücre değerleri (ör. T)
    const std::vector<scalar>& massFlux;          // yüz kütle akısı φ [kg/s], tüm yüzler, sahipten dışarı +
    scalar conductivity = 0;                      // akışkan ısıl iletkenliği k [W/m/K]
    const std::vector<scalar>& wallConductivity;  // duvar efektif iletkenliği [W/m/K] (bf; laminerde k)
    scalar cp = 1;                                // özgül ısı [J/kg/K]
    scalar gammaLaminar = 0;                      // denklem yayınım katsayısı k/cp [kg/m/s]
    const std::vector<scalar>* turbViscosity = nullptr;   // sınır yüzü μ_t (bf); laminerde nullptr
    scalar prtInv = 0;                            // 1 / Pr_t

    label nInternal() const { return mesh.nInternalFaces(); }
    // akışkan tarafı yayınım katsayısı (giriş, basınç sınırı): k/cp + μ_t/Pr_t
    scalar gammaFluid(size_t bf) const {
        return gammaLaminar + (turbViscosity ? (*turbViscosity)[bf] * prtInv : 0.0);
    }
    // duvar yayınım katsayısı: efektif duvar iletkenliği / cp (türbülanslıda duvar fonksiyonundan)
    scalar gammaWall(size_t bf) const { return wallConductivity[bf] / cp; }
};

template <class Type>
class BoundaryCondition {
public:
    // ModelRegistry kurucu imzası: her türetilmiş sınıf (const Patch&, const BoundarySpec&) kurucusu sağlar
    using Args = ModelArgs<const Patch&, const BoundarySpec&>;
    static const char* kindName() { return "Sınır koşulu"; }

    BoundaryCondition(const Patch& patch, const BoundarySpec& spec) : patch_(patch), spec_(spec) {}
    virtual ~BoundaryCondition() = default;

    // Kayıtlı ad (vaka dosyasındaki ad ile aynı)
    virtual const char* typeName() const = 0;

    const Patch& patch() const { return patch_; }
    const BoundarySpec& spec() const { return spec_; }

    // Yama yüzlerinin değerini (faceValues[bf]) ve sınırdan akışkana geçen akıyı (faceFlux[bf]; sıcaklıkta W/m²) yaz.
    virtual void updateValues(const TransportBcContext<Type>& ctx, std::vector<Type>& faceValues,
                              std::vector<scalar>& faceFlux) const = 0;

    // Matris katkıları (coeffs[bf]). Varsayılan: katkı yok (yalıtılmış / sıfır akı).
    virtual void matrixCoeffs(const TransportBcContext<Type>& ctx, std::vector<BcMatrixCoeffs>& coeffs) const {
        (void)ctx;
        (void)coeffs;
    }

protected:
    // Yamanın yüzleri üzerinde döngü: fn(f, bf)
    template <class Fn>
    void forFaces(const TransportBcContext<Type>& ctx, Fn&& fn) const {
        const label nI = ctx.nInternal();
        forRange(patch_.start, patch_.end(), [&](label f) { fn(f, static_cast<size_t>(f - nI)); });
    }

    Patch patch_;          // yama (yerel ağda: paralelde rank'ın kendi yüzleri)
    BoundarySpec spec_;    // vaka dosyasındaki sınır tanımı
};

}  // namespace oscar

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

#include <algorithm>
#include <memory>
#include <string>
#include <vector>

#include "io/case/case.hpp"
#include "core/core.hpp"
#include "core/ModelRegistry.hpp"
#include "core/forRange.hpp"
#include "mesh/mesh.hpp"

namespace oscar {

// Bir sınır yüzünün taşınım-yayınım matrisine katkısı:  a_P += diag (hasDiag),  b_P += source (hasSource).
// Bayraklar, "eklenmeyen katkı" ile "0 eklenen katkı"yı ayırır (eski kodla aynı işlem dizisi -> bit aynı sonuç).
// Vektör alanda (hız) köşegen tüm bileşenler için ortaktır, kaynak bileşen başınadır.
template <class Type>
struct BcMatrixCoeffs {
    bool hasDiag = false, hasSource = false;
    scalar diag = 0;
    Type source{};
};

// Taşınım-yayınım denklemi sınır bağlamı: bir sınır koşulunun okuyabileceği her şey (salt okunur).
// Enerji denklemi (T) ve momentum denklemi (U) bunu kendi katsayılarıyla doldurur; ileride k, ω ve türler de.
//   T için:  gammaLaminar = k/cp,  turbFactor = 1/Pr_t,  wallConductivity = duvar efektif iletkenliği
//   U için:  gammaLaminar = μ,     turbFactor = 1,       wallConductivity = nullptr (kullanılmaz)
template <class Type>
struct TransportBcContext {
    const Mesh& mesh;
    const std::vector<Type>& cellValues;          // hücre değerleri (ör. T, U)
    const std::vector<scalar>& massFlux;          // yüz kütle akısı φ [kg/s], tüm yüzler, sahipten dışarı +
    const std::vector<Type>* boundaryValues = nullptr;   // güncel sınır yüz değerleri (bf); matrixCoeffs okur
    scalar rho = 1;                               // yoğunluk [kg/m³]
    scalar conductivity = 0;                      // akışkan ısıl iletkenliği k [W/m/K] (yalnız T)
    scalar cp = 1;                                // özgül ısı [J/kg/K] (yalnız T)
    const std::vector<scalar>* wallConductivity = nullptr;   // duvar efektif iletkenliği [W/m/K] (bf; yalnız T)
    scalar gammaLaminar = 0;                      // denklemin laminer yayınım katsayısı
    const std::vector<scalar>* turbViscosity = nullptr;   // sınır yüzü μ_t (bf); laminerde nullptr
    scalar turbFactor = 0;                        // türbülans yayınımı = μ_t · turbFactor
    // k ve ω için: yüz başına yayınım katsayısı (türbülans modeli hesaplar; tüm yüzler f) ve modelin verdiği giriş /
    // geri akış değerleri (bf). Diğer alanlarda nullptr.
    const std::vector<scalar>* faceGamma = nullptr;
    const std::vector<scalar>* inletValues = nullptr;
    const std::vector<scalar>* backflowValues = nullptr;

    label nInternal() const { return mesh.nInternalFaces(); }
    // birim normal (dışarı)
    Vec3 normal(label f) const { return mesh.Sf[f] / std::max(mesh.magSf[f], VSMALL); }
    // akışkan tarafı yayınım katsayısı: laminer + μ_t · turbFactor
    scalar gammaFluid(size_t bf) const {
        return gammaLaminar + (turbViscosity ? (*turbViscosity)[bf] * turbFactor : 0.0);
    }
    const Type& faceValue(size_t bf) const { return (*boundaryValues)[bf]; }
    const Type& cellValue(label f) const { return cellValues[mesh.owner[f]]; }   // sınır yüzünün hücresi
    scalar gammaFace(label f) const { return (*faceGamma)[f]; }
    scalar inletValue(size_t bf) const { return (*inletValues)[bf]; }
    scalar backflowValue(size_t bf) const { return (*backflowValues)[bf]; }
    scalar kWall(size_t bf) const { return (*wallConductivity)[bf]; }
    // duvar yayınım katsayısı (sıcaklık): efektif duvar iletkenliği / cp
    scalar gammaWall(size_t bf) const { return (*wallConductivity)[bf] / cp; }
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

    // Başlangıç: yama yüzlerinin ilk değerleri (çözüm başlamadan bir kez). patchArea: yamanın TOPLAM alanı (paralelde
    // tüm rank'lar üzerinden). Varsayılan: hiçbir şey yazmaz.
    virtual void initValues(const TransportBcContext<Type>& ctx, std::vector<Type>& faceValues, scalar patchArea) const {
        (void)ctx;
        (void)faceValues;
        (void)patchArea;
    }

    // Yama yüzlerinin değerini (faceValues[bf]) ve sınırdan akışkana geçen akıyı (faceFlux[bf]; sıcaklıkta W/m²) yaz.
    // faceFlux, akısı izlenmeyen alanlarda (ör. hız) boştur; o alanların koşulları ona yazmaz.
    virtual void updateValues(const TransportBcContext<Type>& ctx, std::vector<Type>& faceValues,
                              std::vector<scalar>& faceFlux) const = 0;

    // Koşul yüz değerini sabitliyor mu (Dirichlet)? Basınç denklemi bunu sorar: sabit basınçlı yüzde basınç
    // denklemine Dirichlet katkısı eklenir ve yüz değeri faceValues[bf]'den okunur. Varsayılan: hayır.
    virtual bool fixesValue() const { return false; }

    // Yalnız hız alanı için: sınır yüzlerinin kütle akısı φ_f [kg/s] (faceMassFlux[f], f = yüz numarası).
    // cellVelocity: akının sınır hücresinde hangi hız alanından alınacağı (başlangıçta U, basınç denkleminde H/A).
    // Varsayılan: akı yok (duvar, simetri, empty).
    virtual void boundaryMassFlux(const TransportBcContext<Type>& ctx, const std::vector<Type>& cellVelocity,
                                  std::vector<scalar>& faceMassFlux) const {
        (void)cellVelocity;
        forRange(patch_.start, patch_.end(), [&](label f) { faceMassFlux[static_cast<size_t>(f)] = 0; });
        (void)ctx;
    }

    // Matris katkıları (coeffs[bf]). Varsayılan: katkı yok (yalıtılmış / sıfır akı).
    virtual void matrixCoeffs(const TransportBcContext<Type>& ctx, std::vector<BcMatrixCoeffs<Type>>& coeffs) const {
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

// İlk nPatches yamanın sınır koşullarını kurar: yama p için ad = nameOf(specs[p]); key = vaka anahtarı (hata iletisi için).
// Bilinmeyen ad -> Error (sınır adı ve kayıtlı adlar iletide).
template <class Type, class NameOf>
std::vector<std::unique_ptr<BoundaryCondition<Type>>> makeBoundaryConditions(const Mesh& mesh,
                                                                             const std::vector<BoundarySpec>& specs,
                                                                             int nPatches, NameOf&& nameOf,
                                                                             const char* key) {
    std::vector<std::unique_ptr<BoundaryCondition<Type>>> bcs;
    for (int p = 0; p < nPatches; ++p) {
        const BoundarySpec& spec = specs[static_cast<size_t>(p)];
        try {
            bcs.push_back(ModelRegistry<BoundaryCondition<Type>>::create(nameOf(spec),
                                                                          mesh.patches[static_cast<size_t>(p)], spec));
        } catch (const Error& e) {
            throw Error("sınır '" + spec.name + "' (" + key + "): " + e.what());
        }
    }
    return bcs;
}

}  // namespace oscar

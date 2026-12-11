// OSCAR Private — hücre merkezli alan (CellField<Type>): hücre değerleri + sınır yüz değerleri + sınır koşulları.
//
// Örnek: sıcaklık alanı  CellField<scalar> T("T");
//   T.internal()[c]   hücre c'deki değer
//   T.boundary()[bf]  sınır yüzü bf (= f - nInternalFaces) üzerindeki değer
//   T.boundaryCondition(p)  yama p'nin sınır koşulu nesnesi (yalnız fiziksel yamalar; işlemci yamalarında yoktur)
// Veri düzeni: her alan kendi düz dizisini tutar (alan başına bir dizi = SoA); skaler alan doğrudan GPU'ya kopyalanabilir.
#pragma once

#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "discretisation/boundaryConditions/BoundaryCondition.hpp"

namespace oscar {

template <class Type>
class CellField {
public:
    using BcPtr = std::unique_ptr<BoundaryCondition<Type>>;

    explicit CellField(std::string name) : name_(std::move(name)) {}

    const std::string& name() const { return name_; }

    std::vector<Type>& internal() { return internal_; }
    const std::vector<Type>& internal() const { return internal_; }
    std::vector<Type>& boundary() { return boundary_; }
    const std::vector<Type>& boundary() const { return boundary_; }

    // Sınır koşulları: bcs[p] = yama p'nin koşulu (p = 0 .. fiziksel yama sayısı - 1)
    void setBoundaryConditions(std::vector<BcPtr> bcs) { bcs_ = std::move(bcs); }
    size_t nBoundaryConditions() const { return bcs_.size(); }
    const BoundaryCondition<Type>& boundaryCondition(size_t patch) const { return *bcs_[patch]; }

    // Tüm yamaların sınır değerlerini ve sınır akısını güncelle
    void updateBoundaryValues(const TransportBcContext<Type>& ctx, std::vector<scalar>& faceFlux) {
        for (const BcPtr& bc : bcs_) bc->updateValues(ctx, boundary_, faceFlux);
    }

    // Tüm yamaların matris katkıları (coeffs boyutu = fiziksel sınır yüzü sayısı; önceden sıfırlanmış olmalı)
    void boundaryMatrixCoeffs(const TransportBcContext<Type>& ctx, std::vector<BcMatrixCoeffs>& coeffs) const {
        for (const BcPtr& bc : bcs_) bc->matrixCoeffs(ctx, coeffs);
    }

private:
    std::string name_;
    std::vector<Type> internal_;
    std::vector<Type> boundary_;
    std::vector<BcPtr> bcs_;
};

}  // namespace oscar

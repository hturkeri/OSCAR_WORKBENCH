// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMCombustion_H
#define FGMCombustion_H
#include "FGMTable.H"
#include <cstdint>
#include <vector>
namespace Foam
{
// Dedicated physical-C closure; no finite-rate species equations or heat source.
class FGMCombustion
{
    const fvMesh& mesh_;
    const volScalarField &z_, &var_, &C_, &ha_;
    FGMTable table_;
    PtrList<volScalarField> values_;
    bool auditProgress_;
    // Per-point evaluation cache (cells, then boundary faces in patch order).
    // A point is re-evaluated only if one of its inputs (Z, Zvar, C, ha) differs
    // in bit pattern from the previous correct(); skipped points keep their
    // previous outputs, which are a pure function of those inputs.
    bool lookupCache_, lookupCacheReport_, cacheValid_;
    std::vector<uint64_t> cacheKey_;
    std::vector<char> cacheClipped_;
    std::vector<scalar> columns_;
    // Table outputs. Written only by correct(); read-only for everybody else.
    // Hits of the input cache above skip a point and keep these values, so a
    // write from outside between two correct() calls would survive silently.
    volScalarField g_, cNorm_, eta_, hResidual_, cResidual_;
    volScalarField omegaCurrent_;
    // Last explicit physical-C chemistry term inserted into a transport matrix.
    // No source update, cache hit or thermodynamic correction overwrites it.
    volScalarField omegaUsed_;
public:
    FGMCombustion(const fvMesh&, const volScalarField&,const volScalarField&,
                  const volScalarField&,const volScalarField&,const fileName&);
    void correct();
    //- Table outputs (read-only; filled by correct())
    const volScalarField& g() const { return g_; }
    const volScalarField& c() const { return cNorm_; }
    const volScalarField& eta() const { return eta_; }
    const volScalarField& hResidual() const { return hResidual_; }
    const volScalarField& cResidual() const { return cResidual_; }
    //- Snapshot at CEqn assembly. Independent of audit and write intervals.
    const volScalarField& captureProgressSource();
    const volScalarField& omegaUsed() const { return omegaUsed_; }
    //- Rename the segregation field g (registry/output name only, values untouched)
    void renameSegregation(const word& name) { g_.rename(name); }
    bool auditProgress() const {return auditProgress_;}
    void reportProgress(const fvScalarMatrix&,const fvScalarMatrix&) const;
    const FGMTable& table() const { return table_; }
    const volScalarField& property(const string& name) const { return values_[table_.field(name)]; }
    const volScalarField& omegaC() const { return omegaCurrent_; }
    const volScalarField& Z() const { return z_; }
    const volScalarField& variance() const { return var_; }
    const volScalarField& progress() const { return C_; }
};
}
#endif

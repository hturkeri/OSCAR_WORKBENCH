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
    //- Table column field. Before it is written (any write path: write time,
    //  writeNow, pause, end of run) it asks the owner to bring deferred
    //  columns up to date, so a written field is never stale.
    class columnField : public volScalarField
    {
        const FGMCombustion& owner_;
    public:
        columnField(const IOobject&,const fvMesh&,const dimensionedScalar&,const FGMCombustion&);
        virtual bool writeObject(IOstreamOption streamOpt,const bool valid) const;
    };
    const fvMesh& mesh_;
    const volScalarField &z_, &var_, &C_, &ha_;
    FGMTable table_;
    // Filled by correct() (active columns) and refreshDeferred() (the rest).
    mutable PtrList<volScalarField> values_;
    bool auditProgress_;
    // Active columns = table slots [0,nActive_): interpolated in every correct().
    // Deferred columns (slots >= nActive_; by default the species Y_*) are
    // interpolated only when read through property() or when written, from
    // the very inputs the active columns of that point were computed from.
    bool deferSpecies_;
    label nActive_;
    mutable bool deferredDirty_;
    mutable std::vector<char> pointDirty_;
    // Per-point evaluation cache (cells, then boundary faces in patch order).
    // A point is re-evaluated only if one of its inputs (Z, Zvar, C, ha) differs
    // in bit pattern from the previous correct(); skipped points keep their
    // previous outputs, which are a pure function of those inputs.
    bool lookupCache_, lookupCacheReport_, cacheValid_;
    // Inputs (bit patterns) of each point's last evaluation. Kept when the
    // cache is on or when columns are deferred (refreshDeferred reads them).
    std::vector<uint64_t> cacheKey_;
    std::vector<char> cacheClipped_;
    std::vector<scalar> columns_;
    labelList activeField_;   // field of each active slot
    void setActive(const labelList& fields);
    label nPoints() const;
    // Table outputs. Written only by correct(); read-only for everybody else.
    // Hits of the input cache above skip a point and keep these values, so a
    // write from outside between two correct() calls would survive silently.
    volScalarField g_, cNorm_, eta_, hResidual_, cResidual_;
    volScalarField omegaUsed_;
public:
    FGMCombustion(const fvMesh&, const volScalarField&,const volScalarField&,
                  const volScalarField&,const volScalarField&,const fileName&);
    void correct();
    //- Interpolate this column in every correct() from now on (e.g. carrier
    //  species the spray model reads each iteration). Values are unchanged.
    void require(const string& name);
    void require(const UList<string>& names);
    //- Bring deferred columns up to date (no-op if nothing changed since)
    void refreshDeferred() const;
    //- Number of columns interpolated in every correct()
    label nActive() const { return nActive_; }
    //- Table outputs (read-only; filled by correct())
    const volScalarField& g() const { return g_; }
    const volScalarField& c() const { return cNorm_; }
    const volScalarField& eta() const { return eta_; }
    const volScalarField& hResidual() const { return hResidual_; }
    const volScalarField& cResidual() const { return cResidual_; }
    const volScalarField& omegaUsed() const { return omegaUsed_; }
    //- Rename the segregation field g (registry/output name only, values untouched)
    void renameSegregation(const word& name) { g_.rename(name); }
    bool auditProgress() const {return auditProgress_;}
    void reportProgress(const fvScalarMatrix&,const fvScalarMatrix&) const;
    const FGMTable& table() const { return table_; }
    //- Table column field; a deferred column is brought up to date first
    const volScalarField& property(const string& name) const;
    const volScalarField& omegaC() const { return omegaUsed_; }
    const volScalarField& Z() const { return z_; }
    const volScalarField& variance() const { return var_; }
    const volScalarField& progress() const { return C_; }
};
}
#endif

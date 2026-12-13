// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMTable_H
#define FGMTable_H
#include "fvCFD.H"
#include <array>
namespace Foam
{
class FGMTable
{
public:
    struct Coordinates
    {
        scalar z, g, c, eta, hResidual, cResidual;
        bool clipped;
    };
    //- 4-D multilinear stencil of one query point: the corners with a nonzero
    //  weight (at most 16) in corner order. Built once per point and shared by
    //  every column read there. A weight is the product ((f0*f1)*f2)*f3, the
    //  same rounding sequence as before; corners of exactly zero weight (a
    //  coordinate on an axis node: c=0 and eta=0 bounds, g=0, clipped Z) add
    //  only +-0 to the sum and are dropped, so every column stays bit-identical.
    struct Stencil
    {
        label n;
        label node[16];
        scalar w[16];
    };
private:
    List<scalarField> axes_;
    List<string> names_;
    labelList shape_;
    scalar referencePressure_;
    label nFields_;
    //- Node-major (interleaved) table: packed_[node*nFields_ + slot_[field]].
    //  All columns of one node are contiguous, so a 16-corner gather of all
    //  columns reads 16 short contiguous rows instead of 16*nFields scattered values.
    //  The slot order can be changed (setLeadingColumns) so that the columns a
    //  solver reads every iteration form a contiguous prefix of each row.
    List<scalar> packed_;
    labelList slot_;      // field -> slot in a packed row
    labelList fieldAt_;   // slot -> field
    bool identityOrder_;  // slot == field for every column
    //- Column indices used by coordinates()/progressSource() (no string search per call)
    label iCu_, iCb_, iH_, iHad_, iHmin_, iHmax_, iOmegaC_, iT_;
    //- Constant axis positions of c=0 and eta=0 (identical to locate(2,0)/locate(3,0))
    label leftC0_, leftEta0_;
    scalar tC0_, tEta0_;

    label flat(label i, label j, label k, label l) const
    { return ((i*shape_[1]+j)*shape_[2]+k)*shape_[3]+l; }
    //- Axis bracket and fraction of one coordinate (same checks/clipping as lookup)
    void locate(label a, scalar x, label& left, scalar& t) const;
    void makeStencil(const label left[4], const scalar t[4], Stencil&) const;
public:
    explicit FGMTable(const fileName& path);
    label field(const string& name) const;
    const List<string>& names() const { return names_; }
    label nFields() const { return nFields_; }
    //- Position of a column inside a packed row (identity until setLeadingColumns)
    label slot(label field) const { return slot_[field]; }
    label fieldAtSlot(label slot) const { return fieldAt_[slot]; }
    //- Repack the table so that `fields` occupy slots 0..n-1 in the given order;
    //  the remaining columns follow in table order. Values are moved, never
    //  changed, so every lookup stays bit-identical.
    void setLeadingColumns(const labelList& fields);
    scalar referencePressure() const {return referencePressure_;}
    bool contains(scalar z, scalar g, scalar c, scalar eta) const
    {
        const scalar x[4]={z,g,c,eta};
        for (label a=0; a<4; ++a)
            if (!std::isfinite(x[a]) || x[a]<axes_[a].first() || x[a]>axes_[a].last()) return false;
        return true;
    }
    //- Single-column lookup (unchanged interface)
    scalar lookup(label field, scalar z, scalar g, scalar c, scalar eta) const;

    // Multi-column interface
        //- Build the stencil of (z,g,c,eta); same checks as lookup()
        void stencil(scalar z, scalar g, scalar c, scalar eta, Stencil&) const;
        //- One column through a stencil (== lookup(field, ...) bit for bit)
        scalar interpolate(const Stencil& s, label field) const
        {
            scalar result=0;
            const label k=slot_[field];
            for(label corner=0;corner<s.n;++corner)
                result+=s.w[corner]*packed_[s.node[corner]*nFields_+k];
            return result;
        }
        //- All columns through a stencil; out must hold nFields() values.
        //  Per column the accumulation order is corner 0..15 as in lookup().
        void interpolateAll(const Stencil& s, scalar* out) const;
        //- Contiguous slot range [first, first+n) through a stencil;
        //  out[k] is the column fieldAtSlot(first+k). Per column the
        //  accumulation is exactly that of interpolate()/interpolateAll().
        void interpolateSlots(const Stencil& s, label first, label n, scalar* out) const;

    Coordinates coordinates(scalar z, scalar variance, scalar C, scalar ha) const;
    //- As above; also returns the stencil of (q.z,q.g,q.c,q.eta) for reuse
    Coordinates coordinates(scalar z, scalar variance, scalar C, scalar ha, Stencil& s) const;
    scalar enthalpyAtTemperature(scalar z, scalar variance, scalar C, scalar T) const;
    // Physical-C source: zero at c endpoints, raw table value in the interior.
    scalar progressSource(const Coordinates&) const;
    //- Same, from the omega_C column already read through the point's stencil
    scalar progressSource(const Coordinates& q, scalar omegaC) const
    { return (q.c<=1e-12 || q.c>=1-1e-12) ? 0 : omegaC; }
    label omegaCField() const { return iOmegaC_; }
};
}
#endif

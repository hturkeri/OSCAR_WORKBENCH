// SPDX-License-Identifier: GPL-3.0-or-later
// Derived from OpenFOAM v2106 interpolationCellPoint and interpolationCellPointI.
// Copyright (C) 2011-2017 OpenFOAM Foundation
// OSCAR: always perform the point exchange and do not register per-field data.
#include "interpolation.H"
#include "cellPointWeight.H"
#include "volPointInterpolation.H"
#include "volFields.H"

namespace Foam
{
template<class Type>
class interpolationOscarCellPoint : public interpolation<Type>
{
    GeometricField<Type, pointPatchField, pointMesh> points_;

    Type blend(const label cell, const triFace& tri, const barycentric& w) const
    {
        Type v = this->psi_[cell]*w[0];
        v += points_[tri[0]]*w[1];
        v += points_[tri[1]]*w[2];
        v += points_[tri[2]]*w[3];
        return v;
    }

public:
    TypeName("oscarCellPoint");

    explicit interpolationOscarCellPoint
    (
        const GeometricField<Type, fvPatchField, volMesh>& vf
    )
    :
        interpolation<Type>(vf),
        points_
        (
            IOobject
            (
                "oscarPointValues", vf.instance(), vf.mesh(),
                IOobject::NO_READ, IOobject::NO_WRITE, false
            ),
            pointMesh::New(vf.mesh()), vf.dimensions()
        )
    {
        // Cache validity is rank-local. All ranks must take the same path
        // through boundary-point exchange even when only one region changed.
        volPointInterpolation::New(vf.mesh()).interpolate(vf, points_);
        (void)vf.mesh().tetBasePtIs();
        if (debug) Pout<< "oscarCellPoint updated " << vf.name() << endl;
    }

    Type interpolate
    (
        const vector& x, const label cell, const label facei = -1
    ) const override
    {
        const cellPointWeight cpw(this->pMesh_, x, cell, facei);
        return blend(cpw.cell(), cpw.faceVertices(), cpw.weights());
    }

    Type interpolate
    (
        const barycentric& w, const tetIndices& tet, const label facei = -1
    ) const override
    {
        if (facei >= 0 && facei != tet.face())
        {
            FatalErrorInFunction << "Inconsistent face " << facei
                << " for tetrahedron face " << tet.face() << exit(FatalError);
        }
        return blend(tet.cell(), tet.faceTriIs(this->pMesh_), w);
    }
};

makeInterpolation(interpolationOscarCellPoint);
}

// SPDX-License-Identifier: GPL-3.0-or-later
// Shared by the steady spray solvers and the steady CHT solver; needs runTime, mesh, rho.
// SIMPLE stores the previous iteration of the registered density. Restore
// the relaxed checkpoint before the first iteration (and before creating phi).
// A fresh case (including a non-zero initial time) has no saved step index.
{
    label first = runTime.startTimeIndex();
    label last = first;
    reduce(first, minOp<label>());
    reduce(last, maxOp<label>());
    if (first != last)
    {
        FatalErrorInFunction
            << "Inconsistent restart indices across ranks: " << first
            << " to " << last << exit(FatalError);
    }
    if (first > 0)
    {
        IOobject savedIO
        (
            "rho", runTime.timeName(), mesh,
            IOobject::READ_IF_PRESENT, IOobject::NO_WRITE, false
        );
        const fileName path(savedIO.objectPath());
        bool readable = false;
        if (fileHandler().type() == "uncollated")
        {
            // Check the exact local time, not a previous instance or the
            // undecomposed case. Never silently prefer one of two copies.
            const fileName zipped(path + ".gz");
            const bool plain = isFile(path, false, false);
            const bool gzip = isFile(zipped, false, false);
            if (plain != gzip && !exists(plain ? zipped : path, false, false))
            {
                IFstream input(path);
                dictionary header;
                readable = savedIO.readHeader(header, input)
                    && savedIO.headerClassName() == volScalarField::typeName
                    && header.get<word>("object") == "rho"
                    && (!header.found("location")
                        || header.get<Foam::string>("location")
                            == runTime.timeName()/mesh.dbDir());
            }
        }
        else
        {
            readable = savedIO.typeHeaderOk<volScalarField>(true, false, false);
        }
        if (!readable)
        {
            Pout << "OSCAR_RHO_ERROR rank=" << Pstream::myProcNo()
                 << " missing, ambiguous or invalid field " << path << endl;
        }
        reduce(readable, andOp<bool>());
        if (!readable)
        {
            FatalErrorInFunction
                << "Cannot restore rho at " << runTime.timeName()
                << ". Select a complete checkpoint." << exit(FatalError);
        }

        savedIO.readOpt(IOobject::MUST_READ);
        const volScalarField saved(savedIO, mesh, false);
        const auto validDensity = [](const scalarField& values)
        {
            for (const scalar value : values)
                if (!(value > 0) || !std::isfinite(value)) return false;
            return true;
        };
        bool valid = saved.dimensions() == dimDensity
                  && validDensity(saved.primitiveField());
        for (const auto& patch : saved.boundaryField())
            valid = valid && validDensity(patch);
        if (!valid)
        {
            Pout << "OSCAR_RHO_ERROR rank=" << Pstream::myProcNo()
                 << " invalid dimensions or density in " << path << endl;
        }
        reduce(valid, andOp<bool>());
        if (!valid)
        {
            FatalErrorInFunction
                << "Restart rho must be finite, positive and in kg/m^3."
                << exit(FatalError);
        }
        // Retain the solver's field registration and patch types.
        rho.primitiveFieldRef() = saved.primitiveField();
        rho.boundaryFieldRef() == saved.boundaryField();
        Info<< "Restored relaxed rho at " << runTime.timeName() << endl;
    }
}

// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef OSCAR_PAUSE_H
#define OSCAR_PAUSE_H

#include "fileOperation.H"
#include "OSspecific.H"
#include "PstreamReduceOps.H"

namespace Foam
{
// Call collectively after the flow and cloud have finished the current step.
inline bool oscarPauseAtStep(Time& runTime, const word& pauseFile)
{
    if (pauseFile.empty())
    {
        return false;
    }

    const fileName request = runTime.globalPath()/pauseFile;
    const auto requested = [](const fileName& path)
    {
        return returnReduce(Pstream::master() && isFile(path, false), orOp<bool>());
    };

    if (!requested(request))
    {
        return false;
    }

    bool written = runTime.writeNow();
    fileHandler().flush();
    reduce(written, andOp<bool>());
    if (!written)
    {
        FatalErrorInFunction << "Could not write pause checkpoint" << exit(FatalError);
    }
    Info << "OSCAR_PAUSED " << pauseFile << ' ' << runTime.timeName() << endl;
    const fileName stopRequest(request + "-stop");
    while (requested(request))
    {
        if (requested(stopRequest))
        {
            runTime.setEndTime(runTime.value());
            return true;
        }
        Foam::sleep(1);
    }

    Info << "OSCAR_RESUMED " << pauseFile << endl;
    return true;
}
}
#endif

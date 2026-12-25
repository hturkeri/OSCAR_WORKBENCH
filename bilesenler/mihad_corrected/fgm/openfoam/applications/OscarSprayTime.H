// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef OSCAR_SPRAY_TIME_H
#define OSCAR_SPRAY_TIME_H
#ifdef _WIN32

#include "Time.H"
#include "fileOperation.H"
#include "PstreamReduceOps.H"

namespace Foam
{
class OscarSprayTime final : public Time
{
public:
    OscarSprayTime(const word& ctrlDictName, const argList& args)
    :
        Time(ctrlDictName, args)
    {}

    // v2106 Time::writeObject can purge older times before other ranks
    // report a failure. Leave one extra checkpoint on a memory stop.
    bool writeCheckpoint()
    {
        struct Restore
        {
            label& setting;
            const label saved;
            ~Restore() { setting = saved; }
        } restore{purgeWrite_, purgeWrite_};
        purgeWrite_ = 0;
        return writeNow();
    }

    // Only enqueue a scheduled checkpoint after collective verification.
    // The next ordinary autosave can then apply the normal retention limit.
    void rememberCheckpoint()
    {
        if (purgeWrite_ && (previousWriteTimes_.empty()
            || previousWriteTimes_.top() != timeName()))
        {
            previousWriteTimes_.push(timeName());
        }
    }

    bool writeTimeDict() const override
    {
        // Preserve non-write-time calls (e.g. functionObjects::writeObjects).
        if (!writeTime() || !Pstream::parRun() || fileHandler().type() != "uncollated")
        {
            return Time::writeTimeDict();
        }

        // v2106 Time::writeObject enters the object registry only on success.
        // The registered cloud performs collectives even on empty ranks.
        bool written = false;
        try
        {
            written = Time::writeTimeDict();
        }
        catch (...)
        {
            written = false;
        }
        if (!written)
        {
            Pout << "OSCAR_TIME_WRITE_ERROR time=" << timeName()
                 << " rank=" << Pstream::myProcNo()
                 << " failed=uniform/time" << endl;
        }
        reduce(written, andOp<bool>());
        return written;
    }
};
}

#endif
#endif

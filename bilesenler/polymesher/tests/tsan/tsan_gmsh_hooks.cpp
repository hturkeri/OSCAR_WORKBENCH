// tests/tsan/tsan_gmsh_hooks.cpp - ThreadSanitizer test harness for the Gmsh size callbacks of polyMesher (test only,
// never part of the product).  Documentation: docs/tet_asamasi.md.
//
// Gmsh (libgmsh.so) and its OpenMP runtime (libgomp) are not instrumented.  TSAN therefore does not see the
// synchronisation of the libgomp thread pool and reports every read of our callback data by a pooled Gmsh thread as a
// race with the main thread's earlier writes (false positives).  This file interposes two Gmsh API functions of the
// executable (the definitions here take precedence over libgmsh.so; the real ones are reached with dlsym RTLD_NEXT):
//   generate(dim)       : __tsan_release(go) before the real call, __tsan_acquire(done) after it - what the fork / join
//                         of the Gmsh parallel regions really guarantees between the main thread and the mesher threads;
//   setSizeCallback(cb) : the callback is wrapped: __tsan_acquire(go) on entry, __tsan_release(done) on exit.
// The mesher threads only ACQUIRE 'go' and only RELEASE 'done', so no happens-before edge is created between two
// mesher threads: two callbacks running at the same time on different threads are still checked against each other
// (shared mutable state inside the callbacks is reported).
// Positive control: PM_TSAN_KONTROL=1 adds a plain (non-atomic) shared counter to every callback call; TSAN must then
// report a data race in this file.
//
// Build (from the repository root; no -fopenmp, so the program's own loops are serial and only Gmsh is threaded):
//   g++ -O1 -g -fsanitize=thread -std=c++17 polyMesher.cpp tests/tsan/tsan_gmsh_hooks.cpp -o /tmp/pm_tsan -lgmsh -ldl
// Run with TSAN_OPTIONS="ignore_noninstrumented_modules=1 halt_on_error=0" and cfg lines tetThreads 4, surfaceThreads 4.
#include <dlfcn.h>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <functional>
#include <gmsh.h>
#include <sanitizer/tsan_interface.h>

namespace
{
char go, done;
long kontrolCalls = 0; // positive control only (deliberately racy)
const bool kontrol = std::getenv("PM_TSAN_KONTROL") != nullptr;
// evidence of concurrency (atomics: no report of their own): calls per dim and the largest number of callbacks seen
// running at the same time, printed at exit as "[TSAN-HOOK] ..."
std::atomic<long> calls[4], inFlight{0}, maxInFlight[4];
struct Report
{
    ~Report()
    {
        for (int d = 0; d < 4; ++d)
            if (calls[d].load()) std::fprintf(stderr, "[TSAN-HOOK] dim=%d cagri=%ld en_cok_eszamanli=%ld\n", d, calls[d].load(), maxInFlight[d].load());
    }
} report;
template <class F> F realFn(const char* name)
{
    void* p = dlsym(RTLD_NEXT, name);
    if (!p)
    {
        std::fprintf(stderr, "tsan_gmsh_hooks: %s not found\n", name);
        std::abort();
    }
    return reinterpret_cast<F>(p);
}
} // namespace

namespace gmsh { namespace model { namespace mesh {
void generate(const int dim)
{
    static auto real = realFn<void (*)(int)>("_ZN4gmsh5model4mesh8generateEi");
    __tsan_release(&go);
    real(dim);
    __tsan_acquire(&done);
}
void setSizeCallback(std::function<double(int, int, double, double, double, double)> cb)
{
    using Fn = void (*)(std::function<double(int, int, double, double, double, double)>);
    static auto real = realFn<Fn>("_ZN4gmsh5model4mesh15setSizeCallbackESt8functionIFdiiddddEE");
    real([cb](int dim, int tag, double x, double y, double z, double lc) {
        __tsan_acquire(&go);
        if (kontrol) ++kontrolCalls;
        const int d = dim >= 0 && dim < 4 ? dim : 0;
        calls[d].fetch_add(1, std::memory_order_relaxed);
        const long now = inFlight.fetch_add(1) + 1;
        for (long m = maxInFlight[d].load(); now > m && !maxInFlight[d].compare_exchange_weak(m, now);) {}
        const double h = cb(dim, tag, x, y, z, lc);
        inFlight.fetch_sub(1);
        __tsan_release(&done);
        return h;
    });
}
}}} // namespace gmsh::model::mesh

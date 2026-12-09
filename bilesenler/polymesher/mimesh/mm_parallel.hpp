// mimesh/mm_parallel.hpp - MiMesh paralel calisma: paylasimli bellek (OpenMP is parcaciklari) ve dagitik (MPI)
//
// Bagimsiz isler (yuz agi, hacim tet agi) par::run ile kosulur:
//   - is parcaciklari: OpenMP, dinamik dagitim, buyuk is once (MIMESH_THREADS=<n>, yoksa omp_get_max_threads()).
//   - MPI (PM_MPI ile derlenir, 'mpirun -np N polyMesher c.cfg'): SPMD. Her rank polyMesher'i ayni girdiyle ayni sirada
//     kosar; par::run isleri rank'lere belirlenimci dagitir (en uzun is once, en az yuklu rank'e), her rank kendi payini
//     kendi is parcaciklariyla kosar, sonuclar paketlenip MPI_Allgatherv ile herkese dagitilir. Boylece her rank ayni
//     ag deposuyla devam eder ve sonuc rank / is parcacigi sayisindan bagimsizdir (sonuclar is sirasiyla depoya yazilir).
//     Rank 0 disindakiler stdout'u kapatir, ozel bir gecici dizinde calisir ve tet asamasindan sonra cikar
//     (par::releaseWorkers); sonraki par::run cagrilari rank 0'da yerel kosar.
// Isler arasi tutarlilik denetimi: her par::run'da is sayisi ve maliyet ozeti rank'ler arasinda karsilastirilir; fark
// varsa (belirlenimci olmayan bir akis) program durur.
#pragma once
#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <functional>
#include <numeric>
#include <stdexcept>
#include <string>
#include <vector>
#ifdef _OPENMP
#include <omp.h>
#endif
#ifdef PM_MPI
#include <mpi.h>
#include <unistd.h>
#endif

namespace pm::mimesh::par
{
// ---- byte buffer for the results that travel between ranks
struct Buffer
{
    std::vector<char> b;
    std::size_t at = 0;
    template <class T> void put(const T& v)
    {
        static_assert(std::is_trivially_copyable_v<T>);
        const char* p = reinterpret_cast<const char*>(&v);
        b.insert(b.end(), p, p + sizeof(T));
    }
    template <class T> T get()
    {
        static_assert(std::is_trivially_copyable_v<T>);
        if (at + sizeof(T) > b.size()) throw std::runtime_error("MiMesh par: tampon sonu");
        T v;
        std::memcpy(&v, b.data() + at, sizeof(T));
        at += sizeof(T);
        return v;
    }
    template <class T> void putVec(const std::vector<T>& v)
    {
        static_assert(std::is_trivially_copyable_v<T>);
        put<std::uint64_t>(v.size());
        const char* p = reinterpret_cast<const char*>(v.data());
        b.insert(b.end(), p, p + v.size() * sizeof(T));
    }
    template <class T> void getVec(std::vector<T>& v)
    {
        static_assert(std::is_trivially_copyable_v<T>);
        const std::size_t n = std::size_t(get<std::uint64_t>());
        if (at + n * sizeof(T) > b.size()) throw std::runtime_error("MiMesh par: tampon sonu");
        v.resize(n);
        if (n) std::memcpy(static_cast<void*>(v.data()), b.data() + at, n * sizeof(T));
        at += n * sizeof(T);
    }
    void putStr(const std::string& s) { putVec(std::vector<char>(s.begin(), s.end())); }
    std::string getStr()
    {
        std::vector<char> v;
        getVec(v);
        return std::string(v.begin(), v.end());
    }
};

// ---- process / thread layout
struct State
{
    int rank = 0, size = 1;
    bool mpi = false, released = false;
};
inline State& state()
{
    static State s;
    return s;
}
inline int rank() { return state().rank; }
inline int ranks() { return state().released ? 1 : state().size; }
inline int threads()
{
    if (const char* e = std::getenv("MIMESH_THREADS"))
        if (std::atoi(e) > 0) return std::atoi(e);
#ifdef _OPENMP
    return std::max(1, omp_get_max_threads());
#else
    return 1;
#endif
}

// MPI start (main's first statement): rank > 0 runs quietly in a private directory
inline void init(int* argc, char*** argv)
{
#ifdef PM_MPI
    int prov = 0;
    MPI_Init_thread(argc, argv, MPI_THREAD_FUNNELED, &prov);
    State& s = state();
    s.mpi = true;
    MPI_Comm_rank(MPI_COMM_WORLD, &s.rank);
    MPI_Comm_size(MPI_COMM_WORLD, &s.size);
    if (s.rank > 0 && !std::getenv("MIMESH_MPI_LOG"))
    {
        if (!std::freopen("/dev/null", "w", stdout)) std::perror("freopen");
        if (!std::freopen("/dev/null", "w", stderr)) std::perror("freopen");
    }
    if (s.size > 1) std::printf("[MIMESH] MPI: %d rank, rank basina %d is parcacigi\n", s.size, threads());
#else
    (void)argc, (void)argv;
#endif
}
// the worker ranks are no longer needed (after the volume mesh): they leave, rank 0 goes on alone
inline void releaseWorkers()
{
#ifdef PM_MPI
    State& s = state();
    if (!s.mpi || s.released) return;
    MPI_Barrier(MPI_COMM_WORLD);
    s.released = true;
    if (s.rank > 0)
    {
        std::fflush(stdout);
        MPI_Finalize();
        std::_Exit(0);
    }
#endif
}
inline void finalize()
{
#ifdef PM_MPI
    State& s = state();
    if (!s.mpi) return;
    if (!s.released) MPI_Barrier(MPI_COMM_WORLD);
    s.mpi = false;
    MPI_Finalize();
#endif
}

struct Work
{
    const char* name = "";
    bool threadSafe = false; // false: one thread (the tasks call a non thread-safe back end)
    bool distribute = true;  // false: every rank does all the tasks itself (no exchange)
};
inline Work work(const char* name, bool threadSafe, bool distribute = true) { return Work{name, threadSafe, distribute}; }

struct Stats
{
    double seconds = 0;
    int threads = 1, ranks = 1;
};
inline Stats& lastStats()
{
    static Stats s;
    return s;
}

// the tasks 0..n-1: compute(i) on this rank (pack(i, buf) after it, for the other ranks); unpack(i, buf) on the
// ranks that did not compute i. cost[i]: estimate for the assignment (larger first).
template <class Compute, class Pack, class Unpack>
void run(const Work& w, std::size_t n, const std::vector<double>& cost, Compute&& compute, Pack&& pack, Unpack&& unpack)
{
    const int R = w.distribute ? ranks() : 1, me = w.distribute ? rank() : 0;
    std::vector<std::size_t> order(n);
    std::iota(order.begin(), order.end(), std::size_t(0));
    std::stable_sort(order.begin(), order.end(), [&](std::size_t a, std::size_t b) { return cost[a] > cost[b]; });
    // owner of each task: longest first to the least loaded rank (ties: lowest rank)
    std::vector<int> owner(n, 0);
    if (R > 1)
    {
        std::vector<double> load(std::size_t(R), 0.0);
        for (std::size_t i : order)
        {
            const int r = int(std::min_element(load.begin(), load.end()) - load.begin());
            owner[i] = r, load[std::size_t(r)] += std::max(cost[i], 1e-9);
        }
    }
    std::vector<std::size_t> mine;
    for (std::size_t i : order)
        if (owner[i] == me) mine.push_back(i);
    const int T = w.threadSafe ? std::min<int>(threads(), int(std::max<std::size_t>(mine.size(), 1))) : 1;
    std::string err;
#ifdef _OPENMP
#pragma omp parallel for schedule(dynamic, 1) num_threads(T) if (T > 1)
#endif
    for (std::size_t k = 0; k < mine.size(); ++k)
    {
        try
        {
            compute(mine[k]);
        }
        catch (const std::exception& e)
        {
#ifdef _OPENMP
#pragma omp critical(mm_par_err)
#endif
            err = e.what();
        }
    }
    if (!err.empty() && R == 1) throw std::runtime_error(err);
    lastStats().threads = T, lastStats().ranks = R;
#ifdef PM_MPI
    if (R > 1)
    {
        // consistency: the same task list everywhere
        double sig[2] = {double(n), std::accumulate(cost.begin(), cost.end(), 0.0)}, lo[2], hi[2];
        MPI_Allreduce(sig, lo, 2, MPI_DOUBLE, MPI_MIN, MPI_COMM_WORLD);
        MPI_Allreduce(sig, hi, 2, MPI_DOUBLE, MPI_MAX, MPI_COMM_WORLD);
        if (lo[0] != hi[0] || lo[1] != hi[1])
        {
            std::fprintf(stderr, "[MIMESH] MPI: '%s' isleri rank'ler arasinda farkli (%g-%g is); akis belirlenimci degil\n", w.name, lo[0], hi[0]);
            MPI_Abort(MPI_COMM_WORLD, 3);
        }
        // the results of this rank: (task, length, bytes) records; an error travels as a flagged record
        Buffer out;
        for (std::size_t i : mine)
        {
            Buffer one;
            pack(i, one);
            out.put<std::uint64_t>(i);
            out.putVec(one.b);
        }
        const int len = int(out.b.size());
        std::vector<int> lens(static_cast<std::size_t>(R), 0), offs(static_cast<std::size_t>(R), 0);
        MPI_Allgather(&len, 1, MPI_INT, lens.data(), 1, MPI_INT, MPI_COMM_WORLD);
        for (int r = 1; r < R; ++r) offs[std::size_t(r)] = offs[std::size_t(r - 1)] + lens[std::size_t(r - 1)];
        Buffer all;
        all.b.resize(std::size_t(offs.back() + lens.back()));
        MPI_Allgatherv(out.b.data(), len, MPI_CHAR, all.b.data(), lens.data(), offs.data(), MPI_CHAR, MPI_COMM_WORLD);
        for (int r = 0; r < R; ++r)
        {
            if (r == me) continue;
            Buffer part;
            part.b.assign(all.b.begin() + offs[std::size_t(r)], all.b.begin() + offs[std::size_t(r)] + lens[std::size_t(r)]);
            while (part.at < part.b.size())
            {
                const std::size_t i = std::size_t(part.get<std::uint64_t>());
                Buffer one;
                part.getVec(one.b);
                unpack(i, one);
            }
        }
        if (!err.empty()) throw std::runtime_error(err);
    }
#else
    (void)pack, (void)unpack;
#endif
}
} // namespace pm::mimesh::par

// gather_bench.cpp - gercek polyMesh uzerinde CSR toplama yontemleri: sure, ek bellek, seri ile ozdeslik.
// g++ -O2 -std=c++17 -fopenmp prototip/gather_bench.cpp -o gb ; ./gb <polyMesh dizini> [tekrar]
#include "dny_gather.hpp"
#include "foam_oku.hpp"
#include <chrono>
#include <cstdio>
template <class Off, class Item, class Emit> // uretimdeki yol: rowsAscending ile ayni
void atomik(int nRows, int64_t n, int nT, std::vector<Off>& start, std::vector<Item>& list, Emit&& emit)
{
    start.assign(size_t(nRows) + 1, 0);
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int64_t i = 0; i < n; ++i) emit(i, [&](int r) {
#pragma omp atomic
        start[size_t(r) + 1]++; });
    dny::checkedPrefix(start.data(), nRows);
    list.resize(size_t(start[size_t(nRows)]));
    std::vector<Off> fill(start.begin(), start.end() - 1);
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int64_t i = 0; i < n; ++i) emit(i, [&](int r) {
        Off k;
#pragma omp atomic capture
        k = fill[size_t(r)]++;
        list[size_t(k)] = Item(i); });
#pragma omp parallel for num_threads(nT) schedule(static)
    for (int r = 0; r < nRows; ++r)
    {
        Item* b = list.data() + start[size_t(r)]; const int m = int(start[size_t(r) + 1] - start[size_t(r)]);
        if (m > 32) std::sort(b, b + m);
        else for (int i = 1; i < m; ++i) for (int j = i; j > 0 && b[j - 1] > b[j]; --j) std::swap(b[j - 1], b[j]);
    }
}
template <class Emit> void dene(const char* ad, int nRows, int64_t n, int rep, Emit emit)
{
    std::vector<int64_t> s0; std::vector<int> l0; dny::gatherSeri(nRows, n, s0, l0, emit);
    for (int nT : {1, 2, 4, 8})
        for (int m = 0; m < 4; ++m)
        {
            if (m == 0 && nT > 1) continue;
            std::vector<double> t; bool ok = true; dny::gatherExtraBytes() = 0;
            for (int k = 0; k < rep; ++k)
            {
                std::vector<int64_t> s; std::vector<int> l;
                const auto a = std::chrono::steady_clock::now();
                if (m == 0) dny::gatherSeri(nRows, n, s, l, emit); else if (m == 1) atomik(nRows, n, nT, s, l, emit);
                else if (m == 2) dny::gatherAyrik(nRows, n, nT, s, l, emit); else dny::gatherKova(nRows, n, nT, s, l, emit);
                t.push_back(std::chrono::duration<double, std::milli>(std::chrono::steady_clock::now() - a).count());
                ok = ok && s == s0 && l == l0;
            }
            std::sort(t.begin(), t.end());
            const char* M[] = {"seri", "atomik", "ayrik", "kova"};
            std::printf("%-12s,%s,%d,%d,%lld,%zu,%.3f,%.3f,%.1f,%s\n", ad, M[m], nT, nRows, (long long)n, l0.size(), t[t.size() / 2], t[0], dny::gatherExtraBytes() / 1048576.0, ok ? "ozdes" : "FARKLI");
        }
}
int main(int c, char** v)
{
    const foam::Mesh m = foam::oku(v[1]); const int rep = c > 2 ? atoi(v[2]) : 11;
    const int nF = int(m.owner.size()), nI = int(m.neigh.size());
    std::printf("liste,yontem,is,satir,oge,girdi,medyan_ms,min_ms,ek_MB,sonuc\n");
    dene("hucre_yuz", m.nCells, nF, rep, [&](int64_t f, auto&& add) { add(m.owner[size_t(f)]); if (f < nI) add(m.neigh[size_t(f)]); });
    dene("nokta_yuz", int(m.pts.size()), nF, rep, [&](int64_t f, auto&& add) { for (int64_t k = m.fs[size_t(f)]; k < m.fs[size_t(f) + 1]; ++k) add(m.fv[size_t(k)]); });
    dene("cekisme_64", 64, int64_t(nF) * 4, rep, [&](int64_t f, auto&& add) { add(int((uint64_t(f) * 2654435761u >> 16) & 63)); }); // en kotu durum: 64 satir
}

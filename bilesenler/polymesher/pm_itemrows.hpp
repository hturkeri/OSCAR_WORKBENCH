// pm_itemrows.hpp - CSR "row -> items" (counting sort of items by a row number) with 64-bit row starts (v33.4).
//
// buildDual groups the tet faces (item 4t + f) and the tet edges (item 6t + e) by their smallest node.  The item
// numbers run up to 4 x nTets / 6 x nTets: with int items and int starts the lists stop at 2^31 - 1 items (~91 M
// polyhedral core cells for the face list, ~61 M for the edge list, 5.9 tets per node).  Here the ITEMS are unsigned
// 32-bit numbers (a tet list of up to 2^32 - 1 items: ~715 M tets, ~120 M core cells) and the ROW STARTS are int64_t
// (positions in the list reach 2^32 - 1, beyond int).  An item is decoded as t = item / 6 (edges) or item >> 2 (faces).
// More items than the item type holds is an error (std::length_error), not a silent wrap.
//
// The order inside a row is NOT fixed on 4 or more threads (atomic fill): the caller sorts every row by a unique key.
// posBase / idBase (default 0) are for tests: the starts begin at posBase and the stored item is idBase + item, so a
// small list exercises starts and item numbers beyond 2^31 (PM_TEST_HOOKS=1 PM_TETROWS_BIAS=1 in polyMesher; the
// decoding code subtracts idBase and the positions posBase).
#ifndef PM_ITEMROWS_HPP
#define PM_ITEMROWS_HPP

#include <cstddef>
#include <cstdint>
#include <limits>
#include <stdexcept>
#include <string>
#include <vector>

namespace pmir
{
// nThreads: the number of threads the caller wants (1-3: serial counting and filling is faster than the atomic one).
// rowOf(item) -> row number, 0 <= row < nRows.  Item is the stored item type (int or uint32_t); the first item is 0.
template <class Off, class Item, class RowOf>
inline void itemRows(int nRows, int64_t nItems, int nThreads, std::vector<Off>& start, std::vector<Item>& list, RowOf&& rowOf, Off posBase = 0,
                     Item idBase = 0)
{
    static_assert(sizeof(Off) >= sizeof(Item), "row starts must be at least as wide as the items");
    const int64_t maxItem = int64_t(std::numeric_limits<Item>::max()) - int64_t(idBase);
    if (nItems < 0 || nItems > maxItem)
        throw std::length_error(std::string("itemRows: more than ") + std::to_string(maxItem) + (idBase ? " items (after the test offset)" : " items") +
                                (std::numeric_limits<Item>::is_signed ? " (2^31 - 1)" : " (2^32 - 1)"));
    const int64_t n = nItems;
    start.assign(size_t(nRows) + 1, Off(0));
    list.resize(size_t(n));
    if (nThreads < 4)
    {
        for (int64_t i = 0; i < n; ++i) start[size_t(rowOf(Item(i))) + 1]++;
        for (int r = 0; r < nRows; ++r) start[size_t(r) + 1] += start[size_t(r)];
        std::vector<Off> fill(start.begin(), start.end() - 1);
        for (int64_t i = 0; i < n; ++i) list[size_t(fill[size_t(rowOf(Item(i)))]++)] = Item(Item(i) + idBase);
    }
    else
    {
#pragma omp parallel for num_threads(nThreads) schedule(static)
        for (int64_t i = 0; i < n; ++i)
        {
            const size_t r = size_t(rowOf(Item(i))) + 1;
#pragma omp atomic
            start[r]++;
        }
        for (int r = 0; r < nRows; ++r) start[size_t(r) + 1] += start[size_t(r)];
        std::vector<Off> fill(start.begin(), start.end() - 1);
#pragma omp parallel for num_threads(nThreads) schedule(static)
        for (int64_t i = 0; i < n; ++i)
        {
            Off k;
            const size_t r = size_t(rowOf(Item(i)));
#pragma omp atomic capture
            k = fill[r]++;
            list[size_t(k)] = Item(Item(i) + idBase);
        }
    }
    if (posBase != 0)
        for (Off& s : start) s += posBase;
}
// Prefix sum of row counts (start[r + 1] holds the count of row r, start[0] = 0) taken in 64 bit: a list that does not fit
// the offset type (int: 2^31 - 1 entries) is an error instead of a wrapped start.  Used by every int CSR list of the
// post-tet stages (rowsAscending: cell -> faces, adjacency of the renumbering, ...).
template <class Off>
inline void rowStartsPrefix(std::vector<Off>& start, int nRows)
{
    int64_t run = 0;
    for (int r = 0; r < nRows; ++r)
    {
        run += int64_t(start[size_t(r) + 1]);
        if (run > int64_t(std::numeric_limits<Off>::max()))
            throw std::length_error("CSR list with int row starts: more than 2^31 - 1 entries (cell -> faces / node adjacency lists: ~150 M cells; use 64-bit row starts)");
        start[size_t(r) + 1] = Off(run);
    }
}
} // namespace pmir

#endif

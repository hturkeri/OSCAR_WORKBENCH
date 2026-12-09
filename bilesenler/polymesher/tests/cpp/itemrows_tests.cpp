// itemrows_tests.cpp - unit tests of pm_itemrows.hpp (CSR row -> items with 64-bit row starts and uint32 items, v33.4).
// Plain main(), no framework.  Build and run (from the repository root):
//   g++ -O2 -std=c++17 -fopenmp -I. tests/cpp/itemrows_tests.cpp -o itemrows_tests && ./itemrows_tests
// Every check prints: name | input | expected | actual | PASS/FAIL.  Exit code 1 if any check fails.
// Items above 2^31 - 1 cannot be listed in memory in a test (2^31 items = 8 GB); the item NUMBERS above 2^31 and the
// row STARTS above 2^32 are exercised with the idBase / posBase offsets of the test hook (PM_TETROWS_BIAS in polyMesher),
// the overflow errors are raised before any allocation.
#include "pm_itemrows.hpp"

#include <algorithm>
#include <cstdio>
#include <random>
#include <string>

static int nPass = 0, nFail = 0;
static void checkTrue(const std::string& name, const std::string& input, bool ok)
{
    std::printf("%-58s | %-52s | %s\n", name.c_str(), input.c_str(), ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}

// reference: stable counting by row (items ascending inside a row)
static void reference(int nRows, const std::vector<int>& rowOfItem, std::vector<int64_t>& start, std::vector<uint32_t>& list)
{
    start.assign(size_t(nRows) + 1, 0);
    for (int r : rowOfItem) start[size_t(r) + 1]++;
    for (int r = 0; r < nRows; ++r) start[size_t(r) + 1] += start[size_t(r)];
    list.resize(rowOfItem.size());
    std::vector<int64_t> fill(start.begin(), start.end() - 1);
    for (size_t i = 0; i < rowOfItem.size(); ++i) list[size_t(fill[size_t(rowOfItem[i])]++)] = uint32_t(i);
}

static bool sameRows(int nRows, const std::vector<int64_t>& s, const std::vector<uint32_t>& l, const std::vector<int64_t>& rs, const std::vector<uint32_t>& rl,
                     int64_t posBase, uint32_t idBase)
{
    if (s.size() != rs.size() || l.size() != rl.size()) return false;
    for (int r = 0; r <= nRows; ++r)
        if (s[size_t(r)] != rs[size_t(r)] + posBase) return false;
    for (int r = 0; r < nRows; ++r)
    {
        std::vector<uint32_t> a(l.begin() + (s[size_t(r)] - posBase), l.begin() + (s[size_t(r) + 1] - posBase));
        for (uint32_t& x : a) x -= idBase;
        std::sort(a.begin(), a.end()); // the order inside a row is free on 4+ threads
        if (!std::equal(a.begin(), a.end(), rl.begin() + rs[size_t(r)])) return false;
    }
    return true;
}

int main()
{
    std::mt19937 rng(12345);
    const int nRows = 5000, nItems = 120000;
    std::vector<int> rowOfItem(nItems);
    for (int& r : rowOfItem) r = int(rng() % uint32_t(nRows)) / (1 + int(rng() % 3)); // uneven rows, some empty
    std::vector<int64_t> rs;
    std::vector<uint32_t> rl;
    reference(nRows, rowOfItem, rs, rl);

    // 1. same rows as the reference for 1, 2, 4, 8 threads, without and with the test offsets
    for (int th : {1, 2, 4, 8})
        for (int variant = 0; variant < 3; ++variant)
        {
            const int64_t posBase = variant == 0 ? 0 : (int64_t(1) << 33) + 5;
            const uint32_t idBase = variant == 0 ? 0u : variant == 1 ? uint32_t((int64_t(1) << 31) - nItems / 2) : 0xffffffffu - uint32_t(nItems);
            std::vector<int64_t> s;
            std::vector<uint32_t> l;
            pmir::itemRows(nRows, nItems, th, s, l, [&](uint32_t i) { return rowOfItem[i]; }, posBase, idBase);
            char nm[96], in[96];
            std::snprintf(nm, sizeof nm, "itemRows int64/uint32 threads=%d variant=%d", th, variant);
            std::snprintf(in, sizeof in, "%d rows, %d items, posBase %lld, idBase %u", nRows, nItems, (long long)posBase, idBase);
            checkTrue(nm, in, sameRows(nRows, s, l, rs, rl, posBase, idBase));
            if (variant == 1)
            {
                const bool above = std::any_of(l.begin(), l.end(), [](uint32_t x) { return x > 0x7fffffffu; });
                const bool below = std::any_of(l.begin(), l.end(), [](uint32_t x) { return x <= 0x7fffffffu; });
                checkTrue("item numbers on both sides of 2^31 (variant 1)", in, above && below);
                checkTrue("row starts beyond 2^32 (variant 1)", in, s.back() > int64_t(0xffffffffu));
            }
        }

    // 2. int / int (the boundary-layer join call) gives the old result
    {
        std::vector<int> s, l;
        pmir::itemRows(nRows, nItems, 4, s, l, [&](int i) { return rowOfItem[size_t(i)]; });
        bool ok = s.size() == rs.size();
        for (int r = 0; ok && r <= nRows; ++r) ok = s[size_t(r)] == rs[size_t(r)];
        for (int r = 0; ok && r < nRows; ++r)
        {
            std::vector<int> a(l.begin() + s[size_t(r)], l.begin() + s[size_t(r) + 1]);
            std::sort(a.begin(), a.end());
            ok = std::equal(a.begin(), a.end(), rl.begin() + rs[size_t(r)]);
        }
        checkTrue("itemRows int / int unchanged", "4 threads", ok);
    }

    // 3. limits: an explicit error before any allocation, never a wrap
    {
        std::vector<int64_t> s;
        std::vector<uint32_t> l;
        auto thrown = [&](int64_t n, uint32_t idBase) {
            try
            {
                pmir::itemRows(10, n, 1, s, l, [](uint32_t) { return 0; }, int64_t(0), idBase);
            }
            catch (const std::length_error& e)
            {
                return std::string(e.what()).find("itemRows: more than") == 0;
            }
            return false;
        };
        checkTrue("uint32 items: 2^32 items is an error", "nItems = 4294967296", thrown(int64_t(1) << 32, 0));
        checkTrue("uint32 items: item numbers past 2^32 - 1 are an error", "nItems = 100, idBase = 2^32 - 50", thrown(100, 0xffffffffu - 49u));
        checkTrue("uint32 items: negative count is an error", "nItems = -1", thrown(-1, 0));
        std::vector<int> si, li;
        bool ok = false;
        try
        {
            pmir::itemRows(10, int64_t(1) << 31, 1, si, li, [](int) { return 0; });
        }
        catch (const std::length_error& e)
        {
            ok = std::string(e.what()).find("itemRows: more than 2147483647") == 0;
        }
        checkTrue("int items: 2^31 items is an error", "nItems = 2147483648", ok);
        checkTrue("nothing was allocated by the failed calls", "start / list empty", s.empty() && l.empty() && si.empty() && li.empty());
    }

    // 4. rowStartsPrefix: 64-bit prefix sum, an int list of 2^31 entries or more is an error
    {
        std::vector<int> s{0, 1000000000, 1000000000, 100000000};
        pmir::rowStartsPrefix(s, 3);
        checkTrue("rowStartsPrefix int: 2.1e9 entries still fit", "counts 1e9, 1e9, 1e8", s[1] == 1000000000 && s[2] == 2000000000 && s[3] == 2100000000);
        std::vector<int> t{0, 1000000000, 1000000000, 200000000};
        bool thrown = false;
        try
        {
            pmir::rowStartsPrefix(t, 3);
        }
        catch (const std::length_error&)
        {
            thrown = true;
        }
        checkTrue("rowStartsPrefix int: 2.2e9 entries is an error", "counts 1e9, 1e9, 2e8", thrown);
        std::vector<int64_t> u{0, 1000000000, 1000000000, 2000000000};
        pmir::rowStartsPrefix(u, 3);
        checkTrue("rowStartsPrefix int64: 4e9 entries fit", "counts 1e9, 1e9, 2e9", u[3] == 4000000000LL);
    }

    std::printf("itemrows_tests: %d PASS, %d FAIL\n", nPass, nFail);
    return nFail ? 1 : 0;
}

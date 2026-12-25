// tani_tests.cpp - unit tests of pm_tani.hpp (diagnosis sets, layer statistics, file texts, switches).
// Plain main(), no framework.  Build and run from the repository root:
//   g++ -O1 -std=c++17 -I. tests/cpp/tani_tests.cpp -o tani_tests && ./tani_tests
// Every check prints: name | expected | actual | PASS/FAIL.  Exit code 1 if any check fails.
#include "pm_tani.hpp"

#include <cstdio>
#include <string>

static int nPass = 0, nFail = 0;
static void eq(const std::string& name, long expected, long actual)
{
    const bool ok = expected == actual;
    std::printf("%-58s | exp %-12ld | act %-12ld | %s\n", name.c_str(), expected, actual, ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static void eqs(const std::string& name, const std::string& expected, const std::string& actual)
{
    const bool ok = expected == actual;
    std::printf("%-58s | %s\n", name.c_str(), ok ? "PASS" : "FAIL");
    if (!ok) std::printf("--- expected\n%s\n--- actual\n%s\n", expected.c_str(), actual.c_str());
    (ok ? nPass : nFail)++;
}
static std::string ids(const std::vector<int>& v)
{
    std::string s;
    for (int i : v) s += std::to_string(i) + " ";
    return s;
}

// A chain of 6 cells 0-1-2-3-4-5: internal face f joins cells f and f+1 (5 internal faces); one boundary face per
// cell (faces 5..10, owner = f - 5).  Cells 0, 1 are layer cells of column 7 (layers 1, 2), 2..5 are core.
struct Chain
{
    std::vector<int> owner{0, 1, 2, 3, 4, 0, 1, 2, 3, 4, 5}, neigh{1, 2, 3, 4, 5};
    std::vector<double> ang{10, 75, 20, 88, 70, 0, 0, 0, 0, 0, 0};   // above 70: faces 1 and 3 (70 itself is not)
    std::vector<double> skew{0.1, 0.2, 0.3, 0.4, 0.5, 0.2, 0.2, 0.2, 0.2, 0.2, 6.0}; // above 4: boundary face 10 (cell 5)
    std::vector<char> badFace{0, 1, 0, 1, 0, 2, 0, 0, 0, 0, 3};      // face 5: wrong pyramid (cell 0)
    std::vector<char> cellBad{1, 1, 1, 1, 1, 1};
    std::vector<double> oq{0.5, 0.05, 0.3, 0.09, 0.2, 0.1};          // below 0.1: cells 1 and 3 (0.1 itself is not)
    std::vector<int> layer{1, 2, 0, 0, 0, 0}, column{7, 7, -1, -1, -1, -1};
    std::vector<char> isBl{1, 1, 0, 0, 0, 0};
    pmtani::Input in() const
    {
        pmtani::Input i;
        i.nCells = 6, i.nFaces = 11, i.nInternal = 5, i.owner = owner.data(), i.neigh = neigh.data();
        i.faceAng = ang.data(), i.faceSkew = skew.data(), i.badFace = badFace.data(), i.cellBad = cellBad.data(), i.cellOq = oq.data();
        i.cellLayer = layer.data(), i.cellColumn = column.data(), i.cellIsBl = isBl.data();
        return i;
    }
};

int main()
{
    using namespace pmtani;
    // ---- switches
    eq("parseMode auto / on / off / other", 1 * 1000 + 2 * 100 + 0 * 10 + 1, parseMode("auto") * 1000 + parseMode("on") * 100 + parseMode("off") * 10 + (parseMode("x") < 0));
    {
        Switch s = resolve(Auto, false, nullptr);
        eq("resolve: cfg auto, no env -> auto, no fields", Auto * 10 + 0, s.mode * 10 + s.fields);
        s = resolve(On, true, "off");
        eq("resolve: PM_TANI=off wins over cfg on + fields", Off * 10 + 0, s.mode * 10 + s.fields);
        s = resolve(Off, false, "alan");
        eq("resolve: PM_TANI=alan -> on + fields", On * 10 + 1, s.mode * 10 + s.fields);
        s = resolve(Auto, true, "on");
        eq("resolve: PM_TANI=on keeps cfg fields", On * 10 + 1, s.mode * 10 + s.fields);
        s = resolve(Auto, false, "bilinmeyen");
        eq("resolve: unknown value is ignored", Auto * 10 + 0, s.mode * 10 + s.fields);
        eq("wanted: auto, clean mesh -> no", 0, wanted(resolve(Auto, false, nullptr), 0, 0, 0, 0));
        eq("wanted: auto, 1 bad cell -> yes", 1, wanted(resolve(Auto, false, nullptr), 1, 0, 0, 0));
        eq("wanted: auto, only low OQ -> yes", 1, wanted(resolve(Auto, false, nullptr), 0, 0, 0, 3));
        eq("wanted: on, clean mesh -> yes", 1, wanted(resolve(On, false, nullptr), 0, 0, 0, 0));
        eq("wanted: off, bad cells -> no", 0, wanted(resolve(Off, false, nullptr), 5, 5, 5, 5));
    }
    // ---- classification
    Chain ch;
    const Input in = ch.in();
    const Result r = classify(in);
    eqs("nonOrthoYuzler (strictly above the limit)", "1 3 ", ids(r.faces[NonOrthoYuzler]));
    eqs("carpikYuzler", "10 ", ids(r.faces[CarpikYuzler]));
    eqs("gecersizYuzler", "5 ", ids(r.faces[GecersizYuzler]));
    eqs("kotuHucreler = Quality::bad", "0 1 2 3 4 5 ", ids(r.cells[KotuHucreler]));
    eqs("nonOrthoHucreler: both cells of each face", "1 2 3 4 ", ids(r.cells[NonOrthoHucreler]));
    eqs("carpikHucreler", "5 ", ids(r.cells[CarpikHucreler]));
    eqs("gecersizHucreler: bad, neither non-ortho nor skew", "0 ", ids(r.cells[GecersizHucreler]));
    eqs("dusukOQHucreler (strictly below 0.1)", "1 3 ", ids(r.cells[DusukOQHucreler]));
    eq("code of cell 1 (non-ortho + low OQ)", 1 | 8, r.code[1]);
    eq("code of cell 5 (skew)", 2, r.code[5]);
    eq("code of cell 0 (invalid only)", 4, r.code[0]);
    eq("kind: 0, 1 layer; 2 transition; 3 core", Katman * 1000 + Katman * 100 + Gecis * 10 + Cekirdek, r.kind[0] * 1000 + r.kind[1] * 100 + r.kind[2] * 10 + r.kind[3]);
    eq("kind counts of kotuHucreler (layer, transition, core)", 2 * 100 + 1 * 10 + 3,
       r.kindCount[KotuHucreler][Katman] * 100 + r.kindCount[KotuHucreler][Gecis] * 10 + r.kindCount[KotuHucreler][Cekirdek]);
    eq("cell 3: largest angle 88", 88, long(r.cellAng[3]));
    eq("face kinds: f0 layer, f1 transition, f2 core, f5 boundary", Katman * 1000 + Gecis * 100 + Cekirdek * 10 + Sinir,
       faceKind(in, 0) * 1000 + faceKind(in, 1) * 100 + faceKind(in, 2) * 10 + faceKind(in, 5));
    // ---- worst lists
    eqs("worst non-ortho cells: 88 deg (3, 4), then 75 (1, 2); ties by id", "3 4 1 ", ids(worstCells(in, r, NonOrthoHucreler, 3)));
    eqs("worst low-OQ cells: smallest first", "1 3 ", ids(worstCells(in, r, DusukOQHucreler, 10)));
    eqs("worst bad cells: invalid first, then by excess", "0 5 3 4 ", ids(worstCells(in, r, KotuHucreler, 4)));
    eqs("worst faces by angle", "3 1 ", ids(worstFaces(in, r, NonOrthoYuzler, 10)));
    eq("worst list is cut to n", 1, long(worstFaces(in, r, NonOrthoYuzler, 1).size()));
    // ---- layers
    {
        const LayerStats ls = layerStats(ch.layer.data(), ch.column.data(), 6);
        eq("layer cells", 2, ls.layerCells);
        eq("columns", 1, ls.columns);
        eq("sum of the column heights = layer cells", ls.layerCells, ls.sumColumnHeights);
        eq("cells of layer 0 / 1 / 2", 4 * 100 + 1 * 10 + 1, ls.perLayer[0] * 100 + ls.perLayer[1] * 10 + ls.perLayer[2]);
        eq("consistent", 1, ls.consistent);
        std::vector<int> l2 = ch.layer;
        l2[1] = 3; // column 7 has layers 1 and 3: a gap
        eq("a gap in a column is not consistent", 0, layerStats(l2.data(), ch.column.data(), 6).consistent);
        eq("no arrays -> have = false", 0, layerStats(nullptr, nullptr, 6).have);
    }
    // ---- file texts
    eqs("cellSet text", "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       cellSet;\n    note        \"polyMesher tani\";\n"
                        "    location    \"constant/polyMesh/sets\";\n    object      kotuHucreler;\n}\n\n3\n(\n4\n9\n12\n)\n",
        setText("cellSet", "kotuHucreler", {4, 9, 12}));
    {
        const std::vector<PatchInfo> patches{{"duvar", "wall", 5, 2}, {"bos", "wall", 7, 0}, {"per_a", "cyclic", 7, 2}, {"cikis", "patch", 9, 2}};
        const std::string t = fieldText("katmanNo", 6, ch.owner.data(), patches, [&](int c) { return long(ch.layer[size_t(c)]); });
        eqs("volScalarField text",
            "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       volScalarField;\n    note        \"polyMesher tani\";\n"
            "    location    \"0\";\n    object      katmanNo;\n}\n\ndimensions      [0 0 0 0 0 0 0];\n\n"
            "internalField   nonuniform List<scalar> \n6\n(\n1\n2\n0\n0\n0\n0\n)\n;\n\nboundaryField\n{\n"
            "    duvar\n    {\n        type            calculated;\n        value           nonuniform List<scalar> \n2\n(\n1\n2\n)\n;\n    }\n"
            "    per_a\n    {\n        type            cyclic;\n    }\n"
            "    cikis\n    {\n        type            calculated;\n        value           nonuniform List<scalar> \n2\n(\n0\n0\n)\n;\n    }\n}\n",
            t);
    }
    // ---- JSON: deterministic, lists only the non-empty sets, boxes are the union of the entry boxes
    {
        const GeomFn cg = [](int c) {
            Box b;
            b.c[0] = c, b.lo[0] = c - 0.5, b.hi[0] = c + 0.5, b.hi[1] = 1, b.hi[2] = 1;
            return b;
        };
        const GeomFn fg = [](int f) {
            Box b;
            b.c[0] = f + 0.5, b.lo[0] = b.hi[0] = f + 0.5, b.hi[1] = 1, b.hi[2] = 1;
            return b;
        };
        JsonInfo info;
        info.program = "polyMesher-test", info.mode = "auto", info.logBadCells = 6, info.logNonOrtho = 2, info.logSkew = 1, info.logOqBelow = 2;
        const LayerStats ls = layerStats(ch.layer.data(), ch.column.data(), 6);
        const std::string a = jsonText(in, r, ls, info, cg, fg), b = jsonText(in, r, ls, info, cg, fg);
        eq("JSON: two calls give the same bytes", 1, a == b);
        eq("JSON: carries the marker", 1, a.find(kMarker) != std::string::npos);
        eq("JSON: every non-empty set is listed once", 8, [&] {
            long n = 0;
            for (size_t p = a.find("{\"ad\": "); p != std::string::npos; p = a.find("{\"ad\": ", p + 1)) n++;
            return n;
        }());
        eq("JSON: box of nonOrthoHucreler (cells 1..4) = [0.5, 4.5]", 1,
           a.find("\"ad\": \"nonOrthoHucreler\"") != std::string::npos && a.find("\"kutu\": {\"min\": [0.5, 0, 0], \"max\": [4.5, 1, 1]}") != std::string::npos);
        eq("JSON: worst non-ortho cell row", 1,
           a.find("{\"hucre\": 3, \"merkez\": [3, 0, 0], \"deger\": 88, \"nonortho_derece\": 88, \"carpiklik\": 0.4, \"oq\": 0.09, \"tur\": \"cekirdek\", "
                  "\"katman\": 0, \"sutun\": -1}") != std::string::npos);
        eq("JSON: worst face row", 1,
           a.find("{\"yuz\": 3, \"merkez\": [3.5, 0, 0], \"deger\": 88, \"tur\": \"cekirdek\", \"sahip\": 3, \"komsu\": 4}") != std::string::npos);
        // an empty set is left out
        Chain c2;
        c2.skew[10] = 0.2, c2.badFace[10] = 0;
        const Input in2 = c2.in();
        const Result r2 = classify(in2);
        const std::string e = jsonText(in2, r2, ls, info, cg, fg);
        eq("JSON: empty carpikHucreler / carpikYuzler are not listed", 1,
           e.find("\"ad\": \"carpikHucreler\"") == std::string::npos && e.find("\"ad\": \"carpikYuzler\"") == std::string::npos &&
               e.find("\"carpikHucreler\": 0") != std::string::npos);
    }
    // ---- files: marker, stale removal never touches a foreign file
    {
        namespace fs = std::filesystem;
        const fs::path d = fs::temp_directory_path() / "pm_tani_tests_dir";
        fs::remove_all(d);
        fs::create_directories(d);
        writeFile(d / "bizim", setText("cellSet", "bizim", {1}));
        writeFile(d / "yabanci", "FoamFile\n{\n    class cellSet;\n    object yabanci;\n}\n1\n(\n1\n)\n");
        eq("isOurs: file of this writer", 1, isOurs(d / "bizim"));
        eq("isOurs: foreign set", 0, isOurs(d / "yabanci"));
        eq("removeStale removes ours", 1, removeStale(d / "bizim") && !fs::exists(d / "bizim"));
        eq("removeStale keeps a foreign file", 1, !removeStale(d / "yabanci") && fs::exists(d / "yabanci"));
        eq("removeStale: missing file", 0, removeStale(d / "yok"));
        fs::remove_all(d);
    }
    std::printf("\n%d passed, %d failed\n", nPass, nFail);
    return nFail ? 1 : 0;
}

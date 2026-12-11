// debug_tests.cpp - tests of the full debug report (pm_debug.hpp): level parsing, line analysis, and a real tee of
// stdout / stderr into the debug log + summary JSON (the console output must stay byte-identical).
//   g++ -O2 -std=c++17 -I. tests/cpp/debug_tests.cpp -o debug_tests && ./debug_tests
#include "pm_debug.hpp"

#include <cstdio>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>

static int nPass = 0, nFail = 0;
static std::FILE* out = nullptr; // results go to a copy of the original stdout (stdout itself is tee'd in a test)
static void checkTrue(const std::string& name, const std::string& expected, bool ok)
{
    std::fprintf(out, "%-60s | exp %-34s | %s\n", name.c_str(), expected.c_str(), ok ? "PASS" : "FAIL");
    std::fflush(out);
    (ok ? nPass : nFail)++;
}
static std::string slurp(const std::string& p)
{
    std::ifstream f(p, std::ios::binary);
    std::ostringstream s;
    s << f.rdbuf();
    return s.str();
}

int main(int argc, char** argv)
{
    out = stdout;
    // ---- levels
    checkTrue("parseLevel full/tam/2", "2", pmdbg::parseLevel("full") == 2 && pmdbg::parseLevel("TAM") == 2 && pmdbg::parseLevel("2") == 2);
    checkTrue("parseLevel on/1/true", "1", pmdbg::parseLevel("on") == 1 && pmdbg::parseLevel("1") == 1 && pmdbg::parseLevel("true") == 1);
    checkTrue("parseLevel off/0/empty", "0", pmdbg::parseLevel("off") == 0 && pmdbg::parseLevel("0") == 0 && pmdbg::parseLevel("") == 0);
    checkTrue("parseLevel rejects other words", "-1", pmdbg::parseLevel("maybe") == -1);
    // ---- line analysis
    {
        auto a = pmdbg::analyse("[STAGE] TET end 1.234s tets=100 cpu_s=2.0 is_parcacigi=4");
        checkTrue("STAGE end parsed", "TET end '1.234s ...'", a.tag == "STAGE" && a.stage == "TET" && a.stageEvent == "end" && a.rest.rfind("1.234s", 0) == 0);
        auto b = pmdbg::analyse("[STAGE] BL fail BL front crosses itself");
        checkTrue("STAGE fail = error", "kind 2", b.stageEvent == "fail" && b.kind == 2 && b.rest == "BL front crosses itself");
        checkTrue("tag after spaces", "POLYQ", pmdbg::analyse("   [POLYQ] nonOrtho max 61").tag == "POLYQ");
        checkTrue("no tag in a bracket with spaces", "''", pmdbg::analyse("[a b] x").tag.empty());
        checkTrue("Gmsh warning", "kind 1", pmdbg::analyse("Warning : 3 elements remain invalid").kind == 1);
        checkTrue("error line", "kind 2", pmdbg::analyse("error: patch inlet: no face 99").kind == 2);
        auto r = pmdbg::analyse("RESULT: mesh valid, some cells exceed the quality limits  (3.0s)");
        checkTrue("RESULT exceeding limits = warning", "result, kind 1", r.result && r.kind == 1);
        auto r2 = pmdbg::analyse("RESULT: MESH INVALID");
        checkTrue("RESULT invalid = error", "result, kind 2", r2.result && r2.kind == 2);
        checkTrue("plain line", "kind 0, no tag", pmdbg::analyse("    Gmsh threads: 4").kind == 0);
    }
    // ---- tee round trip: stdout / stderr into this process's own capture file
    {
        const std::string dir = "debug_tests_tmp";
        std::filesystem::remove_all(dir);
        std::filesystem::create_directories(dir);
        std::ofstream(dir + "/case.cfg") << "geometry x.step\ndebug full\n";
        // the console of this test: a file (stdout and stderr both), restored afterwards
        std::fflush(stdout);
        const int keepOut = pmdbg::dDup(1), keepErr = pmdbg::dDup(2);
        out = fdopen(pmdbg::dDup(1), "w");
        std::FILE* cons = std::fopen((dir + "/console.txt").c_str(), "wb");
        pmdbg::dDup2(fileno(cons), 1), pmdbg::dDup2(fileno(cons), 2);
        std::setvbuf(stdout, nullptr, _IOLBF, 0);
        const bool ok = pmdbg::start(2, dir + "/out/polyMesher_debug.log", dir + "/case.cfg", "test", argc, argv);
        std::printf("[STAGE] SURFACE begin\n");
        std::printf("[SURF] 120 triangles\n");
        std::fprintf(stderr, "Warning : a Gmsh warning\n");
        std::printf("[MEM] stage=SURFACE rss=12.5 tepe=20.0\n");
        std::printf("[STAGE] SURFACE end 0.500s cpu_s=0.4 is_parcacigi=1\n");
        std::printf("[STAGE] TET begin\n");
        std::printf("[STAGE] TET fail tet mesher failed\n");
        std::cerr << "error: " << "tet mesher failed" << '\n';
        std::printf("RESULT: MESH INVALID\n");
        pmdbg::addTimer("tets", 1.5, 1.0, 2);
        pmdbg::finish(1);
        std::fflush(stdout);
        pmdbg::dDup2(keepOut, 1), pmdbg::dDup2(keepErr, 2);
        std::fclose(cons);
        checkTrue("start opens the report", "true", ok);
        const std::string c = slurp(dir + "/console.txt");
        checkTrue("console keeps every line in order", "order kept",
                  c.find("[SURF] 120") < c.find("Warning : a Gmsh") && c.find("Warning : a Gmsh") < c.find("[MEM] stage") &&
                      c.find("[STAGE] TET fail") < c.find("error: tet mesher failed\n") && c.find("error: tet mesher failed\n") < c.find("RESULT"));
        checkTrue("console line of the debug layer", "[DEBUG] ... log=", c.find("[DEBUG] tam debug raporu acik (seviye full)") != std::string::npos);
        const std::string L = slurp(dir + "/out/polyMesher_debug.log");
        checkTrue("log: cfg echoed", "# cfg    2 | debug full", L.find("# cfg    2 | debug full") != std::string::npos);
        checkTrue("log: stage column", "SURFACE  ] [SURF]", L.find("SURFACE    ] [SURF] 120 triangles") != std::string::npos);
        checkTrue("log: switches", "PM_DIAG=1", L.find("PM_DIAG=") != std::string::npos);
        checkTrue("log: end line", "# son: durum=bitti cikis_kodu=1", L.find("# son: durum=bitti cikis_kodu=1") != std::string::npos);
        const std::string J = slurp(dir + "/out/polyMesher_debug.json");
        checkTrue("json: schema", "polyMesher.debug/1", J.find("\"sema\": \"polyMesher.debug/1\"") != std::string::npos);
        checkTrue("json: SURFACE done 0.5 s, peak 20 MB", "tamam",
                  J.find("{\"ad\": \"SURFACE\", \"durum\": \"tamam\"") != std::string::npos && J.find("\"sure_s\": 0.500, \"bellek_mb\": 12.5, \"tepe_mb\": 20.0") != std::string::npos);
        checkTrue("json: TET failed", "basarisiz", J.find("{\"ad\": \"TET\", \"durum\": \"basarisiz\"") != std::string::npos);
        checkTrue("json: result", "MESH INVALID", J.find("\"sonuc\": \"RESULT: MESH INVALID\"") != std::string::npos);
        checkTrue("json: 1 warning, 3 errors", "counts", J.find("\"uyarilar_sayisi\": 1") != std::string::npos && J.find("\"hatalar_sayisi\": 3") != std::string::npos);
        checkTrue("json: exit code / state", "1 / bitti", J.find("\"cikis_kodu\": 1") != std::string::npos && J.find("\"durum\": \"bitti\"") != std::string::npos);
        checkTrue("json: tag counts", "\"SURF\": 1", J.find("\"SURF\": 1") != std::string::npos);
        checkTrue("json: timers", "tets 1.5 s", J.find("{\"ad\": \"tets\", \"sure_s\": 1.500") != std::string::npos);
        checkTrue("json: last lines kept for a failed run", "son_satirlar", J.find("\"son_satirlar\": [\n  ") != std::string::npos);
        std::filesystem::remove_all(dir);
    }
    std::fprintf(out, "\n%d checks: %d passed, %d failed\n", nPass + nFail, nPass, nFail);
    return nFail ? 1 : 0;
}

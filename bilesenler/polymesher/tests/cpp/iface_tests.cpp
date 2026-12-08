// iface_tests.cpp - unit tests of pm_ifacefmt.hpp (.pmif v1: exact hex-float codec, SHA-256, record writer / reader).
// Plain main(), no framework.  Build and run (from the repository root):
//   g++ -O1 -std=c++17 -I. tests/cpp/iface_tests.cpp -o iface_tests && ./iface_tests
// Every check prints: name | input | expected | actual | PASS/FAIL.  Exit code 1 if any check fails.
// These are tests of THIS implementation (contract docs/bolgeli_ag_sozlesmesi.md, section 2).
#include "pm_ifacefmt.hpp"

#include <cmath>
#include <functional>
#include <iterator>
#include <cstdio>
#include <limits>
#include <random>
#include <string>

static int nPass = 0, nFail = 0;
static void check(const std::string& name, const std::string& input, const std::string& expected, const std::string& actual)
{
    const bool ok = expected == actual;
    std::printf("%-44s | %-40s | exp %-26s | act %-26s | %s\n", name.c_str(), input.c_str(), expected.c_str(), actual.c_str(), ok ? "PASS" : "FAIL");
    (ok ? nPass : nFail)++;
}
static std::string bits(double v)
{
    uint64_t b;
    std::memcpy(&b, &v, 8);
    char s[20];
    std::snprintf(s, sizeof s, "%016llx", (unsigned long long)b);
    return s;
}
static std::string thrown(const std::function<void()>& f)
{
    try
    {
        f();
    }
    catch (const std::exception&)
    {
        return "throws";
    }
    return "no exception";
}

int main()
{
    using namespace pmif;
    // 1. hex floats: fixed values (C99 %a canonical form of glibc for normal numbers)
    const double fixed[] = {0.0, -0.0, 1.0, -1.5, 0.1, 3.141592653589793, 1e-300, 1e300, std::numeric_limits<double>::max(),
                            std::numeric_limits<double>::min(), std::numeric_limits<double>::denorm_min(), 2.5e-310, -40.0000001, 0.001};
    for (double v : fixed)
    {
        const std::string h = hexd(v);
        check("hexd/parseHex round trip (bits)", h, bits(v), bits(parseHex(h)));
        check("Python-compatible: strtod reads it", h, bits(v), bits(std::strtod(h.c_str(), nullptr)));
        if (std::isnormal(v))
        {
            char g[64];
            std::snprintf(g, sizeof g, "%a", v);
            check("same text as glibc %a (normal)", h, g, h);
        }
    }
    check("zero", "0.0", "0x0p+0", hexd(0.0));
    check("negative zero", "-0.0", "-0x0p+0", hexd(-0.0));
    check("subnormal: 13 digits", "denorm_min", "0x0.0000000000001p-1022", hexd(std::numeric_limits<double>::denorm_min()));
    // 2. random doubles (all exponents): exact round trip
    std::mt19937_64 rng(12345);
    long bad = 0;
    for (int i = 0; i < 200000; ++i)
    {
        uint64_t b = rng();
        double v;
        std::memcpy(&v, &b, 8);
        if (!std::isfinite(v)) continue;
        bad += bits(parseHex(hexd(v))) != bits(v);
    }
    check("200000 random bit patterns round trip", "mt19937_64 seed 12345", "0", std::to_string(bad));
    // 3. the parser rejects what hexd does not write
    for (const char* s : {"1.0", "0x1.8", "0x1.8p", "0x2p+0", "0x1.8p+1x", "0x1.00000000000000p+0", "0x0.8p+0", "inf", "nan", "", "0x1p+1024"})
        check("parseHex rejects", std::string("'") + s + "'", "throws", thrown([&] { parseHex(s); }));
    check("hexd rejects inf", "inf", "throws", thrown([] { hexd(std::numeric_limits<double>::infinity()); }));
    // 4. SHA-256 (FIPS 180-2 examples)
    check("sha256('abc')", "abc", "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad", sha256("abc"));
    check("sha256('')", "''", "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855", sha256(""));
    check("sha256(448 bits)", "abcdbcde...nopq", "248d6a61d20638b8e5c026930c3e6039a33ce45964ff2167f6ecedd419db06c1",
          sha256("abcdbcdecdefdefgefghfghighijhijkijkljklmklmnlmnomnopnopq"));
    check("sha256(1e6 x 'a')", "a x 1000000", "cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0", sha256(std::string(1000000, 'a')));
    // 5. record round trip
    Record R;
    R.iface = "1", R.patch = "arayuz_1", R.region = "bolge 1", R.scale = 0.001, R.geoSha = "abc", R.cfgSha = "def";
    Ent e;
    e.dim = 2, e.tag = 6, e.nodes = {10, 11, 12}, e.xyz = {0.1, 0.2, 0.3, 1, 2, 3, -4, 5.5, 1e-310}, e.bnd = {3, 4}, e.conn = {10, 11, 12};
    R.ents.push_back(e);
    R.hasBl = true, R.blLevels = 2;
    BlNode b1;
    b1.b[0] = 1, b1.c[0] = 1.25;
    BlNode b2 = b1;
    b2.n = 2, b2.h = {0.1, 0.12}, b2.p = {0, 0, 0, 0, 0.1, 0, 0, 0.22, 0};
    R.bl = {b1, b2};
    R.pts = {0, 0, 0, 1, 0, 0, 1, 1, 0, 0, 1, 0};
    R.ptKind = {1, 0, 0, 1};
    R.faces = {{0, 1, 2}, {0, 2, 3}};
    const std::string f = "iface_tests_tmp.pmif";
    writeRecord(f, R);
    const Record Q = readRecord(f);
    check("record: region name with space -> token", "'bolge 1'", "bolge_1", Q.region);
    check("record: scale bits", "0.001", bits(0.001), bits(Q.scale));
    check("record: surface node bits (subnormal)", "1e-310", bits(1e-310), bits(Q.ents[0].xyz[8]));
    check("record: bl column level", "p[7]", bits(0.22), bits(Q.bl[1].p[7]));
    check("record: bl non-column", "n", "-1", std::to_string(Q.bl[0].n));
    check("record: faces", "F 2", "0 2 3", std::to_string(Q.faces[1][0]) + " " + std::to_string(Q.faces[1][1]) + " " + std::to_string(Q.faces[1][2]));
    check("record: point kind", "P 3", "1", std::to_string(Q.ptKind[3]));
    check("record: poly sha as written", "sha256 poly", R.sha.at("poly"), Q.sha.at("poly"));
    // 6. damaged / truncated / foreign files
    std::string text;
    {
        std::ifstream is(f, std::ios::binary);
        text.assign(std::istreambuf_iterator<char>(is), {});
    }
    auto withText = [&](const std::string& t) {
        std::ofstream os(f, std::ios::binary | std::ios::trunc);
        os << t;
        os.close();
        return thrown([&] { readRecord(f); });
    };
    std::string dam = text;
    dam[dam.find("P 0x1p+0")] = 'Q';
    check("damaged point line -> error", "P -> Q", "throws", withText(dam));
    dam = text;
    const size_t at = dam.find("0x1.999999999999ap-4"); // 0.1 in the surface section
    dam.replace(at, 20, "0x1.999999999999bp-4");
    check("changed bit in a section -> SHA error", "0.1 + 1 ulp", "throws", withText(dam));
    check("truncated (no end) -> error", "cut", "throws", withText(text.substr(0, text.size() - 4)));
    std::string crlf;
    for (char ch : text) crlf += ch == '\n' ? std::string("\r\n") : std::string(1, ch);
    check("CR LF line ends -> error", "unix2dos", "throws", withText(crlf));
    check("not PMIF -> error", "PMIF 2", "throws", withText("PMIF 2\n" + text.substr(7)));
    std::string unk = text;
    const std::string extra = "section cells 1\nX 0x1p+0\n";
    unk.insert(unk.find("sha256 surface"), extra);
    unk.insert(unk.find("end\n"), "sha256 cells " + sha256(extra) + "\n");
    check("unknown section with its sha -> skipped", "section cells", "no exception", withText(unk));
    check("idFromPatch", "arayuz_12", "12", idFromPatch("arayuz_12"));
    check("idFromPatch (other name)", "kesim", "kesim", idFromPatch("kesim"));
    std::remove(f.c_str());
    std::printf("\niface_tests: %d PASS, %d FAIL\n", nPass, nFail);
    return nFail ? 1 : 0;
}

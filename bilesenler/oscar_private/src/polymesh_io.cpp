// OpenFOAM polyMesh dosya biçimi okuyucu/yazıcı — özgün uygulama (yalnız dosya biçimi uyumluluğu).
// Desteklenen: format ascii|binary, arch "LSB;label=32|64;scalar=32|64", faces: faceList | faceCompactList.
#include <algorithm>
#include <cctype>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <sstream>

#include "mesh.hpp"

namespace oscar {

namespace {

struct FoamFile {
    std::string path;
    std::string data;
    size_t pos = 0;
    std::string format = "ascii", cls;
    int labelBytes = 4, scalarBytes = 8;

    explicit FoamFile(const std::string& p) : path(p) {
        std::ifstream f(p, std::ios::binary);
        if (!f) {
            std::ifstream gz(p + ".gz", std::ios::binary);
            if (gz) throw Error(p + ".gz: sıkıştırılmış polyMesh desteklenmiyor (writeCompression off ile yazın)");
            throw Error("dosya açılamadı: " + p);
        }
        std::stringstream ss;
        ss << f.rdbuf();
        data = ss.str();
        parseHeader();
    }
    [[noreturn]] void fail(const std::string& w) const { throw Error(path + ": " + w); }

    void skipWs() {
        while (pos < data.size()) {
            char c = data[pos];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r' || c == '\f') { ++pos; continue; }
            if (c == '/' && pos + 1 < data.size()) {
                if (data[pos + 1] == '/') { while (pos < data.size() && data[pos] != '\n') ++pos; continue; }
                if (data[pos + 1] == '*') {
                    size_t e = data.find("*/", pos + 2);
                    pos = e == std::string::npos ? data.size() : e + 2;
                    continue;
                }
            }
            break;
        }
    }
    void parseHeader() {
        size_t h = data.find("FoamFile");
        if (h == std::string::npos) fail("FoamFile başlığı yok");
        size_t o = data.find('{', h), e = data.find('}', o);
        if (o == std::string::npos || e == std::string::npos) fail("FoamFile başlığı bozuk");
        std::string head = data.substr(o + 1, e - o - 1);
        auto get = [&](const std::string& key) -> std::string {
            size_t k = 0;
            while ((k = head.find(key, k)) != std::string::npos) {
                bool startOk = k == 0 || std::isspace((unsigned char)head[k - 1]);
                size_t after = k + key.size();
                if (startOk && after < head.size() && std::isspace((unsigned char)head[after])) {
                    size_t sc = head.find(';', after);
                    std::string v = head.substr(after, sc - after);
                    v.erase(0, v.find_first_not_of(" \t\r\n\""));
                    v.erase(v.find_last_not_of(" \t\r\n\"") + 1);
                    return v;
                }
                k = after;
            }
            return "";
        };
        format = get("format");
        cls = get("class");
        std::string arch = get("arch");
        if (!arch.empty()) {
            if (arch.find("MSB") != std::string::npos) fail("MSB (big-endian) ikili biçim desteklenmiyor");
            if (arch.find("label=64") != std::string::npos) labelBytes = 8;
            if (arch.find("scalar=32") != std::string::npos) scalarBytes = 4;
        }
        pos = e + 1;
    }
    bool binary() const { return format == "binary"; }

    long long readInt() {
        skipWs();
        size_t s = pos;
        if (pos < data.size() && (data[pos] == '-' || data[pos] == '+')) ++pos;
        while (pos < data.size() && std::isdigit((unsigned char)data[pos])) ++pos;
        if (s == pos) fail("tamsayı bekleniyordu (konum " + std::to_string(s) + ")");
        return std::stoll(data.substr(s, pos - s));
    }
    double readScalar() {
        skipWs();
        const char* b = data.c_str() + pos;
        char* e = nullptr;
        double v = std::strtod(b, &e);
        if (e == b) fail("sayı bekleniyordu");
        pos += size_t(e - b);
        return v;
    }
    void expect(char c) {
        skipWs();
        if (pos >= data.size() || data[pos] != c) fail(std::string("'") + c + "' bekleniyordu");
        ++pos;
    }
    bool peek(char c) {
        skipWs();
        return pos < data.size() && data[pos] == c;
    }
    // ikili blok: "(" + bytes + ")"
    const char* rawBlock(size_t nbytes) {
        expect('(');
        if (pos + nbytes > data.size()) fail("ikili liste kısa");
        const char* p = data.data() + pos;
        pos += nbytes;
        expect(')');
        return p;
    }
    label rawLabel(const char* p, size_t i) const {
        if (labelBytes == 4) { std::int32_t v; std::memcpy(&v, p + 4 * i, 4); return v; }
        std::int64_t v; std::memcpy(&v, p + 8 * i, 8); return v;
    }
    double rawScalar(const char* p, size_t i) const {
        if (scalarBytes == 8) { double v; std::memcpy(&v, p + 8 * i, 8); return v; }
        float v; std::memcpy(&v, p + 4 * i, 4); return v;
    }

    std::vector<label> labelList() {
        long long n = readInt();
        std::vector<label> out(static_cast<size_t>(std::max(0LL, n)));
        if (n == 0) {
            if (peek('(')) { expect('('); expect(')'); }
            return out;
        }
        if (peek('{')) {  // tek düze değer
            expect('{');
            label v = label(readInt());
            expect('}');
            std::fill(out.begin(), out.end(), v);
            return out;
        }
        if (binary()) {
            const char* p = rawBlock(static_cast<size_t>(n) * size_t(labelBytes));
            for (long long i = 0; i < n; ++i) out[size_t(i)] = rawLabel(p, size_t(i));
        } else {
            expect('(');
            for (long long i = 0; i < n; ++i) out[size_t(i)] = label(readInt());
            expect(')');
        }
        return out;
    }
    std::vector<Vec3> vectorList() {
        long long n = readInt();
        std::vector<Vec3> out(static_cast<size_t>(std::max(0LL, n)));
        if (n == 0) {
            if (peek('(')) { expect('('); expect(')'); }
            return out;
        }
        if (binary()) {
            const char* p = rawBlock(static_cast<size_t>(n) * 3 * size_t(scalarBytes));
            for (long long i = 0; i < n; ++i)
                out[size_t(i)] = Vec3(rawScalar(p, 3 * size_t(i)), rawScalar(p, 3 * size_t(i) + 1),
                                      rawScalar(p, 3 * size_t(i) + 2));
        } else {
            expect('(');
            for (long long i = 0; i < n; ++i) {
                expect('(');
                double x = readScalar(), y = readScalar(), z = readScalar();
                expect(')');
                out[size_t(i)] = Vec3(x, y, z);
            }
            expect(')');
        }
        return out;
    }
    void faces(std::vector<label>& offsets, std::vector<label>& conn) {
        if (cls == "faceCompactList") {
            offsets = labelList();
            conn = labelList();
            if (offsets.empty()) offsets.push_back(0);
            return;
        }
        // faceList: n ( k(a b c) ... )
        long long n = readInt();
        offsets.assign(1, 0);
        offsets.reserve(static_cast<size_t>(n) + 1);
        conn.clear();
        if (binary()) fail("ikili faceList desteklenmiyor (faceCompactList bekleniyordu)");
        expect('(');
        for (long long i = 0; i < n; ++i) {
            long long k = readInt();
            expect('(');
            for (long long j = 0; j < k; ++j) conn.push_back(label(readInt()));
            expect(')');
            offsets.push_back(label(conn.size()));
        }
        expect(')');
    }
};

std::string resolveDir(const std::string& path) {
    auto exists = [](const std::string& p) {
        std::ifstream f(p);
        if (f) return true;
        std::ifstream g(p + ".gz");
        return bool(g);
    };
    for (const std::string& cand : {path, path + "/polyMesh", path + "/constant/polyMesh"})
        if (exists(cand + "/faces")) return cand;
    throw Error(path + ": polyMesh bulunamadı (constant/polyMesh/faces yok)");
}

std::vector<Patch> readBoundary(const std::string& file) {
    std::ifstream f(file, std::ios::binary);
    if (!f) throw Error("dosya açılamadı: " + file);
    std::stringstream ss;
    ss << f.rdbuf();
    std::string d = ss.str();
    size_t h = d.find("FoamFile");
    size_t p = h == std::string::npos ? 0 : d.find('}', h) + 1;
    // yorumları temizle
    std::string s;
    s.reserve(d.size());
    for (size_t i = p; i < d.size(); ++i) {
        if (d[i] == '/' && i + 1 < d.size() && d[i + 1] == '/') { while (i < d.size() && d[i] != '\n') ++i; continue; }
        if (d[i] == '/' && i + 1 < d.size() && d[i + 1] == '*') { size_t e = d.find("*/", i + 2); i = e == std::string::npos ? d.size() : e + 1; continue; }
        s += d[i];
    }
    size_t lp = s.find('(');
    if (lp == std::string::npos) throw Error(file + ": yama listesi yok");
    std::vector<Patch> out;
    size_t i = lp + 1;
    auto ws = [&]() { while (i < s.size() && std::isspace((unsigned char)s[i])) ++i; };
    while (true) {
        ws();
        if (i >= s.size() || s[i] == ')') break;
        size_t b = i;
        while (i < s.size() && !std::isspace((unsigned char)s[i]) && s[i] != '{') ++i;
        Patch pt;
        pt.name = s.substr(b, i - b);
        ws();
        if (i >= s.size() || s[i] != '{') throw Error(file + ": '" + pt.name + "' için '{' yok");
        int depth = 0;
        size_t e = i;
        for (; e < s.size(); ++e) {
            if (s[e] == '{') ++depth;
            else if (s[e] == '}' && --depth == 0) break;
        }
        std::string body = s.substr(i + 1, e - i - 1);
        std::istringstream bs(body);
        std::string stmt;
        while (std::getline(bs, stmt, ';')) {
            std::istringstream ls(stmt);
            std::string key, val;
            ls >> key >> val;
            if (key == "type") pt.type = val;
            else if (key == "nFaces") pt.size = std::stoll(val);
            else if (key == "startFace") pt.start = std::stoll(val);
        }
        out.push_back(pt);
        i = e + 1;
    }
    return out;
}

}  // namespace

Mesh readPolyMesh(const std::string& path) {
    const std::string dir = resolveDir(path);
    Mesh m;
    {
        FoamFile f(dir + "/points");
        m.points = f.vectorList();
    }
    {
        FoamFile f(dir + "/faces");
        f.faces(m.faceOffsets, m.faceConn);
    }
    {
        FoamFile f(dir + "/owner");
        m.owner = f.labelList();
    }
    {
        FoamFile f(dir + "/neighbour");
        m.neighbour = f.labelList();
    }
    m.patches = readBoundary(dir + "/boundary");
    label mx = -1;
    for (label o : m.owner) mx = std::max(mx, o);
    for (label n : m.neighbour) mx = std::max(mx, n);
    m.nCells = mx + 1;
    // sıfır boyutlu yamalar kalır (adlarıyla sınır koşulu verilebilir)
    m.check();
    return m;
}

void writePolyMesh(const Mesh& m, const std::string& dir) {
    auto header = [](std::ofstream& o, const char* cls, const char* obj, const std::string& note = "") {
        o << "FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       " << cls
          << ";\n    location    \"constant/polyMesh\";\n    object      " << obj << ";\n";
        if (!note.empty()) o << "    note        \"" << note << "\";\n";
        o << "}\n\n";
    };
    // owner/neighbour başlığına sayım notu (OpenFOAM tarzı); okuyucu FoamFile içinde yalnız format/class/object/arch arar
    const std::string meta = "nPoints:" + std::to_string(m.points.size()) + " nCells:" + std::to_string(m.nCells) +
                             " nFaces:" + std::to_string(m.nFaces()) + " nInternalFaces:" + std::to_string(m.nInternalFaces());
    auto open = [&](const char* name) {
        std::ofstream o(dir + "/" + name);
        if (!o) throw Error("yazılamadı: " + dir + "/" + name + " (dizin var mı?)");
        o.precision(15);
        return o;
    };
    {
        auto o = open("points");
        header(o, "vectorField", "points");
        o << m.points.size() << "\n(\n";
        for (auto& p : m.points) o << "(" << p.x << " " << p.y << " " << p.z << ")\n";
        o << ")\n";
    }
    {
        auto o = open("faces");
        header(o, "faceList", "faces");
        o << m.nFaces() << "\n(\n";
        for (label f = 0; f < m.nFaces(); ++f) {
            o << m.faceSize(f) << "(";
            for (label k = 0; k < m.faceSize(f); ++k) o << (k ? " " : "") << m.facePoints(f)[k];
            o << ")\n";
        }
        o << ")\n";
    }
    auto lst = [&](const char* name, const std::vector<label>& v, const std::string& note = "") {
        auto o = open(name);
        header(o, "labelList", name, note);
        o << v.size() << "\n(\n";
        for (label x : v) o << x << "\n";
        o << ")\n";
    };
    lst("owner", m.owner, meta);
    lst("neighbour", m.neighbour, meta);
    {
        auto o = open("boundary");
        header(o, "polyBoundaryMesh", "boundary");
        o << m.patches.size() << "\n(\n";
        for (auto& p : m.patches)
            o << "    " << p.name << "\n    {\n        type            " << p.type << ";\n        nFaces          "
              << p.size << ";\n        startFace       " << p.start << ";\n    }\n";
        o << ")\n";
    }
}

}  // namespace oscar

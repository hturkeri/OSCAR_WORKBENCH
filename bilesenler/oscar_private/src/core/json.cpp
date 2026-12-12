#include "core/json.hpp"

#include <cstdio>
#include <cstdlib>
#include <fstream>
#include <sstream>

namespace oscar {

namespace {

const Json kNull;

struct Parser {
    const std::string& t;
    size_t i = 0;
    explicit Parser(const std::string& s) : t(s) {}

    [[noreturn]] void fail(const std::string& what) const {
        size_t line = 1;
        for (size_t k = 0; k < i && k < t.size(); ++k)
            if (t[k] == '\n') ++line;
        throw Error("JSON hatası (satır " + std::to_string(line) + "): " + what);
    }
    void ws() {
        while (i < t.size()) {
            char c = t[i];
            if (c == ' ' || c == '\t' || c == '\n' || c == '\r') { ++i; continue; }
            if (c == '/' && i + 1 < t.size() && t[i + 1] == '/') {  // // yorum (kolaylık)
                while (i < t.size() && t[i] != '\n') ++i;
                continue;
            }
            break;
        }
    }
    bool lit(const char* s) {
        size_t n = std::char_traits<char>::length(s);
        if (t.compare(i, n, s) == 0) { i += n; return true; }
        return false;
    }
    static void utf8(std::string& o, unsigned cp) {
        if (cp < 0x80) o += char(cp);
        else if (cp < 0x800) { o += char(0xC0 | (cp >> 6)); o += char(0x80 | (cp & 0x3F)); }
        else if (cp < 0x10000) {
            o += char(0xE0 | (cp >> 12)); o += char(0x80 | ((cp >> 6) & 0x3F)); o += char(0x80 | (cp & 0x3F));
        } else {
            o += char(0xF0 | (cp >> 18)); o += char(0x80 | ((cp >> 12) & 0x3F));
            o += char(0x80 | ((cp >> 6) & 0x3F)); o += char(0x80 | (cp & 0x3F));
        }
    }
    unsigned hex4() {
        if (i + 4 > t.size()) fail("eksik \\u kaçışı");
        unsigned v = 0;
        for (int k = 0; k < 4; ++k) {
            char c = t[i++];
            v <<= 4;
            if (c >= '0' && c <= '9') v |= unsigned(c - '0');
            else if (c >= 'a' && c <= 'f') v |= unsigned(c - 'a' + 10);
            else if (c >= 'A' && c <= 'F') v |= unsigned(c - 'A' + 10);
            else fail("geçersiz \\u kaçışı");
        }
        return v;
    }
    std::string string() {
        if (t[i] != '"') fail("'\"' bekleniyordu");
        ++i;
        std::string o;
        while (true) {
            if (i >= t.size()) fail("kapanmamış metin");
            char c = t[i++];
            if (c == '"') break;
            if (c != '\\') { o += c; continue; }
            if (i >= t.size()) fail("kapanmamış kaçış");
            char e = t[i++];
            switch (e) {
                case '"': o += '"'; break;
                case '\\': o += '\\'; break;
                case '/': o += '/'; break;
                case 'b': o += '\b'; break;
                case 'f': o += '\f'; break;
                case 'n': o += '\n'; break;
                case 'r': o += '\r'; break;
                case 't': o += '\t'; break;
                case 'u': {
                    unsigned cp = hex4();
                    if (cp >= 0xD800 && cp <= 0xDBFF && lit("\\u")) {
                        unsigned lo = hex4();
                        cp = 0x10000 + ((cp - 0xD800) << 10) + (lo - 0xDC00);
                    }
                    utf8(o, cp);
                    break;
                }
                default: fail("bilinmeyen kaçış");
            }
        }
        return o;
    }
    Json value() {
        ws();
        if (i >= t.size()) fail("beklenmeyen dosya sonu");
        char c = t[i];
        if (c == '{') {
            ++i;
            Json o = Json::object();
            ws();
            if (i < t.size() && t[i] == '}') { ++i; return o; }
            while (true) {
                ws();
                std::string k = string();
                ws();
                if (i >= t.size() || t[i] != ':') fail("':' bekleniyordu");
                ++i;
                o.set(k, value());
                ws();
                if (i < t.size() && t[i] == ',') { ++i; continue; }
                if (i < t.size() && t[i] == '}') { ++i; return o; }
                fail("',' ya da '}' bekleniyordu");
            }
        }
        if (c == '[') {
            ++i;
            Json a = Json::array();
            ws();
            if (i < t.size() && t[i] == ']') { ++i; return a; }
            while (true) {
                a.push(value());
                ws();
                if (i < t.size() && t[i] == ',') { ++i; continue; }
                if (i < t.size() && t[i] == ']') { ++i; return a; }
                fail("',' ya da ']' bekleniyordu");
            }
        }
        if (c == '"') return Json(string());
        if (lit("true")) return Json(true);
        if (lit("false")) return Json(false);
        if (lit("null")) return Json();
        // sayı
        const char* b = t.c_str() + i;
        char* e = nullptr;
        double v = std::strtod(b, &e);
        if (e == b) fail(std::string("beklenmeyen karakter '") + c + "'");
        i += size_t(e - b);
        return Json(v);
    }
};

void escape(std::string& out, const std::string& s) {
    out += '"';
    for (unsigned char c : s) {
        switch (c) {
            case '"': out += "\\\""; break;
            case '\\': out += "\\\\"; break;
            case '\n': out += "\\n"; break;
            case '\r': out += "\\r"; break;
            case '\t': out += "\\t"; break;
            default:
                if (c < 0x20) {
                    char buf[8];
                    std::snprintf(buf, sizeof buf, "\\u%04x", c);
                    out += buf;
                } else {
                    out += char(c);
                }
        }
    }
    out += '"';
}

}  // namespace

Json Json::parse(const std::string& text) {
    Parser p(text);
    // UTF-8 BOM
    if (text.size() >= 3 && (unsigned char)text[0] == 0xEF && (unsigned char)text[1] == 0xBB &&
        (unsigned char)text[2] == 0xBF)
        p.i = 3;
    Json v = p.value();
    p.ws();
    if (p.i != text.size()) p.fail("fazla içerik");
    return v;
}

Json Json::parseFile(const std::string& path) {
    std::ifstream f(path, std::ios::binary);
    if (!f) throw Error("dosya açılamadı: " + path);
    std::stringstream ss;
    ss << f.rdbuf();
    return parse(ss.str());
}

const Json& Json::operator[](const std::string& k) const {
    if (type_ != Type::Object) return kNull;
    auto it = o_.find(k);
    return it == o_.end() ? kNull : it->second;
}

double Json::num(double dflt) const {
    if (type_ == Type::Number) return n_;
    if (type_ == Type::Bool) return b_ ? 1.0 : 0.0;
    if (type_ == Type::String) {
        char* e = nullptr;
        double v = std::strtod(s_.c_str(), &e);
        if (e != s_.c_str()) return v;
    }
    return dflt;
}

bool Json::boolean(bool dflt) const {
    if (type_ == Type::Bool) return b_;
    if (type_ == Type::Number) return n_ != 0.0;
    if (type_ == Type::String) return s_ == "true" || s_ == "1" || s_ == "yes" || s_ == "on";
    return dflt;
}

std::string Json::str(const std::string& dflt) const {
    if (type_ == Type::String) return s_;
    if (type_ == Type::Number) {
        char buf[64];
        std::snprintf(buf, sizeof buf, "%.17g", n_);
        return buf;
    }
    if (type_ == Type::Bool) return b_ ? "true" : "false";
    return dflt;
}

Vec3 Json::vec(const Vec3& dflt) const {
    if (type_ == Type::Array && a_.size() == 3) return {a_[0].num(), a_[1].num(), a_[2].num()};
    return dflt;
}

void Json::dumpTo(std::string& out, int indent, int level) const {
    auto nl = [&](int lv) {
        if (indent <= 0) return;
        out += '\n';
        out.append(static_cast<size_t>(indent * lv), ' ');
    };
    switch (type_) {
        case Type::Null: out += "null"; break;
        case Type::Bool: out += b_ ? "true" : "false"; break;
        case Type::Number: {
            if (!std::isfinite(n_)) { out += "null"; break; }
            char buf[64];
            std::snprintf(buf, sizeof buf, "%.12g", n_);
            out += buf;
            break;
        }
        case Type::String: escape(out, s_); break;
        case Type::Array: {
            out += '[';
            bool simple = true;
            for (auto& e : a_) simple = simple && (e.isNumber() || e.isBool() || e.isNull());
            for (size_t k = 0; k < a_.size(); ++k) {
                if (k) out += simple ? ", " : ",";
                if (!simple) nl(level + 1);
                a_[k].dumpTo(out, indent, level + 1);
            }
            if (!simple && !a_.empty()) nl(level);
            out += ']';
            break;
        }
        case Type::Object: {
            out += '{';
            size_t k = 0;
            for (auto& kv : o_) {
                if (k++) out += ',';
                nl(level + 1);
                escape(out, kv.first);
                out += indent > 0 ? ": " : ":";
                kv.second.dumpTo(out, indent, level + 1);
            }
            if (!o_.empty()) nl(level);
            out += '}';
            break;
        }
    }
}

std::string Json::dump(int indent) const {
    std::string out;
    dumpTo(out, indent, 0);
    return out;
}

}  // namespace oscar

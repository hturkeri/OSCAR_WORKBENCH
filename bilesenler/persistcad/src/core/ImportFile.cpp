// PersistCAD core — ImportStep file references (pc/ImportFile.h).
#include "pc/ImportFile.h"

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <system_error>

namespace fs = std::filesystem;

namespace pc::importfile {

namespace {

fs::path u8(const std::string& s) { return fs::u8path(s); }
std::string str(const fs::path& p) { return p.u8string(); }

std::string trim(const std::string& s) {
  size_t a = s.find_first_not_of(" \t\r\n");
  if (a == std::string::npos) return {};
  size_t b = s.find_last_not_of(" \t\r\n");
  return s.substr(a, b - a + 1);
}

bool isFile(const fs::path& p) {
  std::error_code ec;
  return !p.empty() && fs::is_regular_file(p, ec);
}

bool readAll(const fs::path& p, std::string& out) {
  std::ifstream in(p, std::ios::binary);
  if (!in) return false;
  out.assign((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
  return !in.bad();
}

fs::path absNorm(const fs::path& p) {
  std::error_code ec;
  fs::path a = fs::absolute(p, ec);
  return (ec ? p : a).lexically_normal();
}

bool isImport(const Feature& f) { return f.type == FeatureType::ImportStep; }

} // namespace

std::string bytesHash(const std::string& bytes) {
  std::uint64_t h = 1469598103934665603ull;   // FNV-1a 64
  for (unsigned char ch : bytes) {
    h ^= ch;
    h *= 1099511628211ull;
  }
  char buf[17];
  std::snprintf(buf, sizeof(buf), "%016llx", (unsigned long long)h);
  return buf;
}

std::string fileHash(const std::string& path) {
  std::string b;
  if (!readAll(u8(path), b)) return {};
  return bytesHash(b);
}

std::string resolve(const Feature& f, const std::string& baseDir, std::vector<std::string>* tried) {
  auto tryP = [&](const fs::path& p) -> bool {
    if (p.empty()) return false;
    if (tried && std::find(tried->begin(), tried->end(), str(p)) == tried->end()) tried->push_back(str(p));
    return isFile(p);
  };
  if (!trim(f.prop("embedded")).empty()) {
    std::string err;
    const std::string m = materialize(f, &err);
    if (!m.empty()) return m;
  }
  const fs::path p = u8(trim(f.prop("path")));
  if (!p.empty() && p.is_absolute()) {
    if (tryP(p)) return str(p.lexically_normal());
  } else if (!p.empty() && !baseDir.empty()) {
    const fs::path c = (u8(baseDir) / p).lexically_normal();
    if (tryP(c)) return str(c);
  }
  const fs::path a = u8(trim(f.prop("absPath")));
  if (!a.empty() && a != p && tryP(a)) return str(a.lexically_normal());
  if (!p.empty() && p.is_relative()) {
    const fs::path c = absNorm(p);
    if (tryP(c)) return str(c);
  }
  return {};
}

std::string absoluteOf(const Feature& f, const std::string& baseDir) {
  const std::string r = resolve(f, baseDir);
  if (!r.empty() && trim(f.prop("embedded")).empty()) return r;
  const fs::path p = u8(trim(f.prop("path")));
  if (!p.empty() && p.is_absolute()) return str(p.lexically_normal());
  if (!p.empty() && !baseDir.empty()) return str((u8(baseDir) / p).lexically_normal());
  const std::string a = trim(f.prop("absPath"));
  if (!a.empty()) return a;
  return str(p);
}

std::string storedPath(const std::string& absPath, const std::string& docDir, bool relative) {
  const fs::path a = u8(absPath);
  if (!relative || docDir.empty() || !a.is_absolute()) return absPath;
  std::error_code ec;
  const fs::path base = absNorm(u8(docDir));
  if (a.root_name() != base.root_name()) return absPath;   // other drive (Windows): stays absolute
  fs::path rel = a.lexically_normal().lexically_relative(base);
  if (rel.empty()) return absPath;
  return rel.generic_u8string();
}

bool rebase(Document& d, const std::string& newDir) {
  bool changed = false;
  for (auto& f : d.features) {
    if (!isImport(f) || trim(f.prop("path")).empty()) continue;
    const std::string abs = absoluteOf(f, d.baseDir);
    const bool rel = f.prop("relative", "1") != "0";
    const std::string np = storedPath(abs, newDir, rel);
    if (np != f.prop("path")) {
      f.props["path"] = np;
      changed = true;
    }
    if (u8(abs).is_absolute() && abs != f.prop("absPath")) {
      f.props["absPath"] = abs;
      changed = true;
    }
  }
  return changed;
}

int embed(Document& d, std::vector<std::string>* missing) {
  int n = 0;
  for (auto& f : d.features) {
    if (!isImport(f) || f.suppressed) continue;
    if (!trim(f.prop("embedded")).empty()) {
      ++n;
      continue;
    }
    const std::string p = resolve(f, d.baseDir);
    std::string bytes;
    if (p.empty() || !readAll(u8(p), bytes)) {
      if (missing) missing->push_back(f.id + ": " + (f.prop("path").empty() ? std::string("(yol yok)") : f.prop("path")));
      continue;
    }
    f.props["embedded"] = base64Encode(bytes);
    f.props["embeddedName"] = u8(p).filename().u8string();
    ++n;
  }
  return n;
}

bool unembed(Document& d) {
  bool changed = false;
  for (auto& f : d.features) {
    if (!isImport(f)) continue;
    changed |= f.props.erase("embedded") > 0;
    changed |= f.props.erase("embeddedName") > 0;
  }
  return changed;
}

std::string materialize(const Feature& f, std::string* err) {
  const std::string text = f.prop("embedded");
  if (trim(text).empty()) {
    if (err) *err = "gömülü dosya yok";
    return {};
  }
  std::string bytes;
  if (!base64Decode(text, bytes)) {
    if (err) *err = "gömülü STEP verisi bozuk (base64)";
    return {};
  }
  std::string name = u8(f.prop("embeddedName")).filename().u8string();
  if (name.empty() || name == "." || name == "..") name = f.id + ".step";
  std::error_code ec;
  fs::path dir = fs::temp_directory_path(ec);
  if (ec) dir = fs::current_path(ec);
  dir = dir / "persistcad_import" / bytesHash(bytes);
  const fs::path out = dir / u8(name);
  if (isFile(out) && fs::file_size(out, ec) == bytes.size()) return str(out);
  fs::create_directories(dir, ec);
  const fs::path tmp = dir / u8(name + ".tmp");
  {
    std::ofstream o(tmp, std::ios::binary | std::ios::trunc);
    if (!o) {
      if (err) *err = "geçici dosya yazılamadı: " + str(tmp);
      return {};
    }
    o.write(bytes.data(), (std::streamsize)bytes.size());
    if (!o) {
      if (err) *err = "geçici dosya yazılamadı: " + str(tmp);
      return {};
    }
  }
  fs::rename(tmp, out, ec);
  if (ec && !isFile(out)) {
    if (err) *err = "geçici dosya yazılamadı: " + str(out) + " (" + ec.message() + ")";
    return {};
  }
  return str(out);
}

// ------------------------------------------------------------------------------------------------ base64
std::string base64Encode(const std::string& in) {
  static const char* T = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
  std::string out;
  out.reserve((in.size() + 2) / 3 * 4);
  size_t i = 0;
  for (; i + 2 < in.size(); i += 3) {
    const unsigned v = ((unsigned char)in[i] << 16) | ((unsigned char)in[i + 1] << 8) | (unsigned char)in[i + 2];
    out += T[(v >> 18) & 63];
    out += T[(v >> 12) & 63];
    out += T[(v >> 6) & 63];
    out += T[v & 63];
  }
  if (i < in.size()) {
    unsigned v = (unsigned char)in[i] << 16;
    if (i + 1 < in.size()) v |= (unsigned char)in[i + 1] << 8;
    out += T[(v >> 18) & 63];
    out += T[(v >> 12) & 63];
    out += i + 1 < in.size() ? T[(v >> 6) & 63] : '=';
    out += '=';
  }
  return out;
}

bool base64Decode(const std::string& text, std::string& out) {
  out.clear();
  out.reserve(text.size() / 4 * 3);
  unsigned v = 0;
  int bits = 0, pad = 0;
  for (char ch : text) {
    int d;
    if (ch >= 'A' && ch <= 'Z') d = ch - 'A';
    else if (ch >= 'a' && ch <= 'z') d = ch - 'a' + 26;
    else if (ch >= '0' && ch <= '9') d = ch - '0' + 52;
    else if (ch == '+') d = 62;
    else if (ch == '/') d = 63;
    else if (ch == '=') { ++pad; continue; }
    else if (ch == ' ' || ch == '\n' || ch == '\r' || ch == '\t') continue;
    else return false;
    if (pad) return false;   // data after padding
    v = (v << 6) | unsigned(d);
    bits += 6;
    if (bits >= 8) {
      bits -= 8;
      out += char((v >> bits) & 0xFF);
    }
  }
  return pad <= 2;
}

} // namespace pc::importfile

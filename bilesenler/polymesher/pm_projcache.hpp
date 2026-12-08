// pm_projcache.hpp - (v33.5) cache of the CAD closest-point projections (gmsh::model::getClosestPoint)
//
// Why: on large B-spline CAD (NASA CRM, 71 MB STEP, 153 faces) one getClosestPoint call costs ~3.8 ms; the BL / core
// join (blPrepareJoin) projects every raised wall triangle centre, feature-edge midpoint and side point onto the CAD,
// serially (Gmsh is not thread-safe): 296 k calls = ~1140 s per pass, 73 % of a 3142 s run (2 passes).  The inputs of
// these calls are positions of the (unchanged) surface mesh, so the same queries come back
//   - in the second pass of layerJunctionThinning (same process, same STEP, same surface mesh), and
//   - in every later run on the same surface mesh (auto-tune rounds, experiments that keep the surface: surfaceLoad).
//
// What: an exact memo.  Key = (dim, tag, the three input coordinates bit for bit); value = the result Gmsh returned
// (success flag and point).  A hit returns exactly what the call returned before for the same model, so the mesh is
// byte-identical with and without the cache (SINIF A), provided the model is the same:
//   - in memory: valid for the whole process; cleared when the model fingerprint changes (projCacheBegin);
//   - on disk: only with surfaceSave / surfaceLoad (or an explicit 'cadProjectionCache <file>'); the file carries the
//     SHA-256 of the same fingerprint the surface reuse uses (program SHA-256, Gmsh version, geometry SHA-256, every
//     setting of the surface stage).  Different key, truncated or corrupt file: ignored (and overwritten at the end).
// 'cadProjectionCache off' disables both (A/B check).  Output: one line per pass, [CADPROJ] ...
#pragma once
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <unordered_map>
#include <vector>

namespace pmpc
{
struct Key
{
    int32_t dim, tag;
    uint64_t x, y, z;
    bool operator==(const Key& o) const { return dim == o.dim && tag == o.tag && x == o.x && y == o.y && z == o.z; }
};
struct KeyHash
{
    size_t operator()(const Key& k) const
    {
        uint64_t h = 1469598103934665603ull;
        auto mix = [&](uint64_t v) {
            v ^= v >> 33, v *= 0xff51afd7ed558ccdull, v ^= v >> 33;
            h = (h ^ v) * 1099511628211ull;
        };
        mix(uint64_t(uint32_t(k.dim)) << 32 | uint32_t(k.tag)), mix(k.x), mix(k.y), mix(k.z);
        return size_t(h);
    }
};
struct Val
{
    uint8_t ok;
    double x, y, z;
};
struct State
{
    bool on = true;
    std::string keySha;   // fingerprint of the model (SHA-256 hex); empty: not begun
    std::string file;     // persistent file ("" = memory only)
    std::unordered_map<Key, Val, KeyHash> map;
    long loaded = 0, calls = 0, hits = 0, added = 0, passCalls = 0, passHits = 0;
    bool dirty = false;
    std::string loadNote;
};
inline State& st()
{
    static State s;
    return s;
}
inline uint64_t bits(double v)
{
    uint64_t u;
    std::memcpy(&u, &v, 8);
    return u;
}
static const char kMagic[8] = {'P', 'M', 'P', 'R', 'O', 'J', '1', '\n'};

inline void load()
{
    State& S = st();
    S.loadNote = "dosya_yok";
    if (S.file.empty()) { S.loadNote = "yalniz_bellek"; return; }
    std::ifstream in(std::filesystem::u8path(S.file), std::ios::binary);
    if (!in) return;
    char mg[8];
    char sha[64];
    uint64_t n = 0;
    if (!in.read(mg, 8) || std::memcmp(mg, kMagic, 8) != 0) { S.loadNote = "bicim_farkli"; return; }
    if (!in.read(sha, 64) || std::string(sha, 64) != S.keySha) { S.loadNote = "anahtar_farkli(program/geometri/yuzey_ayari)"; return; }
    if (!in.read(reinterpret_cast<char*>(&n), 8) || n > (uint64_t(1) << 31)) { S.loadNote = "bozuk"; return; }
    const size_t rec = 4 + 4 + 24 + 1 + 24;
    std::vector<char> buf(size_t(n) * rec);
    if (n && !in.read(buf.data(), std::streamsize(buf.size()))) { S.loadNote = "kesik"; return; }
    S.map.reserve(S.map.size() + size_t(n));
    for (uint64_t i = 0; i < n; ++i)
    {
        const char* p = buf.data() + i * rec;
        Key k;
        Val v;
        double xyz[3];
        std::memcpy(&k.dim, p, 4), std::memcpy(&k.tag, p + 4, 4), std::memcpy(xyz, p + 8, 24);
        k.x = bits(xyz[0]), k.y = bits(xyz[1]), k.z = bits(xyz[2]);
        v.ok = uint8_t(p[32]);
        std::memcpy(&v.x, p + 33, 8), std::memcpy(&v.y, p + 41, 8), std::memcpy(&v.z, p + 49, 8);
        S.map.emplace(k, v);
    }
    S.loaded = long(n);
    S.loadNote = "yuklendi";
}

// at the start of every pass, after the STEP import: keySha = SHA-256 of the model fingerprint; file = persistent
// cache ("" = memory only).  A new fingerprint drops the memory map (another model).
inline void begin(bool on, const std::string& keySha, const std::string& file)
{
    State& S = st();
    S.passCalls = S.passHits = 0;
    if (!on) { S.on = false, S.map.clear(); return; }
    S.on = true;
    if (S.keySha == keySha && S.file == file) { S.loadNote = "bellekte(onceki_gecis)"; return; }
    S.map.clear(), S.loaded = 0, S.dirty = false;
    S.keySha = keySha, S.file = file;
    load();
}

inline bool find(int dim, int tag, double& x, double& y, double& z, bool& ok)
{
    State& S = st();
    ++S.calls, ++S.passCalls;
    if (!S.on || S.keySha.empty()) return false;
    const auto it = S.map.find(Key{dim, tag, bits(x), bits(y), bits(z)});
    if (it == S.map.end()) return false;
    ++S.hits, ++S.passHits;
    ok = it->second.ok != 0;
    if (ok) x = it->second.x, y = it->second.y, z = it->second.z;
    return true;
}
inline void put(int dim, int tag, double x0, double y0, double z0, bool ok, double x, double y, double z)
{
    State& S = st();
    if (!S.on || S.keySha.empty()) return;
    S.map.emplace(Key{dim, tag, bits(x0), bits(y0), bits(z0)}, Val{uint8_t(ok ? 1 : 0), x, y, z});
    ++S.added, S.dirty = true;
}

// end of the run: write the map (atomic: temp file + rename) when it grew
inline void save()
{
    State& S = st();
    std::string note = "kaydedilmedi(dosya_yok)";
    if (S.on && !S.file.empty() && S.dirty && S.keySha.size() == 64)
    {
        const size_t rec = 4 + 4 + 24 + 1 + 24;
        std::string body;
        body.reserve(8 + 64 + 8 + S.map.size() * rec);
        body.append(kMagic, 8), body.append(S.keySha);
        const uint64_t n = S.map.size();
        body.append(reinterpret_cast<const char*>(&n), 8);
        for (const auto& [k, v] : S.map)
        {
            double xyz[3];
            std::memcpy(&xyz[0], &k.x, 8), std::memcpy(&xyz[1], &k.y, 8), std::memcpy(&xyz[2], &k.z, 8);
            body.append(reinterpret_cast<const char*>(&k.dim), 4), body.append(reinterpret_cast<const char*>(&k.tag), 4);
            body.append(reinterpret_cast<const char*>(xyz), 24);
            body.push_back(char(v.ok));
            body.append(reinterpret_cast<const char*>(&v.x), 8), body.append(reinterpret_cast<const char*>(&v.y), 8),
                body.append(reinterpret_cast<const char*>(&v.z), 8);
        }
        const std::filesystem::path p = std::filesystem::u8path(S.file);
        std::filesystem::path tmp = p;
        tmp += ".~yaziliyor";
        std::error_code ec;
        bool good = false;
        {
            std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
            if (out)
            {
                out.write(body.data(), std::streamsize(body.size()));
                out.flush();
                good = bool(out);
            }
        }
        if (good)
        {
            std::filesystem::remove(p, ec); // Windows: rename does not replace
            std::filesystem::rename(tmp, p, ec);
            good = !ec;
        }
        if (!good) std::filesystem::remove(tmp, ec);
        note = good ? "kaydedildi kayit=" + std::to_string(S.map.size()) + " bayt=" + std::to_string(body.size()) : "kaydedilemedi";
        S.dirty = !good;
    }
    else if (S.on && !S.file.empty()) note = "degismedi";
    std::printf("[CADPROJ] dosya=\"%s\" %s | toplam cagri=%ld onbellek_isabeti=%ld yeni=%ld\n", S.file.empty() ? "-" : S.file.c_str(), note.c_str(),
                S.calls, S.hits, S.added);
}
inline void passReport()
{
    State& S = st();
    if (!S.on) { std::printf("[CADPROJ] onbellek=kapali (cadProjectionCache off)\n"); return; }
    std::printf("[CADPROJ] gecis cagri=%ld isabet=%ld (%.1f %%) yuklenen=%ld durum=%s\n", S.passCalls, S.passHits,
                S.passCalls ? 100.0 * double(S.passHits) / double(S.passCalls) : 0.0, S.loaded, S.loadNote.c_str());
}
} // namespace pmpc

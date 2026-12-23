// pm_tani.hpp - diagnosis output written next to the mesh (v33.6+, report only: the mesh files are never touched)
//
// What it writes (all ASCII, deterministic: serial loops, ids ascending, fixed number formats):
//   <case>/constant/polyMesh/sets/<name>   OpenFOAM cellSet / faceSet files (topoSet, foamToVTK -cellSet, paraFoam
//                                          "Include Sets"); an empty set is not written
//       kotuHucreler      cellSet  the cells counted as "cells below the limits" (Quality::bad)
//       nonOrthoHucreler  cellSet  cells with an internal face above maxNonOrtho
//       carpikHucreler    cellSet  cells with a face above maxSkewness
//       gecersizHucreler  cellSet  cells below the limits for another reason (wrong pyramid, V <= 0, < 4 faces)
//       dusukOQHucreler   cellSet  cells with orthogonal quality below 0.1 (the [POLYQ] threshold)
//       nonOrthoYuzler    faceSet  internal faces above maxNonOrtho ("faces above 70 deg")
//       carpikYuzler      faceSet  faces above maxSkewness
//       gecersizYuzler    faceSet  faces with a wrongly oriented pyramid
//   <case>/polymesher_tani.json            names, counts, bounding box and the 10 worst entries of every set
//   <case>/0/katmanNo, sutunNo, taniKodu   volScalarField (cfg diagFields on): the one form the VTK / ParaView
//                                          OpenFOAM reader and FoamStudio (pyvista OpenFOAMReader) show as cell arrays
//
// This header has no dependency on polyMesher.cpp (unit test: tests/cpp/tani_tests.cpp); the glue that fills Input
// from the final PolyMesh is pm_tanihost.hpp.  Notes: docs/tani_ciktilari.md.
#pragma once
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <functional>
#include <stdexcept>
#include <string>
#include <vector>

namespace pmtani
{
enum Mode { Off = 0, Auto = 1, On = 2 };
inline int parseMode(const std::string& v) { return v == "off" ? Off : v == "auto" ? Auto : v == "on" ? On : -1; }
inline const char* modeName(int m) { return m == Off ? "off" : m == On ? "on" : "auto"; }

// cfg value + environment PM_TANI (off|0: nothing, the off switch; auto; on|1: sets + JSON always; alan|full: on + fields)
struct Switch
{
    int mode = Auto;
    bool fields = false;
};
inline Switch resolve(int cfgMode, bool cfgFields, const char* env)
{
    Switch s;
    s.mode = cfgMode, s.fields = cfgFields;
    if (!env || !*env) return s;
    const std::string e(env);
    if (e == "off" || e == "0") s.mode = Off, s.fields = false;
    else if (e == "auto") s.mode = Auto;
    else if (e == "on" || e == "1") s.mode = On;
    else if (e == "alan" || e == "full") s.mode = On, s.fields = true;
    return s;
}
// are the sets / the JSON written?  auto: only when something is beyond a limit
inline bool wanted(const Switch& s, long nBadCells, long nNonOrthoFaces, long nSkewFaces, long nOqBelow)
{
    return s.mode == On || (s.mode == Auto && (nBadCells > 0 || nNonOrthoFaces > 0 || nSkewFaces > 0 || nOqBelow > 0));
}

const char* const kMarker = "polyMesher tani"; // 'note' of every file written here; only files with it are ever removed

enum CellSet { KotuHucreler = 0, NonOrthoHucreler, CarpikHucreler, GecersizHucreler, DusukOQHucreler, nCellSets };
enum FaceSet { NonOrthoYuzler = 0, CarpikYuzler, GecersizYuzler, nFaceSets };
inline const char* cellSetName(int k)
{
    static const char* const n[nCellSets] = {"kotuHucreler", "nonOrthoHucreler", "carpikHucreler", "gecersizHucreler", "dusukOQHucreler"};
    return n[k];
}
inline const char* faceSetName(int k)
{
    static const char* const n[nFaceSets] = {"nonOrthoYuzler", "carpikYuzler", "gecersizYuzler"};
    return n[k];
}
inline const char* cellSetMeasure(int k)
{
    static const char* const n[nCellSets] = {
        "asim = max(nonortho / maxNonOrtho, carpiklik / maxSkewness) (gecersiz hucre: en basta)",
        "hucrenin ic yuzlerindeki en buyuk non-ortogonallik [derece]", "hucrenin yuzlerindeki en buyuk carpiklik [-]",
        "asim (yukaridaki gibi); neden: ters piramit, V <= 0 ya da 4'ten az yuz", "ortogonal kalite [-] (kucuk = kotu)"};
    return n[k];
}
inline const char* faceSetMeasure(int k)
{
    static const char* const n[nFaceSets] = {"non-ortogonallik [derece]", "carpiklik [-]", "carpiklik [-] (yuz piramidi ters)"};
    return n[k];
}

// kind of a cell / of a face with respect to the boundary layer
enum Kind { Cekirdek = 0, Gecis = 1, Katman = 2, Sinir = 3 };
inline const char* kindName(int k)
{
    static const char* const n[4] = {"cekirdek", "gecis", "katman", "sinir"};
    return n[k];
}

struct Input
{
    int nCells = 0, nFaces = 0, nInternal = 0;
    const int* owner = nullptr;       // nFaces
    const int* neigh = nullptr;       // nInternal
    const double* faceAng = nullptr;  // nFaces; read for f < nInternal only [deg]
    const double* faceSkew = nullptr; // nFaces
    const char* badFace = nullptr;    // nFaces; 2 = wrongly oriented pyramid (Quality::badFace)
    const char* cellBad = nullptr;    // nCells (Quality::bad)
    const double* cellOq = nullptr;   // nCells or null (no OQ set then)
    const int* cellLayer = nullptr;   // nCells or null: 0 core, k = layer k from the wall
    const int* cellColumn = nullptr;  // nCells or null: column (stack) id, -1 core
    const char* cellIsBl = nullptr;   // nCells or null (all core)
    double maxNonOrtho = 70, maxSkew = 4, oqLimit = 0.1;
};

struct Result
{
    std::vector<int> cells[nCellSets], faces[nFaceSets]; // ascending ids
    std::vector<double> cellAng, cellSkew;                // per cell: largest value over its faces (ang: internal faces)
    std::vector<unsigned char> code;                      // per cell: 1 non-ortho, 2 skew, 4 invalid / other, 8 OQ below the limit
    std::vector<unsigned char> kind;                      // per cell: Kind (Cekirdek / Gecis / Katman)
    long kindCount[nCellSets][3] = {};
};

// The sets of the final mesh.  A cell is in nonOrthoHucreler / carpikHucreler when one of its faces is beyond the
// limit (the rule of checkQuality: both cells of such a face are "below the limits"); gecersizHucreler = bad cells
// that are in neither.  Kind: Katman = layer cell, Gecis = core cell sharing a face with a layer cell, else Cekirdek.
inline Result classify(const Input& in)
{
    Result r;
    const int nC = in.nCells, nF = in.nFaces, nI = in.nInternal;
    r.cellAng.assign(size_t(nC), 0.0), r.cellSkew.assign(size_t(nC), 0.0), r.code.assign(size_t(nC), 0), r.kind.assign(size_t(nC), Cekirdek);
    for (int f = 0; f < nF; ++f)
    {
        const int o = in.owner[f], n = f < nI ? in.neigh[f] : -1;
        if (f < nI)
        {
            const double a = in.faceAng[f];
            if (a > r.cellAng[size_t(o)]) r.cellAng[size_t(o)] = a;
            if (a > r.cellAng[size_t(n)]) r.cellAng[size_t(n)] = a;
            if (a > in.maxNonOrtho) r.faces[NonOrthoYuzler].push_back(f), r.code[size_t(o)] |= 1, r.code[size_t(n)] |= 1;
            if (in.cellIsBl && in.cellIsBl[o] != in.cellIsBl[n]) r.kind[size_t(in.cellIsBl[o] ? n : o)] = Gecis;
        }
        const double s = in.faceSkew[f];
        if (s > r.cellSkew[size_t(o)]) r.cellSkew[size_t(o)] = s;
        if (n >= 0 && s > r.cellSkew[size_t(n)]) r.cellSkew[size_t(n)] = s;
        if (s > in.maxSkew)
        {
            r.faces[CarpikYuzler].push_back(f), r.code[size_t(o)] |= 2;
            if (n >= 0) r.code[size_t(n)] |= 2;
        }
        if (in.badFace && in.badFace[f] == 2) r.faces[GecersizYuzler].push_back(f);
    }
    for (int c = 0; c < nC; ++c)
    {
        if (in.cellIsBl && in.cellIsBl[c]) r.kind[size_t(c)] = Katman;
        unsigned char& k = r.code[size_t(c)];
        if (in.cellBad && in.cellBad[c] && !(k & 3)) k |= 4;
        if (in.cellOq && in.cellOq[c] < in.oqLimit) k |= 8;
        if (in.cellBad && in.cellBad[c]) r.cells[KotuHucreler].push_back(c);
        if (k & 1) r.cells[NonOrthoHucreler].push_back(c);
        if (k & 2) r.cells[CarpikHucreler].push_back(c);
        if (k & 4) r.cells[GecersizHucreler].push_back(c);
        if (k & 8) r.cells[DusukOQHucreler].push_back(c);
    }
    for (int s = 0; s < nCellSets; ++s)
        for (int c : r.cells[s]) r.kindCount[s][r.kind[size_t(c)]]++;
    return r;
}

// severity used to rank kotuHucreler / gecersizHucreler: how far beyond the limits (1 = on the limit)
inline double excess(const Input& in, const Result& r, int c)
{
    return std::max(r.cellAng[size_t(c)] / in.maxNonOrtho, r.cellSkew[size_t(c)] / in.maxSkew);
}
// ranking value of cell c in set s; 'worse' = larger, except DusukOQHucreler (smaller)
inline double cellValue(const Input& in, const Result& r, int s, int c)
{
    switch (s)
    {
    case NonOrthoHucreler: return r.cellAng[size_t(c)];
    case CarpikHucreler: return r.cellSkew[size_t(c)];
    case DusukOQHucreler: return in.cellOq[c];
    default: return excess(in, r, c);
    }
}
// the n worst cells of set s: worst first, ties by ascending id (deterministic); in kotuHucreler the cells that are
// bad for another reason than the two limits (code 4) come first
inline std::vector<int> worstCells(const Input& in, const Result& r, int s, int n)
{
    std::vector<int> v = r.cells[s];
    const bool low = s == DusukOQHucreler;
    auto key = [&](int c) {
        const double x = cellValue(in, r, s, c);
        return std::isnan(x) ? 1e300 : (low ? -x : x);
    };
    auto cmp = [&](int a, int b) {
        if (s == KotuHucreler && ((r.code[size_t(a)] & 4) != (r.code[size_t(b)] & 4))) return (r.code[size_t(a)] & 4) != 0;
        const double ka = key(a), kb = key(b);
        return ka != kb ? ka > kb : a < b;
    };
    const size_t k = std::min(v.size(), size_t(std::max(0, n)));
    std::partial_sort(v.begin(), v.begin() + long(k), v.end(), cmp);
    v.resize(k);
    return v;
}
inline double faceValue(const Input& in, int s, int f) { return s == NonOrthoYuzler ? in.faceAng[f] : in.faceSkew[f]; }
inline std::vector<int> worstFaces(const Input& in, const Result& r, int s, int n)
{
    std::vector<int> v = r.faces[s];
    auto cmp = [&](int a, int b) {
        const double ka = faceValue(in, s, a), kb = faceValue(in, s, b);
        return ka != kb ? ka > kb : a < b;
    };
    const size_t k = std::min(v.size(), size_t(std::max(0, n)));
    std::partial_sort(v.begin(), v.begin() + long(k), v.end(), cmp);
    v.resize(k);
    return v;
}
// kind of a face: Sinir (boundary), Katman (both cells layer cells), Gecis (one), Cekirdek (none)
inline int faceKind(const Input& in, int f)
{
    if (f >= in.nInternal) return Sinir;
    if (!in.cellIsBl) return Cekirdek;
    const int a = in.cellIsBl[in.owner[f]] != 0, b = in.cellIsBl[in.neigh[f]] != 0;
    return a && b ? Katman : (a || b) ? Gecis : Cekirdek;
}

// ------------------------------------------------------------------------------------------------ layer statistics
struct LayerStats
{
    bool have = false;
    long layerCells = 0, columns = 0; // cells with layer > 0; distinct column ids among them
    int maxLayer = 0;
    std::vector<long> perLayer;       // [k] = cells of layer k (k = 0: core)
    long sumColumnHeights = 0;        // sum over the columns of the largest layer number in the column
    bool consistent = true;           // every column has its layers 1..n exactly once
};
inline LayerStats layerStats(const int* layer, const int* column, int nCells)
{
    LayerStats s;
    if (!layer || !column) return s;
    s.have = true;
    int maxCol = -1;
    for (int c = 0; c < nCells; ++c)
    {
        s.maxLayer = std::max(s.maxLayer, layer[c]);
        if (layer[c] > 0) maxCol = std::max(maxCol, column[c]);
    }
    s.perLayer.assign(size_t(s.maxLayer) + 1, 0);
    std::vector<int> top(size_t(maxCol + 1), 0), cnt(size_t(maxCol + 1), 0);
    for (int c = 0; c < nCells; ++c)
    {
        const int l = layer[c];
        if (l < 0) { s.consistent = false; continue; }
        s.perLayer[size_t(l)]++;
        if (l == 0)
        {
            if (column[c] >= 0) s.consistent = false;
            continue;
        }
        s.layerCells++;
        if (column[c] < 0) { s.consistent = false; continue; }
        top[size_t(column[c])] = std::max(top[size_t(column[c])], l), cnt[size_t(column[c])]++;
    }
    for (size_t k = 0; k < top.size(); ++k)
    {
        if (!cnt[k]) continue;
        s.columns++, s.sumColumnHeights += top[k];
        if (cnt[k] != top[k]) s.consistent = false;
    }
    return s;
}

// ------------------------------------------------------------------------------------------------------- writers
inline std::string num(double v)
{
    if (!std::isfinite(v)) return "null";
    char b[40];
    std::snprintf(b, sizeof b, "%.9g", v);
    return b;
}
inline void writeFile(const std::filesystem::path& p, const std::string& text)
{
    std::ofstream os(p, std::ios::binary | std::ios::trunc);
    os.write(text.data(), std::streamsize(text.size()));
    os.close();
    if (!os) throw std::runtime_error("write error: cannot write " + p.string());
}
// does the file carry the marker of this writer in its header (first 400 bytes)?
inline bool isOurs(const std::filesystem::path& p)
{
    std::ifstream is(p, std::ios::binary);
    if (!is) return false;
    char b[401] = {};
    is.read(b, 400);
    return std::strstr(b, kMarker) != nullptr;
}
// removes a file written here by an earlier run (never anything else); true when one was removed
inline bool removeStale(const std::filesystem::path& p)
{
    std::error_code ec;
    if (!std::filesystem::is_regular_file(p, ec) || !isOurs(p)) return false;
    return std::filesystem::remove(p, ec) && !ec;
}
inline std::string setText(const char* cls, const std::string& name, const std::vector<int>& ids)
{
    std::string t = std::string("FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       ") + cls +
                    ";\n    note        \"" + kMarker + "\";\n    location    \"constant/polyMesh/sets\";\n    object      " + name +
                    ";\n}\n\n" + std::to_string(ids.size()) + "\n(\n";
    t.reserve(t.size() + ids.size() * 8 + 8);
    for (int i : ids) t += std::to_string(i), t += '\n';
    t += ")\n";
    return t;
}

struct PatchInfo
{
    std::string name, type; // type as in the boundary file (wall | patch | symmetry | cyclic ...)
    int start = 0, size = 0;
};
// volScalarField of one integer per cell; boundary faces carry the value of their cell (calculated), constraint
// patches (cyclic, symmetry, ...) only their type.  value(c) is called for c = 0 .. nCells-1 in order.
inline std::string fieldText(const std::string& name, int nCells, const int* owner, const std::vector<PatchInfo>& patches,
                             const std::function<long(int)>& value)
{
    std::string t = std::string("FoamFile\n{\n    version     2.0;\n    format      ascii;\n    class       volScalarField;\n    note        \"") +
                    kMarker + "\";\n    location    \"0\";\n    object      " + name +
                    ";\n}\n\ndimensions      [0 0 0 0 0 0 0];\n\ninternalField   nonuniform List<scalar> \n" + std::to_string(nCells) + "\n(\n";
    t.reserve(t.size() + size_t(nCells) * 4 + 4096);
    for (int c = 0; c < nCells; ++c) t += std::to_string(value(c)), t += '\n';
    t += ")\n;\n\nboundaryField\n{\n";
    for (const PatchInfo& p : patches)
    {
        if (p.size <= 0) continue;
        t += "    " + p.name + "\n    {\n";
        const bool constraint = p.type == "cyclic" || p.type == "symmetry" || p.type == "symmetryPlane" || p.type == "empty" ||
                                p.type == "wedge" || p.type == "cyclicAMI" || p.type == "processor";
        if (constraint) t += "        type            " + p.type + ";\n";
        else
        {
            t += "        type            calculated;\n        value           nonuniform List<scalar> \n" + std::to_string(p.size) + "\n(\n";
            for (int f = p.start; f < p.start + p.size; ++f) t += std::to_string(value(owner[f])), t += '\n';
            t += ")\n;\n";
        }
        t += "    }\n";
    }
    t += "}\n";
    return t;
}

// centre and bounding box of a cell / a face, in the units of the written points file
struct Box
{
    double c[3] = {0, 0, 0}, lo[3] = {0, 0, 0}, hi[3] = {0, 0, 0};
};
using GeomFn = std::function<Box(int)>;

struct JsonInfo
{
    std::string program, mode;
    double scale = 1;
    std::vector<std::string> fields;        // relative paths of the field files written
    std::vector<std::string> notes;
    long logBadCells = -1, logNonOrtho = -1, logSkew = -1, logOqBelow = -1; // the counts of the CHECK lines of the log
    int nWorst = 10;
};
inline std::string vec3(const double* v) { return "[" + num(v[0]) + ", " + num(v[1]) + ", " + num(v[2]) + "]"; }
inline std::string jstr(const std::string& s)
{
    std::string o = "\"";
    for (unsigned char ch : s)
    {
        if (ch == '"' || ch == '\\') o += '\\', o += char(ch);
        else if (ch < 0x20) { char b[8]; std::snprintf(b, sizeof b, "\\u%04x", ch); o += b; }
        else o += char(ch);
    }
    return o + "\"";
}
inline void growBox(bool& any, double* lo, double* hi, const Box& b)
{
    for (int k = 0; k < 3; ++k)
    {
        lo[k] = any ? std::min(lo[k], b.lo[k]) : b.lo[k];
        hi[k] = any ? std::max(hi[k], b.hi[k]) : b.hi[k];
    }
    any = true;
}

inline std::string jsonText(const Input& in, const Result& r, const LayerStats& ls, const JsonInfo& info, const GeomFn& cellGeom,
                            const GeomFn& faceGeom)
{
    std::string o = "{\n  \"schema\": \"polymesher-tani/1\",\n  \"yazan\": \"" + std::string(kMarker) + "\",\n  \"program\": " + jstr(info.program) + ",\n  \"kip\": " + jstr(info.mode) + ",\n";
    o += "  \"olcek\": " + num(info.scale) + ",\n  \"birim\": \"merkez ve kutu: yazilan points dosyasinin birimi (cfg scale uygulanmis)\",\n";
    o += "  \"sinirlar\": {\"maxNonOrtho\": " + num(in.maxNonOrtho) + ", \"maxSkewness\": " + num(in.maxSkew) + ", \"oq_esik\": " + num(in.oqLimit) + "},\n";
    o += "  \"sayilar\": {\"hucre\": " + std::to_string(in.nCells) + ", \"yuz\": " + std::to_string(in.nFaces) + ", \"ic_yuz\": " +
         std::to_string(in.nInternal);
    for (int s = 0; s < nCellSets; ++s) o += std::string(", \"") + cellSetName(s) + "\": " + std::to_string(r.cells[s].size());
    for (int s = 0; s < nFaceSets; ++s) o += std::string(", \"") + faceSetName(s) + "\": " + std::to_string(r.faces[s].size());
    o += "},\n  \"gunluk\": {\"sinir_disi_hucre\": " + std::to_string(info.logBadCells) + ", \"nonortho_yuz\": " + std::to_string(info.logNonOrtho) +
         ", \"carpik_yuz\": " + std::to_string(info.logSkew) + ", \"oq_esik_alti\": " + std::to_string(info.logOqBelow) + "},\n";
    o += "  \"katman\": {\"var\": " + std::string(ls.have ? "true" : "false");
    if (ls.have)
    {
        o += ", \"katman_hucre\": " + std::to_string(ls.layerCells) + ", \"sutun\": " + std::to_string(ls.columns) + ", \"en_buyuk_katman\": " +
             std::to_string(ls.maxLayer) + ", \"sutun_yukseklikleri_toplami\": " + std::to_string(ls.sumColumnHeights) + ", \"tutarli\": " +
             (ls.consistent ? "true" : "false") + ", \"katman_basina_hucre\": [";
        for (size_t k = 0; k < ls.perLayer.size(); ++k) o += (k ? ", " : "") + std::to_string(ls.perLayer[k]);
        o += "]";
    }
    o += "},\n  \"alanlar\": [";
    for (size_t k = 0; k < info.fields.size(); ++k) o += (k ? ", " : "") + jstr(info.fields[k]);
    o += "],\n  \"notlar\": [";
    for (size_t k = 0; k < info.notes.size(); ++k) o += (k ? ", " : "") + jstr(info.notes[k]);
    o += "],\n  \"kumeler\": [";
    bool first = true;
    for (int s = 0; s < nCellSets; ++s)
    {
        const std::vector<int>& ids = r.cells[s];
        if (ids.empty()) continue;
        bool any = false;
        double lo[3] = {0, 0, 0}, hi[3] = {0, 0, 0};
        for (int c : ids) growBox(any, lo, hi, cellGeom(c));
        o += std::string(first ? "\n" : ",\n") + "    {\"ad\": \"" + cellSetName(s) + "\", \"tur\": \"cellSet\", \"dosya\": \"constant/polyMesh/sets/" +
             cellSetName(s) + "\", \"olcut\": " + jstr(cellSetMeasure(s)) + ", \"sayi\": " + std::to_string(ids.size()) +
             ",\n     \"tur_sayilari\": {\"katman\": " + std::to_string(r.kindCount[s][Katman]) + ", \"gecis\": " + std::to_string(r.kindCount[s][Gecis]) +
             ", \"cekirdek\": " + std::to_string(r.kindCount[s][Cekirdek]) + "},\n     \"kutu\": {\"min\": " + vec3(lo) + ", \"max\": " + vec3(hi) +
             "},\n     \"en_kotu\": [";
        const std::vector<int> w = worstCells(in, r, s, info.nWorst);
        for (size_t k = 0; k < w.size(); ++k)
        {
            const int c = w[k];
            const Box b = cellGeom(c);
            o += std::string(k ? ",\n" : "\n") + "       {\"hucre\": " + std::to_string(c) + ", \"merkez\": " + vec3(b.c) + ", \"deger\": " +
                 num(cellValue(in, r, s, c)) + ", \"nonortho_derece\": " + num(r.cellAng[size_t(c)]) + ", \"carpiklik\": " + num(r.cellSkew[size_t(c)]) +
                 ", \"oq\": " + (in.cellOq ? num(in.cellOq[c]) : std::string("null")) + ", \"tur\": \"" + kindName(r.kind[size_t(c)]) + "\", \"katman\": " +
                 (in.cellLayer ? std::to_string(in.cellLayer[c]) : std::string("null")) + ", \"sutun\": " +
                 (in.cellColumn ? std::to_string(in.cellColumn[c]) : std::string("null")) + "}";
        }
        o += "\n     ]}";
        first = false;
    }
    for (int s = 0; s < nFaceSets; ++s)
    {
        const std::vector<int>& ids = r.faces[s];
        if (ids.empty()) continue;
        bool any = false;
        double lo[3] = {0, 0, 0}, hi[3] = {0, 0, 0};
        long kc[4] = {0, 0, 0, 0};
        for (int f : ids) growBox(any, lo, hi, faceGeom(f)), kc[faceKind(in, f)]++;
        o += std::string(first ? "\n" : ",\n") + "    {\"ad\": \"" + faceSetName(s) + "\", \"tur\": \"faceSet\", \"dosya\": \"constant/polyMesh/sets/" +
             faceSetName(s) + "\", \"olcut\": " + jstr(faceSetMeasure(s)) + ", \"sayi\": " + std::to_string(ids.size()) +
             ",\n     \"tur_sayilari\": {\"katman\": " + std::to_string(kc[Katman]) + ", \"gecis\": " + std::to_string(kc[Gecis]) + ", \"cekirdek\": " +
             std::to_string(kc[Cekirdek]) + ", \"sinir\": " + std::to_string(kc[Sinir]) + "},\n     \"kutu\": {\"min\": " + vec3(lo) + ", \"max\": " + vec3(hi) +
             "},\n     \"en_kotu\": [";
        const std::vector<int> w = worstFaces(in, r, s, info.nWorst);
        for (size_t k = 0; k < w.size(); ++k)
        {
            const int f = w[k];
            const Box b = faceGeom(f);
            o += std::string(k ? ",\n" : "\n") + "       {\"yuz\": " + std::to_string(f) + ", \"merkez\": " + vec3(b.c) + ", \"deger\": " +
                 num(faceValue(in, s, f)) + ", \"tur\": \"" + kindName(faceKind(in, f)) + "\", \"sahip\": " + std::to_string(in.owner[f]) + ", \"komsu\": " +
                 std::to_string(f < in.nInternal ? in.neigh[f] : -1) + "}";
        }
        o += "\n     ]}";
        first = false;
    }
    o += "\n  ]\n}\n";
    return o;
}
} // namespace pmtani

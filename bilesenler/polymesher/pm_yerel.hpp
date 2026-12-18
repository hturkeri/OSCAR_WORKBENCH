// pm_yerel.hpp - yerel yeniden ag (tasarim bolgesi) icin komut satiri kipleri: --faces-json, --split
//
// Python paketi pmyerel/ (docs/yerel_yeniden_ag.md) bu iki kipi kullanir; ag ureten yola dokunmazlar:
//   polyMesher --faces-json <model.step> [cikti.json]
//       CAD yuzlerinin makinece okunur imzasi (JSON): numara (--list ile ayni), tur, alan, agirlik merkezi, sinir kutusu,
//       sinir egrileri (numara, sayi, toplam ve tek tek uzunluk; egrilerin kendi imzalari 'curves' listesinde), kose sayisi, ad (STEP ADVANCED_FACE adi; yalniz OCCT'li derleme),
//       hacimler ve yuz -> hacim baglantisi.  Cekirdek secimi --list gibi PM_MESHER ortam degiskeniyle (gmsh | mimesh);
//       sorgular pm::kern::Geom arayuzunden gecer, iki cekirdekte de calisir.  cikti verilmezse JSON stdout'a yazilir.
//   polyMesher --split <model.step> <cikti_oneki> plane px py pz nx ny nz [plane ...]
//       Katilari verilen duzlemlerle keser (OCCT genel bolme; yalniz PM_OCCT derlemesi, Gmsh kullanilmaz), her bolgeyi
//       <onek>_<i>.step olarak ve yuz kokenlerini <onek>.json olarak yazar (bkz. mimesh/mm_yerel.hpp).
//
// Bu dosya polyMesher.cpp icinden bir kez eklenir (pm::kern etkin cekirdegini kullanir); OCCT basligi icermez.
#pragma once
#include <array>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <functional>
#include <iostream>
#include <map>
#include <sstream>
#include <string>
#include <vector>
#include "pm_kernel.hpp"

#ifdef PM_OCCT
namespace pm { namespace mimesh {
// mimesh/mm_yerel.hpp (OCCT derleme birimi mm_occ.cpp icinde)
// duzlemler: {px, py, pz, nx, ny, nz}; donus 0 = tamam, degilse err dolu
int yerelSplit(const std::string& stepIn, const std::string& prefix, const std::vector<std::array<double, 6>>& planes, std::string& err);
// STEP'teki ADVANCED_FACE adlari: yuz numarasi (--list sirasi) -> ad; okunamazsa bos
std::map<int, std::string> yerelFaceNames(const std::string& stepIn);
}} // namespace pm::mimesh
#endif

namespace pmyerel {

inline std::string jsStr(const std::string& s)
{
    std::string o = "\"";
    for (unsigned char c : s)
    {
        if (c == '"' || c == '\\') o += '\\', o += char(c);
        else if (c < 0x20)
        {
            char b[8];
            std::snprintf(b, sizeof b, "\\u%04x", c);
            o += b;
        }
        else o += char(c);
    }
    return o + "\"";
}
inline std::string jsNum(double v)
{
    if (!std::isfinite(v)) return "null";
    char b[40];
    std::snprintf(b, sizeof b, "%.17g", v);
    return b;
}
template <class It>
inline std::string jsArr(It a, It b)
{
    std::string o = "[";
    for (It i = a; i != b; ++i) o += (i == a ? "" : ", ") + jsNum(double(*i));
    return o + "]";
}

inline bool isMode(const char* a) { return a && (!std::strcmp(a, "--faces-json") || !std::strcmp(a, "--split")); }

inline void facesJson(const std::string& step, std::ostream& o)
{
    auto& G = pm::kern::geom();
    pm::kern::vectorpair out;
    G.importShapes(step, out);
    G.synchronize();
    std::map<int, std::string> names;
#ifdef PM_OCCT
    try { names = pm::mimesh::yerelFaceNames(step); }
    catch (...) { names.clear(); }
#endif
    double b[6];
    G.getBoundingBox(-1, -1, b[0], b[1], b[2], b[3], b[4], b[5]);
    o << "{\n \"schema\": \"polymesher-faces/1\",\n \"kernel\": " << jsStr(pm::kern::name()) << ",\n \"bbox\": " << jsArr(b, b + 6) << ",\n \"volumes\": [";
    pm::kern::vectorpair vols, faces;
    G.getEntities(vols, 3);
    G.getEntities(faces, 2);
    bool first = true;
    for (auto& [d, t] : vols)
    {
        double m = 0, c[3] = {0, 0, 0}, vb[6] = {0, 0, 0, 0, 0, 0};
        G.getMass(3, t, m);
        G.getCenterOfMass(3, t, c[0], c[1], c[2]);
        G.getBoundingBox(3, t, vb[0], vb[1], vb[2], vb[3], vb[4], vb[5]);
        pm::kern::vectorpair bf;
        G.getBoundary({{3, t}}, bf, false, false, false);
        std::vector<int> fl;
        for (auto& x : bf) fl.push_back(std::abs(x.second));
        o << (first ? "\n" : ",\n") << "  {\"id\": " << t << ", \"volume\": " << jsNum(m) << ", \"centre\": " << jsArr(c, c + 3) << ", \"bbox\": " << jsArr(vb, vb + 6)
          << ", \"faces\": " << jsArr(fl.begin(), fl.end()) << "}";
        first = false;
    }
    o << "\n ],\n \"faces\": [";
    first = true;
    for (auto& [d, t] : faces)
    {
        double m = 0, c[3] = {0, 0, 0}, fb[6] = {0, 0, 0, 0, 0, 0};
        std::string type, name;
        G.getMass(2, t, m);
        G.getCenterOfMass(2, t, c[0], c[1], c[2]);
        G.getBoundingBox(2, t, fb[0], fb[1], fb[2], fb[3], fb[4], fb[5]);
        G.getType(2, t, type);
        G.getEntityName(2, t, name);
        if (auto it = names.find(t); it != names.end() && !it->second.empty()) name = it->second;
        pm::kern::vectorpair bc, bv;
        G.getBoundary({{2, t}}, bc, false, false, false);
        std::vector<int> cl;
        std::vector<double> len;
        double per = 0;
        for (auto& x : bc)
        {
            const int ct = std::abs(x.second);
            bool seen = false;
            for (int y : cl) seen = seen || y == ct;
            if (seen) continue; // dikis egrisi iki kez gelir
            double l = 0;
            G.getMass(1, ct, l);
            cl.push_back(ct), len.push_back(l), per += l;
        }
        G.getBoundary({{2, t}}, bv, false, false, true);
        std::vector<int> up, down;
        G.getAdjacencies(2, t, up, down);
        o << (first ? "\n" : ",\n") << "  {\"id\": " << t << ", \"type\": " << jsStr(type) << ", \"area\": " << jsNum(m) << ", \"centre\": " << jsArr(c, c + 3)
          << ", \"bbox\": " << jsArr(fb, fb + 6) << ", \"name\": " << jsStr(name) << ", \"n_curves\": " << cl.size() << ", \"perimeter\": " << jsNum(per)
          << ", \"curves\": " << jsArr(cl.begin(), cl.end()) << ", \"curve_lengths\": " << jsArr(len.begin(), len.end()) << ", \"n_vertices\": " << bv.size() << ", \"volumes\": " << jsArr(up.begin(), up.end())
          << "}";
        first = false;
    }
    o << "\n ],\n \"curves\": [";
    pm::kern::vectorpair curves;
    G.getEntities(curves, 1);
    first = true;
    for (auto& [d, t] : curves)
    {
        double m = 0, c[3] = {0, 0, 0}, cb[6] = {0, 0, 0, 0, 0, 0};
        std::string type;
        G.getMass(1, t, m);
        G.getCenterOfMass(1, t, c[0], c[1], c[2]);
        G.getBoundingBox(1, t, cb[0], cb[1], cb[2], cb[3], cb[4], cb[5]);
        G.getType(1, t, type);
        o << (first ? "\n" : ",\n") << "  {\"id\": " << t << ", \"type\": " << jsStr(type) << ", \"length\": " << jsNum(m) << ", \"centre\": " << jsArr(c, c + 3)
          << ", \"bbox\": " << jsArr(cb, cb + 6) << "}";
        first = false;
    }
    o << "\n ]\n}\n";
}

// polyMesher.cpp'nin komut satiri dagitimindan cagrilir; kernelStart / kernelStop oradaki lambda'lar
inline int run(int argc, char** argv, const std::function<void()>& kernelStart, const std::function<void()>& kernelStop)
{
    const std::string mode = argv[1];
    try
    {
        if (mode == "--faces-json")
        {
            if (argc < 3 || argc > 4)
            {
                std::cerr << "usage: polyMesher --faces-json model.step [out.json]\n";
                return 2;
            }
            if (const char* e = std::getenv("PM_MESHER"); e && *e)
            {
                std::string why;
                if (!pm::kern::select(e, why))
                {
                    std::cerr << "error: " << why << '\n';
                    return 2;
                }
            }
            kernelStart();
            if (pm::kern::name() == "gmsh") pm::kern::session().setOptionNumber("General.Terminal", 0); // JSON stdout'a gidebilir
            std::ostringstream ss;
            facesJson(argv[2], ss);
            kernelStop();
            if (argc == 4)
            {
                std::ofstream f(argv[3], std::ios::binary);
                f << ss.str();
                f.flush();
                if (!f)
                {
                    std::cerr << "error: yazilamadi: " << argv[3] << '\n';
                    return 1;
                }
            }
            else std::fwrite(ss.str().data(), 1, ss.str().size(), stdout);
            return 0;
        }
        // --split
        std::vector<std::array<double, 6>> planes;
        bool ok = argc >= 11 && (argc - 4) % 7 == 0;
        for (int i = 4; ok && i < argc; i += 7)
        {
            if (std::string(argv[i]) != "plane") ok = false;
            std::array<double, 6> p{};
            for (int k = 0; ok && k < 6; ++k)
            {
                char* end = nullptr;
                p[size_t(k)] = std::strtod(argv[i + 1 + k], &end);
                if (end == argv[i + 1 + k] || *end || !std::isfinite(p[size_t(k)])) ok = false;
            }
            planes.push_back(p);
        }
        if (!ok)
        {
            std::cerr << "usage: polyMesher --split model.step out_prefix plane px py pz nx ny nz [plane ...]\n";
            return 2;
        }
#ifdef PM_OCCT
        std::string err;
        if (pm::mimesh::yerelSplit(argv[2], argv[3], planes, err) != 0)
        {
            std::cerr << "error: --split: " << err << '\n';
            return 1;
        }
        return 0;
#else
        std::cerr << "error: --split bu derlemede yok: OCCT geometri cekirdegi gerekir (PM_OCCT, mimesh/derle_polymesher_occt.sh)\n";
        return 2;
#endif
    }
    catch (const std::exception& e)
    {
        std::cerr << "error: " << mode << ": " << e.what() << '\n';
        return 1;
    }
}

} // namespace pmyerel

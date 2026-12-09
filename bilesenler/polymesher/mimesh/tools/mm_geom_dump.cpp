// mm_geom_dump.cpp - MiMesh geometri cekirdeginin (mm_geom.hpp) sorgu dokumu; tools/mimesh_geom_karsilastir.py Gmsh ile karsilastirir.
// Derleme: g++ -O1 -std=c++17 -I. mimesh/tools/mm_geom_dump.cpp -I/usr/include/opencascade <OCCT kitapliklari> -o mm_geom_dump
// Kullanim: mm_geom_dump model.step ornekler.txt > dokum.json   (ornekler.txt satirlari: dim tag x y z)
#include "../mm_geom.hpp"
#include <cstdio>
#include <fstream>
#include <sstream>

static void arr(const std::vector<double>& v)
{
    std::printf("[");
    for (size_t i = 0; i < v.size(); ++i) std::printf("%s%.17g", i ? "," : "", v[i]);
    std::printf("]");
}
static void arri(const std::vector<int>& v)
{
    std::printf("[");
    for (size_t i = 0; i < v.size(); ++i) std::printf("%s%d", i ? "," : "", v[i]);
    std::printf("]");
}
static std::string js(const std::string& s)
{
    std::string o = "\"";
    for (char c : s) o += (c == '"' || c == '\\') ? std::string("\\") + c : std::string(1, c);
    return o + "\"";
}

int main(int argc, char** argv)
{
    if (argc < 3) { std::fprintf(stderr, "kullanim: mm_geom_dump model.step ornekler.txt\n"); return 2; }
    try
    {
        pm::mimesh::OccGeom mm;
        pm::kern::Geom& g = mm; // calls through the interface (default arguments live there)
        pm::kern::vectorpair imp, ents;
        g.importShapes(argv[1], imp);
        g.synchronize();
        mm.resolveFaceNames();
        g.getEntities(ents);
        std::printf("{\"entities\":[");
        bool first = true;
        for (int d = 3; d >= 0; --d)
            for (auto& [dd, t] : ents)
            {
                if (dd != d) continue;
                std::string ty, nm;
                g.getType(d, t, ty), g.getEntityName(d, t, nm);
                std::vector<int> up, dn;
                g.getAdjacencies(d, t, up, dn);
                pm::kern::vectorpair b;
                if (d > 0) g.getBoundary({{d, t}}, b, false, true, false);
                std::vector<int> bi;
                for (auto& x : b) bi.push_back(x.second);
                double bb[6];
                g.getBoundingBox(d, t, bb[0], bb[1], bb[2], bb[3], bb[4], bb[5]);
                std::vector<double> mc;
                if (d > 0)
                {
                    double m, x, y, z;
                    g.getMass(d, t, m), g.getCenterOfMass(d, t, x, y, z);
                    mc = {m, x, y, z};
                }
                std::vector<double> lo, hi;
                g.getParametrizationBounds(d, t, lo, hi);
                std::printf("%s\n{\"dim\":%d,\"tag\":%d,\"type\":%s,\"name\":%s,\"up\":", first ? "" : ",", d, t, js(ty).c_str(), js(nm).c_str());
                arri(up), std::printf(",\"dn\":"), arri(dn), std::printf(",\"bnd\":"), arri(bi), std::printf(",\"bb\":"),
                    arr(std::vector<double>(bb, bb + 6)), std::printf(",\"mc\":"), arr(mc), std::printf(",\"pmin\":"), arr(lo), std::printf(",\"pmax\":"), arr(hi);
                std::printf("}");
                first = false;
            }
        double bb[6];
        g.getBoundingBox(-1, -1, bb[0], bb[1], bb[2], bb[3], bb[4], bb[5]);
        std::printf("],\n\"allbb\":"), arr(std::vector<double>(bb, bb + 6));
        pm::kern::vectorpair v, cb, rb;
        g.getEntities(v, 3);
        g.getBoundary(v, cb, true, false, false), g.getBoundary(v, rb, true, false, true);
        std::vector<int> ci, ri;
        for (auto& x : cb) ci.push_back(x.second);
        for (auto& x : rb) ri.push_back(x.second);
        std::printf(",\n\"combined\":"), arri(ci), std::printf(",\"recursive\":"), arri(ri);
        std::printf(",\n\"facenames\":{");
        bool f1 = true;
        for (auto& [t, n] : mm.stepFaceNames()) std::printf("%s\"%d\":%s", f1 ? "" : ",", t, js(n).c_str()), f1 = false;
        std::printf("},\n\"samples\":[");
        std::ifstream in(argv[2]);
        std::string line;
        first = true;
        while (std::getline(in, line))
        {
            std::istringstream s(line);
            int d, t;
            double x, y, z;
            if (!(s >> d >> t >> x >> y >> z)) continue;
            std::vector<double> cp, par, val, cu, kmax, kmin, dmax, dmin;
            g.getClosestPoint(d, t, {x, y, z}, cp, par);
            g.getValue(d, t, par, val);
            g.getCurvature(d, t, par, cu);
            if (d == 2) g.getPrincipalCurvatures(t, par, kmax, kmin, dmax, dmin);
            std::printf("%s\n{\"dim\":%d,\"tag\":%d,\"cp\":", first ? "" : ",", d, t);
            arr(cp), std::printf(",\"par\":"), arr(par), std::printf(",\"val\":"), arr(val), std::printf(",\"curv\":"), arr(cu);
            std::printf(",\"kmax\":"), arr(kmax), std::printf(",\"kmin\":"), arr(kmin), std::printf(",\"dmax\":"), arr(dmax), std::printf(",\"dmin\":"), arr(dmin);
            std::printf("}");
            first = false;
        }
        std::printf("]}\n");
    }
    catch (const std::exception& e)
    {
        std::fprintf(stderr, "hata: %s\n", e.what());
        return 1;
    }
    return 0;
}

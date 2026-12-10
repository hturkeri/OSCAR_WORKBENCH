// MiMesh ag deposu (mimesh/mm_store.hpp) - bagimsiz birim testleri. Beklenen davranis Gmsh API belgesinden ve
// MirrorStore karsilastirmalarindan (MIMESH_DEPO_DENETIM=1) alindi: numara dagitimi, temizleme, kapanis sirasi, gruplama,
// gorev dilimleri, periyodik dugum eslemesi.
#include "mimesh/mm_store.hpp"
#include <cstdio>
#include <stdexcept>

using namespace pm;
using kern::vectorpair;
static int nPass = 0, nFail = 0;
static void check(const char* what, bool ok)
{
    if (ok) ++nPass;
    else ++nFail, std::printf("BASARISIZ: %s\n", what);
}

// unit square face 1 (z=0) with curves 1..4 (1: y=0, 2: x=1, 3: y=1, 4: x=0) and corner points 1..4; and its copy
// face 2 at z=1 (curves 5..8, points 5..8) for periodicity
struct FakeGeom final : kern::Geom
{
    void getEntities(kern::vectorpair& e, const int dim) override
    {
        e.clear();
        const int n[4] = {8, 8, 2, 0};
        for (int d = 0; d <= 3; ++d)
            if (dim < 0 || dim == d)
                for (int t = 1; t <= n[d]; ++t) e.push_back({d, t});
    }
    void getBoundary(const kern::vectorpair& in, kern::vectorpair& out, const bool, const bool, const bool) override
    {
        out.clear();
        for (auto& [d, t] : in)
            if (d == 2)
                for (int c = 1; c <= 4; ++c) out.push_back({1, 4 * (t - 1) + c});
            else if (d == 1)
            {
                const int k = 4 * ((t - 1) / 4), i = (t - 1) % 4;
                out.push_back({0, k + i + 1}), out.push_back({0, k + (i + 1) % 4 + 1});
            }
    }
    void getParametrization(const int dim, const int, const std::vector<double>& x, std::vector<double>& p) override
    {
        p.clear();
        for (std::size_t i = 0; i + 2 < x.size(); i += 3)
            if (dim == 2) p.push_back(x[i]), p.push_back(x[i + 1]);
            else p.push_back(x[i] + x[i + 1]);
    }
    void getType(const int, const int, std::string& t) override { t = "Plane"; }
    void importShapes(const std::string & fileName, vectorpair & outDimTags, const bool highestDimOnly, const std::string & format) override { throw std::runtime_error("importShapes"); }
    void synchronize() override { throw std::runtime_error("synchronize"); }
    void getMass(const int dim, const int tag, double & mass) override { throw std::runtime_error("getMass"); }
    void getCenterOfMass(const int dim, const int tag, double & x, double & y, double & z) override { throw std::runtime_error("getCenterOfMass"); }
    int addPoint(const double x, const double y, const double z, const double meshSize, const int tag) override { throw std::runtime_error("addPoint"); }
    void fragment(const vectorpair & objectDimTags, const vectorpair & toolDimTags, vectorpair & outDimTags, std::vector<vectorpair> & outDimTagsMap, const int tag, const bool removeObject, const bool removeTool) override { throw std::runtime_error("fragment"); }
    void removeShapes(const vectorpair & dimTags, const bool recursive) override { throw std::runtime_error("removeShapes"); }
    void getAdjacencies(const int dim, const int tag, std::vector<int> & upward, std::vector<int> & downward) override { throw std::runtime_error("getAdjacencies"); }
    void getBoundingBox(const int dim, const int tag, double & xmin, double & ymin, double & zmin, double & xmax, double & ymax, double & zmax) override { throw std::runtime_error("getBoundingBox"); }
    void getEntityName(const int dim, const int tag, std::string & name) override { throw std::runtime_error("getEntityName"); }
    void getClosestPoint(const int dim, const int tag, const std::vector<double> & coord, std::vector<double> & closestCoord, std::vector<double> & parametricCoord) override { throw std::runtime_error("getClosestPoint"); }
    void getParametrizationBounds(const int dim, const int tag, std::vector<double> & min, std::vector<double> & max) override { throw std::runtime_error("getParametrizationBounds"); }
    void getValue(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & coord) override { throw std::runtime_error("getValue"); }
    void getCurvature(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatures) override { throw std::runtime_error("getCurvature"); }
    void getPrincipalCurvatures(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & curvatureMax, std::vector<double> & curvatureMin, std::vector<double> & directionMax, std::vector<double> & directionMin) override { throw std::runtime_error("getPrincipalCurvatures"); }
    void getDerivative(const int dim, const int tag, const std::vector<double> & parametricCoord, std::vector<double> & derivatives) override { throw std::runtime_error("getDerivative"); }
    void getNormal(const int tag, const std::vector<double> & parametricCoord, std::vector<double> & normals) override { throw std::runtime_error("getNormal"); }
    void reparametrizeOnSurface(const int dim, const int tag, const std::vector<double> & parametricCoord, const int surfaceTag, std::vector<double> & surfaceParametricCoord, const int which) override { throw std::runtime_error("reparametrizeOnSurface"); }
    void removeEntities(const vectorpair & dimTags, const bool recursive) override { throw std::runtime_error("removeEntities"); }
    void setVisibility(const vectorpair & dimTags, const int value, const bool recursive) override { throw std::runtime_error("setVisibility"); }
};

int main()
{
    FakeGeom g;
    mimesh::Store s(g);
    // corner points, then curve 1 with one interior node, face 1 with one interior node
    const double P[4][3] = {{0, 0, 0}, {1, 0, 0}, {1, 1, 0}, {0, 1, 0}};
    for (int i = 0; i < 4; ++i) s.addNodes(0, i + 1, {}, {P[i][0], P[i][1], P[i][2]});
    std::size_t mx;
    s.getMaxNodeTag(mx);
    check("otomatik dugum numaralari 1..4", mx == 4);
    s.addNodes(1, 1, {}, {0.5, 0, 0}, {0.5});
    s.addNodes(2, 1, {10}, {0.5, 0.5, 0}, {0.5, 0.5});
    s.getMaxNodeTag(mx);
    check("verilen numara en buyugu yukseltir", mx == 10);
    s.addNodes(1, 2, {}, {1, 0.5, 0}, {1.5});
    {
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        s.getNodes(t, x, p, 1, 2);
        check("verilmeyen numara en buyuk + 1", t.size() == 1 && t[0] == 11);
    }
    {
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        s.getNodes(t, x, p, 2, 1, true, true);
        // own (10), then curves 1..4 (5, 11), then points in first-seen boundary order: 1 2 3 4
        const std::vector<std::size_t> want{10, 5, 11, 1, 2, 3, 4};
        check("getNodes sinirli: kendi, egriler, noktalar sirasi", t == want);
        check("getNodes sinirli: parametre her dugumde 2", p.size() == 2 * t.size());
        check("sinir dugumune yuzeyde parametre (geometriden)", p.size() == 14 && p[2] == 0.5 && p[3] == 0 && p[4] == 1 && p[5] == 0.5);
    }
    {
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        s.getNodes(t, x, p);
        check("getNodes(-1,-1): butun dugumler boyut/numara sirasiyla", t == std::vector<std::size_t>({1, 2, 3, 4, 5, 11, 10}));
        check("getNodes(-1,-1): parametre yok", p.empty());
    }
    // elements: two triangles and a quad on face 1, lines on curve 1
    s.addElementsByType(1, 2, {}, {1, 5, 10, 5, 2, 10});
    s.addElementsByType(1, 3, {}, {1, 2, 3, 4});
    s.addElementsByType(1, 1, {}, {1, 5, 5, 2});
    std::size_t me;
    s.getMaxElementTag(me);
    check("eleman numaralari 1..5", me == 5);
    {
        std::vector<int> ty;
        std::vector<std::vector<std::size_t>> et, en;
        s.getElements(ty, et, en);
        check("getElements: turler artan sirada", ty == std::vector<int>({1, 2, 3}));
        check("getElements: cizgi numaralari", et.size() == 3 && et[0] == std::vector<std::size_t>({4, 5}));
        s.getElements(ty, et, en, 2, 1);
        check("getElements(2,1): ucgen + dortgen", ty == std::vector<int>({2, 3}) && en[0].size() == 6);
    }
    {
        std::vector<std::size_t> et, en;
        s.preallocateElementsByType(2, true, true, et, en);
        check("preallocate boyutlari", et.size() == 2 && en.size() == 6);
        s.getElementsByType(2, et, en, -1, 0, 2);
        s.getElementsByType(2, et, en, -1, 1, 2);
        check("gorev dilimleri birlikte tum listeyi verir", et == std::vector<std::size_t>({1, 2}) && en == std::vector<std::size_t>({1, 5, 10, 5, 2, 10}));
        std::vector<std::size_t> a, b;
        s.getElementsByType(2, a, b);
        check("getElementsByType tek gorev", a == et && b == en);
        std::vector<std::size_t> c, d(6, 0);
        s.getElementsByType(2, c, d);
        check("yalniz dugum dizisi ayrilmissa numaralar bos kalir (Gmsh gibi)", c.empty() && d == en);
        std::vector<std::size_t> e5(5, 0), f;
        s.getElementsByType(2, e5, f);
        check("boyutu tutmayan dizi ayrilmis sayilmaz", e5 == et && f == en);
    }
    // setNode
    s.setNode(10, {0.4, 0.6, 0}, {0.4, 0.6});
    {
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        s.getNodes(t, x, p, 2, 1);
        check("setNode koordinat ve parametre", x.size() == 3 && x[0] == 0.4 && x[1] == 0.6 && p.size() == 2 && p[0] == 0.4);
    }
    bool threw = false;
    try
    {
        s.setNode(999, {0, 0, 0}, {});
    }
    catch (const std::exception&)
    {
        threw = true;
    }
    check("olmayan dugumde setNode hata verir", threw);
    // clear one entity: the max tags stay
    s.clearMesh({{2, 1}});
    {
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        s.getNodes(t, x, p, 2, 1);
        s.getMaxNodeTag(mx), s.getMaxElementTag(me);
        check("clear(2,1) dugumleri siler", t.empty());
        check("clear en buyuk numaralari kucultmez", mx == 11 && me == 5);
        std::vector<int> ty;
        std::vector<std::vector<std::size_t>> et, en;
        s.getElements(ty, et, en);
        check("clear(2,1) yalniz onun elemanlarini siler", ty == std::vector<int>({1}));
    }
    s.addNodes(2, 1, {}, {0.5, 0.5, 0});
    {
        std::vector<std::size_t> t;
        std::vector<double> x, p;
        s.getNodes(t, x, p, 2, 1);
        check("temizlemeden sonra numara en buyuk + 1", t.size() == 1 && t[0] == 12);
    }
    // discrete entities: max tag + 1
    check("addDiscreteEntity(1) = 9", s.addDiscreteEntity(1) == 9);
    check("addDiscreteEntity(0, 20) = 20", s.addDiscreteEntity(0, 20) == 20);
    check("addDiscreteEntity(0) = 21", s.addDiscreteEntity(0) == 21);
    s.entityRemoved(0, 21);
    check("silinen varligin numarasi yeniden kullanilir", s.addDiscreteEntity(0) == 21);
    // periodicity: face 2 = face 1 shifted by z+1
    s.clearMesh();
    for (int i = 0; i < 4; ++i)
    {
        s.addNodes(0, i + 1, {}, {P[i][0], P[i][1], 0});
        s.addNodes(0, i + 5, {}, {P[i][0], P[i][1], 1});
    }
    s.addNodes(2, 1, {}, {0.3, 0.6, 0});
    s.addNodes(2, 2, {}, {0.3, 0.6, 1});
    const std::vector<double> T{1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 1, 0, 0, 0, 1};
    s.setPeriodic(2, {2}, {1}, T);
    {
        std::vector<int> tm;
        s.getPeriodic(2, {1, 2}, tm);
        check("getPeriodic: ana varlik", tm == std::vector<int>({1, 1}));
        int m;
        std::vector<std::size_t> a, b;
        std::vector<double> A;
        s.getPeriodicNodes(2, 2, m, a, b, A);
        check("getPeriodicNodes: 5 cift (ic + 4 kose)", m == 1 && a.size() == 5 && b.size() == 5 && A == T);
        bool ok = true;
        for (std::size_t i = 0; i < a.size(); ++i) ok = ok && (a[i] == b[i] + 1 || (a[i] == 14 && b[i] == 13));
        check("getPeriodicNodes: dogru eslesme", ok);
        s.getPeriodicNodes(2, 1, m, a, b, A);
        check("periyodik olmayan varlik: kendisi, bos", m == 1 && a.empty() && A.empty());
    }
    // snapshot (Gmsh-free surfaceSave / surfaceLoad): dump into a fresh store gives the same answers
    {
        FakeGeom g2;
        mimesh::Store s2(g2);
        s2.load(s.dump());
        std::vector<std::size_t> t1, t2;
        std::vector<double> x1, x2, p1, p2;
        s.getNodes(t1, x1, p1, 2, 1, true, true), s2.getNodes(t2, x2, p2, 2, 1, true, true);
        check("kayit: ayni dugumler, koordinatlar, parametreler", t1 == t2 && x1 == x2 && p1 == p2);
        std::vector<int> y1, y2;
        std::vector<std::vector<std::size_t>> e1, e2, n1, n2;
        s.getElements(y1, e1, n1), s2.getElements(y2, e2, n2);
        check("kayit: ayni elemanlar", y1 == y2 && e1 == e2 && n1 == n2);
        std::size_t a1, a2, b1, b2;
        s.getMaxNodeTag(a1), s2.getMaxNodeTag(a2), s.getMaxElementTag(b1), s2.getMaxElementTag(b2);
        check("kayit: en buyuk numaralar", a1 == a2 && b1 == b2);
        int m1, m2;
        std::vector<std::size_t> q1, q2, r1, r2;
        std::vector<double> T1, T2;
        s.getPeriodicNodes(2, 2, m1, q1, r1, T1), s2.getPeriodicNodes(2, 2, m2, q2, r2, T2);
        check("kayit: periyodik esler", m1 == m2 && q1 == q2 && r1 == r2 && T1 == T2);
        bool threw = false;
        try { s2.load("bozuk"); } catch (const std::exception&) { threw = true; }
        check("kayit: taninmayan bicim hata verir", threw);
    }
    std::printf("mimesh_store: %d gecti, %d basarisiz\n", nPass, nFail);
    return nFail ? 1 : 0;
}

// MiMesh tet girdi arayuzu (mimesh/mm_tet_input.hpp) - bagimsiz birim testleri: sinir yuzlerinin yonlendirilmesi (dis
// kabuk + bosluk kabugu, CAD yon kurallarindan bagimsiz), kapalilik denetimi (hata hasadinin ilk adimi).
#include "mimesh/mm_tet_input.hpp"
#include <cstdio>

using namespace pm::mimesh;
static int nPass = 0, nFail = 0;
static void check(const char* what, bool ok)
{
    if (ok) ++nPass;
    else ++nFail, std::printf("BASARISIZ: %s\n", what);
}

// axis-aligned cube [lo, hi]^3 as 6 faces of 2 triangles each (face tags tag0..tag0+5); 'flipMask' bit i reverses face i
static void addCube(TetInput& in, TetVolume& v, double lo, double hi, int tag0, unsigned flipMask)
{
    const int b = int(in.tags.size());
    for (int i = 0; i < 8; ++i)
    {
        in.xyz.push_back(i & 1 ? hi : lo), in.xyz.push_back(i & 2 ? hi : lo), in.xyz.push_back(i & 4 ? hi : lo);
        in.tags.push_back(std::size_t(1000 + b + i));
    }
    // outward quads (corner bits: x=1, y=2, z=4)
    const int q[6][4] = {{0, 2, 3, 1}, {4, 5, 7, 6}, {0, 1, 5, 4}, {2, 6, 7, 3}, {0, 4, 6, 2}, {1, 3, 7, 5}};
    for (int f = 0; f < 6; ++f)
    {
        int a = q[f][0], c = q[f][2];
        int t1[3] = {a, q[f][1], c}, t2[3] = {a, c, q[f][3]};
        if (flipMask >> f & 1) std::swap(t1[1], t1[2]), std::swap(t2[1], t2[2]);
        for (int k = 0; k < 3; ++k) in.tri.push_back(b + t1[k]);
        for (int k = 0; k < 3; ++k) in.tri.push_back(b + t2[k]);
        in.triFace.push_back(tag0 + f), in.triFace.push_back(tag0 + f);
        v.faces.push_back({tag0 + f, (f & 1) == 0}); // deliberately wrong guesses
    }
}

static double signedVolume(const TetInput& in, const TetVolume& v)
{
    double V = 0;
    for (std::size_t t = 0; t < in.triFace.size(); ++t)
        for (auto& [f, out] : v.faces)
            if (f == in.triFace[t])
            {
                const double *a = &in.xyz[std::size_t(3 * in.tri[3 * t])], *b = &in.xyz[std::size_t(3 * in.tri[3 * t + 1])], *c = &in.xyz[std::size_t(3 * in.tri[3 * t + 2])];
                V += (out ? 1 : -1) * (a[0] * (b[1] * c[2] - b[2] * c[1]) - a[1] * (b[0] * c[2] - b[2] * c[0]) + a[2] * (b[0] * c[1] - b[1] * c[0])) / 6;
            }
    return V;
}

int main()
{
    for (unsigned mask : {0u, 5u, 63u, 18u})
    {
        TetInput in;
        TetVolume v;
        v.tag = 1;
        addCube(in, v, 0, 2, 1, mask);
        addCube(in, v, 0.5, 1.5, 7, mask ^ 9u); // cavity
        const bool ok = orientVolume(in, v);
        in.volumes.push_back(v);
        check("yonlendirme tutarli", ok);
        check("bosluklu kup: isaretli hacim 8 - 1", std::abs(signedVolume(in, v) - 7.0) < 1e-12);
        check("kapali", checkClosed(in).empty());
    }
    {
        TetInput in;
        TetVolume v;
        v.tag = 3;
        addCube(in, v, 0, 1, 1, 0);
        v.faces.pop_back(); // open: one face missing
        orientVolume(in, v);
        in.volumes.push_back(v);
        const auto f = checkClosed(in);
        check("acik kabuk raporlanir", f.size() == 1 && f[0].kind == "kapali_degil" && f[0].volume == 3);
    }
    {
        // a face reversed against its neighbours inside one shell cannot be repaired by the shell sign: orientVolume
        // turns it with its neighbours, so a consistent result comes out for any input orientation of single faces
        TetInput in;
        TetVolume v;
        v.tag = 4;
        addCube(in, v, -1, 1, 1, 0b101010u);
        check("tek tek ters yuzler duzeltilir", orientVolume(in, v) && std::abs(signedVolume(in, v) - 8.0) < 1e-12);
    }
    std::printf("mimesh_tet_input: %d gecti, %d basarisiz\n", nPass, nFail);
    return nFail ? 1 : 0;
}

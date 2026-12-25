// metrik <polyMesh> ... : her ag icin tek satir JSON (olcut.hpp)
#include "olcut.hpp"
int main(int c, char** v) { for (int i = 1; i < c; ++i) { const foam::Mesh m = foam::oku(v[i]); foam::yaz(foam::olc(m, foam::geo(m))); } }

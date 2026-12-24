#pragma once
#include "engine.hpp"

namespace meshfinish {
using std::vector;
using unified::Point;
struct Mesh {
    vector<Point> points;
    vector<int> off, nodes, owner, neighbour, counts, parent;
    vector<unsigned char> walls;
    int nc=0,depth=0;
    int nf() const {return int(owner.size());}
    int ni() const {return int(neighbour.size());}
    int np() const {return int(points.size());}
};
struct Stats {
    int columns=0,boundary=0,joined=0,split=0,remaining=0,projected=0;
};
Stats finish(Mesh&);
}

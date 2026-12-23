#pragma once
#include <vector>
#include <string>
#include "../pm_facelist.hpp"

namespace unified {
struct Point { double x,y,z; };
struct Input {
    int cells;
    const FaceList& faces;
    const std::vector<int>& owner;
    const std::vector<int>& neighbour;
    std::vector<int> level;
    std::vector<Point> points;
};
struct Result {
    std::vector<Point> points;
    FaceList faces;
    std::vector<int> owner, neighbour;
    int split=0, projected=0, tets=0, determinant=0, merged=0, relaxed=0;
    int hot=0, remaining=0, badTet=0, afterTet=0;
    bool changed() const { return split||projected||tets||determinant||merged||relaxed; }
};
Result optimize(Input input);
}

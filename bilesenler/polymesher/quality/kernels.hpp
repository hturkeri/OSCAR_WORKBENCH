#pragma once
// Historical kernels were compiled as independent DLLs. Isolate their local
// types and duplicate C entry points, then link all stages into one program.
#include <algorithm>
#include <array>
#include <cmath>
#include <functional>
#include <limits>
#include <map>
#include <set>
#include <stdexcept>
#include <unordered_map>
#include <vector>
#include <utility>
#include <cstdio>
#include <cstdint>
namespace core15 {
#include "../review15/src/convex.cpp"
}
namespace layer16 {
#define partition layerPartition16
#include "../review16/src/caps.cpp"
#undef partition
}
namespace core17 {
#define partition layerPartition17
#include "../review17/src/heal.cpp"
#undef partition
}
namespace tetra18 {
#define partition layerPartition18
#include "../review18/src/tet18.cpp"
#undef partition
}
namespace det19 {
#define partition layerPartition19
#include "../review19/src/improve.cpp"
#undef partition
}
namespace transition20 {
#include "../review20/src/relax.cpp"
}
namespace panels20 {
#include "../review20/src/merge.cpp"
}
namespace search20 {
#include "../review20/src/search.cpp"
}

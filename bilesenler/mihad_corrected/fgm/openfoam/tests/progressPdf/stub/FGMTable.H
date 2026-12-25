// Just enough of OpenFOAM to compile FGMProgressPdf.H on its own.
#pragma once
#include <algorithm>
#include <vector>
namespace Foam
{
using std::max;
using std::min;
typedef double scalar;
typedef int label;
struct scalarField : std::vector<double>
{
    using std::vector<double>::vector;
    label size() const { return label(std::vector<double>::size()); }
};
}

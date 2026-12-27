// stdin: n, axis[n], then pairs "c g"; stdout: weights of each pair on one line
#include "FGMProgressPdf.H"
#include <cstdio>
int main()
{
    int n;
    if (std::scanf("%d", &n) != 1) return 1;
    Foam::scalarField axis(n);
    for (double& x : axis) if (std::scanf("%lf", &x) != 1) return 1;
    const Foam::FGMProgressPdf pdf(axis);
    std::vector<double> w(n);
    double c, g;
    while (std::scanf("%lf %lf", &c, &g) == 2)
    {
        pdf.weights(c, g, w.data());
        for (double x : w) std::printf("%.17g ", x);
        std::printf("\n");
    }
}

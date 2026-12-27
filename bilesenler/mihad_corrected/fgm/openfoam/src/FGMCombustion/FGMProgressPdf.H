// SPDX-License-Identifier: GPL-3.0-or-later
#ifndef FGMProgressPdf_H
#define FGMProgressPdf_H
#include "FGMTable.H"
#include <cmath>
#include <vector>
namespace Foam
{
//- Beta PDF of the normalised progress variable c on the c axis of the table.
//
//  weights(c, g) are the integrals of the linear hat functions of the axis
//  nodes against the beta PDF of mean c and variance g*c*(1-c), i.e. the exact
//  mean of any column that is linear between nodes (same construction as
//  beta_weights() for Z in pdf_table.py). They are tabulated once and then
//  interpolated: linear in the mean, so mean and sum are kept exactly.
//  g = 0 returns the table's own interpolation, g = 1 only burnt and unburnt gas.
class FGMProgressPdf
{
    scalarField axis_;
    std::vector<double> g_;
    std::vector<double> w_;      // [mean][g][node]

    //- Continued fraction of the incomplete beta function (modified Lentz)
    static double fraction(double a, double b, double x)
    {
        const double tiny = 1e-300;
        double c = 1, d = 1 - (a + b)*x/(a + 1);
        if (std::fabs(d) < tiny) d = tiny;
        d = 1/d;
        double f = d;
        for (int m = 1; m < 1000; ++m)
        {
            double e = m*(b - m)*x/((a + 2*m - 1)*(a + 2*m));
            for (int half = 0; half < 2; ++half)
            {
                d = 1 + e*d; if (std::fabs(d) < tiny) d = tiny;
                c = 1 + e/c; if (std::fabs(c) < tiny) c = tiny;
                d = 1/d;
                f *= d*c;
                if (half == 1 && std::fabs(d*c - 1) < 1e-15) return f;
                e = -(a + m)*(a + b + m)*x/((a + 2*m)*(a + 2*m + 1));
            }
        }
        return f;
    }
    //- Regularised I_x(a,b) (upper false) or 1 - I_x(a,b) (upper true)
    static double incompleteBeta(double a, double b, double x, bool upper)
    {
        if (x <= 0) return upper ? 1 : 0;
        if (x >= 1) return upper ? 0 : 1;
        const double front = std::exp
        (
            std::lgamma(a + b) - std::lgamma(a) - std::lgamma(b)
          + a*std::log(x) + b*std::log1p(-x)
        );
        if (x < (a + 1)/(a + b + 2))
        {
            const double lower = front*fraction(a, b, x)/a;
            return upper ? 1 - lower : lower;
        }
        const double rest = front*fraction(b, a, 1 - x)/b;
        return upper ? rest : 1 - rest;
    }
public:

    //- Share of a beta PDF between x0 and x1 (also used by fgmSoot)
    static double mass(double a, double b, double x0, double x1)
    {
        const double lower = incompleteBeta(a, b, x0, false);
        return lower < 0.5
          ? incompleteBeta(a, b, x1, false) - lower
          : incompleteBeta(a, b, x0, true) - incompleteBeta(a, b, x1, true);
    }

    explicit FGMProgressPdf(const scalarField& axis)
    :
        axis_(axis),
        // Fast chemistry leaves almost only burnt and unburnt gas: fine steps near g = 1
        g_({0, .01, .025, .05, .1, .15, .2, .3, .4, .5, .6, .7, .8, .85, .9, .93, .95,
            .97, .98, .99, .995, .998, .999, .9995, .9998, .9999, .99999, 1}),
        w_(size_t(axis.size())*g_.size()*axis.size(), 0)
    {
        const label n = axis_.size();
        for (label i = 0; i < n; ++i)
        {
            for (size_t k = 0; k < g_.size(); ++k)
            {
                double* w = &w_[(size_t(i)*g_.size() + k)*n];
                const double mean = axis_[i];
                if (i == 0 || i == n - 1 || k == 0) { w[i] = 1; continue; }
                if (k == g_.size() - 1) { w[0] = 1 - mean; w[n-1] = mean; continue; }
                const double s = (1 - g_[k])/g_[k], a = mean*s, b = (1 - mean)*s;
                for (label j = 0; j < n - 1; ++j)
                {
                    const double x0 = axis_[j], x1 = axis_[j+1];
                    const double m0 = mass(a, b, x0, x1), m1 = mean*mass(a + 1, b, x0, x1);
                    w[j] += (x1*m0 - m1)/(x1 - x0);
                    w[j+1] += (m1 - x0*m0)/(x1 - x0);
                }
            }
        }
    }
    const scalarField& axis() const { return axis_; }
    //- w must hold axis().size() values
    void weights(scalar c, scalar g, scalar* w) const
    {
        const label n = axis_.size();
        c = min(max(c, scalar(0)), scalar(1));
        g = min(max(g, scalar(0)), scalar(1));
        label i = 0; while (i < n - 2 && axis_[i+1] <= c) ++i;
        size_t k = 0; while (k < g_.size() - 2 && g_[k+1] <= g) ++k;
        const double t = (c - axis_[i])/(axis_[i+1] - axis_[i]);
        const double u = (g - g_[k])/(g_[k+1] - g_[k]);
        const double* p = &w_[(size_t(i)*g_.size() + k)*n];
        const double* q = p + g_.size()*n;
        for (label j = 0; j < n; ++j)
            w[j] = (1-t)*((1-u)*p[j] + u*p[n+j]) + t*((1-u)*q[j] + u*q[n+j]);
    }
};
}
#endif

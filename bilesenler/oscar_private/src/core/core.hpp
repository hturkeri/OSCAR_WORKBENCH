// OSCAR Private — temel tipler (Vec3, yardımcılar).
// Yalnız C++17 standart kütüphanesi kullanılır; hiçbir dış/açık kaynak koda bağımlılık yoktur.
#pragma once

#include <cmath>
#include <cstdint>
#include <stdexcept>
#include <string>
#include <vector>

namespace oscar {

using label = std::int64_t;
using scalar = double;

constexpr scalar VSMALL = 1e-300;
constexpr scalar SMALL = 1e-15;
constexpr scalar GREAT = 1e300;

struct Vec3 {
    scalar x = 0, y = 0, z = 0;
    Vec3() = default;
    constexpr Vec3(scalar a, scalar b, scalar c) : x(a), y(b), z(c) {}
    scalar& operator[](int i) { return i == 0 ? x : (i == 1 ? y : z); }
    scalar operator[](int i) const { return i == 0 ? x : (i == 1 ? y : z); }
    Vec3& operator+=(const Vec3& o) { x += o.x; y += o.y; z += o.z; return *this; }
    Vec3& operator-=(const Vec3& o) { x -= o.x; y -= o.y; z -= o.z; return *this; }
    Vec3& operator*=(scalar s) { x *= s; y *= s; z *= s; return *this; }
    Vec3& operator/=(scalar s) { x /= s; y /= s; z /= s; return *this; }
};

inline Vec3 operator+(Vec3 a, const Vec3& b) { return a += b; }
inline Vec3 operator-(Vec3 a, const Vec3& b) { return a -= b; }
inline Vec3 operator-(const Vec3& a) { return {-a.x, -a.y, -a.z}; }
inline Vec3 operator*(Vec3 a, scalar s) { return a *= s; }
inline Vec3 operator*(scalar s, Vec3 a) { return a *= s; }
inline Vec3 operator/(Vec3 a, scalar s) { return a /= s; }
inline scalar dot(const Vec3& a, const Vec3& b) { return a.x * b.x + a.y * b.y + a.z * b.z; }
inline Vec3 cross(const Vec3& a, const Vec3& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}
inline scalar mag(const Vec3& a) { return std::sqrt(dot(a, a)); }
inline scalar magSqr(const Vec3& a) { return dot(a, a); }

// 3x3 tensör (gradyan: satır i = ∇(bileşen i)) ve simetrik ters alma
struct Tensor {
    Vec3 r[3];
    Vec3 operator*(const Vec3& v) const { return {dot(r[0], v), dot(r[1], v), dot(r[2], v)}; }
};

struct Sym3 {  // simetrik 3x3: xx xy xz yy yz zz
    scalar xx = 0, xy = 0, xz = 0, yy = 0, yz = 0, zz = 0;
    void addOuter(const Vec3& d, scalar w) {
        xx += w * d.x * d.x; xy += w * d.x * d.y; xz += w * d.x * d.z;
        yy += w * d.y * d.y; yz += w * d.y * d.z; zz += w * d.z * d.z;
    }
    scalar det() const {
        return xx * (yy * zz - yz * yz) - xy * (xy * zz - yz * xz) + xz * (xy * yz - yy * xz);
    }
    // ters (simetrik); tekil ise false
    bool inverse(Sym3& o) const {
        scalar d = det();
        scalar scale = std::fabs(xx) + std::fabs(yy) + std::fabs(zz);
        if (std::fabs(d) <= 1e-14 * scale * scale * scale + VSMALL) return false;
        scalar id = 1.0 / d;
        o.xx = (yy * zz - yz * yz) * id;
        o.xy = (xz * yz - xy * zz) * id;
        o.xz = (xy * yz - xz * yy) * id;
        o.yy = (xx * zz - xz * xz) * id;
        o.yz = (xy * xz - xx * yz) * id;
        o.zz = (xx * yy - xy * xy) * id;
        return true;
    }
    Vec3 operator*(const Vec3& v) const {
        return {xx * v.x + xy * v.y + xz * v.z, xy * v.x + yy * v.y + yz * v.z, xz * v.x + yz * v.y + zz * v.z};
    }
};

class Error : public std::runtime_error {
public:
    using std::runtime_error::runtime_error;
};

}  // namespace oscar

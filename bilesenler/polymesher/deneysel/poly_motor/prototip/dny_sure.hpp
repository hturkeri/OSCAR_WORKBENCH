// dny_sure.hpp - deneysel bolum zamanlayicisi: "[DENEY] sure <ad> <s>"
#ifndef DNY_SURE_HPP
#define DNY_SURE_HPP
#include <chrono>
#include <cstdio>
namespace dny
{
struct Sure
{
    const char* ad; std::chrono::steady_clock::time_point t = std::chrono::steady_clock::now();
    explicit Sure(const char* a) : ad(a) {}
    ~Sure() { std::printf("[DENEY] sure %-28s %.3f s\n", ad, std::chrono::duration<double>(std::chrono::steady_clock::now() - t).count()); }
};
}
#endif

// OSCAR Private — döngü katmanı (forRange).
//
// Hücre ve yüz döngüleri bu katmandan geçer; böylece ileride döngü gövdesi değiştirilmeden iş parçacığı havuzuna
// (İP-8t), C++17 paralel algoritmalarına (stdpar) ya da GPU çekirdeğine taşınabilir.
//
// SÖZLEŞME (GPU'ya hazır olmanın koşulu):
//   * fn(i) yalnız i'ye ait çıktıya yazar (ör. out[i], M.upper[f]); başka bir indisin çıktısına "+=" yapmaz.
//     Birden çok yüzün aynı hücreye katkısı gerekiyorsa "yüz-hesapla, hücre-topla" yapılır: önce yüz döngüsü yüz başına
//     katkıyı diziye yazar, sonra hücre döngüsü hücrenin yüzlerini CellFaceAddressing (CSR) sırasıyla toplar.
//     Atomik işlem yoktur; toplama sırası sabit olduğundan sonuç iş parçacığı / rank sayısından bağımsız BİT AYNIDIR.
//   * fn içinde indirgeme (toplam, en büyük) yapılmaz; gerekiyorsa çağıran ayrı yapar.
//   * pool == nullptr ya da tek iş parçacığı ya da küçük n: seri (sıra 0..n-1). Aksi halde [begin, end) aralığı
//     iş parçacıklarına sabit dilimlerle bölünür (ThreadPool::block); sözleşme gereği sonuç bit düzeyinde aynıdır.
#pragma once

#include "core/core.hpp"
#include "core/ThreadPool.hpp"

namespace oscar {

// Bu boyutun altındaki döngüler havuza verilmez (eşitleme maliyeti işten büyük olur). Sonucu etkilemez.
constexpr label kForRangeMinParallel = 4096;

// fn(i), i = begin..end-1 (ör. bir yamanın yüzleri)
template <class Fn>
inline void forRange(label begin, label end, Fn&& fn, ThreadPool* pool = nullptr) {
    const label n = end - begin;
    if (!pool || pool->size() == 1 || n < kForRangeMinParallel) {
        for (label i = begin; i < end; ++i) fn(i);
        return;
    }
    pool->run([&](int tid) {
        label b, e;
        ThreadPool::block(n, pool->size(), tid, b, e);
        for (label i = begin + b; i < begin + e; ++i) fn(i);
    });
}

// fn(i), i = 0..n-1
template <class Fn>
inline void forRange(label n, Fn&& fn, ThreadPool* pool = nullptr) {
    forRange(label(0), n, std::forward<Fn>(fn), pool);
}

}  // namespace oscar

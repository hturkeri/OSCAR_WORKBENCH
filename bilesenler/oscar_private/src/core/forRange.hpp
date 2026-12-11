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
//   * Şimdilik seri çalışır (sıra 0..n-1); havuz verildiğinde bloklara bölünecek.
#pragma once

#include "core.hpp"

namespace oscar {

class ThreadPool;   // ileride (İP-8t): forRange bu havuza bağlanacak

// fn(i), i = 0..n-1
template <class Fn>
inline void forRange(label n, Fn&& fn, ThreadPool* pool = nullptr) {
    (void)pool;
    for (label i = 0; i < n; ++i) fn(i);
}

// fn(i), i = begin..end-1 (ör. bir yamanın yüzleri)
template <class Fn>
inline void forRange(label begin, label end, Fn&& fn, ThreadPool* pool = nullptr) {
    (void)pool;
    for (label i = begin; i < end; ++i) fn(i);
}

}  // namespace oscar

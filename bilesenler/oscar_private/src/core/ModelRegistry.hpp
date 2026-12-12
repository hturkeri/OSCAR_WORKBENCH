// OSCAR Private — adla kayıtlı model fabrikası (ModelRegistry).
//
// Amaç: yeni bir model (sınır koşulu, türbülans modeli, ...) eklemek için çözücü koduna DOKUNMAMAK. Model kendi .cpp
// dosyasında tanımlanır ve dosyanın sonunda tek satırla adını kaydeder:
//
//     OSCAR_REGISTER_MODEL(BoundaryCondition<scalar>, MyWallTemperature, "myWallTemperature");
//
// Çözücü modeli adıyla kurar:
//
//     auto bc = ModelRegistry<BoundaryCondition<scalar>>::create("myWallTemperature", patch, spec);
//
// Ayrıntılı rehber: docs/MODEL_EKLEME.md.
//
// Kayıt tablosu işlev içi statik nesnedir: statik kurulum sırasından bağımsızdır (kayıt, başka bir çeviri biriminin
// statik nesnesinden de güvenle yapılır). Aynı ad iki kez kaydedilirse program açılışta durur (sessiz ezme yok).
#pragma once

#include <cstdio>
#include <cstdlib>
#include <functional>
#include <map>
#include <memory>
#include <string>
#include <utility>
#include <vector>

#include "core/core.hpp"

namespace oscar {

// Base: modellerin taban sınıfı. Base::Args: kurucu bağımsız değişkenleri (taban sınıf "using Args = ..." ile verir;
// bkz. ModelArgs). Fabrika imzası: std::unique_ptr<Base>(Args...).
template <class Base, class... Args>
class ModelRegistryT {
public:
    using Factory = std::function<std::unique_ptr<Base>(Args...)>;

    // ad -> fabrika tablosu (ad sırasıyla; listeleme kararlı)
    static std::map<std::string, Factory>& table() {
        static std::map<std::string, Factory> t;
        return t;
    }

    // Kayıt (OSCAR_REGISTER_MODEL kullanır). Aynı ad iki kez kaydedilirse açılışta durur.
    static bool add(const std::string& name, Factory f) {
        if (!table().emplace(name, std::move(f)).second) {
            std::fprintf(stderr, "ModelRegistry: '%s' adı iki kez kaydedildi\n", name.c_str());
            std::abort();
        }
        return true;
    }

    static bool has(const std::string& name) { return table().count(name) != 0; }

    // Kayıtlı adlar (alfabetik)
    static std::vector<std::string> names() {
        std::vector<std::string> v;
        for (const auto& kv : table()) v.push_back(kv.first);
        return v;
    }

    // Adla kur; bilinmeyen ad -> Error (kayıtlı adlar iletide listelenir)
    static std::unique_ptr<Base> create(const std::string& name, Args... args) {
        auto it = table().find(name);
        if (it == table().end()) {
            std::string list;
            for (const auto& n : names()) list += (list.empty() ? "" : ", ") + n;
            throw Error(std::string(Base::kindName()) + " '" + name + "' bilinmiyor. Kayıtlı olanlar: " + list);
        }
        return it->second(std::forward<Args>(args)...);
    }
};

// Base::Args bir std::tuple<...> değil, ModelArgs<...> etiketidir; ModelRegistry<Base> bunu açar.
template <class... A>
struct ModelArgs {};

template <class Base, class ArgsTag = typename Base::Args>
struct ModelRegistrySelect;
template <class Base, class... A>
struct ModelRegistrySelect<Base, ModelArgs<A...>> {
    using type = ModelRegistryT<Base, A...>;
};

template <class Base>
using ModelRegistry = typename ModelRegistrySelect<Base>::type;

}  // namespace oscar

// Bir modeli adıyla kaydeder. Model .cpp dosyasının sonunda, oscar ad alanı içinde kullanılır.
// Derived'in kurucusu Base::Args ile aynı bağımsız değişkenleri almalıdır.
#define OSCAR_REGISTER_MODEL_CAT2(a, b) a##b
#define OSCAR_REGISTER_MODEL_CAT(a, b) OSCAR_REGISTER_MODEL_CAT2(a, b)
#define OSCAR_REGISTER_MODEL(Base, Derived, name)                                                              \
    namespace {                                                                                                \
    const bool OSCAR_REGISTER_MODEL_CAT(oscarModelRegistered_, __LINE__) =                                     \
        ::oscar::ModelRegistry<Base>::add(name, [](auto&&... a) -> std::unique_ptr<Base> {                     \
            return std::make_unique<Derived>(std::forward<decltype(a)>(a)...);                                 \
        });                                                                                                    \
    }

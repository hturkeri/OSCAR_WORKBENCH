// OSCAR Private — küçük, bağımlılıksız JSON okuyucu/yazıcı (vaka dosyası ve özet çıktısı için).
#pragma once

#include <map>
#include <memory>
#include <string>
#include <vector>

#include "core/core.hpp"

namespace oscar {

class Json {
public:
    enum class Type { Null, Bool, Number, String, Array, Object };

    Json() = default;
    Json(std::nullptr_t) {}
    Json(bool b) : type_(Type::Bool), b_(b) {}
    Json(int v) : type_(Type::Number), n_(v) {}
    Json(long v) : type_(Type::Number), n_(static_cast<double>(v)) {}
    Json(long long v) : type_(Type::Number), n_(static_cast<double>(v)) {}
    Json(double v) : type_(Type::Number), n_(v) {}
    Json(const char* s) : type_(Type::String), s_(s) {}
    Json(std::string s) : type_(Type::String), s_(std::move(s)) {}
    Json(const Vec3& v) : type_(Type::Array) { a_ = {Json(v.x), Json(v.y), Json(v.z)}; }

    static Json array() { Json j; j.type_ = Type::Array; return j; }
    static Json object() { Json j; j.type_ = Type::Object; return j; }
    static Json parse(const std::string& text);
    static Json parseFile(const std::string& path);

    Type type() const { return type_; }
    bool isNull() const { return type_ == Type::Null; }
    bool isObject() const { return type_ == Type::Object; }
    bool isArray() const { return type_ == Type::Array; }
    bool isNumber() const { return type_ == Type::Number; }
    bool isString() const { return type_ == Type::String; }
    bool isBool() const { return type_ == Type::Bool; }

    // erişim (yoksa varsayılan)
    bool has(const std::string& k) const { return type_ == Type::Object && o_.count(k) && !o_.at(k).isNull(); }
    const Json& operator[](const std::string& k) const;
    const Json& operator[](size_t i) const { return a_.at(i); }
    Json& set(const std::string& k, Json v) { type_ = Type::Object; o_[k] = std::move(v); return o_[k]; }
    Json& push(Json v) { type_ = Type::Array; a_.push_back(std::move(v)); return a_.back(); }
    size_t size() const { return type_ == Type::Array ? a_.size() : (type_ == Type::Object ? o_.size() : 0); }
    const std::map<std::string, Json>& items() const { return o_; }
    const std::vector<Json>& elements() const { return a_; }

    double num(double dflt = 0.0) const;
    bool boolean(bool dflt = false) const;
    std::string str(const std::string& dflt = "") const;
    Vec3 vec(const Vec3& dflt = Vec3()) const;

    double num(const std::string& k, double dflt) const { return has(k) ? (*this)[k].num(dflt) : dflt; }
    bool boolean(const std::string& k, bool dflt) const { return has(k) ? (*this)[k].boolean(dflt) : dflt; }
    std::string str(const std::string& k, const std::string& dflt) const { return has(k) ? (*this)[k].str(dflt) : dflt; }
    Vec3 vec(const std::string& k, const Vec3& dflt) const { return has(k) ? (*this)[k].vec(dflt) : dflt; }

    std::string dump(int indent = 1) const;

private:
    void dumpTo(std::string& out, int indent, int level) const;
    Type type_ = Type::Null;
    bool b_ = false;
    double n_ = 0;
    std::string s_;
    std::vector<Json> a_;
    std::map<std::string, Json> o_;
};

}  // namespace oscar

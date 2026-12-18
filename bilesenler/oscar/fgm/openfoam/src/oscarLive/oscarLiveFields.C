// SPDX-License-Identifier: GPL-3.0-or-later
#include "oscarLiveFields.H"
#include "addToRunTimeSelectionTable.H"
#include "interpolation.H"
#include "IStringStream.H"
#include "PstreamReduceOps.H"
#include "Time.H"
#include "OSspecific.H"
#include <sstream>
#include <vector>

namespace Foam
{
namespace functionObjects
{
    defineTypeNameAndDebug(oscarLiveFields, 0);
    addToRunTimeSelectionTable(functionObject, oscarLiveFields, dictionary);
}
}

namespace
{
//- FatalError / FatalIOError çözücüyü bitirmesin: istisnaya çevir, çıkışta eski hâle dön
struct ThrowGuard
{
    bool err_, io_;
    ThrowGuard()
    :
        err_(Foam::FatalError.throwExceptions(true)),
        io_(Foam::FatalIOError.throwExceptions(true))
    {}
    ~ThrowGuard()
    {
        Foam::FatalError.throwExceptions(err_);
        Foam::FatalIOError.throwExceptions(io_);
    }
};

//- Yerel bir adımı çalıştır; hata olursa mesajı döndür (istisna dışarı çıkmaz)
template<class F> bool guarded(std::string& why, F&& body)
{
    try
    {
        body();
        return true;
    }
    catch (const Foam::error& e)
    {
        why = e.message();
    }
    catch (const std::exception& e)
    {
        why = e.what();
    }
    catch (...)
    {
        why = "bilinmeyen hata";
    }
    return false;
}
}


// * * * * * * * * * * * * * * * Yapılandırma  * * * * * * * * * * * * * * * //

void Foam::functionObjects::oscarLiveFields::applyConfig(const dictionary& dict)
{
    label n = interval_;
    if (dict.readIfPresent("interval", n))
    {
        interval_ = max(label(1), n);
    }
    if (dict.found("fields"))
    {
        dict.readEntry("fields", fieldNames_);
        rebuild_ = true;
    }
    if (dict.found("surfaces"))
    {
        surfacesDict_ = dict.subDict("surfaces");
        rebuild_ = true;
    }
    bool now = false;
    if (dict.readIfPresent("publishNow", now) && now)
    {
        publishNow_ = true;
    }
}


void Foam::functionObjects::oscarLiveFields::status(const std::string& text)
{
    if (!Pstream::master() || !ctl_.valid())
    {
        return;
    }
    const std::size_t n = std::min(text.size(), OscarLive::ctlStatusMax);
    std::memcpy(ctl_.data() + OscarLive::ctlStatusOffset, text.data(), n);
    ctl_.put<std::uint32_t>(80, std::uint32_t(n));
}


void Foam::functionObjects::oscarLiveFields::disable(const std::string& why)
{
    enabled_ = false;
    Warning
        << "oscarLiveFields '" << name() << "': canli yayin kapatildi: "
        << why.c_str() << nl << "    Cozucu etkilenmez." << endl;
    status("HATA: " + why);
    surfaces_.clear();
    slots_.clear();
    data_.close();
    if (Pstream::master() && ctl_.valid())
    {
        ctl_.store64(48, 0);
    }
}


void Foam::functionObjects::oscarLiveFields::initControl()
{
    runId_ = Pstream::master() ? label(Foam::pid()) : 0;
    reduce(runId_, maxOp<label>());

    bool ok = true;
    if (Pstream::master())
    {
        ok = ctl_.create(OscarLive::ctlName(token_), OscarLive::ctlSize);
        if (ok)
        {
            // Önceki koşudan kalan istek yok sayılır: sıra korunur, onay ona eşitlenir
            ackSeq_ = ctl_.load64(24);
            std::memset(ctl_.data(), 0, OscarLive::ctlSize);
            std::memcpy(ctl_.data(), "OSCLCTL1", 8);
            ctl_.put<std::uint32_t>(8, 1);
            ctl_.put<std::uint32_t>(12, std::uint32_t(Pstream::nProcs()));
            ctl_.put<std::uint32_t>(16, std::uint32_t(runId_));
            ctl_.put<std::uint32_t>(84, std::uint32_t(interval_));
            ctl_.store64(24, ackSeq_);
            ctl_.store64(40, ackSeq_);
            ctl_.put<std::uint32_t>(20, 1);
        }
    }
    reduce(ok, andOp<bool>());
    if (!ok)
    {
        disable("paylasimli bellek kontrol blogu olusturulamadi");
        return;
    }
    Info<< "oscarLiveFields '" << name() << "': canli alan kanali "
        << OscarLive::ctlName(token_).c_str() << " (aralik " << interval_ << ")" << endl;
}


void Foam::functionObjects::oscarLiveFields::pollRequest()
{
    Foam::string text;
    std::uint64_t seq = 0;
    if (Pstream::master() && ctl_.valid())
    {
        seq = ctl_.load64(24);
        if (seq != ackSeq_)
        {
            const std::size_t n = std::min<std::size_t>(ctl_.get<std::uint32_t>(32), OscarLive::ctlRequestMax);
            text = std::string(ctl_.data() + OscarLive::ctlRequestOffset, n);
            if (ctl_.load64(24) != seq)
            {
                text.clear();        // yazılırken yakalandı: sonraki adımda yeniden
            }
        }
    }
    label pending = text.empty() ? 0 : 1;
    reduce(pending, maxOp<label>());
    if (!pending)
    {
        return;
    }
    Pstream::scatter(text);

    // Aynı metin her işlemcide aynı sonucu verir; yine de sonucu ortakla
    dictionary req;
    std::string why;
    bool ok = guarded(why, [&]
    {
        IStringStream is(text);
        req = dictionary(is);
    });
    reduce(ok, andOp<bool>());
    if (ok)
    {
        applyConfig(req);
    }
    if (Pstream::master())
    {
        ackSeq_ = seq;
        ctl_.put<std::uint32_t>(84, std::uint32_t(interval_));
        status(ok ? std::string() : "HATA: istek okunamadi: " + why);
        ctl_.store64(40, seq);
    }
}


// * * * * * * * * * * * * * * * * Nesil kurma * * * * * * * * * * * * * * * //

template<class Type>
bool Foam::functionObjects::oscarLiveFields::haveField(const word& fieldName) const
{
    return mesh_.foundObject<GeometricField<Type, fvPatchField, volMesh>>(fieldName);
}


bool Foam::functionObjects::oscarLiveFields::buildGeneration()
{
    rebuild_ = false;
    surfaces_.clear();
    slots_.clear();

    // 1) Yüzeyler (işlemciye yerel)
    std::string why;
    bool ok = guarded(why, [&]
    {
        for (const entry& e : surfacesDict_)
        {
            if (!e.isDict())
            {
                continue;
            }
            dictionary d(e.dict());
            // Kısa yazım: type plane; point (..); normal (..);
            if (d.found("point") && d.found("normal") && !d.found("planeType"))
            {
                dictionary pn;
                pn.add("point", d.get<point>("point"));
                pn.add("normal", d.get<vector>("normal"));
                d.add("planeType", word("pointAndNormal"));
                d.add("pointAndNormalDict", pn);
                if (!d.found("triangulate"))
                {
                    d.add("triangulate", false);
                }
            }
            surfaces_.append(sampledSurface::New(e.keyword(), mesh_, d).ptr());
        }
        forAll(surfaces_, i)
        {
            surfaces_[i].update();
        }
    });
    reduce(ok, andOp<bool>());
    if (!ok)
    {
        // Hatalı yüzey tanımı: yayın yeni geçerli istek gelene dek bekler
        surfaces_.clear();
        data_.close();
        if (Pstream::master())
        {
            Warning<< "oscarLiveFields '" << name() << "': yuzey kurulamadi: " << why.c_str() << endl;
            status("HATA: yuzey kurulamadi: " + why);
            ctl_.store64(48, 0);
        }
        return false;
    }

    // 2) Yerleşim ve dizin
    std::size_t rel = 0;
    std::ostringstream js;
    js << "{\"surfaces\":[";
    forAll(surfaces_, si)
    {
        const sampledSurface& s = surfaces_[si];
        const label nPoints = s.points().size();
        const label nFaces = s.faces().size();
        label nFaceInts = 0;
        for (const face& f : s.faces())
        {
            nFaceInts += 1 + f.size();
        }
        const std::size_t pointsOff = rel;
        rel += OscarLive::align8(std::size_t(nPoints)*12);
        const std::size_t facesOff = rel;
        rel += OscarLive::align8(std::size_t(nFaceInts)*4);

        js  << (si ? "," : "") << "{\"name\":\"" << s.name() << "\",\"nPoints\":" << nPoints
            << ",\"nFaces\":" << nFaces << ",\"nFaceInts\":" << nFaceInts
            << ",\"points\":" << pointsOff << ",\"faces\":" << facesOff << ",\"fields\":[";
        bool firstField = true;
        for (const word& fieldName : fieldNames_)
        {
            direction nComp = 0;
            if (haveField<scalar>(fieldName)) nComp = 1;
            else if (haveField<vector>(fieldName)) nComp = 3;
            else continue;

            Slot slot;
            slot.surface = si;
            slot.field = fieldName;
            slot.nComp = nComp;
            slot.offset = rel;
            slot.size = nFaces;
            slots_.append(slot);
            js  << (firstField ? "" : ",") << "{\"name\":\"" << fieldName << "\",\"nComp\":" << int(nComp)
                << ",\"offset\":" << rel << "}";
            firstField = false;
            rel += OscarLive::align8(std::size_t(nFaces)*nComp*4);
        }
        js << "]}";
    }
    js << "]}";
    const std::string dir = js.str();
    const std::size_t base = OscarLive::align8(OscarLive::dataHeaderSize + dir.size());
    const std::size_t total = base + rel;

    // 3) Veri bloğu ve geometri
    ++gen_;
    ok = data_.create(OscarLive::dataName(token_, unsigned(runId_), Pstream::myProcNo(), gen_), total);
    if (ok)
    {
        std::memset(data_.data(), 0, OscarLive::dataHeaderSize);
        std::memcpy(data_.data(), "OSCLDAT1", 8);
        data_.put<std::uint32_t>(8, 1);
        data_.put<std::uint32_t>(12, std::uint32_t(Pstream::myProcNo()));
        data_.put<std::uint64_t>(16, gen_);
        data_.put<std::uint64_t>(24, total);
        data_.put<std::uint64_t>(56, OscarLive::dataHeaderSize);
        data_.put<std::uint64_t>(64, dir.size());
        data_.put<std::uint64_t>(72, base);
        std::memcpy(data_.data() + OscarLive::dataHeaderSize, dir.data(), dir.size());

        std::size_t off = base;
        forAll(surfaces_, si)
        {
            const sampledSurface& s = surfaces_[si];
            std::vector<float> xyz;
            xyz.reserve(3*s.points().size());
            for (const point& p : s.points())
            {
                xyz.push_back(float(p.x()));
                xyz.push_back(float(p.y()));
                xyz.push_back(float(p.z()));
            }
            if (!xyz.empty()) std::memcpy(data_.data() + off, xyz.data(), 4*xyz.size());
            off += OscarLive::align8(4*xyz.size());

            std::vector<std::int32_t> conn;
            for (const face& f : s.faces())
            {
                conn.push_back(std::int32_t(f.size()));
                for (const label p : f) conn.push_back(std::int32_t(p));
            }
            if (!conn.empty()) std::memcpy(data_.data() + off, conn.data(), 4*conn.size());
            off += OscarLive::align8(4*conn.size());

            forAll(slots_, k)
            {
                if (slots_[k].surface == si)
                {
                    off += OscarLive::align8(std::size_t(slots_[k].size)*slots_[k].nComp*4);
                }
            }
        }
    }
    reduce(ok, andOp<bool>());
    if (!ok)
    {
        disable("veri blogu olusturulamadi");
        return false;
    }
    if (Pstream::master())
    {
        status(std::string());
    }
    return true;
}


// * * * * * * * * * * * * * * * * * Yayın * * * * * * * * * * * * * * * * * //

template<class Type>
bool Foam::functionObjects::oscarLiveFields::sampleInto(const Slot& slot)
{
    typedef GeometricField<Type, fvPatchField, volMesh> VolField;
    if (!mesh_.foundObject<VolField>(slot.field))
    {
        return false;
    }
    const VolField& fld = mesh_.lookupObject<VolField>(slot.field);
    autoPtr<interpolation<Type>> interp(interpolation<Type>::New("cell", fld));
    tmp<Field<Type>> tvals = surfaces_[slot.surface].sample(interp());
    const Field<Type>& vals = tvals();
    if (vals.size() != slot.size)
    {
        return false;
    }
    const direction nComp = pTraits<Type>::nComponents;
    std::vector<float> buf(std::size_t(vals.size())*nComp);
    std::size_t k = 0;
    forAll(vals, i)
    {
        for (direction c = 0; c < nComp; ++c)
        {
            buf[k++] = float(component(vals[i], c));
        }
    }
    if (!buf.empty())
    {
        std::memcpy(data_.data() + data_.get<std::uint64_t>(72) + slot.offset, buf.data(), 4*buf.size());
    }
    return true;
}


void Foam::functionObjects::oscarLiveFields::publish()
{
    const std::uint64_t seq = data_.load64(32);
    data_.store64(32, seq + 1);                 // tek: yazılıyor
    std::string why;
    bool ok = true;
    const bool ran = guarded(why, [&]
    {
        forAll(slots_, k)
        {
            const Slot& slot = slots_[k];
            ok = (slot.nComp == 1 ? sampleInto<scalar>(slot) : sampleInto<vector>(slot)) && ok;
        }
    });
    data_.put<std::int64_t>(40, std::int64_t(time_.timeIndex()));
    data_.put<double>(48, double(time_.value()));
    data_.store64(32, seq + 2);                 // çift: tutarlı

    ok = ok && ran;
    reduce(ok, andOp<bool>());
    if (!ok)
    {
        rebuild_ = true;                        // ağ / alan değişti: sonraki adımda yeniden kur
        return;
    }
    if (Pstream::master())
    {
        ++publishCount_;
        ctl_.put<std::int64_t>(64, std::int64_t(time_.timeIndex()));
        ctl_.put<double>(72, double(time_.value()));
        ctl_.store64(56, publishCount_);
        ctl_.store64(48, gen_);
    }
}


// * * * * * * * * * * * * * * * * Kurucular * * * * * * * * * * * * * * * * //

Foam::functionObjects::oscarLiveFields::oscarLiveFields
(
    const word& name,
    const Time& runTime,
    const dictionary& dict
)
:
    fvMeshFunctionObject(name, runTime, dict),
    token_("oscar"),
    interval_(100),
    fieldNames_(),
    surfacesDict_(),
    enabled_(true),
    rebuild_(true),
    publishNow_(false),
    first_(true),
    runId_(0),
    gen_(0),
    ackSeq_(0),
    publishCount_(0)
{
    read(dict);
    initControl();
}


Foam::functionObjects::oscarLiveFields::~oscarLiveFields()
{
    if (Pstream::master() && ctl_.valid())
    {
        ctl_.put<std::uint32_t>(20, 2);
    }
}


// * * * * * * * * * * * * * * * Üye fonksiyonlar  * * * * * * * * * * * * * //

bool Foam::functionObjects::oscarLiveFields::read(const dictionary& dict)
{
    fvMeshFunctionObject::read(dict);
    dict.readIfPresent("token", token_);
    applyConfig(dict);
    return true;
}


bool Foam::functionObjects::oscarLiveFields::execute()
{
    if (!enabled_)
    {
        return true;
    }
    ThrowGuard guard;
    pollRequest();

    const bool due =
        first_ || publishNow_ || rebuild_ || (time_.timeIndex() % interval_ == 0);
    if (!due)
    {
        return true;
    }
    if ((rebuild_ || !data_.valid()) && !buildGeneration())
    {
        first_ = false;
        publishNow_ = false;
        return true;
    }
    publish();
    first_ = false;
    publishNow_ = false;
    return true;
}


bool Foam::functionObjects::oscarLiveFields::write()
{
    return true;
}


bool Foam::functionObjects::oscarLiveFields::end()
{
    if (enabled_)
    {
        publishNow_ = true;
        execute();
    }
    if (Pstream::master() && ctl_.valid())
    {
        ctl_.put<std::uint32_t>(20, 2);
    }
    return true;
}

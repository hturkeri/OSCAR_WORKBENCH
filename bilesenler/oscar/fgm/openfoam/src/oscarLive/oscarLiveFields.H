// SPDX-License-Identifier: GPL-3.0-or-later
/*
Class
    Foam::functionObjects::oscarLiveFields

Description
    Seçilen alanları seçilen yüzeylerde (kesit düzlemi, sınır yüzeyi ya da
    herhangi bir sampledSurface) çözücünün belleğinden örnekler ve
    adlandırılmış paylaşımlı belleğe kopyalar. Diske hiçbir şey yazmaz,
    çözücüyü bekletmez. MiHAD CFD (FoamStudio) grafiği bu bellekten okur.

    Çözücü kaynağı değişmez: controlDict içinden yüklenir, bu yüzden stok
    OpenFOAM çözücüleri ve bütün FGM çözücüleri ile çalışır.

Usage
    \verbatim
    oscarLive
    {
        type            oscarLiveFields;
        libs            (oscarLive);
        token           a1b2c3;          // GUI ile ortak ad
        interval        100;             // zaman adımı / iterasyon
        fields          (U p T);
        surfaces
        {
            kesit { type plane; point (0 0 0); normal (0 0 1); }
            duvar { type patch; patches (wall); }
        }
    }
    \endverbatim

    Koşu sırasında GUI kontrol bloğuna aynı sözdiziminde istek yazarak
    interval / fields / surfaces değerlerini değiştirebilir ("publishNow true"
    bir sonraki adımda yayın ister).

    Hata olursa (bellek açılamadı, yüzey kurulamadı ...) uyarı verir ve
    yayını kapatır; çözücü etkilenmez.
*/
#ifndef functionObjects_oscarLiveFields_H
#define functionObjects_oscarLiveFields_H

#include "fvMeshFunctionObject.H"
#include "sampledSurface.H"
#include "volFields.H"
#include "PtrList.H"
#include "oscarLiveShm.H"

namespace Foam
{
namespace functionObjects
{

class oscarLiveFields
:
    public fvMeshFunctionObject
{
    // Yapılandırma
    word token_;
    label interval_;
    wordList fieldNames_;
    dictionary surfacesDict_;

    // Durum
    bool enabled_;
    bool rebuild_;
    bool publishNow_;
    bool first_;
    label runId_;
    std::uint64_t gen_;
    std::uint64_t ackSeq_;
    std::uint64_t publishCount_;

    OscarLive::Segment ctl_;      // yalnız ana işlemde
    OscarLive::Segment data_;     // her işlemcide

    PtrList<sampledSurface> surfaces_;

    //- Yayın yerleşimi: (yüzey, alan) -> veri ofseti
    struct Slot
    {
        label surface;
        word field;
        direction nComp;
        std::size_t offset;
        label size;
    };
    DynamicList<Slot> slots_;


    // Özel üye fonksiyonlar

        void applyConfig(const dictionary& dict);
        void initControl();
        void status(const std::string& text);
        void disable(const std::string& why);

        //- GUI isteğini oku (ana işlem) ve bütün işlemcilere uygula
        void pollRequest();

        //- Yüzeyleri kur, veri bloğunu oluştur, geometriyi yaz
        bool buildGeneration();

        //- Alanları örnekle ve belleğe kopyala
        void publish();

        template<class Type> bool sampleInto(const Slot& slot);
        template<class Type> bool haveField(const word& name) const;

        oscarLiveFields(const oscarLiveFields&) = delete;
        void operator=(const oscarLiveFields&) = delete;

public:

    TypeName("oscarLiveFields");

    oscarLiveFields(const word& name, const Time& runTime, const dictionary& dict);

    virtual ~oscarLiveFields();

    virtual bool read(const dictionary& dict);
    virtual bool execute();
    virtual bool write();
    virtual bool end();
};

} // namespace functionObjects
} // namespace Foam

#endif

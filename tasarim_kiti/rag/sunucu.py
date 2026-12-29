"""RAG MCP sunucusu: opencode ajanlarına 'bilgi_ara' ve 'belge_oku' araçlarını verir.

    python sunucu.py --dizin <bilgi_dizini>

'mcp' paketi gerekir (kur.bat kurar). Araç adları opencode'da 'rag_bilgi_ara', 'rag_ornek_ara' ve 'rag_belge_oku' olur.
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import indeks  # noqa: E402
import ornek  # noqa: E402
import ornek_fts  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--dizin", required=True)
ap.add_argument("--ornek_dizin", default=None, help="ornek_<mimari>.sqlite dosyalarının klasörü (tasarım kiti bankası)")
_A = ap.parse_args()
DIZIN = Path(_A.dizin).resolve()
FTS = Path(_A.ornek_dizin).resolve() if _A.ornek_dizin else None

ARACLAR = {
    "bilgi_ara": {
        "description": "Kitin bilgi tabanında (skill'ler, yöntem belgeleri, araç kataloğu, AeroJET hesap/yorum notları) "
                       "arama yapar; en ilgili parçaları kaynak dosya yoluyla döndürür. Cevapta kaynağı belirt.",
        "inputSchema": {"type": "object", "properties": {"sorgu": {"type": "string"},
                                                         "k": {"type": "integer", "description": "sonuç sayısı (5)"}},
                        "required": ["sorgu"]}},
    "ornek_ara": {
        "description": "Çözülmüş örnek bankasında (AeroJET, turbofan, turboşaft; milyonlarca örnek) bu isteğe en benzer örnekleri "
                       "bulur: hangi araç(lar) hangi argüman adlarıyla çağrıldı, eksik girdide ne soruldu, onay ne zaman "
                       "istendi, sonuç nasıl yorumlandı. İşe başlamadan önce çağır. Örneklerdeki sayıları KOPYALAMA; "
                       "yalnız yolu ve argüman adlarını örnek al.",
        "inputSchema": {"type": "object", "properties": {
            "sorgu": {"type": "string", "description": "öğrencinin isteği (olduğu gibi)"},
            "k": {"type": "integer", "description": "örnek sayısı (3)"},
            "mimari": {"type": "string", "enum": ["aerojet", "turbofan", "turbosaft"],
                       "description": "isteğin mimarisi; verilirse yalnız o mimarinin bankası aranır (önerilir)"},
            "grup": {"type": "string", "description": "isteğe bağlı: tasarim, analiz, cad, degisiklik, kok-neden, yonlendirme"},
            "tur": {"type": "string", "description": "isteğe bağlı: arac, zincir, kok_neden, degisiklik, konsey_kart, "
                                                     "konsey_sentez, eksik_veri, onay, yonlendirme, kapsam, kural"},
            "gorev": {"type": "string", "description": "eski AeroJET bankası görev süzgeci (ör. far, aj_liner, kit_askida)"}},
            "required": ["sorgu"]}},
    "belge_oku": {
        "description": "Bilgi tabanındaki bir belgeyi (bilgi_ara'nın verdiği yol) okur.",
        "inputSchema": {"type": "object", "properties": {"yol": {"type": "string"},
                                                         "bas": {"type": "integer", "description": "ilk satır (1)"},
                                                         "satir": {"type": "integer", "description": "satır sayısı (200)"}},
                        "required": ["yol"]}},
}


def calistir(ad: str, arg: dict):
    if ad == "bilgi_ara":
        return {"sonuclar": indeks.ara(DIZIN, arg["sorgu"], int(arg.get("k", 5)))}
    if ad == "ornek_ara":
        if FTS and ornek_fts.sayim(FTS) and not arg.get("gorev"):
            return ornek_fts.ara(FTS, arg["sorgu"], int(arg.get("k", 3)), arg.get("mimari") or None,
                                 arg.get("grup") or None, arg.get("tur") or None)
        if not (DIZIN / ornek.DIZIN).exists():
            return {"hata": "örnek bankası kurulmamış (kur.py --veri <veri10 klasörü>)"}
        return ornek.ara(DIZIN, arg["sorgu"], int(arg.get("k", 3)), arg.get("gorev") or None)
    if ad == "belge_oku":
        yol = (DIZIN / arg["yol"]).resolve()
        if DIZIN not in yol.parents or not yol.is_file():
            return {"hata": "yol bilgi dizininin dışında ya da yok"}
        satirlar = yol.read_text(encoding="utf-8").splitlines()
        bas = max(1, int(arg.get("bas", 1)))
        n = int(arg.get("satir", 200))
        return {"yol": arg["yol"], "toplam_satir": len(satirlar), "metin": "\n".join(satirlar[bas - 1:bas - 1 + n])}
    return {"hata": f"bilinmeyen araç: {ad}"}


def main():
    import anyio
    from mcp import types
    from mcp.server.lowlevel import Server
    from mcp.server.stdio import stdio_server

    araclar = [types.Tool(name=a, description=t["description"], inputSchema=t["inputSchema"]) for a, t in ARACLAR.items()]

    def metin(sonuc):
        return [types.TextContent(type="text", text=json.dumps(sonuc, ensure_ascii=False))]

    try:  # mcp 2.x: işleyiciler kurucuya verilir
        async def listele(ctx, params):
            return types.ListToolsResult(tools=araclar)

        async def cagir(ctx, params):
            sonuc = calistir(params.name, params.arguments or {})
            return types.CallToolResult(content=metin(sonuc), isError="hata" in sonuc)

        sunucu = Server("rag", version="1.0", instructions="Yanma odası bilgi tabanı araması.",
                        on_list_tools=listele, on_call_tool=cagir)
    except TypeError:  # mcp 1.x: dekoratörler
        sunucu = Server("rag")

        @sunucu.list_tools()
        async def _listele():
            return araclar

        @sunucu.call_tool()
        async def _cagir(ad, arg):
            return metin(calistir(ad, arg or {}))

    async def kos():
        async with stdio_server() as (oku, yaz):
            await sunucu.run(oku, yaz, sunucu.create_initialization_options())

    anyio.run(kos)


if __name__ == "__main__":
    main()

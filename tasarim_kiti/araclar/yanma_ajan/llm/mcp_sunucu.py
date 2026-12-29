"""Öğrenci modeli için MCP sunucusu (stdio): yanma odası 1D hesap araçları + aerojet CFD inceleme araçları.

opencode bu sunucuyu `llm/opencode.json` üzerinden başlatır. Sayılar `combustor` paketinden ve aerojet
betiklerinden gelir; bu sunucu yalnız aktarır.

    .venv\\Scripts\\python.exe llm\\mcp_sunucu.py
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import anyio  # noqa: E402
from mcp import types  # noqa: E402
from mcp.server.lowlevel import Server  # noqa: E402
from mcp.server.stdio import stdio_server  # noqa: E402

import aerojet_araclar  # noqa: E402
import araclar  # noqa: E402

import argparse  # noqa: E402

import atolye_araclar  # noqa: E402
import cli_araci  # noqa: E402  (kit: python -m combustor komutları)

_ap = argparse.ArgumentParser()
_ap.add_argument("--set", choices=["hesap", "cfd", "atolye", "hepsi"], default="hepsi")
SET = _ap.parse_args().set
MODULLER = {"hesap": (araclar, cli_araci), "cfd": (aerojet_araclar,), "atolye": (atolye_araclar,),
            "hepsi": (araclar, cli_araci, aerojet_araclar, atolye_araclar)}[SET]
KAYIT = {}
for modul in MODULLER:
    for ad, (fn, sema) in modul.ARACLAR.items():
        KAYIT[ad] = (modul.calistir, sema["function"])


async def listele(ctx, params):
    return types.ListToolsResult(tools=[
        types.Tool(name=ad, description=s["description"], inputSchema=s["parameters"]) for ad, (_, s) in KAYIT.items()])


async def cagir(ctx, params):
    ad, arg = params.name, params.arguments or {}
    if ad not in KAYIT:
        sonuc = {"hata": f"bilinmeyen araç: {ad}"}
    else:
        sonuc = await anyio.to_thread.run_sync(lambda: KAYIT[ad][0](ad, arg))
    return types.CallToolResult(content=[types.TextContent(type="text", text=json.dumps(sonuc, ensure_ascii=False))],
                                isError="hata" in sonuc if isinstance(sonuc, dict) else False)


SUNUCU = Server(f"yanma-{SET}", version="0.1",
                instructions="Gaz türbini yanma odası hesapları ve aerojet CFD sonuçlarını inceleme araçları.",
                on_list_tools=listele, on_call_tool=cagir)


async def main():
    async with stdio_server() as (oku, yaz):
        await SUNUCU.run(oku, yaz, SUNUCU.create_initialization_options())


if __name__ == "__main__":
    anyio.run(main)

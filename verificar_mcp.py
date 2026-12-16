"""Teste de leitura do acervo publicado por stdio ou Streamable HTTP."""

import argparse
import asyncio
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamable_http_client


async def conferir(entrada, saida, remoto=False):
    async with ClientSession(entrada, saida) as cliente:
        await cliente.initialize()
        ferramentas = (await cliente.list_tools()).tools
        esperadas = {"consultar_cobertura", "listar_normas", "buscar_trecho", "ler_artigo"}
        esperadas.update(("listar_edicoes", "pesquisar_diario", "ler_pagina_diario"))
        assert {f.name for f in ferramentas} == esperadas
        assert all(f.annotations and f.annotations.readOnlyHint for f in ferramentas)

        async def chamar(nome, **args):
            resultado = await cliente.call_tool(nome, args)
            assert not resultado.isError and resultado.structuredContent, nome
            return resultado.structuredContent

        cobertura = await chamar("consultar_cobertura")
        print("Edição", cobertura["gerado"], "Blocos", cobertura["trechos"], flush=True)
        assert cobertura["catalogo_conferido"] and cobertura["trechos"] > 0
        fichas = (await chamar("listar_normas", tipo=9))["resultados"]
        assert fichas and all(
            f["tipo"] == 9 and not f["ementa"] and not f["origem"] for f in fichas
        )
        for termo in ("educação infantil", "saúde mental", "IPTU", "acessibilidade"):
            busca = await chamar("buscar_trecho", frase=termo, campo="ementa")
            assert busca["resultados"], termo
            print(termo, busca["resultados"][0]["titulo"], flush=True)
        consulta = await chamar(
            "buscar_trecho", frase="transporte coletivo", campo="corpo", tipo=4, ano=2026
        )
        item = next(
            i for i in consulta["resultados"] if i["artigo"] == "41" and i["id_norma"] == 54193
        )
        artigo = await chamar("ler_artigo", id_norma=item["id_norma"], artigo=item["artigo"])
        assert any("transporte coletivo" in r["texto"].lower() for r in artigo["ocorrencias"])
        assert all(
            r["ficha"].startswith("https://legislacao.vilavelha.es.gov.br/")
            for r in artigo["ocorrencias"]
        )
        print("Leitura confirmada", item["titulo"], "art.", item["artigo"])
        if cobertura["diario"].get("disponivel") is False:
            if remoto:
                raise RuntimeError("Índice do Diário ausente no servidor publicado")
            print("Sem índice local do Diário. Verificadas apenas as consultas de normas.")
            return
        periodo = {"desde": "2026-12-10", "ate": "2026-12-10"}
        edicoes = await chamar("listar_edicoes", **periodo)
        assert {"2543", "2543 EXTRA"} <= {e["numero"] for e in edicoes["edicoes"]}
        diario = await chamar(
            "pesquisar_diario", termo="Portaria 600/2026", edicao="2543", **periodo
        )
        hit = next(i for i in diario["ocorrencias"] if i["pagina_pdf"] == 10)
        assert hit["pagina_impressa"] == "6"
        pagina = await chamar("ler_pagina_diario", id_edicao=hit["id_edicao"], pagina_pdf=10)
        assert "600/2026" in pagina["trecho"] and pagina["numero"] == "2543"
        assert pagina["fonte"].startswith("https://diariooficial.vilavelha.es.gov.br/")
        legado = await chamar("buscar_trecho", frase="diario:Portaria 600/2026", ano=2026)
        assert any(i["id_edicao"] == hit["id_edicao"] for i in legado["ocorrencias"])
        print("Diário", diario["cobertura"]["edicoes"], "edições. Edição 2543, p. 6, PDF 10.")


async def executar(url):
    if url:
        async with streamable_http_client(url) as (entrada, saida, _):
            await conferir(entrada, saida, remoto=True)
    else:
        params = StdioServerParameters(
            command=sys.executable, args=[str(Path(__file__).with_name("servidor.py").resolve())]
        )
        async with stdio_client(params) as (entrada, saida):
            await conferir(entrada, saida)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--url", help="URL de um servidor MCP de Normas VV. Omita para testar o banco local."
    )
    asyncio.run(executar(parser.parse_args().url))

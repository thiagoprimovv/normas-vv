"""Testes locais com dados sintéticos e sem acessos ao portal municipal."""

import hashlib
import json
import sqlite3
import unittest
import zlib
from contextlib import redirect_stdout
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pypdf import PdfWriter
from starlette.testclient import TestClient

import api
import busca
import coleta
import digitalizados
import servidor
import textos
from publicar import gerar


def registro(i, tipo, titulo, ementa, privada=0):
    return (
        i,
        tipo,
        2025,
        titulo,
        ementa,
        "Em Vigor",
        "15/01/2025",
        "{}",
        coleta.agora(),
        privada,
        "hash" + str(i),
    )


class TestIndice(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        original = coleta.DADOS
        self.addCleanup(setattr, coleta, "DADOS", original)
        coleta.DADOS = Path(pasta.name)
        self.saida = coleta.DADOS / "normas.sqlite3"
        self.fonte = db = coleta.banco()
        self.addCleanup(db.close)
        for tipo, nome in coleta.TIPOS.items():
            titulo = nome + " 11-A/2025" if tipo == 6 else nome + " 01/2025"
            ementa = "CONTEUDO DE REVISAO" if tipo == 9 else "Regras para árvores"
            r = registro(tipo, tipo, titulo, ementa, int(tipo == 9))
            coleta.gravar_lote(db, tipo, 2025, [r])
            db.execute("INSERT INTO indice VALUES(?,?,?,?)", (tipo, 1, "[2025]", coleta.agora()))
        corpo = zlib.compress(
            json.dumps(
                [{"artigo": "57", "texto": "Dispõe sobre poda de árvores.", "repetido": False}]
            ).encode()
        )
        db.execute(
            """UPDATE catalogo SET status='pronto',corpo=?,formato='completo',
                    documento='https://legislacao.vilavelha.es.gov.br/Arquivo/Documents/legislacao/html/x.html',
                    sha='abc' WHERE tipo IN (6,9)""",
            (corpo,),
        )
        coleta.registrar(db, "inicio_catalogo", coleta.agora())
        coleta.registrar(db, "fim_catalogo", coleta.agora())
        with redirect_stdout(StringIO()):
            gerar(db, self.saida)
        self.db = busca.abrir(self.saida)
        self.addCleanup(self.db.close)

    def test_texto(self):
        r = busca.consultar(self.db, "poda de arvores", "corpo", 6, 2025)["resultados"]
        self.assertEqual([(x["id_norma"], x["artigo"]) for x in r], [(6, "57")])
        self.assertIn("poda de árvores", busca.trecho(self.db, r[0]["id_trecho"])["texto"])
        self.assertFalse(busca.consultar(self.db, "poda", "ementa")["resultados"])
        self.assertEqual(5, len(busca.consultar(self.db, "arvores", "ementa")["resultados"]))
        self.assertEqual(1, len(busca.consultar(self.db, "11-a/2025")["resultados"]))
        self.assertFalse(busca.consultar(self.db, "11/2025")["resultados"])
        self.assertFalse(busca.consultar(self.db, "11-a/2025", ano=2024)["resultados"])

    def test_revisao(self):
        portaria = busca.consultar(self.db, tipo=9)["resultados"][0]
        self.assertEqual("revisao", portaria["estado"])
        self.assertEqual("", "".join(portaria[c] for c in ("ementa", "origem", "tipo_texto")))
        self.assertNotIn(b"CONTEUDO DE REVISAO", self.saida.read_bytes())
        self.assertFalse(busca.consultar(self.db, "poda", tipo=9)["resultados"])

    def test_indice_anterior(self):
        anterior = hashlib.sha256(self.saida.read_bytes()).hexdigest()
        self.assertEqual(anterior, self.saida.with_suffix(".sha256").read_text().split()[0])
        self.fonte.execute("UPDATE indice SET total=5 WHERE tipo=6")
        self.fonte.commit()
        with self.assertRaises(ValueError):
            gerar(self.fonte, self.saida)
        self.assertEqual(anterior, hashlib.sha256(self.saida.read_bytes()).hexdigest())

    def test_parametros(self):
        with self.assertRaises(sqlite3.OperationalError):
            self.db.execute("DELETE FROM normas")
        for p in ({"frase": "*"}, {"inicio": -1}, {"frase": "x" * 181}, {"campo": "corpo;"}):
            with self.assertRaises(ValueError):
                busca.consultar(self.db, **p)
        self.assertFalse(busca.consultar(self.db, 'x" OR "arvores')["resultados"])
        pag = busca.consultar(self.db, limite=3)
        pag2 = busca.consultar(self.db, inicio=pag["proximo_inicio"], limite=3)
        self.assertIsNone(pag2["proximo_inicio"])
        self.assertEqual(6, len({r["id_norma"] for r in pag["resultados"] + pag2["resultados"]}))

    def test_retomada(self):
        r = registro(6, 6, "Decreto 11-A/2025", "Regras para árvores")
        coleta.gravar_lote(self.fonte, 6, 2025, [r])

        def status():
            return self.fonte.execute("SELECT status FROM catalogo WHERE id=6").fetchone()[0]

        self.assertEqual("pronto", status())
        coleta.gravar_lote(self.fonte, 6, 2025, [(*r[:-1], "versao2")])
        self.assertEqual("fila", status())

    def test_avisos(self):
        for e in (
            "NÃO FOI UTILIZADO.",
            "INUTILIZADO.",
            "NÃO ENCONTRADO.",
            "O NÚMERO 129 NÃO FOI UTILIZADO.",
            "NÃO CONSTA DO LIVRO.",
        ):
            self.assertTrue(textos.AVISO.fullmatch(e))
        self.assertIsNone(textos.AVISO.fullmatch("DISPÕE SOBRE IMÓVEL NÃO UTILIZADO."))

    def test_ocr_complementa(self):
        doc = PdfWriter()
        for _ in range(3):
            doc.add_blank_page(width=200, height=300)
        arq = BytesIO()
        doc.write(arq)
        blocos = [{"artigo": "p.1", "texto": "Um"}, {"artigo": "p.3", "texto": "Três"}]
        with patch.object(
            digitalizados, "executar", side_effect=[b"", b"conteudo recuperado " * 6]
        ) as executar:
            novos, parcial = digitalizados.reconhecer(arq.getvalue(), blocos)
        self.assertFalse(parcial)
        self.assertEqual(2, executar.call_count)
        self.assertEqual(["p.1", "p.2", "p.3"], [b["artigo"] for b in novos])
        self.assertEqual("Três", novos[2]["texto"])

    def test_api(self):
        self.addCleanup(setattr, api, "ARQUIVO", api.ARQUIVO)
        api.ARQUIVO = self.saida
        with TestClient(api.app, base_url="https://testserver") as cliente:
            url = "/normas-vv/"
            c = cliente.get(url + "cobertura").json()
            r = cliente.get(
                url + "pesquisa",
                params={"q": "poda de arvores"},
                headers={"Origin": "https://example.org"},
            )
            self.assertEqual("*", r.headers.get("access-control-allow-origin"))
            id_trecho = r.json()["resultados"][0]["id_trecho"]
            rota = url + "trechos/" + str(id_trecho)
            self.assertEqual(409, cliente.get(rota, params={"gerado": "anterior"}).status_code)
            self.assertEqual(
                "57", cliente.get(rota, params={"gerado": c["gerado"]}).json()["artigo"]
            )
            self.assertEqual(405, cliente.post(url + "pesquisa").status_code)
            self.assertEqual(404, cliente.get(url + "coleta.db").status_code)
            self.assertEqual(400, cliente.get(url + "pesquisa?ano=erro").status_code)
            self.assertEqual(self.saida.read_bytes(), cliente.get(url + "normas.sqlite3").content)


class TestMCP(unittest.TestCase):
    def test_guia_e_protocolo(self):
        rota = servidor.ROTA
        html = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
        with TestClient(
            servidor.criar_app_http(), base_url="https://localhost", follow_redirects=False
        ) as cliente:
            for metodo in ("GET", "HEAD"):
                resposta = cliente.request(metodo, rota + "?ignorar=1", headers=html)
                self.assertEqual(resposta.status_code, 307)
                self.assertEqual(resposta.headers["location"], servidor.SITE + "#ia")
                self.assertEqual(resposta.headers["cache-control"], "no-store")
                self.assertEqual(resposta.headers["vary"], "Accept")
            self.assertEqual(cliente.get("/outra", headers=html).status_code, 404)
            for headers in (
                {"Accept": "application/json"},
                {"Accept": "*/*"},
                {**html, "MCP-Protocol-Version": "2025-06-18"},
            ):
                self.assertEqual(cliente.get(rota, headers=headers).status_code, 406)
            # A origem de teste é recusada pelo SDK antes que um fluxo SSE fique aberto.
            sse = {"Accept": "text/html,text/event-stream", "Origin": "https://example.org"}
            self.assertEqual(cliente.get(rota, headers=sse).status_code, 403)
            resposta = cliente.post(
                rota,
                headers={"Accept": "text/html,application/json,text/event-stream"},
                json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            )
            self.assertEqual(resposta.status_code, 200)
            self.assertEqual(
                {f["name"] for f in resposta.json()["result"]["tools"]},
                {
                    "consultar_cobertura",
                    "listar_normas",
                    "buscar_trecho",
                    "ler_artigo",
                    "listar_edicoes",
                    "pesquisar_diario",
                    "ler_pagina_diario",
                },
            )


if __name__ == "__main__":
    unittest.main()

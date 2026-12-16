"""Somente dados sintéticos. Garante separação entre fonte e índice público."""

import sqlite3
import unittest
from contextlib import closing
from datetime import date
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import publicar_diario
import servidor


class TestDiario(unittest.TestCase):
    def setUp(self):
        pasta = TemporaryDirectory()
        self.addCleanup(pasta.cleanup)
        self.fonte = Path(pasta.name) / "origem.sqlite3"
        self.saida = Path(pasta.name) / "diario-publico.sqlite3"
        self.dia = date(2026, 12, 10)
        self.chave = "a" * 64
        self.chave_extra = "b" * 64
        self.privado = [
            "NomeFicticio",
            "TesteSobrenome",
            "987.654.321-00",
            "12345678900",
            "91234-5555",
            "223344",
            "exemplo@invalido.test",
            "segredo",
            "PessoaReservada",
        ]
        corpo = "PORTARIA Nº 600/2026\n Secretaria Municipal de Serviços Urbanos. "
        corpo += " CPF: " + " ".join(self.privado) + " Transporte coletivo."
        with closing(sqlite3.connect(self.fonte)) as db, db:
            db.executescript(
                """CREATE TABLE edicoes(id,numero,data,paginas,sem_texto,original);
                CREATE TABLE paginas(edicao,pagina,impressa,texto);
                CREATE TABLE busca(edicao,pagina,corpo);
                CREATE TABLE coletas(executada_em,desde,ate,listadas,novas,falhas,detalhe);
                INSERT INTO coletas VALUES('2026-12-10T10:00:00+00:00','2026-12-10','2026-12-10',
                                           2,2,0,'segredo');"""
            )
            for chave, numero in ((self.chave, "2543"), (self.chave_extra, "2543 EXTRA")):
                db.execute(
                    "INSERT INTO edicoes VALUES(?,?,'2026-12-10',1,0,?)",
                    (chave, numero, b"pdf-privado"),
                )
                db.execute("INSERT INTO paginas VALUES(?,1,'6',?)", (chave, corpo))
            db.execute("INSERT INTO busca VALUES(?,1,?)", (self.chave, corpo))
            db.executemany(
                "INSERT INTO busca VALUES(?,1,?)",
                [(self.chave_extra, "Educação infantil. " * 20)] * 17,
            )
        self.resumo = publicar_diario.criar(self.fonte, self.saida)
        alvo = patch.object(servidor, "DIARIO", self.saida)
        alvo.start()
        self.addCleanup(alvo.stop)

    def test_filtro_e_pagina(self):
        raw = self.saida.read_bytes()
        for termo in self.privado + ["pdf-privado"]:
            self.assertNotIn(termo.encode(), raw)
            self.assertFalse(servidor.pesquisar_diario(termo)["ocorrencias"])
        r = servidor.pesquisar_diario("Portaria nº 600/2026", self.dia, self.dia, edicao="2.543")
        item = r["ocorrencias"][0]
        self.assertEqual(item["id_edicao"], self.chave)
        self.assertEqual(item["pagina_impressa"], "6")
        self.assertIn("10%2F12%2F2026", item["fonte"])
        self.assertEqual(r, servidor.buscar_trecho("Diário:Portaria 600/2026", ano=2026))
        self.assertTrue(servidor.pesquisar_diario("SEMSU")["ocorrencias"])
        pagina = servidor.ler_pagina_diario(self.chave, 1)
        self.assertIn("PORTARIA Nº 600/2026", pagina["trecho"])
        self.assertIn("Transporte coletivo", pagina["trecho"])
        self.assertNotIn("texto", pagina)
        self.assertEqual(len(servidor.listar_edicoes()["edicoes"]), 2)
        self.assertEqual(
            servidor.listar_edicoes(edicao="2543 extra")["edicoes"][0]["id_edicao"],
            self.chave_extra,
        )

    def test_limites(self):
        r = servidor.pesquisar_diario("educacao infantil")
        self.assertEqual(15, r["proximo_inicio"])
        fim = servidor.pesquisar_diario("educacao infantil", inicio=15)
        self.assertEqual(2, len(fim["ocorrencias"]))
        self.assertIsNone(fim["proximo_inicio"])
        self.assertEqual(servidor.ler_pagina_diario(self.chave_extra, 1)["proximo_inicio"], 3000)
        self.assertFalse(servidor.listar_edicoes(desde=date(2026, 12, 11))["edicoes"])
        with self.assertRaises(ValueError):
            servidor.listar_edicoes(date(2026, 12, 11), self.dia)
        with self.assertRaises(ValueError):
            servidor.pesquisar_diario("***")
        with self.assertRaises(ValueError):
            servidor.ler_pagina_diario(self.chave, 2)
        with self.assertRaises(ValueError):
            servidor.listar_edicoes(edicao="abc")
        self.assertFalse(servidor.pesquisar_diario('nome" OR *')["ocorrencias"])

    def test_publicacao(self):
        original = self.saida.read_bytes()
        self.assertEqual(self.resumo, publicar_diario.criar(self.fonte, self.saida))
        with closing(sqlite3.connect(self.fonte)) as db, db:
            db.execute("UPDATE edicoes SET numero='2543 segredo'")
        with self.assertRaises(ValueError):
            publicar_diario.criar(self.fonte, self.saida)
        self.assertEqual(original, self.saida.read_bytes())
        with (
            patch.object(servidor, "DIARIO", self.saida.with_name("ausente.sqlite3")),
            self.assertRaises(ValueError),
        ):
            servidor.listar_edicoes()

    def test_apos_coleta_com_e_sem_wal(self):
        wal = Path(str(self.fonte) + "-wal")
        with closing(sqlite3.connect(self.fonte)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            with db:
                db.execute("UPDATE coletas SET novas=3")
            self.assertTrue(wal.exists())
            self.assertEqual(
                publicar_diario.criar(self.fonte, self.saida)["ultima_coleta_automatica"]["novas"],
                3,
            )
            with db:
                db.execute("UPDATE coletas SET novas=4")
        self.assertFalse(wal.exists())
        indice = publicar_diario.criar(self.fonte, self.saida)
        self.assertFalse(wal.exists())
        self.assertEqual(indice["ultima_coleta_automatica"]["novas"], 4)

    def test_origem_modificada_preserva_publicacao_anterior(self):
        original = self.saida.read_bytes()
        with closing(sqlite3.connect(self.fonte)) as db, db:
            db.execute("UPDATE coletas SET novas=3")
        with (
            patch.object(publicar_diario, "estado_sem_jornal", side_effect=[(1,), None]),
            self.assertRaises(RuntimeError),
        ):
            publicar_diario.criar(self.fonte, self.saida)
        self.assertEqual(original, self.saida.read_bytes())

    def test_reconhecer_titulos(self):
        exemplos = {
            "DECRETO Nº 510/2026\nO PREFEITO MUNICIPAL DE VILA VELHA ... DECRETA": (
                6,
                "510",
                2026,
                "",
            ),
            "PORTARIA SEMED Nº 0236/2026\nRESOLVE": (9, "236", 2026, "SEMED"),
            "LEI Nº 7.501, DE 14 DE DEZEMBRO DE 2026\nInstitui o programa\nArt. 1º": (
                1,
                "7501",
                2026,
                "",
            ),
            "LEI Nº 7.506 DE 14 DE DEZEMBRO DE 2026.\nAltera o art. 57\nFaço saber": (
                1,
                "7506",
                2026,
                "",
            ),
            "LEI COMPLEMENTAR Nº 129 DE 21 DE SETEMBRO DE \n2026.\nArt. 1º": (4, "129", 2026, ""),
            "EMENDA À LEI ORGÂNICA Nº 4/2026\nArt. 1º": (3, "4", 2026, ""),
        }
        for texto, esperado in exemplos.items():
            with self.subTest(texto=texto):
                self.assertEqual(list(publicar_diario.identificar_publicacoes(texto)), [esperado])
        for texto in (
            "Ato fundamentado no DECRETO Nº 510/2026\nDECRETA",
            "DECRETO Nº 510/2026, publicado anteriormente.\nArt. 1º",
            "DECRETO Nº 510/2026\nApenas uma referência.",
            "ERRATA\nDECRETO Nº 510/2026\nDECRETA",
            "REPUBLICAÇÃO\nDECRETO Nº 510/2026\nDECRETA",
            "LEI FEDERAL Nº 123/2026\nArt. 1º",
            "LEI Nº 7.501, DE 31 DE FEVEREIRO DE 2026\nFaço saber",
            "PORTARIA Nº 510/2026\nDECRETO Nº 511/2026\nTexto sem abertura.",
        ):
            self.assertFalse(list(publicar_diario.identificar_publicacoes(texto)))

    def test_complemento_sete_dias(self):
        catalogo = self.saida.with_name("normas.sqlite3")
        with closing(sqlite3.connect(catalogo)) as db, db:
            db.executescript("""
                CREATE TABLE cobertura(json TEXT);
                INSERT INTO cobertura VALUES('{"gerado":"2026-12-16T05:30:00-03:00"}');
                CREATE TABLE normas(id,titulo,ementa,ficha,origem,consulta,leitura,tipo_texto,tipo,ano,
                    dados,situacao,estado,numero,data_ato);
                INSERT INTO normas(id,titulo,tipo,ano,numero) VALUES(1,'Portaria 510/2026',9,2026,'510');
            """)
        with closing(sqlite3.connect(self.fonte)) as db, db:
            db.execute(
                "UPDATE paginas SET texto=? WHERE edicao=?",
                ("DECRETO Nº 510/2026\nDECRETA", self.chave_extra),
            )
            db.execute("UPDATE coletas SET novas=3")
        publicar_diario.criar(self.fonte, self.saida)
        antes = catalogo.read_bytes()
        with (
            patch.object(servidor, "ARQUIVO", catalogo),
            patch.object(servidor, "hoje_brasilia", return_value=date(2026, 12, 16)) as hoje,
        ):
            normal = servidor.buscar_trecho("Portaria 510/2026")
            self.assertEqual(normal["resultados"][0]["id_norma"], 1)
            self.assertNotIn("diario_recente", normal)
            r = servidor.buscar_trecho("Decreto nº 510/2026")
            self.assertEqual(r, servidor.buscar_trecho("510/2026", tipo=6))
            self.assertEqual(r, servidor.buscar_trecho("0510", tipo=6, ano=2026))
            self.assertEqual(r["diario_recente"]["desde"], "2026-12-10")
            p = r["resultados"][0]
            self.assertEqual(p["edicao"], "2543 EXTRA")
            self.assertEqual(p["data_publicacao"], "2026-12-10")
            self.assertEqual(p["pagina_pdf"], 1)
            self.assertEqual(p["pagina_impressa"], "6")
            self.assertIsNone(p["id_norma"])
            self.assertIsNone(p["situacao"])
            self.assertIn("diariooficial.vilavelha.es.gov.br", p["fonte"])
            for filtros in ({"inicio": 20}, {"situacao": "Em Vigor"}, {"id_norma": 1}):
                self.assertNotIn(
                    "diario_recente", servidor.buscar_trecho("510/2026", tipo=6, **filtros)
                )
            with self.assertRaises(ValueError):
                servidor.buscar_trecho("Decreto 510/2026", tipo=9)
            with self.assertRaises(ValueError):
                servidor.buscar_trecho("Decreto 510/2026", ano=2025)
            hoje.return_value = date(2026, 12, 17)
            self.assertFalse(servidor.buscar_trecho("Decreto 510/2026")["resultados"])
            self.assertTrue(servidor.listar_edicoes(edicao="2543 EXTRA")["edicoes"])
            hoje.return_value = date(2026, 12, 9)
            self.assertFalse(servidor.buscar_trecho("Decreto 510/2026")["resultados"])
            hoje.return_value = self.dia
            self.assertTrue(servidor.buscar_trecho("Decreto 510/2026")["resultados"])
            self.assertEqual(antes, catalogo.read_bytes())
            with patch.object(servidor, "DIARIO", catalogo.with_name("ausente.sqlite3")):
                vazio = servidor.buscar_trecho("Decreto 510/2026")
                self.assertEqual(vazio["diario_recente"]["estado"], "indisponivel")
            with closing(sqlite3.connect(catalogo)) as db, db:
                db.execute(
                    "INSERT INTO normas(id,titulo,tipo,ano,numero) VALUES(2,'Decreto 510/2026',6,2026,'510')"
                )
            with patch.object(servidor, "abrir_diario", side_effect=AssertionError):
                cadastrado = servidor.buscar_trecho("Decreto 510/2026")
                self.assertEqual(cadastrado["resultados"][0]["id_norma"], 2)
                self.assertNotIn("diario_recente", cadastrado)
                self.assertFalse(servidor.buscar_trecho("Decreto 510/2019")["resultados"])

    def test_atualizacao(self):
        with closing(sqlite3.connect(self.fonte)) as db, db:
            db.execute(
                "INSERT INTO coletas VALUES('2026-12-11T10:00:00+00:00','2026-12-11','2026-12-11',0,0,0,'segredo')"
            )
        nova = publicar_diario.criar(self.fonte, self.saida)
        self.assertNotEqual(self.resumo["versao"], nova["versao"])
        self.assertEqual(
            servidor.listar_edicoes()["cobertura"]["ultima_coleta_automatica"]["ate"], "2026-12-11"
        )

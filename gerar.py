"""Esquema e extrator de artigos adaptados do piloto normas-vila-velha."""

import re
import unicodedata
from collections import Counter

from lxml import html

ARTIGO = re.compile(r"^Art\.?\s*(\d+)(?:[º°o])?(?:\s*[-–]\s*([A-Z])\b)?", re.IGNORECASE)
FIM = re.compile(r"^Vila Velha,\s*(?:ES,?\s*)?\d", re.IGNORECASE)
SCHEMA = """
CREATE TABLE normas(
    id INTEGER PRIMARY KEY, titulo TEXT NOT NULL, ementa TEXT NOT NULL,
    dados TEXT NOT NULL, tipo_texto TEXT NOT NULL, origem TEXT NOT NULL,
    ficha TEXT UNIQUE NOT NULL, consulta TEXT NOT NULL, sha256 TEXT NOT NULL
);
CREATE TABLE trechos(
    id INTEGER PRIMARY KEY, norma INTEGER NOT NULL REFERENCES normas(id),
    ordem INTEGER NOT NULL, artigo TEXT NOT NULL, texto TEXT NOT NULL,
    repetido INTEGER NOT NULL, UNIQUE(norma, ordem)
);
CREATE VIRTUAL TABLE pesquisa USING fts5(
    norma UNINDEXED, trecho UNINDEXED, ementa, corpo,
    tokenize='unicode61 remove_diacritics 2'
);
CREATE VIEW resultados AS
    SELECT n.id, n.titulo, n.ficha, n.origem, t.artigo, t.repetido, p.rowid AS linha
    FROM pesquisa p JOIN normas n ON p.norma=n.id LEFT JOIN trechos t ON p.trecho=t.id;
"""


def converter_texto(dados, chave):
    doc = html.fromstring(dados)
    for e in doc.xpath("//script|//style|//head"):
        e.drop_tree()
    for e in doc.xpath("//s|//strike|//del"):
        if e.text_content().strip():
            e.text = "[texto riscado] " + (e.text or "")
            e.tail = " [fim do texto riscado] " + (e.tail or "")
    grupos = []
    for p in doc.xpath("//p[not(ancestor::p)]"):
        linha = unicodedata.normalize("NFC", " ".join(p.text_content().split()))
        if not linha:
            continue
        if grupos and FIM.match(linha):
            break
        # Na lei modificadora o texto do art. 77 está transcrito dentro do art. 13.
        cabecalho = linha
        if chave == 8509 and linha.startswith("“Art. 211."):
            cabecalho = linha[1:]
        achado = ARTIGO.match(cabecalho)
        if chave == 15757 and linha.startswith("Art. 77 A Licença"):
            achado = None
        if achado:
            rotulo = achado[1] + ("-" + achado[2].upper() if achado[2] else "")
            grupos.append({"artigo": rotulo, "linhas": []})
        if grupos:
            grupos[-1]["linhas"].append(linha)
    if not grupos or grupos[0]["artigo"] != "1":
        raise ValueError(f"Confira o início do texto da ficha {chave}.")
    numeros = Counter(g["artigo"] for g in grupos)
    return [
        {
            "artigo": g["artigo"],
            "texto": "\n".join(g["linhas"]),
            "repetido": numeros[g["artigo"]] > 1,
        }
        for g in grupos
    ]

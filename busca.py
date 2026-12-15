"""Consultas paginadas usadas pela API e pelo MCP local."""

import json
import re
import sqlite3
import time
from pathlib import Path

BANCO = Path(__file__).resolve().with_name("normas.sqlite3")
CAMPOS = """n.id AS id_norma,n.titulo,n.ementa,n.ficha,n.origem,n.consulta,n.leitura,n.tipo_texto,
            n.tipo,n.ano,n.dados,n.situacao,n.estado"""
NUMERO = re.compile(r"(\d+(?:\.\d{3})*)(?:\s*-\s*([A-Za-z]+))?(?:\s*/\s*(\d{4}))?")


def chave_numero(m):
    base = m[1].replace(".", "").lstrip("0") or "0"
    return base + ("-" + m[2].upper() if m[2] else "")


def abrir(arquivo=BANCO):
    db = sqlite3.connect(arquivo.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    fim = time.monotonic() + 4
    db.set_progress_handler(lambda: int(time.monotonic() > fim), 20000)
    return db


def cobertura(db):
    return json.loads(db.execute("SELECT json FROM cobertura").fetchone()[0])


def consultar(
    db,
    frase="",
    campo="todos",
    tipo=None,
    ano=None,
    situacao=None,
    id_norma=None,
    inicio=0,
    limite=12,
):
    frase = frase.strip()
    if len(frase) > 180 or "\x00" in frase or campo not in ("todos", "ementa", "corpo"):
        raise ValueError("Use até 180 caracteres e um campo de pesquisa válido.")
    if not 0 <= inicio <= 1000000 or not 1 <= limite <= 30:
        raise ValueError("Página inválida.")
    if frase and not re.search(r"[^\W_]", frase):
        raise ValueError("Informe uma palavra ou um número.")
    condicoes = []
    valores = []
    for campo_sql, valor in (
        ("tipo", tipo),
        ("ano", ano),
        ("situacao", situacao),
        ("id", id_norma),
    ):
        if valor is not None:
            condicoes.append("n." + campo_sql + "=?")
            valores.append(valor)
    numero = NUMERO.fullmatch(frase) if campo == "todos" else None
    if numero:
        condicoes.append("n.numero=?")
        valores.append(chave_numero(numero))
        if numero[3]:
            condicoes.append("n.ano=?")
            valores.append(int(numero[3]))
    if not frase or numero:
        if campo == "ementa":
            condicoes.append("n.ementa<>''")
        elif campo == "corpo":
            condicoes.append("n.origem<>''")
        sql = "SELECT " + CAMPOS + ", NULL AS id_trecho, 'ficha' AS campo FROM normas n"
        ordem = "n.data_ato DESC,n.id DESC"
    else:
        termo = '"' + frase.replace('"', '""') + '"'
        condicoes.append("pesquisa MATCH ?")
        valores.append(termo if campo == "todos" else campo + " : " + termo)
        sql = (
            "SELECT "
            + CAMPOS
            + """,t.id AS id_trecho,t.artigo,t.repetido,
          CASE WHEN t.id IS NULL THEN 'ementa' ELSE 'corpo' END AS campo,
          snippet(pesquisa,-1,'[',']',' … ',42) AS excerto
          FROM pesquisa JOIN normas n ON n.id=pesquisa.norma
          LEFT JOIN trechos t ON t.id=pesquisa.trecho"""
        )
        # O índice foi inserido com os atos mais recentes primeiro.
        ordem = "pesquisa.rowid"
    if condicoes:
        sql += " WHERE " + " AND ".join(condicoes)
    sql += " ORDER BY " + ordem + " LIMIT ? OFFSET ?"
    linhas = db.execute(sql, (*valores, limite + 1, inicio)).fetchall()
    return {
        "resultados": [dict(r) for r in linhas[:limite]],
        "proximo_inicio": inicio + limite if len(linhas) > limite else None,
        "gerado": cobertura(db)["gerado"],
    }


def trecho(db, id_trecho, inicio=0):
    if not 0 <= inicio <= 10000000:
        raise ValueError("Posição inválida.")
    r = db.execute(
        "SELECT "
        + CAMPOS
        + """,t.id AS id_trecho,t.artigo,t.repetido,
                  substr(t.texto,?,6001) AS texto FROM trechos t JOIN normas n ON n.id=t.norma
                  WHERE t.id=?""",
        (inicio + 1, id_trecho),
    ).fetchone()
    if r is None:
        raise ValueError("Trecho não localizado.")
    item = dict(r)
    item["proximo_inicio"] = inicio + 6000 if len(item["texto"]) > 6000 else None
    item["texto"] = item["texto"][:6000]
    return item

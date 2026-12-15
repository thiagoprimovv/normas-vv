"""Produz uma cópia pública independente, validada e substituída de forma atômica."""

import json
import os
import re
import sqlite3
import zlib
from contextlib import closing
from hashlib import sha256
from pathlib import Path
from urllib.parse import urlsplit

from busca import NUMERO, chave_numero
from coleta import BASE, IDENTIFICADOR, PESSOAL, TIPOS, agora, banco
from gerar import SCHEMA

DESTINO = Path(os.getenv("PUBLICO", "publico")) / "normas.sqlite3"
ADICIONAL = """
ALTER TABLE normas ADD COLUMN tipo INTEGER;
ALTER TABLE normas ADD COLUMN ano INTEGER;
ALTER TABLE normas ADD COLUMN numero TEXT;
ALTER TABLE normas ADD COLUMN situacao TEXT;
ALTER TABLE normas ADD COLUMN estado TEXT;
ALTER TABLE normas ADD COLUMN data_ato TEXT;
ALTER TABLE normas ADD COLUMN leitura TEXT;
CREATE TABLE cobertura(json TEXT NOT NULL);
CREATE INDEX por_numero ON normas(numero,ano);
CREATE INDEX por_tipo ON normas(tipo,ano);
CREATE INDEX por_data ON normas(data_ato DESC,id DESC);
CREATE INDEX por_artigo ON trechos(norma,artigo);
PRAGMA user_version=2;
"""
PRONTOS = ("pronto", "parcial")


# Os qualificadores têm de ser públicos mesmo para fichas em revisão.
def filtrar(r):
    ficha = BASE + "norma.aspx?id=" + str(r["id"])
    nome = r["titulo"]
    sem_ano = r["ano"] == 0 and nome.endswith("/")
    if sem_ano:
        nome = nome[:-1]
    numero = re.search(NUMERO.pattern + "$", nome)
    if numero and not numero[3] and not sem_ano:
        numero = None
    if not numero or IDENTIFICADOR.search(nome) or not re.fullmatch(r"[\w .º°/-]{1,80}", nome):
        ano = r["ano"] or "ano não informado"
        nome = f"{TIPOS[r['tipo']]} · ficha {r['id']} ({ano})"
    elif sem_ano:
        nome += " (ano não informado)"
    numero = chave_numero(numero) if numero else ""
    estado, ementa = r["status"], r["ementa"]
    blocos = []
    if r["tipo"] == 9 or r["restrita"] or PESSOAL.search(ementa) or IDENTIFICADOR.search(ementa):
        estado = "revisao"
    if estado in PRONTOS:
        blocos = json.loads(zlib.decompress(r["corpo"]))
        link = urlsplit(r["documento"])
        if (
            link.scheme != "https"
            or link.netloc != "legislacao.vilavelha.es.gov.br"
            or not link.path.lower().startswith("/arquivo/documents/legislacao/")
        ):
            raise ValueError("Documento fora da fonte oficial")
        if PESSOAL.search(blocos[0]["texto"][:240]) or any(
            IDENTIFICADOR.search(b["texto"]) for b in blocos
        ):
            estado = "revisao"
            blocos = []
    if estado == "revisao":
        ementa = ""
    data = (
        "-".join(reversed(r["data_ato"].split("/")))
        if re.fullmatch(r"\d\d/\d\d/\d{4}", r["data_ato"])
        else ""
    )
    situacao = r["situacao"]
    if not re.fullmatch(r"[^\d<>@]{0,90}", situacao):
        situacao = ""
    dados = (
        f"Situação: {situacao or 'não informada'} · Data do ato: {r['data_ato'] or 'não informada'}"
    )
    norma = (
        r["id"],
        nome,
        ementa,
        dados,
        r["formato"] if blocos else "",
        r["documento"] if blocos else "",
        ficha,
        r["coleta"],
        r["sha"] if blocos else "",
        r["tipo"],
        r["ano"],
        numero,
        situacao,
        estado,
        data,
        r["ultima_leitura"] if blocos else "",
    )
    return norma, blocos


def inserir(db, r):
    n, blocos = filtrar(r)
    db.execute("INSERT INTO normas VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)", n)
    if n[2]:
        db.execute("INSERT INTO pesquisa(norma,ementa) VALUES(?,?)", (r["id"], n[2]))
    for ordem, t in enumerate(blocos, 1):
        chave = db.execute(
            "INSERT INTO trechos(norma,ordem,artigo,texto,repetido) VALUES(?,?,?,?,?)",
            (r["id"], ordem, t["artigo"], t["texto"], t["repetido"]),
        ).lastrowid
        db.execute(
            "INSERT INTO pesquisa(norma,trecho,corpo) VALUES(?,?,?)", (r["id"], chave, t["texto"])
        )


def resumo(fonte, db):
    alvos = dict(fonte.execute("SELECT tipo,total FROM indice"))
    lotes = dict(
        fonte.execute("SELECT tipo,count(*) FROM lotes WHERE erro IS NOT NULL GROUP BY tipo")
    )
    dados = dict(fonte.execute("SELECT chave,valor FROM estado"))
    cobertura = []
    for t, nome in TIPOS.items():
        estados = dict(
            db.execute("SELECT estado,count(*) FROM normas WHERE tipo=? GROUP BY estado", (t,))
        )
        total, ementas, textos, inicio, fim, ocr = db.execute(
            """
            SELECT count(*),count(nullif(ementa,'')),count(nullif(origem,'')),min(ano),max(ano),
                   coalesce(sum(tipo_texto='ocr'),0) FROM normas WHERE tipo=?""",
            (t,),
        ).fetchone()
        cobertura.append(
            dict(
                tipo=t,
                nome=nome,
                indice=alvos[t],
                catalogadas=total,
                ementas=ementas,
                textos=textos,
                ocr=ocr,
                inicio=inicio,
                fim=fim,
                estados=estados,
                lotes_com_erro=lotes.get(t, 0),
            )
        )
    return dict(
        gerado=agora(),
        inicio_catalogo=dados.get("inicio_catalogo"),
        fim_catalogo=dados.get("fim_catalogo"),
        especies=cobertura,
        catalogo_conferido=all(
            c["indice"] == c["catalogadas"] and not c["lotes_com_erro"] for c in cobertura
        )
        and dados.get("fim_catalogo", "") >= dados.get("inicio_catalogo", ""),
        trechos=db.execute("SELECT count(*) FROM trechos").fetchone()[0],
        situacoes=[
            x[0]
            for x in db.execute(
                "SELECT DISTINCT situacao FROM normas WHERE situacao<>'' ORDER BY situacao"
            )
        ],
    )


def gerar(fonte, destino):
    destino.parent.mkdir(parents=True, exist_ok=True)
    tmp = destino.with_suffix(".part")
    tmp.unlink(missing_ok=True)
    with closing(sqlite3.connect(tmp)) as db:
        db.executescript(
            "PRAGMA journal_mode=OFF; PRAGMA synchronous=OFF; PRAGMA cache_size=-16384;"
            + SCHEMA
            + ADICIONAL
        )
        with fonte, db:
            fonte.execute("BEGIN")
            # Ordenar apenas os IDs evita levar o conteúdo de todos os PDFs ao espaço temporário.
            ids = fonte.execute("""SELECT id FROM catalogo WHERE ativo=1
              ORDER BY ano DESC,substr(data_ato,4,2) DESC,substr(data_ato,1,2) DESC,id DESC""")
            for (chave,) in ids:
                inserir(db, fonte.execute("SELECT * FROM catalogo WHERE id=?", (chave,)).fetchone())
            c = resumo(fonte, db)
            if not c["catalogo_conferido"] or not c["trechos"]:
                raise ValueError("Publicação adiada. Confira a contagem e os lotes do catálogo.")
            db.execute("INSERT INTO cobertura VALUES (?)", (json.dumps(c, ensure_ascii=False),))
            db.execute("INSERT INTO pesquisa(pesquisa) VALUES('optimize')")
            db.execute("INSERT INTO pesquisa(pesquisa) VALUES('integrity-check')")
        if (
            db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
            or db.execute("PRAGMA foreign_key_check").fetchone()
        ):
            raise RuntimeError("Banco inconsistente")
        if db.execute("SELECT count(*) FROM pesquisa").fetchone()[0] != c["trechos"] + sum(
            s["ementas"] for s in c["especies"]
        ):
            raise RuntimeError("Índice inconsistente")
    h = sha256()
    with tmp.open("rb") as arq:
        for bloco in iter(lambda: arq.read(1024 * 1024), b""):
            h.update(bloco)
    soma = destino.with_suffix(".sha256.tmp")
    soma.write_text(h.hexdigest() + "  " + destino.name + "\n", encoding="ascii")
    tmp.replace(destino)
    soma.replace(destino.with_suffix(".sha256"))
    print(json.dumps(c, ensure_ascii=False))
    return c


if __name__ == "__main__":
    with closing(banco()) as origem:
        gerar(origem, DESTINO)

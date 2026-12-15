"""Coleta o catálogo público por espécie e ano. O estado é privado e retomável."""

import argparse
import concurrent.futures
import hashlib
import json
import os
import re
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
from lxml import html

BASE = "https://legislacao.vilavelha.es.gov.br/legislacao/"
TIPOS = {
    2: "Lei Orgânica",
    3: "Emenda à Lei Orgânica",
    4: "Lei Complementar",
    1: "Lei Ordinária",
    6: "Decreto",
    9: "Portaria",
}
DADOS = Path(os.getenv("DADOS", "dados"))
FUSO = timezone(timedelta(hours=-3))
PESSOAL = re.compile(
    r"(?i)\b(?:nomeia|nomea(?:r|d[oa]s?)|exonera(?:r|d[oa]s?)?|designa(?:r|d[oa]s?)?|"
    r"afastad[oa]s?|aposenta|admite|dispensa servidor|aposentadoria|pensão|proventos|"
    r"licença[- ]prêmio|concede (?:licença|benefício|gratificação) (?:ao|à)|"
    r"vacância|demissão|readaptação|reintegra|afastamento|falecimento|gratificação individual|"
    r"servidor[ae]? (?:públic[oa] )?municipal|processo administrativo disciplinar|"
    r"rescisão|cessão de servidor|transfere a? ?lotação|declara luto|homenagem póstuma)\b"
)
IDENTIFICADOR = re.compile(
    r"(?i)(?<!\d)\d{3}[. ]?\d{3}[. ]?\d{3}[- ]?\d{2}(?!\d)|"
    r"\b(?:CPF|RG)\b[^\n\d]{0,28}\d{2,}|"
    r"\b(?:cpf|rg|matr[ií]cula|identidade)\s*(?:sob o )?(?:n[º°.o]*)?\s*[:.-]?\s*[\d*]{3}|"
    r"\b[\w.+-]+@[\w.-]+\.[a-z]{2,}\b"
)
ESQUEMA = """
CREATE TABLE IF NOT EXISTS catalogo (
 id INTEGER PRIMARY KEY,tipo INTEGER NOT NULL,ano INTEGER NOT NULL, titulo TEXT NOT NULL,
 ementa TEXT NOT NULL,situacao TEXT NOT NULL,data_ato TEXT NOT NULL,links TEXT NOT NULL,
 coleta TEXT NOT NULL, restrita INTEGER NOT NULL,hash_meta TEXT NOT NULL,
 status TEXT NOT NULL DEFAULT 'fila', ultima_leitura TEXT, documento TEXT, formato TEXT, sha TEXT,
 corpo BLOB, falhas INTEGER NOT NULL DEFAULT 0, tentar_em INTEGER NOT NULL DEFAULT 0,
 motivo TEXT NOT NULL DEFAULT '',ativo INTEGER NOT NULL DEFAULT 1
);
CREATE INDEX IF NOT EXISTS fila ON catalogo(ativo,restrita,status,tipo,ano,tentar_em);
CREATE TABLE IF NOT EXISTS lotes(tipo INTEGER,ano INTEGER,total INTEGER,concluido TEXT,erro TEXT,
 PRIMARY KEY(tipo,ano));
CREATE TABLE IF NOT EXISTS indice(tipo INTEGER PRIMARY KEY, total INTEGER,anos TEXT,consulta TEXT);
CREATE TABLE IF NOT EXISTS estado(chave TEXT PRIMARY KEY, valor TEXT);
"""


def agora():
    return datetime.now(FUSO).isoformat(timespec="seconds")


def banco():
    DADOS.mkdir(exist_ok=True, parents=True)
    db = sqlite3.connect(DADOS / "coleta.db", timeout=45)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA journal_mode=WAL")
    db.executescript(ESQUEMA)
    return db


def registrar(db, chave, valor):
    with db:
        db.execute("INSERT OR REPLACE INTO estado VALUES(?,?)", (chave, valor))


def texto(no):
    return " ".join(no.text_content().split())


def pagina(s, rota, form=None):
    for tentativa in range(3):
        try:
            r = s.request(
                "POST" if form else "GET", rota, data=form, timeout=(10, 100), allow_redirects=False
            )
            if r.status_code == 429:
                time.sleep(max(60, int(r.headers.get("Retry-After", "60"))))
            r.raise_for_status()
            return html.fromstring(r.content.decode("utf-8-sig"))
        except (requests.RequestException, UnicodeError):
            if tentativa == 2:
                raise
            time.sleep(6 * (tentativa + 1))


def obter_indice():
    with requests.Session() as s:
        d = pagina(s, BASE + "consulta-tipo.aspx")
    resultado = {}
    for card in d.xpath('//div[@class="card"]'):
        links = card.xpath('.//a[contains(@href,"consulta-legislacao.aspx?tipo=")]/@href')
        if not links:
            continue
        tipo = int(parse_qs(urlsplit(links[0]).query)["tipo"][0])
        anos = {int(ano) for href in links for ano in parse_qs(urlsplit(href).query).get("ano", [])}
        total = int(re.search(r"\(([\d.]+)\)", texto(card))[1].replace(".", ""))
        if anos and total:
            resultado[tipo] = (total, sorted(anos, reverse=True))
    if not TIPOS.keys() <= resultado.keys():
        raise ValueError("Índice municipal incompleto")
    return resultado


def extrair_item(item, tipo, ano):
    titulo = item.xpath('.//a[contains(@class,"kt-widget5__title")]')[0]
    chave = int(parse_qs(urlsplit(titulo.get("href")).query)["id"][0])
    descricao = item.xpath('.//a[contains(@class,"kt-widget5__desc")]')
    ementa = texto(descricao[0]) if descricao else ""
    cab = re.sub(r"\s+n[º°o]\.?\s*", " ", texto(titulo), flags=re.IGNORECASE)
    meta = re.search(
        r"Data:\s*([\d/]*)\s*Situação:\s*(.*?)\s*(?:Autor|DETALHES|$)", texto(item), re.IGNORECASE
    )
    data_ato, situacao = meta.groups() if meta else ("", "")
    arquivos = {}
    for a in item.xpath(".//a[@href]"):
        url = urljoin(BASE, a.get("href"))
        p = urlsplit(url)
        if p.scheme != "https" or p.netloc != "legislacao.vilavelha.es.gov.br":
            continue
        for pasta, nome in (
            ("/html_impressao/", "compilado"),
            ("/html/", "completo"),
            ("/image/", "original"),
        ):
            if pasta in p.path.lower() and "/arquivo/documents/legislacao/" in p.path.lower():
                arquivos[nome] = url
        if p.path.lower().startswith("/arquivo/documents/legislacao/") and p.path.lower().endswith(
            (".pdf", ".tif", ".tiff")
        ):
            arquivos.setdefault("original", url)
    sigilo = int(tipo == 9 or bool(PESSOAL.search(ementa) or IDENTIFICADOR.search(ementa)))
    links = json.dumps(arquivos, sort_keys=True)
    campos = (chave, tipo, ano, cab, ementa, situacao, data_ato, links)
    digest = hashlib.sha256(json.dumps(campos).encode()).hexdigest()
    return (*campos, agora(), sigilo, digest)


def ler_lote(tipo, ano):
    url = BASE + f"consulta-legislacao.aspx?tipo={tipo}"
    if ano:
        url += f"&ano={ano}"
    registros = {}
    with requests.Session() as s:
        doc = pagina(s, url)
        contagem = texto(doc.get_element_by_id("ContentPlaceHolder1_contagem"))
        total = int(re.search(r"Localizada\(s\)\s*([\d.]+)", contagem)[1].replace(".", ""))
        if not total:
            raise ValueError("Índice com ano vazio")
        for i in range((total + 99) // 100):
            if total > 10:
                form = {
                    el.get("name"): el.get("value", "")
                    for el in doc.xpath('//input[@type="hidden" and @name]')
                }
                alvo = ""
                if i:
                    href = doc.get_element_by_id("ContentPlaceHolder1_lbNext").get("href", "")
                    alvo = re.search(r"__doPostBack\('([^']+)'", href)[1]
                form.update(
                    {
                        "__EVENTTARGET": alvo,
                        "__EVENTARGUMENT": "",
                        "ctl00$ContentPlaceHolder1$ddl_ItensExibidos": "100",
                    }
                )
                time.sleep(0.35)
                doc = pagina(s, url, form)
            for item in doc.xpath(
                '//div[contains(concat(" ",normalize-space(@class)," ")," kt-widget5__item ")]'
            ):
                registro = extrair_item(item, tipo, ano)
                registros[registro[0]] = registro
            if not ano and i % 20 == 0:
                print("Conferência sem ano", tipo, len(registros), total, flush=True)
    if len(registros) != total:
        raise ValueError(f"{len(registros)} IDs distintos de {total}")
    return list(registros.values())


def gravar_lote(db, tipo, ano, registros):
    with db:
        db.executemany(
            """
            INSERT INTO catalogo(id,tipo,ano,titulo,ementa,situacao,data_ato,links,coleta,restrita,hash_meta)
            VALUES(?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(id) DO UPDATE SET
             tipo=excluded.tipo, ano=excluded.ano, titulo=excluded.titulo, ementa=excluded.ementa,
             situacao=excluded.situacao, data_ato=excluded.data_ato, links=excluded.links,
             coleta=excluded.coleta, restrita=excluded.restrita,ativo=1,
             status=CASE WHEN catalogo.hash_meta<>excluded.hash_meta OR catalogo.restrita<>excluded.restrita
                         THEN 'fila' ELSE catalogo.status END,
             tentar_em=CASE WHEN catalogo.hash_meta<>excluded.hash_meta THEN 0 ELSE catalogo.tentar_em END,
             hash_meta=excluded.hash_meta
        """,
            registros,
        )
        # Só desativa um registro após reconciliar integralmente o ano.
        ids = {r[0] for r in registros}
        antigos = db.execute(
            "SELECT id FROM catalogo WHERE tipo=? AND ano=? AND ativo=1", (tipo, ano)
        ).fetchall()
        db.executemany(
            "UPDATE catalogo SET ativo=0 WHERE id=?", [(r[0],) for r in antigos if r[0] not in ids]
        )
        db.execute(
            "INSERT OR REPLACE INTO lotes VALUES(?,?,?,?,NULL)", (tipo, ano, len(ids), agora())
        )


def reconciliar(db, tipo):
    """Algumas fichas aparecem somente no resultado municipal 'Todos os anos'."""
    geral = ler_lote(tipo, 0)
    alvo = db.execute("SELECT total FROM indice WHERE tipo=?", (tipo,)).fetchone()[0]
    conhecidos = {
        x[0]
        for x in db.execute("SELECT id FROM catalogo WHERE tipo=? AND ano<>0 AND ativo=1", (tipo,))
    }
    if len(geral) != alvo or not conhecidos.issubset({r[0] for r in geral}):
        raise ValueError("A listagem geral diverge dos lotes anuais")
    extras = [r for r in geral if r[0] not in conhecidos]
    print("Presentes somente na consulta sem ano", tipo, len(extras), flush=True)
    gravar_lote(db, tipo, 0, extras)


def atualizar(completa=False, recentes=False):
    with closing(banco()) as db:
        inicio = agora()
        registrar(db, "inicio_catalogo", inicio)
        indice = {t: v for t, v in obter_indice().items() if t in TIPOS}
        with db:
            for t, (total, anos) in indice.items():
                db.execute(
                    "INSERT OR REPLACE INTO indice VALUES(?,?,?,?)",
                    (t, total, json.dumps(anos), inicio),
                )
        feitos = {
            (r["tipo"], r["ano"]): r["concluido"]
            for r in db.execute("SELECT * FROM lotes WHERE erro IS NULL")
        }
        hoje = datetime.now(FUSO)
        falhas = 0
        atuais = dict(db.execute("SELECT tipo,count(*) FROM catalogo WHERE ativo=1 GROUP BY tipo"))
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
            for grupo in [(2, 3, 4, 1, 6), (9,)]:
                pendentes = []
                for t in grupo:
                    for a in indice[t][1]:
                        ultimo = feitos.get((t, a))
                        if ultimo and not completa:
                            idade = (hoje.date() - datetime.fromisoformat(ultimo).date()).days
                            recente = a >= hoje.year - 1
                            revisao = hoje.date().toordinal() % 14 == a % 14
                            if (idade == 0 and not (recentes and recente)) or (
                                not recente and not revisao and idade < 14
                            ):
                                continue
                        pendentes.append((t, a))
                pendentes.sort(key=lambda par: (-par[1], grupo.index(par[0])))
                tarefas = {pool.submit(ler_lote, t, a): (t, a) for t, a in pendentes}
                for tarefa in concurrent.futures.as_completed(tarefas):
                    t, a = tarefas[tarefa]
                    try:
                        registros = tarefa.result()
                        gravar_lote(db, t, a, registros)
                        print(t, a, len(registros), flush=True)
                    except Exception as erro:
                        falhas += 1
                        motivo = f"{type(erro).__name__} {str(erro)[:150]}"
                        print("FALHA", t, a, motivo, flush=True)
                        with db:
                            db.execute(
                                "INSERT INTO lotes(tipo,ano,erro) VALUES(?,?,?) ON CONFLICT(tipo,ano) DO UPDATE SET erro=excluded.erro",
                                (t, a, motivo),
                            )
        # Se o índice mudou num ano fora do rodízio, conferir a espécie inteira.
        if not falhas and not completa:
            for t, (alvo, anos) in indice.items():
                real = db.execute(
                    "SELECT count(*) FROM catalogo WHERE tipo=? AND ativo=1", (t,)
                ).fetchone()[0]
                if real != alvo and atuais.get(t):
                    for a in anos:
                        if (t, a) in feitos and a < hoje.year - 1:
                            gravar_lote(db, t, a, ler_lote(t, a))
        for t, (alvo, anos) in indice.items():
            real = db.execute(
                "SELECT count(*) FROM catalogo WHERE tipo=? AND ativo=1", (t,)
            ).fetchone()[0]
            print("CONFERENCIA", t, real, alvo, flush=True)
            if real != alvo and not falhas:
                reconciliar(db, t)
                real = db.execute(
                    "SELECT count(*) FROM catalogo WHERE tipo=? AND ativo=1", (t,)
                ).fetchone()[0]
            if real != alvo:
                falhas += 1
        registrar(db, "resultado_catalogo", "divergencia" if falhas else "conferido")
        registrar(db, "fim_catalogo", agora())
        if falhas:
            raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--completa", action="store_true")
    parser.add_argument("--recentes", action="store_true")
    args = parser.parse_args()
    atualizar(args.completa, args.recentes)

"""Consome a fila de documentos, com limites de acesso e registro por versão."""

import json
import logging
import re
import subprocess
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import date
from hashlib import sha256
from io import BytesIO
from urllib.parse import urljoin, urlsplit

import requests
from lxml import html
from pypdf import PdfReader

from coleta import BASE, IDENTIFICADOR, PESSOAL, agora, banco, registrar
from gerar import converter_texto

logging.getLogger("pypdf").setLevel(logging.ERROR)
local = threading.local()
trava = threading.Lock()
proximo = 0.0
AVISO = re.compile(
    r"(?i)(?:(?:lei|decreto|(?:o )?n[uú]mero(?: \d+)?) )?"
    r"(?:inutilizad[oa]s?|n[aã]o (?:(?:foi )?(?:utilizad[oa]|encontrad[oa]|localizad[oa]|confeccionad[oa])"
    r"|consta (?:na pasta|[dn]o livro)))\.?$"
)


def baixar(url, limite=14_000_000):
    global proximo
    partes = urlsplit(url)
    if partes.scheme != "https" or partes.netloc != "legislacao.vilavelha.es.gov.br":
        raise ValueError("endereço externo")
    if not hasattr(local, "cliente"):
        local.cliente = requests.Session()
    with trava:
        time.sleep(max(0, proximo - time.monotonic()))
        proximo = time.monotonic() + 0.24
    with local.cliente.get(url, timeout=(7, 30), stream=True, allow_redirects=False) as r:
        if r.status_code in (429, 503):
            with trava:
                proximo = max(proximo, time.monotonic() + 60)
        if r.status_code != 200:
            raise ValueError(f"HTTP {r.status_code}")
        if int(r.headers.get("Content-Length") or 0) > limite:
            raise ValueError("documento grande")
        dados = bytearray()
        for pedaco in r.iter_content(65536):
            dados.extend(pedaco)
            if len(dados) > limite:
                raise ValueError("documento grande")
        return bytes(dados)


def extrair(pdf, raw, chave):
    if pdf:
        if not raw.startswith(b"%PDF"):
            raise ValueError("PDF inválido")
        if len(raw) > 14_000_000:
            return extrair_poppler(raw)
        doc = PdfReader(BytesIO(raw))
        if len(doc.pages) > 120:
            return extrair_poppler(raw)
        blocos = []
        aviso = False
        for i, pag in enumerate(doc.pages, 1):
            t = (pag.extract_text() or "").strip()
            compacto = " ".join(t.split())
            if len(t) < 90 and (
                AVISO.search(compacto)
                or re.search(r"(?i)^n[úu]meros \d+ a \d+/\d{2,4} inutilizados\b", compacto)
            ):
                aviso = True
            if len(re.findall(r"[a-zA-ZÀ-ÿ]", t)) >= 60:
                blocos.append({"artigo": "p." + str(i), "texto": t, "repetido": False})
        if not blocos and aviso:
            raise ValueError("Aviso sem documento")
        return blocos, len(blocos) < len(doc.pages)
    if b"firewall" in raw[:4500].lower():
        raise ValueError("resposta inesperada")
    try:
        return converter_texto(raw, chave), False
    except ValueError:
        d = html.fromstring(raw)
        for e in d.xpath("//script|//style|//head"):
            e.drop_tree()
        for e in d.xpath("//s|//strike|//del"):
            if e.text_content().strip():
                e.text = "[texto riscado] " + (e.text or "")
                e.tail = " [fim do texto riscado] " + (e.tail or "")
        txt = "\n".join(" ".join(p.text_content().split()) for p in d.xpath("//p"))
        if len(txt.strip()) < 100:
            txt = " ".join(d.text_content().split())
        if len(txt) < 90 and re.search(r"(?i)(?:lei|decreto).{0,35}n[aã]o\s+\w+", txt, re.DOTALL):
            raise ValueError("Aviso sem documento")
        if len(txt) < 90 or not re.search(
            r"(?i)\b(?:art\.?|lei|decreto|prefeito|emenda|promulgada)\b", txt
        ):
            raise ValueError("HTML sem texto reconhecível")
        return [{"artigo": "texto", "texto": txt, "repetido": False}], False


def extrair_poppler(raw):
    """Lê uma página de cada vez no Poppler, sem carregar as estruturas do PDF no Python."""
    dados = subprocess.run(
        ["pdftotext", "-enc", "UTF-8", "-l", "241", "-", "-"],
        input=raw,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=True,
        timeout=90,
    ).stdout.decode("utf-8")
    paginas = dados.removesuffix("\f").split("\f")
    blocos = [
        {"artigo": "p." + str(i), "texto": t.strip(), "repetido": False}
        for i, t in enumerate(paginas[:240], 1)
        if len(re.findall(r"[a-zA-ZÀ-ÿ]", t)) >= 60
    ]
    return blocos, len(blocos) < len(paginas)


def ficha(chave):
    doc = html.fromstring(baixar(BASE + f"norma.aspx?id={chave}"))
    for a in doc.xpath("//a[@href]"):
        alvo = urljoin(BASE, a.get("href"))
        p = urlsplit(alvo)
        if (
            p.netloc == "legislacao.vilavelha.es.gov.br"
            and p.scheme == "https"
            and p.path.lower().startswith("/arquivo/documents/legislacao/")
            and p.path.lower().endswith((".pdf", ".tif", ".tiff", ".html", ".htm"))
        ):
            return {"original": alvo}
    return {}


def empacotar(blocos, parcial, url, tipo, sha):
    if not blocos:
        return "ocr", None, "Sem texto extraível"
    if any(IDENTIFICADOR.search(b["texto"]) for b in blocos) or PESSOAL.search(
        blocos[0]["texto"][:240]
    ):
        return "revisao", None, "Revisão antes de divulgar"
    corpo = zlib.compress(json.dumps(blocos, ensure_ascii=False).encode())
    return "parcial" if parcial else "pronto", (url, tipo, sha, corpo), ""


def processar(row):
    links = json.loads(row["links"])
    if not links:
        try:
            links = ficha(row["id"])
        except Exception as exc:
            return "erro", None, type(exc).__name__
        if not links:
            return "sem_arquivo", None, "Sem documento na ficha"
    problemas = []
    for tipo in ("compilado", "completo", "original"):
        url = links.get(tipo)
        if not url:
            continue
        try:
            raw = baixar(url, 40_000_000 if tipo == "original" else 14_000_000)
            sha = sha256(raw).hexdigest()
            if sha == row["sha"] and row["corpo_ok"] and url == row["documento"]:
                return "atual", None, ""
            if raw.startswith((b"II*\x00", b"MM\x00*")):
                return "ocr", None, "Imagem TIFF"
            pdf = tipo == "original" and not urlsplit(url).path.lower().endswith((".htm", ".html"))
            blocos, parcial = extrair(pdf, raw, row["id"])
            return empacotar(blocos, parcial, url, tipo, sha)
        except Exception as exc:
            motivo = str(exc)[:40] if type(exc) is ValueError else type(exc).__name__
            problemas.append(tipo + " " + motivo)
            if "429" in motivo or "503" in motivo or "403" in motivo:
                break
    if problemas and all("Aviso sem documento" in p for p in problemas):
        return "aviso", None, "Aviso municipal sem documento"
    return "erro", None, " / ".join(problemas)


def salvar(db, row, resposta):
    estado, dados, motivo = resposta
    if estado in ("ocr", "sem_arquivo"):
        ementa = db.execute("SELECT ementa FROM catalogo WHERE id=?", (row["id"],)).fetchone()
        if ementa and AVISO.fullmatch(ementa[0].strip()):
            estado, motivo = "aviso", "Aviso municipal sem documento"
    args = [agora(), row["id"], row["hash_meta"]]
    if dados:
        db.execute(
            """UPDATE catalogo SET documento=?,formato=?,sha=?,corpo=?,status=?,motivo='',
                      tentar_em=0,falhas=0,ultima_leitura=? WHERE id=? AND hash_meta=?""",
            (*dados, estado, *args),
        )
    elif estado == "atual":
        db.execute(
            """UPDATE catalogo SET status=CASE WHEN status='parcial' THEN 'parcial' ELSE 'pronto' END,
                      falhas=0,tentar_em=0,motivo='',ultima_leitura=? WHERE id=? AND hash_meta=?""",
            args,
        )
    else:
        atraso = min(86400, 120 * 2 ** min(row["falhas"], 10)) if estado == "erro" else 0
        db.execute(
            """UPDATE catalogo SET status=?,motivo=?,falhas=falhas+1,tentar_em=?,ultima_leitura=?
                      WHERE id=? AND hash_meta=?""",
            (estado, motivo, int(time.time()) + atraso, *args),
        )


def revalidar(db, pool):
    """Relê uma fração diária dos documentos mesmo que a ficha não tenha mudado."""
    hoje = date.fromisoformat(agora()[:10])
    itens = db.execute(
        """SELECT id,links,hash_meta,sha,documento,corpo IS NOT NULL AS corpo_ok,falhas
        FROM catalogo WHERE ativo=1 AND restrita=0 AND status IN ('pronto','parcial','sem_arquivo','revisao','aviso')
        AND substr(ultima_leitura,1,10)<? AND id%30=? ORDER BY id""",
        (hoje.isoformat(), hoje.toordinal() % 30),
    ).fetchall()
    erros = 0
    for item, resposta in zip(itens, pool.map(processar, itens)):
        if resposta[0] == "erro":
            erros += 1
            continue
        with db:
            salvar(db, item, resposta)
    registrar(db, "revalidacao", json.dumps(dict(data=agora(), lidos=len(itens), erros=erros)))
    print("Revalidação", len(itens), "arquivos,", erros, "falhas")


def revisar_pendencias():
    """Reclassifica avisos explícitos e tenta os documentos que excederam o limite anterior."""
    with closing(banco()) as db:
        avisos = [
            (agora(), r["id"])
            for r in db.execute(
                "SELECT id,ementa FROM catalogo WHERE ativo=1 AND restrita=0 AND status IN ('ocr','sem_arquivo')"
            )
            if AVISO.fullmatch(r["ementa"].strip())
        ]
        with db:
            db.executemany(
                """UPDATE catalogo SET status='aviso',motivo='Aviso municipal sem documento',
              tentar_em=0,ultima_leitura=? WHERE id=? AND status IN ('ocr','sem_arquivo')""",
                avisos,
            )
        print("Avisos da fonte", len(avisos))
        curtos = db.execute("""SELECT id,links,hash_meta,sha,documento,corpo IS NOT NULL AS corpo_ok,falhas
          FROM catalogo WHERE ativo=1 AND restrita=0 AND status='ocr' AND motivo='ValueError'""").fetchall()
        for item in curtos:
            resultado = processar(item)
            if resultado[0] == "aviso":
                with db:
                    salvar(db, item, resultado)
                print("Aviso no arquivo", item["id"])
        itens = db.execute("""SELECT id,links,hash_meta,sha,documento,corpo IS NOT NULL AS corpo_ok,falhas
          FROM catalogo WHERE ativo=1 AND restrita=0 AND status='erro' AND
          (motivo LIKE '%documento grande%' OR motivo LIKE '%PDF extenso%' OR
           motivo LIKE '%HTML sem texto reconhecível%')""").fetchall()
        for item in itens:
            resposta = processar(item)
            with db:
                salvar(db, item, resposta)
            print(item["id"], resposta[0], flush=True)


def rodar(aguardar=False, reler=False):
    with closing(banco()) as db, ThreadPoolExecutor(max_workers=3) as pool:
        registrar(db, "inicio_textos", agora())
        vazios = 0
        feitos = 0
        while True:
            itens = db.execute(
                """SELECT id,links,hash_meta,sha,documento,corpo IS NOT NULL AS corpo_ok,falhas
                FROM catalogo WHERE ativo=1 AND restrita=0 AND status IN ('fila','erro') AND tentar_em<=?
                ORDER BY CASE WHEN id IN (8509,9847,11006,50708,15757,15991,16146,13898) THEN 0
                WHEN tipo=2 THEN 1 WHEN tipo=3 THEN 2 WHEN tipo=4 THEN 3 WHEN tipo=1 THEN 4 ELSE 5 END,
                ano DESC,id DESC LIMIT 36""",
                (int(time.time()),),
            ).fetchall()
            if not itens:
                vazios += 1
                if not aguardar or vazios >= 8:
                    break
                time.sleep(10)
                continue
            vazios = 0
            for item, resposta in zip(itens, pool.map(processar, itens)):
                with db:
                    salvar(db, item, resposta)
                feitos += 1
            registrar(db, "progresso_textos", agora())
            if feitos % 180 == 0 or feitos <= 36:
                print(agora(), feitos, "processados", flush=True)
        if reler:
            revalidar(db, pool)
        registrar(db, "fim_textos", agora())


if __name__ == "__main__":
    import sys

    if "--revisar-pendencias" in sys.argv:
        revisar_pendencias()
    else:
        rodar("--aguardar" in sys.argv, "--revalidar" in sys.argv)

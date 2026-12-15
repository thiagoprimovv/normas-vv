"""Lê digitalizações em português. Usa uma fila independente e um processo por página."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import zlib
from contextlib import closing
from io import BytesIO
from pathlib import Path

from pypdf import PdfReader

from coleta import agora, banco, registrar
from textos import baixar, empacotar, ficha, salvar


def executar(*args):
    return subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "OMP_THREAD_LIMIT": "1"},
        timeout=90,
        check=True,
    ).stdout


def reconhecer(raw, originais=()):
    pdf = raw.startswith(b"%PDF")
    if not pdf and not raw.startswith((b"II*\x00", b"MM\x00*")):
        raise ValueError("Formato não reconhecido")
    paginas = len(PdfReader(BytesIO(raw)).pages) if pdf else 1
    blocos = list(originais)
    lidas = {b["artigo"] for b in originais}
    pendentes = [n for n in range(1, paginas + 1) if "p." + str(n) not in lidas]
    with tempfile.TemporaryDirectory() as pasta:
        fonte = Path(pasta) / ("fonte.pdf" if pdf else "fonte.tif")
        fonte.write_bytes(raw)
        imagem = Path(pasta) / "pagina"
        for n in pendentes[:40]:
            alvo = fonte
            if pdf:
                executar(
                    "pdftoppm",
                    "-singlefile",
                    "-gray",
                    "-scale-to",
                    "2450",
                    "-f",
                    str(n),
                    "-l",
                    str(n),
                    str(fonte),
                    str(imagem),
                )
                alvo = imagem.with_suffix(".pgm")
            txt = (
                executar("tesseract", str(alvo), "stdout", "-l", "por", "--dpi", "250")
                .decode()
                .strip()
            )
            if len(re.findall(r"[A-Za-zÀ-ÿ]", txt)) >= 60:
                blocos.append(
                    dict(artigo="p." + str(n) if pdf else "texto", texto=txt, repetido=False)
                )
    if pdf:
        blocos.sort(key=lambda b: int(b["artigo"][2:]))
    return blocos, len(blocos) < paginas


def processar(r):
    links = json.loads(r["links"]) or ficha(r["id"])
    url = links.get("original")
    if not url:
        raise ValueError("Sem imagem disponível")
    raw = baixar(url, 40_000_000)
    sha = hashlib.sha256(raw).hexdigest()
    originais = []
    if r["status"] == "parcial" and r["sha"] == sha and r["corpo"]:
        originais = json.loads(zlib.decompress(r["corpo"]))
    blocos, parcial = reconhecer(raw, originais)
    if len(blocos) == len(originais):
        raise ValueError("OCR inconclusivo")
    return empacotar(blocos, parcial, url, "ocr", sha)


def rodar():
    with closing(banco()) as db:
        registrar(db, "inicio_ocr", agora())
        total = 0
        while True:
            r = db.execute(
                """SELECT id,links,hash_meta,falhas,status,sha,corpo FROM catalogo WHERE ativo=1 AND restrita=0
                            AND (status='ocr' OR (status='parcial' AND formato='original')) AND tentar_em<=?
                            ORDER BY tipo=6,ano DESC,id DESC LIMIT 1""",
                (int(time.time()),),
            ).fetchone()
            if r is None:
                break
            try:
                resposta = processar(r)
                with db:
                    salvar(db, r, resposta)
            except Exception as erro:
                with db:
                    db.execute(
                        """UPDATE catalogo SET tentar_em=?,motivo=?,falhas=falhas+1
                               WHERE id=? AND hash_meta=?""",
                        (
                            int(time.time()) + 86400 * 7,
                            type(erro).__name__,
                            r["id"],
                            r["hash_meta"],
                        ),
                    )
            total += 1
            if total % 10 == 0:
                registrar(db, "progresso_ocr", agora())
                print(agora(), total, "processados pelo OCR", flush=True)
        registrar(db, "fim_ocr", agora())


if __name__ == "__main__":
    rodar()

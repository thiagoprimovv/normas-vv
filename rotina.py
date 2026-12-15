"""Supervisor do host Linux. Não monta chaves, credenciais nem o socket Docker nos coletores."""

import fcntl
import os
import sqlite3
import subprocess
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
DADOS = RAIZ / "dados"
PUBLICO = RAIZ / "publico"
BASE = DADOS / "coleta.db"
FUSO = timezone(timedelta(hours=-3))
IMAGEM = os.getenv("IMAGEM_NORMAS", "normas-vv:0.3")


def rodando(nome):
    saida = subprocess.check_output(
        ["docker", "ps", "--filter", "name=^/normas-vv-" + nome + "$", "--format", "{{.Names}}"],
        text=True,
    )
    return "normas-vv-" + nome in saida.splitlines()


def executar(nome, script, *args, tarefa=False, cpus="0.55"):
    comando = [
        "docker",
        "run",
        "--rm",
        "--name",
        "normas-vv-" + nome,
        "--memory",
        "480m",
        "--cpus",
        cpus,
        "--pids-limit",
        "64",
        "--cap-drop",
        "ALL",
        "--security-opt",
        "no-new-privileges",
        "--read-only",
        "--tmpfs",
        "/tmp:rw,size=64m",
        "--log-opt",
        "max-size=5m",
        "--log-opt",
        "max-file=2",
        "-v",
        str(RAIZ / "app") + ":/app:ro",
        "-v",
        str(DADOS) + ":/dados",
    ]
    if script == "publicar.py":
        comando.extend(["--network", "none", "-v", str(PUBLICO) + ":/publico"])
    if tarefa:
        comando.append("-d")
    print(datetime.now(FUSO).isoformat(), script, args, flush=True)
    subprocess.run(comando + [IMAGEM, "python", script, *args], check=True)


def pendencias():
    with closing(sqlite3.connect(BASE.as_uri() + "?mode=ro", uri=True, timeout=40)) as db:
        estado = dict(db.execute("SELECT chave,valor FROM estado"))
        ativos = dict(db.execute("SELECT tipo,count(*) FROM catalogo WHERE ativo=1 GROUP BY tipo"))
        esperado = dict(db.execute("SELECT tipo,total FROM indice"))
        falha = db.execute("SELECT 1 FROM lotes WHERE erro IS NOT NULL LIMIT 1").fetchone()
        completo = (
            bool(esperado)
            and ativos == esperado
            and not falha
            and estado.get("fim_catalogo", "") >= estado.get("inicio_catalogo", "")
        )
        ler, ocr, recente = db.execute(
            """
            SELECT sum(status IN ('fila','erro') AND tentar_em<=?),
             sum((status='ocr' OR (status='parcial' AND formato='original')) AND tentar_em<=?),
             max(ultima_leitura)
             FROM catalogo WHERE ativo=1 AND restrita=0""",
            (int(time.time()), int(time.time())),
        ).fetchone()
        marca = max(recente or "", estado.get("fim_catalogo", ""))
        return completo, ler, ocr, marca


def ciclo(diario):
    if rodando("geral") or rodando("sincronizar"):
        print("Catálogo ocupado")
        return
    completo = BASE.exists() and pendencias()[0]
    tentativa = DADOS / "tentativa"
    reler = DADOS / "revalidar"
    if diario or (
        not completo and (not tentativa.exists() or time.time() - tentativa.stat().st_mtime > 3600)
    ):
        tentativa.touch()
        executar("sincronizar", "coleta.py", "--recentes")
        reler.touch()
    if not BASE.exists():
        return
    completo, ler, ocr, marca = pendencias()
    if (ler or reler.exists()) and not rodando("leitura") and not rodando("extrair"):
        args = ["--revalidar"] if reler.exists() else []
        executar("extrair", "textos.py", *args, tarefa=True)
        reler.unlink(missing_ok=True)
    if ocr and not rodando("ocr"):
        executar("ocr", "digitalizados.py", tarefa=True, cpus="0.40")
    publicado = DADOS / "ultima_publicacao"
    anterior = publicado.read_text().strip() if publicado.exists() else ""
    if completo and (marca > anterior or not (PUBLICO / "normas.sqlite3").is_file()):
        executar("publicar", "publicar.py")
        publicado.write_text(marca, encoding="utf-8")
    print(
        "Catálogo conferido",
        completo,
        "Leituras disponíveis",
        ler,
        "Digitalizações disponíveis",
        ocr,
    )
    if not completo:
        raise SystemExit("Catálogo pendente. Última publicação preservada.")


if __name__ == "__main__":
    with open(DADOS / "atualizacao.lock", "a") as trava:
        fcntl.flock(trava, fcntl.LOCK_EX)
        ciclo("--diario" in sys.argv)

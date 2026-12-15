"""API aberta. Montar somente o diretório de publicação, em modo de leitura."""

import os
import sqlite3
from contextlib import closing
from functools import partial
from pathlib import Path

import anyio
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Route

import busca

RAIZ = "/normas-vv/"
ARQUIVO = Path(os.getenv("PUBLICO", "publico")) / "normas.sqlite3"


def consulta(request):
    try:
        with closing(busca.abrir(ARQUIVO)) as db:
            q = request.query_params
            if request.url.path.endswith("/cobertura"):
                return JSONResponse(
                    busca.cobertura(db), headers={"Cache-Control": "public, max-age=60"}
                )
            if "chave" in request.path_params:
                if q.get("gerado") != busca.cobertura(db)["gerado"]:
                    return JSONResponse(
                        {"erro": "Índice atualizado. Repita a pesquisa."}, status_code=409
                    )
                return JSONResponse(
                    busca.trecho(db, request.path_params["chave"], int(q.get("inicio", 0)))
                )
            filtros = {k: int(q[k]) for k in ("tipo", "ano", "id_norma", "inicio") if q.get(k)}
            return JSONResponse(
                busca.consultar(
                    db,
                    q.get("q", ""),
                    q.get("campo", "todos"),
                    situacao=q.get("situacao") or None,
                    **filtros,
                )
            )
    except (ValueError, OverflowError):
        return JSONResponse(
            {"erro": "Confira os filtros, o número ou a expressão pesquisada."}, status_code=400
        )
    except sqlite3.Error:
        return JSONResponse(
            {"erro": "Índice temporariamente indisponível. Tente uma busca mais específica."},
            status_code=503,
        )


async def atender(request):
    # Limita o número de leituras de SQLite em paralelo, inclusive em consultas frequentes.
    if not hasattr(request.app.state, "limite"):
        request.app.state.limite = anyio.CapacityLimiter(4)
    return await anyio.to_thread.run_sync(
        partial(consulta, request), limiter=request.app.state.limite
    )


async def download(request):
    p = ARQUIVO.with_suffix(".sha256") if request.url.path.endswith(".sha256") else ARQUIVO
    return FileResponse(
        p,
        filename=p.name,
        media_type="text/plain" if p.suffix == ".sha256" else "application/vnd.sqlite3",
        headers={"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff"},
    )


app = Starlette(
    routes=[
        Route(RAIZ + "cobertura", atender),
        Route(RAIZ + "pesquisa", atender),
        Route(RAIZ + "trechos/{chave:int}", atender),
        Route(RAIZ + "normas.sqlite3", download),
        Route(RAIZ + "normas.sha256", download),
    ],
    middleware=[Middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["GET", "HEAD"])],
)

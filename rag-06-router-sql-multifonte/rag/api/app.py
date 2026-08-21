"""Fábrica do app HTTP.

Um único lugar monta o app: middleware, tratadores de erro e rotas. Rota nova =
arquivo em `routes/` + uma linha na tupla lá embaixo.

Publica **exatamente** as quatro rotas do contrato compartilhado: `POST /ask`,
`POST /ingest`, `GET /health` e `GET /capabilities`. Nenhuma rota, campo
obrigatório ou status fora da 1.3.0 (ADR-006) — os extras deste projeto (a rota
escolhida, a fonte citada, o SQL executado) vivem em `Answer.meta`, que é onde o
próprio contrato os autorizou.

`serve.py` importa daqui e não de outro lugar.
"""

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from . import error_handlers
from .routes import ask, ingest, meta

#: Versão do contrato compartilhado que este backend serve. É a vigente em
#: `main` (ADR-006); a resposta é superconjunto ESTRITO dela, e um consumidor
#: ignora `meta` sem perceber diferença.
CONTRACT_VERSION = "1.3.0"

# O frontend genérico roda em outra porta (Vite usa 5173), e o navegador exige
# CORS. Restrito a localhost: é ferramenta de estudo local, não serviço exposto.
ORIGENS_LOCAIS = r"http://(localhost|127\.0\.0\.1):\d+"


def create_app() -> FastAPI:
    """Monta o app: middleware, tratadores de erro e rotas.

    Fábrica, e não módulo com `app = FastAPI()` no topo, porque os testes
    precisam de uma instância nova por caso (cada uma com os seus dublês em
    `dependency_overrides`) e o uvicorn aceita `--factory`.
    """
    app = FastAPI(
        title="rag-06-router-sql-multifonte",
        version=CONTRACT_VERSION,
        summary="Roteador multi-fonte: documentos (pgvector), banco (Text-to-SQL) ou web.",
        description=(
            "Implementa ../docs/contracts/rag-api.yaml 1.3.0. A rota escolhida, "
            "a fonte citada e o SQL executado são publicados em `Answer.meta`."
        ),
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origin_regex=ORIGENS_LOCAIS,
        allow_methods=["GET", "POST"],
        allow_headers=["*"],
    )

    error_handlers.register(app)

    for module in (meta, ask, ingest):
        app.include_router(module.router)

    return app

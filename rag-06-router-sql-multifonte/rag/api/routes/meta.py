"""GET /health e GET /capabilities.

As duas rotas que o frontend chama antes de habilitar a interface. Baratas e sem
efeito colateral: nenhuma gasta chamada paga.
"""

from pathlib import Path
from typing import Any

from fastapi import APIRouter

from ..dependencies import Properties, Repository
from ..descriptor import CAPABILITIES

router = APIRouter()

STATUS_OK = "ok"
STATUS_DEGRADED = "degraded"


@router.get("/health")
def health(properties: Properties, repository: Repository) -> dict[str, Any]:
    """O processo está de pé, e as fontes estão prontas?

    Reporta duas fontes estruturadas: a coleção pgvector (caminho documentos) e o
    `data/vendas.db` (caminho banco). Índice vazio ou banco ausente é `degraded`
    (200), com a receita em `degraded_reason` (campo da 1.3.0): o serviço está de
    pé, e a receita é diferente da de um backend fora do ar.

    Se o Postgres estiver FORA, `existing_count()` levanta
    `ServiceUnavailableException`, que o tratador transforma em 503: aí sim a
    dependência externa está fora do ar, como o contrato prevê.
    """
    indexed = repository.existing_count()
    sqlite_ok = Path(properties.sqlite_path).is_file()

    reasons: list[str] = []
    if indexed == 0:
        reasons.append("coleção pgvector vazia: rode `python ingest.py`")
    if not sqlite_ok:
        reasons.append("data/vendas.db ausente: rode `python seed.py`")

    payload: dict[str, Any] = {
        "status": STATUS_OK if not reasons else STATUS_DEGRADED,
        "project": CAPABILITIES["project"],
        "indexed_chunks": indexed,
        "embedding_model": properties.embedding_model,
        "embedding_dimensions": properties.embedding_dimensions,
    }
    if reasons:
        payload["degraded_reason"] = "; ".join(reasons)
    return payload


@router.get("/capabilities")
def capabilities() -> dict[str, Any]:
    """O que este backend sabe fazer e quais parâmetros aceita.

    Sem dependência nenhuma: o frontend precisa poder descobrir a forma da
    interface mesmo sem índice e sem chave.
    """
    return CAPABILITIES

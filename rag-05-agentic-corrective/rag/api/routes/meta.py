"""GET /health e GET /capabilities.

As duas rotas que o frontend chama antes de habilitar a interface. Baratas e sem
efeito colateral: nenhuma delas gasta chamada paga.
"""

from typing import Any

from fastapi import APIRouter

from ..dependencies import HealthyProperties, Repository
from ..descriptor import CAPABILITIES

router = APIRouter()

STATUS_OK = "ok"
STATUS_DEGRADED = "degraded"


@router.get("/health")
def health(properties: HealthyProperties, repository: Repository) -> dict[str, Any]:
    """O processo está de pé, e há índice para consultar?

    São duas perguntas, e o contrato reserva respostas diferentes para elas. Se
    o armazém não responde, `HealthyProperties` já falhou com 503 antes desta
    função rodar. Chegar aqui significa que ele responde — e então índice
    AUSENTE é 200 com `degraded`, nunca erro: o serviço está de pé, o relatório é
    o produto desta rota, e a receita ("rode a ingestão") é diferente da de um
    backend fora do ar.

    `indexed_chunks` sai 0 no estado degradado, e isso não é um valor inventado:
    é a contagem verdadeira de um índice que não existe.
    """
    indexed = repository.existing_count()
    return {
        "status": STATUS_OK if repository.exists() and indexed > 0 else STATUS_DEGRADED,
        "project": CAPABILITIES["project"],
        "indexed_chunks": indexed,
        "embedding_model": properties.embedding_model,
        "embedding_dimensions": properties.embedding_dimensions,
    }


@router.get("/capabilities")
def capabilities() -> dict[str, Any]:
    """O que este backend sabe fazer e quais parâmetros aceita.

    Sem dependência nenhuma, de propósito: o frontend precisa poder descobrir a
    forma da interface mesmo sem índice e sem chave. Exigir configuração aqui
    deixaria a tela em branco quando ela deveria mostrar "backend no ar, índice
    indisponível".
    """
    return CAPABILITIES

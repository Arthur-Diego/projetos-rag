"""Tradução de exceção de domínio em status HTTP.

Um lugar só, e é o que impede cada rota de inventar o seu próprio código. A
lista abaixo é a matriz de erros da seção 6 do FDD, executável.

Toda resposta de erro sai no formato `Problem` do contrato, com `detail` dizendo
o que fazer. Traceback nunca chega ao cliente.

**`code` só aparece onde o FDD nomeia um** (`CONFIG_MISSING`, `GRAPH_LIMIT`,
`SERVICE_UNAVAILABLE`). Para 409 e 422 ele é omitido: o campo é opcional no
contrato, e inventar um rótulo criaria vocabulário que nenhum documento define e
que algum cliente acabaria por comparar.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..exceptions import (
    EmptyCorpusException,
    EmptyIndexException,
    GraphLimitException,
    InvalidConfigurationException,
    InvalidParameterException,
    RagException,
    ServiceUnavailableException,
)
from ..presenter.json_presenter import JsonPresenter

# exceção -> (status, título, código do contrato). A busca para na PRIMEIRA que
# casar por `isinstance`, então a ordem vai da mais específica para a mais geral.
_MAPPING: list[tuple[type[RagException], int, str, str | None]] = [
    (EmptyIndexException, 409, "Índice vazio", None),
    (EmptyCorpusException, 422, "Corpus vazio", None),
    (InvalidParameterException, 422, "Parâmetro inválido", None),
    (ServiceUnavailableException, 503, "Serviço indisponível", "SERVICE_UNAVAILABLE"),
    # Backstop dos ciclos. 500 e não 422: o pedido do cliente estava correto, e
    # chegar aqui significa que uma aresta condicional deixou de consultar um
    # teto do ADR-004 — defeito deste código, não do chamador.
    (GraphLimitException, 500, "Limite do grafo excedido", "GRAPH_LIMIT"),
    # Por último: é a mais genérica das configuráveis.
    (InvalidConfigurationException, 500, "Configuração ausente", "CONFIG_MISSING"),
]


def register(app: FastAPI) -> None:
    presenter = JsonPresenter()

    async def handle(_: Request, exc: Exception) -> JSONResponse:
        for kind, status, title, code in _MAPPING:
            if isinstance(exc, kind):
                return JSONResponse(
                    status_code=status,
                    content=presenter.problem(title, str(exc), code),
                )
        # `RagException` nova que ninguém mapeou. 500 é honesto: o defeito é a
        # ausência da linha na tabela acima, não o pedido do cliente.
        return JSONResponse(
            status_code=500,
            content=presenter.problem("Erro interno", str(exc), "UNMAPPED"),
        )

    app.add_exception_handler(RagException, handle)

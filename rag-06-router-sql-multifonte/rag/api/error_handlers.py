"""Tradução de exceção de domínio em status HTTP.

Um lugar só, e é o que impede cada rota de inventar o seu próprio código. A lista
abaixo é a matriz de erros da seção 6 do FDD, executável.

Toda resposta de erro sai no formato `Problem` do contrato, com `detail` dizendo
o que fazer. Traceback nunca chega ao cliente.

`UnsafeSqlError` NÃO está aqui: ela nunca chega à camada HTTP (é capturada dentro
do laço de autocorreção do Text-to-SQL). Se um dia aparecesse aqui, cairia no 500
genérico — e isso seria o sintoma certo de um vazamento indevido.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from ..exceptions import (
    EmptyCorpusException,
    EmptyIndexException,
    InvalidConfigurationException,
    InvalidParameterException,
    RagException,
    ServiceUnavailableException,
)
from ..presenter.json_presenter import JsonPresenter

# exceção -> (status, título, código do contrato). Para na PRIMEIRA que casar por
# `isinstance`, então a ordem vai da mais específica para a mais geral.
_MAPPING: list[tuple[type[RagException], int, str, str | None]] = [
    (EmptyIndexException, 409, "Índice vazio", None),
    (EmptyCorpusException, 422, "Corpus vazio", None),
    (InvalidParameterException, 422, "Parâmetro inválido", None),
    (ServiceUnavailableException, 503, "Serviço indisponível", "SERVICE_UNAVAILABLE"),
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
        # `RagException` nova que ninguém mapeou (ex.: `UnsafeSqlError` vazando).
        # 500 é honesto: o defeito é a ausência da linha acima ou um vazamento,
        # não o pedido do cliente.
        return JSONResponse(
            status_code=500,
            content=presenter.problem("Erro interno", str(exc), "UNMAPPED"),
        )

    app.add_exception_handler(RagException, handle)

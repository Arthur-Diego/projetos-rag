"""POST /ask — pergunta, roteada para documentos, banco ou web.

A rota faz três coisas: valida a borda, monta o que depende do corpo e apresenta.
**Nenhuma lógica de roteamento aqui** — a classificação e o despacho são do
`graph/`.

**Não há pré-checagem de índice vazio.** Ao contrário do rag-05, o 409 do índice
de documentos NÃO é verificado aqui: uma pergunta roteada para `banco` ou `web`
não toca o pgvector, e sondá-lo à toa transformaria um índice vazio em erro para
perguntas que não dependem dele. O 409 acontece dentro do grafo, no nó
`retrieve_docs`, e só quando a rota escolhida é `documentos`.
"""

from typing import Any

from fastapi import APIRouter

from ...config import DEFAULT_K
from ...exceptions import InvalidParameterException
from ...service.retrieval import PgVectorRetrievalService
from ..dependencies import Graphs, Presenter, Repository, read_int
from ..schemas import AskRequest

router = APIRouter()


@router.post("/ask")
def ask(
    body: AskRequest,
    repository: Repository,
    graphs: Graphs,
    presenter: Presenter,
) -> dict[str, Any]:
    """Executa o grafo e devolve o `Answer` da 1.3.0, com os extras em `meta`.

    Usa `ask()` e não `stream()`: o `stream()` existe para a CLI mostrar o
    caminho enquanto ele acontece, e uma resposta HTTP só é entregue no fim de
    qualquer jeito. O caminho percorrido chega ao cliente por `meta.steps`.
    """
    if not body.question.strip():
        # Validado aqui, e não no modelo Pydantic: o 422 precisa sair no formato
        # `Problem` do contrato, e o erro de validação do framework não sai.
        raise InvalidParameterException(
            "a pergunta não pode ser vazia.\n"
            "       mande algo em `question`, por exemplo: "
            '{"question": "Quantos pedidos foram cancelados em março?"}'
        )

    k = read_int(body.options, "k", DEFAULT_K)
    # Valida `k` (1 a 20) antes de qualquer chamada paga. O serviço de busca é do
    # caminho documentos; nos caminhos banco e web ele existe mas não é usado.
    retrieval = PgVectorRetrievalService(repository, k=k)

    return presenter.answer(graphs(retrieval).ask(body.question))

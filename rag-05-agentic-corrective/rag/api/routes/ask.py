"""POST /ask — pergunta ao corpus, pelo grafo corretivo.

A rota faz três coisas: valida a borda, monta o que depende do corpo e
apresenta. **Nenhuma lógica de RAG aqui** — os ciclos, os tetos e as decisões
são do `graph/`.

A ORDEM das quatro primeiras operações é a matriz de erros da seção 6 do FDD
executável, e ela vai do mais barato para o mais caro:

1. pergunta vazia -> 422, sem tocar em nada;
2. `k` de tipo errado -> 422, sem tocar em nada;
3. `k` fora de 1 a 20 -> 422, na construção do `VectorRetrievalService`;
4. índice ausente -> 409, uma checagem de arquivo local;

e só depois disso a primeira chamada PAGA (o embedding da pergunta) acontece.
Num projeto com dois ciclos isso importa mais que nos irmãos: entrar no grafo
com parâmetro inválido não custaria uma chamada, custaria até três rodadas.
"""

from typing import Any

from fastapi import APIRouter

from ...config import DEFAULT_K
from ...exceptions import InvalidParameterException
from ...service.retrieval import VectorRetrievalService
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
    """Executa o grafo e devolve o `Answer` da 1.2.0, com os extras em `meta`.

    Usa `ask()` e não `stream()`: o `stream()` existe para a CLI mostrar o
    caminho enquanto ele acontece, e uma resposta HTTP só é entregue no fim de
    qualquer jeito. O caminho percorrido chega ao cliente por `meta.steps`, que
    é a mesma trilha vista pelo terminal.
    """
    if not body.question.strip():
        # Validado aqui, e não no modelo Pydantic: o 422 precisa sair no formato
        # `Problem` do contrato, e o erro de validação do framework não sai.
        raise InvalidParameterException(
            "a pergunta não pode ser vazia.\n"
            "       mande algo em `question`, por exemplo: "
            '{"question": "Quem é o professor de Poções?"}'
        )

    k = read_int(body.options, "k", DEFAULT_K)
    retrieval = VectorRetrievalService(repository, k=k)

    # Antes de qualquer chamada paga: índice ausente é 409, e não três rodadas
    # de grafo para descobrir que não havia o que buscar.
    repository.require_index()

    return presenter.answer(graphs(retrieval).ask(body.question))

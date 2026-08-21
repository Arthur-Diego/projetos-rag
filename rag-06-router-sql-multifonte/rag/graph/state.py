"""O contrato do grafo: o que circula entre os nós, e o que sai no fim.

`RouterState` é `TypedDict` porque é assim que o LangGraph declara canais: as
chaves com `Annotated[..., reducer]` viram canais com regra de combinação
(`steps` acumula, os tempos somam), e as demais são substituídas pelo último nó
que as escreveu.

`total=False` em todas: cada nó devolve um estado PARCIAL, com as chaves que ele
mesmo escreveu. Ao contrário do rag-05, este grafo NÃO tem ciclo: cada nó de
fonte roda no máximo uma vez. Os reducers de soma continuam por consistência e
pela regra de omissão ("não rodou" = chave ausente), não porque haja acúmulo.
"""

import operator
from typing import Annotated, TypedDict

from ..domain.models import (
    Answer,
    AnswerMeta,
    Destination,
    RetrievedChunk,
    SqlOutcome,
    Timings,
)
from ..service.retrieval import to_hits


def sum_seconds(current: float | None, new: float | None) -> float | None:
    """Reducer dos tempos: `None` significa "não rodou", e some quando há valor.

    Sem ciclo cada estágio roda uma vez, então "somar" quase sempre é só
    "escrever". Mas a semântica de `None` = ausente é o que faz o tempo do
    estágio que não rodou sair OMITIDO da resposta, em vez de virar 0.0.
    """
    if new is None:
        return current
    return (current or 0.0) + new


class RouterState(TypedDict, total=False):
    """Tudo que os nós leem e escrevem durante uma execução.

    Campos e quem os escreve:

    - `question`: a pergunta do usuário.
    - `route` / `route_reason`: a decisão do nó `route`, lida pela aresta
      `despachar` e publicada em `meta`.
    - `documents`: os trechos vigentes. `retrieve_docs` (pgvector) ou
      `web_search` (Tavily) os escreve; o caminho banco não usa.
    - `sql_outcome`: o resultado do Text-to-SQL (query, linhas, tentativas,
      erro). Só o nó `text_to_sql` escreve.
    - `answer` / `refused`: o texto e se foi recusa, escritos por `synthesize`.
    - `source_used`: rótulo da fonte citada, para `meta.source`.
    - `steps`: a trilha barata (ADR-005), acumulada com `operator.add`.
    - `*_s`: os tempos por estágio, combinados por `sum_seconds`.
    """

    question: str
    route: Destination
    route_reason: str
    documents: tuple[RetrievedChunk, ...]
    sql_outcome: SqlOutcome | None
    answer: str
    refused: bool
    source_used: str
    steps: Annotated[list[str], operator.add]

    # -- Tempos do contrato (`Answer.timings`) -------------------------------
    search_s: Annotated[float | None, sum_seconds]
    generation_s: Annotated[float | None, sum_seconds]

    # -- Tempo que o contrato não prevê (`Answer.meta`) ----------------------
    route_s: Annotated[float | None, sum_seconds]


def initial_state(question: str) -> RouterState:
    """O estado com que toda execução começa."""
    return {
        "question": question,
        "documents": (),
        "sql_outcome": None,
        "steps": [],
        "refused": False,
        "source_used": "",
    }


def to_answer(state: RouterState) -> Answer:
    """Traduz o estado final no `Answer` do contrato compartilhado 1.3.0.

    Mora nesta camada, e não no apresentador nem na rota, porque a CLI e a API
    têm que publicar exatamente os mesmos números.

    `hits` sai vazio no caminho banco: o resultado do SQL é evidência tabular, e
    vai em `meta.sql`, não em `SearchHit`. `meta.sql` só aparece quando o caminho
    banco produziu uma query executada (sem erro).
    """
    route: Destination = state.get("route", "documentos")
    documents = state.get("documents", ())
    sql_outcome = state.get("sql_outcome")
    is_banco = route == "banco" and sql_outcome is not None
    # Mutuamente exclusivos: query executada preenche `sql`; teto esgotado
    # preenche `sql_error`. Fora do caminho banco os dois são omitidos.
    sql = sql_outcome.sql if is_banco and not sql_outcome.error else None  # type: ignore[union-attr]
    sql_error = sql_outcome.error if is_banco and sql_outcome.error else None  # type: ignore[union-attr]
    return Answer(
        text=state.get("answer", ""),
        refused=state.get("refused", False),
        hits=() if route == "banco" else to_hits(documents),
        timings=Timings(
            search_s=state.get("search_s") or 0.0,
            generation_s=state.get("generation_s") or 0.0,
        ),
        meta=AnswerMeta(
            route=route,
            route_reason=state.get("route_reason", ""),
            source=state.get("source_used", ""),
            steps=tuple(state.get("steps", [])),
            sql=sql,
            sql_error=sql_error,
            route_s=state.get("route_s"),
        ),
    )

"""Montagem do grafo do roteador e a fachada mínima que os entrypoints usam.

O desenho montado aqui é o do diagrama oficial
(`docs/domains/rag/diagrams/mermaid/roteador-despacho-fluxograma.mmd`):

    START → route → despachar ─┬→ retrieve_docs ─┐
                               ├→ text_to_sql   ─┤→ synthesize → END
                               └→ web_search    ─┘

**Invariante por construção** (seção 6 do FDD): rota única. A aresta `despachar`
envia a exatamente um nó de fonte, e os três convergem em `synthesize`. Não há
volta: nenhum caminho reentra num nó já visitado, então não há ciclo a limitar
(a autocorreção do SQL é um laço interno ao serviço, ADR-003, não uma aresta).
"""

from collections.abc import Iterator
from typing import Any, NamedTuple, cast

from langgraph.graph import END, START, StateGraph

from ..domain.models import Answer
from .edges import despachar
from .nodes import (
    NODE_RETRIEVE_DOCS,
    NODE_ROUTE,
    NODE_SYNTHESIZE,
    NODE_TEXT_TO_SQL,
    NODE_WEB_SEARCH,
    RouterNodes,
)
from .state import RouterState, initial_state, to_answer


class GraphEvent(NamedTuple):
    """Um nó executado, com o estado que existia logo depois dele.

    É o que o `stream()` emite e o que a CLI imprime nó a nó (seção 5 do FDD).
    Carrega o estado INTEIRO para que o último evento sirva de estado final sem
    o consumidor ter que reaplicar os reducers.
    """

    node: str
    state: RouterState


class RouterGraph:
    """O grafo compilado, com a tradução do estado final para `Answer`.

    Não é uma facade sobre o grafo (o ADR-001 recusa justamente isso): é o próprio
    grafo compilado mais a conversão do estado final no `Answer` do contrato, que
    todo chamador precisaria repetir.
    """

    def __init__(self, compiled: Any) -> None:
        self._compiled = compiled

    def ask(self, question: str) -> Answer:
        """Executa o grafo inteiro e devolve a resposta do contrato.

        Raises:
            EmptyIndexException: 409, índice de documentos vazio.
            ServiceUnavailableException: 503, OpenAI ou Postgres fora do ar.
        """
        final = self._compiled.invoke(initial_state(question))
        return to_answer(cast(RouterState, final))

    def stream(self, question: str) -> Iterator[GraphEvent]:
        """Emite um evento por nó executado, na ordem em que rodaram.

        Usa os dois modos do LangGraph ao mesmo tempo: `updates` diz QUAL nó
        acabou de rodar e `values` traz o estado já reduzido. Com um modo só, a
        CLI teria que escolher entre não saber o nome do nó ou reimplementar os
        reducers.

        O último evento carrega o estado final: `to_answer(evento.state)` é a
        resposta completa, sem reexecutar o grafo.
        """
        pending: list[str] = []
        for mode, chunk in self._compiled.stream(
            initial_state(question),
            stream_mode=["updates", "values"],
        ):
            if mode == "updates":
                pending = list(cast(dict[str, Any], chunk))
            elif pending:
                state = cast(RouterState, chunk)
                for node in pending:
                    yield GraphEvent(node=node, state=state)
                pending = []


def build_router_graph(nodes: RouterNodes) -> RouterGraph:
    """Monta, compila e devolve o grafo pronto para responder.

    Recebe os nós já construídos com seus serviços: quem escolhe entre serviço
    real e dublê é a montagem (`composition.py`), não esta função — é o que
    permite à suíte rodar o grafo COMPILADO inteiro, com a aresta de despacho de
    verdade, sem rede e sem chave.
    """
    builder: Any = StateGraph(RouterState)

    builder.add_node(NODE_ROUTE, nodes.route)
    builder.add_node(NODE_RETRIEVE_DOCS, nodes.retrieve_docs)
    builder.add_node(NODE_TEXT_TO_SQL, nodes.text_to_sql)
    builder.add_node(NODE_WEB_SEARCH, nodes.web_search)
    builder.add_node(NODE_SYNTHESIZE, nodes.synthesize)

    builder.add_edge(START, NODE_ROUTE)
    # O `path_map` não é decorativo: declara as saídas possíveis do despacho, e é
    # o que faz o LangGraph recusar na COMPILAÇÃO uma aresta para um nó
    # inexistente. Sem ele, o erro só apareceria em execução.
    builder.add_conditional_edges(
        NODE_ROUTE,
        despachar,
        {
            NODE_RETRIEVE_DOCS: NODE_RETRIEVE_DOCS,
            NODE_TEXT_TO_SQL: NODE_TEXT_TO_SQL,
            NODE_WEB_SEARCH: NODE_WEB_SEARCH,
        },
    )
    builder.add_edge(NODE_RETRIEVE_DOCS, NODE_SYNTHESIZE)
    builder.add_edge(NODE_TEXT_TO_SQL, NODE_SYNTHESIZE)
    builder.add_edge(NODE_WEB_SEARCH, NODE_SYNTHESIZE)
    builder.add_edge(NODE_SYNTHESIZE, END)

    return RouterGraph(builder.compile())

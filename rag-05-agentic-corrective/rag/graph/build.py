"""Montagem do grafo corretivo e a fachada mínima que os entrypoints usam.

O desenho montado aqui é o do diagrama oficial
(`docs/domains/rag/diagrams/mermaid/pipeline-corretivo-state.md`):

    START → retrieve → grade → decidir ─┬→ generate
                                        ├→ rewrite → retrieve (ciclo 1)
                                        └→ web_search → generate
    generate → decidir_checagem ─┬→ END (recusa)
                                 └→ check_hallucination
    check_hallucination → verificar_fundamentacao ─┬→ END
                                                   └→ generate (ciclo 2)

**Invariante por construção** (seção 6 do FDD): nenhuma execução excede 3
retrieves, 3 gerações e 1 busca web. Os dois ciclos são os únicos caminhos de
volta do grafo, e cada um deles passa obrigatoriamente por uma aresta que
compara um contador com o seu teto. O `web_search` não tem volta nenhuma: ele
só é alcançado pela saída de esgotamento do `decidir` e segue direto a
`generate`.
"""

from collections.abc import Iterator
from typing import Any, Final, NamedTuple, cast

from langgraph.errors import GraphRecursionError
from langgraph.graph import END, START, StateGraph

from ..config import RagProperties
from ..domain.models import Answer
from ..exceptions import GraphLimitException
from .edges import GraphEdges
from .nodes import (
    NODE_CHECK_HALLUCINATION,
    NODE_GENERATE,
    NODE_GRADE,
    NODE_RETRIEVE,
    NODE_REWRITE,
    NODE_WEB_SEARCH,
    GraphNodes,
)
from .state import GraphState, initial_state, to_answer

#: Folga sobre o pior caso calculado. Existe porque o `recursion_limit` é
#: BACKSTOP e não mecanismo: apertá-lo até o número exato faria uma execução
#: legítima do caminho mais longo morrer com 500 na primeira vez que um nó
#: fosse acrescentado ao grafo.
RECURSION_MARGIN: Final = 5


class GraphEvent(NamedTuple):
    """Um nó executado, com o estado que existia logo depois dele.

    É o que o `stream()` emite e o que a CLI imprime nó a nó (seção 5 do FDD).
    Carrega o estado INTEIRO, e não só o trecho que o nó escreveu, para que o
    último evento sirva de estado final sem que o consumidor tenha que reaplicar
    os reducers por conta própria.
    """

    node: str
    state: GraphState


def recursion_limit_for(properties: RagProperties) -> int:
    """O backstop do LangGraph, derivado dos tetos e não chutado.

    Conta os passos do pior caminho possível: uma rodada de `retrieve`+`grade`
    por tentativa, uma reescrita por tentativa gasta, a busca web, e um
    `generate`+`check` por geração. Derivar em vez de fixar mantém a promessa do
    ADR-004 verdadeira se algum dia os tetos mudarem — um literal aqui viraria o
    teto REAL sem que o `config.py` soubesse.
    """
    rounds = properties.max_attempts + 1
    generations = properties.max_regeneration_attempts + 1
    worst_case = (2 * rounds) + properties.max_attempts + 1 + (2 * generations)
    return worst_case + RECURSION_MARGIN


class QueryGraph:
    """O grafo compilado, com a tradução do estado final para `Answer`.

    Não é uma facade sobre o grafo (o ADR-001 recusa justamente isso): é o
    próprio grafo compilado mais as duas coisas que o LangGraph não faz e que
    todo chamador precisaria repetir — traduzir `GraphRecursionError` no 500
    `GRAPH_LIMIT` da matriz de erros e converter o estado final no `Answer` do
    contrato.
    """

    def __init__(self, compiled: Any, recursion_limit: int) -> None:
        self._compiled = compiled
        self._recursion_limit = recursion_limit

    @property
    def recursion_limit(self) -> int:
        return self._recursion_limit

    def ask(self, question: str) -> Answer:
        """Executa o grafo inteiro e devolve a resposta do contrato.

        Raises:
            GraphLimitException: 500 `GRAPH_LIMIT`, se o backstop estourar.
            EmptyIndexException: 409, índice ausente.
            ServiceUnavailableException: 503, OpenAI fora do ar.
        """
        try:
            final = self._compiled.invoke(initial_state(question), self._config())
        except GraphRecursionError as error:
            raise self._limit_exception() from error
        return to_answer(cast(GraphState, final))

    def stream(self, question: str) -> Iterator[GraphEvent]:
        """Emite um evento por nó executado, na ordem em que rodaram.

        Usa os dois modos do LangGraph ao mesmo tempo: `updates` diz QUAL nó
        acabou de rodar e `values` traz o estado já reduzido. Com um modo só, a
        CLI teria que escolher entre não saber o nome do nó ou reimplementar os
        reducers para acompanhar o estado — e uma segunda implementação dos
        reducers discordaria da primeira no dia em que um canal mudasse.

        O último evento carrega o estado final: `to_answer(evento.state)` é a
        resposta completa, sem precisar rodar o grafo de novo.
        """
        pending: list[str] = []
        try:
            for mode, chunk in self._compiled.stream(
                initial_state(question),
                self._config(),
                stream_mode=["updates", "values"],
            ):
                if mode == "updates":
                    pending = list(cast(dict[str, Any], chunk))
                elif pending:
                    state = cast(GraphState, chunk)
                    for node in pending:
                        yield GraphEvent(node=node, state=state)
                    pending = []
        except GraphRecursionError as error:
            raise self._limit_exception() from error

    def _config(self) -> dict[str, Any]:
        return {"recursion_limit": self._recursion_limit}

    def _limit_exception(self) -> GraphLimitException:
        return GraphLimitException(
            f"o grafo excedeu o limite de {self._recursion_limit} passos.\n"
            "       os tetos do ADR-004 deveriam ter fechado os ciclos antes "
            "disso: verifique as arestas condicionais em rag/graph/edges.py."
        )


def build_query_graph(
    nodes: GraphNodes,
    properties: RagProperties,
    recursion_limit: int | None = None,
) -> QueryGraph:
    """Monta, compila e devolve o grafo pronto para responder.

    Recebe os nós já construídos com seus serviços: quem escolhe entre serviço
    real e dublê é a montagem (`composition.py`), não esta função — é o que
    permite à suíte rodar o grafo COMPILADO inteiro, com ciclos e arestas de
    verdade, sem rede e sem chave.

    `recursion_limit` explícito existe para a suíte poder apertar o backstop e
    verificar a tradução em `GRAPH_LIMIT`. Em produção ele fica em `None` e o
    limite é derivado dos tetos.
    """
    edges = GraphEdges(properties)
    builder: Any = StateGraph(GraphState)

    builder.add_node(NODE_RETRIEVE, nodes.retrieve)
    builder.add_node(NODE_GRADE, nodes.grade)
    builder.add_node(NODE_REWRITE, nodes.rewrite)
    builder.add_node(NODE_WEB_SEARCH, nodes.web_search)
    builder.add_node(NODE_GENERATE, nodes.generate)
    builder.add_node(NODE_CHECK_HALLUCINATION, nodes.check_hallucination)

    builder.add_edge(START, NODE_RETRIEVE)
    builder.add_edge(NODE_RETRIEVE, NODE_GRADE)
    # O `path_map` não é decorativo: ele declara as saídas possíveis de cada
    # aresta condicional, e é o que faz o LangGraph recusar na COMPILAÇÃO uma
    # aresta que devolva um nome de nó inexistente. Sem ele, o erro só
    # apareceria em execução, no meio de um ciclo já pago.
    builder.add_conditional_edges(
        NODE_GRADE,
        edges.decidir,
        {
            NODE_GENERATE: NODE_GENERATE,
            NODE_REWRITE: NODE_REWRITE,
            NODE_WEB_SEARCH: NODE_WEB_SEARCH,
        },
    )
    builder.add_edge(NODE_REWRITE, NODE_RETRIEVE)
    builder.add_edge(NODE_WEB_SEARCH, NODE_GENERATE)
    builder.add_conditional_edges(
        NODE_GENERATE,
        edges.decidir_checagem,
        {NODE_CHECK_HALLUCINATION: NODE_CHECK_HALLUCINATION, END: END},
    )
    builder.add_conditional_edges(
        NODE_CHECK_HALLUCINATION,
        edges.verificar_fundamentacao,
        {NODE_GENERATE: NODE_GENERATE, END: END},
    )

    return QueryGraph(
        builder.compile(),
        recursion_limit
        if recursion_limit is not None
        else recursion_limit_for(properties),
    )

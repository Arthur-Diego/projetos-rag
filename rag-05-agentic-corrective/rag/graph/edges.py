"""As arestas condicionais: onde os tetos do ADR-004 viram circuit breaker.

Três decisões, e nenhuma delas escreve no estado — aresta condicional do
LangGraph devolve o NOME do próximo nó, e só. Quem incrementa contador é o nó
(`rewrite` e `generate`); quem os compara com o teto é este módulo.

**Os tetos chegam por `RagProperties`, nunca como literal.** Um `2` escrito aqui
seria um segundo lugar onde o limite de custo vive, e o `config.py` deixaria de
ser a resposta para "quanto esta pergunta pode custar no pior caso" (ADR-004).

As três arestas fecham os dois ciclos do grafo:

- `decidir` (pós-`grade`): a única com 3 saídas. É o coração do CRAG.
- `decidir_checagem` (pós-`generate`): pula a checagem quando houve recusa.
- `verificar_fundamentacao` (pós-`check_hallucination`): fecha o ciclo de
  regeneração, ou entrega assim mesmo quando o teto estourou.
"""

from dataclasses import dataclass

from langgraph.graph import END

from ..config import RagProperties
from .nodes import (
    NODE_CHECK_HALLUCINATION,
    NODE_GENERATE,
    NODE_REWRITE,
    NODE_WEB_SEARCH,
)
from .state import GraphState


@dataclass(frozen=True)
class GraphEdges:
    """As decisões do grafo, parametrizadas pelos tetos do processo."""

    properties: RagProperties

    def decidir(self, state: GraphState) -> str:
        """Pós-`grade`: seguir, corrigir a busca ou desistir do corpus local.

        As três saídas, na ordem em que são testadas:

        1. Sobrou documento aprovado: caminho curto, vai direto a `generate`.
        2. Zerou e ainda há tentativa: `rewrite`, que reescreve e volta a
           `retrieve`.
        3. Zerou e o teto de reescrita estourou: `web_search`. Nunca uma
           terceira reescrita — é este `else` que impede o ciclo infinito.

        A ordem importa: testar o teto antes de olhar os documentos mandaria à
        web uma pergunta que o corpus já respondeu na terceira rodada.
        """
        if state.get("documents"):
            return NODE_GENERATE
        if state.get("attempts", 0) < self.properties.max_attempts:
            return NODE_REWRITE
        return NODE_WEB_SEARCH

    def decidir_checagem(self, state: GraphState) -> str:
        """Pós-`generate`: checar a fundamentação, ou terminar por recusa.

        Recusa sai com `grounded=false` sem passar pelo checador (seção 4 do
        FDD): não há afirmação a fundamentar, e o `generate` já deixou
        `grounded` em falso.
        """
        if state.get("refused", False):
            return END
        return NODE_CHECK_HALLUCINATION

    def verificar_fundamentacao(self, state: GraphState) -> str:
        """Pós-checagem: entregar, regenerar ou entregar mesmo assim.

        A terceira saída é a que distingue este projeto de um ciclo ingênuo:
        estourado `max_regeneration_attempts`, a resposta é ENTREGUE com
        `meta.grounded=false` em vez de ser tentada de novo. Honestidade
        declarada custa menos que uma quarta geração — e sem esse `else` o
        checador rigoroso sozinho drenaria a conta.
        """
        if state.get("grounded", False):
            return END
        if (
            state.get("regeneration_attempts", 0)
            < self.properties.max_regeneration_attempts
        ):
            return NODE_GENERATE
        return END

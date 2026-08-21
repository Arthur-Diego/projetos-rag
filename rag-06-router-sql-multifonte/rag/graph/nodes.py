"""Os cinco nós do grafo do roteador.

Cada nó faz três coisas e só três: chama UM serviço pelo seu `Protocol`, mede o
tempo do estágio e escreve a sua linha em `steps`. A decisão de para onde ir é da
aresta `despachar` (`edges.py`), não do nó.

**Os nós vivem numa dataclass, e não como funções soltas de módulo.** As
dependências chegam por construtor (injeção manual, como no resto do projeto);
funções de módulo teriam que buscar os serviços numa variável global, que é
exatamente o que a suíte não conseguiria substituir por dublê.

O formato das linhas de `steps` é o da seção 7 do FDD e é CONTRATO: os critérios
de aceite leem `meta.steps` procurando a rota e a autocorreção do SQL.
"""

from dataclasses import dataclass
from time import perf_counter
from typing import Final

from ..service.generation import SynthesisService, has_no_context
from ..service.retrieval import RetrievalService
from ..service.router import RouterService
from ..service.text_to_sql import TextToSqlService
from ..service.web_search import WebSearchService
from .state import RouterState

NODE_ROUTE: Final = "route"
NODE_RETRIEVE_DOCS: Final = "retrieve_docs"
NODE_TEXT_TO_SQL: Final = "text_to_sql"
NODE_WEB_SEARCH: Final = "web_search"
NODE_SYNTHESIZE: Final = "synthesize"


@dataclass(frozen=True)
class RouterNodes:
    """Os cinco nós, com um serviço cada.

    Frozen porque o grafo é montado uma vez e executado muitas: um nó que trocasse
    de serviço em execução tornaria o caminho percorrido irreprodutível.

    O campo do serviço web se chama `web_searcher`, e não `web_search`, porque o
    nó homônimo é um MÉTODO desta mesma classe: numa dataclass, um método com o
    nome de um campo vira o default daquele campo.
    """

    router: RouterService
    retrieval: RetrievalService
    #: Serviço do Text-to-SQL. Chama-se `sql_writer`, e não `text_to_sql`, porque
    #: o nó homônimo é um MÉTODO desta classe: numa dataclass, um método com o
    #: nome de um campo vira o default daquele campo, e o erro aparece na
    #: construção sem mencionar nada disso (mesmo cuidado do `web_searcher`).
    sql_writer: TextToSqlService
    web_searcher: WebSearchService
    synthesis: SynthesisService

    def route(self, state: RouterState) -> RouterState:
        """Classifica a pergunta e registra a decisão.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder. A
                classificação malformada NÃO sobe: cai para `documentos` dentro
                do serviço (seção 6 do FDD).
        """
        started = perf_counter()
        decision = self.router.route(state["question"])
        elapsed = perf_counter() - started
        return {
            "route": decision.destination,
            "route_reason": decision.reason,
            "route_s": elapsed,
            "steps": [f"route: {decision.destination} ({decision.reason})"],
        }

    def retrieve_docs(self, state: RouterState) -> RouterState:
        """Caminho documentos: busca k trechos no pgvector.

        Raises:
            EmptyIndexException: 409, sobe intacta.
            ServiceUnavailableException: 503, Postgres ou embedding fora.
        """
        started = perf_counter()
        documents = tuple(self.retrieval.retrieve(state["question"]))
        elapsed = perf_counter() - started
        fontes = ", ".join(sorted({doc.source for doc in documents})) or "nenhuma"
        return {
            "documents": documents,
            "search_s": elapsed,
            "source_used": f"documentos ({fontes})",
            "steps": [f"retrieve_docs: k={self.retrieval.k}, {len(documents)} trecho(s)"],
        }

    def text_to_sql(self, state: RouterState) -> RouterState:
        """Caminho banco: gera, guarda, executa e (se preciso) corrige o SQL.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder. Erro de
                SQL (guarda ou execução) NÃO sobe: vira `SqlOutcome.error` e,
                adiante, recusa honesta.
        """
        started = perf_counter()
        outcome = self.sql_writer.answer(state["question"])
        elapsed = perf_counter() - started
        if outcome.error is None:
            step = f"text_to_sql: ok em {outcome.attempts} tentativa(s): {outcome.sql}"
        else:
            step = (
                f"text_to_sql: falhou após {outcome.attempts} tentativa(s): "
                f"{outcome.error}"
            )
        return {
            "sql_outcome": outcome,
            "search_s": elapsed,
            "source_used": "banco (data/vendas.db)",
            "steps": [step],
        }

    def web_search(self, state: RouterState) -> RouterState:
        """Caminho web: busca na Tavily, nunca fatal.

        `web_search` degrada honestamente (sem chave, erro): devolve documentos
        vazios e o nó de síntese recusa. O `except Exception` no serviço garante
        a invariante da seção 6, e este nó apenas registra o que houve.
        """
        started = perf_counter()
        result = self.web_searcher.search(state["question"])
        elapsed = perf_counter() - started
        step = (
            f"web_search: {len(result.documents)} resultado(s)"
            if result.available
            else "web_search: indisponível"
        )
        fontes = ", ".join(doc.source for doc in result.documents) or "web"
        return {
            "documents": result.documents,
            "search_s": elapsed,
            "source_used": f"web ({fontes})" if result.documents else "web",
            "steps": [step],
        }

    def synthesize(self, state: RouterState) -> RouterState:
        """Redige a resposta fundamentada na fonte escolhida, ou recusa.

        `refused` é derivado das MESMAS condições que o serviço usa para decidir
        se chama o modelo (`has_no_context`): fonte única de verdade.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder.
        """
        route = state.get("route", "documentos")
        documents = state.get("documents", ())
        sql_outcome = state.get("sql_outcome")
        refused = has_no_context(route, documents, sql_outcome)

        started = perf_counter()
        text = self.synthesis.synthesize(state["question"], route, documents, sql_outcome)
        elapsed = perf_counter() - started
        return {
            "answer": text,
            "refused": refused,
            "generation_s": elapsed,
            "steps": ["synthesize: recusa" if refused else "synthesize: resposta"],
        }

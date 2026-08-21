"""O despacho do roteador (critérios de aceite 1, 2, 3, 7).

Roda o grafo COMPILADO de verdade, com a aresta `despachar` real, e prova que
cada rota vai ao nó certo, que só a fonte escolhida é chamada, e que a resposta
carrega `meta.route`/`meta.source`/`meta.sql` conforme o caminho.
"""

from rag.domain.models import RetrievedChunk, Route, SqlOutcome
from rag.graph.build import build_router_graph
from rag.graph.nodes import RouterNodes
from rag.service.web_search import WebSearchResult

from ._doubles import (
    FakeRetrieval,
    FakeRouter,
    FakeTextToSql,
    FakeWebSearch,
    RecordingSynthesis,
)


def _nodes(route: Route, **overrides: object) -> tuple[RouterNodes, dict[str, object]]:
    parts: dict[str, object] = {
        "retrieval": FakeRetrieval([RetrievedChunk("politica", "politica.md", 1, 0.2)]),
        "text_to_sql": FakeTextToSql(SqlOutcome(sql="SELECT 1", rows="[(12,)]", attempts=1)),
        "web_searcher": FakeWebSearch(WebSearchResult.unavailable()),
        "synthesis": RecordingSynthesis(),
    }
    parts.update(overrides)
    nodes = RouterNodes(
        router=FakeRouter(route),
        retrieval=parts["retrieval"],  # type: ignore[arg-type]
        sql_writer=parts["text_to_sql"],  # type: ignore[arg-type]
        web_searcher=parts["web_searcher"],  # type: ignore[arg-type]
        synthesis=parts["synthesis"],  # type: ignore[arg-type]
    )
    return nodes, parts


def test_rota_documentos() -> None:
    nodes, parts = _nodes(Route("documentos", "conceito"))
    answer = build_router_graph(nodes).ask("qual a política de cancelamento?")

    assert answer.meta.route == "documentos"
    assert parts["retrieval"].called is True  # type: ignore[attr-defined]
    assert parts["text_to_sql"].called is False  # type: ignore[attr-defined]
    assert parts["web_searcher"].called is False  # type: ignore[attr-defined]
    assert len(answer.hits) == 1
    assert answer.meta.sql is None
    assert answer.refused is False


def test_rota_banco() -> None:
    nodes, parts = _nodes(Route("banco", "contagem por período"))
    answer = build_router_graph(nodes).ask("quantos pedidos cancelados em março?")

    assert answer.meta.route == "banco"
    assert parts["text_to_sql"].called is True  # type: ignore[attr-defined]
    assert parts["retrieval"].called is False  # type: ignore[attr-defined]
    assert answer.meta.sql == "SELECT 1"
    assert answer.meta.sql_error is None  # query executou: sem erro
    assert answer.hits == ()  # o resultado do SQL não vira SearchHit
    assert answer.refused is False


def test_rota_web() -> None:
    web = FakeWebSearch(
        WebSearchResult(
            documents=(RetrievedChunk("dólar a 5,10", "https://exemplo/dolar"),),
            available=True,
        )
    )
    nodes, parts = _nodes(Route("web", "atualidade"), web_searcher=web)
    answer = build_router_graph(nodes).ask("qual a cotação do dólar hoje?")

    assert answer.meta.route == "web"
    assert web.called is True
    assert parts["retrieval"].called is False  # type: ignore[attr-defined]
    assert len(answer.hits) == 1
    assert answer.hits[0].source == "https://exemplo/dolar"
    assert answer.meta.sql is None


def test_banco_recusa_quando_sql_falha() -> None:
    outcome = SqlOutcome.failed(attempts=2, error="não consegui montar a consulta")
    nodes, _ = _nodes(Route("banco", "contagem"), text_to_sql=FakeTextToSql(outcome))
    answer = build_router_graph(nodes).ask("uma pergunta impossível de consultar")

    assert answer.meta.route == "banco"
    assert answer.refused is True
    assert answer.meta.sql is None  # sem query executada, não há SQL a publicar
    assert answer.meta.sql_error == "não consegui montar a consulta"  # o motivo é publicado


def test_web_recusa_quando_indisponivel() -> None:
    nodes, _ = _nodes(
        Route("web", "atualidade"),
        web_searcher=FakeWebSearch(WebSearchResult.unavailable()),
    )
    answer = build_router_graph(nodes).ask("qual a cotação do dólar hoje?")

    assert answer.meta.route == "web"
    assert answer.refused is True
    assert answer.hits == ()

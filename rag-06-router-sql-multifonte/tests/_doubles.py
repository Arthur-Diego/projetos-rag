"""Dublês compartilhados da suíte.

Nenhum toca rede: os testes rodam o grafo COMPILADO de verdade, com a aresta de
despacho real, trocando só os serviços que falariam com a OpenAI, o Postgres ou o
Tavily. É o que os `Protocol` das fronteiras permitem.
"""

from collections.abc import Sequence
from typing import Any

from rag.domain.models import Route, RetrievedChunk, SqlOutcome
from rag.service.web_search import WebSearchResult


class FakeChatModel:
    """Um `BaseChatModel` mínimo: devolve as respostas na ordem em que chegam.

    `calls` conta as invocações, o que permite provar que a síntese NÃO chama o
    modelo quando não há contexto (recusa sem custo).
    """

    def __init__(self, responses: Sequence[str]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def invoke(self, _prompt: Any) -> Any:
        content = self._responses[self.calls]
        self.calls += 1
        return type("Message", (), {"content": content})()


class FakeRouter:
    """Roteador que devolve sempre a mesma `Route`."""

    def __init__(self, route: Route) -> None:
        self._route = route
        self.called = False

    def route(self, _question: str) -> Route:
        self.called = True
        return self._route


class FakeRetrieval:
    """Busca de documentos que devolve trechos fixos e registra se foi chamada."""

    def __init__(self, chunks: Sequence[RetrievedChunk], k: int = 4) -> None:
        self._chunks = tuple(chunks)
        self._k = k
        self.called = False

    @property
    def k(self) -> int:
        return self._k

    def retrieve(self, _question: str) -> list[RetrievedChunk]:
        self.called = True
        return list(self._chunks)


class FakeTextToSql:
    """Text-to-SQL que devolve um `SqlOutcome` fixo."""

    def __init__(self, outcome: SqlOutcome) -> None:
        self._outcome = outcome
        self.called = False

    def answer(self, _question: str) -> SqlOutcome:
        self.called = True
        return self._outcome


class FakeWebSearch:
    """Busca web que devolve um `WebSearchResult` fixo."""

    def __init__(self, result: WebSearchResult) -> None:
        self._result = result
        self.called = False

    def search(self, _question: str) -> WebSearchResult:
        self.called = True
        return self._result


class RecordingSynthesis:
    """Síntese que registra o que recebeu e devolve um texto previsível."""

    def __init__(self) -> None:
        self.route: str | None = None
        self.documents: tuple[RetrievedChunk, ...] = ()
        self.sql_outcome: SqlOutcome | None = None

    def synthesize(
        self,
        _question: str,
        route: str,
        documents: Sequence[RetrievedChunk],
        sql_outcome: SqlOutcome | None,
    ) -> str:
        self.route = route
        self.documents = tuple(documents)
        self.sql_outcome = sql_outcome
        return f"resposta via {route}"


class FakeSqlRepository:
    """Banco dublê para o laço de autocorreção do Text-to-SQL.

    `run_select` levanta `UnsafeSqlError` para SQL que contenha o marcador
    'UNSAFE', `Exception` (erro de banco) para 'BAD', e devolve linhas para o
    resto. É o que permite exercitar guarda, erro de execução e sucesso sem tocar
    num SQLite real.
    """

    def __init__(self) -> None:
        self.schema_calls = 0
        self.run_calls: list[str] = []

    def schema_info(self) -> str:
        self.schema_calls += 1
        return "clientes(id, nome, cidade, criado_em); pedidos(id, ...)"

    def run_select(self, sql: str) -> str:
        from rag.exceptions import UnsafeSqlError

        self.run_calls.append(sql)
        if "UNSAFE" in sql:
            raise UnsafeSqlError("marcador de teste: não é SELECT permitido")
        if "BAD" in sql:
            raise RuntimeError("no such column: teste")
        return "[(12,)]"

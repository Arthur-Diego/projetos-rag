"""Busca web de fallback, depois que o corpus local esgotou as tentativas.

Último recurso do ciclo corretivo, e o único estágio do pipeline que pode falhar
sem derrubar a requisição. A seção 6 do FDD é categórica: Tavily ausente ou com
erro NUNCA vira status HTTP. É degradação de primeira classe, e por isso o
resultado deste serviço é um objeto que diz se a busca aconteceu — não uma lista
vazia, que seria indistinguível de "buscou e não achou nada".

**O serviço não escreve `steps` nem `meta`.** Ele devolve `available=False` e
para. Quem transforma isso em `steps: ["web_search: indisponível"]` e em
`meta.web_search_used=false` é o nó (task_03): a regra 2.3 da guideline de
arquitetura reserva a escrita da trilha para quem apresenta, e um serviço que
formatasse a própria linha de log obrigaria os dublês da suíte do grafo a
reproduzir a formatação para o teste passar.
"""

from collections.abc import Sequence
from typing import Any, Final, NamedTuple, Protocol

from ..config import RagProperties
from ..domain.models import RetrievedChunk

#: Teto de resultados que viram documento. Fixado pela seção 4 do FDD. O cliente
#: é configurado para pedir este número, e a truncagem é aplicada DE NOVO sobre
#: a resposta: um provedor que ignore o parâmetro (ou uma versão futura do SDK
#: que o renomeie) encheria o prompt de generate sem que nada acusasse.
MAX_WEB_RESULTS: Final = 3


class WebSearchResult(NamedTuple):
    """O que a busca web produziu, e se ela chegou a acontecer.

    `available=False` com `documents` vazio é o estado degradado; `available=True`
    com `documents` vazio é "a web respondeu e não tinha nada". A distinção é o
    que separa `meta.web_search_used=false` de uma busca honesta sem resultado, e
    ela precisa existir no tipo — colapsar as duas numa lista vazia faria o nó
    adivinhar.
    """

    documents: tuple[RetrievedChunk, ...]
    available: bool

    @classmethod
    def unavailable(cls) -> "WebSearchResult":
        return cls(documents=(), available=False)


class WebSearchService(Protocol):
    """Contrato de qualquer busca web de fallback."""

    def search(self, question: str) -> WebSearchResult:
        """Busca na web. NUNCA levanta: falha aqui é degradação, não erro."""
        ...


class WebSearchClient(Protocol):
    """Contrato do cliente que fala com o provedor.

    Existe separado do serviço porque os dois pontos de falha são diferentes e a
    suíte precisa dos dois: o serviço prova a degradação SEM chave (nem chega a
    tocar no cliente) e o cliente dublê prova a degradação COM chave e timeout.
    Um Protocol só não conseguiria distinguir os dois casos.
    """

    def search(self, query: str, max_results: int) -> list[dict[str, Any]]:
        """Resultados crus do provedor, cada um com ao menos `url` e `content`."""
        ...


class TavilySearchClient:
    """Adaptador do `langchain-tavily` (stack pinada, seção 8 do FDD).

    Constrói o `TavilySearch` sob demanda, na primeira busca: o fallback web é o
    caminho RARO — a maioria das perguntas termina no corpus local — e construir
    o cliente na montagem cobraria o custo em toda execução para servir poucas.
    """

    def __init__(self, api_key: str, max_results: int = MAX_WEB_RESULTS) -> None:
        self._api_key = api_key
        self._max_results = max_results
        self._tool: Any = None

    def search(self, query: str, max_results: int) -> list[dict[str, Any]]:
        from langchain_tavily import TavilySearch

        if self._tool is None:
            self._tool = TavilySearch(
                tavily_api_key=self._api_key,
                max_results=max_results,
            )
        response = self._tool.invoke({"query": query})
        if not isinstance(response, dict):
            return []
        results = response.get("results", [])
        return [item for item in results if isinstance(item, dict)]


class TavilyWebSearchService:
    """A busca web como o grafo a enxerga: sempre responde, nunca levanta.

    Recebe as propriedades e o cliente separados porque a ausência de chave é
    decidida ANTES de o cliente existir: sem `TAVILY_API_KEY`, `search()` volta
    degradado sem tocar em rede, em objeto nenhum. É o que o teste prova
    contando as chamadas de um cliente que nunca deveria ser chamado.
    """

    def __init__(
        self,
        properties: RagProperties,
        client: WebSearchClient | None = None,
        max_results: int = MAX_WEB_RESULTS,
    ) -> None:
        self._properties = properties
        self._client = client
        self._max_results = max_results

    def search(self, question: str) -> WebSearchResult:
        """Busca na web, engolindo qualquer falha do provedor.

        O `except Exception` é largo de propósito, e é a única vez que isso
        aparece neste pacote: o contrato desta função é "não levanta", e um
        `except` enumerado deixaria a exceção não prevista subir e virar 500
        justamente no estágio que o FDD proíbe de virar status HTTP.
        """
        if not self._properties.web_search_available or self._client is None:
            return WebSearchResult.unavailable()
        try:
            results = self._client.search(question, self._max_results)
        except Exception:
            return WebSearchResult.unavailable()
        return WebSearchResult(
            documents=to_documents(results, self._max_results), available=True
        )


def to_documents(
    results: Sequence[dict[str, Any]], max_results: int = MAX_WEB_RESULTS
) -> tuple[RetrievedChunk, ...]:
    """Converte os resultados crus em trechos de domínio.

    `source` é a URL; `page` e `distance` saem AUSENTES. Um resultado da web não
    tem página nem distância vetorial nenhuma, e emitir 0.0 em `distance`
    afirmaria "casamento perfeito" — o oposto da verdade, num campo em que menor
    é melhor. Sai como `None`, e o `as_dict()` do `Hit` omite.
    """
    documents: list[RetrievedChunk] = []
    for item in results[:max_results]:
        text = str(item.get("content") or "").strip()
        url = str(item.get("url") or "").strip()
        if not text or not url:
            # Resultado sem texto não fundamenta nada, e sem URL não é
            # verificável. Entrar no prompt assim seria contexto anônimo.
            continue
        documents.append(RetrievedChunk(text=text, source=url))
    return tuple(documents)

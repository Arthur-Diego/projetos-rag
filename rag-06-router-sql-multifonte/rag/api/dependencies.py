"""Provedores de dependência da camada HTTP.

Dois modelos de injeção convivem, e a regra entre eles é a da seção 2.5 da
guideline: **container para o que é estável, construção explícita para o que
depende da requisição.**

As CLIs montam tudo à mão em `composition.py`. Aqui o container do FastAPI
resolve o que é estável. O preço registrado de ter dois modelos: trocar um
armazém mexe em dois lugares.

O que **não** vem pronto por `Depends`: o grafo. Ele depende de `k`, que chega em
`options`, então a rota constrói o serviço de busca e pede ao construtor injetado
o grafo em torno dele. É o que permite à suíte trocar os serviços pagos por
dublês sem tocar em rede.
"""

from collections.abc import Callable
from typing import Annotated, Any, Protocol

from fastapi import Depends
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from .. import config
from ..config import RagProperties
from ..domain.models import RetrievedChunk
from ..exceptions import InvalidParameterException
from ..facade.ingestion import IngestionFacade
from ..graph.build import RouterGraph, build_router_graph
from ..graph.nodes import RouterNodes
from ..presenter.json_presenter import JsonPresenter
from ..repository.corpus_reader import TextCorpusReader
from ..repository.pgvector_adapter import PgVectorRepository
from ..repository.sql_repository import SqlRepository
from ..service.chunking import ChunkingService
from ..service.generation import OpenAiSynthesisService
from ..service.openai_models import create_chat_model, create_embeddings
from ..service.retrieval import RetrievalService
from ..service.router import OpenAiRouterService
from ..service.text_to_sql import OpenAiTextToSqlService
from ..service.web_search import TavilySearchClient, TavilyWebSearchService

#: Caches de escopo de PROCESSO. `provide_properties` roda a cada requisição (o
#: .env pode mudar sem reiniciar), então tudo que ele alimenta seria
#: reconstruído por chamada sem isto. Cada cliente carrega um pool httpx próprio,
#: e o repositório pgvector carrega o pool do Postgres: reconstruí-los por
#: requisição jogaria fora a conexão. A chave deriva das properties.
_EMBEDDINGS: dict[tuple[str, str], Embeddings] = {}
_CHAT_MODELS: dict[tuple[str, str], BaseChatModel] = {}
_PGVECTOR: dict[tuple[str, str, str, str], PgVectorRepository] = {}
_SQL: dict[tuple[str, tuple[str, ...]], SqlRepository] = {}


class IndexAccess(Protocol):
    """O índice de documentos como as rotas o enxergam.

    Junta leitura (`search`), sondagem (`exists`, `existing_count`) e a guarda do
    409 (`require_index`). Mais largo que o `VectorRepository` do grafo: `GET
    /health` precisa saber que NÃO há índice sem que isso vire erro, e `POST /ask`
    precisa transformar a mesma ausência em 409.
    """

    def search(self, query: str, k: int) -> list[RetrievedChunk]: ...

    def exists(self) -> bool: ...

    def existing_count(self) -> int: ...

    def require_index(self) -> int: ...


#: Constrói o grafo em torno de um serviço de busca já parametrizado por `k`.
GraphBuilder = Callable[[RetrievalService], RouterGraph]

#: Constrói a ingestão com o chunking pedido no corpo da requisição.
IngestionBuilder = Callable[[int, int], IngestionFacade]


def embeddings_for(properties: RagProperties) -> Embeddings:
    key = (properties.embedding_model, properties.openai_api_key)
    if key not in _EMBEDDINGS:
        _EMBEDDINGS[key] = create_embeddings(properties)
    return _EMBEDDINGS[key]


def chat_model_for(properties: RagProperties) -> BaseChatModel:
    key = (properties.chat_model, properties.openai_api_key)
    if key not in _CHAT_MODELS:
        _CHAT_MODELS[key] = create_chat_model(properties)
    return _CHAT_MODELS[key]


def pgvector_for(properties: RagProperties) -> PgVectorRepository:
    """A coleção pgvector, uma por (dsn, coleção, modelo, chave) e por processo.

    Compartilhada entre `/ask` e `/ingest` DE PROPÓSITO: é a mesma instância que
    o `rebuild()` da ingestão atualiza, então a consulta seguinte enxerga o
    índice novo sem reiniciar o servidor.
    """
    key = (
        properties.postgres_dsn,
        properties.collection_name,
        properties.embedding_model,
        properties.openai_api_key,
    )
    if key not in _PGVECTOR:
        _PGVECTOR[key] = PgVectorRepository(
            properties.postgres_dsn,
            properties.collection_name,
            embeddings_for(properties),
        )
    return _PGVECTOR[key]


def sql_repository_for(properties: RagProperties) -> SqlRepository:
    """O banco do caminho banco, um por (caminho, allowlist) e por processo."""
    key = (str(properties.sqlite_path), properties.table_allowlist)
    if key not in _SQL:
        _SQL[key] = SqlRepository(str(properties.sqlite_path), properties.table_allowlist)
    return _SQL[key]


def provide_properties() -> RagProperties:
    """Recarrega a cada requisição: o .env pode mudar sem reiniciar o servidor.

    Raises:
        InvalidConfigurationException: vira 500 `CONFIG_MISSING`.
    """
    return config.load()


Properties = Annotated[RagProperties, Depends(provide_properties)]


def provide_repository(properties: Properties) -> IndexAccess:
    """Trocar de armazém de documentos mexe aqui e em `composition.build_pgvector`."""
    return pgvector_for(properties)


Repository = Annotated[IndexAccess, Depends(provide_repository)]

Presenter = Annotated[JsonPresenter, Depends(JsonPresenter)]


def provide_graph_builder(properties: Properties) -> GraphBuilder:
    """Devolve quem monta o grafo em torno do serviço de busca da requisição.

    Um construtor, e não o grafo pronto, porque `k` chega em `options`. É a
    costura que a suíte substitui: trocar este provedor por um que injete dublês
    roda o `StateGraph` COMPILADO de verdade, sem rede e sem chave.

    O cliente do Tavily só é construído quando há chave: sem ela o caminho web
    degrada sem tocar em rede (seção 6 do FDD).
    """

    def build(retrieval: RetrievalService) -> RouterGraph:
        model = chat_model_for(properties)
        web_client = (
            TavilySearchClient(properties.tavily_api_key)
            if properties.web_search_available
            else None
        )
        return build_router_graph(
            RouterNodes(
                router=OpenAiRouterService(model),
                retrieval=retrieval,
                sql_writer=OpenAiTextToSqlService(
                    model, sql_repository_for(properties), properties.max_sql_attempts
                ),
                web_searcher=TavilyWebSearchService(properties, web_client),
                synthesis=OpenAiSynthesisService(model),
            )
        )

    return build


Graphs = Annotated[GraphBuilder, Depends(provide_graph_builder)]


def provide_ingestion_builder(properties: Properties) -> IngestionBuilder:
    """Devolve quem monta a ingestão com o chunking pedido no corpo.

    O `ChunkingService` valida na CONSTRUÇÃO, então `chunk_overlap >= chunk_size`
    vira 422 aqui, antes de um documento ser aberto.
    """

    def build(chunk_size: int, chunk_overlap: int) -> IngestionFacade:
        return IngestionFacade(
            reader=TextCorpusReader(properties.corpus_dir),
            chunking=ChunkingService(chunk_size, chunk_overlap),
            repository=pgvector_for(properties),
        )

    return build


Ingestions = Annotated[IngestionBuilder, Depends(provide_ingestion_builder)]


def read_int(options: dict[str, Any], key: str, default: int) -> int:
    """Lê um inteiro de `options`. Chave ausente cai no default; TIPO ERRADO é 422.

    A assimetria é exigência do contrato: chave desconhecida é IGNORADA, mas
    chave conhecida com valor absurdo é pedido malformado.

    **`bool` é recusado explicitamente**, apesar de ser subclasse de `int`:
    `{"k": true}` chegaria como `k=1` e a consulta devolveria um único trecho
    sem sintoma.

    A FAIXA (1 a 20) não é verificada aqui — quem a impõe é o construtor do
    `PgVectorRetrievalService`, para que o limite valha também para as CLIs.

    Raises:
        InvalidParameterException: se a chave existe com valor não inteiro.
    """
    if key not in options:
        return default
    value = options[key]
    if isinstance(value, bool) or not isinstance(value, int):
        raise InvalidParameterException(
            f"options.{key} deve ser um número inteiro; "
            f"recebido {type(value).__name__} ({value!r})."
        )
    return value

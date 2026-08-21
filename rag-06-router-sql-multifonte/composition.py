"""Composition root das CLIs.

Em Python não há container de injeção de dependência, então alguém precisa
escrever as implementações concretas com a mão. Nas CLIs esse alguém é o
entrypoint; este módulo existe porque `ingest.py` e `ask.py` precisam do mesmo
embedador sobre a mesma coleção, e duplicar a montagem garantiria que as duas
versões divergissem.

**Isto NÃO é uma camada** (precedente do ADR-006 do rag-03, e por isso o arquivo
está na RAIZ e não em `rag/`). São funções no nível dos entrypoints; nada em
`rag/` as conhece.

A camada HTTP NÃO usa este módulo: ela monta pelo container do FastAPI, em
`rag/api/dependencies.py`. Dois modelos de injeção convivem, e a regra é a da
seção 2.5 da guideline. O preço é registrado: trocar um armazém mexe em dois
lugares.
"""

from rag.config import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE, DEFAULT_K, RagProperties
from rag.facade.ingestion import IngestionFacade
from rag.graph.build import RouterGraph, build_router_graph
from rag.graph.nodes import RouterNodes
from rag.repository.corpus_reader import TextCorpusReader
from rag.repository.pgvector_adapter import PgVectorRepository
from rag.repository.sql_repository import SqlRepository
from rag.service.chunking import ChunkingService
from rag.service.generation import OpenAiSynthesisService
from rag.service.openai_models import create_chat_model, create_embeddings
from rag.service.retrieval import PgVectorRetrievalService
from rag.service.router import OpenAiRouterService
from rag.service.text_to_sql import OpenAiTextToSqlService
from rag.service.web_search import TavilySearchClient, TavilyWebSearchService


def build_pgvector(properties: RagProperties) -> PgVectorRepository:
    """A coleção pgvector do caminho documentos (ADR-002).

    Devolve o tipo CONCRETO, e não o `VectorRepository`, porque os entrypoints
    usam mais do que a busca: `ask.py` pode sondar o índice e a ingestão chama
    `rebuild()`.

    Trocar de armazém de documentos mexe aqui e em
    `rag.api.dependencies.pgvector_for`.
    """
    return PgVectorRepository(
        properties.postgres_dsn,
        properties.collection_name,
        create_embeddings(properties),
    )


def build_ingestion(
    properties: RagProperties,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> IngestionFacade:
    """A ingestão completa: ler `corpus/`, dividir, vetorizar e gravar a coleção.

    A ingestão MANTÉM a facade (ADR-001): não há ramificação ali.

    Raises:
        InvalidParameterException: 422, `chunk_overlap >= chunk_size` ou fora da
            faixa. Verificado na CONSTRUÇÃO do `ChunkingService`.
    """
    return IngestionFacade(
        reader=TextCorpusReader(properties.corpus_dir),
        chunking=ChunkingService(chunk_size, chunk_overlap),
        repository=build_pgvector(properties),
    )


def build_graph(
    properties: RagProperties,
    repository: PgVectorRepository,
    k: int = DEFAULT_K,
) -> RouterGraph:
    """O grafo do roteador compilado, com os cinco serviços reais.

    Recebe o repositório pgvector PRONTO em vez de construí-lo: dois repositórios
    sobre a mesma coleção abririam dois pools ao Postgres.

    A ORDEM aqui é deliberada: o `PgVectorRetrievalService` vem PRIMEIRO porque é
    ele quem valida `k` (1 a 20). Construir o cliente de chat antes faria um
    `--k 99` abrir conexão com a OpenAI para depois recusar o parâmetro.

    O cliente do Tavily só é construído quando há chave: sem ela o caminho web
    degrada sem tocar em rede (seção 6 do FDD).

    Raises:
        InvalidParameterException: 422, `k` fora de 1 a 20.
    """
    retrieval = PgVectorRetrievalService(repository, k=k)

    # Um único cliente de chat para os três estágios que falam com o modelo.
    model = create_chat_model(properties)

    web_client = (
        TavilySearchClient(properties.tavily_api_key)
        if properties.web_search_available
        else None
    )
    sql_repository = SqlRepository(
        str(properties.sqlite_path), properties.table_allowlist
    )

    return build_router_graph(
        RouterNodes(
            router=OpenAiRouterService(model),
            retrieval=retrieval,
            sql_writer=OpenAiTextToSqlService(
                model, sql_repository, properties.max_sql_attempts
            ),
            web_searcher=TavilyWebSearchService(properties, web_client),
            synthesis=OpenAiSynthesisService(model),
        )
    )

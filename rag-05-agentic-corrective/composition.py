"""Composition root das CLIs.

Em Python não há container de injeção de dependência, então alguém precisa
escrever as implementações concretas com a mão. Nas CLIs esse alguém é o
entrypoint; este módulo existe porque `ingest.py` e `ask.py` precisam do mesmo
embedador sobre o mesmo diretório de índice, e duplicar a montagem garantiria
que as duas versões divergissem — a CLI de consulta abriria um índice que a de
ingestão não escreveu.

**Isto NÃO é uma camada** (precedente do ADR-006 do rag-03, e é por isso que o
arquivo está na RAIZ e não em `rag/`). São funções no nível dos entrypoints,
importadas por eles, e nada em `rag/` as conhece. Uma camada aqui reintroduziria
a indireção que o rag-01 já pagou para descobrir que não valia.

A camada HTTP NÃO usa este módulo: ela monta pelo container do FastAPI, em
`rag/api/dependencies.py`. Dois modelos de injeção convivem, e a regra é a da
seção 2.5 da guideline: container para o estável, construção explícita para o
que vem do corpo da requisição. O preço é registrado — trocar o armazém vetorial
mexe em `build_repository` e em `rag.api.dependencies.provide_repository`, dois
lugares e não um.

**A configuração é validada antes de tudo** (`config.load()`, chamado pelos
entrypoints): `OPENAI_API_KEY` ausente levanta `InvalidConfigurationException`,
que a API traduz em 500 `CONFIG_MISSING` e a CLI em exit 1. É o que garante que
uma chave faltando apareça ANTES da primeira chamada paga, e não no meio de um
ciclo do grafo.
"""

from rag.config import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE, DEFAULT_K, RagProperties
from rag.facade.ingestion import IngestionFacade
from rag.graph.build import QueryGraph, build_query_graph
from rag.graph.nodes import GraphNodes
from rag.repository.corpus_reader import PdfCorpusReader
from rag.repository.faiss_adapter import FaissVectorRepository
from rag.service.chunking import ChunkingService
from rag.service.generation import OpenAiGenerationService
from rag.service.grader import OpenAiGraderService
from rag.service.hallucination_check import OpenAiHallucinationCheckService
from rag.service.openai_models import create_chat_model, create_embeddings
from rag.service.retrieval import VectorRetrievalService
from rag.service.rewrite import OpenAiRewriteService
from rag.service.web_search import TavilySearchClient, TavilyWebSearchService


def build_repository(properties: RagProperties) -> FaissVectorRepository:
    """O índice FAISS persistido em `data/faiss/` (ADR-002).

    Devolve o tipo CONCRETO, e não o `VectorRepository`, porque os entrypoints
    usam mais do que a busca: `ask.py` chama `require_index()` antes de gastar
    qualquer coisa, e a ingestão chama `rebuild()`. Os dois Protocols existem
    para quem CONSOME o índice de um lado só.

    Trocar de armazém vetorial mexe aqui e em
    `rag.api.dependencies.provide_repository`.
    """
    return FaissVectorRepository(properties.index_dir, create_embeddings(properties))


def build_ingestion(
    properties: RagProperties,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
) -> IngestionFacade:
    """A ingestão completa: ler `pdfs/`, dividir, vetorizar e gravar o índice.

    A ingestão MANTÉM a facade (ADR-001): não há ciclo nem decisão condicional
    ali, e modelá-la como grafo seria cerimônia sem ganho.

    Raises:
        InvalidParameterException: 422, se `chunk_overlap >= chunk_size` ou se
            algum dos dois estiver fora da faixa. Verificado na CONSTRUÇÃO do
            `ChunkingService`, antes de qualquer PDF ser lido.
    """
    return IngestionFacade(
        reader=PdfCorpusReader(properties.pdf_dir),
        chunking=ChunkingService(chunk_size, chunk_overlap),
        repository=build_repository(properties),
    )


def build_graph(
    properties: RagProperties,
    repository: FaissVectorRepository,
    k: int = DEFAULT_K,
) -> QueryGraph:
    """O grafo corretivo compilado, com os seis serviços reais.

    Recebe o repositório PRONTO em vez de construí-lo: `ask.py` precisa do mesmo
    objeto para chamar `require_index()` antes da consulta, e dois
    `FaissVectorRepository` sobre o mesmo diretório carregariam o índice duas
    vezes na memória.

    A ORDEM das construções aqui é deliberada: o `VectorRetrievalService` vem
    PRIMEIRO porque é ele quem valida `k` (1 a 20). Construir o cliente de chat
    antes faria um `--k 99` abrir conexão com a OpenAI para depois recusar o
    parâmetro.

    O cliente do Tavily só é construído quando há chave: sem ela, o serviço
    devolve degradado sem tocar em rede (seção 6 do FDD), e um cliente
    construído com chave vazia seria um objeto que existe só para não ser usado.

    Raises:
        InvalidParameterException: 422, `k` fora de 1 a 20.
    """
    retrieval = VectorRetrievalService(repository, k=k)

    # Um único cliente de chat para os quatro estágios que falam com o modelo:
    # mesmo modelo, mesmo timeout, mesma política de retry (nenhuma).
    model = create_chat_model(properties)

    web_client = (
        TavilySearchClient(properties.tavily_api_key)
        if properties.web_search_available
        else None
    )

    return build_query_graph(
        GraphNodes(
            retrieval=retrieval,
            grader=OpenAiGraderService(model),
            rewriter=OpenAiRewriteService(model),
            web_searcher=TavilyWebSearchService(properties, web_client),
            generation=OpenAiGenerationService(model),
            hallucination_check=OpenAiHallucinationCheckService(model),
        ),
        properties,
    )

"""Provedores de dependência da camada HTTP.

Dois modelos de injeção convivem neste projeto, e a regra entre eles é a da
seção 2.5 da guideline: **container para o que é estável, construção explícita
para o que depende da requisição.**

As CLIs montam tudo à mão em `composition.py`, na raiz. Aqui o container do
FastAPI resolve o que é estável. Os dois grafos existem em paralelo, e isso é o
preço registrado de ter dois modelos de injeção: trocar o armazém vetorial mexe
em dois lugares, não em um.

O que **não** vem pronto por `Depends`: o grafo. Ele depende de `k`, que chega
em `options`, então a rota constrói o serviço de busca e pede ao construtor
injetado o grafo em torno dele. É o que permite à suíte trocar os cinco serviços
pagos por dublês sem tocar em rede.
"""

from collections.abc import Callable
from typing import Annotated, Any, Protocol

from fastapi import Depends
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel

from .. import config
from ..config import RagProperties
from ..domain.models import RetrievedChunk
from ..exceptions import InvalidParameterException, ServiceUnavailableException
from ..facade.ingestion import IngestionFacade
from ..graph.build import QueryGraph, build_query_graph
from ..graph.nodes import GraphNodes
from ..presenter.json_presenter import JsonPresenter
from ..repository.corpus_reader import PdfCorpusReader
from ..repository.faiss_adapter import FaissVectorRepository
from ..service.chunking import ChunkingService
from ..service.generation import OpenAiGenerationService
from ..service.grader import OpenAiGraderService
from ..service.hallucination_check import OpenAiHallucinationCheckService
from ..service.openai_models import create_chat_model, create_embeddings
from ..service.retrieval import RetrievalService
from ..service.rewrite import OpenAiRewriteService
from ..service.web_search import TavilySearchClient, TavilyWebSearchService

#: Caches de escopo de PROCESSO. `provide_properties` roda a cada requisição
#: (o .env pode mudar sem reiniciar), então tudo que ele alimenta seria
#: reconstruído por chamada sem isto. Cada `OpenAIEmbeddings`/`ChatOpenAI`
#: carrega um pool httpx próprio, e o repositório carrega o índice FAISS
#: INTEIRO na memória: reconstruí-los por requisição jogaria fora exatamente o
#: ganho que a persistência do ADR-002 trouxe. A chave deriva das properties, e
#: um .env editado produz chave nova.
_EMBEDDINGS: dict[tuple[str, str], Embeddings] = {}
_CHAT_MODELS: dict[tuple[str, str], BaseChatModel] = {}
_REPOSITORIES: dict[tuple[str, str, str], FaissVectorRepository] = {}


class IndexAccess(Protocol):
    """O índice como as rotas o enxergam.

    Junta leitura (`search`), sondagem (`exists`, `existing_count`) e a guarda
    do 409 (`require_index`). Mais largo que o `VectorRepository` do grafo de
    propósito: `GET /health` precisa saber que NÃO há índice sem que isso vire
    erro, e `POST /ask` precisa transformar a mesma ausência em 409.
    """

    def search(self, query: str, k: int) -> list[RetrievedChunk]: ...

    def exists(self) -> bool: ...

    def existing_count(self) -> int: ...

    def require_index(self) -> int: ...


#: Constrói o grafo em torno de um serviço de busca já parametrizado por `k`.
GraphBuilder = Callable[[RetrievalService], QueryGraph]

#: Constrói a ingestão com o chunking pedido no corpo da requisição.
IngestionBuilder = Callable[[int, int], IngestionFacade]


def embeddings_for(properties: RagProperties) -> Embeddings:
    """O embedador, um por (modelo, chave) e por processo."""
    key = (properties.embedding_model, properties.openai_api_key)
    if key not in _EMBEDDINGS:
        _EMBEDDINGS[key] = create_embeddings(properties)
    return _EMBEDDINGS[key]


def chat_model_for(properties: RagProperties) -> BaseChatModel:
    """O cliente de chat dos quatro estágios que falam com o modelo."""
    key = (properties.chat_model, properties.openai_api_key)
    if key not in _CHAT_MODELS:
        _CHAT_MODELS[key] = create_chat_model(properties)
    return _CHAT_MODELS[key]


def repository_for(properties: RagProperties) -> FaissVectorRepository:
    """O índice FAISS, um por (diretório, modelo, chave) e por processo.

    Compartilhado entre `/ask` e `/ingest` DE PROPÓSITO: é a mesma instância que
    o `rebuild()` da ingestão atualiza, então a consulta seguinte enxerga o
    índice novo sem reiniciar o servidor. Com duas instâncias, `/ask`
    continuaria respondendo do índice antigo carregado em memória — sem erro
    nenhum, que é o pior modo de errar.
    """
    key = (
        str(properties.index_dir),
        properties.embedding_model,
        properties.openai_api_key,
    )
    if key not in _REPOSITORIES:
        _REPOSITORIES[key] = FaissVectorRepository(
            properties.index_dir, embeddings_for(properties)
        )
    return _REPOSITORIES[key]


def provide_properties() -> RagProperties:
    """Recarrega a cada requisição: o .env pode mudar sem reiniciar o servidor.

    Raises:
        InvalidConfigurationException: vira 500 `CONFIG_MISSING`.
    """
    return config.load()


Properties = Annotated[RagProperties, Depends(provide_properties)]


def provide_healthy_properties(properties: Properties) -> RagProperties:
    """As propriedades, DEPOIS de confirmar que o armazém está acessível.

    Existe para o `GET /health`, que o contrato declara com 503 quando a
    dependência externa está fora do ar. Aqui não há container nem porta
    (ADR-002): o armazém é o diretório do índice, e "fora do ar" é ele existir e
    não poder ser lido — permissão, disco, montagem quebrada.

    Índice AUSENTE não passa por aqui: ausência é o estado normal de quem ainda
    não ingeriu, e o contrato reserva `degraded` (200) para isso. Confundir os
    dois faria o frontend mostrar "backend fora do ar" quando a receita certa é
    "rode a ingestão".

    O `POST /ask` NÃO usa esta dependência: lá o próprio repositório traduz a
    ausência em 409 antes de qualquer gasto, e sondar o disco de novo seria uma
    ida ao sistema de arquivos a mais por consulta para chegar ao mesmo status.

    Raises:
        ServiceUnavailableException: vira 503 no tratador de erros.
    """
    directory = properties.index_dir
    try:
        if directory.exists():
            list(directory.iterdir())
    except OSError as error:
        raise ServiceUnavailableException(
            f"o diretório do índice ({directory}) não pôde ser lido "
            f"({type(error).__name__}).\n"
            "       confira permissão, disco e se a pasta não está montada por "
            "outro processo."
        ) from error
    return properties


HealthyProperties = Annotated[RagProperties, Depends(provide_healthy_properties)]


def provide_repository(properties: Properties) -> IndexAccess:
    """Trocar de armazém mexe aqui e em `composition.build_repository`."""
    return repository_for(properties)


Repository = Annotated[IndexAccess, Depends(provide_repository)]

Presenter = Annotated[JsonPresenter, Depends(JsonPresenter)]


def provide_graph_builder(properties: Properties) -> GraphBuilder:
    """Devolve quem monta o grafo em torno do serviço de busca da requisição.

    Um construtor, e não o grafo pronto, porque `k` chega em `options`: é
    exatamente o caso que a regra 2.5 da guideline separa. E é a costura que a
    suíte substitui — trocar este provedor por um que injete dublês roda o
    `StateGraph` COMPILADO de verdade, com os dois ciclos, sem rede e sem chave.

    O cliente do Tavily só é construído quando há chave: sem ela o serviço
    degrada sem tocar em rede (seção 6 do FDD).
    """

    def build(retrieval: RetrievalService) -> QueryGraph:
        model = chat_model_for(properties)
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

    return build


Graphs = Annotated[GraphBuilder, Depends(provide_graph_builder)]


def provide_ingestion_builder(properties: Properties) -> IngestionBuilder:
    """Devolve quem monta a ingestão com o chunking pedido no corpo.

    O `ChunkingService` valida na CONSTRUÇÃO, então `chunk_overlap >=
    chunk_size` vira 422 aqui, antes de um PDF ser aberto.
    """

    def build(chunk_size: int, chunk_overlap: int) -> IngestionFacade:
        return IngestionFacade(
            reader=PdfCorpusReader(properties.pdf_dir),
            chunking=ChunkingService(chunk_size, chunk_overlap),
            repository=repository_for(properties),
        )

    return build


Ingestions = Annotated[IngestionBuilder, Depends(provide_ingestion_builder)]


def read_int(options: dict[str, Any], key: str, default: int) -> int:
    """Lê um inteiro de `options`. Chave ausente cai no default; TIPO ERRADO é 422.

    A assimetria é exigência do contrato: chave desconhecida é IGNORADA ("é isso
    que permite ao mesmo frontend falar com projetos de gerações diferentes"),
    mas chave conhecida com valor absurdo é pedido malformado.

    **`bool` é recusado explicitamente**, apesar de ser subclasse de `int` em
    Python: `{"k": true}` chegaria como `k=1` e a consulta devolveria um único
    trecho sem sintoma nenhum.

    A FAIXA (1 a 20) não é verificada aqui — quem a impõe é o construtor do
    `VectorRetrievalService`, para que o limite valha também para as CLIs, que
    não passam por esta função.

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

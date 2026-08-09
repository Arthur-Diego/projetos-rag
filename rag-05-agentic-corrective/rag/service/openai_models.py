"""Construção dos clientes da OpenAI e tradução das falhas deles.

Não é uma camada nem uma classe: são duas fábricas e um tradutor de erro, num
lugar só. Os cinco estágios pagos do grafo (embedding da pergunta no `retrieve`,
`grade`, `rewrite`, `generate` e `check_hallucination`) precisam do MESMO timeout
e da MESMA política de retry, e cinco construções soltas divergiriam no dia em
que o timeout mudasse.

**Sem retry automático** (`max_retries=0`), ao contrário do rag-04. A seção 6 do
FDD é explícita: retry é decisão de quem estuda o custo, não default silencioso.
E aqui o custo é diferente dos irmãos — um grafo com ciclos multiplica cada
retry pelo número de rodadas, que é justamente o erro nº 7 do guia da trilha.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from ..config import RagProperties
from ..exceptions import RagException, ServiceUnavailableException


def create_embeddings(properties: RagProperties) -> Embeddings:
    """O embedador, para o índice e para a pergunta.

    Devolve a interface `Embeddings` do LangChain, e não a classe concreta: é o
    que o `FaissVectorRepository` declara, e é o que permite ao teste do
    repositório rodar com o dublê determinístico da suíte.
    """
    return OpenAIEmbeddings(
        model=properties.embedding_model,
        dimensions=properties.embedding_dimensions,
        api_key=properties.openai_api_key,  # type: ignore[arg-type]
        max_retries=0,
        timeout=properties.request_timeout_s,
    )


def create_chat_model(properties: RagProperties) -> BaseChatModel:
    """O cliente de chat dos quatro estágios que falam com o modelo.

    Um só, sem parâmetro de nome: ao contrário do rag-04 (que tinha `chat_model`
    e `vision_model`), aqui os quatro estágios — grade, rewrite, generate e
    check — usam o mesmo `gpt-4o-mini`. Um parâmetro que hoje recebe sempre o
    mesmo valor é um ponto de divergência esperando acontecer.

    `temperature=0` vem das propriedades e vale inclusive nos estágios
    estruturados: um juiz que muda de opinião entre execuções tornaria o caminho
    percorrido pelo grafo irreprodutível, e o caminho é o que este projeto
    ensina.
    """
    return ChatOpenAI(
        model=properties.chat_model,
        api_key=properties.openai_api_key,  # type: ignore[arg-type]
        temperature=properties.temperature,
        max_retries=0,
        timeout=properties.request_timeout_s,
    )


@contextmanager
def paid_call(stage: str) -> Iterator[None]:
    """Envelopa uma chamada paga traduzindo a falha externa na fronteira.

    A tradução não é zelo: sem ela um timeout da OpenAI sobe até o FastAPI e
    vira 500 em TEXTO PURO, fora do formato `Problem` do contrato. O cliente
    receberia "Internal Server Error" sem saber que a falha foi externa nem o
    que fazer. A matriz da seção 6 do FDD diz 503 `SERVICE_UNAVAILABLE`, e ela
    lista os cinco estágios nominalmente — daí o `stage` na mensagem, que é o
    que diz em QUAL volta do ciclo a conta caiu.

    Mora aqui, e não repetido em cinco serviços, porque a alternativa já foi
    tentada nos irmãos: cinco `try/except` idênticos são cinco lugares para
    esquecer o `from e` e perder o traceback original.

    `RagException` NÃO é traduzida: `EmptyIndexException` subindo do repositório
    é 409 e continuaria 409. Engolir exceção do próprio domínio aqui converteria
    "rode a ingestão" em "a OpenAI caiu", que é diagnóstico errado.

    Raises:
        ServiceUnavailableException: para qualquer falha vinda do cliente.
    """
    try:
        yield
    except RagException:
        raise
    except Exception as e:
        raise ServiceUnavailableException(
            f"a OpenAI não respondeu no estágio {stage} ({type(e).__name__}).\n"
            "       confira a chave, o crédito da conta e a conexão."
        ) from e

"""Construção dos clientes da OpenAI e tradução das falhas deles.

Não é uma camada nem uma classe: são duas fábricas e um tradutor de erro, num
lugar só. Os estágios pagos do grafo (o roteador, o embedding da pergunta no
caminho documentos, o Text-to-SQL e a síntese) precisam do MESMO timeout e da
MESMA política de retry, e construções soltas divergiriam no dia em que o
timeout mudasse.

**Sem retry automático** (`max_retries=0`). A seção 6 do FDD é explícita: retry é
decisão de quem estuda o custo, não default silencioso. No caminho banco isso
importa mais: cada retry automático multiplicaria as chamadas já gastas pela
autocorreção.
"""

from collections.abc import Iterator
from contextlib import contextmanager

from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_openai import ChatOpenAI, OpenAIEmbeddings

from ..config import RagProperties
from ..exceptions import RagException, ServiceUnavailableException


def create_embeddings(properties: RagProperties) -> Embeddings:
    """O embedador, para o índice de documentos e para a pergunta.

    Devolve a interface `Embeddings` do LangChain, e não a classe concreta: é o
    que o `PgVectorRepository` declara, e o que permite ao teste do repositório
    rodar com um dublê determinístico.
    """
    return OpenAIEmbeddings(
        model=properties.embedding_model,
        dimensions=properties.embedding_dimensions,
        api_key=properties.openai_api_key,  # type: ignore[arg-type]
        max_retries=0,
        timeout=properties.request_timeout_s,
    )


def create_chat_model(properties: RagProperties) -> BaseChatModel:
    """O cliente de chat dos três estágios que falam com o modelo.

    Um só, sem parâmetro de nome: o roteador, o Text-to-SQL e a síntese usam o
    mesmo `gpt-4o-mini`. Um parâmetro que hoje recebe sempre o mesmo valor é um
    ponto de divergência esperando acontecer.

    `temperature=0` vem das propriedades e vale inclusive no roteador
    estruturado: um classificador que muda de opinião entre execuções tornaria o
    caminho percorrido irreprodutível, e o caminho é o que este projeto ensina.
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

    A tradução não é zelo: sem ela um timeout da OpenAI sobe até o FastAPI e vira
    500 em TEXTO PURO, fora do formato `Problem` do contrato. A matriz da seção 6
    do FDD diz 503 `SERVICE_UNAVAILABLE`, e o `stage` na mensagem diz em qual
    estágio a conta caiu.

    Mora aqui, e não repetido em cada serviço, porque a alternativa (vários
    `try/except` idênticos) são vários lugares para esquecer o `from e` e perder
    o traceback original.

    `RagException` NÃO é traduzida: `EmptyIndexException` subindo do repositório
    é 409 e continua 409. Engolir exceção do próprio domínio aqui converteria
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

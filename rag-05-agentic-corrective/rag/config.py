"""Configuração do pipeline.

Equivalente ao @ConfigurationProperties do Spring: um objeto imutável que
concentra os parâmetros externos. Um `RagProperties` que existe é válido, porque
a validação acontece na construção e não no uso.

O que NÃO mora aqui como campo: `k`, `chunk_size` e `chunk_overlap`. Eles chegam
por requisição (`options` do contrato) e são declarados em `/capabilities`.
Misturá-los com as propriedades do processo faria parecer que mudam com
reinício, quando mudam a cada chamada. Os DEFAULTS deles são constantes de
módulo, e não valores espalhados pelas rotas e entrypoints, para que
`/capabilities`, `ingest.py` e `ask.py` prometam exatamente o mesmo.

O que muda em relação aos projetos 1 a 4: os TETOS DOS CICLOS do grafo nascem
aqui (ADR-004). Eles são propriedade do processo, não parâmetro de requisição —
deixar o cliente afrouxar o teto seria deixar o cliente afrouxar a proteção da
conta, que é o erro nº 7 do guia da trilha.
"""

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final

from dotenv import load_dotenv

from .exceptions import InvalidConfigurationException

ROOT = Path(__file__).resolve().parent.parent

# ---------------------------------------------------------------------------
# Defaults dos parâmetros de requisição (publicados em /capabilities)
# ---------------------------------------------------------------------------

#: Trechos recuperados por consulta.
DEFAULT_K: Final = 4
MIN_K: Final = 1
MAX_K: Final = 20

#: Caracteres por pedaço e repetição entre pedaços vizinhos. Mesmos valores dos
#: projetos anteriores da trilha: o que este projeto varia é o GRAFO, e mudar o
#: chunking junto tornaria a comparação com o rag-01 inútil.
DEFAULT_CHUNK_SIZE: Final = 1000
DEFAULT_CHUNK_OVERLAP: Final = 150
MIN_CHUNK_SIZE: Final = 100
MAX_CHUNK_SIZE: Final = 8000
MAX_CHUNK_OVERLAP: Final = 2000

# ---------------------------------------------------------------------------
# Tetos dos ciclos do grafo (ADR-004)
# ---------------------------------------------------------------------------

#: Reescritas de query. Estourado, a aresta `decidir` desvia para `web_search`:
#: desiste do corpus local em vez de buscar de novo para sempre.
DEFAULT_MAX_ATTEMPTS: Final = 2

#: Regenerações após a checagem de alucinação. Estourado, a resposta é entregue
#: marcada com `meta.grounded=false`, em vez de tentar de novo.
DEFAULT_MAX_REGENERATION_ATTEMPTS: Final = 2


@dataclass(frozen=True)
class RagProperties:
    """Parâmetros do pipeline. Imutável: ninguém reconfigura em execução."""

    openai_api_key: str

    #: Busca web de fallback. String VAZIA é estado normal e esperado, não erro:
    #: sem chave o nó `web_search` degrada, registra o passo e o grafo segue
    #: (seção 6 do FDD). Ver `web_search_available`.
    tavily_api_key: str = ""

    pdf_dir: Path = ROOT / "pdfs"

    #: Índice FAISS persistido (ADR-002). É diretório, e não host e porta: este
    #: é o único projeto da trilha sem container de vector store. `data/` já
    #: está no `.gitignore` da raiz do workspace.
    index_dir: Path = ROOT / "data" / "faiss"

    # -- Modelos pagos -------------------------------------------------------
    embedding_model: str = "text-embedding-3-small"  # 1536 dimensões
    embedding_dimensions: int = 1536
    chat_model: str = "gpt-4o-mini"
    #: Zero em TODOS os estágios, inclusive nos estruturados (grade e checagem
    #: de alucinação). Um juiz que varia de opinião entre execuções tornaria o
    #: caminho percorrido pelo grafo irreprodutível, e o caminho é o que este
    #: projeto ensina.
    temperature: float = 0.0
    #: Limite da seção 5 do FDD. Sem retry automático: retry é decisão de quem
    #: estuda o custo, não default silencioso.
    request_timeout_s: float = 60.0

    # -- Tetos dos ciclos (ADR-004) -----------------------------------------
    max_attempts: int = DEFAULT_MAX_ATTEMPTS
    max_regeneration_attempts: int = DEFAULT_MAX_REGENERATION_ATTEMPTS

    def __post_init__(self) -> None:
        # Teto negativo passaria despercebido e desligaria o ciclo inteiro;
        # teto ausente (None) não é representável porque o tipo é int. O que
        # sobra a defender é o valor absurdo, e é barato defender na construção.
        if self.max_attempts < 0:
            raise InvalidConfigurationException(
                f"max_attempts não pode ser negativo (recebido: "
                f"{self.max_attempts}).\n"
                "       o teto do ciclo de reescrita é a proteção da conta "
                "(ADR-004); o padrão é 2."
            )
        if self.max_regeneration_attempts < 0:
            raise InvalidConfigurationException(
                f"max_regeneration_attempts não pode ser negativo (recebido: "
                f"{self.max_regeneration_attempts}).\n"
                "       o teto do ciclo de regeneração é a proteção da conta "
                "(ADR-004); o padrão é 2."
            )
        if self.request_timeout_s <= 0:
            raise InvalidConfigurationException(
                f"request_timeout_s deve ser positivo (recebido: "
                f"{self.request_timeout_s})."
            )

    @property
    def web_search_available(self) -> bool:
        """Há chave do Tavily para o nó de fallback.

        Existe como PROPRIEDADE, e não como verificação espalhada, porque três
        lugares precisam da mesma resposta: o nó `web_search`, o `meta` da
        resposta (`web_search_used`) e a montagem das dependências. Três
        checagens de `if properties.tavily_api_key` divergiriam na primeira vez
        que uma delas ganhasse um `.strip()`.
        """
        return bool(self.tavily_api_key)


def load(**overrides: Any) -> RagProperties:
    """Lê o .env do projeto e constrói as propriedades.

    O caminho do .env é FIXO no diretório do projeto. `load_dotenv()` sem
    argumento sobe a árvore de diretórios e, num workspace com dez projetos lado
    a lado, carregaria o .env do vizinho sem avisar.

    Chamador explícito vence o ambiente, que é o que os testes usam.

    Raises:
        InvalidConfigurationException: se `OPENAI_API_KEY` estiver ausente. E
            SÓ por isso: `TAVILY_API_KEY` e as variáveis do LangSmith ausentes
            são estado normal, não falha.
    """
    # `override=True`: sem ele, a primeira carga fixa as chaves em `os.environ`
    # e edições posteriores do .env seriam ignoradas — o servidor promete reler
    # a cada requisição, e a promessa tem que ser verdadeira.
    load_dotenv(ROOT / ".env", override=True)

    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key:
        raise InvalidConfigurationException(
            "OPENAI_API_KEY não definida.\n"
            "       copie .env.example para .env e preencha a chave."
        )

    env_overrides: dict[str, Any] = {}
    if "tavily_api_key" not in overrides:
        # Ausência é caminho normal: nada é levantado aqui, nem sequer avisado.
        # O aviso pertence ao nó que degrada, que é quem sabe se a busca web
        # chegou a ser necessária nesta pergunta.
        env_overrides["tavily_api_key"] = os.environ.get(
            "TAVILY_API_KEY", ""
        ).strip()

    # As variáveis do LangSmith NÃO são lidas aqui de propósito. O tracing é
    # ligado pelo próprio SDK a partir do ambiente (ADR-003); transcrevê-las
    # para `RagProperties` criaria uma segunda fonte de verdade que ninguém
    # consulta.
    return RagProperties(openai_api_key=key, **{**env_overrides, **overrides})

"""Configuração do pipeline.

Equivalente ao @ConfigurationProperties do Spring: um objeto imutável que
concentra os parâmetros externos. Um `RagProperties` que existe é válido, porque
a validação acontece na construção e não no uso.

O que NÃO mora aqui como campo: `k`, `chunk_size` e `chunk_overlap`. Eles chegam
por requisição (`options` do contrato) e são declarados em `/capabilities`.
Os DEFAULTS deles são constantes de módulo, e não valores espalhados pelas rotas
e entrypoints, para que `/capabilities`, `ingest.py` e `ask.py` prometam
exatamente o mesmo.

O que muda em relação ao rag-05: aqui não há teto de ciclo do grafo (o grafo é
um leque sem ciclo), mas há o TETO DE AUTOCORREÇÃO do Text-to-SQL
(`max_sql_attempts`, ADR-003) e a ALLOWLIST de tabelas (`table_allowlist`). Os
dois nascem aqui porque são propriedade do processo: deixar o cliente afrouxar
a allowlist seria deixar o cliente afrouxar a guarda de segurança do SQL.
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

#: Trechos recuperados por consulta no caminho documentos.
DEFAULT_K: Final = 4
MIN_K: Final = 1
MAX_K: Final = 20

#: Caracteres por pedaço e repetição entre pedaços vizinhos. Mesmos valores dos
#: projetos anteriores da trilha: o que este projeto varia é o ROTEADOR, e mudar
#: o chunking junto tornaria a comparação com os irmãos inútil.
DEFAULT_CHUNK_SIZE: Final = 1000
DEFAULT_CHUNK_OVERLAP: Final = 150
MIN_CHUNK_SIZE: Final = 100
MAX_CHUNK_SIZE: Final = 8000
MAX_CHUNK_OVERLAP: Final = 2000

# ---------------------------------------------------------------------------
# Teto de autocorreção do Text-to-SQL (ADR-003)
# ---------------------------------------------------------------------------

#: Tentativas de gerar/corrigir a query no caminho banco. A primeira geração
#: conta como tentativa 1; cada regeneração por erro do banco (ou recusa da
#: guarda) gasta mais uma. Estourado, o caminho banco recusa honestamente em vez
#: de tentar para sempre. É a proteção da conta, não detalhe.
DEFAULT_MAX_SQL_ATTEMPTS: Final = 2

#: Tabelas que o Text-to-SQL pode tocar (ADR-003). `schema_info()` só expõe
#: estas ao prompt, e a guarda recusa referência a qualquer outra. Vem do
#: schema do README (seção "Projeto 6").
DEFAULT_TABLE_ALLOWLIST: Final = ("pedidos", "clientes")


@dataclass(frozen=True)
class RagProperties:
    """Parâmetros do pipeline. Imutável: ninguém reconfigura em execução."""

    openai_api_key: str

    #: Caminho web do roteador. String VAZIA é estado normal e esperado, não
    #: erro: sem chave o caminho web degrada, recusa honestamente e o grafo
    #: segue (seção 6 do FDD). Ver `web_search_available`.
    tavily_api_key: str = ""

    #: Conexão do Postgres+pgvector (caminho documentos, ADR-002). Formato
    #: psycopg3: `postgresql+psycopg://user:senha@host:porta/db`.
    postgres_dsn: str = "postgresql+psycopg://rag:rag@localhost:5432/ragdb"

    #: Coleção pgvector onde os documentos de política são indexados. Uma tabela
    #: lógica dentro do Postgres, gerida pelo `langchain-postgres`.
    collection_name: str = "documentos"

    #: Banco relacional do caminho banco (Text-to-SQL, ADR-002). SQLite
    #: embarcado, recriável por `seed.py`. `data/` está no `.gitignore` da raiz.
    sqlite_path: Path = ROOT / "data" / "vendas.db"

    #: Documentos de política a indexar no pgvector.
    corpus_dir: Path = ROOT / "corpus"

    # -- Modelos pagos -------------------------------------------------------
    embedding_model: str = "text-embedding-3-small"  # 1536 dimensões
    embedding_dimensions: int = 1536
    chat_model: str = "gpt-4o-mini"
    #: Zero em TODOS os estágios, inclusive nos estruturados (o roteador). Um
    #: classificador que varia de opinião entre execuções tornaria o caminho
    #: percorrido irreprodutível, e o caminho é o que este projeto ensina.
    temperature: float = 0.0
    #: Sem retry automático: retry é decisão de quem estuda o custo, não default
    #: silencioso. Num caminho banco com autocorreção, cada retry multiplicaria
    #: as chamadas de LLM.
    request_timeout_s: float = 60.0

    # -- Guarda do Text-to-SQL (ADR-003) ------------------------------------
    max_sql_attempts: int = DEFAULT_MAX_SQL_ATTEMPTS
    table_allowlist: tuple[str, ...] = DEFAULT_TABLE_ALLOWLIST

    def __post_init__(self) -> None:
        # Teto zero ou negativo desligaria a geração de SQL inteira sem sintoma;
        # é barato defender na construção.
        if self.max_sql_attempts < 1:
            raise InvalidConfigurationException(
                f"max_sql_attempts deve ser pelo menos 1 (recebido: "
                f"{self.max_sql_attempts}).\n"
                "       é o teto de autocorreção do Text-to-SQL (ADR-003); o "
                "padrão é 2."
            )
        if not self.table_allowlist:
            raise InvalidConfigurationException(
                "table_allowlist não pode ser vazia.\n"
                "       sem tabelas permitidas, todo SQL é recusado pela guarda "
                "(ADR-003)."
            )
        if self.request_timeout_s <= 0:
            raise InvalidConfigurationException(
                f"request_timeout_s deve ser positivo (recebido: "
                f"{self.request_timeout_s})."
            )

    @property
    def web_search_available(self) -> bool:
        """Há chave do Tavily para o caminho web.

        Existe como PROPRIEDADE, e não como verificação espalhada, porque três
        lugares precisam da mesma resposta: o nó `web_search`, o `descriptor` e
        a montagem das dependências. Três checagens de `if properties.tavily_api_key`
        divergiriam na primeira vez que uma delas ganhasse um `.strip()`.
        """
        return bool(self.tavily_api_key)


def load(**overrides: Any) -> RagProperties:
    """Lê o .env do projeto e constrói as propriedades.

    O caminho do .env é FIXO no diretório do projeto. `load_dotenv()` sem
    argumento sobe a árvore e, num workspace com dez projetos lado a lado,
    carregaria o .env do vizinho sem avisar.

    Chamador explícito vence o ambiente, que é o que os testes usam.

    Raises:
        InvalidConfigurationException: se `OPENAI_API_KEY` estiver ausente. E SÓ
            por isso: `TAVILY_API_KEY`, `POSTGRES_DSN` e as variáveis do
            LangSmith ausentes são estado normal, não falha (há defaults, e o
            caminho web degrada sem chave).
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
        # Ausência é caminho normal: nada é levantado aqui. O aviso pertence ao
        # nó web, que é quem sabe se a busca chegou a ser necessária.
        env_overrides["tavily_api_key"] = os.environ.get("TAVILY_API_KEY", "").strip()
    if "postgres_dsn" not in overrides:
        dsn = os.environ.get("POSTGRES_DSN", "").strip()
        if dsn:
            env_overrides["postgres_dsn"] = dsn
    if "sqlite_path" not in overrides:
        sqlite = os.environ.get("SQLITE_PATH", "").strip()
        if sqlite:
            env_overrides["sqlite_path"] = ROOT / sqlite if not os.path.isabs(sqlite) else Path(sqlite)

    # As variáveis do LangSmith NÃO são lidas aqui de propósito. O tracing é
    # ligado pelo próprio SDK a partir do ambiente (ADR-005); transcrevê-las
    # para `RagProperties` criaria uma segunda fonte de verdade que ninguém
    # consulta.
    return RagProperties(openai_api_key=key, **{**env_overrides, **overrides})

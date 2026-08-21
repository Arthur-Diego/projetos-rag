"""Índice vetorial pgvector sobre Postgres (ADR-002), caminho documentos.

Camada de repositório: tudo que fala com o mundo externo. Aqui o mundo externo é
o Postgres com a extensão pgvector, via `langchain-postgres`.

**Este é o primeiro projeto da trilha com pgvector.** Diferente do FAISS
in-process do rag-05: há host, porta e container (`docker compose up -d
postgres`). Em compensação, a persistência é do banco, não do código.

Nada do vocabulário do PGVector atravessa a fronteira: o que sobe daqui é
`RetrievedChunk`, domínio puro. É o que permite ao grafo ser testado com um
dublê em memória, sem Postgres nenhum.

A contagem e a sondagem de existência usam uma conexão psycopg direta às tabelas
que o `langchain-postgres` mantém (`langchain_pg_collection` e
`langchain_pg_embedding`): a API pública do PGVector não expõe "quantos
documentos há", e `GET /health` e o 409 do caminho documentos precisam saber
disso sem custar um embedding.
"""

from typing import Any, Protocol

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from ..domain.models import Chunk, RetrievedChunk
from ..exceptions import EmptyIndexException, ServiceUnavailableException


class VectorRepository(Protocol):
    """Contrato de qualquer índice consultável pelo caminho documentos.

    Deliberadamente MÍNIMO. O nó `retrieve_docs` só precisa buscar; quem constrói
    o índice é a ingestão, que conhece a implementação concreta. Um Protocol que
    exigisse `rebuild` obrigaria todo dublê da suíte de consulta a implementar
    escrita que ele nunca usa.
    """

    def search(self, query: str, k: int) -> list[RetrievedChunk]:
        """Os k trechos mais próximos, do mais próximo ao mais distante."""
        ...


class IndexWriter(Protocol):
    """Contrato do lado de ESCRITA, usado pela ingestão.

    Separado do `VectorRepository` de propósito: os dois lados têm chamadores
    diferentes (a ingestão escreve, o grafo lê) e fundi-los obrigaria todo dublê
    de consulta a implementar `rebuild`.
    """

    def rebuild(self, chunks: list[Chunk]) -> int:
        """Reconstrói o índice e devolve quantos trechos o anterior tinha."""
        ...


def dsn_for_psycopg(sqlalchemy_dsn: str) -> str:
    """Converte a DSN do SQLAlchemy (`postgresql+psycopg://`) para a do psycopg.

    O `langchain-postgres` usa a forma com dialeto (`+psycopg`); o psycopg cru
    das contagens quer a forma sem ele. Uma função, e não um `.replace` espalhado,
    porque os dois pontos que precisam da conversão divergiriam no primeiro que
    ganhasse um caso especial.
    """
    return sqlalchemy_dsn.replace("+psycopg", "", 1)


class PgVectorRepository:
    """Adaptador do pgvector sobre uma coleção do Postgres.

    O `PGVector` é construído SOB DEMANDA e mantido: `serve.py` responde muitas
    perguntas por processo, e reabrir o pool a cada `/ask` desperdiça a conexão.
    """

    def __init__(
        self, dsn: str, collection_name: str, embeddings: Embeddings
    ) -> None:
        self._dsn = dsn
        self._collection = collection_name
        self._embeddings = embeddings
        self._store: Any = None

    # -- Estado do índice ---------------------------------------------------

    def exists(self) -> bool:
        """Há ao menos um documento indexado nesta coleção.

        Não levanta quando a coleção nunca foi criada: coleção ausente é o estado
        normal de um clone novo, e tratá-lo como erro faria `GET /health`
        estourar em vez de reportar `degraded`.

        Raises:
            ServiceUnavailableException: se o Postgres não responder.
        """
        return self.existing_count() > 0

    def existing_count(self) -> int:
        """Quantos documentos a coleção tem, ou 0 se ela não existe.

        É o `previous_chunks` do `IngestionReport`. Ausência é resposta legítima
        (ninguém ingeriu ainda), não o erro 409.

        Raises:
            ServiceUnavailableException: se o Postgres não responder.
        """
        import psycopg
        from psycopg import errors as pg_errors

        try:
            with psycopg.connect(dsn_for_psycopg(self._dsn)) as conn:
                with conn.cursor() as cur:
                    try:
                        cur.execute(
                            "SELECT count(*) FROM langchain_pg_embedding e "
                            "JOIN langchain_pg_collection c "
                            "ON e.collection_id = c.uuid WHERE c.name = %s",
                            (self._collection,),
                        )
                    except pg_errors.UndefinedTable:
                        # As tabelas do langchain-postgres ainda não existem:
                        # ninguém ingeriu. É zero, não erro.
                        return 0
                    row = cur.fetchone()
                    return int(row[0]) if row else 0
        except pg_errors.UndefinedTable:
            return 0
        except psycopg.OperationalError as error:
            raise ServiceUnavailableException(
                f"o Postgres não respondeu em {dsn_for_psycopg(self._dsn)} "
                f"({type(error).__name__}).\n"
                "       suba com: docker compose up -d postgres"
            ) from error

    def require_index(self) -> int:
        """Confirma que há documentos e devolve quantos.

        Chamada ANTES de qualquer estágio pago do caminho documentos: perguntar
        contra índice ausente não deve custar dinheiro.

        Raises:
            EmptyIndexException: 409 na API e exit 1 na CLI.
            ServiceUnavailableException: 503, se o Postgres não responder.
        """
        total = self.existing_count()
        if total == 0:
            raise EmptyIndexException(
                f"a coleção pgvector '{self._collection}' está vazia ou não "
                "existe.\n"
                "       rode `python ingest.py` para indexar os documentos de "
                "corpus/."
            )
        return total

    # -- Escrita ------------------------------------------------------------

    def rebuild(self, chunks: list[Chunk]) -> int:
        """Reconstrói a coleção do zero e devolve quantos trechos a anterior tinha.

        Reconstrói, e não acrescenta: rodar duas vezes sem reconstruir produziria
        duplicatas, e duplicata em índice vetorial ocupa vaga entre os k mais
        próximos com o mesmo conteúdo.

        Raises:
            ServiceUnavailableException: se o Postgres não responder.
        """
        previous = self.existing_count()
        documents = [
            Document(
                page_content=chunk.text,
                metadata={"source": chunk.source, "page": chunk.page},
            )
            for chunk in chunks
        ]
        try:
            store = self._connect()
            store.delete_collection()
            store.create_collection()
            store.add_documents(documents)
        except ServiceUnavailableException:
            raise
        except Exception as error:
            raise ServiceUnavailableException(
                f"falha ao escrever no pgvector ({type(error).__name__}).\n"
                "       confira se o Postgres está de pé: "
                "docker compose up -d postgres"
            ) from error
        return previous

    # -- Leitura ------------------------------------------------------------

    def search(self, query: str, k: int) -> list[RetrievedChunk]:
        """Os k trechos mais próximos, já convertidos em domínio.

        O PGVector devolve `(Document, score)` onde o score é a DISTÂNCIA (cosseno
        por padrão): menor é mais próximo. Sobe como `distance`, sem conversão,
        porque é a mesma escala que o contrato documenta.

        Raises:
            EmptyIndexException: 409, se a coleção estiver vazia.
            ServiceUnavailableException: 503, se o Postgres ou o embedding falhar.
        """
        self.require_index()
        try:
            store = self._connect()
            results = store.similarity_search_with_score(query, k=k)
        except ServiceUnavailableException:
            raise
        except Exception as error:
            raise ServiceUnavailableException(
                f"falha na busca no pgvector ({type(error).__name__}).\n"
                "       confira o Postgres e a chave da OpenAI (embedding da "
                "pergunta)."
            ) from error
        return [
            RetrievedChunk(
                text=document.page_content,
                source=str(document.metadata.get("source", "desconhecido")),
                page=_as_page(document.metadata.get("page")),
                distance=float(distance),
            )
            for document, distance in results
        ]

    def _connect(self) -> Any:
        if self._store is None:
            from langchain_postgres import PGVector

            self._store = PGVector(
                embeddings=self._embeddings,
                collection_name=self._collection,
                connection=self._dsn,
                use_jsonb=True,
            )
        return self._store


def _as_page(value: object) -> int | None:
    """Página do metadado, ou None quando não há.

    Defensivo: o metadado volta do JSONB e um índice gravado por versão anterior
    pode não ter a chave. `None` faz o campo ser OMITIDO da resposta; um
    `int(value)` cru viraria `TypeError` no meio de uma consulta.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value

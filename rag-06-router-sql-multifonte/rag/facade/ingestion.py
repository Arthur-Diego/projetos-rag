"""Caso de uso de indexação dos documentos no pgvector.

**A ingestão MANTÉM a facade** (ADR-001). A troca de `facade/` por `graph/` vale
para a CONSULTA, onde o roteamento é a orquestração; aqui não há ramificação nem
estado a acumular, há uma sequência de quatro passos. Modelá-la como grafo seria
cerimônia sem ganho.

Esta camada não conhece terminal, argparse nem requisição HTTP: recebe nada,
devolve um `IngestionReport`, e quem apresenta decide como mostrar. É essa
ausência que a torna chamável por `ingest.py` e por `POST /ingest` sem diferença.

Só ingere o caminho documentos (pgvector). O caminho banco tem outro fluxo de
dados: `seed.py` cria o `data/vendas.db`, e isso não é indexação.
"""

import time

from ..domain.models import IngestionReport
from ..exceptions import EmptyCorpusException
from ..repository.corpus_reader import CorpusReader
from ..repository.pgvector_adapter import IndexWriter
from ..service.chunking import ChunkingService


class IngestionFacade:
    """Orquestra ler -> dividir -> vetorizar -> gravar a coleção pgvector."""

    def __init__(
        self,
        reader: CorpusReader,
        chunking: ChunkingService,
        repository: IndexWriter,
    ) -> None:
        self._reader = reader
        self._chunking = chunking
        self._repository = repository

    def files(self) -> list[str]:
        """O que SERÁ indexado, antes de indexar.

        Exposto separado de `ingest()` porque o chamador precisa ver a lista
        antes de o trabalho começar: um documento que não deveria estar no corpus
        aparece aqui, e não quando uma resposta citar uma fonte estranha.
        """
        return [path.name for path in self._reader.files()]

    def ingest(self) -> IngestionReport:
        """Reconstrói a coleção a partir de `corpus/` e devolve o relatório.

        O corpus vazio é checado ANTES de tudo: é barato, não depende de ler
        documento nenhum, e evita gastar leitura para descobrir que não havia o
        que ler. O `rebuild` do pgvector substitui a coleção anterior num passo
        (ADR-002).

        Raises:
            EmptyCorpusException: se não há documento em `corpus/`. Vira 422.
            ServiceUnavailableException: propagada quando a OpenAI (embedding) ou
                o Postgres não respondem. Vira 503.
        """
        started = time.perf_counter()

        if not self._reader.files():
            raise EmptyCorpusException(
                "não há nenhum documento para indexar em corpus/.\n"
                "       coloque os documentos de política (.md ou .txt) lá e "
                "rode de novo.\n"
                "       a coleção atual foi PRESERVADA: nada foi apagado."
            )

        pages = self._reader.read()
        chunks = self._chunking.split(pages)

        if not chunks:
            raise EmptyCorpusException(
                "os documentos de corpus/ não produziram texto extraível.\n"
                "       a coleção atual foi PRESERVADA: nada foi apagado."
            )

        previous_chunks = self._repository.rebuild(chunks)

        return IngestionReport(
            pages=len(pages),
            chunks=len(chunks),
            chunk_size=self._chunking.chunk_size,
            chunk_overlap=self._chunking.chunk_overlap,
            previous_chunks=previous_chunks,
            seconds=time.perf_counter() - started,
        )

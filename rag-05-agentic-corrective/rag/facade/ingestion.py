"""Caso de uso de indexação.

**A ingestão MANTÉM a facade** (ADR-001). A troca de `facade/` por `graph/` vale
para a CONSULTA, onde o `StateGraph` é a orquestração; aqui não há ciclo, não há
decisão condicional e não há estado a acumular — há uma sequência de quatro
passos. Modelá-la como grafo seria cerimônia sem ganho.

Esta camada não conhece terminal, argparse nem requisição HTTP: recebe nada,
devolve um `IngestionReport`, e quem apresenta decide como mostrar. É essa
ausência que a torna chamável por `ingest.py` e por `POST /ingest` sem uma linha
de diferença.
"""

import time

from ..domain.models import IngestionReport
from ..exceptions import EmptyCorpusException
from ..repository.corpus_reader import CorpusReader
from ..repository.faiss_adapter import IndexWriter
from ..service.chunking import ChunkingService


class IngestionFacade:
    """Orquestra ler -> dividir -> vetorizar -> gravar o índice."""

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
        antes de o trabalho começar: um PDF que não deveria estar no corpus
        aparece aqui, e não quando uma resposta citar uma fonte estranha.
        """
        return [path.name for path in self._reader.files()]

    def ingest(self) -> IngestionReport:
        """Reconstrói o índice a partir de `pdfs/` e devolve o relatório.

        **A ordem é deliberada e diverge da dos projetos 1 a 3.** Lá a coleção
        era apagada ANTES da leitura, para que uma falha deixasse o índice vazio
        e barulhento em vez de velho e silencioso. Aqui não existe "apagar
        antes": o `save_local` do FAISS escreve o índice pronto por cima do
        anterior (ADR-002), então a substituição já é o último passo e uma falha
        no meio — 503 da OpenAI no embedding, por exemplo — deixa o índice
        anterior intacto e utilizável. Não há estado intermediário a proteger.

        O corpus vazio é checado ANTES de tudo: é barato, não depende de
        conseguir ler nenhum PDF, e evita gastar leitura para descobrir que não
        havia o que ler.

        Raises:
            EmptyCorpusException: se não há PDF em `pdfs/`. Vira 422.
            ServiceUnavailableException: propagada pela camada de embeddings
                quando a OpenAI não responde. Vira 503.
        """
        started = time.perf_counter()

        if not self._reader.files():
            raise EmptyCorpusException(
                "não há nenhum PDF para indexar em pdfs/.\n"
                "       coloque os PDFs do corpus lá e rode de novo.\n"
                "       o índice atual foi PRESERVADO: nada foi apagado."
            )

        pages = self._reader.read()
        chunks = self._chunking.split(pages)

        if not chunks:
            raise EmptyCorpusException(
                "os PDFs de pdfs/ não produziram texto extraível.\n"
                "       quase sempre é PDF escaneado: imagem sem camada de "
                "texto.\n"
                "       OCR está fora do escopo deste projeto; use um corpus "
                "com texto.\n"
                "       o índice atual foi PRESERVADO: nada foi apagado."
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

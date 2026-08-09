"""Indexação do corpus.

    .venv/bin/python ingest.py                    # usa os defaults
    .venv/bin/python ingest.py --chunk-size 400   # experimento de chunking

Faz duas coisas e só duas: adapta a linha de comando (controller) e pede a
montagem ao `composition.py`. O caso de uso vive na `IngestionFacade`, que não
sabe que existe um terminal, e a impressão vive no `ConsoleReporter`, que é o
único componente que escreve.

**Rode isto UMA VEZ por corpus.** O índice fica em `data/faiss/` (ADR-002) e as
execuções seguintes de `ask.py` e `serve.py` apenas o carregam: os embeddings do
corpus são pagos aqui, e só aqui. Reingerir sem necessidade é dinheiro gasto
para chegar ao mesmo índice.
"""

import argparse
import sys

from composition import build_ingestion
from rag import config
from rag.config import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE
from rag.exceptions import RagException
from rag.presenter.console_reporter import ConsoleReporter


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Indexa os PDFs de pdfs/.")
    parser.add_argument(
        "--chunk-size",
        type=int,
        default=DEFAULT_CHUNK_SIZE,
        help=f"caracteres por pedaço (default: {DEFAULT_CHUNK_SIZE})",
    )
    parser.add_argument(
        "--chunk-overlap",
        type=int,
        default=DEFAULT_CHUNK_OVERLAP,
        help=f"caracteres repetidos entre pedaços (default: {DEFAULT_CHUNK_OVERLAP})",
    )
    return parser.parse_args()


def main() -> int:
    reporter = ConsoleReporter()

    try:
        args = parse_args()
        properties = config.load()
        facade = build_ingestion(properties, args.chunk_size, args.chunk_overlap)

        # A listagem vem ANTES do trabalho: é onde um PDF que não deveria estar
        # no corpus aparece, em vez de ser descoberto quando uma resposta citar
        # uma fonte estranha.
        reporter.files(properties.pdf_dir, facade.files())

        reporter.ingestion(facade.ingest())
        reporter.diagnostic(f"índice salvo em {properties.index_dir}")
    except RagException as error:
        # A camada levanta, o entrypoint encerra. Exit 1 é o que a seção 6 do
        # FDD promete para a CLI onde a API devolveria 4xx ou 5xx.
        reporter.failure(str(error))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

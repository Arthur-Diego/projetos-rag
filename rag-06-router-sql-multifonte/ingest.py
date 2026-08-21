"""Indexação dos documentos de política em `corpus/` no pgvector.

    .venv/bin/python ingest.py

Faz duas coisas: adapta o mundo externo (configuração) e monta a ingestão pelo
`composition.py`. Só indexa o caminho documentos; o caminho banco é semeado por
`seed.py`, que é outro fluxo de dados.

Exige o Postgres de pé: `docker compose up -d postgres`.
"""

import sys

from composition import build_ingestion
from rag import config
from rag.exceptions import RagException
from rag.presenter.console_reporter import ConsoleReporter


def main() -> int:
    reporter = ConsoleReporter()
    try:
        properties = config.load()
        facade = build_ingestion(properties)
        reporter.files(properties.corpus_dir, facade.files())
        report = facade.ingest()
        reporter.ingestion(report)
    except RagException as e:
        reporter.failure(str(e))
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())

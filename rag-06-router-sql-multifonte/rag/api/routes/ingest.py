"""POST /ingest — indexa os documentos de `corpus/` no pgvector.

Operação cara e destrutiva, como o contrato descreve: o `rebuild` substitui a
coleção anterior (ADR-002). Reconstruir, e não acrescentar, é decisão de desenho.

**Rode isto UMA VEZ por corpus.** É aqui que os embeddings dos documentos são
pagos; `/ask` (caminho documentos) apenas consulta o que ficou no Postgres. O
caminho banco tem outro fluxo: `seed.py`, que não passa por aqui.
"""

from typing import Any

from fastapi import APIRouter

from ...config import DEFAULT_CHUNK_OVERLAP, DEFAULT_CHUNK_SIZE
from ..dependencies import Ingestions, Presenter, read_int
from ..schemas import IngestRequest

router = APIRouter()


@router.post("/ingest")
def ingest(
    ingestions: Ingestions,
    presenter: Presenter,
    # Corpo OPCIONAL, e o `= None` é exigência do contrato (`requestBody:
    # required: false`). Com o corpo obrigatório na assinatura, uma chamada sem
    # corpo é recusada pelo PYDANTIC, antes do tratador de erros, e a resposta
    # sai no formato dele em vez do `Problem` do contrato.
    body: IngestRequest | None = None,
) -> dict[str, Any]:
    """Ingere o corpus e devolve o `IngestionReport` da 1.3.0.

    A facade é montada aqui, e não injetada pronta, porque `chunk_size` e
    `chunk_overlap` chegam em `options`. A validação dos dois acontece na
    construção, antes de um documento ser aberto.
    """
    options = body.options if body is not None else {}
    chunk_size = read_int(options, "chunk_size", DEFAULT_CHUNK_SIZE)
    chunk_overlap = read_int(options, "chunk_overlap", DEFAULT_CHUNK_OVERLAP)

    facade = ingestions(chunk_size, chunk_overlap)
    return presenter.ingestion(facade.ingest())

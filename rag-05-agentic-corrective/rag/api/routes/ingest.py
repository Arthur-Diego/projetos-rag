"""POST /ingest — indexa `pdfs/`, reconstruindo o índice.

Operação cara e destrutiva, como o contrato descreve: o `save_local` do FAISS
escreve o índice novo por cima do anterior (ADR-002). Reconstruir, e não
acrescentar, é decisão de desenho — duplicata em índice vetorial ocupa vaga
entre os k mais próximos com o mesmo conteúdo.

**Rode isto UMA VEZ por corpus.** É aqui que os embeddings do corpus são pagos;
`/ask` apenas carrega o que ficou em disco.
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
    # Corpo OPCIONAL, e o `= None` é exigência do contrato: a 1.2.0 declara
    # `requestBody: required: false`. Com o corpo obrigatório na assinatura, uma
    # chamada sem corpo é recusada pelo PYDANTIC, antes do tratador de erros, e
    # a resposta sai no formato dele em vez do `Problem` do contrato.
    #
    # Fica por último na assinatura porque é o único parâmetro com valor padrão.
    body: IngestRequest | None = None,
) -> dict[str, Any]:
    """Ingere o corpus e devolve o `IngestionReport` da 1.2.0.

    A facade é montada aqui, e não injetada pronta, porque `chunk_size` e
    `chunk_overlap` chegam em `options`: é o caso que a regra 2.5 da guideline
    separa. A validação dos dois acontece na construção, antes de um PDF ser
    aberto — `chunk_overlap >= chunk_size` é 422.
    """
    options = body.options if body is not None else {}
    chunk_size = read_int(options, "chunk_size", DEFAULT_CHUNK_SIZE)
    chunk_overlap = read_int(options, "chunk_overlap", DEFAULT_CHUNK_OVERLAP)

    facade = ingestions(chunk_size, chunk_overlap)
    return presenter.ingestion(facade.ingest())

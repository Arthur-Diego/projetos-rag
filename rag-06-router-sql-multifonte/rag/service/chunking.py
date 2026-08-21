"""Divisão das páginas em pedaços indexáveis.

Camada de serviço: regra pura sobre o que o repositório leu. Não conhece o
formato de entrada nem o índice vetorial.

A validação de `chunk_overlap >= chunk_size` mora AQUI, na construção, e não na
rota nem no entrypoint. É o que garante que os chamadores possíveis (`ingest.py`,
`POST /ingest`, teste) recebam a mesma recusa: uma regra replicada diverge no
primeiro lugar que for ajustado.
"""

from langchain_text_splitters import RecursiveCharacterTextSplitter

from ..config import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    MAX_CHUNK_OVERLAP,
    MAX_CHUNK_SIZE,
    MIN_CHUNK_SIZE,
)
from ..domain.models import Chunk, Page
from ..exceptions import InvalidParameterException


class ChunkingService:
    """Envelopa o `RecursiveCharacterTextSplitter` preservando a procedência."""

    def __init__(
        self,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
        chunk_overlap: int = DEFAULT_CHUNK_OVERLAP,
    ) -> None:
        """Valida os parâmetros na CONSTRUÇÃO.

        Um `ChunkingService` que existe é utilizável. Validar no `split()` faria
        a recusa acontecer DEPOIS de o corpus ter sido lido do disco.

        Raises:
            InvalidParameterException: vira 422. Cobre tamanho fora da faixa,
                sobreposição negativa ou acima do teto, e sobreposição maior ou
                igual ao tamanho.
        """
        if not MIN_CHUNK_SIZE <= chunk_size <= MAX_CHUNK_SIZE:
            raise InvalidParameterException(
                f"chunk_size deve ficar entre {MIN_CHUNK_SIZE} e "
                f"{MAX_CHUNK_SIZE} (recebido: {chunk_size}).\n"
                f"       o padrão é {DEFAULT_CHUNK_SIZE}."
            )
        if not 0 <= chunk_overlap <= MAX_CHUNK_OVERLAP:
            raise InvalidParameterException(
                f"chunk_overlap deve ficar entre 0 e {MAX_CHUNK_OVERLAP} "
                f"(recebido: {chunk_overlap}).\n"
                f"       o padrão é {DEFAULT_CHUNK_OVERLAP}."
            )
        if chunk_overlap >= chunk_size:
            raise InvalidParameterException(
                f"chunk_overlap ({chunk_overlap}) deve ser MENOR que chunk_size "
                f"({chunk_size}).\n"
                "       sobreposição maior ou igual ao tamanho faz cada pedaço "
                "conter o anterior:\n"
                "       o índice incha, os embeddings são pagos por texto "
                "repetido e a busca piora.\n"
                f"       use algo em torno de 15% do tamanho (padrão: "
                f"{DEFAULT_CHUNK_SIZE}/{DEFAULT_CHUNK_OVERLAP})."
            )

        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self._splitter = RecursiveCharacterTextSplitter(
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    def split(self, pages: list[Page]) -> list[Chunk]:
        """Divide cada página, carregando `source` e `page` para cada pedaço.

        A procedência é copiada da página para TODOS os pedaços que saíram dela.
        Sem isso o índice guardaria texto anônimo, e `Hit.source`/`Hit.page` não
        teriam de onde ser preenchidos.
        """
        chunks: list[Chunk] = []
        for page in pages:
            for text in self._splitter.split_text(page.text):
                chunks.append(Chunk(text=text, source=page.source, page=page.number))
        return chunks

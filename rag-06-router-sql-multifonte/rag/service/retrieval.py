"""Busca dos trechos no índice pgvector (caminho documentos).

O nó `retrieve_docs` consome o `RetrievalService` daqui e NUNCA o repositório
direto: é o que permite ao grafo inteiro rodar na suíte com um dublê em memória,
sem Postgres e sem embedding pago.

`k` é validado na CONSTRUÇÃO e não no uso. Os dois chamadores possíveis (a rota
`POST /ask` e a CLI `ask.py`) recebem assim a mesma recusa 422, em vez de uma
validação replicada que diverge no primeiro dos dois que for ajustado.
"""

from collections.abc import Sequence
from typing import Final, Protocol

from ..config import DEFAULT_K, MAX_K, MIN_K
from ..domain.models import Hit, RetrievedChunk
from ..exceptions import InvalidParameterException

#: Caracteres do trecho que sobem ao cliente em `Hit.excerpt`. O texto inteiro
#: fica no `RetrievedChunk`, interno: mandar o chunk completo pelo fio devolveria
#: o corpus recuperado a cada pergunta, sem erro nenhum aparecer.
EXCERPT_CHARS: Final = 320


class RetrievalService(Protocol):
    """Contrato de qualquer busca de trechos no caminho documentos."""

    @property
    def k(self) -> int:
        """Quantos trechos cada consulta pede."""
        ...

    def retrieve(self, question: str) -> list[RetrievedChunk]:
        """Os trechos mais próximos da pergunta, do mais próximo ao mais distante."""
        ...


class PgVectorRetrievalService:
    """Adaptador sobre a coleção pgvector (ADR-002).

    Fininho de propósito: quem embeda a pergunta e converte metadado em domínio é
    o repositório. O que este serviço acrescenta é a validação de `k`.
    """

    def __init__(self, repository: "_Searchable", k: int = DEFAULT_K) -> None:
        """Valida `k` na construção.

        Raises:
            InvalidParameterException: vira 422, `k` fora de 1 a 20.
        """
        if not MIN_K <= k <= MAX_K:
            raise InvalidParameterException(
                f"k deve ficar entre {MIN_K} e {MAX_K} (recebido: {k}).\n"
                f"       o padrão é {DEFAULT_K}."
            )
        self._repository = repository
        self._k = k

    @property
    def k(self) -> int:
        return self._k

    def retrieve(self, question: str) -> list[RetrievedChunk]:
        """Busca no índice.

        Raises:
            EmptyIndexException: 409, sobe intacta do repositório.
            ServiceUnavailableException: 503, se o Postgres ou o embedding falhar.
        """
        return self._repository.search(question, self._k)


class _Searchable(Protocol):
    """A parte do `VectorRepository` que este serviço usa.

    Declarada aqui, e não importada de `repository/`, para que a camada de serviço
    não dependa da de repositório na direção errada — `PgVectorRepository`
    satisfaz este contrato estruturalmente, sem herança nem import.
    """

    def search(self, query: str, k: int) -> list[RetrievedChunk]: ...


def to_hit(chunk: RetrievedChunk, excerpt_chars: int = EXCERPT_CHARS) -> Hit:
    """Converte um trecho interno no `Hit` que o cliente vê.

    Mora no serviço, e não no apresentador, porque a conversão é a mesma para as
    duas saídas (CLI e HTTP) e porque um `Hit` vindo da web sai com `page` e
    `distance` AUSENTES — o `RetrievedChunk` do caminho web já traz os dois como
    `None`, e copiá-los sem inventar zero é todo o cuidado que a regra exige.
    """
    text = chunk.text.strip()
    excerpt = text if len(text) <= excerpt_chars else text[:excerpt_chars].rstrip() + "..."
    return Hit(
        source=chunk.source,
        excerpt=excerpt,
        page=chunk.page,
        distance=chunk.distance,
    )


def to_hits(chunks: Sequence[RetrievedChunk]) -> tuple[Hit, ...]:
    """Os trechos, na forma que o contrato publica."""
    return tuple(to_hit(chunk) for chunk in chunks)

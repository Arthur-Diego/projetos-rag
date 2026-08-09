"""Busca dos trechos candidatos no índice local.

Primeiro estágio do ciclo corretivo, e o único que fala com o corpus. O nó
`retrieve` (task_03) consome o `RetrievalService` daqui e NUNCA o repositório
direto: é o que permite ao grafo inteiro rodar na suíte com um dublê em memória,
sem índice em disco e sem embedding pago.

**Por que há `Protocol` aqui, apesar do ADR-006 do rag-04.** Lá a regra é não
criar Protocol quando o único ponto de troca plausível é o modelo, que já chega
atrás de interface do LangChain. Não é o caso: o ponto de troca aqui é a
ESTRATÉGIA de busca (densa hoje, híbrida no rag-03 ao lado), e os testes do
grafo precisam de um retriever que devolva trechos combinados por eles, sem
FAISS nenhum por baixo.

`k` é validado na CONSTRUÇÃO e não no uso. Os dois chamadores possíveis — a rota
`POST /ask` e a CLI `ask.py` — recebem assim a mesma recusa 422, em vez de uma
validação replicada que diverge no primeiro dos dois que for ajustado.
"""

from collections.abc import Sequence
from typing import Final, Protocol

from ..config import DEFAULT_K, MAX_K, MIN_K
from ..domain.models import Hit, RetrievedChunk
from ..exceptions import InvalidParameterException
from .openai_models import paid_call

#: Caracteres do trecho que sobem ao cliente em `Hit.excerpt`. O texto inteiro
#: fica no `RetrievedChunk`, que é interno: mandar o chunk completo pelo fio
#: devolveria o corpus recuperado a cada pergunta, sem erro nenhum aparecer.
EXCERPT_CHARS: Final = 320


class RetrievalService(Protocol):
    """Contrato de qualquer busca de trechos candidatos."""

    @property
    def k(self) -> int:
        """Quantos trechos cada rodada pede.

        Faz parte do contrato porque o nó escreve `steps: ["retrieve: k=4, 4
        docs"]`: sem isto o nó teria que receber o `k` por outro caminho e as
        duas fontes poderiam discordar.
        """
        ...

    def retrieve(self, question: str) -> list[RetrievedChunk]:
        """Os trechos mais próximos da pergunta, do mais próximo ao mais distante."""
        ...


class VectorRetrievalService:
    """Adaptador sobre o índice FAISS persistido (ADR-002).

    Fininho de propósito: quem embeda a pergunta e converte metadado em domínio
    é o repositório. O que este serviço acrescenta é a validação de `k` e a
    tradução da falha da OpenAI — o embedding da pergunta é chamada PAGA, e a
    matriz da seção 6 do FDD lista o `retrieve` entre os estágios que viram 503.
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
        """Busca no índice, traduzindo falha externa na fronteira.

        Raises:
            EmptyIndexException: 409, sobe intacta do repositório — perguntar
                contra índice ausente é erro do estado, não da OpenAI.
            ServiceUnavailableException: 503, se o embedding da pergunta falhar.
        """
        with paid_call("retrieve"):
            return self._repository.search(question, self._k)


class _Searchable(Protocol):
    """A parte do `VectorRepository` que este serviço usa.

    Declarada aqui, e não importada de `repository/`, para que a camada de
    serviço não dependa da de repositório na direção errada — `VectorRepository`
    satisfaz este contrato estruturalmente, sem herança nem import.
    """

    def search(self, query: str, k: int) -> list[RetrievedChunk]: ...


def to_hit(chunk: RetrievedChunk, excerpt_chars: int = EXCERPT_CHARS) -> Hit:
    """Converte um trecho interno no `Hit` que o cliente vê.

    Mora no serviço de busca, e não no apresentador, porque a conversão é a
    mesma para as duas saídas (CLI e HTTP) e porque um `Hit` vindo da web tem
    que sair com `page` e `distance` AUSENTES — o `RetrievedChunk` do
    `web_search` já traz os dois como `None`, e copiá-los sem inventar zero é
    todo o cuidado que a regra exige.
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
    """Os trechos aprovados, na forma que o contrato 1.2.0 publica."""
    return tuple(to_hit(chunk) for chunk in chunks)

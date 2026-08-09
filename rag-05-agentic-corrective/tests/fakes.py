"""Dublês da suíte.

Escopo de teste fixado em `docs/guidelines/README.md`: pytest com dublês, nada
tocando a API paga. Estes são os dublês que tornam isso possível. Escritos à
mão, e não por biblioteca de mock: um `MagicMock` aceita qualquer chamada e
passaria feliz por uma assinatura que o código real não tem.

Os dublês CONTAM as invocações. Metade do que esta suíte pergunta não é "o
resultado está certo?" e sim "quantas vezes isto foi chamado?" — que é a única
forma de verificar que uma reingestão substitui em vez de acrescentar, e (nas
tasks seguintes) que os tetos do ADR-004 seguram os ciclos.
"""

import hashlib
from collections.abc import Sequence
from pathlib import Path
from typing import Any

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.embeddings import Embeddings
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult
from langchain_core.runnables import Runnable, RunnableLambda

from rag.config import RagProperties
from rag.domain.models import Chunk, Page, RetrievedChunk
from rag.exceptions import EmptyIndexException
from rag.graph.build import QueryGraph, build_query_graph
from rag.graph.nodes import GraphNodes
from rag.service.generation import REFUSAL_PHRASE
from rag.service.grader import Grade, GradedChunk
from rag.service.hallucination_check import Grounding
from rag.service.retrieval import RetrievalService
from rag.service.web_search import WebSearchResult

#: Dimensão dos vetores do dublê. Pequena de propósito: o FAISS real roda em
#: cima disto na suíte, e 1536 dimensões só gastariam CPU sem provar nada a
#: mais. Nada no código de produção depende deste número — a dimensão real vem
#: de `RagProperties.embedding_dimensions`.
FAKE_DIMENSIONS = 16


class DeterministicEmbeddings(Embeddings):
    """Embeddings dublê, no contrato do `Embeddings` do LangChain.

    HERDA de `Embeddings` em vez de apenas ter os métodos certos, e isso não é
    preferência de estilo: o `FAISS` faz `isinstance(embedding_function,
    Embeddings)` e, para quem não passa no teste, cai num caminho legado que
    trata o objeto como função — `TypeError: object is not callable` na primeira
    busca. Tipagem estrutural não basta quando a biblioteca de fora verifica
    nominalmente.

    Determinístico e SEM REDE: o mesmo texto sempre produz o mesmo vetor,
    inclusive entre processos. Usa `md5` e não o `hash()` embutido de propósito
    — o `hash()` de string é aleatorizado por processo em Python, e um índice
    gravado numa execução buscaria lixo na seguinte. Esse é exatamente o defeito
    que o teste de round-trip `save_local`/`load_local` existe para pegar, e um
    dublê instável o esconderia.

    A similaridade é grosseira, por sobreposição de palavras, e isso basta: o
    que o teste do repositório verifica é que o índice devolve o trecho certo
    com procedência e distância, não a qualidade de um modelo de embedding.
    """

    def __init__(self) -> None:
        self.embed_documents_calls = 0
        self.embedded_texts = 0
        self.embed_query_calls = 0

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        self.embed_documents_calls += 1
        self.embedded_texts += len(texts)
        return [self._vector(text) for text in texts]

    def embed_query(self, text: str) -> list[float]:
        self.embed_query_calls += 1
        return self._vector(text)

    @staticmethod
    def _vector(text: str) -> list[float]:
        vector = [0.0] * FAKE_DIMENSIONS
        for word in text.lower().split():
            digest = hashlib.md5(word.encode("utf-8")).digest()
            vector[digest[0] % FAKE_DIMENSIONS] += 1.0
        return vector


class FakeCorpusReader:
    """Leitor dublê, no contrato do `CorpusReader`.

    Recebe as páginas prontas: a suíte não tem PDF nenhum a ler, e não deveria
    ter — o que a ingestão precisa provar é a ORQUESTRAÇÃO (validar, dividir,
    reconstruir, relatar), e amarrá-la a um arquivo de disco tornaria o teste
    lento e dependente de um corpus que o `.gitignore` não versiona.
    """

    def __init__(self, pages: list[Page], names: list[str] | None = None) -> None:
        self.pages = pages
        self._names = names if names is not None else _names_of(pages)
        self.read_calls = 0

    def files(self) -> list[Path]:
        return [Path("pdfs") / name for name in self._names]

    def read(self) -> list[Page]:
        self.read_calls += 1
        return self.pages


class RecordingRepository:
    """Índice dublê em memória, no contrato usado pela `IngestionFacade`.

    Guarda os chunks da última reconstrução e devolve a contagem ANTERIOR, que é
    o `previous_chunks` do relatório. É o que permite ao teste de reingestão
    provar que a segunda rodada substitui a primeira em vez de somar a ela — a
    diferença entre um índice com 3 chunks e um com 6 chunks duplicados, que na
    busca aparece como resultados repetidos e não como erro.
    """

    def __init__(self) -> None:
        self.chunks: list[Chunk] = []
        self.rebuilds = 0

    def rebuild(self, chunks: list[Chunk]) -> int:
        self.rebuilds += 1
        previous = len(self.chunks)
        self.chunks = list(chunks)
        return previous

    def existing_count(self) -> int:
        return len(self.chunks)


class FakeChatModel(BaseChatModel):
    """Modelo de chat dublê, no contrato do `BaseChatModel` do LangChain.

    HERDA de `BaseChatModel` pelo mesmo motivo que o `DeterministicEmbeddings`
    herda de `Embeddings`: os adaptadores declaram o tipo nominal, e um dublê
    apenas estruturalmente compatível reprovaria no mypy — que é a única coisa
    que verifica as fronteiras deste projeto, já que `Protocol` não existe em
    runtime.

    Serve os dois modos de chamada:

    - TEXTO (`rewrite`, `generation`): consome `replies` na ordem.
    - ESTRUTURADO (`grader`, `hallucination_check`): `with_structured_output`
      devolve um runnable que consome `structured` na ordem. Devolve o objeto
      cru que lhe deram — pydantic, `NamedTuple` ou dicionário — porque é
      justamente o mapeamento campo a campo da saída do provedor que os testes
      do grader e do checador verificam.

    `error` transforma qualquer chamada em falha: é como a suíte prova que erro
    de indisponibilidade da OpenAI vira `ServiceUnavailableException` sem tocar
    em rede.

    Guarda TODOS os prompts recebidos, dos dois modos, em `prompts`. Metade do
    que esta suíte pergunta é "o que exatamente foi mandado ao modelo?" — é
    assim que o teste do `generate` prova que só os documentos passados entraram
    no contexto.
    """

    replies: list[str] = []
    structured: list[Any] = []
    error: Exception | None = None
    prompts: list[str] = []

    @property
    def _llm_type(self) -> str:
        return "fake-chat"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.prompts.append(str(messages[-1].content))
        self._fail_if_configured()
        text = self.replies.pop(0) if self.replies else "resposta do dublê"
        message = AIMessage(content=text)
        return ChatResult(generations=[ChatGeneration(message=message)])

    def with_structured_output(
        self, schema: Any, *, include_raw: bool = False, **kwargs: Any
    ) -> Runnable[Any, Any]:
        def call(prompt: Any) -> Any:
            self.prompts.append(str(prompt))
            self._fail_if_configured()
            if not self.structured:
                raise AssertionError(
                    "o dublê recebeu mais chamadas estruturadas do que os "
                    "vereditos configurados em `structured`"
                )
            return self.structured.pop(0)

        return RunnableLambda(call)

    def _fail_if_configured(self) -> None:
        if self.error is not None:
            raise self.error


class RecordingWebSearchClient:
    """Cliente web dublê, no contrato do `WebSearchClient`.

    Conta as chamadas porque o teste da degradação SEM chave prova uma ausência:
    o serviço não pode nem tentar a rede. Uma asserção sobre o resultado passaria
    igual se o serviço tivesse chamado o provedor e engolido a resposta.
    """

    def __init__(
        self,
        results: list[dict[str, Any]] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.results = results if results is not None else []
        self.error = error
        self.calls = 0
        self.max_results_seen: list[int] = []

    def search(self, query: str, max_results: int) -> list[dict[str, Any]]:
        self.calls += 1
        self.max_results_seen.append(max_results)
        if self.error is not None:
            raise self.error
        return self.results


class StubIndex:
    """Índice dublê no contrato do `IndexAccess` da camada HTTP.

    Mais largo que o `StubRepository` porque a API pergunta três coisas
    diferentes ao índice, e o contrato dá respostas diferentes para elas:
    `search` para consultar, `require_index` para o 409 do `/ask` e
    `exists`/`existing_count` para o `degraded` do `/health` — que é 200, não
    erro.

    `missing=True` é o estado de quem nunca rodou a ingestão. `error` faz a
    busca falhar como a OpenAI falharia: é assim que a suíte prova o 503 sem
    tocar em rede nem em chave.
    """

    def __init__(
        self,
        chunks: Sequence[RetrievedChunk] = (),
        missing: bool = False,
        total: int | None = None,
        error: Exception | None = None,
    ) -> None:
        self.chunks = list(chunks)
        self.missing = missing
        self._total = total if total is not None else len(chunks)
        self.error = error
        self.searches: list[tuple[str, int]] = []

    def search(self, query: str, k: int) -> list[RetrievedChunk]:
        self.searches.append((query, k))
        if self.error is not None:
            raise self.error
        return self.chunks[:k]

    def exists(self) -> bool:
        return not self.missing

    def existing_count(self) -> int:
        return 0 if self.missing else self._total

    def require_index(self) -> int:
        if self.missing:
            raise EmptyIndexException(
                "não há índice FAISS em data/faiss.\n"
                "       rode `python ingest.py` para indexar os PDFs de pdfs/."
            )
        return self._total


class StubRepository:
    """Índice dublê no contrato de leitura, para o serviço de busca.

    Devolve trechos combinados pelo teste e conta as buscas. Separado do
    `RecordingRepository` (que serve a ingestão e só escreve) porque os dois
    lados do índice têm chamadores diferentes — a mesma razão pela qual
    `VectorRepository` e `IndexWriter` são dois Protocols.
    """

    def __init__(
        self,
        chunks: Sequence[RetrievedChunk] = (),
        error: Exception | None = None,
    ) -> None:
        self.chunks = list(chunks)
        self.error = error
        self.searches: list[tuple[str, int]] = []

    def search(self, query: str, k: int) -> list[RetrievedChunk]:
        self.searches.append((query, k))
        if self.error is not None:
            raise self.error
        return self.chunks[:k]


# ---------------------------------------------------------------------------
# Dublês dos seis Protocols que o grafo consome (task_03)
# ---------------------------------------------------------------------------
#
# Todos CONTAM as chamadas, e a contagem é o teste: os critérios 2 e 3 da seção
# 9 do FDD não perguntam "a resposta está certa?" e sim "quantas vezes o grafo
# chamou cada estágio antes de parar?". É assim que os tetos do ADR-004 são
# verificados sem gastar um centavo.
#
# Os roteiros ("o que este dublê responde na rodada N") REPETEM o último item
# quando acabam, em vez de estourar: um teto que falhasse deixaria o ciclo
# rodando para sempre, e um dublê que levantasse `IndexError` na quarta rodada
# esconderia o defeito atrás de uma exceção que não é a do defeito.


class CountingRetrieval:
    """Busca dublê, no contrato do `RetrievalService`.

    `rounds` é o resultado por rodada de retrieve; `documents` é o atalho para
    "sempre os mesmos". Guarda as QUERIES recebidas, e não só o número de
    chamadas, porque metade do que o teste do caminho longo prova é que a
    segunda rodada buscou pela query REESCRITA.
    """

    def __init__(
        self,
        documents: Sequence[RetrievedChunk] = (),
        rounds: Sequence[Sequence[RetrievedChunk]] | None = None,
        k: int = 4,
    ) -> None:
        self._rounds = (
            [list(round_) for round_ in rounds]
            if rounds is not None
            else [list(documents)]
        )
        self._k = k
        self.questions: list[str] = []

    @property
    def calls(self) -> int:
        return len(self.questions)

    @property
    def k(self) -> int:
        return self._k

    def retrieve(self, question: str) -> list[RetrievedChunk]:
        self.questions.append(question)
        return list(_at(self._rounds, self.calls - 1))


class ScriptedGrader:
    """Juiz dublê, no contrato do `GraderService`.

    `rounds[i]` é QUANTOS dos trechos recebidos a rodada `i` aprova, contados do
    topo. Um número, e não um booleano, porque a aprovação parcial é o caso mais
    comum do caminho curto — `"grade: 3 de 4 úteis"` do exemplo da seção 5 do
    FDD só existe se o dublê souber aprovar parte.
    """

    def __init__(self, rounds: Sequence[int] = (0,)) -> None:
        self._rounds = list(rounds)
        self.graded: list[tuple[str, int]] = []

    @property
    def calls(self) -> int:
        return len(self.graded)

    def grade(
        self, question: str, chunks: Sequence[RetrievedChunk]
    ) -> list[GradedChunk]:
        self.graded.append((question, len(chunks)))
        approved = _at(self._rounds, self.calls - 1)
        return [
            GradedChunk(
                chunk=chunk,
                grade=Grade(
                    relevante=index < approved,
                    motivo="aprovado pelo dublê" if index < approved else "reprovado",
                ),
            )
            for index, chunk in enumerate(chunks)
        ]


class CountingRewriter:
    """Reescritor dublê, no contrato do `RewriteService`.

    A query devolvida é derivada da ORIGINAL e numerada. Numerada porque o teste
    do caminho longo verifica `meta.final_question`: uma reescrita que
    devolvesse sempre o mesmo texto passaria igual se o nó tivesse repetido a
    query anterior por engano.
    """

    def __init__(self) -> None:
        self.calls: list[tuple[str, str]] = []

    def rewrite(self, question: str, original_question: str) -> str:
        self.calls.append((question, original_question))
        return f"{original_question} (reescrita {len(self.calls)})"


class FakeWebSearch:
    """Busca web dublê, no contrato do `WebSearchService`.

    Três configurações, uma por caminho da seção 6 do FDD: degradada (default,
    sem chave), com documentos, e `error` para o provedor que falha em runtime.

    O `error` existe apesar de o `Protocol` prometer que a busca nunca levanta:
    é o dublê que prova que o NÓ também segura a exceção, e não só o serviço
    real. Sem ele, a invariante "falha do fallback nunca derruba a requisição"
    dependeria da boa vontade de cada implementação futura.
    """

    def __init__(
        self,
        documents: Sequence[RetrievedChunk] | None = None,
        available: bool | None = None,
        error: Exception | None = None,
    ) -> None:
        self.documents = tuple(documents or ())
        self.available = available if available is not None else bool(documents)
        self.error = error
        self.calls: list[str] = []

    def search(self, question: str) -> WebSearchResult:
        self.calls.append(question)
        if self.error is not None:
            raise self.error
        return WebSearchResult(documents=self.documents, available=self.available)


class CountingGeneration:
    """Redator dublê, no contrato do `GenerationService`.

    Reproduz a regra do serviço real: sem trecho nenhum devolve a frase de
    recusa literal, sem inventar resposta. Guarda o contexto de cada chamada
    para que o teste possa afirmar que a geração viu os documentos da web, e não
    os do corpus que o grading já tinha reprovado.
    """

    def __init__(self, replies: Sequence[str] = ("resposta do dublê",)) -> None:
        self._replies = list(replies)
        self.calls: list[tuple[str, tuple[RetrievedChunk, ...]]] = []

    def generate(self, question: str, chunks: Sequence[RetrievedChunk]) -> str:
        self.calls.append((question, tuple(chunks)))
        if not chunks:
            return REFUSAL_PHRASE
        return _at(self._replies, len(self.calls) - 1)


class ScriptedHallucinationCheck:
    """Checador dublê, no contrato do `HallucinationCheckService`.

    `verdicts[i]` é o veredito da checagem `i`. Com `(False,)` ele reprova para
    sempre, que é o dublê do teto de regeneração: o teste prova que o grafo para
    mesmo assim.
    """

    def __init__(self, verdicts: Sequence[bool] = (True,)) -> None:
        self._verdicts = list(verdicts)
        self.calls: list[tuple[str, int]] = []

    def check(self, answer: str, chunks: Sequence[RetrievedChunk]) -> Grounding:
        self.calls.append((answer, len(chunks)))
        fundamentada = _at(self._verdicts, len(self.calls) - 1)
        return Grounding(
            fundamentada=fundamentada,
            motivo="apoiada nos trechos" if fundamentada else "afirma o que não há",
        )


def montar_grafo(
    *,
    # `RetrievalService`, e não `CountingRetrieval`: os testes da camada HTTP
    # montam o grafo em volta do `VectorRetrievalService` REAL sobre um
    # repositório dublê, que é como se verifica que `k` chegou ao índice.
    retrieval: RetrievalService | None = None,
    grader: ScriptedGrader | None = None,
    rewriter: CountingRewriter | None = None,
    web_search: FakeWebSearch | None = None,
    generation: CountingGeneration | None = None,
    hallucination_check: ScriptedHallucinationCheck | None = None,
    properties: RagProperties | None = None,
    recursion_limit: int | None = None,
) -> QueryGraph:
    """Monta o grafo COMPILADO de verdade, só com dublês nos seis serviços.

    A suíte não testa os nós isoladamente e depois torce para a montagem estar
    certa: ela roda o `StateGraph` compilado, com as arestas condicionais e os
    dois ciclos reais. É a única forma de um teste de teto provar alguma coisa —
    o que os tetos seguram é o CICLO, e ciclo não existe fora do grafo montado.
    """
    return build_query_graph(
        GraphNodes(
            retrieval=retrieval if retrieval is not None else CountingRetrieval(),
            grader=grader if grader is not None else ScriptedGrader(),
            rewriter=rewriter if rewriter is not None else CountingRewriter(),
            web_searcher=web_search if web_search is not None else FakeWebSearch(),
            generation=generation if generation is not None else CountingGeneration(),
            hallucination_check=(
                hallucination_check
                if hallucination_check is not None
                else ScriptedHallucinationCheck()
            ),
        ),
        properties
        if properties is not None
        else RagProperties(openai_api_key="sk-de-teste"),
        recursion_limit,
    )


def trecho(text: str, source: str = "corpus.pdf", page: int = 1) -> RetrievedChunk:
    """Um trecho de corpus qualquer, com procedência plausível."""
    return RetrievedChunk(text=text, source=source, page=page, distance=0.2)


def trecho_web(text: str, source: str = "https://exemplo.dev") -> RetrievedChunk:
    """Um trecho vindo da web: URL na fonte, SEM página e SEM distância.

    Separado do `trecho()` de propósito. Um dublê da web que devolvesse página e
    distância deixaria passar um `Hit` que promete precisão vetorial de um
    resultado que nunca esteve no índice.
    """
    return RetrievedChunk(text=text, source=source)


def _at[T](items: Sequence[T], index: int) -> T:
    """O item da rodada, repetindo o último quando o roteiro acaba."""
    if not items:
        raise AssertionError("dublê configurado com roteiro vazio")
    return items[min(index, len(items) - 1)]


def _names_of(pages: list[Page]) -> list[str]:
    """Nomes de arquivo distintos das páginas, preservando a ordem."""
    names: list[str] = []
    for page in pages:
        if page.source not in names:
            names.append(page.source)
    return names

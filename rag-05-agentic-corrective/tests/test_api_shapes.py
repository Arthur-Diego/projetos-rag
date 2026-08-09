"""A superfície HTTP contra o contrato compartilhado 1.2.0.

O que esta suíte verifica é o SHAPE, não a qualidade da resposta: quais chaves
saem, com que status, e — tão importante quanto — quais chaves NÃO saem. A
regra da omissão ("opcional ausente é omitido, nunca `null`") não é verificável
por inspeção depois que um cliente já a assumiu.

Nada aqui toca rede, chave ou disco. O grafo montado é o `StateGraph` COMPILADO
de verdade, com os dois ciclos e as arestas reais; o que é dublê são os seis
serviços e o índice. É a diferença entre testar a rota e testar o pipeline
inteiro pela rota.

Os asserts espelham a coleção Postman oficial
(`docs/domains/rag/postman/pipeline-corretivo.postman_collection.json`), que é o
mesmo contrato executado contra o serviço real.
"""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient

from rag.api import dependencies as deps
from rag.api.app import create_app
from rag.config import RagProperties
from rag.domain.models import Page
from rag.exceptions import RagException
from rag.facade.ingestion import IngestionFacade
from rag.graph.build import QueryGraph
from rag.service.chunking import ChunkingService
from rag.service.retrieval import RetrievalService
from tests.fakes import (
    CountingGeneration,
    CountingRewriter,
    FakeCorpusReader,
    FakeWebSearch,
    RecordingRepository,
    ScriptedGrader,
    ScriptedHallucinationCheck,
    StubIndex,
    montar_grafo,
    trecho,
)

PROPERTIES = RagProperties(openai_api_key="sk-de-teste")

PAGINAS = [
    Page(text="Snape ensina Poções em Hogwarts. " * 30, source="hp.pdf", number=numero)
    for numero in (1, 2)
]


class Servicos:
    """Os cinco dublês pagos de uma execução, para o teste poder contá-los.

    Agrupados porque a asserção mais frequente desta suíte é uma AUSÊNCIA: um
    422 tem que ser recusado antes de o grafo existir, e provar isso exige ter o
    dublê em mãos para perguntar quantas vezes ele foi chamado (zero).
    """

    def __init__(
        self,
        aprovados: tuple[int, ...] = (2,),
        respostas: tuple[str, ...] = ("Snape ensina Poções.",),
        vereditos: tuple[bool, ...] = (True,),
        web: FakeWebSearch | None = None,
    ) -> None:
        self.grader = ScriptedGrader(aprovados)
        self.rewriter = CountingRewriter()
        self.web = web if web is not None else FakeWebSearch()
        self.generation = CountingGeneration(respostas)
        self.check = ScriptedHallucinationCheck(vereditos)

    def build(self, retrieval: RetrievalService) -> QueryGraph:
        return montar_grafo(
            retrieval=retrieval,
            grader=self.grader,
            rewriter=self.rewriter,
            web_search=self.web,
            generation=self.generation,
            hallucination_check=self.check,
            properties=PROPERTIES,
        )


def cliente(
    index: StubIndex | None = None,
    servicos: Servicos | None = None,
    ingestao: Callable[[int, int], IngestionFacade] | None = None,
) -> TestClient:
    """Um app novo por caso, com os dublês injetados pelo container do FastAPI.

    `create_app()` é fábrica justamente por isto: um `app` de módulo faria os
    overrides de um teste vazarem para o seguinte.

    O que NÃO é substituído: o grafo compilado, as arestas, os tetos e os
    modelos de domínio. Substituir a rota inteira por um dublê testaria o
    dublê.
    """
    app = create_app()
    app.dependency_overrides[deps.provide_properties] = lambda: PROPERTIES
    if index is not None:
        app.dependency_overrides[deps.provide_repository] = lambda: index
    if servicos is not None:
        app.dependency_overrides[deps.provide_graph_builder] = lambda: servicos.build
    if ingestao is not None:
        app.dependency_overrides[deps.provide_ingestion_builder] = lambda: ingestao
    return TestClient(app)


@pytest.fixture
def indice() -> StubIndex:
    """Um índice com dois trechos plausíveis, com procedência e distância."""
    return StubIndex(
        chunks=[
            trecho("Snape é o mestre de Poções.", source="hp.pdf", page=102),
            trecho("As masmorras ficam abaixo do castelo.", source="hp.pdf", page=77),
        ]
    )


def ingestao_dubla(
    paginas: list[Any] | None = None,
) -> Callable[[int, int], IngestionFacade]:
    """Ingestão com leitor e índice dublês, mas com o chunking REAL.

    O chunking é o real porque é ele quem valida `chunk_overlap >= chunk_size`,
    e é essa validação que a rota promete devolver como 422.
    """
    conteudo = paginas if paginas is not None else PAGINAS

    def build(chunk_size: int, chunk_overlap: int) -> IngestionFacade:
        return IngestionFacade(
            reader=FakeCorpusReader(conteudo, names=[] if not conteudo else None),
            chunking=ChunkingService(chunk_size, chunk_overlap),
            repository=RecordingRepository(),
        )

    return build


# ---------------------------------------------------------------------------
# POST /ask
# ---------------------------------------------------------------------------


def test_ask_200_shape_completo(indice: StubIndex) -> None:
    """O caminho curto devolve `Answer` da 1.2.0 com o `meta` da seção 5 do FDD."""
    servicos = Servicos()
    resposta = cliente(indice, servicos).post(
        "/ask", json={"question": "Quem ensina Poções?", "options": {"k": 2}}
    )

    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["refused"] is False
    assert corpo["text"] == "Snape ensina Poções."

    # `hits`: procedência completa do caminho semântico.
    assert corpo["hits"]
    primeiro = corpo["hits"][0]
    assert primeiro["source"] == "hp.pdf"
    assert primeiro["page"] == 102
    assert isinstance(primeiro["distance"], float)
    assert primeiro["excerpt"]

    # `timings` carrega SÓ o que o contrato prevê, e `rewrite_s` está ausente
    # porque a reescrita não rodou — ausência, não zero.
    assert set(corpo["timings"]) == {"search_s", "generation_s"}
    assert all(isinstance(valor, float) for valor in corpo["timings"].values())

    meta = corpo["meta"]
    assert meta["steps"] and meta["steps"][0].startswith("retrieve: k=2")
    assert meta["steps"][-1] == "check: fundamentada"
    assert meta["attempts"] == 0
    assert meta["regenerations"] == 0
    assert meta["web_search_used"] is False
    assert meta["grounded"] is True
    assert meta["final_question"] == "Quem ensina Poções?"
    assert isinstance(meta["grade_s"], float)
    assert isinstance(meta["check_s"], float)
    # Estágio que não rodou fica AUSENTE do `meta`, pela mesma regra.
    assert "web_search_s" not in meta

    # `k` chegou ao índice, e a busca rodou uma vez só (caminho curto).
    assert indice.searches == [("Quem ensina Poções?", 2)]

    # Superconjunto ESTRITO da 1.2.0: nada de primeiro nível fora do contrato.
    assert set(corpo) == {"text", "refused", "hits", "timings", "meta"}


def test_ask_sem_indice_devolve_409(indice: StubIndex) -> None:
    """Índice ausente é 409 `Problem` com a receita, e nenhum estágio pago roda."""
    vazio = StubIndex(missing=True)
    servicos = Servicos()
    resposta = cliente(vazio, servicos).post(
        "/ask", json={"question": "Quem ensina Poções?"}
    )

    assert resposta.status_code == 409
    corpo = resposta.json()
    assert corpo["title"] and corpo["detail"]
    assert "ingest.py" in corpo["detail"]
    assert vazio.searches == []
    assert servicos.generation.calls == []


@pytest.mark.parametrize(
    ("payload", "motivo"),
    [
        ({"question": "Quem ensina Poções?", "options": {"k": 99}}, "k acima do teto"),
        ({"question": "Quem ensina Poções?", "options": {"k": 0}}, "k abaixo do piso"),
        ({"question": "   "}, "pergunta vazia"),
    ],
)
def test_ask_422_antes_do_grafo(
    indice: StubIndex, payload: dict[str, Any], motivo: str
) -> None:
    """Parâmetro inválido é 422 `Problem` ANTES de o grafo existir.

    A asserção que importa é a ausência: nem o índice nem os dublês pagos podem
    ter sido tocados. Sem ela, um 422 devolvido DEPOIS de três rodadas passaria
    igual — e teria custado dinheiro.
    """
    servicos = Servicos()
    resposta = cliente(indice, servicos).post("/ask", json=payload)

    assert resposta.status_code == 422, motivo
    corpo = resposta.json()
    assert corpo["title"] and corpo["detail"]
    assert indice.searches == []
    assert servicos.grader.calls == 0
    assert servicos.generation.calls == []


def test_ask_openai_indisponivel_devolve_503(indice: StubIndex) -> None:
    """Falha do estágio pago vira 503 `SERVICE_UNAVAILABLE`, no shape `Problem`."""
    quebrado = StubIndex(
        chunks=[trecho("qualquer coisa")], error=TimeoutError("sem resposta")
    )
    resposta = cliente(quebrado, Servicos()).post(
        "/ask", json={"question": "Quem ensina Poções?"}
    )

    assert resposta.status_code == 503
    corpo = resposta.json()
    assert corpo["code"] == "SERVICE_UNAVAILABLE"
    assert corpo["title"] and corpo["detail"]


def test_ask_ignora_chave_desconhecida_em_options(indice: StubIndex) -> None:
    """Chave desconhecida em `options` é IGNORADA, não é erro (regra do contrato)."""
    resposta = cliente(indice, Servicos()).post(
        "/ask",
        json={
            "question": "Quem ensina Poções?",
            "options": {"k": 2, "rerank": True, "temperatura_do_cafe": 90},
        },
    )

    assert resposta.status_code == 200
    assert resposta.json()["refused"] is False
    assert indice.searches == [("Quem ensina Poções?", 2)]


def test_ask_recusa_ponta_a_ponta_sem_documentos() -> None:
    """Corpus que não cobre e web indisponível: 200 honesto, nunca erro HTTP.

    Percorre o caminho longo inteiro pelo grafo compilado: duas reescritas, o
    fallback web degradado e a recusa. É o critério 6 da seção 9 do FDD no
    tamanho que a suíte consegue verificar sem gastar nada.
    """
    vazio = StubIndex(chunks=[], total=7)
    servicos = Servicos(aprovados=(0,))
    resposta = cliente(vazio, servicos).post(
        "/ask", json={"question": "Quem inventou o LangGraph?"}
    )

    assert resposta.status_code == 200
    corpo = resposta.json()

    assert corpo["refused"] is True
    assert corpo["hits"] == []
    assert "citations" not in corpo

    meta = corpo["meta"]
    assert meta["attempts"] == 2
    assert meta["web_search_used"] is False
    assert meta["grounded"] is False
    assert "web_search: indisponível" in meta["steps"]
    assert meta["final_question"] != "Quem inventou o LangGraph?"
    # A checagem de alucinação NÃO roda numa recusa: não há afirmação a
    # fundamentar, e pagar por essa descoberta seria gastar para confirmar o
    # óbvio.
    assert servicos.check.calls == []
    assert "check_s" not in meta
    # Reescrita rodou, então o tempo dela aparece — e só por isso.
    assert set(corpo["timings"]) == {"search_s", "generation_s", "rewrite_s"}


# ---------------------------------------------------------------------------
# POST /ingest
# ---------------------------------------------------------------------------


def test_ingest_200_relatorio_completo() -> None:
    """Corpo opcional ausente usa os defaults e devolve `IngestionReport`."""
    resposta = cliente(ingestao=ingestao_dubla()).post("/ingest")

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["pages"] == 2
    assert corpo["chunks"] > 0
    assert corpo["chunk_size"] == 1000
    assert corpo["chunk_overlap"] == 150
    assert corpo["previous_chunks"] == 0
    assert isinstance(corpo["seconds"], float)


def test_ingest_overlap_maior_que_size_devolve_422() -> None:
    """Sobreposição >= tamanho é 422 `Problem`, antes de qualquer PDF ser lido."""
    resposta = cliente(ingestao=ingestao_dubla()).post(
        "/ingest", json={"options": {"chunk_size": 300, "chunk_overlap": 300}}
    )

    assert resposta.status_code == 422
    corpo = resposta.json()
    assert corpo["title"] and corpo["detail"]


def test_ingest_pdfs_vazio_devolve_422() -> None:
    """`pdfs/` sem nada é 422 com instrução, e o índice atual é preservado."""
    resposta = cliente(ingestao=ingestao_dubla(paginas=[])).post(
        "/ingest", json={"options": {}}
    )

    assert resposta.status_code == 422
    assert "PRESERVADO" in resposta.json()["detail"]


# ---------------------------------------------------------------------------
# GET /health e GET /capabilities
# ---------------------------------------------------------------------------


def test_health_ok_com_indice(indice: StubIndex) -> None:
    resposta = cliente(indice).get("/health")

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["status"] == "ok"
    assert corpo["project"] == "rag-05-agentic-corrective"
    assert corpo["indexed_chunks"] == 2
    assert corpo["embedding_model"] == "text-embedding-3-small"
    assert corpo["embedding_dimensions"] == 1536


def test_health_degraded_sem_indice() -> None:
    """Sem índice o serviço está de pé: 200 `degraded`, nunca erro."""
    resposta = cliente(StubIndex(missing=True)).get("/health")

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["status"] == "degraded"
    assert corpo["indexed_chunks"] == 0


def test_capabilities_declara_o_que_o_projeto_faz() -> None:
    """O descritor é o que torna o frontend genérico; ele é contrato."""
    resposta = cliente().get("/capabilities")

    assert resposta.status_code == 200
    corpo = resposta.json()
    assert corpo["features"] == ["ask", "ingest"]

    k = corpo["parameters"]["k"]
    assert k["type"] == "integer"
    assert k["default"] == 4
    assert k["minimum"] == 1
    assert k["maximum"] == 20

    for nome in ("chunk_size", "chunk_overlap"):
        assert corpo["parameters"][nome]["applies_to"] == ["ingest"]


def test_apenas_as_quatro_rotas_do_contrato() -> None:
    """Rota a mais quebra o contrato tanto quanto rota a menos (ADR-005)."""
    # Lido do OpenAPI publicado, e não de `app.routes`: é o que um consumidor
    # enxerga, e é onde uma rota a mais apareceria para ele. `app.routes` traz
    # também a documentação interativa do framework, que não é do contrato.
    rotas = {
        (metodo.upper(), caminho)
        for caminho, operacoes in create_app().openapi()["paths"].items()
        for metodo in operacoes
    }
    assert rotas == {
        ("POST", "/ask"),
        ("POST", "/ingest"),
        ("GET", "/health"),
        ("GET", "/capabilities"),
    }


def test_erro_nao_previsto_ainda_sai_como_problem() -> None:
    """`RagException` fora da matriz vira 500 `UNMAPPED`, no shape do contrato.

    O fallback existe para que uma exceção nova do domínio nunca escape em texto
    puro: o cliente receberia "Internal Server Error" sem `title` nem `detail`.
    """

    class ExcecaoNova(RagException):
        """Exceção do domínio que ninguém pôs na matriz da seção 6."""

    # `paid_call` deixa `RagException` passar INTACTA (é o que faz o 409
    # continuar 409), então ela chega ao tratador sem ter sido convertida em
    # 503 pelo caminho.
    quebrado = StubIndex(chunks=[trecho("x")], error=ExcecaoNova("condição nova"))
    resposta = cliente(quebrado, Servicos()).post(
        "/ask", json={"question": "Quem ensina Poções?"}
    )

    assert resposta.status_code == 500
    corpo = resposta.json()
    assert corpo["code"] == "UNMAPPED"
    assert corpo["title"] and corpo["detail"]

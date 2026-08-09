"""Os seis serviços que o grafo consome, com dublês e sem rede.

O que esta suíte protege é a FRONTEIRA: cada serviço promete uma forma ao grafo,
e é essa promessa que permite à task_03 testar os dois ciclos do ADR-004 sem
gastar um centavo. Nenhum teste daqui toca rede, chave ou LangSmith.

Três perguntas se repetem, e as três são sobre custo ou sobre honestidade:

- O que exatamente foi mandado ao modelo? (o prompt do `generate`)
- Quantas vezes o cliente foi chamado? (a degradação do `web_search` sem chave)
- A falha externa vira a exceção certa? (503 da matriz da seção 6 do FDD)
"""

import pytest

from rag.config import RagProperties
from rag.domain.models import RetrievedChunk
from rag.exceptions import (
    InvalidParameterException,
    ServiceUnavailableException,
)
from rag.service.generation import REFUSAL_PHRASE, OpenAiGenerationService
from rag.service.grader import Grade, OpenAiGraderService, relevant_only
from rag.service.hallucination_check import (
    Grounding,
    OpenAiHallucinationCheckService,
)
from rag.service.retrieval import VectorRetrievalService, to_hits
from rag.service.rewrite import OpenAiRewriteService
from rag.service.web_search import TavilyWebSearchService, WebSearchResult
from tests.fakes import FakeChatModel, RecordingWebSearchClient, StubRepository

POCOES = RetrievedChunk(
    text="Snape, o mestre de Poções, encarou a turma.",
    source="pedra-filosofal.pdf",
    page=102,
    distance=0.31,
)
QUADRIBOL = RetrievedChunk(
    text="O pomo de ouro encerra a partida de quadribol.",
    source="pedra-filosofal.pdf",
    page=180,
    distance=0.88,
)


def properties(**overrides: object) -> RagProperties:
    """Propriedades de teste. Nunca lê o `.env` (ver a fixture do conftest)."""
    return RagProperties(openai_api_key="sk-dublê", **overrides)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------
# retrieval
# ---------------------------------------------------------------------------


class TestRetrieval:
    def test_busca_k_trechos_no_repositorio(self) -> None:
        repository = StubRepository([POCOES, QUADRIBOL])
        service = VectorRetrievalService(repository, k=2)

        chunks = service.retrieve("quem ensina poções?")

        assert repository.searches == [("quem ensina poções?", 2)]
        assert chunks == [POCOES, QUADRIBOL]
        assert service.k == 2

    def test_k_fora_da_faixa_recusa_na_construcao(self) -> None:
        """Vira 422, e acontece ANTES de qualquer chamada paga.

        Validar no `retrieve()` faria a recusa chegar depois de o grafo já ter
        começado — e a rota e a CLI teriam que replicar a checagem.
        """
        repository = StubRepository()
        for k in (0, 21):
            with pytest.raises(InvalidParameterException) as erro:
                VectorRetrievalService(repository, k=k)
            assert "k deve ficar entre 1 e 20" in str(erro.value)
        assert repository.searches == []

    def test_hits_do_cliente_trazem_excerto_e_procedencia(self) -> None:
        """`RetrievedChunk` (interno) vira `Hit` (do fio) sem inventar campo."""
        web = RetrievedChunk(text="texto da web", source="https://exemplo.test/a")

        hits = to_hits([POCOES, web])

        assert hits[0].source == "pedra-filosofal.pdf"
        assert hits[0].page == 102
        assert hits[0].distance == 0.31
        assert "Snape" in hits[0].excerpt
        # Resultado da web não tem página nem distância: sai AUSENTE do fio, e
        # não zerado — `distance` é campo onde menor é melhor.
        assert web_hit_omite_page_e_distance(hits[1].as_dict())


def web_hit_omite_page_e_distance(payload: dict[str, object]) -> bool:
    return "page" not in payload and "distance" not in payload


# ---------------------------------------------------------------------------
# grader
# ---------------------------------------------------------------------------


class TestGrader:
    def test_uma_chamada_por_documento_e_veredito_mapeado_campo_a_campo(
        self,
    ) -> None:
        model = FakeChatModel(
            structured=[
                Grade(relevante=True, motivo="cita o mestre de Poções"),
                Grade(relevante=False, motivo="fala de quadribol"),
            ]
        )
        service = OpenAiGraderService(model)

        graded = service.grade("quem ensina poções?", [POCOES, QUADRIBOL])

        # Uma chamada estruturada POR documento: julgar em lote deixaria o
        # modelo aprovar "o melhor dos ruins".
        assert len(model.prompts) == 2
        assert graded[0].grade == Grade(
            relevante=True, motivo="cita o mestre de Poções"
        )
        assert graded[1].grade == Grade(relevante=False, motivo="fala de quadribol")

    def test_irrelevante_e_descartado_e_a_ordem_da_busca_e_preservada(self) -> None:
        model = FakeChatModel(
            structured=[
                Grade(relevante=False, motivo="não responde"),
                Grade(relevante=True, motivo="responde"),
            ]
        )
        graded = OpenAiGraderService(model).grade("pergunta", [POCOES, QUADRIBOL])

        assert relevant_only(graded) == [QUADRIBOL]
        # Os dois números do step "grade: 1 de 2 úteis" saem da MESMA chamada.
        assert len(graded) == 2

    def test_saida_estruturada_em_dicionario_tambem_e_aceita(self) -> None:
        """A forma exata depende do provedor; `AttributeError` viraria 503."""
        model = FakeChatModel(structured=[{"relevante": True, "motivo": "ok"}])

        graded = OpenAiGraderService(model).grade("pergunta", [POCOES])

        assert graded[0].grade == Grade(relevante=True, motivo="ok")

    def test_prompt_exige_rigor_e_carrega_a_procedencia(self) -> None:
        model = FakeChatModel(structured=[Grade(relevante=True, motivo="m")])

        OpenAiGraderService(model).grade("quem ensina poções?", [POCOES])

        prompt = model.prompts[0]
        assert "Relevância vaga não conta" in prompt
        assert "pedra-filosofal.pdf" in prompt
        assert "quem ensina poções?" in prompt


# ---------------------------------------------------------------------------
# rewrite
# ---------------------------------------------------------------------------


class TestRewrite:
    def test_recebe_as_duas_perguntas_e_devolve_query_nova(self) -> None:
        model = FakeChatModel(replies=["mestre de Poções de Hogwarts"])
        service = OpenAiRewriteService(model)

        nova = service.rewrite(
            question="quem dá aula disso?",
            original_question="quem é o professor de Poções?",
        )

        assert nova == "mestre de Poções de Hogwarts"
        assert nova != "quem dá aula disso?"
        # A original é a ÂNCORA: sem ela, reescrever uma reescrita afasta o
        # texto do que o usuário perguntou a cada volta do ciclo.
        prompt = model.prompts[0]
        assert "quem é o professor de Poções?" in prompt
        assert "quem dá aula disso?" in prompt

    def test_tira_as_aspas_que_o_modelo_acrescenta(self) -> None:
        """Aspa entra no vetor de busca e desloca o embedding sem acusar."""
        model = FakeChatModel(replies=['  "mestre de Poções"\n'])

        nova = OpenAiRewriteService(model).rewrite("q", "original")

        assert nova == "mestre de Poções"

    def test_resposta_em_branco_cai_para_a_pergunta_original(self) -> None:
        model = FakeChatModel(replies=["   "])

        nova = OpenAiRewriteService(model).rewrite("q reescrita ruim", "original")

        assert nova == "original"


# ---------------------------------------------------------------------------
# web_search
# ---------------------------------------------------------------------------


def web_result(url: str, content: str) -> dict[str, object]:
    return {"url": url, "content": content, "title": "t", "score": 0.5}


class TestWebSearch:
    def test_sem_chave_degrada_sem_tentar_a_rede(self) -> None:
        """Ausência de `TAVILY_API_KEY` é estado normal (seção 6 do FDD).

        A asserção sobre `calls` é o teste de verdade: uma asserção só sobre o
        resultado passaria igual se o serviço tivesse chamado o provedor e
        engolido a resposta.
        """
        client = RecordingWebSearchClient([web_result("https://a.test", "texto")])
        service = TavilyWebSearchService(properties(tavily_api_key=""), client)

        resultado = service.search("pergunta fora do corpus")

        assert resultado == WebSearchResult.unavailable()
        assert client.calls == 0

    def test_timeout_do_provedor_degrada_sem_propagar_excecao(self) -> None:
        """Falha do fallback web NUNCA derruba a requisição (invariante da §6)."""
        client = RecordingWebSearchClient(error=TimeoutError("tavily não respondeu"))
        service = TavilyWebSearchService(properties(tavily_api_key="tvly-x"), client)

        resultado = service.search("pergunta fora do corpus")

        assert resultado.available is False
        assert resultado.documents == ()
        assert client.calls == 1

    def test_cinco_resultados_viram_tres_documentos_com_url_por_fonte(self) -> None:
        client = RecordingWebSearchClient(
            [web_result(f"https://exemplo.test/{i}", f"conteúdo {i}") for i in range(5)]
        )
        service = TavilyWebSearchService(properties(tavily_api_key="tvly-x"), client)

        resultado = service.search("pergunta fora do corpus")

        assert resultado.available is True
        assert len(resultado.documents) == 3
        assert client.max_results_seen == [3]
        for i, documento in enumerate(resultado.documents):
            assert documento.source == f"https://exemplo.test/{i}"
            assert documento.text == f"conteúdo {i}"
            # Resultado da web não tem página nem distância vetorial nenhuma.
            assert documento.page is None
            assert documento.distance is None

    def test_resultado_sem_url_ou_sem_texto_e_ignorado(self) -> None:
        """Trecho anônimo não é verificável, e sem texto não fundamenta nada."""
        client = RecordingWebSearchClient(
            [
                {"url": "https://a.test", "content": ""},
                {"url": "", "content": "órfão"},
                web_result("https://c.test", "válido"),
            ]
        )
        service = TavilyWebSearchService(properties(tavily_api_key="tvly-x"), client)

        resultado = service.search("pergunta")

        assert [d.source for d in resultado.documents] == ["https://c.test"]
        assert resultado.available is True

    def test_busca_bem_sucedida_sem_resultado_nao_e_indisponibilidade(self) -> None:
        """`available=True` com zero documentos é diferente de degradação."""
        service = TavilyWebSearchService(
            properties(tavily_api_key="tvly-x"), RecordingWebSearchClient([])
        )

        resultado = service.search("pergunta")

        assert resultado.available is True
        assert resultado.documents == ()


# ---------------------------------------------------------------------------
# generation
# ---------------------------------------------------------------------------


class TestGeneration:
    def test_prompt_carrega_somente_os_documentos_recebidos(self) -> None:
        """O reprovado pelo grader não volta por nenhuma porta.

        Se voltasse, o ciclo corretivo inteiro teria sido teatro caro.
        """
        model = FakeChatModel(replies=["O professor de Poções é Severo Snape."])
        service = OpenAiGenerationService(model)

        texto = service.generate("quem ensina poções?", [POCOES])

        assert texto == "O professor de Poções é Severo Snape."
        prompt = model.prompts[0]
        assert POCOES.text in prompt
        assert QUADRIBOL.text not in prompt
        assert "página 102" in prompt
        assert REFUSAL_PHRASE in prompt  # a instrução de escape

    def test_sem_documento_recusa_sem_chamar_o_modelo(self) -> None:
        """Perguntar a um modelo sem contexto produz resposta plausível e sem fonte."""
        model = FakeChatModel(replies=["resposta inventada"])

        texto = OpenAiGenerationService(model).generate("pergunta", [])

        assert texto == REFUSAL_PHRASE
        assert model.prompts == []

    def test_documento_da_web_entra_no_contexto_sem_pagina(self) -> None:
        """A palavra `None` escrita no prompt reaparece copiada na resposta."""
        model = FakeChatModel(replies=["resposta"])
        web = RetrievedChunk(text="texto da web", source="https://exemplo.test/a")

        OpenAiGenerationService(model).generate("pergunta", [web])

        prompt = model.prompts[0]
        assert "https://exemplo.test/a" in prompt
        assert "página" not in prompt


# ---------------------------------------------------------------------------
# hallucination_check
# ---------------------------------------------------------------------------


class TestHallucinationCheck:
    def test_veredito_fundamentado_e_mapeado(self) -> None:
        model = FakeChatModel(
            structured=[Grounding(fundamentada=True, motivo="tudo vem do trecho 1")]
        )

        veredito = OpenAiHallucinationCheckService(model).check("resposta", [POCOES])

        assert veredito == Grounding(
            fundamentada=True, motivo="tudo vem do trecho 1"
        )

    def test_veredito_nao_fundamentado_e_mapeado(self) -> None:
        model = FakeChatModel(
            structured=[{"fundamentada": False, "motivo": "afirmação sem apoio"}]
        )

        veredito = OpenAiHallucinationCheckService(model).check("resposta", [POCOES])

        assert veredito == Grounding(
            fundamentada=False, motivo="afirmação sem apoio"
        )

    def test_ve_a_resposta_e_o_mesmo_contexto_do_generate(self) -> None:
        """Formatação divergente reprovaria por diferença de forma, não de fundamento."""
        model = FakeChatModel(structured=[Grounding(fundamentada=True, motivo="m")])

        OpenAiHallucinationCheckService(model).check("Snape ensina Poções.", [POCOES])

        prompt = model.prompts[0]
        assert "Snape ensina Poções." in prompt
        assert POCOES.text in prompt


# ---------------------------------------------------------------------------
# Matriz de erros: OpenAI indisponível vira 503 em TODOS os estágios pagos
# ---------------------------------------------------------------------------


class TestIndisponibilidadeDaOpenAi:
    """A seção 6 do FDD lista os cinco estágios nominalmente.

    Sem a tradução, um timeout sobe até o FastAPI e vira 500 em texto puro, fora
    do formato `Problem` do contrato: o cliente receberia "Internal Server Error"
    sem saber que a falha foi externa.
    """

    @staticmethod
    def falha() -> Exception:
        return RuntimeError("Connection error: OpenAI fora do ar")

    def test_retrieve(self) -> None:
        service = VectorRetrievalService(StubRepository(error=self.falha()))
        with pytest.raises(ServiceUnavailableException) as erro:
            service.retrieve("pergunta")
        assert "retrieve" in str(erro.value)

    def test_grade(self) -> None:
        service = OpenAiGraderService(FakeChatModel(error=self.falha()))
        with pytest.raises(ServiceUnavailableException) as erro:
            service.grade("pergunta", [POCOES])
        assert "grade" in str(erro.value)

    def test_rewrite(self) -> None:
        service = OpenAiRewriteService(FakeChatModel(error=self.falha()))
        with pytest.raises(ServiceUnavailableException) as erro:
            service.rewrite("pergunta", "original")
        assert "rewrite" in str(erro.value)

    def test_generate(self) -> None:
        service = OpenAiGenerationService(FakeChatModel(error=self.falha()))
        with pytest.raises(ServiceUnavailableException) as erro:
            service.generate("pergunta", [POCOES])
        assert "generate" in str(erro.value)

    def test_check_hallucination(self) -> None:
        service = OpenAiHallucinationCheckService(FakeChatModel(error=self.falha()))
        with pytest.raises(ServiceUnavailableException) as erro:
            service.check("resposta", [POCOES])
        assert "check_hallucination" in str(erro.value)

    def test_a_mensagem_traz_receita(self) -> None:
        with pytest.raises(ServiceUnavailableException) as erro:
            OpenAiRewriteService(FakeChatModel(error=self.falha())).rewrite("q", "o")
        assert "confira a chave, o crédito da conta e a conexão" in str(erro.value)

    def test_excecao_do_proprio_dominio_nao_vira_503(self) -> None:
        """`EmptyIndexException` é 409 e continua 409.

        Engolir exceção do domínio aqui converteria "rode a ingestão" em "a
        OpenAI caiu", que é diagnóstico errado.
        """
        from rag.exceptions import EmptyIndexException

        service = VectorRetrievalService(
            StubRepository(error=EmptyIndexException("sem índice"))
        )
        with pytest.raises(EmptyIndexException):
            service.retrieve("pergunta")

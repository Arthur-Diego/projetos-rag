"""Configuração: o que é obrigatório, o que degrada e quais são os tetos.

A fixture autouse `sem_dotenv` (ver `conftest.py`) garante que nenhum destes
testes leia o `.env` do autor. Sem ela, o teste de chave ausente receberia a
chave de volta do arquivo e passaria a testar nada.
"""

import pytest

from rag import config
from rag.config import RagProperties
from rag.exceptions import InvalidConfigurationException


class TestChaves:
    """O que a montagem exige e o que ela tolera."""

    def test_openai_ausente_vira_erro_de_configuracao(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Chave da OpenAI ausente é CONFIG_MISSING, detectado na MONTAGEM.

        Vira 500 na API. É deliberado que falhe aqui e não na primeira chamada:
        descobrir a chave ausente depois de ler o corpus inteiro do disco seria
        gastar trabalho para chegar ao mesmo erro.
        """
        monkeypatch.delenv("OPENAI_API_KEY", raising=False)

        with pytest.raises(InvalidConfigurationException) as erro:
            config.load()

        # A mensagem carrega a receita, não só a constatação.
        assert "OPENAI_API_KEY" in str(erro.value)
        assert ".env.example" in str(erro.value)

    def test_openai_em_branco_conta_como_ausente(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Espaço em branco não é chave.

        Um `.env` com `OPENAI_API_KEY=` (colado pela metade) passaria pelo
        `in os.environ` e falharia depois, na chamada paga, com um 401 da OpenAI
        que não diz o que fazer.
        """
        monkeypatch.setenv("OPENAI_API_KEY", "   ")

        with pytest.raises(InvalidConfigurationException):
            config.load()

    def test_tavily_ausente_nao_e_erro_e_marca_web_indisponivel(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Sem Tavily o sistema DEGRADA, nunca falha (seção 6 do FDD).

        É o estado esperado na primeira rodada real: o risco "Tavily ausente"
        do FDD tem probabilidade alta, e o critério de aceite 6 valida o
        comportamento degradado, não o ideal.
        """
        monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")
        monkeypatch.delenv("TAVILY_API_KEY", raising=False)

        properties = config.load()

        assert properties.tavily_api_key == ""
        assert properties.web_search_available is False

    def test_tavily_presente_habilita_a_busca_web(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")
        monkeypatch.setenv("TAVILY_API_KEY", "tvly-teste")

        assert config.load().web_search_available is True

    def test_langsmith_ausente_nao_e_erro(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Tracing desligado é configuração válida (ADR-003)."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")
        for nome in ("LANGSMITH_TRACING", "LANGSMITH_API_KEY", "LANGSMITH_PROJECT"):
            monkeypatch.delenv(nome, raising=False)

        assert config.load().openai_api_key == "sk-teste"

    def test_override_explicito_vence_o_ambiente(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """É o que permite à suíte configurar sem depender da máquina."""
        monkeypatch.setenv("OPENAI_API_KEY", "sk-do-ambiente")
        monkeypatch.setenv("TAVILY_API_KEY", "tvly-do-ambiente")

        properties = config.load(tavily_api_key="tvly-explicita")

        assert properties.tavily_api_key == "tvly-explicita"


class TestTetosDoGrafo:
    """Invariante do ADR-004: os dois ciclos têm teto próprio, e ele é 2."""

    def test_tetos_default_sao_dois_e_dois(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """O teto NÃO é detalhe de implementação: é a proteção da conta.

        Erro nº 7 do guia da trilha. Este teste é o que impede um ajuste
        distraído em `config.py` de afrouxar os dois ciclos de uma vez, e o
        motivo de ele afirmar o valor literal em vez de comparar com a
        constante: comparar com a constante passaria mesmo se a constante
        virasse 50.
        """
        monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")

        properties = config.load()

        assert properties.max_attempts == 2
        assert properties.max_regeneration_attempts == 2

    def test_pior_caso_de_custo_e_conhecido(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """Consequência dos tetos, escrita como conta explícita.

        3 rodadas de retrieve+grade (1 original + 2 reescritas) e 3 gerações
        (1 + 2 regenerações). É o que a seção 2 do FDD promete, e o que a
        task_03 vai verificar por CONTAGEM no grafo montado.
        """
        monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")
        properties = config.load()

        assert properties.max_attempts + 1 == 3
        assert properties.max_regeneration_attempts + 1 == 3

    def test_teto_negativo_e_recusado_na_construcao(self) -> None:
        """Teto negativo desligaria a aresta de saída do ciclo em silêncio."""
        with pytest.raises(InvalidConfigurationException):
            RagProperties(openai_api_key="sk-teste", max_attempts=-1)

        with pytest.raises(InvalidConfigurationException):
            RagProperties(
                openai_api_key="sk-teste", max_regeneration_attempts=-1
            )


class TestDefaultsPublicados:
    """Os defaults de `options` moram no config, não espalhados pelas rotas."""

    def test_k_e_a_faixa_do_contrato(self) -> None:
        """1 a 20, default 4 — o que `/capabilities` publica na 1.2.0."""
        assert config.DEFAULT_K == 4
        assert config.MIN_K == 1
        assert config.MAX_K == 20

    def test_chunking_default(self) -> None:
        assert config.DEFAULT_CHUNK_SIZE == 1000
        assert config.DEFAULT_CHUNK_OVERLAP == 150

    def test_timeout_de_sessenta_segundos_por_chamada(self) -> None:
        """Limite da seção 5 do FDD, por chamada de LLM."""
        assert RagProperties(openai_api_key="sk-teste").request_timeout_s == 60.0

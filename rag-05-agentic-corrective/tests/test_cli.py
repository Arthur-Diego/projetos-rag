"""As CLIs: código de saída e mensagem, que é o contrato delas.

A CLI não tem status HTTP; o que ela promete é o par (exit code, mensagem com
receita). A seção 6 do FDD amarra os dois lados: onde a API devolve 409, a CLI
sai com 1 e diz a mesma coisa — "rode a ingestão". Um `ask.py` que saísse com 0
depois de falhar quebraria qualquer script que o encadeasse, sem sintoma nenhum.

Nada aqui toca rede nem chave: a montagem real é substituída no ponto em que o
entrypoint a importa.
"""

import sys
from typing import Any

import pytest

import ask
from rag.config import RagProperties
from rag.service.retrieval import VectorRetrievalService
from tests.fakes import (
    CountingGeneration,
    ScriptedGrader,
    ScriptedHallucinationCheck,
    StubIndex,
    montar_grafo,
    trecho,
)

PROPERTIES = RagProperties(openai_api_key="sk-de-teste")


@pytest.fixture(autouse=True)
def config_dubla(monkeypatch: pytest.MonkeyPatch) -> None:
    """`config.load()` devolve propriedades de teste, sem ler .env nem ambiente."""
    monkeypatch.setattr(ask.config, "load", lambda **kwargs: PROPERTIES)


def rodar(argv: list[str]) -> int:
    """Executa a CLI com os argumentos dados, como o shell faria."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(sys, "argv", ["ask.py", *argv])
        return ask.main()


def test_sem_indice_sai_com_1_e_a_receita_da_ingestao(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Índice ausente: exit 1 e a mensagem equivalente ao 409 da API."""
    indice = StubIndex(missing=True)
    monkeypatch.setattr(ask, "build_repository", lambda properties: indice)

    assert rodar(["Quem ensina Poções?"]) == 1

    capturado = capsys.readouterr()
    assert "ingest.py" in capturado.err
    # O grafo chegou a ser montado (é onde `k` é validado, como na rota), mas
    # nenhuma busca aconteceu: a ausência do índice para antes do primeiro nó.
    assert indice.searches == []
    # stdout fica LIMPO: quem redireciona a resposta para um arquivo não pode
    # receber uma mensagem de erro dentro dele.
    assert capturado.out == ""


def test_k_fora_da_faixa_sai_com_1_antes_de_qualquer_cliente(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """`--k 99` é recusado na montagem, com a mesma regra do 422 da API.

    Usa o `build_graph` REAL: é ele quem constrói o serviço de busca antes do
    cliente de chat, e é essa ordem que faz um `k` inválido parar sem abrir
    conexão nenhuma. Um dublê aqui testaria o dublê.
    """
    indice = StubIndex(chunks=[])
    monkeypatch.setattr(ask, "build_repository", lambda properties: indice)

    assert rodar(["Quem ensina Poções?", "--k", "99"]) == 1

    capturado = capsys.readouterr()
    assert "k deve ficar entre 1 e 20" in capturado.err
    assert capturado.out == ""
    # Nem a sondagem do índice chegou a acontecer: a recusa veio antes.
    assert indice.searches == []


def test_pergunta_vazia_sai_com_1(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Pergunta em branco não entra no grafo: seriam até três rodadas para nada."""
    monkeypatch.setattr(
        ask,
        "build_repository",
        lambda properties: pytest.fail("não deve montar nada"),
    )

    assert rodar(["   "]) == 1
    assert "não pode ser vazia" in capsys.readouterr().err


def test_execucao_completa_imprime_resposta_e_caminho(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """Caminho feliz: stdout tem SÓ a resposta; o caminho do grafo vai a stderr.

    É a separação que o docstring do entrypoint promete e que torna
    `ask.py "..." > resposta.txt 2> caminho.log` uma linha útil.
    """
    indice = StubIndex(chunks=[trecho("Snape é o mestre de Poções.", page=102)])
    monkeypatch.setattr(ask, "build_repository", lambda properties: indice)

    def grafo(properties: Any, repository: Any, k: int = 4) -> Any:
        return montar_grafo(
            retrieval=VectorRetrievalService(repository, k=k),
            grader=ScriptedGrader((1,)),
            generation=CountingGeneration(("Snape ensina Poções.",)),
            hallucination_check=ScriptedHallucinationCheck((True,)),
            properties=PROPERTIES,
        )

    monkeypatch.setattr(ask, "build_graph", grafo)

    assert rodar(["Quem ensina Poções?"]) == 0

    capturado = capsys.readouterr()
    assert capturado.out.strip() == "Snape ensina Poções."
    # Cada nó apareceu enquanto o grafo andava, e o resumo fechou com o caminho.
    assert "retrieve: k=4, 1 docs" in capturado.err
    assert "check: fundamentada" in capturado.err
    assert "hp.pdf" not in capturado.out
    assert "caminho:" in capturado.err

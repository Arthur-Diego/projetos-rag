"""Os dois tetos do ADR-004, provados por CONTAGEM sobre o grafo compilado.

Estes são os testes que protegem a conta. Cada um monta o cenário em que o ciclo
correspondente rodaria para sempre — um juiz que reprova tudo, um checador que
nunca aprova — e afirma o número EXATO de chamadas até o grafo parar. Um teste
que apenas verificasse "terminou" passaria igual com um teto errado; o que
distingue 2 reescritas de 5 é a contagem.

Critérios 2 e 3 da seção 9 do FDD.
"""

import pytest

from rag.config import RagProperties
from rag.exceptions import GraphLimitException
from rag.graph.build import recursion_limit_for
from rag.service.generation import REFUSAL_PHRASE

from .fakes import (
    CountingGeneration,
    CountingRetrieval,
    CountingRewriter,
    FakeWebSearch,
    ScriptedGrader,
    ScriptedHallucinationCheck,
    montar_grafo,
    trecho,
    trecho_web,
)

PROPERTIES = RagProperties(openai_api_key="sk-de-teste")


def test_grader_que_reprova_sempre_para_em_duas_reescritas_e_tres_buscas() -> None:
    """Teto de reescrita (ADR-004): `attempts <= 2`, e depois a web.

    O juiz reprova todos os trechos de todas as rodadas — o cenário em que o
    ciclo de correção rodaria indefinidamente. O grafo faz 3 retrieves (1
    original + 2 reescritas), 3 grades correspondentes e desvia UMA vez para a
    busca web. Nunca uma terceira reescrita.
    """
    retrieval = CountingRetrieval(documents=[trecho("um trecho qualquer")])
    grader = ScriptedGrader(rounds=(0,))
    rewriter = CountingRewriter()
    web = FakeWebSearch(
        documents=[trecho_web("resultado da web", source="https://x.dev")]
    )
    generation = CountingGeneration()
    check = ScriptedHallucinationCheck(verdicts=(True,))

    answer = montar_grafo(
        retrieval=retrieval,
        grader=grader,
        rewriter=rewriter,
        web_search=web,
        generation=generation,
        hallucination_check=check,
    ).ask("Qual é a capital de Marte?")

    assert retrieval.calls == 3
    assert grader.calls == 3
    assert len(rewriter.calls) == 2
    assert len(web.calls) == 1
    assert len(generation.calls) == 1
    assert answer.meta.attempts == 2
    assert answer.meta.web_search_used is True


def test_checador_que_reprova_sempre_entrega_na_terceira_geracao() -> None:
    """Teto de regeneração (ADR-004): 3 gerações, 2 regenerações, `grounded=false`.

    O checador nunca aprova. Estourado o teto, a seção 4 do FDD manda ENTREGAR
    assim mesmo, marcando a resposta como não fundamentada — honestidade
    declarada custa menos que uma quarta geração.
    """
    retrieval = CountingRetrieval(documents=[trecho("Snape ensina Poções.")])
    grader = ScriptedGrader(rounds=(1,))
    generation = CountingGeneration(replies=("primeira", "segunda", "terceira"))
    check = ScriptedHallucinationCheck(verdicts=(False,))

    answer = montar_grafo(
        retrieval=retrieval,
        grader=grader,
        generation=generation,
        hallucination_check=check,
    ).ask("Quem é o professor de Poções?")

    assert len(generation.calls) == 3
    assert len(check.calls) == 3
    assert answer.text == "terceira"
    assert answer.meta.regenerations == 2
    assert answer.meta.grounded is False
    # O ciclo de regeneração não volta a buscar: reescrever a query depois de a
    # resposta ter sido reprovada seria corrigir o estágio errado.
    assert retrieval.calls == 1


def test_pior_caso_nao_excede_tres_retrieves_tres_geracoes_e_uma_busca_web() -> None:
    """Critério 3 da seção 9: a invariante inteira, numa execução só.

    O pior caminho possível do grafo: o corpus nunca serve (3 rodadas de
    retrieve+grade), a web salva com um documento, e o checador reprova tudo (3
    gerações). É o cenário mais caro que este projeto admite, e a contagem é o
    orçamento máximo de uma pergunta.
    """
    retrieval = CountingRetrieval(documents=[trecho("nada a ver")])
    grader = ScriptedGrader(rounds=(0,))
    rewriter = CountingRewriter()
    web = FakeWebSearch(documents=[trecho_web("da web", source="https://x.dev")])
    generation = CountingGeneration()
    check = ScriptedHallucinationCheck(verdicts=(False,))

    answer = montar_grafo(
        retrieval=retrieval,
        grader=grader,
        rewriter=rewriter,
        web_search=web,
        generation=generation,
        hallucination_check=check,
    ).ask("Qual é a capital de Marte?")

    assert retrieval.calls <= 3
    assert grader.calls <= 3
    assert grader.calls == retrieval.calls
    assert len(generation.calls) <= 3
    assert len(web.calls) <= 1
    assert len(rewriter.calls) <= PROPERTIES.max_attempts
    assert len(check.calls) <= 3

    assert (retrieval.calls, len(generation.calls), len(web.calls)) == (3, 3, 1)
    assert answer.meta.attempts == 2
    assert answer.meta.regenerations == 2
    assert answer.meta.grounded is False


def test_teto_zero_desliga_os_dois_ciclos_sem_desligar_o_grafo() -> None:
    """Os tetos são do processo, e o caso extremo tem que continuar coerente.

    Com os dois tetos em zero o grafo vira o pipeline linear dos projetos 1 a 4:
    uma busca, uma geração, uma checagem, e a resposta sai não fundamentada em
    vez de o grafo travar.
    """
    retrieval = CountingRetrieval(documents=[trecho("Snape ensina Poções.")])
    grader = ScriptedGrader(rounds=(1,))
    generation = CountingGeneration()
    check = ScriptedHallucinationCheck(verdicts=(False,))

    answer = montar_grafo(
        retrieval=retrieval,
        grader=grader,
        generation=generation,
        hallucination_check=check,
        properties=RagProperties(
            openai_api_key="sk-de-teste",
            max_attempts=0,
            max_regeneration_attempts=0,
        ),
    ).ask("Quem é o professor de Poções?")

    assert retrieval.calls == 1
    assert len(generation.calls) == 1
    assert answer.meta.regenerations == 0
    assert answer.meta.grounded is False


def test_recursion_limit_derivado_dos_tetos_e_nao_fixado() -> None:
    """O backstop cresce com os tetos: um literal viraria o teto de verdade."""
    assert recursion_limit_for(PROPERTIES) < recursion_limit_for(
        RagProperties(openai_api_key="sk-de-teste", max_attempts=10)
    )


def test_estouro_do_recursion_limit_vira_a_excecao_graph_limit() -> None:
    """Matriz de erros da seção 6: `recursion_limit` estourado é 500 `GRAPH_LIMIT`.

    O backstop é exercitado com um limite absurdamente baixo, porque com os
    tetos do ADR-004 em pé ele NÃO deve ser alcançável — provar a tradução da
    exceção é o que resta a testar, e é o que faz o 500 sair com a receita certa
    em vez de um traceback do LangGraph.
    """
    apertado = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("Snape ensina Poções.")]),
        grader=ScriptedGrader(rounds=(1,)),
        recursion_limit=1,
    )

    with pytest.raises(GraphLimitException) as erro:
        apertado.ask("Quem é o professor de Poções?")
    assert "ADR-004" in str(erro.value)


def test_sem_documento_nenhum_e_sem_web_a_resposta_e_recusa_de_graca() -> None:
    """Recusa não gasta checagem: a aresta pós-`generate` termina antes."""
    check = ScriptedHallucinationCheck(verdicts=(True,))
    answer = montar_grafo(
        retrieval=CountingRetrieval(rounds=[[]]),
        grader=ScriptedGrader(rounds=(0,)),
        web_search=FakeWebSearch(),
        hallucination_check=check,
    ).ask("Qual é a capital de Marte?")

    assert answer.refused is True
    assert answer.text == REFUSAL_PHRASE
    assert answer.hits == ()
    assert answer.meta.grounded is False
    assert check.calls == []

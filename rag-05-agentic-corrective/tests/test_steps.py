"""O roteiro que a resposta conta de si mesma: `meta.steps` e o resto do `meta`.

`steps` não é log: é CONTRATO (seção 5 do FDD). Os critérios de aceite 5 e 6
leem essa lista procurando `rewrite` e `web_search` para decidir se a pergunta
percorreu o caminho curto ou o longo. Um `steps` que registrasse os nós na ordem
errada, ou que omitisse um nó executado, faria a validação da feature inteira
mentir.

Aqui também se verifica o shape final traduzido do estado: `timings` só com o
que o contrato 1.2.0 prevê, e os três tempos extras em `meta`.
"""

from rag.graph.state import to_answer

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

PERGUNTA_COBERTA = "Quem é o professor de Poções?"
PERGUNTA_FORA = "Qual é a capital de Marte?"


def test_caminho_curto_registra_quatro_passos_e_nenhuma_correcao() -> None:
    """Critério 5: pergunta coberta pelo corpus não reescreve e não vai à web.

    Os quatro passos do fluxo principal da seção 4 do FDD, na ordem, com o
    formato literal do exemplo da seção 5 — `steps` é lido por humano e por
    critério de aceite, e os dois comparam texto.
    """
    quatro_trechos = [trecho(f"trecho {i}") for i in range(4)]
    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=quatro_trechos, k=4),
        grader=ScriptedGrader(rounds=(3,)),
        generation=CountingGeneration(replies=("O professor de Poções é Snape.",)),
        hallucination_check=ScriptedHallucinationCheck(verdicts=(True,)),
    ).ask(PERGUNTA_COBERTA)

    assert answer.meta.steps == (
        "retrieve: k=4, 4 docs",
        "grade: 3 de 4 úteis",
        "generate",
        "check: fundamentada",
    )
    assert not any("rewrite" in step for step in answer.meta.steps)
    assert not any("web_search" in step for step in answer.meta.steps)
    assert answer.meta.attempts == 0
    assert answer.meta.regenerations == 0
    assert answer.meta.web_search_used is False
    assert answer.meta.grounded is True
    assert answer.meta.final_question == PERGUNTA_COBERTA
    assert answer.refused is False
    assert len(answer.hits) == 3


def test_caminho_longo_registra_a_ordem_completa_com_rewrites_e_web() -> None:
    """Critério 6: o caminho corretivo inteiro, na ordem em que aconteceu.

    Três rodadas de retrieve+grade intercaladas por duas reescritas, a busca web
    e a geração final. `final_question` é a query da ÚLTIMA rodada, não a
    original: ver a pergunta virar outra é metade do que o ciclo ensina.
    """
    rewriter = CountingRewriter()
    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("nada a ver")], k=4),
        grader=ScriptedGrader(rounds=(0,)),
        rewriter=rewriter,
        web_search=FakeWebSearch(
            documents=[trecho_web("Marte não tem capital.", source="https://nasa.gov")]
        ),
        generation=CountingGeneration(replies=("Marte não tem capital.",)),
        hallucination_check=ScriptedHallucinationCheck(verdicts=(True,)),
    ).ask(PERGUNTA_FORA)

    assert answer.meta.steps == (
        "retrieve: k=4, 1 docs",
        "grade: 0 de 1 úteis",
        f'rewrite: "{PERGUNTA_FORA} (reescrita 1)"',
        "retrieve: k=4, 1 docs",
        "grade: 0 de 1 úteis",
        f'rewrite: "{PERGUNTA_FORA} (reescrita 2)"',
        "retrieve: k=4, 1 docs",
        "grade: 0 de 1 úteis",
        "web_search: 1 resultados",
        "generate",
        "check: fundamentada",
    )
    assert answer.meta.attempts == 2
    assert answer.meta.regenerations == 0
    assert answer.meta.web_search_used is True
    assert answer.meta.final_question == f"{PERGUNTA_FORA} (reescrita 2)"
    # A reescrita parte SEMPRE da pergunta original, e não da reescrita
    # anterior: derivar em cadeia afasta a query do assunto a cada volta.
    assert [original for _, original in rewriter.calls] == [
        PERGUNTA_FORA,
        PERGUNTA_FORA,
    ]


def test_regeneracao_aparece_numerada_nos_steps() -> None:
    """O segundo ciclo também deixa rastro: quem lê o `steps` vê as três gerações."""
    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("Snape ensina Poções.")]),
        grader=ScriptedGrader(rounds=(1,)),
        generation=CountingGeneration(replies=("uma", "outra", "terceira")),
        hallucination_check=ScriptedHallucinationCheck(verdicts=(False, False, True)),
    ).ask(PERGUNTA_COBERTA)

    assert answer.meta.steps == (
        "retrieve: k=4, 1 docs",
        "grade: 1 de 1 úteis",
        "generate",
        "check: não fundamentada",
        "generate: regeneração 1",
        "check: não fundamentada",
        "generate: regeneração 2",
        "check: fundamentada",
    )
    assert answer.meta.regenerations == 2
    assert answer.meta.grounded is True


def test_timings_carregam_so_o_que_o_contrato_preve_e_o_resto_vai_no_meta() -> None:
    """Seção 5 do FDD: a repartição dos tempos entre `timings` e `meta`.

    No caminho curto não houve reescrita nem web, e os dois tempos saem AUSENTES
    da forma de fio em vez de zerados — zero diria "rodou e foi instantâneo".
    """
    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("Snape ensina Poções.")]),
        grader=ScriptedGrader(rounds=(1,)),
        hallucination_check=ScriptedHallucinationCheck(verdicts=(True,)),
    ).ask(PERGUNTA_COBERTA)

    assert set(answer.timings.as_dict()) == {"search_s", "generation_s"}
    assert answer.timings.rewrite_s is None
    assert answer.meta.grade_s is not None
    assert answer.meta.check_s is not None
    assert answer.meta.web_search_s is None

    de_fio = answer.as_dict()
    assert "rewrite_s" not in de_fio["timings"]
    assert "web_search_s" not in de_fio["meta"]
    assert set(de_fio["meta"]) >= {
        "steps",
        "attempts",
        "regenerations",
        "web_search_used",
        "grounded",
        "final_question",
    }


def test_tempo_de_busca_soma_as_tres_rodadas_do_caminho_longo() -> None:
    """Num grafo com ciclos, `search_s` é o tempo TOTAL gasto buscando."""
    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("nada a ver")]),
        grader=ScriptedGrader(rounds=(0,)),
        web_search=FakeWebSearch(
            documents=[trecho_web("da web", source="https://x.dev")]
        ),
        hallucination_check=ScriptedHallucinationCheck(verdicts=(True,)),
    ).ask(PERGUNTA_FORA)

    assert answer.timings.search_s > 0.0
    assert answer.timings.rewrite_s is not None
    assert answer.meta.web_search_s is not None


def test_stream_emite_um_evento_por_no_na_ordem_de_execucao() -> None:
    """O `stream()` que a CLI consome (seção 5 do FDD): nó a nó, com o estado.

    O último evento carrega o estado FINAL — é o que permite à CLI imprimir o
    caminho enquanto ele acontece e ainda assim fechar com a resposta completa,
    sem rodar o grafo duas vezes.
    """
    grafo = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("Snape ensina Poções.")]),
        grader=ScriptedGrader(rounds=(1,)),
        generation=CountingGeneration(replies=("É Snape.",)),
        hallucination_check=ScriptedHallucinationCheck(verdicts=(True,)),
    )

    eventos = list(grafo.stream(PERGUNTA_COBERTA))

    assert [evento.node for evento in eventos] == [
        "retrieve",
        "grade",
        "generate",
        "check_hallucination",
    ]
    answer = to_answer(eventos[-1].state)
    assert answer.text == "É Snape."
    assert answer.meta.grounded is True
    assert len(answer.meta.steps) == 4

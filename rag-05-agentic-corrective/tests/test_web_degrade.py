"""Degradação do fallback web: nunca fatal, sempre declarada.

O risco 3 do HLD é o cenário REAL deste projeto — a `TAVILY_API_KEY` pode estar
ausente. A seção 6 do FDD transforma isso em comportamento de primeira classe:
o nó registra o passo, marca `meta.web_search_used=false` e o grafo segue. O que
estes testes proíbem é a alternativa silenciosa: uma exceção subindo do estágio
que o FDD explicitamente impede de virar status HTTP.

Critério 2 da seção 9 do FDD: "a degradação do web_search sem chave".
"""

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


def test_sem_chave_o_no_web_registra_indisponivel_e_o_grafo_segue() -> None:
    """Sem `TAVILY_API_KEY`: passo declarado, `web_search_used=false`, sem exceção.

    Com zero documentos ao final, a resposta é a recusa honesta (`refused=true`)
    e a checagem de alucinação é pulada — recusa não precisa de fundamentação.
    """
    web = FakeWebSearch()  # degradado: é o default, como o ambiente do autor
    generation = CountingGeneration()
    check = ScriptedHallucinationCheck(verdicts=(True,))

    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("nada a ver")]),
        grader=ScriptedGrader(rounds=(0,)),
        rewriter=CountingRewriter(),
        web_search=web,
        generation=generation,
        hallucination_check=check,
    ).ask("Qual é a capital de Marte?")

    assert "web_search: indisponível" in answer.meta.steps
    assert answer.meta.web_search_used is False
    assert answer.refused is True
    assert answer.text == REFUSAL_PHRASE
    assert answer.meta.grounded is False
    assert check.calls == []
    # Degradar não é pular o estágio: o nó rodou, e a geração aconteceu com o
    # que havia (nada). O que não pode é a execução morrer.
    assert len(web.calls) == 1
    assert len(generation.calls) == 1


def test_erro_do_provedor_em_runtime_degrada_igual_e_nao_escapa_do_grafo() -> None:
    """Timeout ou erro do Tavily COM chave: mesmo comportamento, sem exceção.

    O dublê levanta apesar de o `Protocol` prometer que a busca nunca levanta.
    É deliberado: o que se verifica aqui é que o NÓ segura a falha, e não que o
    serviço real seja bem-comportado — a invariante da seção 6 do FDD tem que
    valer para qualquer implementação que a montagem injete.
    """
    web = FakeWebSearch(error=TimeoutError("o provedor não respondeu"))

    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("nada a ver")]),
        grader=ScriptedGrader(rounds=(0,)),
        web_search=web,
    ).ask("Qual é a capital de Marte?")

    assert "web_search: indisponível" in answer.meta.steps
    assert answer.meta.web_search_used is False
    assert answer.refused is True
    assert len(web.calls) == 1


def test_web_com_resultado_alimenta_a_geracao_e_marca_web_search_used() -> None:
    """O caminho ideal do fallback: a web responde e a resposta sai fundamentada.

    Os documentos da web SUBSTITUEM os do corpus (que o grading reprovou) e são
    eles que chegam ao `generate` — responder com os trechos já reprovados seria
    desfazer a correção que o grafo acabou de fazer. Os `hits` saem com a URL na
    fonte e sem `page` nem `distance`.
    """
    web = FakeWebSearch(
        documents=[
            trecho_web("Marte não tem capital.", source="https://nasa.gov/marte")
        ]
    )
    generation = CountingGeneration(replies=("Marte não tem capital.",))

    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("Hogwarts fica na Escócia.")]),
        grader=ScriptedGrader(rounds=(0,)),
        web_search=web,
        generation=generation,
        hallucination_check=ScriptedHallucinationCheck(verdicts=(True,)),
    ).ask("Qual é a capital de Marte?")

    assert answer.meta.web_search_used is True
    assert answer.meta.steps[-2:] == ("generate", "check: fundamentada")
    assert answer.refused is False
    assert answer.meta.grounded is True

    _, contexto = generation.calls[0]
    assert [chunk.source for chunk in contexto] == ["https://nasa.gov/marte"]
    assert answer.hits[0].source == "https://nasa.gov/marte"
    assert answer.hits[0].page is None
    assert answer.hits[0].distance is None


def test_web_disponivel_sem_resultado_nao_conta_como_contribuicao() -> None:
    """`web_search_used` promete CONTRIBUIÇÃO, não tentativa.

    A web respondeu e não tinha nada: estado diferente da degradação, e o
    `steps` os distingue — mas em nenhum dos dois o nó contribuiu com documento,
    então `meta.web_search_used` é falso nos dois.
    """
    answer = montar_grafo(
        retrieval=CountingRetrieval(documents=[trecho("nada a ver")]),
        grader=ScriptedGrader(rounds=(0,)),
        web_search=FakeWebSearch(documents=[], available=True),
    ).ask("Qual é a capital de Marte?")

    assert "web_search: 0 resultados" in answer.meta.steps
    assert answer.meta.web_search_used is False
    assert answer.refused is True

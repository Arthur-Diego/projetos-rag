"""As arestas condicionais do grafo corretivo.

A aresta `decidir` é o coração do CRAG: é ela que transforma "a busca falhou"
numa correção em vez de numa resposta ruim. Estes testes a exercitam DIRETAMENTE
sobre estados montados à mão — os testes de ciclo completo estão em
`test_caps.py`, e aqui o que se prova é a decisão isolada, com o estado exato
que cada uma das três saídas exige.

Critério 2 da seção 9 do FDD: "cobre a aresta `decidir` (3 casos)".
"""

from langgraph.graph import END

from rag.config import RagProperties
from rag.graph.edges import GraphEdges
from rag.graph.nodes import GraphNodes
from rag.graph.state import GraphState, initial_state

from .fakes import (
    CountingGeneration,
    CountingRetrieval,
    CountingRewriter,
    FakeWebSearch,
    ScriptedGrader,
    ScriptedHallucinationCheck,
    trecho,
)

PROPERTIES = RagProperties(openai_api_key="sk-de-teste")
EDGES = GraphEdges(PROPERTIES)


def _estado(**overrides: object) -> GraphState:
    """Estado inicial com o que o caso do teste precisa mudar."""
    state = initial_state("Quem é o professor de Poções?")
    state.update(overrides)  # type: ignore[typeddict-item]
    return state


def test_documento_aprovado_no_grading_segue_direto_para_generate() -> None:
    """Critério 2, caso 1 do `decidir`: caminho curto.

    Sobrou documento aprovado, então não há nada a corrigir: nem reescrita, nem
    busca web. É o caminho que uma pergunta bem coberta pelo corpus percorre.
    """
    aprovado = _estado(documents=(trecho("Snape ensina Poções."),))
    assert EDGES.decidir(aprovado) == "generate"


def test_zero_documentos_com_tentativa_disponivel_vai_para_rewrite() -> None:
    """Critério 2, caso 2 do `decidir`: correção da busca.

    O grading zerou os documentos e ainda há tentativa no teto — o sistema
    reescreve a pergunta em vez de responder com base em nada. O incremento de
    `attempts` é do nó `rewrite`, e é verificado aqui junto: sem ele a condição
    desta mesma aresta nunca mudaria de valor e o ciclo não teria fim.
    """
    state = _estado(documents=(), attempts=0)
    assert EDGES.decidir(state) == "rewrite"

    nodes = GraphNodes(
        retrieval=CountingRetrieval(),
        grader=ScriptedGrader(),
        rewriter=CountingRewriter(),
        web_searcher=FakeWebSearch(),
        generation=CountingGeneration(),
        hallucination_check=ScriptedHallucinationCheck(),
    )
    depois = nodes.rewrite(state)
    assert depois["attempts"] == 1
    assert depois["question"] != state["question"]


def test_zero_documentos_com_teto_de_reescrita_estourado_vai_para_web_search() -> None:
    """Critério 2, caso 3 do `decidir`: desistir do corpus, nunca reescrever de novo.

    Com `attempts == max_attempts` a saída é `web_search`, e é este `else` que
    impede a terceira reescrita — o erro nº 7 do guia da trilha (ciclo sem
    condição de saída consumindo créditos) tentando acontecer.
    """
    state = _estado(documents=(), attempts=PROPERTIES.max_attempts)
    assert EDGES.decidir(state) == "web_search"


def test_recusa_pula_a_checagem_de_alucinacao() -> None:
    """Seção 4 do FDD: recusa não afirma nada, então não há o que fundamentar."""
    assert EDGES.decidir_checagem(_estado(refused=True)) == END
    assert (
        EDGES.decidir_checagem(_estado(refused=False, answer="resposta"))
        == "check_hallucination"
    )


def test_veredito_fundamentado_encerra_e_reprovado_regenera_ate_o_teto() -> None:
    """A aresta pós-checagem, com as três saídas do diagrama de estados."""
    assert EDGES.verificar_fundamentacao(_estado(grounded=True)) == END
    assert (
        EDGES.verificar_fundamentacao(_estado(grounded=False, regeneration_attempts=1))
        == "generate"
    )
    assert (
        EDGES.verificar_fundamentacao(
            _estado(
                grounded=False,
                regeneration_attempts=PROPERTIES.max_regeneration_attempts,
            )
        )
        == END
    )


def test_tetos_saem_do_config_e_nao_de_literal_na_aresta() -> None:
    """ADR-004: afrouxar o teto no `config.py` afrouxa o ciclo, e só ali.

    Com `max_attempts=0` a primeira reprovação já manda à web; com
    `max_attempts=5` a mesma reprovação ainda reescreve na terceira tentativa.
    Um `2` escrito dentro da aresta faria os dois casos darem o mesmo resultado.
    """
    sem_reescrita = GraphEdges(
        RagProperties(openai_api_key="sk-de-teste", max_attempts=0)
    )
    generoso = GraphEdges(RagProperties(openai_api_key="sk-de-teste", max_attempts=5))

    assert sem_reescrita.decidir(_estado(documents=(), attempts=0)) == "web_search"
    assert generoso.decidir(_estado(documents=(), attempts=3)) == "rewrite"

"""O contrato do grafo: o que circula entre os nós, e o que sai no fim.

`GraphState` é `TypedDict` e não dataclass porque é assim que o LangGraph
declara canais: as chaves anotadas com `Annotated[..., reducer]` viram canais
ACUMULADORES, e as demais são substituídas pelo último nó que as escreveu.
A distinção não é decorativa — é ela que faz `steps` registrar o caminho inteiro
enquanto `documents` guarda apenas o conjunto vigente.

`total=False` em todas as chaves: cada nó devolve um estado PARCIAL, com as
chaves que ele mesmo escreveu. Um nó que devolvesse o estado inteiro
sobrescreveria, sem querer, o que outro nó acabou de escrever no mesmo passo.

**Os tempos por estágio moram aqui, no estado, e não em atributo mutável de
serviço** (precedente do ADR-007 do rag-03): num grafo com ciclos o mesmo
serviço é chamado até três vezes, e um contador guardado dentro dele vazaria de
uma execução para a seguinte.
"""

import operator
from typing import Annotated, TypedDict

from ..domain.models import Answer, AnswerMeta, RetrievedChunk, Timings
from ..service.retrieval import to_hits


def sum_seconds(current: float | None, new: float | None) -> float | None:
    """Reducer dos tempos: soma as rodadas, e `None` significa "não rodou".

    Somar é a leitura certa num grafo com ciclos: `search_s` de uma execução com
    três retrieves é o tempo TOTAL gasto buscando, e é isso que interessa a quem
    compara o custo do caminho curto com o do caminho longo.

    O estágio que nunca rodou fica com a chave AUSENTE do estado, e sai omitido
    da resposta pela regra de `Timings.as_dict()`/`AnswerMeta.as_dict()`. Zero
    diria "rodou e foi instantâneo", que é outra afirmação.
    """
    if new is None:
        return current
    return (current or 0.0) + new


class GraphState(TypedDict, total=False):
    """Tudo que os nós leem e escrevem durante uma execução.

    Campos e quem os escreve:

    - `question`: a query da rodada vigente. `rewrite` a substitui; é ela que
      vira `meta.final_question`.
    - `original_question`: a pergunta do usuário, imutável. Existe para o
      `rewrite` não derivar de reescrita em reescrita até perder o assunto.
    - `documents`: os trechos vigentes. `retrieve` os traz, `grade` os filtra,
      `web_search` os substitui pelos da web. É o único contexto que o
      `generate` enxerga.
    - `answer`: o texto gerado. Sua PRESENÇA é o que marca uma reentrada no nó
      `generate` como regeneração.
    - `refused`: a resposta é a frase de recusa. Implica pular a checagem de
      alucinação (seção 4 do FDD).
    - `attempts` / `regeneration_attempts`: os dois contadores do ADR-004,
      comparados com os tetos nas arestas.
    - `steps`: a trilha barata do ADR-003, acumulada com `operator.add` — uma
      linha por nó executado, na ordem.
    - `web_search_used`: o nó web CONTRIBUIU com documentos. Falso tanto quando
      ele degradou quanto quando a web não tinha nada.
    - `grounded`: a checagem aprovou a resposta ENTREGUE.
    - `*_s`: os tempos por estágio, acumulados por `sum_seconds`.
    """

    question: str
    original_question: str
    documents: tuple[RetrievedChunk, ...]
    answer: str
    refused: bool
    attempts: int
    regeneration_attempts: int
    steps: Annotated[list[str], operator.add]
    web_search_used: bool
    grounded: bool

    # -- Tempos do contrato (`Answer.timings`) -------------------------------
    search_s: Annotated[float | None, sum_seconds]
    rewrite_s: Annotated[float | None, sum_seconds]
    generation_s: Annotated[float | None, sum_seconds]

    # -- Tempos que o contrato não prevê (`Answer.meta`) ---------------------
    grade_s: Annotated[float | None, sum_seconds]
    web_search_s: Annotated[float | None, sum_seconds]
    check_s: Annotated[float | None, sum_seconds]


def initial_state(question: str) -> GraphState:
    """O estado com que toda execução começa.

    Os contadores nascem em zero EXPLICITAMENTE, em vez de contarem com o
    default do canal: o valor inicial dos contadores é a base dos tetos, e
    depender de um default implícito de biblioteca para a proteção da conta
    seria confiar demais na versão pinada.
    """
    return {
        "question": question,
        "original_question": question,
        "documents": (),
        "attempts": 0,
        "regeneration_attempts": 0,
        "steps": [],
        "web_search_used": False,
        "grounded": False,
        "refused": False,
    }


def to_answer(state: GraphState) -> Answer:
    """Traduz o estado final no `Answer` do contrato compartilhado 1.2.0.

    Mora nesta camada, e não no apresentador nem na rota, porque a CLI e a API
    têm que publicar exatamente os mesmos números: duas traduções divergiriam na
    primeira vez que uma delas ganhasse um campo.

    A repartição dos tempos é a da seção 5 do FDD e não é livre — `timings`
    carrega só o que o contrato prevê (`search_s`, `rewrite_s`, `generation_s`)
    e os outros três estágios vão para `meta`, que é onde o ADR-005 autorizou os
    extras deste projeto.
    """
    documents = state.get("documents", ())
    return Answer(
        text=state.get("answer", ""),
        refused=state.get("refused", False),
        hits=to_hits(documents),
        timings=Timings(
            search_s=state.get("search_s") or 0.0,
            generation_s=state.get("generation_s") or 0.0,
            rewrite_s=state.get("rewrite_s"),
        ),
        meta=AnswerMeta(
            steps=tuple(state.get("steps", [])),
            attempts=state.get("attempts", 0),
            regenerations=state.get("regeneration_attempts", 0),
            web_search_used=state.get("web_search_used", False),
            grounded=state.get("grounded", False),
            final_question=state.get("question", state.get("original_question", "")),
            grade_s=state.get("grade_s"),
            web_search_s=state.get("web_search_s"),
            check_s=state.get("check_s"),
        ),
    )

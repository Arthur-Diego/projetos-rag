"""As seis funções-nó do grafo corretivo.

Cada nó faz três coisas e só três: chama UM serviço pelo seu `Protocol`, mede o
tempo do estágio e escreve a sua linha em `steps`. A decisão de para onde ir não
é dele — isso é das arestas (`edges.py`), e é por isso que os tetos do ADR-004
não aparecem em nenhum nó.

**Os nós vivem numa dataclass, e não como funções soltas de módulo.** As
dependências chegam por construtor (injeção manual, como no resto do projeto);
funções de módulo teriam que buscar os serviços numa variável global, que é
exatamente o que a suíte não conseguiria substituir por dublê.

O formato das linhas de `steps` é o da seção 5 do FDD e é CONTRATO: os critérios
de aceite leem `meta.steps` procurando `rewrite` e `web_search` para provar qual
caminho a pergunta percorreu.
"""

from dataclasses import dataclass
from time import perf_counter
from typing import Final

from ..service.generation import REFUSAL_PHRASE, GenerationService
from ..service.grader import GraderService, relevant_only
from ..service.hallucination_check import HallucinationCheckService
from ..service.retrieval import RetrievalService
from ..service.rewrite import RewriteService
from ..service.web_search import WebSearchResult, WebSearchService
from .state import GraphState

NODE_RETRIEVE: Final = "retrieve"
NODE_GRADE: Final = "grade"
NODE_REWRITE: Final = "rewrite"
NODE_WEB_SEARCH: Final = "web_search"
NODE_GENERATE: Final = "generate"
NODE_CHECK_HALLUCINATION: Final = "check_hallucination"


@dataclass(frozen=True)
class GraphNodes:
    """Os seis nós, com um serviço cada.

    Frozen porque o grafo é montado uma vez e executado muitas: um nó que
    trocasse de serviço em execução tornaria o caminho percorrido irreprodutível
    — e o caminho é o que este projeto ensina.

    O campo do fallback web se chama `web_searcher`, e não `web_search`, porque
    o nó homônimo é um MÉTODO desta mesma classe: numa dataclass, um método com
    o nome de um campo vira o default daquele campo, e o erro aparece na
    construção com uma mensagem que não menciona nada disso.
    """

    retrieval: RetrievalService
    grader: GraderService
    rewriter: RewriteService
    web_searcher: WebSearchService
    generation: GenerationService
    hallucination_check: HallucinationCheckService

    def retrieve(self, state: GraphState) -> GraphState:
        """Busca `k` trechos para a query da rodada vigente.

        Roda de 1 a 3 vezes por execução (1 original + `max_attempts`
        reescritas). Sempre usa `state["question"]`, que é a query REESCRITA a
        partir da segunda rodada — buscar de novo pela pergunta original
        gastaria uma tentativa do teto para chegar ao mesmo resultado.

        Raises:
            EmptyIndexException: 409, sobe intacta — perguntar contra índice
                ausente não deve custar dinheiro.
            ServiceUnavailableException: 503, se o embedding da pergunta falhar.
        """
        started = perf_counter()
        documents = tuple(self.retrieval.retrieve(state["question"]))
        elapsed = perf_counter() - started
        return {
            "documents": documents,
            "search_s": elapsed,
            "steps": [f"retrieve: k={self.retrieval.k}, {len(documents)} docs"],
        }

    def grade(self, state: GraphState) -> GraphState:
        """Julga cada trecho e mantém no estado apenas os aprovados.

        É o nó que dá nome ao padrão: sem ele o pipeline seria a linha reta dos
        projetos 1 a 4, respondendo com base no que a busca trouxe, bom ou não.

        Com zero documentos NÃO chama o juiz: julgar uma lista vazia custaria
        uma ida à OpenAI para descobrir o que a contagem já diz.
        """
        started = perf_counter()
        documents = state.get("documents", ())
        graded = (
            self.grader.grade(state["question"], documents) if documents else []
        )
        approved = tuple(relevant_only(graded))
        elapsed = perf_counter() - started
        return {
            "documents": approved,
            "grade_s": elapsed,
            "steps": [f"grade: {len(approved)} de {len(graded)} úteis"],
        }

    def rewrite(self, state: GraphState) -> GraphState:
        """Reescreve a query e gasta uma tentativa do teto de reescrita.

        **`attempts` é incrementado AQUI, e não na aresta.** Aresta condicional
        do LangGraph devolve o nome do próximo nó e não escreve estado: se o
        contador crescesse lá, ele não cresceria — e o ciclo não teria fim, que
        é o erro nº 7 do guia da trilha.
        """
        started = perf_counter()
        question = self.rewriter.rewrite(
            state["question"], state["original_question"]
        )
        elapsed = perf_counter() - started
        return {
            "question": question,
            "attempts": state.get("attempts", 0) + 1,
            "rewrite_s": elapsed,
            "steps": [f'rewrite: "{question}"'],
        }

    def web_search(self, state: GraphState) -> GraphState:
        """Fallback web, uma única vez por execução, e nunca fatal.

        O `except Exception` duplica a garantia que `TavilyWebSearchService` já
        dá, e a duplicação é deliberada: o contrato do nó com o grafo é "não
        levanta", e ele vale para QUALQUER implementação do `Protocol` que a
        montagem injetar — inclusive uma futura, que talvez não seja tão
        cuidadosa. A invariante da seção 6 do FDD ("falha do fallback web nunca
        derruba a requisição") é responsabilidade deste nó, não do fornecedor.

        `web_search_used` fica falso quando não veio documento nenhum, seja por
        degradação (sem chave, erro, timeout) ou porque a web não tinha nada:
        `meta.web_search_used` promete CONTRIBUIÇÃO, não tentativa. Qual dos
        dois casos ocorreu fica registrado no `steps`.
        """
        started = perf_counter()
        try:
            result = self.web_searcher.search(state["question"])
        except Exception:
            result = WebSearchResult.unavailable()
        elapsed = perf_counter() - started
        step = (
            f"web_search: {len(result.documents)} resultados"
            if result.available
            else "web_search: indisponível"
        )
        return {
            "documents": result.documents,
            "web_search_used": bool(result.documents),
            "web_search_s": elapsed,
            "steps": [step],
        }

    def generate(self, state: GraphState) -> GraphState:
        """Responde com base APENAS nos documentos do estado.

        Roda de 1 a 3 vezes (1 + `max_regeneration_attempts`). A presença de
        `answer` no estado é o que distingue a primeira geração de uma
        regeneração — o contador vive aqui, e não no nó de checagem, porque
        contar no checador somaria também a reprovação FINAL, aquela que já não
        gera nada, e `meta.regenerations` passaria a anunciar uma geração que
        não aconteceu.

        `grounded` volta a `false` a cada geração: resposta nova é resposta não
        verificada até o checador dizer o contrário.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder.
        """
        documents = state.get("documents", ())
        regenerations = state.get("regeneration_attempts", 0)
        is_regeneration = bool(state.get("answer"))
        if is_regeneration:
            regenerations += 1

        started = perf_counter()
        text = self.generation.generate(state["question"], documents)
        elapsed = perf_counter() - started

        step = (
            f"generate: regeneração {regenerations}" if is_regeneration else "generate"
        )
        return {
            "answer": text,
            # Recusa por AUSÊNCIA de contexto (nada a citar) ou porque o modelo
            # devolveu a frase de recusa mesmo com contexto. Os dois casos são
            # recusa, e recusa não passa pela checagem de fundamentação.
            "refused": not documents or text.strip() == REFUSAL_PHRASE,
            "regeneration_attempts": regenerations,
            "grounded": False,
            "generation_s": elapsed,
            "steps": [step],
        }

    def check_hallucination(self, state: GraphState) -> GraphState:
        """Compara a resposta com os documentos que deveriam sustentá-la.

        Nunca roda para uma recusa: a aresta pós-`generate` desvia antes
        (seção 4 do FDD). Recusa não afirma nada, então não há o que fundamentar
        — e pagar uma chamada estruturada para descobrir isso seria gastar para
        confirmar o óbvio.
        """
        started = perf_counter()
        grounding = self.hallucination_check.check(
            state.get("answer", ""), state.get("documents", ())
        )
        elapsed = perf_counter() - started
        return {
            "grounded": grounding.fundamentada,
            "check_s": elapsed,
            "steps": [
                "check: fundamentada"
                if grounding.fundamentada
                else "check: não fundamentada"
            ],
        }

"""Julgamento de cada trecho recuperado (o "C" de Corrective RAG).

É o serviço que diferencia este projeto dos quatro anteriores. Nos irmãos, tudo
que a busca devolve entra no prompt; aqui cada trecho passa por um juiz antes, e
é o veredito dele que decide se o grafo responde, reescreve a pergunta ou vai
para a web.

**Uma chamada estruturada POR documento**, e não uma chamada com os k trechos
juntos. É mais caro e é deliberado: julgar em lote deixa o modelo comparar os
trechos entre si e aprovar "o melhor dos ruins", que é exatamente o modo de
falha que o ciclo corretivo existe para pegar. Com k=4 são 4 chamadas curtas.

O prompt é RIGOROSO por decisão de risco (risco 2 do FDD): um grader permissivo
devolve lixo fundamentado, um rigoroso encarece indo à web sem precisar. Entre
os dois erros, este projeto escolhe o caro — o barato é o que os projetos 1 a 4
já fazem.
"""

from collections.abc import Sequence
from typing import Any, NamedTuple, Protocol

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field

from ..domain.models import RetrievedChunk
from .openai_models import paid_call


class Grade(NamedTuple):
    """O veredito sobre um trecho.

    `NamedTuple` e não o modelo pydantic da saída estruturada: o schema pydantic
    é detalhe do transporte com o LLM e não deve atravessar a fronteira para os
    nós do grafo. Os dublês da suíte implementam o Protocol devolvendo isto,
    sem pydantic nenhum.

    `motivo` não é decoração: é o que aparece no LangSmith quando alguém vai
    entender por que uma pergunta bem coberta acabou na busca web.
    """

    relevante: bool
    motivo: str


class GradedChunk(NamedTuple):
    """Um trecho e o que o juiz disse dele."""

    chunk: RetrievedChunk
    grade: Grade


class GraderService(Protocol):
    """Contrato de qualquer juiz de relevância."""

    def grade(
        self, question: str, chunks: Sequence[RetrievedChunk]
    ) -> list[GradedChunk]:
        """Julga cada trecho e devolve TODOS eles com seu veredito.

        Devolve os reprovados também, e não só os aprovados, porque o nó escreve
        `steps: ["grade: 3 de 4 úteis"]`: os dois números têm que sair da mesma
        chamada, ou o denominador vira uma segunda contagem que pode discordar.
        """
        ...


class _GradeSchema(BaseModel):
    """Forma que o modelo é obrigado a preencher (`with_structured_output`).

    As descrições dos campos VÃO no prompt efetivo — elas viram o schema da
    tool call. É por isso que o rigor está descrito aqui e não só no template.
    """

    relevante: bool = Field(
        description=(
            "true SOMENTE se o trecho contém informação que responde, no todo "
            "ou em parte, à pergunta. Relevância vaga (mesmo assunto, mesma "
            "personagem, mesmo capítulo) NÃO conta."
        )
    )
    motivo: str = Field(
        description="Justificativa de uma frase, em português, para o veredito."
    )


_GRADE_TEMPLATE = """Você julga se um trecho de documento serve para responder a uma pergunta.

Seja RIGOROSO. Responda relevante=true apenas se o trecho contiver a informação
pedida. Relevância vaga não conta: falar do mesmo assunto, citar a mesma
personagem ou vir do mesmo capítulo NÃO torna o trecho relevante.
Na dúvida, responda relevante=false.
Não responda a pergunta. Apenas julgue o trecho.

Pergunta: {question}

Trecho (fonte: {source}):
{text}"""


class OpenAiGraderService:
    """Adaptador do `gpt-4o-mini` para o julgamento, com saída estruturada.

    Recebe o modelo pronto: timeout, temperatura zero e ausência de retry moram
    em `openai_models`, e duplicá-los aqui garantiria que um dos dois pontos
    ficasse para trás no dia em que o timeout mudasse.
    """

    def __init__(self, model: BaseChatModel) -> None:
        # O `with_structured_output` é resolvido UMA vez, na construção: ele
        # monta um runnable com a tool schema anexada, e refazê-lo a cada
        # documento repetiria esse trabalho k vezes por rodada do ciclo.
        self._judge = model.with_structured_output(_GradeSchema)

    def grade(
        self, question: str, chunks: Sequence[RetrievedChunk]
    ) -> list[GradedChunk]:
        """Uma chamada estruturada por trecho.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder.
        """
        graded: list[GradedChunk] = []
        for chunk in chunks:
            prompt = _GRADE_TEMPLATE.format(
                question=question, source=chunk.source, text=chunk.text
            )
            with paid_call("grade"):
                verdict = self._judge.invoke(prompt)
            graded.append(GradedChunk(chunk=chunk, grade=_as_grade(verdict)))
        return graded


def relevant_only(graded: Sequence[GradedChunk]) -> list[RetrievedChunk]:
    """Os trechos aprovados, na ordem em que a busca os trouxe.

    A ordem é preservada de propósito: ela é a da distância vetorial, e
    reordenar aqui faria o primeiro trecho do prompt deixar de ser o mais
    próximo sem que nada na resposta denunciasse.
    """
    return [item.chunk for item in graded if item.grade.relevante]


def _as_grade(verdict: Any) -> Grade:
    """Traduz a saída estruturada no veredito de domínio, campo a campo.

    Aceita o modelo pydantic e o dicionário: `with_structured_output` devolve o
    primeiro, mas a forma exata depende do provedor, e um `AttributeError` no
    meio de uma rodada do ciclo seria diagnosticado como falha da OpenAI.
    """
    if isinstance(verdict, dict):
        return Grade(
            relevante=bool(verdict.get("relevante", False)),
            motivo=str(verdict.get("motivo", "")),
        )
    return Grade(
        relevante=bool(getattr(verdict, "relevante", False)),
        motivo=str(getattr(verdict, "motivo", "")),
    )

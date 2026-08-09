"""Checagem de fundamentação da resposta gerada.

Último nó do grafo e a segunda correção do CRAG: o grader julga a ENTRADA
(os trechos servem?), este julga a SAÍDA (a resposta saiu deles?). Reprovada, o
grafo regenera, no máximo duas vezes (ADR-004); estourado o teto, a resposta é
entregue mesmo assim com `meta.grounded=false` — mentir que está fundamentada
seria pior que entregar com a etiqueta certa.

Uma chamada estruturada só, com a resposta e todo o contexto juntos: aqui julgar
em bloco é o correto, ao contrário do grader. A pergunta é "cada afirmação desta
resposta se apoia em algum trecho?", e ela só pode ser feita com todos os
trechos à vista.
"""

from collections.abc import Sequence
from typing import Any, NamedTuple, Protocol

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field

from ..domain.models import RetrievedChunk
from .generation import format_context
from .openai_models import paid_call


class Grounding(NamedTuple):
    """O veredito sobre a resposta.

    `fundamentada` alimenta `meta.grounded` diretamente. `motivo` é o que
    aparece no LangSmith quando uma resposta correta é reprovada e alguém
    precisa decidir se o checador está rigoroso demais.
    """

    fundamentada: bool
    motivo: str


class HallucinationCheckService(Protocol):
    """Contrato de qualquer checador de fundamentação."""

    def check(
        self, answer: str, chunks: Sequence[RetrievedChunk]
    ) -> Grounding:
        """Diz se a resposta se apoia nos trechos que a geraram."""
        ...


class _GroundingSchema(BaseModel):
    """Forma que o modelo é obrigado a preencher."""

    fundamentada: bool = Field(
        description=(
            "true SOMENTE se TODAS as afirmações da resposta forem sustentadas "
            "pelos trechos. Uma única afirmação sem apoio no contexto torna a "
            "resposta não fundamentada, mesmo que ela esteja correta no mundo."
        )
    )
    motivo: str = Field(
        description="Justificativa de uma frase, em português, para o veredito."
    )


_CHECK_TEMPLATE = """Você verifica se uma resposta se apoia nos documentos que a geraram.

Julgue APENAS a fundamentação, não a correção no mundo real: uma afirmação
verdadeira que não está nos trechos é NÃO fundamentada, porque veio do
conhecimento próprio do modelo e não do acervo.
Uma única afirmação sem apoio reprova a resposta inteira.
Não reescreva a resposta. Apenas julgue.

Trechos:
{context}

Resposta a verificar:
{answer}"""


class OpenAiHallucinationCheckService:
    """Adaptador do `gpt-4o-mini` para a checagem, com saída estruturada."""

    def __init__(self, model: BaseChatModel) -> None:
        self._judge = model.with_structured_output(_GroundingSchema)

    def check(self, answer: str, chunks: Sequence[RetrievedChunk]) -> Grounding:
        """Compara a resposta com os trechos.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder.
        """
        prompt = _CHECK_TEMPLATE.format(
            context=format_context(chunks), answer=answer
        )
        with paid_call("check_hallucination"):
            verdict = self._judge.invoke(prompt)
        return _as_grounding(verdict)


def _as_grounding(verdict: Any) -> Grounding:
    """Traduz a saída estruturada no veredito de domínio, campo a campo.

    Aceita o modelo pydantic e o dicionário pela mesma razão do grader: a forma
    exata depende do provedor, e um `AttributeError` no último nó do grafo seria
    diagnosticado como falha da OpenAI.
    """
    if isinstance(verdict, dict):
        return Grounding(
            fundamentada=bool(verdict.get("fundamentada", False)),
            motivo=str(verdict.get("motivo", "")),
        )
    return Grounding(
        fundamentada=bool(getattr(verdict, "fundamentada", False)),
        motivo=str(getattr(verdict, "motivo", "")),
    )

"""Síntese da resposta a partir da fonte escolhida, citando-a.

Último nó do grafo. Recebe o que a fonte vencedora produziu (trechos, no caminho
documentos e web; o par SQL+linhas, no caminho banco) e redige a resposta
fundamentada, declarando de onde ela veio.

**A decisão de recusar é determinística e centralizada em `has_no_context`.** O
nó de síntese e este serviço consultam a MESMA função para saber se há material a
fundamentar: sem ela, o `refused` do nó e a chamada (ou não) ao modelo aqui
poderiam discordar, e uma resposta sairia marcada como recusa com texto gerado,
ou o contrário.
"""

from collections.abc import Sequence
from typing import Final, Protocol

from langchain_core.language_models import BaseChatModel

from ..domain.models import Destination, RetrievedChunk, SqlOutcome
from .openai_models import paid_call

#: Recusa por caminho. `refused=true` no nível do grafo é derivado das MESMAS
#: condições (ver `has_no_context`), não de comparar estas strings — mais robusto
#: que o casamento literal dos projetos anteriores.
REFUSAL_DOCS: Final = "Não encontrei essa informação nos documentos."
REFUSAL_WEB: Final = "Não consegui consultar a web para responder a isso agora."
REFUSAL_BANCO: Final = "Não consegui montar uma consulta que respondesse a essa pergunta."

_DOCS_TEMPLATE = """Responda a pergunta usando SOMENTE o contexto abaixo, extraído dos
documentos. Cite a informação do contexto e não use conhecimento externo. Se o
contexto não sustentar a resposta, diga que não encontrou.

Contexto (fonte: documentos):
{context}

Pergunta: {question}"""

_BANCO_TEMPLATE = """Responda a pergunta em uma frase, usando o resultado da consulta SQL
abaixo. O resultado é a verdade: não recalcule nem invente números.

Consulta executada:
{sql}

Resultado:
{rows}

Pergunta: {question}"""


class SynthesisService(Protocol):
    """Contrato de qualquer redator de resposta final."""

    def synthesize(
        self,
        question: str,
        route: Destination,
        documents: Sequence[RetrievedChunk],
        sql_outcome: SqlOutcome | None,
    ) -> str:
        """A resposta fundamentada na fonte, ou a frase de recusa do caminho."""
        ...


class OpenAiSynthesisService:
    """Adaptador do `gpt-4o-mini` para a síntese."""

    def __init__(self, model: BaseChatModel) -> None:
        self._model = model

    def synthesize(
        self,
        question: str,
        route: Destination,
        documents: Sequence[RetrievedChunk],
        sql_outcome: SqlOutcome | None,
    ) -> str:
        """Redige a resposta, ou recusa sem chamada paga quando não há contexto.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder.
        """
        if has_no_context(route, documents, sql_outcome):
            return _refusal_for(route)

        if route == "banco" and sql_outcome is not None:
            prompt = _BANCO_TEMPLATE.format(
                sql=sql_outcome.sql, rows=sql_outcome.rows, question=question
            )
        else:
            prompt = _DOCS_TEMPLATE.format(
                context=format_context(documents), question=question
            )

        with paid_call("synthesize"):
            content = self._model.invoke(prompt).content
        text = content if isinstance(content, str) else str(content)
        return text.strip()


def has_no_context(
    route: Destination,
    documents: Sequence[RetrievedChunk],
    sql_outcome: SqlOutcome | None,
) -> bool:
    """Não há material para fundamentar uma resposta neste caminho.

    Fonte única de verdade do `refused`: o caminho banco recusa quando o
    Text-to-SQL desistiu (`error` preenchido); os caminhos documentos e web
    recusam quando não veio trecho nenhum.
    """
    if route == "banco":
        return sql_outcome is None or bool(sql_outcome.error)
    return not documents


def _refusal_for(route: Destination) -> str:
    if route == "banco":
        return REFUSAL_BANCO
    if route == "web":
        return REFUSAL_WEB
    return REFUSAL_DOCS


def format_context(chunks: Sequence[RetrievedChunk]) -> str:
    """Numera os trechos e cola a procedência em cada um.

    O identificador chega ao modelo JUNTO do texto, e não numa lista à parte:
    trecho anônimo no prompt é trecho que o modelo não distingue do que já sabia.
    """
    return "\n\n".join(
        f"[{i}] (fonte: {chunk.source}{_page_label(chunk)})\n{chunk.text}"
        for i, chunk in enumerate(chunks, 1)
    )


def _page_label(chunk: RetrievedChunk) -> str:
    """Sufixo com a página, ou nada quando não há (trecho da web não tem página)."""
    return "" if chunk.page is None else f", página {chunk.page}"

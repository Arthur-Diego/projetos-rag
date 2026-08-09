"""Redação da resposta a partir dos trechos aprovados.

É aqui que se compra o grounding. As instruções de fundamentação e de escape são
o que separa RAG de "LLM com texto colado no prompt".

**Só os documentos que estão no estado entram no prompt.** Os reprovados pelo
grader não voltam por nenhuma porta — se voltassem, o ciclo corretivo inteiro
teria sido teatro caro. É o que o teste verifica olhando o prompt efetivo.

Sem documento nenhum, o modelo NEM É CHAMADO: a resposta é a frase de recusa,
direta. Não é só economia — perguntar a um modelo o que ele sabe sem contexto é
a definição do problema que RAG resolve, e uma chamada ali produziria uma
resposta plausível e sem fonte.
"""

from collections.abc import Sequence
from typing import Final, Protocol

from langchain_core.language_models import BaseChatModel

from ..domain.models import RetrievedChunk
from .openai_models import paid_call

REFUSAL_PHRASE: Final = "Não encontrei essa informação nos documentos."
"""Contrato literal.

Os critérios de aceite comparam string, não interpretam. É a MESMA frase do
rag-01 e do rag-03, de propósito: permite comparar a taxa de recusa entre os
projetos da trilha, que é metade do que a comparação existe para medir. Mudar
esta constante quebra a validação dos três.
"""

# A frase aparece no template SEM aspas nem delimitador. Com aspas, o modelo as
# copia para a resposta e quebra a comparação literal — defeito encontrado na
# validação do rag-01, não previsto.
#
# A instrução autoriza conclusão INEQUÍVOCA a partir de cenas e diálogos. A
# versão anterior ("nunca complete lacunas do contexto") reprovou o critério 5
# do FDD na validação real: narrativa quase nunca AFIRMA — "Snape começou a
# aula" era evidência suficiente para um humano, e o modelo recusava. Risco 2
# do FDD (prompt rigoroso demais), calibrado em 09/08/2026 com o corpus de
# estudo. A guarda que restou é "nenhum conhecimento externo", que é a que o
# check_hallucination consegue verificar.
_ANSWER_TEMPLATE = """Responda a pergunta usando SOMENTE o contexto abaixo. Use o que o
contexto afirma diretamente E o que ele permite concluir de forma inequívoca
(títulos de capítulo, cenas e diálogos contam como evidência).

Somente se o contexto não sustentar nenhuma conclusão, responda com esta frase
exata, sem aspas, sem markdown e sem acrescentar nada antes ou depois:
{refusal}

Nunca use conhecimento externo ao contexto.

Contexto:
{context}

Pergunta: {question}"""


class GenerationService(Protocol):
    """Contrato de qualquer redator de resposta."""

    def generate(self, question: str, chunks: Sequence[RetrievedChunk]) -> str:
        """A resposta fundamentada nos trechos, ou a frase de recusa.

        Recebe os trechos, e não um prompt pronto: a montagem do prompt é parte
        do grounding e pertence a quem responde. Um nó que montasse o prompt
        conheceria as instruções de fundamentação, e o dublê da suíte do grafo
        teria que reproduzi-las para o teste passar.
        """
        ...


class OpenAiGenerationService:
    """Adaptador do `gpt-4o-mini` para o estágio de resposta."""

    def __init__(self, model: BaseChatModel) -> None:
        self._model = model

    def generate(self, question: str, chunks: Sequence[RetrievedChunk]) -> str:
        """Gera a resposta, traduzindo falha externa na fronteira.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder.
        """
        if not chunks:
            # Recusa sem chamada paga. `refused=true` no nível do grafo é
            # derivado desta frase pelo nó, que é quem monta o `Answer`.
            return REFUSAL_PHRASE

        prompt = _ANSWER_TEMPLATE.format(
            refusal=REFUSAL_PHRASE,
            context=format_context(chunks),
            question=question,
        )
        with paid_call("generate"):
            content = self._model.invoke(prompt).content
        text = content if isinstance(content, str) else str(content)
        return text.strip()


def format_context(chunks: Sequence[RetrievedChunk]) -> str:
    """Numera os trechos e cola a procedência em cada um.

    O identificador chega ao modelo JUNTO do texto, e não numa lista à parte:
    trecho anônimo no prompt é trecho que o modelo não consegue distinguir do
    que ele já sabia.

    A mesma formatação serve o `generate` e o `check_hallucination` — os dois
    têm que ver EXATAMENTE o mesmo contexto, ou o checador reprovaria a resposta
    por uma diferença de formatação em vez de por falta de fundamento.
    """
    return "\n\n".join(
        f"[{i}] (fonte: {chunk.source}{_page_label(chunk)})\n{chunk.text}"
        for i, chunk in enumerate(chunks, 1)
    )


def _page_label(chunk: RetrievedChunk) -> str:
    """Sufixo com a página, ou nada quando não há.

    Trecho vindo da web não tem página. Escrever "página None" ali colocaria a
    palavra `None` dentro do prompt de um modelo, que é o tipo de ruído que
    reaparece depois copiado na resposta.
    """
    return "" if chunk.page is None else f", página {chunk.page}"

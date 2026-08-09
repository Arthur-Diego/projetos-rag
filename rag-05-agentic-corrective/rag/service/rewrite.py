"""Reescrita da pergunta quando o corpus não cobriu.

Segundo movimento do ciclo corretivo: reprovados todos os trechos, o grafo não
desiste nem inventa — ele reformula a pergunta e busca de novo, no máximo duas
vezes (ADR-004).

**Recebe as DUAS perguntas: a da rodada atual e a original.** Não é redundância.
Na segunda reescrita, `question` já é um texto que o modelo escreveu, e reescrever
uma reescrita sem ver o original é como fotocopiar uma fotocópia: a cada volta o
texto se afasta um pouco do que o usuário perguntou, e nada na resposta denuncia
o desvio. A `original_question` é a âncora — o mesmo cuidado que o rag-03
codificou no `format_question` do seu `PromptBuilder`, pelo mesmo motivo.

Diferença em relação ao rewrite do rag-03: lá a reescrita resolve REFERÊNCIAS
contra o histórico do diálogo; aqui ela varia o VOCABULÁRIO de busca contra um
corpus que já falhou uma vez. São problemas diferentes com o mesmo nome.
"""

from typing import Protocol

from langchain_core.language_models import BaseChatModel

from .openai_models import paid_call

_REWRITE_TEMPLATE = """A busca em um acervo de documentos não encontrou nada útil para a
pergunta abaixo. Reescreva a pergunta para melhorar a busca.

Preserve EXATAMENTE a intenção da pergunta original: você troca as palavras, não
o assunto. Não acrescente entidade, período ou detalhe que não esteja em nenhuma
das duas perguntas.
Prefira termos que apareceriam escritos no documento, em vez dos termos coloquiais
da pergunta.
Não responda a pergunta. Responda apenas com a pergunta reescrita, em uma linha,
sem aspas e sem comentário.

Pergunta original do usuário: {original}
Pergunta usada na última busca: {question}"""


class RewriteService(Protocol):
    """Contrato de qualquer reescritor de query."""

    def rewrite(self, question: str, original_question: str) -> str:
        """Devolve a query da próxima rodada de busca.

        Nunca devolve string vazia: o valor volta direto para o nó `retrieve`, e
        buscar por texto vazio devolveria os k trechos mais próximos do nada.
        """
        ...


class OpenAiRewriteService:
    """Adaptador do `gpt-4o-mini` para a reescrita."""

    def __init__(self, model: BaseChatModel) -> None:
        self._model = model

    def rewrite(self, question: str, original_question: str) -> str:
        """Reescreve, traduzindo falha externa na fronteira.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder. A
                reescrita NÃO degrada silenciosamente como no rag-03: lá ela era
                um refinamento opcional sobre uma busca que já ia acontecer;
                aqui ela é o motor de uma volta do ciclo, e cair de volta na
                mesma query faria o grafo repetir a busca que acabou de falhar e
                gastar mais uma rodada para chegar ao mesmo lugar.
        """
        prompt = _REWRITE_TEMPLATE.format(
            original=original_question, question=question
        )
        with paid_call("rewrite"):
            content = self._model.invoke(prompt).content

        # `.content` é str no caso normal, mas o tipo permite lista de blocos.
        # Coagimos aqui para honrar o `Protocol` em vez de vazar um tipo que o
        # resto do pipeline não espera.
        text = content if isinstance(content, str) else str(content)

        # Resposta em branco é o único caso que não vira exceção: houve resposta,
        # ela é que está vazia. Voltar para a pergunta ORIGINAL (e não para a
        # `question` desta rodada, que já pode ser uma reescrita ruim) gasta uma
        # tentativa do teto e para por aí — o ADR-004 garante que isso é finito.
        return _clean(text) or original_question


def _clean(text: str) -> str:
    """Tira aspas e quebras que o modelo acrescenta apesar da instrução.

    A aspa importa: ela entra no vetor de busca e desloca o embedding sem que
    nada acuse. Defeito encontrado na validação do rag-03, herdado aqui de
    propósito.
    """
    cleaned = " ".join(text.split())
    if len(cleaned) >= 2 and cleaned[0] in "\"'" and cleaned[-1] == cleaned[0]:
        cleaned = cleaned[1:-1].strip()
    return cleaned

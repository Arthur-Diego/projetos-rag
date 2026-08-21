"""O roteador: classifica a pergunta e escolhe a fonte (ADR-001).

Primeiro estágio do grafo, e o que dá nome ao projeto. Devolve uma `Route`
tipada por saída estruturada (Pydantic), nunca prosa: o destino é um `Literal`,
e um destino fora do conjunto seria um nó de grafo inexistente.

**A qualidade do roteador é 90% a qualidade DESTE prompt** (README, Projeto 6).
Exemplos concretos por rota valem mais que descrições abstratas: o modelo
generaliza a partir deles. Por isso o prompt lista casos reais de cada destino, e
o schema do banco (as tabelas disponíveis) entra no prompt do roteador tanto
quanto no do Text-to-SQL.
"""

from typing import Any, Protocol

from langchain_core.language_models import BaseChatModel
from pydantic import BaseModel, Field

from ..domain.models import Destination, Route
from .openai_models import paid_call

#: Rota de segurança quando a classificação estruturada não produz um destino
#: válido (seção 6 do FDD). Documentos é a mais conservadora: responde do corpus
#: em vez de gerar SQL ou ir à web a partir de uma decisão que falhou.
FALLBACK_DESTINATION: Destination = "documentos"
FALLBACK_REASON = "classificacao_falhou"


class RouterService(Protocol):
    """Contrato de qualquer classificador de pergunta."""

    def route(self, question: str) -> Route:
        """A rota escolhida, com a justificativa da escolha."""
        ...


class _RouteSchema(BaseModel):
    """Forma que o modelo é obrigado a preencher (`with_structured_output`).

    As descrições dos campos VÃO no prompt efetivo (viram o schema da tool call),
    então parte da instrução mora aqui, e não só no template.
    """

    destino: Destination = Field(
        description=(
            "Onde buscar a resposta: 'documentos' para políticas, conceitos, "
            "procedimentos e regras (texto escrito); 'banco' para números, "
            "contagens, somas, rankings e filtros por data sobre as tabelas de "
            "vendas; 'web' para eventos atuais ou assuntos fora do domínio da "
            "empresa."
        )
    )
    justificativa: str = Field(
        description="Justificativa de uma frase, em português, para a escolha."
    )


_ROUTER_TEMPLATE = """Classifique a pergunta do usuário em UMA das três fontes.

- "documentos": políticas, conceitos, procedimentos, regras. Texto escrito.
  Ex: "qual a política de reembolso?", "como funciona o processo de compra?"

- "banco": números, contagens, somas, rankings, filtros por data.
  Tabelas disponíveis: pedidos(id, cliente_id, valor, status, criado_em),
                       clientes(id, nome, cidade, criado_em)
  Ex: "quantos pedidos cancelados em março?", "qual cliente comprou mais?"

- "web": eventos atuais ou assuntos fora do domínio da empresa.
  Ex: "qual a cotação do dólar hoje?"

Pergunta: {question}"""


class OpenAiRouterService:
    """Adaptador do `gpt-4o-mini` para a classificação, com saída estruturada."""

    def __init__(self, model: BaseChatModel) -> None:
        # O `with_structured_output` é resolvido UMA vez, na construção: ele monta
        # o runnable com a tool schema anexada.
        self._classifier = model.with_structured_output(_RouteSchema)

    def route(self, question: str) -> Route:
        """Classifica a pergunta.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder. A
                classificação MALFORMADA (destino ausente/inválido) NÃO é 503:
                cai para `documentos` via `_as_route` (seção 6 do FDD).
        """
        prompt = _ROUTER_TEMPLATE.format(question=question)
        with paid_call("route"):
            decision = self._classifier.invoke(prompt)
        return _as_route(decision)


def _as_route(decision: Any) -> Route:
    """Traduz a saída estruturada na `Route` de domínio, com fallback seguro.

    Aceita o modelo pydantic e o dicionário: `with_structured_output` devolve o
    primeiro, mas a forma exata depende do provedor. Destino ausente ou fora do
    conjunto cai para `documentos` com motivo `classificacao_falhou`, em vez de
    propagar um `AttributeError` no meio do grafo.
    """
    if isinstance(decision, dict):
        destino = decision.get("destino")
        justificativa = str(decision.get("justificativa", ""))
    else:
        destino = getattr(decision, "destino", None)
        justificativa = str(getattr(decision, "justificativa", ""))

    if destino not in ("documentos", "banco", "web"):
        return Route(destination=FALLBACK_DESTINATION, reason=FALLBACK_REASON)
    return Route(destination=destino, reason=justificativa or "sem justificativa")

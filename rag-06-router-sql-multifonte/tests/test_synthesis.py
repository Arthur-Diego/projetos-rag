"""A recusa determinística da síntese (fonte única de verdade do `refused`).

Prova que sem contexto a síntese recusa SEM chamar o modelo, e que com contexto
ela chama. É o que garante que `refused` (calculado no nó a partir das mesmas
condições) e o texto nunca discordem.
"""

from rag.domain.models import RetrievedChunk, SqlOutcome
from rag.service.generation import (
    REFUSAL_BANCO,
    REFUSAL_DOCS,
    OpenAiSynthesisService,
    has_no_context,
)

from ._doubles import FakeChatModel


def test_recusa_banco_sem_chamar_modelo() -> None:
    model = FakeChatModel([])  # se for chamado, estoura IndexError
    service = OpenAiSynthesisService(model)  # type: ignore[arg-type]

    text = service.synthesize("q", "banco", (), SqlOutcome.failed(2, "erro"))

    assert text == REFUSAL_BANCO
    assert model.calls == 0


def test_recusa_documentos_sem_contexto() -> None:
    model = FakeChatModel([])
    service = OpenAiSynthesisService(model)  # type: ignore[arg-type]

    text = service.synthesize("q", "documentos", (), None)

    assert text == REFUSAL_DOCS
    assert model.calls == 0


def test_sintetiza_banco_com_resultado() -> None:
    model = FakeChatModel(["Em março foram cancelados 12 pedidos."])
    service = OpenAiSynthesisService(model)  # type: ignore[arg-type]
    outcome = SqlOutcome(sql="SELECT count(*) FROM pedidos", rows="[(12,)]", attempts=1)

    text = service.synthesize("quantos?", "banco", (), outcome)

    assert text == "Em março foram cancelados 12 pedidos."
    assert model.calls == 1


def test_sintetiza_documentos_com_trechos() -> None:
    model = FakeChatModel(["A política permite cancelar enquanto novo ou pago."])
    service = OpenAiSynthesisService(model)  # type: ignore[arg-type]
    chunks = (RetrievedChunk("cancelar enquanto novo ou pago", "politica.md", 1, 0.1),)

    text = service.synthesize("qual a política?", "documentos", chunks, None)

    assert text.startswith("A política permite")
    assert model.calls == 1


def test_has_no_context() -> None:
    assert has_no_context("documentos", (), None) is True
    assert has_no_context("web", (), None) is True
    assert has_no_context("banco", (), None) is True
    assert has_no_context("banco", (), SqlOutcome.failed(2, "x")) is True
    assert has_no_context("banco", (), SqlOutcome("SELECT 1", "[(1,)]", 1)) is False
    chunk = (RetrievedChunk("t", "s"),)
    assert has_no_context("documentos", chunk, None) is False

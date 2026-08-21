"""O laço de autocorreção do Text-to-SQL (ADR-003, critério de aceite 5).

Prova que o erro do banco (e a recusa da guarda) alimentam a regeneração, e que o
teto `max_sql_attempts` fecha o laço: nunca há tentativa infinita.
"""

from rag.service.text_to_sql import OpenAiTextToSqlService

from ._doubles import FakeChatModel, FakeSqlRepository


def test_corrige_apos_erro_de_banco() -> None:
    # A primeira query falha na execução; a segunda funciona.
    model = FakeChatModel(["SELECT BAD FROM pedidos", "SELECT count(*) FROM pedidos"])
    sql = FakeSqlRepository()
    service = OpenAiTextToSqlService(model, sql, max_attempts=2)  # type: ignore[arg-type]

    outcome = service.answer("quantos pedidos?")

    assert outcome.error is None
    assert outcome.attempts == 2
    assert outcome.sql == "SELECT count(*) FROM pedidos"
    assert outcome.rows == "[(12,)]"
    # O schema é pedido uma vez; o modelo, duas (uma por tentativa).
    assert model.calls == 2


def test_corrige_apos_recusa_da_guarda() -> None:
    model = FakeChatModel(["SELECT UNSAFE FROM pedidos", "SELECT count(*) FROM pedidos"])
    sql = FakeSqlRepository()
    service = OpenAiTextToSqlService(model, sql, max_attempts=2)  # type: ignore[arg-type]

    outcome = service.answer("quantos pedidos?")

    assert outcome.error is None
    assert outcome.attempts == 2


def test_desiste_ao_esgotar_o_teto() -> None:
    # Todas as tentativas falham: o teto fecha o laço e devolve erro honesto.
    model = FakeChatModel(["SELECT BAD FROM pedidos", "SELECT BAD FROM pedidos"])
    sql = FakeSqlRepository()
    service = OpenAiTextToSqlService(model, sql, max_attempts=2)  # type: ignore[arg-type]

    outcome = service.answer("quantos pedidos?")

    assert outcome.error is not None
    assert outcome.attempts == 2
    assert outcome.sql == ""
    # O modelo foi chamado exatamente `max_attempts` vezes, nunca mais.
    assert model.calls == 2


def test_acerta_de_primeira() -> None:
    model = FakeChatModel(["SELECT count(*) FROM pedidos"])
    sql = FakeSqlRepository()
    service = OpenAiTextToSqlService(model, sql, max_attempts=2)  # type: ignore[arg-type]

    outcome = service.answer("quantos pedidos?")

    assert outcome.error is None
    assert outcome.attempts == 1
    assert model.calls == 1

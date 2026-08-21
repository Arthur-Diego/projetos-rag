"""A guarda determinística do Text-to-SQL (ADR-003, critério de aceite 6).

É a defesa que torna seguro executar SQL gerado por LLM. Testada sem banco: a
guarda é uma função pura sobre a string do SQL.
"""

import pytest

from rag.exceptions import UnsafeSqlError
from rag.repository.sql_repository import ensure_safe_select

ALLOW = ("pedidos", "clientes")


def test_aceita_select_valido() -> None:
    sql = "SELECT count(*) FROM pedidos WHERE status = 'cancelado'"
    assert ensure_safe_select(sql, ALLOW) == sql


def test_tira_ponto_e_virgula_final() -> None:
    assert ensure_safe_select("SELECT 1 FROM pedidos;", ALLOW) == "SELECT 1 FROM pedidos"


def test_aceita_join_dentro_da_allowlist() -> None:
    sql = "SELECT c.nome FROM clientes c JOIN pedidos p ON p.cliente_id = c.id"
    assert ensure_safe_select(sql, ALLOW) == sql


def test_aceita_filtro_por_mes() -> None:
    sql = (
        "SELECT count(*) FROM pedidos "
        "WHERE status = 'cancelado' AND strftime('%m', criado_em) = '03'"
    )
    assert ensure_safe_select(sql, ALLOW) == sql


@pytest.mark.parametrize(
    "sql",
    [
        "DELETE FROM pedidos",
        "DROP TABLE pedidos",
        "INSERT INTO pedidos (id) VALUES (1)",
        "UPDATE pedidos SET valor = 0",
        "TRUNCATE pedidos",
        "PRAGMA table_info(pedidos)",
        "SELECT 1 FROM pedidos; DROP TABLE pedidos",
        "SELECT * FROM usuarios",
        "SELECT nome INTO backup FROM clientes",
        "",
        "   ",
    ],
)
def test_recusa_sql_inseguro(sql: str) -> None:
    with pytest.raises(UnsafeSqlError):
        ensure_safe_select(sql, ALLOW)

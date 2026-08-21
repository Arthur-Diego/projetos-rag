"""Fronteira com o SQLite do caminho banco, com a guarda de SQL (ADR-003).

Camada de repositório: aqui o mundo externo é o `data/vendas.db` (SQLite), via
`SQLDatabase` do `langchain-community`.

**A guarda determinística é o que torna seguro executar SQL gerado por LLM.** O
README é explícito: "o 'nunca use DELETE' no prompt é uma sugestão a um modelo
probabilístico, não um controle de segurança". A garantia real está aqui, no
código, e independe do prompt:

- só um único `SELECT` é aceito; qualquer verbo de escrita, DDL ou statement
  extra é recusado ANTES de tocar o banco;
- toda tabela referenciada precisa estar na allowlist (`pedidos`, `clientes`).

`schema_info()` só expõe as tabelas da allowlist ao prompt do LLM, então o
modelo nem conhece outras. A guarda é a segunda linha: mesmo que o modelo invente
uma, o SQL é recusado.

Registrado como pendência de produção (não implementado no MVP, é estudo local):
usuário read-only no banco e timeout de query, as garantias reais fora de estudo.
"""

import re
from typing import Any, Final

from ..exceptions import UnsafeSqlError

#: Verbos e palavras-chave que, presentes como token, tornam o SQL não-leitura.
#: `into` cobre `SELECT ... INTO`, que é escrita em alguns dialetos. Checado com
#: fronteira de palavra e sem diferenciar maiúsculas.
_FORBIDDEN: Final = (
    "insert", "update", "delete", "drop", "alter", "create", "replace",
    "truncate", "attach", "detach", "pragma", "vacuum", "reindex", "grant",
    "revoke", "into", "merge", "call", "commit", "rollback", "begin",
)

#: Extrai o identificador que segue FROM ou JOIN. Aspas/colchetes opcionais.
#: Suficiente para o corpus deste projeto (duas tabelas, sem schema); a guarda
#: forte é a de SELECT-only, esta é a defesa em profundidade da allowlist.
_TABLE_REF: Final = re.compile(
    r'\b(?:from|join)\s+["\[`]?([a-zA-Z_][a-zA-Z0-9_]*)["\]`]?',
    re.IGNORECASE,
)


def ensure_safe_select(sql: str, allowlist: tuple[str, ...]) -> str:
    """Devolve o SQL limpo se for um único SELECT sobre a allowlist; senão levanta.

    A ordem das checagens vai do mais barato ao mais específico. Cada recusa traz
    a razão, porque a mensagem alimenta a regeneração do Text-to-SQL: o LLM lê o
    motivo e corrige.

    Raises:
        UnsafeSqlError: capturada pelo laço de autocorreção, nunca vira HTTP.
    """
    cleaned = sql.strip().rstrip(";").strip()
    if not cleaned:
        raise UnsafeSqlError("o SQL veio vazio.")

    # Statement único: um `;` que sobrou depois de tirar o do fim é separador de
    # comando, e "uma consulta" com dois comandos é a porta de um segundo verbo.
    if ";" in cleaned:
        raise UnsafeSqlError(
            "envie apenas UM comando SELECT, sem ';' no meio."
        )

    lowered = cleaned.lower()
    if not lowered.startswith("select"):
        raise UnsafeSqlError(
            "somente comandos SELECT são permitidos; comece a query com SELECT."
        )

    for verb in _FORBIDDEN:
        if re.search(rf"\b{verb}\b", lowered):
            raise UnsafeSqlError(
                f"a palavra '{verb}' não é permitida; use apenas SELECT de "
                "leitura sobre as tabelas permitidas."
            )

    referenced = {name.lower() for name in _TABLE_REF.findall(cleaned)}
    permitted = {name.lower() for name in allowlist}
    fora = referenced - permitted
    if fora:
        raise UnsafeSqlError(
            f"tabela(s) fora da allowlist: {', '.join(sorted(fora))}. "
            f"use apenas: {', '.join(allowlist)}."
        )

    return cleaned


class SqlRepository:
    """Adaptador do SQLite via `SQLDatabase`, com a guarda na fronteira.

    Expõe só duas operações às camadas de cima: `schema_info()` (o DDL das
    tabelas da allowlist, com linhas de exemplo, que alimenta o prompt) e
    `run_select()` (executa, passando pela guarda). O banco cru nunca vaza para
    fora daqui.
    """

    def __init__(self, sqlite_path: str, allowlist: tuple[str, ...]) -> None:
        self._sqlite_path = sqlite_path
        self._allowlist = allowlist
        self._db: Any = None

    def schema_info(self) -> str:
        """O DDL das tabelas da allowlist mais algumas linhas de exemplo.

        É o que dá ao modelo o vocabulário exato de colunas e valores. Sem isso
        ele inventa nomes de coluna que parecem certos. `include_tables` garante
        que só as tabelas permitidas apareçam: o modelo não é sequer informado
        das demais.
        """
        return str(self._connect().get_table_info())

    def run_select(self, sql: str) -> str:
        """Passa o SQL pela guarda e executa. Devolve as linhas como texto.

        A guarda roda ANTES de qualquer contato com o banco. Um SQL proibido
        levanta `UnsafeSqlError`, que o serviço captura como tentativa falha.

        O erro de EXECUÇÃO do banco (coluna inexistente, sintaxe) NÃO é
        traduzido nem engolido aqui: ele sobe como `Exception` do `SQLDatabase`,
        e é o `TextToSqlService` quem o transforma no feedback da autocorreção.

        Raises:
            UnsafeSqlError: se a guarda recusar (não vira HTTP).
        """
        safe = ensure_safe_select(sql, self._allowlist)
        return str(self._connect().run(safe))

    def _connect(self) -> Any:
        if self._db is None:
            from langchain_community.utilities import SQLDatabase

            self._db = SQLDatabase.from_uri(
                f"sqlite:///{self._sqlite_path}",
                include_tables=list(self._allowlist),
                sample_rows_in_table_info=3,
            )
        return self._db

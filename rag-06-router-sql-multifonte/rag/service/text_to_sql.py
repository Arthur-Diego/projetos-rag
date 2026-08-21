"""Text-to-SQL com autocorreção (caminho banco, ADR-003).

Transforma a pergunta em SQL, executa e usa a mensagem de erro do banco como
feedback para corrigir a query. É a técnica central do caminho banco: o erro do
banco é o melhor feedback possível porque diz exatamente o que está errado, em
linguagem que o modelo entende.

**O laço de autocorreção vive AQUI, no serviço, e não como ciclo no grafo**
(ADR-003): o erro do banco só interessa à regeneração imediata e não precisa
vazar pelo estado. O teto (`max_sql_attempts`) fecha o laço; esgotado, devolve um
`SqlOutcome` com `error` preenchido, que o nó de síntese traduz em recusa
honesta.

A guarda de segurança (só SELECT, só a allowlist) NÃO está aqui: é do
`SqlRepository`, na fronteira com o banco. Este serviço só a aciona e trata a
recusa dela como mais um caso de regeneração.
"""

from typing import Any, Final, Protocol

from langchain_core.language_models import BaseChatModel

from ..domain.models import SqlOutcome
from ..exceptions import UnsafeSqlError
from .openai_models import paid_call

_SQL_TEMPLATE = """Dado o schema abaixo, escreva UMA consulta SQLite que responda a pergunta.
Devolva apenas o SQL, sem markdown, sem explicação, sem ponto e vírgula.
Use SOMENTE SELECT de leitura. Nunca use INSERT, UPDATE, DELETE ou DROP.

{schema}

Pergunta: {question}
SQL:"""

_RETRY_SUFFIX: Final = """

A tentativa anterior não funcionou. {error}
Corrija a consulta. Devolva apenas o SQL corrigido."""


class TextToSqlService(Protocol):
    """Contrato de qualquer tradutor de pergunta em SQL executável."""

    def answer(self, question: str) -> SqlOutcome:
        """Gera, executa e (se preciso) corrige a query. NUNCA levanta por erro
        de SQL: o fracasso vira `SqlOutcome` com `error` preenchido."""
        ...


class OpenAiTextToSqlService:
    """Adaptador do `gpt-4o-mini` para o Text-to-SQL, com autocorreção limitada."""

    def __init__(
        self, model: BaseChatModel, sql_repository: "_SqlAccess", max_attempts: int
    ) -> None:
        self._model = model
        self._sql = sql_repository
        self._max_attempts = max_attempts

    def answer(self, question: str) -> SqlOutcome:
        """Uma geração por tentativa, até `max_attempts`.

        O `paid_call` envolve SÓ a chamada de LLM: uma OpenAI fora do ar vira 503
        e propaga (é infra, não erro de query). O erro da GUARDA
        (`UnsafeSqlError`) e o erro de EXECUÇÃO do banco (Exception do
        `SQLDatabase`) são capturados e viram o feedback da próxima tentativa.

        Raises:
            ServiceUnavailableException: 503, se a OpenAI não responder.
        """
        schema = self._sql.schema_info()
        error_context: str | None = None

        for attempt in range(1, self._max_attempts + 1):
            prompt = _build_prompt(schema, question, error_context)
            with paid_call("text_to_sql"):
                raw = self._model.invoke(prompt).content
            sql = _sanitize(raw if isinstance(raw, str) else str(raw))

            try:
                rows = self._sql.run_select(sql)
            except UnsafeSqlError as unsafe:
                # A guarda recusou. Conta como tentativa e a razão vira feedback.
                error_context = f"O SQL foi recusado pela guarda de segurança: {unsafe}"
                continue
            except Exception as db_error:  # erro de execução do banco
                # Coluna inexistente, sintaxe: a mensagem do banco é o melhor
                # feedback possível para a regeneração.
                error_context = f"Este SQL falhou: {sql}\nErro do banco: {db_error}"
                continue

            return SqlOutcome(sql=sql, rows=rows, attempts=attempt)

        return SqlOutcome.failed(
            attempts=self._max_attempts,
            error=error_context or "não consegui montar a consulta",
        )


class _SqlAccess(Protocol):
    """A parte do `SqlRepository` que este serviço usa."""

    def schema_info(self) -> str: ...

    def run_select(self, sql: str) -> str: ...


def _build_prompt(schema: str, question: str, error: str | None) -> str:
    """Monta o prompt, acrescentando o feedback do erro quando há."""
    prompt = _SQL_TEMPLATE.format(schema=schema, question=question)
    if error is not None:
        prompt += _RETRY_SUFFIX.format(error=error)
    return prompt


def _sanitize(raw: str) -> str:
    """Remove o embrulho que o modelo às vezes coloca em volta do SQL.

    Cobre os casos comuns: cerca de markdown (```sql ... ```), o prefixo literal
    "sql" e crases soltas. Mesmo raciocínio do código mínimo do README
    (`.strip().strip('`').removeprefix('sql').strip()`), um pouco mais robusto.
    """
    text = raw.strip()
    if text.startswith("```"):
        # Tira a cerca de código, com ou sem o rótulo de linguagem na primeira linha.
        lines = text.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    text = text.strip("`").strip()
    if text.lower().startswith("sql"):
        text = text[3:].strip()
    return text

"""Hierarquia de exceções do domínio.

Nenhuma camada deste pacote chama `sys.exit()`. Elas levantam; quem decide
encerrar o processo é o entrypoint, que é o único que sabe que existe um
processo. Uma camada que mata o interpretador não é reutilizável nem testável.

Convenção de nomes: código em inglês, mensagens ao usuário em português. E as
mensagens trazem RECEITA: a primeira linha diz o que houve, as seguintes vêm
indentadas com sete espaços e dizem o que fazer.

A hierarquia é PLANA sob `RagException` de propósito. Ela existe para que a
tradução em status HTTP seja um `isinstance` sobre tipos, e não uma inspeção de
texto; herança em profundidade tornaria a ordem das cláusulas significativa.

Matriz de tradução (seção 6 do FDD `roteador-multi-fonte-fdd.md`), implementada
na camada HTTP:

| Exceção                          | Status | `code`                |
| -------------------------------- | ------ | --------------------- |
| `EmptyIndexException`            | 409    | —                     |
| `InvalidParameterException`      | 422    | —                     |
| `EmptyCorpusException`           | 422    | —                     |
| `InvalidConfigurationException`  | 500    | `CONFIG_MISSING`      |
| `ServiceUnavailableException`    | 503    | `SERVICE_UNAVAILABLE` |

`UnsafeSqlError` NÃO está na matriz de propósito: ela nunca chega à camada HTTP.
É levantada pela guarda do `SqlRepository` e capturada DENTRO do laço de
autocorreção do Text-to-SQL, onde conta como tentativa falha (ADR-003). Um SQL
proibido é evento de fluxo, não erro de requisição.
"""


class RagException(Exception):
    """Base de tudo que este pacote levanta deliberadamente."""


class InvalidConfigurationException(RagException):
    """Falta configuração, ou ela é internamente inconsistente.

    Vira 500 com `code=CONFIG_MISSING`: o culpado é quem configurou o processo,
    não quem chamou. Detectada na MONTAGEM, não no uso, para que uma chave
    ausente apareça antes da primeira chamada paga.

    `TAVILY_API_KEY` e as variáveis do LangSmith NUNCA levantam esta exceção:
    ausentes, o sistema degrada (seção 6 do FDD e ADR-005).
    """


class InvalidParameterException(RagException):
    """Um parâmetro da requisição está fora do domínio válido.

    Vira 422. Separada de `InvalidConfigurationException` porque o culpado é
    outro. Cobre `k` fora de 1 a 20, `question` vazia e `chunk_overlap >=
    chunk_size`.
    """


class ServiceUnavailableException(RagException):
    """Uma dependência externa não respondeu (OpenAI ou Postgres).

    Vira 503 com `code=SERVICE_UNAVAILABLE`. Envolve o embedding da pergunta no
    caminho documentos, a similarity search no pgvector, e as chamadas de LLM do
    roteador, do Text-to-SQL e da síntese.

    A falha do Tavily NÃO entra aqui: o caminho web é degradação de primeira
    classe e nunca derruba a requisição (invariante da seção 6 do FDD). O erro
    de execução do SQLite também não: ele alimenta a autocorreção do Text-to-SQL.
    """


class EmptyCorpusException(RagException):
    """Não há documento de entrada para indexar em `corpus/`.

    Vira 422, e é verificada ANTES de o índice anterior ser tocado: destruir o
    índice porque alguém rodou com a pasta vazia seria punição sem informação.
    """


class EmptyIndexException(RagException):
    """Consulta de documentos pedida contra um índice pgvector inexistente ou vazio.

    Vira 409, e é verificada ANTES de qualquer chamada paga (precedente do
    rag-03): perguntar contra índice vazio não deve custar dinheiro. Só afeta o
    caminho `documentos`; os caminhos `banco` e `web` independem do pgvector.
    """


class UnsafeSqlError(RagException):
    """A guarda determinística recusou um SQL gerado pelo LLM (ADR-003).

    Levantada pelo `SqlRepository` quando o SQL não é um único `SELECT` sobre as
    tabelas da allowlist. NÃO vira status HTTP: é capturada dentro do laço de
    autocorreção do `TextToSqlService`, onde conta como tentativa falha e a
    mensagem alimenta a regeneração. Esgotado o teto, o caminho banco recusa
    honestamente (200 com `refused=true`), não com 5xx.
    """

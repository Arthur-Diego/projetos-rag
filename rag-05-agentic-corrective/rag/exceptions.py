"""Hierarquia de exceções do domínio.

Nenhuma camada deste pacote chama `sys.exit()`. Elas levantam; quem decide
encerrar o processo é o entrypoint, que é o único que sabe que existe um
processo. Uma camada que mata o interpretador não é reutilizável nem testável.

Convenção de nomes: código em inglês, mensagens ao usuário em português. E as
mensagens trazem RECEITA: a primeira linha diz o que houve, as seguintes vêm
indentadas com sete espaços e dizem o que fazer. Uma mensagem que só constata o
problema obriga quem estuda a ir ler o código para descobrir a saída.

A hierarquia é PLANA sob `RagException` de propósito. Ela existe para que a
tradução em status HTTP seja um `match` sobre tipos, e não uma inspeção de
texto; herança em profundidade tornaria a ordem das cláusulas significativa.

Matriz de tradução (seção 6 do FDD,
`.compozy/tasks/pipeline-corretivo/_techspec.md`), implementada na camada HTTP
da task_04:

| Exceção                          | Status | `code`                |
| -------------------------------- | ------ | --------------------- |
| `EmptyIndexException`            | 409    | —                     |
| `InvalidParameterException`      | 422    | —                     |
| `EmptyCorpusException`           | 422    | —                     |
| `InvalidConfigurationException`  | 500    | `CONFIG_MISSING`      |
| `GraphLimitException`            | 500    | `GRAPH_LIMIT`         |
| `ServiceUnavailableException`    | 503    | `SERVICE_UNAVAILABLE` |
"""


class RagException(Exception):
    """Base de tudo que este pacote levanta deliberadamente."""


class InvalidConfigurationException(RagException):
    """Falta configuração, ou ela é internamente inconsistente.

    Vira 500 com `code=CONFIG_MISSING`: o culpado é quem configurou o processo,
    não quem chamou. Detectada na MONTAGEM, não no uso — é o que garante que uma
    chave ausente apareça antes da primeira chamada paga.

    `TAVILY_API_KEY` e as variáveis do LangSmith NUNCA levantam esta exceção:
    ausentes, o sistema degrada (seção 6 do FDD e ADR-003).
    """


class InvalidParameterException(RagException):
    """Um parâmetro da requisição está fora do domínio válido.

    Vira 422. Separada de `InvalidConfigurationException` porque o culpado é
    outro, e a distinção só existe se os tipos forem dois. Cobre `k` fora de
    1 a 20, `question` vazia e `chunk_overlap >= chunk_size`.
    """


class ServiceUnavailableException(RagException):
    """Uma dependência externa não respondeu (OpenAI).

    Vira 503 com `code=SERVICE_UNAVAILABLE`. Envolve todos os estágios pagos:
    embedding da pergunta no `retrieve`, `grade`, `rewrite`, `generate` e
    `check_hallucination`.

    A falha do Tavily NÃO entra aqui: o fallback web é degradação de primeira
    classe e nunca derruba a requisição (invariante da seção 6 do FDD).
    """


class EmptyCorpusException(RagException):
    """Não há PDF de entrada para processar em `pdfs/`.

    Vira 422, e é verificada ANTES de o índice anterior ser tocado: destruir o
    índice porque alguém rodou com a pasta vazia seria punição sem informação.
    """


class EmptyIndexException(RagException):
    """Consulta pedida contra um índice inexistente ou vazio.

    Vira 409, e é verificada ANTES de qualquer chamada paga (precedente do
    rag-03): perguntar contra índice vazio não deve custar dinheiro.

    Neste projeto o índice é o diretório `data/faiss/` (ADR-002), então "vazio"
    e "nunca ingerido" são o mesmo estado observável: o diretório não existe.
    """


class GraphLimitException(RagException):
    """O grafo estourou o `recursion_limit` do LangGraph.

    Vira 500 com `code=GRAPH_LIMIT`. É BACKSTOP, não mecanismo: os tetos do
    ADR-004 (`max_attempts` e `max_regeneration_attempts`, ambos 2) fecham os
    dois ciclos muito antes disso. Esta exceção subir em execução real significa
    que uma aresta condicional deixou de consultar um teto — o erro nº 7 do guia
    (ciclo sem condição de saída consumindo créditos) tentando acontecer.
    """

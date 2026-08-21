# ADR-003: Text-to-SQL com guarda determinística e teto de autocorreção no serviço

- **Status:** aceito
- **Data:** 2026-08-20
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

O caminho "banco" executa SQL gerado por LLM sobre o `data/vendas.db`. O guia é explícito
sobre o risco (README, aviso de segurança do Projeto 6): "o 'nunca use DELETE' no prompt
é uma sugestão a um modelo probabilístico, não um controle de segurança". Além do risco
de escrita, há o risco financeiro de um laço de correção sem saída (mesmo erro nº 7 que o
rag-05 tratou com tetos de ciclo).

Havia ainda uma escolha de forma: modelar a autocorreção como um ciclo no grafo
(`text_to_sql` → falha → `text_to_sql`, com o erro no estado) ou como um laço limitado
dentro do serviço.

## Decisão

**Guarda determinística no `SqlRepository`, no código, independente do prompt:**
- Só um único statement `SELECT` é aceito; qualquer INSERT/UPDATE/DELETE/DROP, DDL ou
  múltiplos statements é recusado antes de tocar o banco
- Allowlist de tabelas (`pedidos`, `clientes`): `schema_info()` só expõe essas tabelas ao
  prompt, e a guarda recusa referência a qualquer outra
- O prompt continua proibindo verbos de escrita, como **reforço**, não como a garantia

**Teto de autocorreção `sql_attempts <= 2` dentro do `TextToSqlService`.** A correção é
um laço limitado no serviço, não um ciclo no grafo: o erro do banco só interessa à
regeneração imediata e não precisa vazar pelo `RouterState`. Esgotado o teto, o serviço
levanta exceção de domínio traduzida em erro honesto ("não consegui montar a consulta").

**Não implementados no MVP, registrados como endurecimento de produção:** usuário
read-only no banco e timeout de query. São a garantia real fora de estudo; aqui o banco é
fictício, recriável e a guarda SELECT-only já barra mutação.

## Alternativas consideradas

### Confiar só no prompt (como o código mínimo do guia)

`for tentativa in range(2)` com "nunca use DELETE" no prompt. Simples, mas o próprio guia
diz que não é controle. Rejeitada no gate de segurança.

### Modelar a autocorreção como ciclo no grafo

Seria consistente com a estética do rag-05 (ciclo com condição de saída no estado). Mas
aqui o par gerar/executar/corrigir é uma única responsabilidade coesa, e quebrá-la em
nós faria o erro do banco transitar pelo estado sem ganho pedagógico. O teto continua
explícito e testável; só não é uma aresta. Rejeitada em favor do laço no serviço.

## Consequências

- A guarda SELECT-only e a allowlist são lógica determinística: testadas por unidade sem
  tocar a API paga nem um banco real (candidatas centrais da suíte, conforme
  `docs/guidelines/README.md`).
- O caminho longo do banco (uma geração + até duas correções) custa no máximo três
  chamadas de LLM por pergunta; medível no `steps` e no LangSmith.
- Sair de estudo para produção é uma mudança localizada: trocar a conexão do
  `SqlRepository` por uma read-only e adicionar timeout, sem tocar o grafo.

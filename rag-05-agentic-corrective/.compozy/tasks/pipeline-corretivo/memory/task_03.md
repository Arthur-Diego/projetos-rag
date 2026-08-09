# Task Memory: task_03.md

Keep only task-local execution context here. Do not duplicate facts that are obvious from the repository, task file, PRD documents, or git history.

## Objective Snapshot

Camada `graph/` completa (Build Order 4): estado, seis nós, três arestas condicionais e
a montagem compilada com `stream()`. Entregue com mypy limpo e 86 testes verdes (eram
63). Critérios 2 e 3 da seção 9 do FDD fechados no que depende de dublês.

## Important Decisions

- **TRÊS arestas condicionais, não duas.** O HLD nomeia só `decidir` e
  `verificar_fundamentacao`, mas o requisito "recusa pula a checagem" precisa de uma
  decisão PÓS-`generate`: `decidir_checagem` (END | check_hallucination). O diagrama de
  estados oficial já mostrava as duas saídas de `generate`; o HLD é que estava resumido.
- **`regeneration_attempts` é incrementado no nó `generate`**, não no checador. Contar no
  checador somaria também a reprovação FINAL — aquela depois da qual nada é gerado — e
  `meta.regenerations` anunciaria 3 quando houve 2. A entrada em regeneração é detectada
  pela PRESENÇA de `answer` no estado.
- **`attempts` é incrementado no nó `rewrite`**: aresta condicional do LangGraph devolve
  nome de nó e não escreve estado; um contador "incrementado na aresta" não incrementa,
  e o ciclo não teria fim.
- **Timings acumulam por soma** (`sum_seconds` como reducer), e o estágio que não rodou
  fica com a CHAVE AUSENTE do estado, não com zero. `search_s` de uma execução com três
  retrieves é o tempo total buscando.
- **`web_search_used` = houve CONTRIBUIÇÃO**, não tentativa: falso tanto na degradação
  quanto no "a web respondeu e não tinha nada". O `steps` distingue os dois casos
  (`"web_search: indisponível"` × `"web_search: 0 resultados"`).
- **O nó `web_search` tem `except Exception` próprio**, duplicando a garantia do
  `TavilyWebSearchService`. A invariante da seção 6 ("falha do fallback nunca derruba a
  requisição") é do NÓ, e tem que valer para qualquer implementação do Protocol que a
  montagem injetar.
- **`refused` também cobre o modelo devolvendo `REFUSAL_PHRASE` com contexto**, e não só
  a ausência de documento: os dois são recusa, e recusa não passa pela checagem.
- **`recursion_limit` é DERIVADO dos tetos** (`recursion_limit_for`), com folga de 5. Um
  literal viraria o teto real sem o `config.py` saber.
- **`to_answer` mora em `state.py`**, não no presenter nem na rota: CLI e API têm que
  publicar os mesmos números.
- **O nó `grade` não chama o juiz com zero documentos**: julgar lista vazia custaria uma
  ida à OpenAI para descobrir o que a contagem já diz.

## Learnings

- **Numa dataclass, um método com o nome de um campo vira o DEFAULT daquele campo.** O
  campo `web_search: WebSearchService` colidiu com o nó `def web_search(...)` e o erro
  saiu como `TypeError: non-default argument 'generation' follows default argument`, que
  não menciona nada disso. Campo renomeado para `web_searcher`.
- LangGraph 1.2.9 aceita `Annotated[float | None, reducer]` como canal: sem valor
  inicial, a chave simplesmente NÃO aparece no estado final — que é exatamente a
  semântica de "estágio não executado" que o contrato pede.
- `stream(stream_mode=["updates","values"])` devolve tuplas `(modo, chunk)` e emite um
  `values` inicial ANTES de qualquer nó. Com os dois modos juntos dá para saber o nome do
  nó E ter o estado já reduzido; com um modo só, a CLI teria que reimplementar os
  reducers.
- `path_map` no `add_conditional_edges` faz o LangGraph recusar na COMPILAÇÃO uma aresta
  que devolva nome de nó inexistente — sem ele o erro só apareceria em execução, no meio
  de um ciclo já pago.

## Files / Surfaces

Criados: `rag/graph/{__init__,state,nodes,edges,build}.py`, `tests/test_edges.py`,
`tests/test_caps.py`, `tests/test_web_degrade.py`, `tests/test_steps.py`.
Editado: `tests/fakes.py` (dublês dos seis Protocols + `montar_grafo`, `trecho`,
`trecho_web`). `pyproject.toml` NÃO mudou: `files` já cobre `rag` e `tests`.

## Errors / Corrections

- Primeiro dublê `trecho()` devolvia `page`/`distance` também para resultado de web, o
  que teria deixado passar um `Hit` prometendo precisão vetorial de algo que nunca
  esteve no índice. Separado em `trecho_web()`.
- Sem commit automático (`--auto-commit=false`).

## Ready for Next Run

- A task_04 monta com `GraphNodes(retrieval=, grader=, rewriter=, web_searcher=,
  generation=, hallucination_check=)` e `build_query_graph(nodes, properties)`.
- `QueryGraph.ask(question) -> Answer` (já traduzido) e
  `QueryGraph.stream(question) -> Iterator[GraphEvent(node, state)]`; o ÚLTIMO evento
  carrega o estado final, então `to_answer(eventos[-1].state)` fecha a CLI sem rodar o
  grafo duas vezes.
- Validação de `question` vazia e de `k` fora de 1–20 NÃO está no grafo: continua sendo
  da rota/CLI (o `k` já é validado no construtor do `VectorRetrievalService`).
- `GraphLimitException` já sai com receita pronta; a camada HTTP só precisa mapear para
  500 `GRAPH_LIMIT`.

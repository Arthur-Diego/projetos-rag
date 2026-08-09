# Workflow Memory

Keep only durable, cross-task context here. Do not duplicate facts that are obvious from the repository, PRD documents, or git history.

## Current State

- task_01 concluída: `rag/` fundacional, repositório FAISS e ingestão. `.venv/` montado
  com a stack pinada; `mypy` e `pytest` rodam SEM argumento e estão limpos.
- task_02 concluída: os seis serviços atrás de Protocol + `openai_models.py`. Suíte em
  63 testes verdes, mypy limpo, nada tocando rede nem chave.
- task_03 concluída: `rag/graph/{state,nodes,edges,build}.py` — grafo compilado com os
  dois ciclos limitados, `stream()` e a tradução estado → `Answer`. Suíte em 86 testes
  verdes, mypy limpo.
- task_04 concluída: superfície pública fechada — `composition.py` (raiz), `presenter/`,
  `rag/api/` com as 4 rotas da 1.2.0, `ask.py` com `stream()`, `serve.py` e `ingest.py`
  migrado. Suíte em 111 testes verdes, mypy limpo. Código pronto ponta a ponta; falta
  só a execução REAL (Passo 7).
- `data/faiss/` ainda NÃO existe: a ingestão real (única que gasta embeddings) está
  reservada para o Passo 7 do dd-feature.

## Shared Decisions

- `Answer.timings` é o NamedTuple `Timings`; a forma de fio (`dict[str, float]`) sai de
  `as_dict()`. Vale o mesmo para `Hit`, `AnswerMeta`, `Answer` e `IngestionReport`: todo
  modelo de domínio serializa por `as_dict()`, e estágio não executado é OMITIDO, nunca
  emitido como zero. A camada HTTP da task_04 deve chamar `as_dict()` em vez de montar
  dicionário à mão.
- Dois Protocols separados no `faiss_adapter`: `VectorRepository` (leitura, para o grafo)
  e `IndexWriter` (escrita, para a ingestão). Dublê de consulta não implementa `rebuild`.
- `RetrievedChunk` (interno, com `text` e `distance`) é o que circula entre repositório,
  nós e grader; `Hit` (com `excerpt`) é o que sobe ao cliente. Não trocar um pelo outro.
- Exceção nova além das herdadas dos irmãos: `GraphLimitException` (500 `GRAPH_LIMIT`).
- **O grafo fala SÓ com Protocols de `service/`**, nunca com o repositório nem com
  cliente de LLM. O nó `retrieve` consome `RetrievalService` (que envolve o
  `VectorRepository`), e não o repositório direto — isto CORRIGE o handoff original da
  task_01. `paid_call(stage)` de `openai_models.py` é o único tradutor de falha da
  OpenAI para 503, e deixa `RagException` passar intacta (409 continua 409).
- Sem retry automático em lugar nenhum (`max_retries=0`): num grafo com ciclos, cada
  retry é multiplicado pelo número de rodadas.
- Saída estruturada (pydantic) NÃO atravessa a fronteira: os Protocols devolvem
  `Grade` e `Grounding`, que são NamedTuple.

## Shared Learnings

- Dublê de embeddings PRECISA herdar de `langchain_core.embeddings.Embeddings`: o FAISS
  faz `isinstance` e, para quem não passa, cai num caminho legado que chama o objeto como
  função (`TypeError: not callable`). Tipagem estrutural não basta aqui.
- Dublê determinístico não pode usar `hash()` de string: é aleatorizado por processo e
  quebraria justamente o teste de round-trip do índice. Usar `hashlib`.
- O corpus (Harry Potter, reaproveitado do rag-01) rende 274 páginas e 617 chunks com os
  defaults 1000/150 — mesmo número do rag-01, útil como sanidade da ingestão real.
- Todo o caminho de ingestão exceto a chamada de embedding é verificável de graça:
  `PdfCorpusReader().read()` + `ChunkingService().split()` direto no interpretador.

## Open Risks

- `langchain-community` (0.4.2, pinada pela §8 do FDD) emite `DeprecationWarning` de
  sunset upstream. Afeta `PyPDFLoader` e o `FAISS` vectorstore. Não tratar sem ADR: a
  versão é a da stack confirmada.

- **Quem incrementa cada contador do ADR-004**: `attempts` no nó `rewrite`,
  `regeneration_attempts` no nó `generate`. Nunca na aresta — aresta condicional do
  LangGraph devolve nome de nó e não escreve estado, então um contador "incrementado na
  aresta" simplesmente não incrementa e o ciclo perde a condição de saída.
- **`meta.web_search_used` promete CONTRIBUIÇÃO, não tentativa**: falso quando o nó web
  não trouxe documento, seja por degradação ou porque a web não tinha nada. Quem
  distingue os dois casos é o `steps`.
- Tempo de estágio não executado fica com a chave AUSENTE do estado (reducer
  `sum_seconds`), e sai omitido da resposta. Vale para os seis `*_s`.

- **Dois modelos de injeção, e o preço é registrado**: as CLIs montam em
  `composition.py` (RAIZ, fora de `rag/` — não é camada, precedente ADR-006 do rag-03) e
  a API monta pelo container do FastAPI em `rag/api/dependencies.py`. Trocar o armazém
  vetorial mexe em `composition.build_repository` E em `dependencies.provide_repository`.
- **`Problem.code` só existe onde a seção 6 do FDD nomeia um** (`CONFIG_MISSING`,
  `GRAPH_LIMIT`, `SERVICE_UNAVAILABLE`); 409 e 422 saem sem `code`. O rag-04 diverge
  aqui, e o FDD deste projeto vence.
- **`app.routes` mente nesta versão do FastAPI (0.141.1)**: routers incluídos viram
  `_IncludedRouter` sem `path` nem `methods`. Para cravar a superfície publicada, ler
  `app.openapi()["paths"]`.

## Handoffs

- task_03 (grafo) — ENTREGUE: tetos em `properties.max_attempts` /
  `max_regeneration_attempts`
  (2/2). Um Protocol por nó, todos em `rag/service/` (assinaturas em
  `memory/task_02.md`). `require_index()` do repositório levanta `EmptyIndexException`
  ANTES de qualquer estágio pago. O nó — e não o serviço — escreve `steps` e `meta`:
  `web_search` devolve `WebSearchResult(documents, available)` e quem traduz
  `available=False` em `"web_search: indisponível"` é o nó.
- task_04 (montagem): `openai_models.create_chat_model` / `create_embeddings`; passar
  `TavilySearchClient` só quando `properties.web_search_available`. O grafo sai de
  `build_query_graph(GraphNodes(...), properties)`; o campo do fallback web chama-se
  `web_searcher` (colisão de nome com o nó `web_search` numa dataclass).
- task_04 (consumo do grafo): `QueryGraph.ask()` já devolve `Answer` pronto e
  `QueryGraph.stream()` devolve `GraphEvent(node, state)` — o último evento carrega o
  estado final, então a CLI fecha com `to_answer(eventos[-1].state)` sem reexecutar.
- task_04 (entrypoints): `rag/composition.py` deve absorver o `build_facade()` provisório
  do `ingest.py`, e o `print_report()` de lá vira `ConsoleReporter`. Acrescentar
  `ask.py`, `serve.py` e `composition.py` a `files` no `[tool.mypy]`.

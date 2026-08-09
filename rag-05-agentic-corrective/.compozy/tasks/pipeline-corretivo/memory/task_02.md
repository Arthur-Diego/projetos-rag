# Task Memory: task_02.md

Keep only task-local execution context here. Do not duplicate facts that are obvious from the repository, task file, PRD documents, or git history.

## Objective Snapshot

Camada `service/` completa (Build Order 3): os seis serviços atrás de Protocol +
`openai_models.py`. Entregue com mypy limpo e 63 testes verdes (eram 35).

## Important Decisions

- **Quem o nó `retrieve` consome.** O MEMORY.md de task_01 dizia `VectorRepository`;
  a task_02 e a linha 3 do Build Order dizem que o grafo só fala com Protocols de
  `service/`. Venceu a task_02: o nó consome `RetrievalService`, e o serviço é quem
  envolve o repositório. `_Searchable` (a parte do `VectorRepository` que o serviço
  usa) é redeclarado dentro de `retrieval.py` para a camada de serviço não importar
  a de repositório.
- **`paid_call(stage)` em `openai_models.py`**, e não cinco `try/except` iguais. Ele
  deixa `RagException` passar intacta: `EmptyIndexException` do repositório é 409 e
  continua 409, em vez de virar "a OpenAI caiu".
- **`max_retries=0`** nas duas fábricas (o rag-04 usava retry com backoff). A §6 do
  FDD proíbe retry automático, e aqui o motivo é maior que nos irmãos: num grafo com
  ciclos, cada retry é multiplicado pelo número de rodadas.
- **`create_chat_model(properties)` sem parâmetro de nome** (o rag-04 tinha, por causa
  do `vision_model`). Os quatro estágios usam o mesmo `chat_model`.
- **Saída estruturada não atravessa a fronteira**: `_GradeSchema`/`_GroundingSchema`
  (pydantic) são transporte; o Protocol devolve `Grade` e `Grounding` (NamedTuple).
  Os tradutores aceitam objeto E dicionário — a forma exata depende do provedor.
- **`WebSearchResult(documents, available)`** em vez de lista vazia: `available=True`
  com zero documentos ("a web não tinha nada") é estado diferente de degradação.
  O serviço NÃO escreve `steps`/`meta` — isso é do nó (task_03).
- **Dois Protocols no `web_search`**: `WebSearchService` (o que o grafo consome) e
  `WebSearchClient` (o provedor). Sem os dois, a suíte não distingue "degradou sem
  chave, sem tocar em rede" de "degradou com chave, por timeout".
- **`to_hit`/`to_hits` em `retrieval.py`**: o requisito da task fala em `excerpt`, que
  é campo de `Hit` e não de `RetrievedChunk`. A conversão fica no serviço de busca (é
  a mesma para CLI e HTTP) e preserva `page`/`distance` como `None` para trechos web.
- **`generate` sem documento não chama o modelo**: devolve `REFUSAL_PHRASE` direto.
  Recusa de graça, e sem risco de resposta plausível sem fonte.
- **Rewrite NÃO degrada em falha da OpenAI** (o rag-03 degradava): lá era refinamento
  opcional, aqui é o motor de uma volta do ciclo — repetir a query que acabou de
  falhar gastaria uma tentativa do teto para chegar ao mesmo lugar. Só o texto EM
  BRANCO cai para a `original_question`.

## Learnings

- `FakeChatModel` precisa HERDAR de `BaseChatModel` (mesma razão do
  `DeterministicEmbeddings` com `Embeddings`): os adaptadores declaram o tipo nominal
  e o mypy é a única verificação real das fronteiras. Basta implementar `_generate` e
  `_llm_type` e sobrescrever `with_structured_output` devolvendo um `RunnableLambda`.
  A assinatura do override tem que manter `*, include_raw: bool = False` ou o mypy
  reclama de incompatibilidade.
- Campos de lista no dublê pydantic com default `[]` são copiados por instância —
  verificado, não há vazamento entre testes.
- `TavilySearch.invoke({"query": ...})` devolve `dict` com `results`; cada item tem
  `url`, `content`, `title`, `score`. O import de `langchain_tavily` é LAZY dentro do
  `search()` para a suíte nunca carregar o SDK.
- `with_structured_output` é resolvido UMA vez na construção do adaptador: refazê-lo
  por documento repetiria a montagem da tool schema k vezes por rodada.

## Files / Surfaces

Criados: `rag/service/openai_models.py`, `retrieval.py`, `grader.py`, `rewrite.py`,
`web_search.py`, `generation.py`, `hallucination_check.py`, `tests/test_services.py`.
Editados: `rag/service/__init__.py` (docstring da camada), `tests/fakes.py`
(`FakeChatModel`, `RecordingWebSearchClient`, `StubRepository`).
`pyproject.toml` NÃO mudou: `files` já cobre `rag` e `tests`.

## Errors / Corrections

Nenhuma correção de rota. Sem commit automático (`--auto-commit=false`).

## Ready for Next Run

- Protocols que a task_03 consome, um por nó: `RetrievalService.retrieve(question)`,
  `GraderService.grade(question, chunks) -> list[GradedChunk]`,
  `RewriteService.rewrite(question, original_question) -> str`,
  `WebSearchService.search(question) -> WebSearchResult`,
  `GenerationService.generate(question, chunks) -> str`,
  `HallucinationCheckService.check(answer, chunks) -> Grounding`.
- Helpers prontos para os nós: `grader.relevant_only`, `retrieval.to_hits`,
  `generation.REFUSAL_PHRASE` (base do `refused=true`), `web_search.MAX_WEB_RESULTS`.
- A task_04 monta com `openai_models.create_chat_model` / `create_embeddings` e passa
  `TavilySearchClient(properties.tavily_api_key)` apenas quando
  `properties.web_search_available`.

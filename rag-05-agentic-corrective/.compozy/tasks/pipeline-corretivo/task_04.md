---
status: completed
title: Entrypoints — presenter, CLI ask, composition e API FastAPI
type: backend
complexity: medium
---

# Task 4: Entrypoints — presenter, CLI ask, composition e API FastAPI

## Overview
Fecha a superfície pública do rag-05 (Build Order 5 e 6 do FDD): `composition.py`
liga config → repositório → serviços → grafo; `ask.py` roda o grafo com `stream()`
visível nó a nó; `serve.py` expõe as 4 rotas do contrato compartilhado 1.2.0 com a
matriz de erros da seção 6 (409/422/500/503 como `Problem`). Depois desta task o
projeto é utilizável por humano (CLI) e pelo frontend genérico (API).

<critical>
- ALWAYS READ the PRD, the TechSpec, and their catalogs (`_user_stories.md`, `_tests.md`) before starting
- REFERENCE TECHSPEC for implementation details — do not duplicate here
- FOCUS ON "WHAT" — describe what needs to be accomplished, not how
- MINIMIZE CODE — show code only to illustrate current structure or problem areas
- TESTS REQUIRED — implement every test case assigned in ## Tests
</critical>

<requirements>
- `composition.py` (raiz do projeto, fora de `rag/` — não é camada, precedente ADR-006 do rag-03) MUST ser o ponto de montagem das CLIs (injeção manual): valida config (`CONFIG_MISSING` → 500), instancia serviços reais e devolve o grafo compilado + facade de ingestão; a camada HTTP monta via `rag/api/dependencies.py`.
- `rag/presenter/console.py` MUST imprimir cada nó durante o `stream()` e fechar com resposta, hits e o caminho `steps` (camada presenter não vaza para service/graph).
- `ask.py` MUST aceitar `"pergunta" [--k 4]`, validar como a API (question não vazia, k 1–20), usar `stream()` e sair com exit code 1 e mensagem equivalente ao 409 quando o índice não existe.
- `serve.py` MUST servir exatamente as 4 rotas da 1.2.0 (`POST /ask`, `POST /ingest`, `GET /health`, `GET /capabilities`) — nenhuma rota, campo obrigatório ou status fora do contrato; extras SOMENTE em `Answer.meta` (ADR-005).
- POST /ask MUST devolver: 200 `Answer` com `meta` completo (seção 5 do FDD: `steps` não vazio, `attempts`, `regenerations`, `web_search_used`, `grounded`, `final_question`, `grade_s`/`web_search_s`/`check_s`) e `timings` só com `search_s`, `rewrite_s` (quando houve), `generation_s`; 409 índice ausente; 422 `k` fora de 1–20 ou `question` vazia; 500 `CONFIG_MISSING`; 503 OpenAI indisponível.
- POST /ingest MUST aceitar corpo opcional `{options:{chunk_size,chunk_overlap}}`, devolver `IngestionReport` 200, 422 para overlap >= size ou `pdfs/` vazio.
- GET /health MUST devolver `status="ok"` com índice carregável e `status="degraded"` sem índice, com `project`, `indexed_chunks`, `embedding_model`, `embedding_dimensions`; o 503 previsto no contrato para dependência externa fora do ar MUST ser honrado (divergência média FDD×contrato registrada em `docs/domains/rag/postman/divergencias.md` — o contrato vence).
- GET /capabilities MUST declarar `features: ["ask","ingest"]` e `parameters` (`k` default 4 range 1–20; `chunk_size`/`chunk_overlap` com `applies_to: ["ingest"]`).
- Erros MUST sair no shape `Problem` do contrato, mapeados a partir das exceções do projeto (matriz da seção 6, incluindo `GRAPH_LIMIT` como backstop 500).
- `options` MUST ignorar chaves desconhecidas (regra do contrato).
- MUST manter mypy limpo; testes com grafo/serviços dublês via TestClient, sem rede.
</requirements>

## Subtasks
- [x] 4.1 `composition.py` (raiz) — montagem das CLIs: config validado, serviços reais, grafo compilado, facade de ingestão
- [x] 4.2 `rag/presenter/console_reporter.py` e `json_presenter.py` — stream nó a nó + resumo final; JSON com regra de omissão
- [x] 4.3 `ask.py` — CLI com --k, validação, stream e exit codes
- [x] 4.4 `serve.py` — 4 rotas, modelos de request/response, handler de exceções → Problem
- [x] 4.5 Tradução Answer/meta/timings do estado do grafo para o JSON do contrato (409/422/500/503 inclusos)
- [x] 4.6 /health com sondagem do índice e /capabilities com os parâmetros declarados
- [x] 4.7 Testes da seção ## Tests (TestClient + dublês)

## Implementation Details
Criar: `composition.py` (na RAIZ, fora de `rag/` — "não é camada", precedente
ADR-006 do rag-03), `rag/presenter/console_reporter.py`, `rag/presenter/json_presenter.py`,
`rag/api/{app.py,dependencies.py,descriptor.py,error_handlers.py,schemas.py}`,
`rag/api/routes/{ask.py,ingest.py,meta.py}`, `ask.py`, `serve.py` (magro: publica o
app; variante rag-03 com `uvicorn.run` na porta 8080), `tests/test_api_shapes.py`,
`tests/test_cli.py`. Consome o grafo da task_03, os serviços da task_02 e tudo da
task_01.

Convenções dos irmãos (exploração prévia — seguir o layout `rag/api/` do rag-04, via
`git show origin/feat/rag-04-multimodal-docs:rag-04-multimodal-docs/rag/api/<arquivo>`):
- `app.py`: fábrica `create_app()` com `CONTRACT_VERSION = "1.2.0"`, CORS por regex de
  origens locais, `error_handlers.register(app)` e routers incluídos por módulo.
- `error_handlers.py`: `_MAPPING` ordenado do específico ao genérico com `isinstance`;
  fallback 500 `UNMAPPED`. ATENÇÃO: os CÓDIGOS deste projeto vêm do FDD (seção 6):
  `CONFIG_MISSING` (500), `SERVICE_UNAVAILABLE` (503), `GRAPH_LIMIT` (500) — o FDD
  vence onde divergir do irmão (que usa `INVALID_CONFIGURATION`).
- `schemas.py`: pydantic MÍNIMO — `question: str` sem `min_length` e `options: dict`
  livre, porque o 422 do pydantic tem formato próprio e quebraria o `Problem`;
  validação semântica via exceções do projeto (pergunta vazia → 
  `InvalidParameterException` na rota; k por `read_int` — chave ausente = default,
  tipo errado = 422, `bool` recusado explicitamente; faixa 1–20 no construtor do
  serviço). `/ingest` com corpo OPCIONAL (`body: IngestRequest | None = None`).
- `dependencies.py`: `Annotated[..., Depends(...)]` + caches de escopo de processo em
  dicts de módulo; `provide_healthy_properties` para o 503 do /health (contrato prevê
  503 — divergência média registrada pelo dd-postman: implementar conforme contrato).
- Sem modelo pydantic de RESPONSE: rotas devolvem `-> dict` do `JsonPresenter`; regra
  dura do presenter: opcional ausente é OMITIDO, nunca `null`; `timings` com 3 casas;
  `meta` é o lugar dos extras do grafo (precedente rag-02/rag-03).
- `ConsoleReporter`: único componente que escreve; stdout = resultado, stderr =
  diagnóstico; no rag-05 ele também implementa a porta de log dos `steps` no stream.
- Entrypoints: docstring de módulo com exemplos literais de linha de comando,
  `parse_args()` isolada com defaults interpolados do config, `main() -> int`, e
  `if __name__ == "__main__": sys.exit(main())` como ÚNICO `sys.exit` do projeto;
  exit 1 só para `RagException` (erro previsto com receita); resto sobe com traceback.
- `test_contract.py` do rag-04 como precedente: teste que faz `yaml.safe_load` do
  contrato e crava os `required` — protege contra regressão do shape.

A coleção Postman oficial (`docs/domains/rag/postman/pipeline-corretivo.postman_collection.json`)
é o teste executável desta superfície: os asserts dela definem o que o /ask 200 precisa
carregar (refused=false, hits não vazio, meta.steps não vazio, timings numéricos).

### Relevant Files
- `.compozy/tasks/pipeline-corretivo/_techspec.md` — seções 5 (contratos), 6 (matriz de erros), 7 (observabilidade)
- `../docs/contracts/rag-api.yaml` — contrato 1.2.0: shapes de AskRequest, Answer, Problem, IngestionReport, Health, Capabilities
- `docs/domains/rag/postman/pipeline-corretivo.postman_collection.json` — cenários e asserts oficiais
- `docs/domains/rag/diagrams/mermaid/pipeline-corretivo-sequence.md` — sequência oficial do /ask
- `../rag-03-hybrid-rerank/serve.py` — padrão de rotas/Problem do irmão mais próximo (o rag-04 não expõe serve.py na raiz)

### Dependent Files
- `docs/domains/rag/features/pipeline-corretivo-fdd.md` — critérios 5, 6, 7 validados sobre esta superfície no Passo 7 do dd-feature
- `../frontend/` — consumidor genérico do contrato (não alterar)

### Related ADRs
- [ADR-005: API HTTP do contrato compartilhado mantida](docs/adrs/generated/RAG/ADR-005-api-http-do-contrato-compartilhado-mantida.md) — esta task materializa o ADR
- [ADR-003: LangSmith cloud para tracing do grafo](docs/adrs/generated/RAG/ADR-003-langsmith-cloud-para-tracing-do-grafo.md) — tracing ligado por env na composition, sem código condicional espalhado

## Deliverables
- CLI `ask.py` com stream visível e presenter; `serve.py` com as 4 rotas e Problem
- `composition.py` como ponto único de montagem
- Every test case assigned in `## Tests` implemented and passing **(REQUIRED)**

## Tests

Sem `_tests.md` neste workflow — casos inline (TestClient com grafo/serviços dublês, sem rede):

- [x] /ask 200 shape completo: `meta` com `steps` não vazio, `attempts`, `regenerations`, `web_search_used`, `grounded`, `final_question` e `grade_s`/`check_s`; `timings` APENAS com chaves do contrato (`search_s`, `generation_s`, `rewrite_s` opcional); `hits` com `source`/`page`/`distance`/`excerpt`
- [x] /ask sem índice → 409 Problem com instrução de rodar a ingestão
- [x] /ask com `k=99` → 422 Problem; com `k=0` → 422; com `question` vazia → 422 (validação antes do grafo: dublês não podem ter sido chamados)
- [x] /ask com exceção de indisponibilidade OpenAI no dublê → 503 Problem `SERVICE_UNAVAILABLE`
- [x] /ask com `options` contendo chave desconhecida → ignorada, 200 normal
- [x] /ingest 200 → IngestionReport completo; overlap >= chunk_size → 422; `pdfs/` vazio → 422
- [x] /health com índice dublê carregável → `status="ok"` + 4 campos; sem índice → `status="degraded"`
- [x] /capabilities → `features` exatos e `parameters` com `k` (default 4, 1–20) e chunking com `applies_to: ["ingest"]`
- [x] CLI `ask.py` sem índice (dublê) → exit code 1 e mensagem equivalente ao 409; `--k 99` → erro de validação e exit 1
- [x] Recusa ponta a ponta com dublês (zero documentos, web indisponível) → 200 com `refused=true`, `grounded=false`, sem `citations`

## Success Criteria
- Every assigned test case implemented and passing
- `.venv/bin/python -m mypy` sem erro (fecha o critério 1 do FDD)
- Superfície pronta para a coleção Postman rodar verde com serviço real (critério 7 — execução real fica no Passo 7 do dd-feature)
- Resposta é superconjunto estrito da 1.2.0: nenhum consumidor existente quebra

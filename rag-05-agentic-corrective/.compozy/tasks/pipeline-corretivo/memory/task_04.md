# Task Memory: task_04.md

Keep only task-local execution context here. Do not duplicate facts that are obvious from the repository, task file, PRD documents, or git history.

## Objective Snapshot

Fechar a superfície pública: `composition.py` (raiz), `rag/presenter/`,
`rag/api/` com as 4 rotas da 1.2.0, `ask.py` com `stream()`, `serve.py` e a
migração do `ingest.py` para a montagem central. CONCLUÍDA: 111 testes verdes
(25 novos), mypy limpo em 55 arquivos.

## Important Decisions

- **`composition.py` na RAIZ, não em `rag/`.** O `_techspec.md` (Build Order 5)
  escreve `rag/composition.py`; o task file exige a raiz, citando o precedente
  ADR-006 do rag-03 ("não é camada"). Venceu o task file: a menção do techspec
  está na coluna "componentes prováveis", e pôr o composition root dentro do
  pacote faria `rag/` depender da escolha de implementação concreta.
- **`console_reporter.py`, não `console.py`.** Mesma divergência, mesma
  resolução: a seção 3 do FDD diz `presenter/ConsoleReporter`, o task file
  nomeia o arquivo. Nome do arquivo segue o irmão rag-04.
- **`Problem.code` OMITIDO em 409 e 422.** A matriz do `exceptions.py` (e a
  seção 6 do FDD) só nomeia código para `CONFIG_MISSING`, `GRAPH_LIMIT` e
  `SERVICE_UNAVAILABLE`. O rag-04 inventa `EMPTY_INDEX`/`INVALID_PARAMETER`;
  aqui não, para não criar vocabulário que nenhum documento define.
- **`/health` 503 = diretório do índice ilegível.** Não há container nem porta
  neste projeto (ADR-002), então "dependência externa fora do ar" é o disco:
  `provide_healthy_properties` tenta listar `index_dir` e traduz `OSError` em
  503. Índice AUSENTE continua sendo 200 `degraded` — receitas diferentes.
- **A rota `/ask` recebe um CONSTRUTOR de grafo, não o grafo pronto**
  (`GraphBuilder = Callable[[RetrievalService], QueryGraph]`). É o que permite
  validar `k` (422) e o índice (409) ANTES de o grafo existir, e é a costura que
  a suíte substitui para rodar o `StateGraph` compilado com dublês.
- **Ordem da CLI espelha a da rota**: `build_graph` (valida `k`) vem ANTES de
  `require_index()`. Divergir faria `--k 99` sem índice reportar o erro errado.
- **Repositório em cache de PROCESSO compartilhado entre `/ask` e `/ingest`**:
  é a mesma instância que o `rebuild()` atualiza, então a consulta seguinte
  enxerga o índice novo sem reiniciar o servidor.

## Learnings

- **`app.routes` não serve para cravar as rotas nesta versão do FastAPI
  (0.141.1)**: os routers incluídos aparecem como `_IncludedRouter` com `path`
  e `methods` em `None`, e o `set` sai vazio — teste passando por engano ao
  contrário. O que funciona é ler `app.openapi()["paths"]`, que é também o que o
  consumidor enxerga.
- `JsonPresenter` arredonda por SUFIXO `_s`, e não por lista de nomes: os tempos
  estão repartidos entre `timings` e `meta`, e uma lista fixa esqueceria o
  próximo estágio.
- O dublê `FakeCorpusReader` com `pages=[]` já produz `files() == []`, então o
  caso "pdfs/ vazio" não precisa de parâmetro extra.

## Files / Surfaces

- Criados: `composition.py`, `serve.py`, `ask.py`, `rag/presenter/{__init__,
  console_reporter,json_presenter}.py`, `rag/api/{__init__,app,dependencies,
  descriptor,error_handlers,schemas}.py`, `rag/api/routes/{__init__,ask,ingest,
  meta}.py`, `tests/{test_api_shapes,test_cli,test_contract}.py`.
- Alterados: `ingest.py` (usa `build_ingestion` + `ConsoleReporter`; o
  `build_facade`/`print_report` provisórios sumiram), `pyproject.toml`
  (`files` += composition/ask/serve), `tests/fakes.py` (+`StubIndex`;
  `montar_grafo` aceita `RetrievalService`).

## Errors / Corrections

- Primeira versão do teste "sem índice" exigia que o grafo NÃO fosse montado —
  contradizia a ordem k-antes-de-índice herdada da rota. Corrigido o teste, não
  a ordem: o que precisa ser provado é que nenhuma BUSCA aconteceu.

## Ready for Next Run

- Passo 7 do dd-feature: ingestão real (`ingest.py`), critérios 4, 5, 6 e 8 da
  seção 9 do FDD e a coleção Postman via newman contra o serviço local
  (`.venv/bin/python serve.py`, porta 8080).
- `TAVILY_API_KEY` ainda ausente: o critério 6 valida o caminho DEGRADADO.

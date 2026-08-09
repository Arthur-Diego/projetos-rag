---
status: completed
title: Fundamentos do pacote + repositório FAISS + ingestão
type: backend
complexity: medium
---

# Task 1: Fundamentos do pacote + repositório FAISS + ingestão

## Overview
Entrega a fundação do rag-05 (Build Order 1 e 2 do FDD): pacote `rag/` com config,
exceções e modelos de domínio, mais a primeira fatia vertical executável — repositório
FAISS persistido em `data/faiss/` (ADR-002), facade de ingestão e entrypoint
`ingest.py` sobre o corpus em `pdfs/`. Tudo que as tasks seguintes consomem
(modelos, exceções, índice) nasce aqui.

<critical>
- ALWAYS READ the PRD, the TechSpec, and their catalogs (`_user_stories.md`, `_tests.md`) before starting
- REFERENCE TECHSPEC for implementation details — do not duplicate here
- FOCUS ON "WHAT" — describe what needs to be accomplished, not how
- MINIMIZE CODE — show code only to illustrate current structure or problem areas
- TESTS REQUIRED — implement every test case assigned in ## Tests
</critical>

<requirements>
- MUST criar o pacote `rag/` com `config.py`, `exceptions.py`, `domain/models.py`, seguindo a arquitetura em camadas do workspace (`../docs/guidelines/arquitetura-em-camadas.md`).
- `config.py` MUST ler `.env` (OpenAI, LangSmith, Tavily opcional) e expor os tetos do ADR-004 (`max_attempts=2`, `max_regeneration_attempts=2`), chunking default (chunk_size=1000, chunk_overlap=150), k default 4 (1 a 20) e timeout de 60s por chamada LLM.
- `OPENAI_API_KEY` ausente MUST virar exceção de configuração (`CONFIG_MISSING`) detectável na montagem; `TAVILY_API_KEY` e LangSmith ausentes NUNCA são erro.
- `domain/models.py` MUST modelar Answer, Hit, Timings, IngestionReport e o shape de `Answer.meta` conforme as seções 4 e 5 do FDD, superconjunto estrito do contrato 1.2.0 (`../docs/contracts/rag-api.yaml`).
- Repositório FAISS MUST persistir com `save_local`/`load_local` em `data/faiss/` (flag `allow_dangerous_deserialization=True` comentada na única linha que a usa — risco 4 do FDD) e sinalizar índice ausente com exceção própria (vira 409 na API).
- Ingestão MUST ser `facade/ingestion.py` (ADR-001: facade permanece na ingestão): PyPDFLoader sobre `pdfs/` → RecursiveCharacterTextSplitter → embeddings → índice FAISS reconstruído (substitui o anterior) → `IngestionReport` com `pages`, `chunks`, `chunk_size`, `chunk_overlap`, `previous_chunks`, `seconds`.
- MUST validar: `pdfs/` vazio e `chunk_overlap >= chunk_size` são exceções de validação (viram 422 na API); mensagens com instrução de correção.
- `ingest.py` MUST ingerir e imprimir o relatório; erro de validação sai com mensagem e exit code 1.
- MUST criar `requirements.txt` pinado exatamente pela tabela da seção 8 do FDD (fonte: `docs/guidelines/README.md`), `.env.example` com as três chaves + variáveis LangSmith, e `pyproject.toml` com mypy e pytest configurados.
- MUST copiar o corpus de estudo (PDFs do rag-01, deliberadamente incompleto) para `pdfs/`.
- MUST criar o esqueleto de testes no padrão do rag-04: `tests/__init__.py` (sem ele o mypy recusa a suíte), `tests/conftest.py` com a fixture autouse `sem_dotenv` (monkeypatch em `rag.config.load_dotenv` — evita que um `pytest` sem argumento leia o `.env` real e gaste dinheiro; incidente documentado no rag-04) e `tests/fakes.py` para dublês escritos à mão.
- `mypy` MUST passar limpo no pacote criado.
</requirements>

## Subtasks
- [x] 1.1 Estrutura do pacote `rag/` + `pyproject.toml` (mypy estrito, pytest) + `requirements.txt` pinado + `.env.example` + venv funcional
- [x] 1.2 `config.py` com env, tetos do ADR-004, chunking, k, timeout e validação de configuração
- [x] 1.3 `exceptions.py` com a hierarquia que a matriz de erros da seção 6 do FDD exige (índice ausente, validação, config ausente, serviço indisponível, limite do grafo)
- [x] 1.4 `domain/models.py` com Answer/Hit/Timings/IngestionReport/meta
- [x] 1.5 `repository/faiss_adapter.py` com save/load/busca k com distâncias e exceção de índice ausente
- [x] 1.6 `facade/ingestion.py` com o fluxo PyPDFLoader → split → embeddings → FAISS + validações
- [x] 1.7 `ingest.py` (CLI) com relatório impresso e exit codes
- [x] 1.8 Corpus de estudo em `pdfs/` (reaproveitado do rag-01)
- [x] 1.9 Testes da seção ## Tests com dublês de embeddings (sem API paga)

## Implementation Details
Criar (raiz do projeto `rag-05-agentic-corrective/`):
`rag/__init__.py`, `rag/config.py`, `rag/exceptions.py`, `rag/domain/models.py`,
`rag/repository/faiss_adapter.py`, `rag/facade/ingestion.py`, `ingest.py`,
`requirements.txt`, `.env.example`, `pyproject.toml`, `pdfs/*.pdf`,
`tests/test_config.py`, `tests/test_ingestion.py`, `tests/test_repository.py`.

Padrões: seguir o TechSpec (seções 4, 5, 6, 8) e as convenções dos irmãos, levantadas
em exploração prévia:

- **Acesso ao rag-04 (referência principal)**: o código NÃO está no working tree —
  leia via `git show origin/feat/rag-04-multimodal-docs:rag-04-multimodal-docs/rag/config.py`
  (idem para exceptions.py, pyproject.toml, tests/conftest.py, tests/fakes.py).
  O rag-03 está checked out normalmente.
- **Config**: `@dataclass(frozen=True) RagProperties` + função `load(**overrides)` que
  lê `.env` com caminho FIXO (`ROOT / ".env"`; sem caminho o dotenv sobe a árvore e
  pega o `.env` do vizinho); constantes `Final` no topo (`DEFAULT_K=4`, `MIN_K=1`,
  `MAX_K=20`); validação em `__post_init__` ("um RagProperties que existe é válido");
  overrides explícitos vencem o ambiente (é o que os testes usam). Parâmetro por
  requisição (k) NÃO vira campo — só o default mora aqui.
- **Exceptions**: hierarquia plana sob `RagException`; reusar os nomes dos irmãos
  (`InvalidConfigurationException` 500, `InvalidParameterException` 422,
  `ServiceUnavailableException` 503, `EmptyCorpusException` 422, `EmptyIndexException`
  409) + a nova exceção do teto do grafo (500 `GRAPH_LIMIT`). Mensagem: primeira linha
  o quê, linhas seguintes indentadas com 7 espaços com a receita de correção.
- **Domain models**: `NamedTuple`, camada folha sem imports do projeto nem do
  LangChain; `hits` como tupla; `timings` é `dict[str, float]` com sufixo `_s`;
  objeto interno da busca (distância) separado do que sobe ao cliente.
- **pyproject.toml**: modelo do rag-04 — `[tool.mypy]` com `files` listando pacote,
  tests e entrypoints (roda SEM argumento), `disallow_untyped_defs=true`,
  `ignore_missing_imports=true`; `[tool.pytest.ini_options]` com `testpaths` e `-q`.
- **requirements.txt**: pins `==` exatos, cabeçalho padrão SEM acentos, um comentário
  por bloco justificando a versão e avisando o que NÃO instalar.
- **Idioma**: código em inglês, mensagens/docs em português; docstring de módulo longa
  registrando o porquê e o erro que a decisão evita, citando ADR por número.

### Relevant Files
- `.compozy/tasks/pipeline-corretivo/_techspec.md` — FDD oficial (seções 4, 5, 6, 8, 11)
- `docs/domains/rag/hld.md` — arquitetura do domínio
- `docs/guidelines/README.md` — stack pinada (versões exatas do requirements)
- `../docs/guidelines/python-development-guidelines.md` — convenções Python do workspace
- `../docs/guidelines/arquitetura-em-camadas.md` — camadas e dependências permitidas
- `../docs/contracts/rag-api.yaml` — contrato 1.2.0 no working tree (a 1.3.0 vive só na branch do rag-04; este projeto alveja a 1.2.0)
- `../rag-01-fundamentos-pdf/pdfs/` — corpus de estudo a reaproveitar
- `../rag-03-hybrid-rerank/rag/{config.py,exceptions.py,domain/models.py}` — precedente checked out
- `origin/feat/rag-04-multimodal-docs:rag-04-multimodal-docs/{rag/config.py,rag/exceptions.py,pyproject.toml,tests/conftest.py,tests/fakes.py}` — referência principal, via `git show`

### Dependent Files
- `rag/service/*` (task_02) — consome config, exceptions e models
- `rag/graph/*` (task_03) — consome models e o repositório via serviço de retrieval
- `serve.py`, `ask.py`, `rag/composition.py` (task_04) — consomem tudo daqui

### Related ADRs
- [ADR-002: FAISS in-process persistido](docs/adrs/generated/RAG/ADR-002-faiss-in-process-persistido.md) — persistência em `data/faiss/`, embeddings pagos uma vez
- [ADR-004: Tetos explícitos de ciclo no estado](docs/adrs/generated/RAG/ADR-004-tetos-explicitos-de-ciclo-no-estado.md) — tetos nascem em `config.py`
- [ADR-001: graph substitui facade na consulta](docs/adrs/generated/RAG/ADR-001-graph-substitui-facade-na-consulta.md) — ingestão MANTÉM facade

## Deliverables
- Pacote `rag/` fundacional + repositório FAISS + ingestão completa executável via `ingest.py`
- `requirements.txt`, `.env.example`, `pyproject.toml`, corpus em `pdfs/`
- `mypy` limpo no que foi criado
- Every test case assigned in `## Tests` implemented and passing **(REQUIRED)**

## Tests

Sem `_tests.md` neste workflow — casos inline (dublês, sem chamadas pagas):

- [x] `chunk_overlap >= chunk_size` na ingestão → exceção de validação com mensagem instrutiva (nunca índice corrompido)
- [x] `pdfs/` vazio → exceção de validação com instrução de adicionar PDFs
- [x] Ingestão com loader e embeddings dublês → `IngestionReport` com `pages`, `chunks > 0`, `chunk_size`, `chunk_overlap`, `previous_chunks`, `seconds`; reingestão reporta `previous_chunks` da rodada anterior
- [x] Repositório FAISS com embeddings dublê determinístico: round-trip `save_local`/`load_local` em diretório temporário preserva a busca; busca devolve até k documentos com `source`, `page`, `distance`
- [x] Carregar índice de diretório inexistente → exceção de índice ausente (a que vira 409)
- [x] Config sem `OPENAI_API_KEY` → exceção `CONFIG_MISSING`; sem `TAVILY_API_KEY` → objeto de config válido com web search marcado indisponível
- [x] Tetos default do config: `max_attempts == 2` e `max_regeneration_attempts == 2` (invariante do ADR-004)

## Success Criteria
- Every assigned test case implemented and passing
- `.venv/bin/python -m mypy` sem erro (critério 1 do FDD, parcial)
- `ingest.py` executável de ponta a ponta (com chave real cria `data/faiss/` — validação real fica no Passo 7 do dd-feature)
- Nenhum teste depende de rede, chave ou LangSmith

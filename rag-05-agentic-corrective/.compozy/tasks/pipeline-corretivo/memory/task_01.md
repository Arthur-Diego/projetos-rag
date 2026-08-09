# Task Memory: task_01.md

Keep only task-local execution context here. Do not duplicate facts that are obvious from the repository, task file, PRD documents, or git history.

## Objective Snapshot

Build Order 1 e 2 do FDD: pacote `rag/` (config, exceptions, domain), repositório FAISS
persistido, ingestão via facade e `ingest.py`. Concluída; `mypy` limpo e 35 testes verdes.

## Important Decisions

- Dois arquivos além da lista de "Implementation Details" da task: `rag/repository/
  corpus_reader.py` (PyPDFLoader) e `rag/service/chunking.py` (splitter). O FDD exige os
  dois componentes e a guideline de camadas proíbe LangChain dentro da facade; ambos
  espelham o rag-03 (`document_reader.py` / `chunking_service.py`).
- Conflito resolvido: a task diz "`timings` é `dict[str, float]`", o FDD §5 modela um
  objeto por estágio. Vale o FDD (escada de precedência) — `Timings` NamedTuple com
  `as_dict()` produzindo o dict `_s`. Idem para `meta`.
- Validação de chunking mora no construtor do `ChunkingService`, não na facade: um
  serviço que existe é utilizável, e a recusa acontece antes de o corpus ser lido.
- Ordem da ingestão DIVERGE dos projetos 1 a 3 (lá a coleção era apagada antes de ler).
  Com `save_local` não há passo destrutivo separado: `rebuild` é o último passo, então
  falha no meio preserva o índice anterior. Os dois testes de preservação afirmam isso.
- `k` não virou campo de `RagProperties` (é parâmetro de requisição); só o default, como
  constante de módulo. Tetos do ADR-004 SÃO campos: são do processo, não do cliente.

## Learnings

- `.venv` criado do zero neste run; a instalação da stack inteira leva alguns minutos e
  vale rodar em background.
- `existing_count()` precisou de `int(...)` explícito: `faiss.index.ntotal` é `Any` e o
  `warn_return_any` do mypy reprova.

## Files / Surfaces

Criados: `requirements.txt`, `.env.example`, `pyproject.toml`, `ingest.py`,
`rag/{__init__,config,exceptions}.py`, `rag/domain/models.py`,
`rag/repository/{corpus_reader,faiss_adapter}.py`, `rag/service/chunking.py`,
`rag/facade/ingestion.py`, `tests/{__init__,conftest,fakes,test_config,test_ingestion,test_repository}.py`,
`pdfs/` (corpus do rag-01, ignorado pelo git; só `.gitkeep` é versionado).

## Errors / Corrections

- Primeira versão do dublê de embeddings não herdava de `Embeddings`: 5 testes do
  repositório quebraram com `TypeError: not callable`. Corrigido e documentado no dublê.

## Ready for Next Run

- Ingestão real (`python ingest.py`, gasta embeddings) NÃO foi executada: é o critério 4
  do FDD e pertence ao Passo 7 do dd-feature. O caminho todo até a chamada paga está
  verificado (274 páginas, 617 chunks).
- Nenhum commit criado (`--auto-commit=false`): diff pronto para revisão manual.

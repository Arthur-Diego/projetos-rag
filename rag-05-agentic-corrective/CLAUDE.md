# rag-05-agentic-corrective

Projeto 5 da trilha de estudo de RAG: **RAG agêntico corretivo** — grafos de estado com
ciclos via **LangGraph** e o padrão **CRAG** (Corrective RAG): o sistema julga a própria
busca e se corrige. Nos projetos 1–4 o pipeline é uma linha reta (busca → responde) e,
se a busca traz lixo, o LLM responde com base em lixo. Aqui o fluxo ganha ciclos:
retrieve → grade → (generate | rewrite → retrieve de novo | web search de fallback via
Tavily) → checagem de alucinação.

O guia da trilha inteira está em `../README.md`, seção "Projeto 5". Base conceitual:
[Corrective RAG (2024)](https://arxiv.org/abs/2401.15884).

> **Estado: primeira feature implementada e validada (dd-feature, 09/08/2026).**
> Feature `pipeline-corretivo` completa: grafo LangGraph com os dois ciclos limitados,
> FAISS persistido, CLI com `stream()` e API do contrato 1.2.0. FDD em
> `docs/domains/rag/features/pipeline-corretivo-fdd.md`; evidências da validação real
> em `docs/domains/rag/features/pipeline-corretivo-validacao.md`. Pendente:
> `TAVILY_API_KEY` para o caminho ideal do fallback web (hoje degrada honestamente).

## Documentação

Todo o contexto deste projeto vive em `docs/`. Não há contexto em `contexts/`,
`.agents/contexts/` ou `rules/`.

- Gitflow: `docs/gitflow.md` (obrigatório antes de qualquer commit)
- Configuração do fluxo DD: `docs/dd.md` (sem Trello e sem `docs/prd.md` — ver lá o porquê)
- Guidelines (workspace, seguir sempre):
  `../docs/guidelines/python-development-guidelines.md` e
  `../docs/guidelines/arquitetura-em-camadas.md` — **a seção 5.1 é sobre este projeto**:
  `facade/` vira `graph/`, o `StateGraph` é a orquestração. Stack fixada e escopo de
  testes em `docs/guidelines/README.md`.
- Domínios: `docs/domains/rag/hld.md` (ler antes de mexer no domínio)
- FDDs: `docs/domains/rag/features/` (fonte de verdade de comportamento)
- Diagramas: `docs/domains/rag/diagrams/{mermaid,c4}/`
- Coleções HTTP: `docs/domains/rag/postman/`
- ADRs: `docs/adrs/generated/RAG/` (não contrariar sem novo ADR)
- Pesquisas: `docs/research/`
- Runbooks: `docs/operations/`
- Relatórios de análise: `docs/agents/`
- Contrato HTTP: `../docs/contracts/rag-api.yaml`
- Projetos anteriores, para comparação: `../rag-01-fundamentos-pdf/` a
  `../rag-04-multimodal-docs/`
- Fluxo de trabalho: use `/dd` como porta de entrada

Os ADRs dos projetos anteriores são **precedente conceitual, não vínculo**: valem para
aqueles diretórios. Decisão herdada precisa de ADR próprio aqui.

### ADRs deste projeto

| ADR | Decisão |
|---|---|
| 001 | `graph/` substitui `facade/` na consulta: o StateGraph é a orquestração (seção 5.1 da guideline); ingestão mantém facade |
| 002 | FAISS in-process persistido em `data/faiss/` via save_local/load_local: embeddings pagos uma vez por corpus |
| 003 | LangSmith (cloud) como tracing do grafo; `steps` no estado continua como trilha barata |
| 004 | Tetos explícitos por ciclo no estado: `attempts <= 2` (reescrita) e `regeneration_attempts <= 2` (regeneração) |
| 005 | API HTTP mantida servindo o contrato compartilhado; campos novos só por evolução aditiva, reconciliando com a 1.3.0 do rag-04 |

## Setup

Stack confirmada em 08/08/2026 — tabela completa em `docs/guidelines/README.md`.
Resumo: venv + LangChain/LangGraph pinados pelo guia, FAISS in-process (`faiss-cpu`,
sem container e sem porta), `langchain-tavily` para a busca web de fallback, FastAPI
servindo o contrato compartilhado. Sem dependências nativas via apt.

O `.env` deste projeto tem **três** chaves (modelo em `.env.example`):
`OPENAI_API_KEY`, `TAVILY_API_KEY` (gratuita em <https://tavily.com>) e
`LANGSMITH_API_KEY` (+ `LANGSMITH_TRACING=true`) para o tracing do grafo na nuvem.

## Rodar

Sempre dentro do venv (`python3 -m venv .venv && source .venv/bin/activate &&
pip install -r requirements.txt`):

```bash
.venv/bin/python ingest.py                          # ingere pdfs/ -> data/faiss/
.venv/bin/python ask.py "Quem é o professor de Poções?" [--k 4]   # stream() nó a nó
.venv/bin/python serve.py                           # API na 127.0.0.1:8080
.venv/bin/python -m mypy && .venv/bin/python -m pytest             # qualidade
```

Se a 8080 estiver ocupada: `.venv/bin/python -m uvicorn serve:app --port 8081`.
Coleção Postman em `docs/domains/rag/postman/` (newman; o cenário 409 exige
`data/faiss/` ausente).

## Notas de ambiente

O que já se sabe do guia e dos projetos anteriores:

- Python 3.12.3. **Não existe `pip` no sistema** (nem binário, nem `python3 -m pip`) — ele
  só aparece dentro do venv: `python3 -m venv .venv && source .venv/bin/activate`.
- FAISS é **in-process**: este projeto não ocupa porta nem depende de Docker para o
  vector store. Portas já ocupadas pelos vizinhos, se algum container deles estiver de
  pé: 8000 (Chroma do Projeto 1), 8001 (Chroma do Projeto 2), 6333 (Qdrant do Projeto 2),
  9200 (Elasticsearch do Projeto 3), 8002 (Chroma do Projeto 4).
- **Ciclo sem condição de saída consome créditos em loop** (erro nº 7 do guia): o limite
  de `attempts` no estado do grafo não é detalhe, é a proteção da conta.
- O guia recomenda fortemente visualizar o grafo percorrido (LangSmith / `langgraph dev`)
  — "ver o grafo com os ciclos ensina mais que qualquer `print`".
- `pdfs/` guarda os PDFs de entrada; `.env` nunca é commitado — use `.env.example`.

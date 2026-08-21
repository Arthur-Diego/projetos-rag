# rag-06-router-sql-multifonte

Projeto 6 da trilha de estudo de RAG: **Roteador multi-fonte + Text-to-SQL**. Um
assistente real precisa decidir onde está a resposta antes de buscá-la: num documento
(conceito, política, "como funciona"), num banco de dados (número, contagem, agregação —
"quantos pedidos cancelados em março?") ou na web (atualidade, fora do domínio). Nos
projetos 1–5 a resposta sempre vinha do vector store; aqui o fluxo começa por um
**roteador LLM** que classifica a pergunta e despacha para a fonte certa, com
**Text-to-SQL autocorretivo** para o caminho de banco.

O guia da trilha inteira está em `../README.md`, seção "Projeto 6".

> **Estado: primeira feature implementada e verificada offline (dd-feature, 21/08/2026).**
> Feature `roteador-multi-fonte` completa: grafo LangGraph (route → despachar →
> {documentos pgvector | banco Text-to-SQL | web Tavily} → synthesize), guarda SQL
> SELECT-only + allowlist com teto de autocorreção, API do contrato 1.3.0 (rota/fonte/SQL
> em `Answer.meta`). FDD em `docs/domains/rag/features/roteador-multi-fonte-fdd.md`.
> mypy limpo e 29 testes passando; `seed.py` gera o banco fictício (18 cancelados em
> março). Pendente: validação PAGA ponta a ponta (LLM real classificando + pgvector +
> Tavily) exige `OPENAI_API_KEY`/`TAVILY_API_KEY` e o Postgres de pé.

## Documentação

Todo o contexto deste projeto vive em `docs/`. Não há contexto em `contexts/`,
`.agents/contexts/` ou `rules/`.

- Gitflow: `docs/gitflow.md` (obrigatório antes de qualquer commit)
- Configuração do fluxo DD: `docs/dd.md` (sem Trello e sem `docs/prd.md` — ver lá o porquê)
- Guidelines (workspace, seguir sempre):
  `../docs/guidelines/python-development-guidelines.md` e
  `../docs/guidelines/arquitetura-em-camadas.md` — **a seção 5.1 fala deste projeto**:
  o roteador é um nó de grafo, não uma facade; a extensão é `SqlRepository` +
  `RouterService` (seção 5, linha do Projeto 6). Stack fixada e escopo de testes em
  `docs/guidelines/README.md`.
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
  `../rag-05-agentic-corrective/`
- Fluxo de trabalho: use `/dd` como porta de entrada

Os ADRs dos projetos anteriores são **precedente conceitual, não vínculo**: valem para
aqueles diretórios. Decisão herdada precisa de ADR próprio aqui.

### ADRs deste projeto

| ADR | Decisão |
|---|---|
| 001 | O roteador é um nó de grafo LangGraph (`route` + aresta `despachar`), não facade; ingestão mantém facade |
| 002 | pgvector (Postgres, container) para o caminho documentos; SQLite embarcado para o caminho banco (Text-to-SQL) |
| 003 | Text-to-SQL com guarda determinística (só SELECT + allowlist de tabelas) e teto `sql_attempts <= 2` no serviço, não ciclo no grafo |
| 004 | Rota única por pergunta no MVP; rota híbrida (Send paralelo) como evolução aditiva futura |
| 005 | LangSmith (cloud) para tracing do grafo + trilha `steps` no estado como observabilidade mínima |
| 006 | API HTTP servindo o contrato compartilhado; rota escolhida e fonte citada por evolução aditiva |

## Setup

Stack confirmada em 20/08/2026 — tabela completa em `docs/guidelines/README.md`.
Resumo: venv + LangChain/LangGraph pinados pelo guia, **pgvector** sobre Postgres em
container (`docker compose up -d postgres`) para o caminho documentos, **SQLite**
embarcado (`data/vendas.db`) para o caminho banco, `langchain-tavily` para o caminho web,
FastAPI servindo o contrato compartilhado.

O `.env` deste projeto tem **três** chaves (modelo em `.env.example`):
`OPENAI_API_KEY`, `TAVILY_API_KEY` (gratuita em <https://tavily.com>) e
`LANGSMITH_API_KEY` (+ `LANGSMITH_TRACING=true`) para o tracing do grafo na nuvem.

## Rodar

Sempre dentro do venv (`python3 -m venv .venv && source .venv/bin/activate &&
pip install -r requirements.txt`):

```bash
docker compose up -d postgres                       # caminho documentos (pgvector)
.venv/bin/python seed.py                            # cria data/vendas.db (caminho banco)
.venv/bin/python ingest.py                          # indexa corpus/ -> pgvector
.venv/bin/python ask.py "Qual a política de cancelamento?"        # rota documentos
.venv/bin/python ask.py "Quantos pedidos foram cancelados em março?"  # rota banco
.venv/bin/python ask.py "Qual a cotação do dólar hoje?"           # rota web
.venv/bin/python serve.py                           # API na 127.0.0.1:8081
.venv/bin/python -m mypy && .venv/bin/python -m pytest            # qualidade
```

A API sobe na **8081** (a 8080 costuma estar ocupada por um processo Java local; não
matar). Coleção Postman em `docs/domains/rag/postman/` (newman). Sem `TAVILY_API_KEY` o
caminho web degrada honestamente (recusa, nunca inventa).

## Notas de ambiente

O que já se sabe do guia e dos projetos anteriores:

- Python 3.12.3. **Não existe `pip` no sistema** (nem binário, nem `python3 -m pip`) — ele
  só aparece dentro do venv: `python3 -m venv .venv && source .venv/bin/activate`.
- **Text-to-SQL executa SQL gerado por LLM** (erro de segurança do guia): a garantia real
  em produção é usuário read-only no banco; aqui, banco de estudo com dados fictícios.
- Portas já ocupadas pelos vizinhos, se algum container deles estiver de pé: 8000/8001
  (Chroma dos Projetos 1/2), 6333 (Qdrant do Projeto 2), 9200 (Elasticsearch do
  Projeto 3), 8002 (Chroma do Projeto 4). A 8080 costuma estar ocupada por um processo
  Java local — validar a API na **8081** e não matar o processo Java.
- `corpus/` guarda os documentos de política e o seed do banco; `.env` nunca é
  commitado — use `.env.example`.

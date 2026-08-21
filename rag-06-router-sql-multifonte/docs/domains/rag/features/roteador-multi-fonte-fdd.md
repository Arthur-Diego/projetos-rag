### FDD: Roteador multi-fonte

Versão: 1.0
Data: 2026-08-21
Responsável: Arthur (magnatadevs@gmail.com)

> PRD desta feature: `.compozy/tasks/roteador-multi-fonte/_prd.md`. Terreno:
> `docs/domains/rag/hld.md` e ADRs 001–006. Contrato: `../../../../docs/contracts/rag-api.yaml`
> (v1.3.0). Escrito no dd-feature (encadeado pelo dd-greenfield); motivação e atores vêm
> do PRD/HLD e não são repetidos aqui.

---

### 1. Contexto e motivação técnica

Os projetos 1 a 5 enviam toda pergunta ao vector store. Perguntas de agregação
("quantos pedidos foram cancelados em março?") não existem como texto e não podem ser
recuperadas: precisam ser calculadas sobre dados estruturados. Esta feature insere,
antes da busca, um nó `route` que classifica a pergunta e a despacha para uma de três
fontes: documentos (pgvector), banco (Text-to-SQL sobre SQLite) ou web (Tavily). Encaixe
no HLD: é a materialização do grafo descrito na seção "Arquitetura geral" e a extensão
`RouterService` + `SqlRepository` prevista na guideline de arquitetura (seção 5). Atores:
o operador da CLI (`ask.py`) e o frontend genérico via `POST /ask`. Limite: rota única
por pergunta (ADR-004).

---

### 2. Objetivos técnicos

- O roteador devolve uma `Rota` tipada (`Literal["documentos","banco","web"]`) por saída
  estruturada Pydantic; nunca prosa livre. Invariante: `Rota.destino` sempre em conjunto
  fechado.
- Três perguntas de naturezas diferentes vão a três nós distintos, verificável no `steps`.
- O caminho banco executa SQL real sobre o SQLite e usa a mensagem de erro do banco para
  autocorrigir, com teto de 2 tentativas (`sql_attempts <= 2`). Invariante: teto sempre
  respeitado, laço sempre termina.
- A guarda de SQL recusa determinísticamente qualquer statement que não seja um único
  SELECT sobre as tabelas da allowlist (`pedidos`, `clientes`), independente do prompt.
- A resposta carrega a rota escolhida e a fonte usada em `Answer.meta`, no contrato 1.3.0,
  sem bump de versão.

---

### 3. Escopo e exclusões

**Incluído**
- Nó `route` (RouterService, saída estruturada `Rota`)
- Nós de fonte: `retrieve_docs` (pgvector), `text_to_sql` (SQLite + autocorreção + guarda),
  `web_search` (Tavily)
- Nó `synthesize` (resposta fundamentada citando a fonte)
- Trilha `steps` no estado + tracing LangSmith
- Ingestão de documentos no pgvector (`ingest.py`, `IngestionFacade`)
- Seed do SQLite (`seed.py`) com dados fictícios de `pedidos` e `clientes`
- API HTTP no contrato compartilhado: `POST /ask`, `POST /ingest`, `GET /health`,
  `GET /capabilities`; CLI `ask.py`
- Testes de unidade da lógica determinística (despacho, guarda, teto)

**Excluído**
- Rota híbrida / multi-fonte em paralelo (ADR-004; exercício 1 do guia)
- Few-shot dinâmico de Text-to-SQL (exercício 2)
- Roteamento por confiança com limiar (exercício 3)
- Usuário read-only real e timeout de query no banco (endurecimento de produção)
- Servir mídia; qualquer campo multimodal do contrato 1.3.0 (`kind`, `content_html`)

---

### 4. Fluxos detalhados e diagramas

**Fluxo principal** (`POST /ask` ou `ask.py "<pergunta>"`)
1. A pergunta entra no `RouterState`.
2. Nó `route`: RouterService classifica em `Rota{destino, justificativa}` (saída
   estruturada). `steps` registra "roteou para X porque ...".
3. Aresta condicional `despachar`: pela `Rota.destino`, envia a UM nó de fonte.
   - `documentos` → `retrieve_docs`: similarity search no pgvector (k=4), popula
     `documents`.
   - `banco` → `text_to_sql`: gera SQL do schema (allowlist), sanitiza, passa pela guarda,
     executa; em erro regenera com a mensagem, até `sql_attempts`. Popula `sql`,
     `sql_result`.
   - `web` → `web_search`: Tavily, resultados viram documentos efêmeros em `documents`.
4. Nó `synthesize`: GenerationService redige a resposta fundamentada no contexto da fonte
   e define `source_used`.
5. Resposta sai com `text`, `refused`, `hits`, `timings` e `meta{route, route_reason,
   source, sql?}`, mais o `steps` acumulado.

**Fluxos alternativos e exceções**
- Classificação falha (LLM/parse) → cai para `documentos` (rota mais segura), registrado
  no `steps` com motivo `classificacao_falhou`. Hipótese confirmável.
- Text-to-SQL: SQL inválido ou proibido pela guarda conta como tentativa falha; a
  mensagem ("somente SELECT" ou o erro do banco) alimenta a regeneração. Esgotado o teto,
  `refused=true`, `meta.sql_error` preenchido, `text` = recusa honesta.
- `documentos` sem índice populado (pgvector vazio) → 409 no HTTP, exceção de domínio na
  CLI.
- `web` sem `TAVILY_API_KEY` ou Tavily fora → degrada honestamente: `refused=true` com
  `text` explicando que a busca web não está disponível; nunca inventa.
- Postgres fora do ar no caminho `documentos`/ingestão → 503 (Problem).

**Diagramas**: fluxograma do despacho e sequência do caminho banco (autocorreção),
gerados no Passo 5 em `docs/domains/rag/diagrams/mermaid/`.

---

### 5. Contratos públicos (assinaturas, endpoints, headers, exemplos)

O contrato HTTP é o compartilhado v1.3.0. Esta feature **não altera o contrato**: usa o
campo `Answer.meta` (`additionalProperties: true`), cuja descrição já lista "rota
escolhida" como extra de projeto.

**Contrato 1 — POST /ask**
- Tipo: http_endpoint · Método: POST · Rota: `POST /ask`
- Semântica de status:
  - `200` resposta (inclusive `refused=true` para recusa honesta)
  - `409` índice de documentos vazio (rode a ingestão)
  - `422` parâmetro fora do domínio
  - `500` configuração ausente (ex.: `OPENAI_API_KEY`)
  - `503` dependência externa fora (Postgres/OpenAI)
- Extras do projeto em `meta`: `route` (`documentos|banco|web`), `route_reason` (string),
  `source` (o que foi citado), `sql` (só na rota banco, a query executada).

**Exemplo de requisição**
```json
{ "question": "Quantos pedidos foram cancelados em março?", "options": { "k": 4 } }
```

**Exemplo de resposta**
```json
{
  "text": "Em março foram cancelados 18 pedidos.",
  "refused": false,
  "hits": [],
  "timings": { "search_s": 0.4, "generation_s": 0.6 },
  "meta": {
    "route": "banco",
    "route_reason": "pergunta pede contagem por período, sobre a tabela pedidos",
    "source": "banco (data/vendas.db)",
    "sql": "SELECT count(*) FROM pedidos WHERE status='cancelado' AND strftime('%m', criado_em)='03'",
    "route_s": 0.3,
    "steps": ["route: banco (...)", "text_to_sql: ok em 1 tentativa(s): ...", "synthesize: resposta"]
  }
}
```

O caminho banco não emite `hits` nem citação `[n]`: o resultado do SQL é evidência
tabular, e mora em `meta.sql`. Quando o teto de autocorreção estoura, a resposta sai com
`refused: true` e `meta.sql_error` (o motivo), sem `meta.sql`.

**Contrato 2 — POST /ingest**
- Tipo: http_endpoint · Método: POST · Rota: `POST /ingest`
- Reconstrói o índice pgvector dos documentos de `corpus/`. Resposta: `IngestionReport`
  (`pages`, `chunks`, `seconds`). `503` se Postgres fora.

**Contrato 3 — GET /health**
- `200` com `status` (`ok|degraded`), `project`, `indexed_chunks` (pgvector),
  `embedding_model`. `degraded` (200) quando o Postgres está fora ou o `data/vendas.db`
  ausente, com `degraded_reason`.

**Contrato 4 — GET /capabilities**
- `features: [ask, ingest]`; `parameters.k` (integer, default 4, 1..20). As rotas
  internas (documentos/banco/web) não são features do contrato; são detalhe do backend.

**Contrato 5 — CLI**
- `ask.py "<pergunta>" [--k N]`: faz `stream()` do grafo, imprimindo a rota escolhida, o
  SQL gerado (rota banco) e a fonte citada.
- `ingest.py`: indexa `corpus/` no pgvector.
- `seed.py [--force]`: (re)cria `data/vendas.db` com dados fictícios DETERMINÍSTICOS
  gerados em Python (semente fixa `random.Random(42)`, ~1800 pedidos e 40 clientes), não a
  partir de um script SQL versionado. Usa só a biblioteca padrão (`sqlite3`).

**Contrato 6 — assinaturas de serviço (Protocol)**
- `RouterService.route(question: str) -> Route` (objeto de domínio em inglês:
  `destination`, `reason`; o schema Pydantic da saída estruturada mantém `destino`/
  `justificativa`, que é o que vai ao LLM)
- `TextToSqlService.answer(question: str) -> SqlOutcome` (`sql`, `rows`, `attempts`, `error?`)
- `SqlRepository.schema_info() -> str` (só allowlist) e `SqlRepository.run_select(sql: str) -> str`
  (levanta `UnsafeSqlError` se não for SELECT único sobre a allowlist)

---

### 6. Erros, exceções e fallback

Matriz de erros:

| Condição | Tratamento | HTTP |
| --- | --- | --- |
| Classificação do roteador falha/parse | cai para `documentos`, registra `classificacao_falhou` no `steps` | 200 |
| SQL proibido pela guarda (não-SELECT / tabela fora da allowlist) | conta tentativa, regenera com "somente SELECT sobre pedidos/clientes"; teto esgotado → `refused` | 200 |
| SQL falha na execução | regenera com a mensagem do banco; teto esgotado → `refused`, `meta.sql_error` | 200 |
| pgvector vazio (rota documentos) | exceção `EmptyIndexException` → Problem | 409 |
| `TAVILY_API_KEY` ausente / Tavily fora (rota web) | degrada: `refused=true`, texto honesto | 200 |
| Postgres fora (documentos/ingest) | exceção `ServiceUnavailableException` → Problem com receita | 503 |
| `OPENAI_API_KEY` ausente | exceção de config → Problem | 500 |
| `k` fora de 1..20 | Problem de validação | 422 |

- Estratégias de resiliência: teto `sql_attempts <= 2` (sem retry infinito); sem backoff
  (projeto local); sem circuit breaker.
- Política de fallback: rota web indisponível degrada para recusa honesta, nunca para
  invenção; classificação incerta cai para `documentos`.
- Invariantes: (i) `Rota.destino` sempre no conjunto fechado; (ii) o laço de SQL sempre
  termina; (iii) `refused=true` ⇒ `citations`/`hits` coerentes com recusa; (iv) a guarda
  nunca deixa passar statement não-SELECT.

---

### 7. Observabilidade

**Métricas** (derivadas do `steps`, por pergunta)
- rota escolhida (documentos/banco/web)
- número de autocorreções de SQL
- se houve recusa e por quê
- quantos documentos entraram no contexto

**Logs**
- `steps` acumulado no `RouterState` com `operator.add`: decisão do roteador +
  justificativa, SQL gerado e cada autocorreção, fonte citada. Impresso pelo
  ConsoleReporter (stderr = diagnóstico; stdout = resposta) e devolvido em `meta`/resposta.

**Tracing**
- LangSmith (cloud) quando `LANGSMITH_TRACING=true`: spans do despacho, das chamadas de
  LLM do Text-to-SQL e da síntese. Sem a chave, degrada para só o `steps`.

**Dashboards e alertas**
- Painel do LangSmith; sem alertas (execução local).

---

### 8. Dependências e compatibilidade

| Componente | Versão mínima | Observações |
| --- | --- | --- |
| langchain | 1.3.14 | framework RAG |
| langgraph | 1.2.9 | StateGraph, aresta condicional de despacho |
| langchain-openai | 1.4.1 | `gpt-4o-mini` + `text-embedding-3-small` |
| langchain-postgres | 0.0.17 | PGVector (caminho documentos) |
| psycopg[binary] | corrente | driver Postgres |
| langchain-community | 0.4.2 | `SQLDatabase` (caminho banco) |
| langchain-tavily | 0.2.18 | caminho web |
| fastapi / uvicorn | 0.141.1 / 0.52.1 | contrato compartilhado |
| Postgres + pgvector | pg17 (`pgvector/pgvector:pg17`) | container |
| Contrato RAG | 1.3.0 | usa `Answer.meta`; sem bump |

**Garantias de compatibilidade**
- Aditivo puro no contrato: só usa `Answer.meta`. Clientes antigos ignoram; o frontend
  genérico pode passar a exibir a rota.
- `GET /capabilities` continua com `features ⊆ [ask, ingest, stream, sources, history]`.

---

### 9. Critérios de aceite técnicos

1. "Qual a política de cancelamento?" roteia para `documentos` e responde dos docs
   (`meta.route == "documentos"`).
2. "Quantos pedidos foram cancelados em março?" roteia para `banco`, gera e EXECUTA SQL,
   e a resposta reflete o resultado real (`meta.route == "banco"`, `meta.sql` presente).
3. "Qual a cotação do dólar hoje?" roteia para `web` (ou recusa honesta sem chave Tavily),
   `meta.route == "web"`.
4. `steps` mostra a rota escolhida e a justificativa em toda pergunta.
5. Teste de unidade: um SQL que falha na 1ª execução é corrigido e reexecutado; e o teto
   de 2 tentativas é respeitado (sem laço infinito).
6. Teste de unidade: a guarda recusa `DELETE`, `DROP`, `INSERT`, múltiplos statements e
   tabela fora da allowlist, e aceita um `SELECT` válido.
7. `POST /ask` responde no contrato 1.3.0 com `meta.route` e `meta.source`; `mypy` e
   `pytest` passam sem erro.

---

### 10. Riscos e mitigação

### Roteador classifica errado
- **Probabilidade:** média
- **Impacto:** pergunta de número vai para documentos (resposta vazia) ou vice-versa
- **Mitigação:**
    - Prompt com exemplos concretos por rota (a qualidade do roteador é 90% o prompt)
    - `justificativa` estruturada visível no `steps` e no LangSmith
- **Plano de contingência:** calibrar em `exp/roteador`; roteamento por confiança futuro

### SQL gerado executa no banco
- **Probabilidade:** média
- **Impacto:** em produção, mutação/vazamento; em estudo, corromper o `vendas.db`
- **Mitigação:**
    - Guarda determinística (só SELECT + allowlist), testada por unidade
    - Banco fictício, recriável por `seed.py`
- **Plano de contingência:** usuário read-only + timeout (endurecimento de produção)

### Laço de autocorreção sem saída
- **Probabilidade:** baixa
- **Impacto:** custo de LLM em loop
- **Mitigação:**
    - Teto `sql_attempts <= 2` no serviço, testado
- **Plano de contingência:** derrubar processo, auditar no LangSmith

---

### 11. Sequenciamento de implementação (Build Order)

| Ordem | Etapa | Depende de | Componentes/arquivos prováveis | Critérios que fecha (seção 9) |
| --- | --- | --- | --- | --- |
| 1 | Fundações: config, exceções, domínio | - | `rag/config.py`, `rag/exceptions.py` (inclui `UnsafeSqlError`), `rag/domain/models.py` (`Route`, `SqlOutcome`, `Answer`, `AnswerMeta` com `sql`/`sql_error`, `Hit`, `IngestionReport`) | base de 1–7 |
| 2 | Repositórios (fronteiras) | 1 | `rag/repository/{corpus_reader,pgvector_adapter,sql_repository}.py` (guarda SELECT-only + allowlist) | 6 |
| 3 | Serviços | 1,2 | `rag/service/{router,retrieval,text_to_sql,web_search,generation,chunking,openai_models}.py` | 2,3,5 |
| 4 | Grafo (nós + aresta de despacho) e estado | 1,3 | `rag/graph/{state,nodes,edges,build}.py` | 1,2,3,4 |
| 5 | Ingestão + seed | 1,2 | `rag/facade/ingestion.py`, `ingest.py`, `seed.py` (dados fictícios em Python), `corpus/*.md` (docs de política) | 1,2 |
| 6 | Presenter + CLI | 3,4 | `rag/presenter/{console_reporter,json_presenter}.py`, `ask.py`, `composition.py` | 4 |
| 7 | API HTTP | 4,6 | `rag/api/{app,dependencies,descriptor,error_handlers,schemas}.py`, `rag/api/routes/{ask,ingest,meta}.py`, `serve.py` | 7 |
| 8 | Testes | 2,3,4 | `tests/` (despacho, guarda, teto de autocorreção) | 5,6,7 |
| 9 | Observabilidade | 4 | `steps` no estado + integração LangSmith via env | 4 |

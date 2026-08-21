### HLD: rag-06-router-sql-multifonte (domínio rag)

Versão: 1.0
Data: 2026-08-20
Responsável: Arthur (magnatadevs@gmail.com)

> Entrevista conduzida no dd-greenfield em 20/08/2026, em modo interativo com gates. As
> três decisões estruturais abertas foram confirmadas pelo autor: rota única no MVP,
> Text-to-SQL com guarda determinística + allowlist, e observabilidade via LangSmith +
> trilha `steps`. O restante deriva do README do Projeto 6 e do padrão dos projetos 1 a
> 5 da trilha, rotulado como tal. O log de decisões deste run está em `docs/agents/`.

---

### Objetivo técnico

Deixar de assumir que toda resposta está num documento. Nos projetos 1 a 5 a pergunta
sempre ia para o vector store; aqui um **roteador LLM** classifica a pergunta e a
despacha para a fonte que de fato a contém: documentos (conceito, política, "como
funciona"), banco de dados (número, contagem, agregação, filtro por data) ou web
(atualidade, fora do domínio). O problema endereçado: perguntas como "quantos pedidos
foram cancelados em março?" não estão escritas em lugar nenhum, precisam ser
**calculadas**, e nenhum armazém vetorial responde isso porque a informação existe como
agregação, não como texto. A técnica central do caminho de banco é **Text-to-SQL com
autocorreção**: transformar a pergunta em SQL, executar, e usar a mensagem de erro do
banco como feedback para corrigir a query.

Dependências com outros sistemas
- OpenAI: `gpt-4o-mini` (roteador, Text-to-SQL, síntese) e `text-embedding-3-small`
  (embeddings do caminho de documentos)
- Postgres + pgvector: armazém vetorial do caminho "documentos"
- SQLite (`data/vendas.db`): banco relacional do caminho "banco" (Text-to-SQL)
- Tavily: busca web do caminho "web"
- LangSmith: tracing do grafo na nuvem
- Frontend genérico (`../frontend/`): consome a API via contrato compartilhado
  `../docs/contracts/rag-api.yaml`

---

### Arquitetura geral

Arquitetura em camadas do workspace com a adaptação registrada na seção 5/5.1 da
guideline: **o roteador é um nó de grafo, não uma facade**. Um `StateGraph` (LangGraph)
começa por um nó `route` que classifica a pergunta e, por uma aresta condicional
`despachar`, envia o estado para exatamente um dos três nós de fonte
(`retrieve_docs`, `text_to_sql`, `web_search`); os três convergem para um nó
`synthesize` que redige a resposta citando a fonte usada. A extensão desta trilha,
conforme a seção 5 da guideline, é `SqlRepository` (fala com o SQLite) + `RouterService`
(a classificação). O Text-to-SQL autocorretivo é um **laço limitado dentro do serviço**,
não um ciclo no grafo (ver ADR-003): o erro do banco só interessa à regeneração
imediata, então não precisa vazar pelo estado. Todo o resto segue o padrão dos projetos
1 a 5: `config`, `domain`, `service`, `repository`, `presenter`, `exceptions`,
composition root, e a camada `api/` servindo o contrato compartilhado.

Ambiente de implantação
- Local (WSL2), venv. Postgres+pgvector em container (`docker-compose up -d postgres`);
  SQLite embarcado (sem container, sem porta)
- API HTTP em `127.0.0.1:8080` via uvicorn. Como a 8080 costuma estar ocupada por um
  processo Java local, a validação roda em `127.0.0.1:8081` (não matar o Java)

Tecnologias principais
- LangGraph 1.2.9 (StateGraph, aresta condicional de despacho)
- LangChain 1.3.14 + langchain-openai 1.4.1
- langchain-postgres 0.0.17 (PGVector) + psycopg[binary] — caminho documentos
- langchain-community 0.4.2 (`SQLDatabase`) — caminho banco (Text-to-SQL)
- langchain-tavily 0.2.18 — caminho web
- FastAPI 0.141.1 + uvicorn 0.52.1 (contrato compartilhado)

Padrões adotados
- Roteamento por saída estruturada (Pydantic `Rota`): destino é um `Literal` tipado,
  nunca prosa
- Guarda determinística no Text-to-SQL: allowlist de tabelas + recusa de qualquer verbo
  que não seja SELECT, no código, independente do prompt
- Teto explícito de autocorreção (`sql_attempts <= 2`) — mesma disciplina do rag-05
  contra laço que consome créditos
- `typing.Protocol` + composition root; `NamedTuple` para objetos de valor; mypy
  obrigatório

---

### Componentes e responsabilidades

| Componente | Responsabilidades | Dependências |
| ----------- | ----------------- | ------------ |
| `graph/` (RouterGraph) | Montar o StateGraph: nós `route`, `retrieve_docs`, `text_to_sql`, `web_search`, `synthesize`; UMA aresta condicional `despachar` (pós-`route`) que envia a exatamente um nó de fonte pela `Rota.destino`; os três convergem em `synthesize` | `service/`, `config` |
| `RouterState` | Contrato do grafo: `question`, `route`, `route_reason`, `documents`, `sql_outcome` (o `SqlOutcome` inteiro: `sql`, `rows`, `attempts`, `error` num objeto de valor), `answer`, `refused`, `source_used`, `steps` (acumulado com `operator.add`) e canais de tempo alinhados ao `Answer.timings` do contrato (`search_s` = tempo da fonte, `generation_s` = síntese) mais `route_s` em `meta`, reducer `sum_seconds`: "não rodou" = chave ausente. O erro do banco (teto esgotado) sai em `meta.sql_error` | typing |
| `service/RouterService` | Classificar a pergunta em `Rota{destino: Literal["documentos","banco","web"], justificativa}` com saída estruturada; prompt com exemplos concretos por rota | OpenAI |
| `service/RetrievalService` | Buscar k documentos no pgvector | `repository/` |
| `service/TextToSqlService` | Montar o prompt com o schema (allowlist), gerar SQL, sanitizar (strip de markdown/`sql`), passar pela guarda (só SELECT, só tabelas da allowlist), executar; em erro de execução, regenerar com a mensagem de erro, até `sql_attempts` | OpenAI, `repository/` |
| `service/WebSearchService` | Busca web e conversão dos resultados em documentos | Tavily |
| `service/GenerationService` | Redigir a resposta fundamentada no contexto da fonte escolhida, declarando a fonte (documentos/banco/web) | OpenAI |
| `facade/IngestionFacade` | Ingestão linear dos documentos de política: loader → split → embeddings → PGVector | `repository/`, OpenAI |
| `repository/` (PgVectorRepository) | Armazém vetorial pgvector: upsert na ingestão, similarity search na consulta | langchain-postgres |
| `repository/` (SqlRepository) | Fronteira com o SQLite via `SQLDatabase`: `schema_info()` restrito à allowlist e `run(sql)` com a guarda determinística; nunca expõe o banco cru às camadas de cima | langchain-community |
| `presenter/` (ConsoleReporter, JsonPresenter) | ConsoleReporter: saída CLI com a rota escolhida e o caminho `steps` (inclui o SQL gerado e as autocorreções); JsonPresenter: serialização HTTP com regra de omissão (opcional ausente é omitido, nunca null) | `domain` |
| `rag/api/` + `serve.py` magro | Camada HTTP no padrão do rag-05: `app.py` (fábrica), `dependencies.py`, `descriptor.py`, `error_handlers.py` (exceção → Problem), `schemas.py`, `routes/{ask,ingest,meta}.py`; `serve.py` só publica o app | `graph/`, `facade/`, `presenter/` |
| `ingest.py`, `ask.py`, `seed.py` | Entrypoints CLI: `ingest.py` indexa `corpus/` no pgvector; `ask.py` consulta com `stream()` nó a nó; `seed.py` (re)cria `data/vendas.db` com dados fictícios; montagem em `composition.py` | tudo acima |
| `config.py` (RagProperties) | `.env` e parâmetros: chaves, modelo, k, `sql_attempts`, allowlist de tabelas, DSN do Postgres, caminho do SQLite | python-dotenv |

---

### Fluxo de requisições e de dados

**Fluxo de requisição** (POST /ask ou `ask.py`)
- Pergunta entra no estado
- `route`: RouterService classifica em `Rota{destino, justificativa}` (saída estruturada)
- Aresta `despachar`: envia o estado a UM nó de fonte pela `Rota.destino`
  - `documentos` → `retrieve_docs`: similarity search no pgvector (k documentos)
  - `banco` → `text_to_sql`: gera SQL a partir do schema (allowlist), sanitiza, guarda
    (só SELECT), executa; erro de execução regenera com a mensagem, até `sql_attempts`;
    o resultado vira contexto
  - `web` → `web_search`: Tavily, resultados viram documentos efêmeros
- `synthesize`: redige a resposta fundamentada no contexto da fonte escolhida e declara
  `source_used`
- Resposta sai com a rota, a fonte citada e o caminho `steps` acumulado

**Fluxo de dados**
- Ingestão de documentos: `corpus/` → loader → splitter → embeddings OpenAI → pgvector
  (Postgres)
- Seed do banco: `seed.py` → `data/vendas.db` (SQLite) com `pedidos` e `clientes`
- Consulta documentos: pgvector → documentos no `RouterState` → resposta + `steps`
- Consulta banco: pergunta → SQL → `SQLDatabase.run` → linhas → contexto → resposta
- Consulta web: Tavily → documentos efêmeros no estado (não entram no pgvector)

---

### Modelo de dados (alto nível)

Entidades principais
- `RouterState` (estado do grafo, existe só durante a execução)
- `Rota` (Pydantic: `destino: Literal["documentos","banco","web"]`, `justificativa: str`)
- `SearchHit`, `Answer`, `IngestionReport` (NamedTuple, como nos projetos 1 a 5)
- Tabelas do SQLite: `pedidos(id, cliente_id, valor, status, criado_em)` e
  `clientes(id, nome, cidade, criado_em)` (schema do README)

Relações
- `Answer` agrega o contexto da fonte usada, a rota escolhida e o caminho `steps`
- Os `documents` do estado nunca misturam origens: só o nó da rota vencedora escreve o
  contexto. Documento de pgvector tem `source`/`page`; da web tem `source` = URL; do
  banco o contexto é o par (SQL, linhas), não um documento

Fonte de verdade
- `corpus/` é a fonte dos documentos de política; o índice pgvector é derivado e
  reconstruível por `ingest.py`
- `data/vendas.db` é a fonte de verdade dos fatos do caminho "banco"; recriável por
  `seed.py`, que gera dados fictícios DETERMINÍSTICOS em Python (semente fixa
  `random.Random(42)`), não a partir de um script SQL versionado. Determinismo é o que
  mantém a pergunta de aceite ("cancelados em março") com número estável

---

### Interfaces públicas

| Nome | Tipo | Protocolo | Exposição | SLAs/Limites |
| ---- | ---- | ---------- | --------- | ------------- |
| POST /ask | API | REST (contrato compartilhado) | Interna (127.0.0.1) | custo limitado pela rota única e pelo teto de autocorreção; sem meta de latência (estudo) |
| POST /ingest | API | REST | Interna | reconstrói o índice pgvector; paga embeddings do corpus |
| GET /health | API | REST | Interna | inclui disponibilidade do Postgres e presença de `data/vendas.db` |
| GET /capabilities | API | REST | Interna | anuncia as rotas suportadas (documentos, banco, web) |
| `ask.py`, `ingest.py`, `seed.py` | CLI | argparse | Local | `ask.py` faz `stream()` mostrando o roteamento, o SQL e as autocorreções |

Contrato: a base vigente em `main` do workspace é a **v1.3.0**. Os campos da resposta do
roteador (rota escolhida e fonte citada) **cabem no campo `Answer.meta` já existente**
(`additionalProperties: true`, cuja descrição lista "rota escolhida" como extra de
projeto): o rag-06 emite `meta.route`, `meta.route_reason` e `meta.sql` sem bump de
versão. É o mecanismo aditivo que o contrato desenhou. O rag-06 nasce de `main` (1.3.0),
não da branch do rag-05 (cópia defasada 1.2.0).

---

### Considerações de escalabilidade e disponibilidade

Abordagem geral
- Projeto de estudo local: não há metas de escala nem de uptime. A grandeza controlada é
  CUSTO por pergunta e SEGURANÇA da execução de SQL, não latência

Técnicas aplicadas
- Rota única por pergunta: uma pergunta paga uma fonte, não três
- Teto `sql_attempts <= 2` na autocorreção; k = 4 por padrão no caminho de documentos
- Índice pgvector persistido no Postgres: embeddings pagos uma vez por corpus

Meta de disponibilidade
- Não se aplica (execução local sob demanda). O Postgres precisa estar de pé para os
  caminhos de documentos e ingestão; o caminho de banco (SQLite) e o de web independem
  dele

---

### Segurança

Autenticação
- Nenhuma na API local (127.0.0.1), padrão dos projetos 1 a 5

Autorização
- Não se aplica (autor único, execução local)

Proteção de dados
- **Text-to-SQL executa código gerado por LLM.** Guarda determinística no
  `SqlRepository`: allowlist de tabelas (`pedidos`, `clientes`) e recusa de qualquer
  statement que não seja um único SELECT (bloqueio de INSERT/UPDATE/DELETE/DROP/DDL e de
  múltiplos statements). O "nunca use DELETE" no prompt é reforço, não a garantia. Dados
  do banco são fictícios e sem PII. Registrado como pendência de produção: **usuário
  read-only no banco** e timeout de query (não implementados no MVP por serem estudo
  local; ver riscos)
- Tráfego para OpenAI/Tavily/LangSmith via HTTPS

Gestão de segredos
- `.env` com `OPENAI_API_KEY`, `TAVILY_API_KEY` e `LANGSMITH_API_KEY` (+
  `LANGSMITH_TRACING=true`); nunca commitado, modelo em `.env.example`; checagem do
  gitflow antes de todo commit

---

### Observabilidade

Logs
- `steps` acumulado no estado é a trilha legível do caminho: rota escolhida e
  justificativa, SQL gerado e cada autocorreção, fonte citada; devolvida na resposta e
  impressa pelo presenter

Métricas
- Por pergunta: rota escolhida, número de autocorreções de SQL, se houve fallback, e
  quantos documentos entraram no contexto; derivadas do próprio `steps`

Tracing
- LangSmith (cloud): tracing completo de cada execução do grafo, incluindo o despacho e
  as chamadas de LLM do Text-to-SQL; instrumento principal de estudo do roteamento

Dashboards e alertas
- Painel do LangSmith; sem alertas (execução local)

---

### Riscos arquiteturais e mitigação

#### SQL gerado por LLM executa no banco (mutação ou vazamento)
- **Probabilidade:** média
- **Impacto:** em produção, perda ou vazamento de dados; em estudo, corromper o
  `vendas.db` fictício
- **Mitigação:**
  - Guarda determinística no `SqlRepository`: só um SELECT, só tabelas da allowlist,
    verificada por teste de unidade
  - Prompt proíbe verbos de escrita (reforço)
  - Banco de estudo com dados fictícios, recriável por `seed.py`
- **Plano de contingência:** conexão com usuário read-only no SQLite e timeout de query
  (pendência de produção registrada)

#### Roteador classifica errado
- **Probabilidade:** média
- **Impacto:** manda pergunta de número para documentos (resposta vazia) ou pergunta de
  política para o banco (SQL sem sentido)
- **Mitigação:**
  - Prompt com exemplos concretos por rota (o README é explícito: a qualidade do
    roteador é 90% a qualidade deste prompt)
  - `justificativa` estruturada em toda decisão, visível no `steps` e no LangSmith
- **Plano de contingência:** calibrar em branch `exp/roteador`; registrar confiança e
  cair para `documentos` abaixo de um limiar (exercício 3 do guia) como feature futura

#### Laço de autocorreção do Text-to-SQL sem saída
- **Probabilidade:** baixa
- **Impacto:** financeiro direto (chamadas de LLM em loop)
- **Mitigação:**
  - Teto `sql_attempts <= 2` no serviço, testado por unidade; esgotado, devolve erro
    honesto ("não consegui montar a consulta")
- **Plano de contingência:** derrubar o processo, auditar no LangSmith

#### Postgres/pgvector indisponível
- **Probabilidade:** baixa
- **Impacto:** caminhos de documentos e de ingestão falham
- **Mitigação:**
  - `GET /health` reporta a disponibilidade do Postgres; erro de conexão tratado como
    exceção de domínio traduzida a Problem HTTP
  - Caminhos de banco (SQLite) e web seguem funcionando sem o Postgres
- **Plano de contingência:** `docker compose up -d postgres` e reingestão

---

### ADRs e próximos passos

ADRs associados (escritos no Passo 5 deste dd-greenfield)
- ADR-001: roteador como nó de grafo LangGraph (`route` + aresta `despachar`), não facade
- ADR-002: duas fontes estruturadas distintas — pgvector (Postgres) para documentos e
  SQLite para dados relacionais
- ADR-003: Text-to-SQL com guarda determinística (SELECT-only + allowlist) e teto de
  autocorreção no serviço, não como ciclo no grafo
- ADR-004: rota única no MVP; rota híbrida (Send paralelo) como evolução aditiva futura
- ADR-005: observabilidade via LangSmith (cloud) + trilha `steps` no estado
- ADR-006: API HTTP servindo o contrato compartilhado; rota escolhida e fonte citada por
  evolução aditiva

Decisões pendentes
- Nenhuma quanto ao contrato: a rota escolhida e a fonte citada vão em `Answer.meta`
  (v1.3.0), sem bump de versão (resolvido no gate de contratos da primeira feature)
- Rota híbrida, few-shot dinâmico de Text-to-SQL e roteamento por confiança: features
  futuras (exercícios 1 a 3 do guia)
- Usuário read-only e timeout de query no banco: endurecimento de produção

Próximos passos
- Encadear o `dd-feature` da primeira feature: roteador multi-fonte ponta a ponta (FDD,
  diagramas, coleção Postman, implementação e fechamento)

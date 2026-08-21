# ADR-002: pgvector (Postgres) para documentos e SQLite para dados relacionais

- **Status:** aceito
- **Data:** 2026-08-20
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

O Projeto 6 tem, por definição, duas fontes estruturadas diferentes: documentos de
política (respondidos por busca semântica) e dados de vendas (respondidos por agregação
SQL). O guia (README, seção "Projeto 6") pede pgvector para os documentos e SQLite para
os dados. A trilha tem o objetivo pedagógico declarado de exercitar um vector store
diferente a cada projeto, e o pgvector ainda não apareceu (os anteriores usaram Chroma,
Qdrant, Elasticsearch e FAISS).

## Decisão

**Caminho "documentos": pgvector sobre Postgres**, via `langchain-postgres` (PGVector) +
`psycopg[binary]`. O Postgres roda em container (`docker-compose up -d postgres`).
Confirmado pelo autor na confirmação de stack (20/08/2026).

**Caminho "banco": SQLite embarcado** (`data/vendas.db`), via
`SQLDatabase.from_uri("sqlite:///data/vendas.db")` do `langchain-community`. Sem
container, sem porta; recriável por `seed.py`. As tabelas são as do README:
`pedidos(id, cliente_id, valor, status, criado_em)` e
`clientes(id, nome, cidade, criado_em)`.

Ambas as fronteiras ficam atrás de `Protocol` em `repository/` (`PgVectorRepository`,
`SqlRepository`): nada do vocabulário do PGVector ou do `SQLDatabase` atravessa para as
camadas de cima.

## Alternativas consideradas

### Um só Postgres, com pgvector e as tabelas relacionais juntos

Reduziria a um único serviço e um único container. Mas apagaria a distinção que é a
lição do projeto (semântica versus agregação como caminhos separados) e afastaria o
exercício de Text-to-SQL do caso comum de um SQLite/arquivo de banco isolado. Rejeitada.

### FAISS in-process para documentos (como o rag-05)

Mais leve, sem container. Mas repetiria o armazém do projeto anterior e contraria o guia,
que pediu pgvector justamente para exercitar Postgres+pgvector. Rejeitada no gate de
stack.

## Consequências

- Há `docker-compose.yml` neste projeto (Postgres com a extensão vector), ao contrário
  do rag-05. `GET /health` reporta a disponibilidade do Postgres e a presença de
  `data/vendas.db`.
- Os caminhos de banco (SQLite) e de web independem do Postgres: funcionam mesmo com o
  container fora do ar.
- A extensão registrada na guideline para o Projeto 6 (`SqlRepository` + `RouterService`)
  se materializa aqui; o `PgVectorRepository` é a nova implementação de `VectorRepository`.
- Trocar o corpus de documentos exige rodar `ingest.py`; trocar os dados exige rodar
  `seed.py`. Nenhuma reconciliação incremental, e está bem para o escopo de estudo.

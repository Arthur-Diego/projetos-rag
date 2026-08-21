# Coleção Postman — Roteador multi-fonte

Coleção HTTP executável da feature **Roteador multi-fonte**, extraída da seção 5 do FDD
`docs/domains/rag/features/roteador-multi-fonte-fdd.md`. Serve o contrato compartilhado
`../docs/contracts/rag-api.yaml`.

Arquivos:

- `roteador-multi-fonte.postman_collection.json` — Collection v2.1.0.
- `roteador-multi-fonte.postman_environment.json` — variáveis (`baseUrl`, `accessToken`).
- `divergencias.md` — divergências FDD × contrato (há uma, BAIXA, de rótulo de versão).

## Rotas cobertas

| Pasta | Request | Método | Status esperado | Fonte (FDD) |
|---|---|---|---|---|
| Perguntar | ask — rota documentos | POST /ask | 200 (`meta.route == documentos`) | seção 5 L108-114; seção 9, crit. 1 |
| Perguntar | ask — rota banco | POST /ask | 200 (`meta.route == banco`, `meta.sql`) | seção 5 L120-138; seção 9, crit. 2 |
| Perguntar | ask — rota web | POST /ask | 200 (`meta.route == web`) | seção 9, crit. 3 |
| Ingestão | ingest — reindexar corpus | POST /ingest | 200 (IngestionReport) | seção 5 L140-143 |
| Saúde e capacidades | health | GET /health | 200 (`ok\|degraded`) | seção 5 L145-148 |
| Saúde e capacidades | capabilities | GET /capabilities | 200 (features, parameters.k) | seção 5 L150-152 |
| erros | ask — k fora de 1..20 | POST /ask | 422 | seção 6 L181 |
| erros | ask — pgvector vazio | POST /ask | 409 | seção 6 L177 |
| erros | ask — OPENAI_API_KEY ausente | POST /ask | 500 | seção 6 L180 |
| erros | ingest — Postgres fora | POST /ingest | 503 | seção 6 L179 |

Rota, verbo e status batem integralmente com o contrato 1.2.0. A rota escolhida e a fonte
citada viajam em `Answer.meta` (`additionalProperties: true`) — não são campos novos do
contrato, portanto **não há divergência ALTA nem necessidade de nova versão**.

## Como importar

1. Postman/Insomnia → Import → selecione os dois arquivos `.json` desta pasta.
2. Selecione o environment "Roteador multi-fonte — local".
3. `baseUrl` já aponta para `http://127.0.0.1:8081` (a 8080 costuma estar ocupada por um
   processo Java local; a API da trilha valida na 8081).

## accessToken

O contrato não define esquema de autenticação e a seção 5 do FDD não declara rota
autenticada. `accessToken` fica no environment apenas como campo-modelo (vazio) e **não é
usado** por nenhum request. Se um deploy futuro exigir bearer, preencha `accessToken` e
adicione `auth: bearer {{accessToken}}` na coleção.

## Rodar com newman

```
newman run roteador-multi-fonte.postman_collection.json \
  -e roteador-multi-fonte.postman_environment.json \
  --reporters cli --suppress-exit-code
```

Os cenários positivos de `/ask` e os de `erros` dependem do **estado do backend** (índice
pgvector populado ou vazio, `data/vendas.db` semeado, `OPENAI_API_KEY`/`TAVILY_API_KEY`
presentes, container Postgres de pé). Cada request diz na sua descrição de que estado
depende. Antes de esperar 200 na rota documentos, rode `POST /ingest`.

## Casos da seção 6 NÃO cobertos por HTTP

Estas linhas da matriz de erros (FDD seção 6) resolvem em **200 com `refused=true`** por
lógica interna de domínio, dependente de estado, e não produzem um status HTTP distinto —
logo não viram request negativo. O FDD as valida por teste de unidade (seção 9, crit. 5 e 6),
não por HTTP:

- **Classificação do roteador falha/parse** (L174) → cai para `documentos`, registra
  `classificacao_falhou` no `steps`; ainda 200. Comportamento interno do nó `route`.
- **SQL proibido pela guarda** (não-SELECT / tabela fora da allowlist, L175) → conta
  tentativa, regenera; teto esgotado → `refused`; ainda 200. Coberto por unidade (guarda
  determinística, seção 9, crit. 6).
- **SQL falha na execução** (L176) → autocorreção pela mensagem do banco; teto esgotado →
  `refused`, `meta.sql_error`; ainda 200. Coberto por unidade (teto `sql_attempts <= 2`,
  seção 9, crit. 5).
- **TAVILY_API_KEY ausente / Tavily fora** (L178) → degrada para recusa honesta
  (`refused=true`); ainda 200. Depende de ambiente, não de contrato HTTP.

O cenário `web` na pasta "Perguntar" cobre o caminho 200 dessas situações; a distinção entre
resposta e recusa depende do estado do backend e não é um status HTTP diferente.

## Geração

- Data: 2026-08-21
- Commit base: `b657250`
- Contrato cruzado: `../docs/contracts/rag-api.yaml` (publicado em `info.version: 1.2.0`)

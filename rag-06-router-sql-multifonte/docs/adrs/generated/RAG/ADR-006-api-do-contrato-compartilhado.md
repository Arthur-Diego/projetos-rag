# ADR-006: API HTTP servindo o contrato compartilhado; rota e fonte por evolução aditiva

- **Status:** aceito
- **Data:** 2026-08-20
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

Os projetos 1 a 5 expõem uma API HTTP no padrão da camada `api/` da guideline, servindo o
contrato compartilhado `../docs/contracts/rag-api.yaml`, consumível pelo frontend
genérico do workspace. O Projeto 6 acrescenta informação nova à resposta: qual rota o
roteador escolheu e qual fonte foi citada. A questão é como expor isso sem quebrar o
contrato vigente.

## Decisão

**Manter a API no padrão do rag-05:** `serve.py` magro publica o app; `rag/api/` tem
`app.py` (fábrica), `dependencies.py`, `descriptor.py`, `error_handlers.py`
(exceção de domínio → Problem HTTP), `schemas.py` e `routes/{ask,ingest,meta}.py`. As
rotas expostas: `POST /ask`, `POST /ingest`, `GET /health`, `GET /capabilities`.

**Os campos novos (rota escolhida e fonte citada) NÃO exigem bump de versão:** o
contrato vigente em `main` (v1.3.0) já traz o campo `Answer.meta`
(`additionalProperties: true`) cuja descrição lista textualmente "rota escolhida" como
extra de projeto. É o próprio mecanismo aditivo do contrato: extras de projeto moram em
`meta`, sem alterar campos obrigatórios nem publicar versão nova. O rag-06 emite
`meta.route` (documentos|banco|web), `meta.route_reason` e, no caminho banco, `meta.sql`.
Regra de omissão preservada (ausente é omitido, nunca `null`).

Atenção de branch: a v1.3.0 já está mergeada em `origin/main`; o rag-06 nasce de `main`,
não da branch do rag-05 (que carrega uma cópia defasada 1.2.0). A API valida na porta
`8081` quando a `8080` estiver ocupada pelo processo Java local.

## Alternativas consideradas

### Contrato próprio do rag-06, divergente do compartilhado

Daria liberdade total nos campos. Mas quebraria a compatibilidade com o frontend genérico
e com a comparabilidade entre projetos, que é objetivo da trilha. O gate de contratos do
fluxo DD proíbe o consumidor de implementar rota fora do contrato publicado. Rejeitada.

### Não expor a rota/fonte na API, só na CLI

Simples, mas esconderia do frontend a informação mais interessante do projeto (de onde
veio a resposta). Rejeitada; a evolução aditiva resolve sem custo de compatibilidade.

## Consequências

- A primeira feature abre com o gate de contratos: reconciliar e evoluir o
  `rag-api.yaml` de forma aditiva ANTES de implementar as rotas que devolvem os campos
  novos.
- A resposta passa a carregar a rota e a fonte citada como campos opcionais; clientes
  antigos ignoram, o frontend genérico pode passar a exibir.
- `GET /capabilities` anuncia as três rotas suportadas (documentos, banco, web).

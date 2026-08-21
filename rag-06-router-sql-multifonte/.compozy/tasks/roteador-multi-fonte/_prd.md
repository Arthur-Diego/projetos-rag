# PRD — Roteador multi-fonte (rag-06)

Feature slug: `roteador-multi-fonte` · Domínio: rag · Data: 2026-08-20
Fonte de escopo/restrições: `docs/domains/rag/hld.md` e ADRs 001–006. Fonte do porquê:
README raiz, seção "Projeto 6", e o autor.

## Feature

Um roteador que, antes de buscar, decide **onde** está a resposta e despacha a pergunta
para a fonte certa: documentos (busca semântica em pgvector), banco de dados
(Text-to-SQL sobre SQLite, com autocorreção) ou web (Tavily). A resposta é sintetizada
citando a fonte usada. MVP de **rota única** (uma fonte por pergunta).

## Problema observado

Nos projetos 1 a 5 toda pergunta ia para o vector store. Perguntas que dependem de
agregação ("quantos pedidos foram cancelados em março?") não estão escritas em documento
nenhum: precisam ser **calculadas** sobre dados estruturados. Um vector store devolve os
k trechos mais próximos mesmo quando a resposta simplesmente não existe como texto, e o
resultado é uma resposta confiante e errada.

## Quem sofre

Quem usa o assistente para perguntas de natureza mista — parte conceitual (política,
"como funciona"), parte quantitativa (contagens, somas, rankings), parte de atualidade.
Hoje só a primeira classe é atendida.

## Como contornam hoje

Sem roteamento, a única saída é manter bancos separados de perguntas e escolher o
projeto certo na mão, ou aceitar respostas inventadas para perguntas de número.

## Resultado esperado

Três perguntas seguidas vão para três destinos diferentes, e o log (`steps`) mostra a
decisão. A resposta de número vem de um SQL de verdade, executado; a de política, dos
documentos; a de atualidade, da web. A fonte usada é citada na resposta.

## Restrições conhecidas (do HLD e dos ADRs)

- Rota única no MVP; rota híbrida é evolução futura (ADR-004).
- Text-to-SQL com guarda determinística: só SELECT, allowlist de tabelas
  (`pedidos`, `clientes`), teto de 2 autocorreções (ADR-003).
- pgvector (Postgres, container) para documentos; SQLite para banco (ADR-002).
- Roteador é nó de grafo LangGraph, não facade (ADR-001).
- Observabilidade: LangSmith + trilha `steps` (ADR-005).
- API no contrato compartilhado 1.3.0; rota e fonte vão em `Answer.meta`, sem bump
  (ADR-006).
- Custo por pergunta é a grandeza controlada, não latência (projeto de estudo).

## Critérios de aceite (o "funcionou se" do guia)

1. "Qual a política de cancelamento?" → rota `documentos`, resposta fundamentada nos docs.
2. "Quantos pedidos foram cancelados em março?" → rota `banco`, com SQL executado real.
3. "Qual a cotação do dólar hoje?" → rota `web` (ou degradação honesta sem `TAVILY_API_KEY`).
4. O `steps` (e a resposta) mostram a rota escolhida e a justificativa.
5. Um SQL que falha na primeira tentativa é corrigido pela mensagem de erro e reexecutado,
   respeitando o teto de 2 tentativas.
6. A guarda recusa determinísticamente qualquer statement que não seja um único SELECT
   sobre as tabelas da allowlist.
7. `POST /ask` responde no contrato compartilhado, com `meta.route` e `meta.source`.

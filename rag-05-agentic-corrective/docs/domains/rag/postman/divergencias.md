# Divergências FDD × contrato publicado

- FDD: `docs/domains/rag/features/pipeline-corretivo-fdd.md`
- Contrato: `../docs/contracts/rag-api.yaml` (1.2.0, caminho absoluto no workspace:
  `/home/arthu/code/projetos-rag/docs/contracts/rag-api.yaml`)
- Data: 2026-08-08, commit `87ef777`

Nenhuma divergência ALTA: todas as rotas, verbos e status prometidos na seção 5 do FDD
existem no contrato 1.2.0, e os shapes citados (`Answer`, `SearchHit`, `IngestionReport`,
`Problem`, extras em `Answer.meta`) estão cobertos.

| Severidade | O que o FDD diz | O que o contrato diz | Fontes |
| --- | --- | --- | --- |
| MEDIA | `GET /health`: "200 sempre que o processo está de pé" — nenhum outro status é mencionado (seção 5, linhas 192-196) | Declara também `503` para `/health` quando dependência externa está fora do ar (linhas 114-118) | FDD seção 5 / `rag-api.yaml` `paths./health` |

Observação (não é divergência): o FDD promete `meta` sempre presente e `meta.steps`
não vazio em toda resposta 200 (seção 5, linha 166; seção 6, invariante da linha 239),
enquanto no contrato `meta` é opcional. Prometer mais que o contrato é permitido pela
regra da 1.1.0 ("opcional aqui não significa opcional lá") — a coleção testa a
promessa mais forte do FDD.

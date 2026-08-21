# Divergências FDD × contrato publicado — Roteador multi-fonte

Cruzamento entre o FDD `docs/domains/rag/features/roteador-multi-fonte-fdd.md` e o contrato
publicado `../docs/contracts/rag-api.yaml`.

Rotas, verbos e status batem integralmente (ver README). O único desencontro é de rótulo de
versão, sem impacto em runtime.

| Severidade | O que o FDD diz | O que o contrato diz | Fonte |
|---|---|---|---|
| BAIXA | Contrato RAG **1.3.0** ("usa `Answer.meta`; sem bump") | `info.version: 1.2.0` | FDD seção 8, linha 228 / seção 5, linha 104 · contrato `rag-api.yaml` linha 5 |

## Por que é BAIXA e não exige ação

O FDD referencia o contrato como "1.3.0", mas o arquivo publicado está em **1.2.0**. Não é
divergência de rota/verbo/status: todos os quatro endpoints (`POST /ask`, `POST /ingest`,
`GET /health`, `GET /capabilities`) e todos os status declarados no FDD existem no contrato
1.2.0.

O campo em que a feature apoia a rota escolhida e a fonte citada — `Answer.meta` — já existe
no 1.2.0 como `additionalProperties: true`, e sua descrição no contrato (linha 510) **já cita
"rota escolhida"** como extra de projeto. Ou seja, o "sem bump" afirmado pelo FDD está
correto na prática; o que diverge é apenas o número que o FDD atribui à versão vigente.

Encaminhamento: alinhar o rótulo (bump do `info.version` para 1.3.0 no contrato, ou correção
da citação no FDD). Fora do escopo desta coleção — nenhum arquivo de contrato/FDD foi tocado.

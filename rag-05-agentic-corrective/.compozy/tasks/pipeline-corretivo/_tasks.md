---
schema_version: "compozy.tasks/v2"
workflow: pipeline-corretivo
graph:
  nodes:
    - id: task_01
      file: task_01.md
    - id: task_02
      file: task_02.md
    - id: task_03
      file: task_03.md
    - id: task_04
      file: task_04.md
  edges:
    - from: task_01
      to: task_02
    - from: task_02
      to: task_03
    - from: task_03
      to: task_04
---

# Pipeline Corretivo — Task List

Fatiamento da Build Order do FDD (seção 11) em 4 tasks robustas, decidido em modo
autônomo (08/08/2026):

- **task_01** — Fundamentos do pacote + repositório FAISS + ingestão (Build Order 1+2).
  Fundamentos e persistência formam uma fatia vertical única: a ingestão é o primeiro
  fluxo executável de ponta a ponta.
- **task_02** — Serviços LLM atrás de Protocol (Build Order 3). Fronteira de contrato:
  o grafo consome os Protocols definidos aqui.
- **task_03** — Grafo LangGraph: estado, nós, arestas, montagem (Build Order 4). Carrega
  o núcleo dos critérios de aceite 2 e 3 (aresta `decidir`, tetos do ADR-004,
  degradação web, prova por contagem do pior caso).
- **task_04** — Entrypoints: presenter, CLI `ask.py`, `composition.py` e API FastAPI
  (Build Order 5+6). Fecha o shape público (contrato 1.2.0 + `Answer.meta`).

Decisões de fatiamento registradas:
- Build Order 7 (suíte de testes) foi distribuída: cada task implementa e entrega os
  testes do comportamento que constrói (regra da skill: nunca task só de teste).
- Build Order 8 (observabilidade + validação real com API paga) fica FORA da suíte de
  tasks: é o Passo 7 do dd-feature (cy-final-verify) no fio principal, com `.env` real.
- Não existe `_tests.md`: os casos saem dos critérios 2 e 3 da seção 9 do FDD e estão
  inline na seção `## Tests` de cada task, sempre com dublês e sem chamadas pagas.

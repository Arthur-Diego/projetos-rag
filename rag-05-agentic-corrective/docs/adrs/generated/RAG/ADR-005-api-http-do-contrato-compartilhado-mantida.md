# ADR-005: API HTTP mantida, servindo o contrato compartilhado

- **Status:** aceito
- **Data:** 2026-08-08
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

O guia mostra o Projeto 5 apenas como CLI (`ingest.py`, `ask.py`). A trilha, porém,
estabeleceu nos projetos 1 a 4 um padrão paralelo ao guia: cada projeto expõe FastAPI
servindo o contrato compartilhado `docs/contracts/rag-api.yaml` do workspace, consumível
pelo frontend genérico (`frontend/`). Os ADRs dos projetos anteriores valem como
precedente conceitual, não vínculo: a decisão precisa de ADR próprio aqui.

Complicador de momento: a versão 1.3.0 do contrato vive no branch
`feat/rag-04-multimodal-docs`, ainda não mergeado em `main`; este projeto nasceu de
`main`, onde vigora a linha 1.2.x.

## Decisão

**O rag-05 mantém o padrão da trilha**: FastAPI + uvicorn em `127.0.0.1:8080` servindo
as rotas do contrato compartilhado (`POST /ask`, `POST /ingest`, `GET /health`,
`GET /capabilities`), decisão confirmada pelo autor na stack (08/08/2026).

Regras que acompanham:

- **Gate de contratos do fluxo DD**: nenhuma rota é implementada fora do contrato
  publicado. Se a resposta agêntica pedir campos novos (o caminho `steps`, a marcação de
  resposta não fundamentada do ADR-004), o contrato evolui PRIMEIRO, de forma aditiva,
  como o rag-03 fez ao criar a 1.2.0.
- **Reconciliação com a 1.3.0**: antes de evoluir o contrato, integrar-se à linha do
  rag-04 (mergear ou rebasear a evolução sobre a 1.3.0), para não nascer um fork do
  contrato.

## Alternativas consideradas

### Só CLI, como o guia mostra

Menos código fora do tema do projeto (o grafo). Mas quebraria o padrão que permite ao
frontend genérico apontar para qualquer projeto da trilha, e a comparação entre projetos
(mesma pergunta, mesmos endpoints) é parte do método de estudo. Rejeitada.

### API própria fora do contrato compartilhado

Liberdade total de formato para expor o grafo. Violaria o gate de contratos do fluxo e
bifurcaria o consumidor. Rejeitada.

## Consequências

- serve.py entra no escopo da primeira feature, com as quatro rotas.
- A evolução aditiva do contrato (steps, fundamentação) é tarefa explícita da primeira
  feature, condicionada à reconciliação com a 1.3.0 do rag-04.
- O frontend genérico ganha, sem custo novo, um alvo a mais para apontar.

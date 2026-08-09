---
status: completed
title: Grafo LangGraph — estado, nós, arestas e montagem
type: backend
complexity: high
---

# Task 3: Grafo LangGraph — estado, nós, arestas e montagem

## Overview
Entrega o coração do rag-05 (Build Order 4 do FDD): o StateGraph corretivo com os dois
ciclos limitados — retrieve → grade → `decidir` → {generate | rewrite → retrieve |
web_search} → generate → check_hallucination → {fim | generate}. Esta task carrega o
núcleo dos critérios de aceite 2 e 3: a aresta `decidir` com 3 saídas, os tetos do
ADR-004 como circuit breaker e a prova por contagem do pior caso.

<critical>
- ALWAYS READ the PRD, the TechSpec, and their catalogs (`_user_stories.md`, `_tests.md`) before starting
- REFERENCE TECHSPEC for implementation details — do not duplicate here
- FOCUS ON "WHAT" — describe what needs to be accomplished, not how
- MINIMIZE CODE — show code only to illustrate current structure or problem areas
- TESTS REQUIRED — implement every test case assigned in ## Tests
</critical>

<requirements>
- MUST criar `rag/graph/{state,nodes,edges,build}.py`; o StateGraph é a orquestração da consulta (ADR-001) e consome APENAS os Protocols da task_02.
- Estado MUST conter no mínimo: `question`, `original_question`, `documents`, `answer`, `attempts`, `regeneration_attempts`, `steps`, `web_search_used`, `grounded`, timings por estágio (seções 4 e 5 do FDD).
- Cada nó MUST acumular sua linha em `steps` no formato da seção 5 (ex.: `"retrieve: k=4, 4 docs"`, `"grade: 3 de 4 úteis"`, `"web_search: indisponível"`).
- Aresta `decidir` MUST ter exatamente 3 saídas: documentos aprovados → `generate`; zero documentos e `attempts < 2` → `rewrite`; zero documentos e `attempts == 2` → `web_search` (tetos lidos do config, ADR-004).
- Ciclo de regeneração MUST respeitar `regeneration_attempts <= 2`; estourado o teto, entrega assim mesmo com `grounded=false`.
- Recusa (`refused=true`, sem documento nenhum após degradação) MUST pular a checagem de alucinação e sair com `grounded=false`.
- Falha/ausência do web search NUNCA derruba a execução: registra step, `web_search_used=false`, segue a `generate` com o que houver.
- MUST medir tempos por estágio no estado: `search_s`, `rewrite_s`, `generation_s` (para `timings` do contrato) e `grade_s`, `web_search_s`, `check_s` (para `meta`).
- `build.py` MUST montar o grafo compilado com `recursion_limit` como backstop (estouro vira a exceção `GRAPH_LIMIT` da matriz de erros) e suportar `stream()` para o CLI.
- Invariante do FDD (seção 6) MUST valer por construção: nenhuma execução excede 3 retrieves, 3 gerações e 1 web_search.
- MUST manter mypy limpo; testes só com dublês dos Protocols.
</requirements>

## Subtasks
- [x] 3.1 `state.py` — TypedDict/estado do grafo com contadores, steps e timings
- [x] 3.2 `nodes.py` — retrieve, grade, rewrite, web_search, generate, check_hallucination (cada um com sua linha de `steps` e seu timing)
- [x] 3.3 `edges.py` — `decidir` (3 saídas) e a aresta pós-checagem (fim | regenerate), tetos do config
- [x] 3.4 `build.py` — montagem do StateGraph, entry/exit, recursion_limit, stream()
- [x] 3.5 Tradução do estado final para o shape `Answer` + `meta` (seção 5 do FDD) — `attempts`, `regenerations`, `web_search_used`, `grounded`, `final_question`, `steps`
- [x] 3.6 Testes das arestas (## Tests): 3 casos do `decidir`
- [x] 3.7 Testes dos dois tetos do ADR-004
- [x] 3.8 Teste da degradação web (sem chave e com erro)
- [x] 3.9 Teste de pior caso por contagem (critério 3 do FDD)
- [x] 3.10 Teste do roteamento dos `steps` (caminho curto e caminho longo)

## Implementation Details
Criar: `rag/graph/__init__.py`, `state.py`, `nodes.py`, `edges.py`, `build.py`;
`tests/test_edges.py`, `tests/test_caps.py`, `tests/test_web_degrade.py`,
`tests/test_steps.py` (nomes prováveis da seção 11 do FDD). Consome os Protocols da
task_02 e o config da task_01. Dublês: implementações fake dos seis Protocols com
contadores de chamada — a suíte roda o grafo compilado inteiro sem rede.

Convenções dos irmãos (exploração prévia):
- Seção 5.1 da guideline de camadas, executada pelo ADR-001: `graph/` contém
  `GraphState`, as funções-nó e as arestas condicionais; nós chamam `service/`
  diretamente (sem facade intermediária). As regras de camada valem para `graph/`
  como valiam para `facade/`: nada de print/argparse/sys.exit ali (regras 2.2–2.4).
- Fakes à mão em `tests/fakes.py` no molde do rag-04 (`CountingGeneration` com
  `self.calls`, flags `fail_on_*` para injetar falha), nunca `unittest.mock`.
- Nome de teste é frase-especificação (padrão dos irmãos:
  `test_indice_vazio_e_409_antes_de_qualquer_chamada_paga`); docstring cita o
  critério do FDD por número; anotar `-> None` em toda função de teste (tests entra
  no `files` do mypy).
- Métrica sai pelo RETORNO/estado, nunca por atributo mutável de serviço (precedente
  ADR-007 do rag-03) — os timings por estágio moram no estado do grafo.

### Relevant Files
- `.compozy/tasks/pipeline-corretivo/_techspec.md` — seções 2, 4, 5, 6 (invariantes), 9 (critérios 2 e 3)
- `docs/domains/rag/hld.md` — desenho do grafo no domínio
- `docs/domains/rag/diagrams/mermaid/pipeline-corretivo-state.md` — diagrama de estados oficial do grafo
- `../docs/guidelines/arquitetura-em-camadas.md` — seção 5.1: graph/ é a orquestração
- `docs/guidelines/README.md` — langgraph 1.2.9 pinado

### Dependent Files
- `ask.py`, `rag/presenter/console.py`, `rag/composition.py` (task_04) — consomem `build.py` e o shape Answer/meta
- `serve.py` (task_04) — expõe o grafo via POST /ask

### Related ADRs
- [ADR-001: graph substitui facade na consulta](docs/adrs/generated/RAG/ADR-001-graph-substitui-facade-na-consulta.md) — esta task É a materialização do ADR
- [ADR-004: Tetos explícitos de ciclo no estado](docs/adrs/generated/RAG/ADR-004-tetos-explicitos-de-ciclo-no-estado.md) — tetos nas arestas, testados por unidade
- [ADR-003: LangSmith cloud para tracing do grafo](docs/adrs/generated/RAG/ADR-003-langsmith-cloud-para-tracing-do-grafo.md) — tracing via env, nada quebra sem as variáveis

## Deliverables
- Grafo compilado completo com os dois ciclos limitados e stream() funcional
- Tradução estado final → Answer + meta completo
- Every test case assigned in `## Tests` implemented and passing **(REQUIRED)**

## Tests

Sem `_tests.md` neste workflow — casos inline (dublês dos Protocols, sem chamadas pagas).
Núcleo dos critérios 2 e 3 da seção 9 do FDD:

- [x] `decidir` caso 1: grade aprova ≥1 documento → próximo nó é `generate` (sem rewrite, sem web)
- [x] `decidir` caso 2: grade zera documentos com `attempts < 2` → próximo nó é `rewrite` e `attempts` incrementa
- [x] `decidir` caso 3: grade zera documentos com `attempts == 2` → próximo nó é `web_search` (nunca terceiro rewrite)
- [x] Teto de reescrita: grader dublê que sempre reprova → exatamente 2 rewrites e 3 retrieves, depois web_search
- [x] Teto de regeneração: checker dublê que sempre reprova → exatamente 2 regenerações (3 gerações), entrega com `grounded=false`, sem loop
- [x] Degradação sem chave: web_search indisponível → step `"web_search: indisponível"`, `web_search_used=false`, segue a generate; com zero documentos → `refused=true` e checagem pulada
- [x] Degradação com erro em runtime: dublê web que falha → mesmo comportamento, nenhuma exceção escapa do grafo
- [x] Pior caso por contagem (critério 3): dublês com contadores provam ≤3 chamadas de retrieve, ≤3 de generation, ≤1 de web_search e grades correspondentes às rodadas de retrieve
- [x] Roteamento dos steps — caminho curto: pergunta coberta → `steps` contém retrieve/grade/generate/check e NÃO contém rewrite nem web_search
- [x] Roteamento dos steps — caminho longo: `steps` registra a ordem completa com rewrites e web_search; `final_question` é a query da última rodada; `meta.attempts`/`regenerations` batem com os contadores dos dublês

## Success Criteria
- Every assigned test case implemented and passing
- Critérios 2 e 3 da seção 9 do FDD fechados no que depende de dublês
- `.venv/bin/python -m mypy` sem erro
- Invariante: nenhum caminho do grafo excede 3 retrieves, 3 gerações, 1 web_search

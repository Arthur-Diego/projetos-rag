---
status: completed
title: Serviços LLM atrás de Protocol
type: backend
complexity: medium
---

# Task 2: Serviços LLM atrás de Protocol

## Overview
Entrega a camada `service/` (Build Order 3 do FDD): os seis serviços que o grafo
consome — retrieval, grader, rewrite, web_search, generation e hallucination_check —
cada um atrás de um Protocol, para que a task do grafo e toda a suíte de testes
funcionem com dublês, sem chamada paga. É a fronteira de contrato entre a
infraestrutura LLM e a orquestração.

<critical>
- ALWAYS READ the PRD, the TechSpec, and their catalogs (`_user_stories.md`, `_tests.md`) before starting
- REFERENCE TECHSPEC for implementation details — do not duplicate here
- FOCUS ON "WHAT" — describe what needs to be accomplished, not how
- MINIMIZE CODE — show code only to illustrate current structure or problem areas
- TESTS REQUIRED — implement every test case assigned in ## Tests
</critical>

<requirements>
- MUST criar `rag/service/{retrieval,grader,rewrite,web_search,generation,hallucination_check}.py`, cada serviço com um Protocol tipado que o grafo consome (o grafo NUNCA importa cliente LLM direto).
- Retrieval MUST envolver o repositório FAISS (task_01): embedding da pergunta + busca k, devolvendo documentos com `source`, `page`, `distance`, `excerpt`.
- Grader MUST fazer UMA chamada estruturada POR documento devolvendo `Grade{relevante, motivo}`, com prompt rigoroso ("relevância vaga não conta" — risco 2 do FDD).
- Rewrite MUST reescrever a query preservando a intenção da `original_question` (recebe ambas).
- Web search MUST usar `langchain-tavily` com até 3 resultados convertidos em documentos (`source`=URL, sem `page` nem `distance`); sem `TAVILY_API_KEY` ou com erro/timeout em runtime, MUST sinalizar indisponibilidade SEM lançar exceção (a decisão de steps/meta é do nó, task_03).
- Generation MUST responder APENAS com base nos documentos recebidos; sem documento nenhum, devolve a frase de recusa (`refused=true` no nível do grafo).
- Hallucination check MUST comparar resposta com documentos em chamada estruturada e devolver veredito de fundamentação.
- Chamadas LLM MUST usar gpt-4o-mini / text-embedding-3-small (stack pinada) com timeout de 60s vindo do config; erros de indisponibilidade da OpenAI MUST virar a exceção de serviço indisponível (503 na matriz da seção 6).
- MUST manter mypy limpo; nenhum teste desta task pode tocar rede.
</requirements>

## Subtasks
- [x] 2.1 Protocols dos seis serviços (contratos que o grafo e os dublês implementam)
- [x] 2.2 `retrieval.py` sobre o repositório FAISS
- [x] 2.3 `grader.py` com saída estruturada `Grade{relevante, motivo}` por documento
- [x] 2.4 `rewrite.py` preservando `original_question`
- [x] 2.5 `web_search.py` (Tavily, máx. 3 resultados, degradação sem exceção)
- [x] 2.6 `generation.py` (responde só com os documentos do estado; recusa sem documentos)
- [x] 2.7 `hallucination_check.py` com veredito estruturado
- [x] 2.8 Mapeamento de erros OpenAI → exceção de serviço indisponível (matriz seção 6)
- [x] 2.9 Testes da seção ## Tests com clientes LLM dublês

## Implementation Details
Criar: `rag/service/__init__.py` e os seis módulos. Consumir de task_01: `config.py`
(modelos, timeout, chaves), `exceptions.py`, `domain/models.py`, `repository/`.
Saída estruturada via `with_structured_output` (padrão LangChain 1.x da stack pinada).

Convenções dos irmãos (exploração prévia):
- **Protocol + adaptador concreto no MESMO arquivo**; o adaptador NÃO herda do
  Protocol (conformidade estrutural). `Protocol` sempre, `ABC` nunca.
- **Regra do ADR-006 do rag-04**: NÃO criar Protocol quando o único ponto de troca
  plausível é o modelo, que já chega atrás de interface do LangChain — avaliar caso a
  caso nos seis serviços e registrar a escolha em docstring.
- **Clientes LLM chegam prontos**: o serviço recebe `BaseChatModel`/`Embeddings` já
  construído; as fábricas ficam em `rag/service/openai_models.py`
  (`create_chat_model`, `create_embeddings`) e é lá que moram timeout (60s), retries
  e temperatura, lidos de `RagProperties` — nunca duplicados no serviço.
- **Erro externo**: toda exceção de cliente vira `ServiceUnavailableException` com
  receita na mensagem, via `raise ... from e`.
- **Validação de faixa no construtor** (k 1–20 no serviço de retrieval), não no uso —
  vale para API e CLI ao mesmo tempo.
- **Porta de log** (padrão `IngestionLog`/`NullIngestionLog` do rag-04): consumidores
  recebem `log: X | None = None` e usam objeto nulo — reaproveitar essa ideia para a
  trilha `steps` sem violar a regra 2.3 (só presenter escreve).
- Referências: `../rag-03-hybrid-rerank/rag/service/` (checked out; retrieval/ como
  subpacote é precedente com ADR) e
  `git show origin/feat/rag-04-multimodal-docs:rag-04-multimodal-docs/rag/service/generation_service.py`
  (molde exato de Protocol + adapter + erro).

### Relevant Files
- `.compozy/tasks/pipeline-corretivo/_techspec.md` — seções 4 (fluxos), 6 (matriz de erros), 8 (stack)
- `docs/domains/rag/hld.md` — papel de cada serviço na arquitetura
- `../docs/guidelines/arquitetura-em-camadas.md` — service não conhece presenter/API
- `../rag-03-hybrid-rerank/rag/service/` — padrão de Protocol + injeção dos irmãos

### Dependent Files
- `rag/graph/nodes.py` (task_03) — cada nó consome um Protocol daqui
- `rag/composition.py` (task_04) — instancia as implementações reais
- `tests/*` (tasks 03 e 04) — dublês implementam os Protocols daqui

### Related ADRs
- [ADR-001: graph substitui facade na consulta](docs/adrs/generated/RAG/ADR-001-graph-substitui-facade-na-consulta.md) — serviços são consumidos pelos nós do grafo
- [ADR-004: Tetos explícitos de ciclo no estado](docs/adrs/generated/RAG/ADR-004-tetos-explicitos-de-ciclo-no-estado.md) — serviços não controlam ciclo; isso é das arestas

## Deliverables
- Seis serviços atrás de Protocol, mypy limpo
- Mapeamento de erros OpenAI → exceções da matriz de erros
- Every test case assigned in `## Tests` implemented and passing **(REQUIRED)**

## Tests

Sem `_tests.md` neste workflow — casos inline (dublês, sem chamadas pagas):

- [x] Grader com cliente estruturado dublê: documento relevante → `Grade(relevante=True)` mantido; irrelevante → descartado; resposta do dublê mapeada campo a campo (`relevante`, `motivo`)
- [x] Rewrite com dublê: recebe query atual E `original_question`; devolve query nova não vazia e diferente da atual
- [x] Web search sem `TAVILY_API_KEY` no config → resultado "indisponível" sem exceção e sem tentativa de rede
- [x] Web search com cliente dublê que lança timeout → resultado "indisponível" sem exceção propagada
- [x] Web search com dublê devolvendo 5 resultados → truncado em 3 documentos, `source`=URL, sem `page`/`distance`
- [x] Generation com documentos dublês → prompt contém somente os documentos passados; sem documentos → frase de recusa
- [x] Hallucination check com dublê: veredito fundamentado/não fundamentado mapeado corretamente
- [x] Cliente dublê lançando erro de indisponibilidade → exceção de serviço indisponível do projeto (a que vira 503)

## Success Criteria
- Every assigned test case implemented and passing
- `.venv/bin/python -m mypy` sem erro (critério 1 do FDD, parcial)
- Grafo (task_03) consegue rodar inteiro com dublês destes Protocols
- Nenhum teste depende de rede, chave ou LangSmith

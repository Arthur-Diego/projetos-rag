### Grafo LangGraph do pipeline corretivo (estado, ciclos e tetos)

Máquina de estados do `StateGraph` da feature `pipeline-corretivo`: o ciclo de correção
da busca (`grade` reprova, `rewrite` e volta a `retrieve`), o desvio para `web_search`
depois de esgotadas as reescritas e o ciclo de regeneração após a checagem de alucinação.
Os dois tetos do ADR-004 (`attempts <= 2` e `regeneration_attempts <= 2`) estão nas
arestas, e a degradação honesta do `web_search` sem `TAVILY_API_KEY` está na nota.

```mermaid
stateDiagram-v2
    direction TB

    %% Nós do grafo (rag/graph/nodes.py)
    state "retrieve — busca k documentos no índice FAISS" as retrieve
    state "grade — 1 chamada estruturada por documento" as grade
    state "rewrite — reescreve a query, mantém original_question" as rewrite
    state "web_search — Tavily, até 3 resultados como documentos" as webSearch
    state "generate — responde apenas com os documentos do estado" as generate
    state "check_hallucination — compara resposta e documentos" as checkHalluc

    %% Arestas condicionais (rag/graph/edges.py): decidir (pós-grade),
    %% decidir_checagem (pós-generate) e verificar_fundamentacao (pós-check)
    state decidir <<choice>>
    state decidir_checagem <<choice>>
    state verificar_fundamentacao <<choice>>

    [*] --> retrieve

    retrieve --> grade
    grade --> decidir

    decidir --> generate : há documentos relevantes (caminho curto)
    decidir --> rewrite : nenhum documento relevante e attempts < 2
    decidir --> webSearch : nenhum documento relevante e attempts == 2 (teto de reescrita)

    rewrite --> retrieve : attempts + 1 (no máximo 2 reescritas)
    webSearch --> generate : 1 única busca web por execução

    generate --> decidir_checagem
    decidir_checagem --> checkHalluc : refused = false
    decidir_checagem --> [*] : refused = true — checagem pulada, grounded = false

    checkHalluc --> verificar_fundamentacao
    verificar_fundamentacao --> [*] : fundamentada — grounded = true
    verificar_fundamentacao --> generate : não fundamentada e regeneration_attempts < 2
    verificar_fundamentacao --> [*] : teto de regeneração estourado — entrega com grounded = false

    note left of retrieve
      Invariantes do ADR-004, verificados por teste de unidade sem API paga.
      attempts <= 2, ou seja, no máximo 3 rodadas de retrieve + grade.
      regeneration_attempts <= 2, ou seja, no máximo 3 gerações.
      recursion_limit do LangGraph é apenas backstop (500 GRAPH_LIMIT).
    end note

    note right of webSearch
      Degradação sem TAVILY_API_KEY ou em erro/timeout do Tavily.
      O nó registra o step web_search indisponível,
      marca meta.web_search_used = false e segue para generate
      com os documentos que houver. Sem documento nenhum,
      generate devolve a frase de recusa com refused = true.
      Recusa também ocorre COM documentos, quando o modelo
      devolve a frase de recusa (contexto insuficiente) —
      nesse caso hits sai não vazio.
      A falha do fallback nunca vira erro HTTP.
    end note
```

Legenda: losangos são as arestas condicionais do grafo; os rótulos das transições trazem
a condição avaliada sobre o estado. Toda execução termina em `[*]` com `meta.steps` não
vazio, `meta.attempts` entre 0 e 2 e `meta.regenerations` entre 0 e 2.

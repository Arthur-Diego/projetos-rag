### Sequência do `POST /ask` ponta a ponta

Caminho completo de uma pergunta: validação na borda, carga do índice FAISS (com o 409
quando o índice não existe), execução do grafo LangGraph com os dois ciclos, chamadas à
OpenAI e ao Tavily, e a resposta 200 `Answer` com `meta.steps`. O mesmo fluxo vale para
`ask.py`, que roda o grafo com `stream()` e imprime cada nó.

```mermaid
sequenceDiagram
    autonumber
    actor cliente as Cliente — frontend ou ask.py
    participant api as FastAPI serve.py
    participant repo as FaissRepository — data/faiss/
    participant grafo as LangGraph StateGraph
    participant svc as Serviços rag/service
    participant openai as OpenAI — gpt-4o-mini e embeddings
    participant tavily as Tavily — busca web

    cliente->>api: POST /ask com question e options.k
    api->>api: valida question não vazia e k entre 1 e 20

    alt validação falha
        api-->>cliente: 422 Problem (VALIDATION_ERROR)
    else entrada válida
        api->>repo: carregar índice de data/faiss/
        alt índice ausente ou vazio
            repo-->>api: índice não encontrado
            api-->>cliente: 409 Problem — rode a ingestão (POST /ingest)
        else índice carregado
            repo-->>api: VectorStore pronto
            api->>grafo: invoke com question, original_question, attempts 0, regeneration_attempts 0, steps vazio

            loop ciclo de busca — no máximo 3 rodadas (attempts <= 2)
                grafo->>svc: retrieve
                svc->>openai: embedding da pergunta
                openai-->>svc: vetor da pergunta
                svc->>repo: similarity_search com k
                repo-->>svc: k documentos com distance
                svc-->>grafo: docs e step retrieve

                grafo->>svc: grade
                svc->>openai: 1 chamada estruturada Grade por documento
                openai-->>svc: relevante e motivo
                svc-->>grafo: documentos aprovados e step grade

                alt há documentos relevantes
                    Note over grafo: aresta decidir segue para generate
                else sem documentos e attempts < 2
                    grafo->>svc: rewrite
                    svc->>openai: reescreve a query preservando a intenção
                    openai-->>svc: nova question
                    svc-->>grafo: attempts + 1, volta a retrieve
                else tentativas locais esgotadas
                    grafo->>svc: web_search
                    alt TAVILY_API_KEY presente e chamada ok
                        svc->>tavily: busca com até 3 resultados
                        tavily-->>svc: resultados web
                        svc-->>grafo: documentos com source igual à URL, web_search_used = true
                    else sem chave, erro ou timeout
                        svc-->>grafo: step web_search indisponível, web_search_used = false
                    end
                end
            end

            loop ciclo de geração — no máximo 3 gerações (regeneration_attempts <= 2)
                grafo->>svc: generate
                svc->>openai: responde apenas com os documentos do estado
                openai-->>svc: texto da resposta
                svc-->>grafo: text, refused e step generate

                alt refused = true (nenhum documento)
                    Note over grafo: recusa pula a checagem, grounded = false
                else resposta com conteúdo
                    grafo->>svc: check_hallucination
                    svc->>openai: chamada estruturada comparando resposta e documentos
                    openai-->>svc: fundamentada sim ou não
                    alt fundamentada
                        Note over grafo: grounded = true, fim do grafo
                    else não fundamentada e regeneration_attempts < 2
                        Note over grafo: regeneration_attempts + 1, volta a generate
                    else teto de regeneração estourado
                        Note over grafo: entrega mesmo assim com grounded = false
                    end
                end
            end

            grafo-->>api: estado final com text, hits, tempos e trilha steps
            api-->>cliente: 200 Answer com text, refused, hits, timings e meta.steps
        end
    end

    Note over api,openai: OpenAI fora do ar ou timeout de 60s vira 503 SERVICE_UNAVAILABLE;<br/>OPENAI_API_KEY ausente vira 500 CONFIG_MISSING na montagem.
```

Legenda: setas cheias são chamadas, setas tracejadas são respostas. Os dois `loop` são os
ciclos do grafo, limitados pelos tetos do ADR-004; a falha do Tavily é engolida e vira
step, nunca status HTTP.

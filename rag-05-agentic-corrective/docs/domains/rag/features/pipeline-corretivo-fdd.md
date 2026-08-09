### FDD: pipeline-corretivo (RAG agêntico corretivo ponta a ponta)

Versão: 1.0
Data: 2026-08-08
Responsável: Arthur (magnatadevs@gmail.com)

> PRD da feature: `.compozy/tasks/pipeline-corretivo/_prd.md`. Terreno: HLD do domínio
> rag e ADRs 001 a 005. Documento gerado em modo autônomo autorizado (08/08/2026);
> ratificação no fechamento do run.

---

### 1. Contexto e motivação técnica

Os projetos 1 a 4 executam busca e geração em linha reta: quando a busca traz lixo, o
LLM responde com base em lixo. Esta feature constrói o pipeline inteiro do rag-05: um
grafo de estado LangGraph que julga cada documento recuperado (grading), reescreve a
pergunta e volta a buscar quando o corpus falha, cai para busca web depois de esgotar
as tentativas locais e checa a fundamentação da resposta antes de entregar (CRAG).

Encaixe no HLD: implementa todos os componentes do HLD do domínio rag, com a camada
`graph/` no lugar de `facade/` na consulta (ADR-001), índice FAISS persistido
(ADR-002), tracing LangSmith (ADR-003), tetos de ciclo (ADR-004) e a API do contrato
compartilhado (ADR-005).

Atores: Arthur via CLI (`ask.py`, `ingest.py`), frontend genérico via API HTTP.

Suposições e restrições:
- `.env` tem `OPENAI_API_KEY` e as variáveis do LangSmith; `TAVILY_API_KEY` pode estar
  ausente e o sistema degrada sem erro (risco 3 do HLD).
- Contrato compartilhado 1.2.0 é lei; nenhum campo novo fora de `Answer.meta`.
- Corpus de estudo deliberadamente incompleto, em `pdfs/`.

---

### 2. Objetivos técnicos

- Grafo com dois ciclos limitados: nenhuma execução ultrapassa 3 rodadas de
  retrieve+grade (1 original + 2 reescritas) nem 3 gerações (1 + 2 regenerações).
  Invariante do ADR-004, verificado por teste de unidade sem API paga.
- Pergunta bem coberta pelo corpus percorre o caminho curto (retrieve, grade,
  generate, check) sem reescrita e sem web. Medida: lista `steps` da resposta.
- Pergunta fora do corpus dispara pelo menos 1 rewrite e termina em web_search (ou
  degradação honesta sem chave). Medida: `steps` e `meta.web_search_used`.
- Toda resposta declara sua fundamentação (`meta.grounded`) e seu caminho
  (`meta.steps`), sem quebrar nenhum consumidor da 1.2.0.
- Embeddings do corpus pagos uma vez: segunda execução de `ask.py`/`serve.py` carrega
  `data/faiss/` sem reingestão. Medida: tempo de carga e ausência de chamadas de
  embedding de corpus (visível no LangSmith).
- `mypy` e `pytest` limpos, sem chamadas pagas na suíte.

---

### 3. Escopo e exclusões

**Incluído**
- Pacotes `rag/` completos: `config.py`, `exceptions.py`, `domain/models.py`,
  `graph/` (estado, nós, arestas, montagem), `service/` (retrieval, grader, rewrite,
  web_search, generation, hallucination_check), `repository/` (FAISS persistido),
  `facade/` (IngestionFacade), `presenter/` (ConsoleReporter e JsonPresenter),
  `rag/api/` (camada HTTP no padrão do rag-04, com `serve.py` magro), `composition.py`
  na raiz.
- Entrypoints: `ingest.py`, `ask.py` (com `stream()` do grafo visível), `serve.py`
  (FastAPI com as 4 rotas da 1.2.0).
- Suíte pytest com dublês e mypy configurado no `pyproject.toml`.
- `.env.example`, `requirements.txt` pinado pela stack confirmada.
- Corpus de estudo em `pdfs/` (reaproveitado do rag-01, ver seção 4).

**Excluído**
- Checkpointer/memória entre execuções e grading condicional por score (exercícios 2 e
  3 do guia, features futuras).
- Histórico de conversa (`history` fora de `features` em `/capabilities`).
- Evolução do contrato compartilhado (a 1.2.0 comporta os extras em `meta`).
- `reset.py`: apagar `data/faiss/` manualmente ou reingerir cobre o caso neste projeto.
- Citações por afirmação (`citations` fica ausente; padrão do rag-02, não daqui).

---

### 4. Fluxos detalhados e diagramas

**Fluxo principal (pergunta coberta pelo corpus)**
- Cliente chama `POST /ask` (ou `ask.py "pergunta"`). Validação: `question` não vazia,
  `k` dentro de 1 a 20 (default 4).
- Índice FAISS é carregado de `data/faiss/`; ausente, a rota devolve 409.
- Grafo inicia com `question`, `original_question`, `attempts=0`,
  `regeneration_attempts=0`, `steps=[]`.
- Nó `retrieve`: busca k documentos; acumula `steps: ["retrieve: k=4, 4 docs"]`.
- Nó `grade`: uma chamada estruturada por documento (`Grade{relevante, motivo}`);
  mantém só os relevantes; `steps: ["grade: 3 de 4 úteis"]`.
- Aresta `decidir`: há documentos, segue a `generate`.
- Nó `generate`: responde APENAS com base nos documentos do estado.
- Nó `check_hallucination`: chamada estruturada compara resposta com documentos;
  fundamentada, entrega.
- Resposta 200 `Answer`: `text`, `refused=false`, `hits` (documentos aprovados no
  grading, com `source`, `page`, `distance`, `excerpt`), `timings`
  (`search_s`, `rewrite_s` quando houve, `generation_s`), `meta` (seção 5).

**Fluxos alternativos e exceções**
- **Corpus não cobre**: `grade` zera os documentos; `decidir` manda a `rewrite`
  (`attempts+1`), que reescreve a query mantendo `original_question`, e volta a
  `retrieve`. No máximo 2 vezes.
- **Tentativas esgotadas**: `decidir` desvia a `web_search` (Tavily, até 3 resultados
  convertidos em documentos com `source` = URL, sem `page` nem `distance`); segue a
  `generate`.
- **Tavily ausente ou erro**: o nó registra `steps: ["web_search: indisponível"]`,
  `meta.web_search_used=false`, e segue a `generate` com os documentos que houver.
  Sem documento nenhum, `generate` responde a frase de recusa e `refused=true`.
  NUNCA erro HTTP por causa do fallback.
- **Resposta não fundamentada**: `check_hallucination` reprova, `regeneration_attempts+1`
  e volta a `generate` (máximo 2). Estourado o teto, entrega mesmo assim com
  `meta.grounded=false`.
- **Recusa**: `refused=true` implica `citations` ausente e checagem de alucinação
  pulada (recusa não precisa de fundamentação). Dois gatilhos: ausência de documentos
  no estado, OU o modelo devolver a frase de recusa mesmo com documentos (contexto
  insuficiente para concluir) — neste segundo caso `hits` sai não vazio.
- **Ingestão** (`POST /ingest` ou `ingest.py`): PyPDFLoader sobre `pdfs/`, split
  (chunk_size 1000, overlap 150, defaults expostos em `/capabilities`), embeddings,
  índice FAISS reconstruído e salvo em `data/faiss/` (substitui o anterior). Devolve
  `IngestionReport`.

**Diagramas**
- Gerados no Passo 5 do fluxo em `docs/domains/rag/diagrams/`: estado do grafo
  (ciclos e tetos) e sequência do /ask.

---

### 5. Contratos públicos (assinaturas, endpoints, headers, exemplos)

Todos os contratos HTTP são os da 1.2.0 publicada em `../docs/contracts/rag-api.yaml`.
Nenhuma rota, campo obrigatório ou status novo. Extras do projeto vão em `Answer.meta`
(o próprio contrato prevê: "rota escolhida, ciclos do grafo, saltos").

**POST /ask**
- Tipo: endpoint
- Rota: `POST /ask`
- Semântica de status:
  - 200: resposta com evidência
  - 409: índice vazio, rode a ingestão
  - 422: `k` fora de 1 a 20, ou `question` vazia
  - 500: configuração ausente (ex.: `OPENAI_API_KEY`)
  - 503: OpenAI fora do ar

**Exemplo de requisição**
```json
{ "question": "Quem é o professor de Poções?", "options": { "k": 4 } }
```

**Exemplo de resposta**
```json
{
  "text": "O professor de Poções é Severo Snape.",
  "refused": false,
  "hits": [
    { "source": "j-k-rowling-1-harry-potter-e-a-pedra-filosofal.pdf", "page": 102,
      "distance": 0.31, "excerpt": "Snape, o mestre de Poções..." }
  ],
  "timings": { "search_s": 0.42, "generation_s": 1.8 },
  "meta": {
    "steps": ["retrieve: k=4, 4 docs", "grade: 3 de 4 úteis", "generate",
               "check: fundamentada"],
    "attempts": 0,
    "regenerations": 0,
    "web_search_used": false,
    "grounded": true,
    "final_question": "Quem é o professor de Poções?"
  }
}
```

Semântica dos campos de `meta` (`steps`, `attempts`, `regenerations`,
`web_search_used`, `grounded` e `final_question` sempre presentes na resposta 200;
os tempos de estágio são omitidos quando o estágio não rodou — regra de omissão da
1.2.0: ausente quando não rodou, nunca zero):
- `steps`: lista ordenada dos nós executados, com resumo de 1 linha por nó.
- `attempts`: reescritas de query executadas (0 a 2).
- `regenerations`: regenerações pós-checagem (0 a 2).
- `web_search_used`: o nó web contribuiu com documentos.
- `grounded`: a checagem de alucinação aprovou a resposta entregue. `false` quando o
  teto de regeneração estourou. Quando `refused=true`, `grounded` vem `false` e a
  checagem não roda.
- `final_question`: a query da última rodada de retrieve (igual à original quando não
  houve reescrita).
- `grade_s`, `web_search_s`, `check_s` (números, segundos): tempos dos estágios que o
  contrato não prevê em `timings`; `timings` fica com `search_s`, `rewrite_s`,
  `generation_s`. Presentes apenas quando o estágio rodou (ex.: caminho curto sai sem
  `web_search_s`; recusa sai sem `check_s`).

**POST /ingest**
- Tipo: endpoint
- Rota: `POST /ingest`; corpo opcional `{ "options": { "chunk_size": 1000, "chunk_overlap": 150 } }`
- Semântica de status: 200 `IngestionReport`; 422 parâmetro inválido (overlap >= size)
  ou `pdfs/` vazio; 500 configuração; 503 OpenAI fora do ar.

**Exemplo de resposta**
```json
{ "pages": 264, "chunks": 590, "chunk_size": 1000, "chunk_overlap": 150,
  "previous_chunks": 590, "seconds": 41.2 }
```

**GET /health**
- Tipo: endpoint
- Semântica: 200 com o processo de pé; `status="ok"` com índice carregável,
  `status="degraded"` sem índice (frontend mostra "rode a ingestão"). Campos:
  `project`, `indexed_chunks`, `embedding_model`, `embedding_dimensions`. O 503 do
  contrato é honrado quando o diretório do índice está ilegível (OSError) — decisão
  registrada na validação: o contrato vence (`docs/domains/rag/postman/divergencias.md`).

**GET /capabilities**
- Tipo: endpoint
- Semântica: 200 com `features: ["ask", "ingest"]` e `parameters`: `k` (integer,
  default 4, 1 a 20), `chunk_size` e `chunk_overlap` (`applies_to: ["ingest"]`).

**CLI**
- `ask.py "pergunta" [--k 4]`: roda o grafo com `stream()`, imprimindo cada nó; ao
  final o presenter mostra resposta, hits e o caminho `steps`.
- `ingest.py`: ingere `pdfs/` e imprime o relatório.

Limites: sem rate limit (local); timeout de 60s por chamada de LLM; payloads pequenos.

---

### 6. Erros, exceções e fallback

Matriz de erros:

| Condição | Tratamento | Notas |
| --- | --- | --- |
| Índice ausente no /ask | 409 `Problem` com instrução de rodar a ingestão | CLI: mensagem equivalente e exit code 1 |
| `k` fora de 1 a 20 ou `question` vazia | 422 `Problem` | validação antes do grafo |
| `OPENAI_API_KEY` ausente | 500 `Problem` `code=CONFIG_MISSING` | detectada na montagem |
| OpenAI indisponível/timeout | 503 `Problem` `code=SERVICE_UNAVAILABLE` | envolve retrieve (embedding da pergunta), grade, rewrite, generate, check |
| Tavily ausente (sem chave) | degradação: `steps` registra, `web_search_used=false`, segue com o que há | nunca vira status HTTP |
| Tavily erro/timeout em runtime | idem acima | erro engolido e registrado no step |
| `pdfs/` vazio na ingestão | 422 `Problem` com instrução | CLI: mensagem e exit 1 |
| overlap >= chunk_size | 422 `Problem` | mesma regra dos projetos 1 a 4 |
| Teto do LangGraph (`recursion_limit`) | 500 `Problem` `code=GRAPH_LIMIT` | backstop; não deve ocorrer com os tetos do ADR-004 |

Estratégias de resiliência: timeout de 60s por chamada LLM; sem retry automático
(retry manual é decisão de quem estuda o custo); tetos do ADR-004 como circuit breaker
dos ciclos.

Política de fallback: corpus primeiro; web só após esgotar reescritas; sem web, resposta
honesta com `refused=true` (sem documento) ou `grounded=false` (teto de regeneração).

Invariantes:
- Nenhuma execução excede 3 retrieves, 3 gerações e 1 busca web.
- `refused=true` implica `citations` ausente e `hits` possivelmente vazio.
- Falha do fallback web nunca derruba a requisição.
- Resposta 200 sempre carrega `meta.steps` não vazio.

---

### 7. Observabilidade

**Métricas** (derivadas de `meta` e `timings` de cada resposta)
- `attempts`, `regenerations`, `web_search_used`, `grounded` por pergunta.
- Tempos por estágio: `search_s`, `rewrite_s`, `generation_s` (contrato) e `grade_s`,
  `web_search_s`, `check_s` (meta).

**Logs**
- CLI: `stream()` do LangGraph imprime cada nó ao executar; presenter fecha com o
  resumo do caminho. API: log padrão do uvicorn.

**Tracing**
- LangSmith via env (`LANGSMITH_TRACING=true`, `LANGSMITH_PROJECT`): cada execução do
  grafo vira um trace com os nós como spans, sem amostragem (volume de estudo).
  Sem as variáveis, o tracing fica desligado e nada quebra (ADR-003).

**Dashboards e alertas**
- Painel do LangSmith do projeto; sem alertas (local).

---

### 8. Dependências e compatibilidade

| Componente | Versão mínima | Observações |
| --- | --- | --- |
| python | 3.12 | venv obrigatório, sem pip de sistema |
| langchain | 1.3.14 (pinada) | stack confirmada em `docs/guidelines/README.md` |
| langgraph | 1.2.9 (pinada) | StateGraph, arestas condicionais |
| langchain-openai | 1.4.1 (pinada) | gpt-4o-mini + text-embedding-3-small |
| langchain-community | 0.4.2 (pinada) | PyPDFLoader |
| langchain-text-splitters | 1.1.2 (pinada) | RecursiveCharacterTextSplitter |
| faiss-cpu | 1.14.3 (pinada) | índice em `data/faiss/` (ADR-002) |
| langchain-tavily | 0.2.18 (pinada) | opcional em runtime (degrada sem chave) |
| pypdf | 6.14.2 (pinada) | loader |
| fastapi + uvicorn | 0.141.1 / 0.52.1 | contrato 1.2.0 |
| mypy / pytest | 2.3.0 / 9.1.1 | qualidade obrigatória |

**Garantias de compatibilidade**
- Resposta é superconjunto estrito da 1.2.0: consumidores existentes ignoram `meta`.
- `options` ignora chaves desconhecidas (regra do contrato).
- Suíte de testes não depende de rede, de chaves nem do LangSmith.

---

### 9. Critérios de aceite técnicos

1. `.venv/bin/python -m mypy` termina sem erro.
2. `.venv/bin/python -m pytest` verde, sem chamadas pagas: cobre a aresta `decidir`
   (3 casos), os dois tetos do ADR-004, a degradação do web_search sem chave, o
   roteamento dos `steps` e o shape da resposta (meta completo, timings do contrato).
3. Teste de pior caso prova por contagem com dublês que uma pergunta executa no máximo
   3 retrieves, 3 gerações, 1 web_search e os grades correspondentes (invariante 1).
4. `ingest.py` sobre o corpus de estudo cria `data/faiss/` e reporta `chunks > 0`;
   execução seguinte de `ask.py` responde sem reingerir (índice carregado do disco).
5. Pergunta coberta pelo corpus: resposta com `refused=false`, `hits` não vazio e
   `meta.steps` sem `rewrite` e sem `web_search` (caminho curto), em execução real.
6. Pergunta fora do corpus: `meta.attempts >= 1` e, sem `TAVILY_API_KEY`,
   `web_search_used=false` com resposta honesta (`refused=true` ou `grounded=false`),
   sem exceção, em execução real.
7. Coleção Postman do domínio roda verde via newman contra o serviço local: /health,
   /capabilities, /ask 409 antes da ingestão, /ingest 200, /ask 200 depois, 422 de
   validação.
8. Com `LANGSMITH_TRACING=true`, uma execução real aparece como trace no projeto
   configurado (evidência: URL do run ou listagem do SDK).

---

### 10. Riscos e mitigação

### Ciclo sem saída consome créditos (erro nº 7 do guia)

- **Probabilidade:** média
- **Impacto:** custo direto na conta OpenAI
- **Mitigação:**
    - Tetos em `config.py` aplicados nas arestas (ADR-004), testados por unidade
    - `recursion_limit` do LangGraph como backstop com erro explícito
- **Plano de contingência:** derrubar o processo; auditar caminho no LangSmith

### Grader descalibrado

- **Probabilidade:** média
- **Impacto:** permissivo devolve lixo; rigoroso encarece indo à web sem precisar
- **Mitigação:**
    - Saída estruturada com prompt rigoroso ("relevância vaga não conta")
    - Corpus de estudo com casos dos dois lados (coberto e não coberto)
- **Plano de contingência:** calibrar prompt em branch `exp/grader`

### Tavily ausente na primeira rodada real

- **Probabilidade:** alta (chave ainda não provisionada)
- **Impacto:** caminho longo termina degradado em vez de com resposta da web
- **Mitigação:**
    - Degradação de primeira classe (seção 6), coberta por teste com dublê
    - Critério 6 valida o comportamento degradado, não o ideal
- **Plano de contingência:** autor adiciona `TAVILY_API_KEY` e o critério 6 é
  reexecutado no caminho ideal, sem mudança de código

### Deserialização do índice FAISS (pickle)

- **Probabilidade:** baixa
- **Impacto:** `load_local` exige `allow_dangerous_deserialization=True`
- **Mitigação:**
    - Índice gerado e consumido localmente pelo próprio projeto (ADR-002)
    - Comentário no código na única linha que liga a flag
- **Plano de contingência:** apagar `data/faiss/` e reingerir

---

### 11. Sequenciamento de implementação (Build Order)

| Ordem | Etapa | Depende de | Componentes/arquivos prováveis | Critérios que fecha (da seção 9) |
| --- | --- | --- | --- | --- |
| 1 | Fundamentos do pacote | - | `rag/config.py`, `rag/exceptions.py`, `rag/domain/models.py`, `requirements.txt`, `.env.example`, `pyproject.toml` | 1 (parcial) |
| 2 | Repositório FAISS + ingestão | 1 | `rag/repository/faiss_adapter.py`, `rag/facade/ingestion.py`, `ingest.py`, corpus em `pdfs/` | 4 |
| 3 | Serviços LLM atrás de Protocol | 1 | `rag/service/{retrieval,grader,rewrite,web_search,generation,hallucination_check}.py` | 2 (parcial) |
| 4 | Grafo: estado, nós, arestas, montagem | 2, 3 | `rag/graph/{state,nodes,edges,build}.py` | 2, 3 |
| 5 | Presenter + CLI ask | 4 | `rag/presenter/console.py`, `ask.py`, `rag/composition.py` | 5, 6 |
| 6 | API FastAPI (4 rotas + Problem) | 4 | `serve.py` | 7 (parcial) |
| 7 | Suíte de testes | 3, 4, 6 | `tests/test_edges.py`, `tests/test_caps.py`, `tests/test_web_degrade.py`, `tests/test_api_shapes.py` | 1, 2, 3 |
| 8 | Observabilidade + validação real | 5, 6 | `.env` (LangSmith), coleção Postman, execução real | 5, 6, 7, 8 |

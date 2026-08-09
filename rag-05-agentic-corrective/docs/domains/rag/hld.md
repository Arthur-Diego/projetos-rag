### HLD: rag-05-agentic-corrective (domínio rag)

Versão: 1.0
Data: 2026-08-08
Responsável: Arthur (magnatadevs@gmail.com)

> Entrevista conduzida no dd-greenfield em 08/08/2026. Etapas 1 a 3 confirmadas pelo
> autor; a partir da etapa 4 o autor delegou as decisões ao fluxo (regra determinística
> com registro de motivo). O log completo de decisões está no relatório do run em
> `docs/agents/`.

---

### Objetivo técnico

Substituir o pipeline linear busca→resposta dos projetos 1 a 4 por um grafo de estado
com ciclos (LangGraph) que avalia a qualidade da própria recuperação (grading por
documento), reescreve a query quando a busca falha, cai para busca web após esgotar as
tentativas locais e checa alucinação antes de entregar (padrão CRAG, Corrective RAG
2024). O problema endereçado: um pipeline em linha reta responde com base em lixo
quando o corpus não cobre a pergunta, porque todo vector store devolve os k mais
próximos mesmo quando o mais próximo é péssimo.

Dependências com outros sistemas
- OpenAI: `gpt-4o-mini` (geração, grading, reescrita, checagem) e
  `text-embedding-3-small` (embeddings)
- Tavily: busca web do nó de fallback
- LangSmith: tracing do grafo na nuvem
- Frontend genérico (`../frontend/`): consome a API via contrato compartilhado
  `../docs/contracts/rag-api.yaml`

---

### Arquitetura geral

Arquitetura em camadas do workspace com a adaptação registrada na seção 5.1 da
guideline: na consulta, `graph/` substitui `facade/`, porque o `StateGraph` já é a
orquestração e uma QueryFacade sobre ele seria camada vazia. Os nós do grafo chamam
`service/` diretamente. A ingestão continua linear (sem ciclo) e mantém a
`IngestionFacade` clássica. Todo o resto segue o padrão dos projetos 1 a 4: `config`,
`domain`, `service`, `repository`, `presenter`, `exceptions`, composition root.

Ambiente de implantação
- Local (WSL2), venv, sem containers: o FAISS é in-process
- API HTTP em `127.0.0.1:8080` via uvicorn, mesmo endereço dos projetos anteriores

Tecnologias principais
- LangGraph 1.2.9 (StateGraph, arestas condicionais, ciclos)
- LangChain 1.3.14 + langchain-openai 1.4.1
- faiss-cpu 1.14.3 (vector store in-process, índice persistido em `data/faiss/`)
- langchain-tavily 0.2.18 (nó web_search)
- FastAPI 0.141.1 + uvicorn 0.52.1 (contrato compartilhado)
- pypdf 6.14.2 + PyPDFLoader (ingestão, mesmo loader do rag-01)

Padrões adotados
- Grafo de estado com condição de saída explícita em todo ciclo (limites no estado)
- Saída estruturada (Pydantic) em todo avaliador LLM: `Grade` e checagem de alucinação
  devolvem booleano tipado, nunca prosa
- `typing.Protocol` + composition root; `NamedTuple` para objetos de valor
- mypy obrigatório

---

### Componentes e responsabilidades

| Componente | Responsabilidades | Dependências |
| ----------- | ----------------- | ------------ |
| `graph/` (QueryGraph) | Montar o StateGraph: nós retrieve, grade, rewrite, web_search, generate, check_hallucination; TRÊS arestas condicionais: `decidir` (pós-grade), `decidir_checagem` (pós-generate, desvia a recusa da checagem) e `verificar_fundamentacao` (pós-check_hallucination) | `service/`, `config` |
| `GraphState` | Contrato do grafo: `question`, `original_question`, `documents`, `answer`, `refused`, `attempts`, `regeneration_attempts`, `web_search_used`, `grounded`, `steps` (acumulado com `operator.add`) e seis canais de tempo (`search_s`, `rewrite_s`, `generation_s`, `grade_s`, `web_search_s`, `check_s`, reducer `sum_seconds`: "não rodou" = chave ausente) | typing |
| `service/RetrievalService` | Buscar k documentos no índice | `repository/` |
| `service/GraderService` | Julgar relevância documento a documento, saída estruturada `Grade` | OpenAI |
| `service/RewriteService` | Reescrever a query preservando `original_question` | OpenAI |
| `service/WebSearchService` | Busca web e conversão dos resultados em documentos | Tavily |
| `service/GenerationService` | Gerar a resposta fundamentada nos documentos do estado | OpenAI |
| `service/HallucinationCheckService` | Comparar resposta com documentos, saída estruturada | OpenAI |
| `facade/IngestionFacade` | Ingestão linear: PyPDFLoader, split, embeddings, persistir índice | `repository/`, OpenAI |
| `repository/` (FaissAdapter) | Índice FAISS in-process; `save_local`/`load_local` em `data/faiss/` | faiss-cpu |
| `presenter/` (ConsoleReporter, JsonPresenter) | ConsoleReporter: saída CLI com o caminho percorrido (`steps`); JsonPresenter: serialização HTTP com regra de omissão (opcional ausente é omitido, nunca null) | `domain` |
| `rag/api/` + `serve.py` magro | Camada HTTP no padrão do rag-04: `app.py` (fábrica), `dependencies.py` (caches de escopo de processo), `descriptor.py`, `error_handlers.py` (exceção → Problem), `schemas.py`, `routes/{ask,ingest,meta}.py`; `serve.py` só publica o app | `graph/`, `facade/`, `presenter/` |
| `ingest.py`, `ask.py` | Entrypoints CLI; montagem em `composition.py` | tudo acima |
| `config.py` (RagProperties) | `.env`: chaves, limites de ciclo, k, modelo | python-dotenv |

---

### Fluxo de requisições e de dados

**Fluxo de requisição** (POST /ask ou `ask.py`)
- Pergunta entra, índice FAISS é carregado de `data/faiss/`
- `retrieve`: busca k documentos
- `grade`: filtra documento a documento (k chamadas de LLM, saída estruturada)
- Aresta `decidir`: com documentos úteis vai a `generate`; sem documentos e
  `attempts >= 2` vai a `web_search`; senão vai a `rewrite`
- `rewrite`: reescreve a query e volta a `retrieve` (o ciclo fecha aqui)
- `web_search`: busca na Tavily e segue a `generate`
- `generate`: responde com base nos documentos do estado
- `check_hallucination`: fundamentada entrega; inventou e `regeneration_attempts < 2`
  refaz `generate`; limite estourado entrega com marcação de não fundamentada
- Resposta sai com o caminho percorrido (`steps`) acumulado no estado

**Fluxo de dados**
- Ingestão: `pdfs/` → PyPDFLoader → splitter → embeddings OpenAI → índice FAISS
  persistido em `data/faiss/`
- Consulta: índice → documentos no `GraphState` → resposta + `steps`
- Fallback: Tavily → documentos efêmeros no estado (não entram no índice)

---

### Modelo de dados (alto nível)

Entidades principais
- `GraphState` (estado do grafo, existe só durante a execução)
- `Grade` (Pydantic: `relevante: bool`, `motivo: str`)
- `SearchHit`, `Answer`, `IngestionReport` (NamedTuple, como nos projetos 1 a 4)

Relações
- `Answer` agrega os documentos aprovados no grading e o caminho `steps`
- `documents` do estado nunca misturam origens: `web_search` só roda quando `grade`
  zerou os documentos locais e SUBSTITUI o campo. A distinção é estrutural, não por
  metadata: documento da web tem `source` = URL e `page`/`distance` ausentes

Fonte de verdade
- `pdfs/` é a fonte do corpus; `data/faiss/` é derivado e reconstruível por
  `ingest.py`. Sem docstore separado: projeto de texto puro, sem originais multimodais

---

### Interfaces públicas

| Nome | Tipo | Protocolo | Exposição | SLAs/Limites |
| ---- | ---- | ---------- | --------- | ------------- |
| POST /ask | API | REST (contrato compartilhado) | Interna (127.0.0.1) | custo limitado pelos tetos de ciclo; sem meta de latência (projeto de estudo) |
| POST /ingest | API | REST | Interna | reconstrói o índice; paga embeddings do corpus |
| GET /health | API | REST | Interna | inclui presença do índice em `data/faiss/` |
| GET /capabilities | API | REST | Interna | anuncia o que o projeto expõe |
| `ask.py`, `ingest.py` | CLI | argparse | Local | `stream()` mostra cada nó executando |

Contrato: a base vigente em `main` do workspace. Campos novos da resposta agêntica
(ex.: o caminho `steps`) entram por evolução aditiva do contrato ANTES de implementar
rota (gate de contratos do fluxo DD). Atenção: a 1.3.0 vive no branch do rag-04 ainda
não mergeado; reconciliar na primeira feature.

---

### Considerações de escalabilidade e disponibilidade

Abordagem geral
- Projeto de estudo local: não há metas de escala nem de uptime. A grandeza controlada
  aqui é CUSTO por pergunta, não latência

Técnicas aplicadas
- Tetos explícitos: `attempts <= 2` (reescritas) e `regeneration_attempts <= 2`
  (regenerações); k = 4 por padrão
- Custo conhecido do grading: k chamadas de LLM por rodada de retrieve; a otimização
  condicional por score (exercício 3 do guia) fica como evolução futura
- Índice persistido: embeddings pagos uma vez por corpus

Meta de disponibilidade
- Não se aplica (execução local sob demanda)

---

### Segurança

Autenticação
- Nenhuma na API local (127.0.0.1), padrão dos projetos 1 a 4

Autorização
- Não se aplica (autor único, execução local)

Proteção de dados
- Corpus público de estudo, sem PII; tráfego para OpenAI/Tavily/LangSmith via HTTPS

Gestão de segredos
- `.env` com `OPENAI_API_KEY`, `TAVILY_API_KEY`, `LANGSMITH_API_KEY` (+
  `LANGSMITH_TRACING=true`); nunca commitado, modelo em `.env.example`; checagem do
  gitflow antes de todo commit

---

### Observabilidade

Logs
- `steps` acumulado no estado é a trilha legível do caminho percorrido, devolvida na
  resposta e impressa pelo presenter

Métricas
- Por pergunta: número de nós executados, tentativas de reescrita, regenerações e
  origem dos documentos (local ou web); derivadas do próprio `steps`

Tracing
- LangSmith (cloud): tracing completo de cada execução do grafo, incluindo os ciclos;
  é o instrumento principal de estudo do projeto

Dashboards e alertas
- Painel do LangSmith; sem alertas (execução local)

---

### Riscos arquiteturais e mitigação

#### Ciclo sem condição de saída consome créditos em loop (erro nº 7 do guia)
- **Probabilidade:** média
- **Impacto:** financeiro direto na conta da OpenAI
- **Mitigação:**
  - Tetos `attempts` e `regeneration_attempts` no estado, testados por unidade nas
    arestas condicionais
  - Branches `exp/*` que mexem em aresta conferem os tetos antes de rodar (gitflow)
- **Plano de contingência:** derrubar o processo, auditar o caminho no LangSmith,
  conferir a fatura

#### Grader descalibrado (permissivo demais ou rigoroso demais)
- **Probabilidade:** média
- **Impacto:** permissivo devolve lixo ao generate; rigoroso manda tudo para a web e
  encarece
- **Mitigação:**
  - Saída estruturada com prompt rigoroso ("relevância vaga não conta")
  - Medir a distribuição dos caminhos no LangSmith com o corpus de estudo
- **Plano de contingência:** calibrar o prompt em branch `exp/grader`

#### Tavily indisponível ou sem chave
- **Probabilidade:** baixa
- **Impacto:** nó web_search falha no caminho de fallback
- **Mitigação:**
  - Erro tratado no nó: degrada para `generate` com o que houver no estado; sem
    documento nenhum, a resposta é a recusa honesta (`refused=true`) — conforme a
    seção 4/6 do FDD, que vence aqui
- **Plano de contingência:** flag de configuração desliga o fallback web

#### Custo do grading (k chamadas por rodada de retrieve)
- **Probabilidade:** alta (é o comportamento nominal)
- **Impacto:** baixo no corpus de estudo; cresceria com k e com o corpus
- **Mitigação:**
  - k = 4 por padrão; caminho longo custa o dobro de um caminho curto, e isso é medido
- **Plano de contingência:** grading condicional por score de similaridade (exercício 3
  do guia) como feature futura

---

### ADRs e próximos passos

ADRs associados
- ADR-001: `graph/` substitui `facade/` na consulta (adaptação da seção 5.1)
- ADR-002: FAISS in-process com índice persistido em `data/faiss/`
- ADR-003: observabilidade via LangSmith (cloud)
- ADR-004: tetos explícitos de ciclo no estado do grafo
- ADR-005: API HTTP mantida servindo o contrato compartilhado

Decisões pendentes
- Evolução aditiva do contrato para expor o caminho `steps` (decidida no gate de
  contratos da primeira feature, reconciliando com a 1.3.0 do rag-04)
- Checkpointer (`MemorySaver`) e grading condicional por score: features futuras,
  exercícios 2 e 3 do guia

Próximos passos
- Encadear o `dd-feature` da primeira feature: pipeline agêntico corretivo ponta a
  ponta (FDD, diagramas, coleção Postman, implementação e fechamento)

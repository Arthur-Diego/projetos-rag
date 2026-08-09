# Guidelines

As guidelines que valem para este projeto vivem no workspace, porque são transversais aos
dez projetos e cópia diverge na primeira alteração:

- `../../../docs/guidelines/python-development-guidelines.md` — convenções de Python
- `../../../docs/guidelines/arquitetura-em-camadas.md` — estrutura em camadas.
  **Atenção à seção 5.1**: para este projeto a recomendação registrada é trocar
  `facade/` por `graph/`, com os nós do grafo chamando `service/` diretamente — o
  `StateGraph` É a orquestração. A adaptação vira ADR aqui.

Guideline **específica deste projeto** — se um dia existir — entra aqui.

## Stack confirmada

Confirmada com o autor em 08/08/2026 e revalidada contra o PyPI na mesma data. Regra
adotada: **versões do guia + patches seguros** — a família LangChain/LangGraph e o
FAISS ficam nas versões fixadas pelo guia; FastAPI, uvicorn, mypy e pytest sobem para o
patch corrente (que em 08/08/2026 coincide com o validado pelo rag-04 em 01/08/2026).

| Papel | Pacote | Versão | Nota |
|---|---|---|---|
| Framework RAG | `langchain` | 1.3.14 | |
| Grafo de estado | `langgraph` | 1.2.9 | O coração do projeto: nós, arestas condicionais, ciclos |
| LLM + embeddings | `langchain-openai` | 1.4.1 | `gpt-4o-mini` + `text-embedding-3-small`, padrão da trilha |
| Integrações | `langchain-community` | 0.4.2 | |
| Splitters | `langchain-text-splitters` | 1.1.2 | |
| Vector store | `faiss-cpu` | 1.14.3 | **In-process**, como o guia pede: sem container, sem porta |
| Busca web (fallback) | `langchain-tavily` | 0.2.18 | Nó `web_search` do grafo; chave gratuita em tavily.com |
| Loader de PDF | `pypdf` | 6.14.2 | PyPDFLoader simples, mesma versão validada pelo rag-01 (a 6.15.0 é minor, não patch) |
| Configuração | `python-dotenv` | 1.2.2 | |
| API HTTP | `fastapi` | 0.141.1 | Patch corrente sobre a linha do guia |
| Servidor ASGI | `uvicorn` | 0.52.1 | |
| Tipos | `mypy` | 2.3.0 | Obrigatório, como nos projetos anteriores |
| Testes | `pytest` | 9.1.1 | Escopo restrito — ver abaixo |

Sem dependências nativas via apt neste projeto: o corpus entra por loader simples
(decisão fina no HLD), não pelo `hi_res` do rag-04.

### Decisões de escopo confirmadas junto com a stack

**FAISS in-process, não container.** Diverge do padrão dos projetos 1–4 e segue o guia:
o foco do projeto é o grafo, não a infraestrutura de busca. Nenhuma porta ocupada,
nenhum `docker-compose.yml`. A persistência do índice (se houver) é decisão de HLD.

**API HTTP mantida.** O rag-05 segue o padrão dos projetos 1–4: FastAPI servindo o
contrato compartilhado `../../../docs/contracts/rag-api.yaml`, consumível pelo frontend
genérico. Se a resposta agêntica pedir campos novos (ex.: passos do grafo percorrido),
o contrato evolui de forma aditiva. **Atenção**: a versão 1.3.0 do contrato vive no
branch `feat/rag-04-multimodal-docs`, ainda não mergeado em `main` — reconciliar antes
de evoluir o contrato aqui.

**Visualização via LangSmith (cloud).** Decisão do autor (08/08/2026), no lugar do
studio local: tracing completo dos ciclos do grafo na nuvem. Exige conta e, no `.env`,
`LANGSMITH_TRACING=true` e `LANGSMITH_API_KEY` (o SDK `langsmith` já vem como
dependência transitiva do `langchain`). Terceira chave do `.env`, junto de
`OPENAI_API_KEY` e `TAVILY_API_KEY`.

## Testes: escopo deliberadamente estreito

Segue a decisão dos projetos anteriores — pytest com dublês, nada tocando a API paga.
Os alvos exatos saem do HLD e do FDD da primeira feature; os candidatos naturais aqui
são a lógica determinística do grafo: as **arestas condicionais** (`decidir`: documentos
→ generate; sem documentos e `attempts >= limite` → web_search; senão → rewrite) e o
acúmulo de estado (`steps`, `attempts`). Nós que chamam a API paga entram com dublês.

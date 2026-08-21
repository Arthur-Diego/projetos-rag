# Guidelines

As guidelines que valem para este projeto vivem no workspace, porque são transversais aos
dez projetos e cópia diverge na primeira alteração:

- `../../../docs/guidelines/python-development-guidelines.md` — convenções de Python
- `../../../docs/guidelines/arquitetura-em-camadas.md` — estrutura em camadas.
  **Atenção à seção 5, linha do Projeto 6, e à 5.1**: o roteador é um **nó de grafo, não
  uma facade** (mesmo raciocínio do rag-05 — o `StateGraph` É a orquestração); a extensão
  registrada para este projeto é `SqlRepository` + `RouterService`. A adaptação vira ADR
  aqui.

Guideline **específica deste projeto** — se um dia existir — entra aqui.

## Stack confirmada

Confirmada com o autor em 20/08/2026. Regra adotada: **versões do guia + patches
seguros** — a família LangChain/LangGraph e o `langchain-postgres` ficam nas versões
fixadas pelo guia (seção "Projeto 6" do README); FastAPI, uvicorn, mypy e pytest
reaproveitam os patches já validados pelo rag-05 em 08/08/2026.

| Papel | Pacote | Versão | Nota |
|---|---|---|---|
| Framework RAG | `langchain` | 1.3.14 | |
| Grafo de estado | `langgraph` | 1.2.9 | O roteador e o Text-to-SQL vivem como nós/arestas do grafo |
| LLM + embeddings | `langchain-openai` | 1.4.1 | `gpt-4o-mini` (roteador, Text-to-SQL, síntese) + `text-embedding-3-small` |
| Vector store | `langchain-postgres` | 0.0.17 | **pgvector** sobre Postgres — caminho "documentos". Novo armazém na trilha |
| Driver Postgres | `psycopg[binary]` | corrente | Exigido pelo `langchain-postgres`; binário para evitar build nativo |
| Integrações / SQL | `langchain-community` | 0.4.2 | `SQLDatabase` (Text-to-SQL) — caminho "banco" |
| Busca web | `langchain-tavily` | 0.2.18 | Caminho "web" do roteador; chave gratuita em tavily.com |
| Configuração | `python-dotenv` | 1.2.2 | |
| API HTTP | `fastapi` | 0.141.1 | Patch corrente sobre a linha do guia (validado pelo rag-05) |
| Servidor ASGI | `uvicorn` | 0.52.1 | |
| Tipos | `mypy` | 2.3.0 | Obrigatório, como nos projetos anteriores |
| Testes | `pytest` | 9.1.1 | Escopo restrito — ver abaixo |

Sem dependências nativas via apt: `psycopg[binary]` traz o binário; o Postgres roda em
container (`docker-compose.yml`), o SQLite é embarcado.

### Decisões de escopo confirmadas junto com a stack

**Duas fontes estruturadas diferentes, de propósito.** O caminho "documentos" usa
**pgvector** (Postgres, container) — armazém vetorial novo na trilha, cumprindo o
objetivo pedagógico "vector store diferente em quase todo projeto". O caminho "banco" usa
**SQLite embarcado** (`data/vendas.db`) via `SQLDatabase.from_uri`, porque o exercício de
Text-to-SQL é sobre gerar/executar/corrigir SQL, não sobre operar um RDBMS. Os dois
convivem; a distinção é a lição do projeto.

**API HTTP mantida.** Segue o padrão dos projetos 1–5: FastAPI servindo o contrato
compartilhado `../../../docs/contracts/rag-api.yaml`, consumível pelo frontend genérico.
Se a resposta do roteador pedir campos novos (ex.: a rota escolhida e a fonte citada), o
contrato evolui de forma **aditiva** — decidido no gate de contratos da primeira feature.

**Segurança do Text-to-SQL.** O prompt proíbe INSERT/UPDATE/DELETE/DROP, mas isso é
sugestão a um modelo probabilístico, não controle. As garantias reais registradas para
não serem esquecidas: allowlist de tabelas, timeout na query e, em qualquer coisa além de
estudo, **usuário read-only no banco**. Decisão fina de quais aplicar já nesta iteração
sai do HLD/FDD.

## Testes: escopo deliberadamente estreito

Segue a decisão dos projetos anteriores — pytest com dublês, nada tocando a API paga nem
um Postgres real. Os alvos exatos saem do HLD e do FDD da primeira feature; os candidatos
naturais aqui são a lógica determinística do grafo: o **despacho do roteador** por rota
(dada uma `Rota` classificada, vai ao nó certo), o **laço de autocorreção do Text-to-SQL**
(erro de execução → nova tentativa, com teto) e a **sanitização do SQL** (strip de
markdown/`sql`, recusa de verbo proibido). Os nós que chamam a OpenAI, a Tavily ou o banco
entram com dublês.

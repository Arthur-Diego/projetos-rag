# Coleção Postman — pipeline-corretivo (domínio rag)

Gerada a partir do FDD `docs/domains/rag/features/pipeline-corretivo-fdd.md` (seção 5),
validada contra o contrato compartilhado `../../../../../docs/contracts/rag-api.yaml`
(versão 1.2.0). Divergências FDD × contrato: ver `divergencias.md` nesta pasta.

- Geração: 2026-08-08, commit `87ef777` (branch `feat/rag-05-agentic-corrective`).

## Arquivos

- `pipeline-corretivo.postman_collection.json` — coleção (Collection Format v2.1.0)
- `pipeline-corretivo.postman_environment.json` — environment local

## Como importar

No Postman (ou Insomnia, que lê o formato v2.1): **Import** e selecione os dois
arquivos. Ative o environment **rag-05 local** antes de rodar.

## Variáveis

- `baseUrl`: `http://127.0.0.1:8080` (environment). Ajuste se o `serve.py` subir em
  outra porta.
- `accessToken`: presente por convenção da pasta, mas **vazio e sem uso** — nenhuma
  rota da 1.2.0 exige autenticação, e o FDD não declara nenhuma. Não é preciso
  preencher.
- `question`: variável de coleção com a pergunta coberta pelo corpus
  (`Quem é o professor de Poções?`).

## Ordem de execução importa

A coleção segue o critério de aceite 7 do FDD e **depende de estado do servidor**:

1. `GET /health` e `GET /capabilities`
2. `POST /ask` esperando **409** — só vale **antes** da ingestão (índice
   `data/faiss/` ausente; suba o serviço limpo ou apague `data/faiss/` antes)
3. `POST /ingest` esperando 200 (operação cara: paga embeddings; e destrutiva:
   substitui o índice anterior)
4. `POST /ask` esperando 200 (caminho curto: `refused=false`, `hits` não vazio,
   `meta.steps` não vazio, `timings.search_s` e `generation_s` presentes)
5. Os dois 422 de validação (`k=99` e `question` vazia)

Rodar a coleção uma segunda vez sem limpar `data/faiss/` faz o request do passo 2
receber 200 em vez de 409 — isso é o comportamento correto do serviço, não um defeito
da coleção.

## Execução via newman

```bash
newman run pipeline-corretivo.postman_collection.json \
  -e pipeline-corretivo.postman_environment.json \
  --reporters cli --suppress-exit-code
```

Pré-condições no servidor: `.env` com `OPENAI_API_KEY` (sem ela, `/ask` e `/ingest`
devolvem 500 `CONFIG_MISSING`); `pdfs/` com o corpus de estudo; `data/faiss/` ausente
para o cenário do 409.

## Casos da seção 6 do FDD NÃO cobertos por esta coleção

Estes casos não viram request HTTP determinístico — não conclua que a coleção os testa:

- **Tavily ausente (sem chave)** — degradação interna: `steps` registra
  `web_search: indisponível`, `meta.web_search_used=false`; nunca vira status HTTP.
- **Tavily erro/timeout em runtime** — idem: erro engolido e registrado no step.
- **`OPENAI_API_KEY` ausente (500 `CONFIG_MISSING`)** — depende de subir o serviço
  sem a chave; não é reproduzível na mesma execução que os cenários 200.
- **OpenAI indisponível/timeout (503 `SERVICE_UNAVAILABLE`)** — depende de falha de
  dependência externa, não é provocável por request.
- **Teto do LangGraph (500 `GRAPH_LIMIT`)** — backstop que não deve ocorrer com os
  tetos do ADR-004; não há entrada HTTP que o dispare de propósito.
- **`pdfs/` vazio na ingestão (422)** e **overlap >= chunk_size (422)** — o primeiro
  exige manipular o filesystem do servidor; o segundo é provocável por HTTP mas ficou
  fora do escopo pedido para esta coleção.
- **Comportamentos de CLI** (`ask.py`/`ingest.py`, exit code 1) — fora de HTTP.

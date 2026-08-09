# ADR-002: FAISS in-process com índice persistido em `data/faiss/`

- **Status:** aceito
- **Data:** 2026-08-08
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

Os projetos 1 a 4 usam vector store em container (Chroma nas portas 8000/8001/8002,
Qdrant em 6333, Elasticsearch em 9200), com healthcheck e volume. O guia pede
explicitamente FAISS in-process para o Projeto 5: o foco do projeto é o grafo com
ciclos, não a infraestrutura de busca.

FAISS embarcado levanta uma segunda questão: sem persistência, cada processo reconstrói
o índice e repaga os embeddings do corpus inteiro a cada execução.

## Decisão

**`faiss-cpu` in-process, sem container e sem porta**, como o guia pede. Confirmado pelo
autor na confirmação de stack (08/08/2026).

**O índice é persistido em `data/faiss/`** via `save_local`/`load_local`: `ingest.py`
constrói e salva; `ask.py` e `serve.py` apenas carregam. Embeddings são pagos uma vez
por corpus, no espírito da idempotência que o rag-04 estabeleceu (lá, ADR-003 daquele
projeto; aqui a versão simples). `data/` já está no `.gitignore` da raiz.

O acesso ao índice fica atrás de `Protocol` em `repository/`, como nos projetos
anteriores: nada do vocabulário do FAISS atravessa a fronteira.

## Alternativas consideradas

### Chroma em container (padrão dos projetos 1 a 4)

Manteria o padrão da trilha e a próxima porta livre (8003). Mas contraria o guia no
único projeto em que ele pede in-process, adiciona Docker a um projeto que não precisa,
e não ensina nada novo: Chroma já foi exercitado três vezes. Rejeitada.

### FAISS efêmero, reconstruído a cada execução

É o que o código mínimo do guia mostra. Aceitável só com corpus minúsculo; com o corpus
de estudo, cada `ask.py` repagaria a ingestão inteira, e o erro de custo é justamente a
lição central deste projeto. Rejeitada.

## Consequências

- Nenhum `docker-compose.yml` neste projeto; o setup fica o mais leve da trilha até
  aqui.
- `GET /health` reporta a presença e a idade do índice em `data/faiss/` em vez de
  heartbeat de container.
- `load_local` do FAISS exige `allow_dangerous_deserialization=True` (pickle): aceitável
  porque o índice é gerado localmente pelo próprio projeto, e isso fica registrado no
  código.
- Trocar o corpus exige rodar `ingest.py` de novo; não há reconciliação incremental como
  no rag-04, e está bem assim para o escopo.

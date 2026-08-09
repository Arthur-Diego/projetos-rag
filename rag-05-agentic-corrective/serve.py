"""Entrypoint HTTP. Magro por desenho: só publica o app.

    .venv/bin/uvicorn serve:app --host 127.0.0.1 --port 8080
    .venv/bin/python serve.py          # equivalente, com a porta já fixada

Publica as quatro rotas do contrato 1.2.0: `POST /ask`, `POST /ingest`,
`GET /health` e `GET /capabilities`. Quem as monta é `rag/api/app.py`.

Este projeto NÃO ocupa porta de vector store: o FAISS é in-process (ADR-002).
A única porta aqui é a do próprio servidor, e 8080 é a do contrato — as dos
vizinhos da trilha (8000, 8001, 8002, 6333, 9200) continuam livres.

Contrato: ../docs/contracts/rag-api.yaml
"""

import sys

from rag.api.app import create_app

app = create_app()

PORTA = 8080


def main() -> int:
    import uvicorn

    # 127.0.0.1, não 0.0.0.0: a API não tem autenticação nem limite de taxa, e
    # só deve ser alcançável da própria máquina.
    uvicorn.run(app, host="127.0.0.1", port=PORTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())

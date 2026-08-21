"""Entrypoint HTTP. Magro por desenho: só publica o app.

    .venv/bin/uvicorn serve:app --host 127.0.0.1 --port 8081
    .venv/bin/python serve.py          # equivalente, com a porta já fixada

Publica as quatro rotas do contrato 1.3.0: `POST /ask`, `POST /ingest`,
`GET /health` e `GET /capabilities`. Quem as monta é `rag/api/app.py`.

A porta padrão do contrato é 8080, mas neste ambiente ela costuma estar ocupada
por um processo Java local; por isso o default aqui é 8081, e o processo Java não
deve ser derrubado. O Postgres do caminho documentos usa a 5432 (container).

Contrato: ../docs/contracts/rag-api.yaml
"""

import sys

from rag.api.app import create_app

app = create_app()

#: 8081, não 8080: a 8080 costuma estar ocupada por um processo Java local nesta
#: máquina, que não deve ser derrubado. Trocar por 8080 quando ela estiver livre.
PORTA = 8081


def main() -> int:
    import uvicorn

    # 127.0.0.1, não 0.0.0.0: a API não tem autenticação nem limite de taxa, e só
    # deve ser alcançável da própria máquina.
    uvicorn.run(app, host="127.0.0.1", port=PORTA)
    return 0


if __name__ == "__main__":
    sys.exit(main())

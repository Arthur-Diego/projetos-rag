"""Conteúdo de `GET /capabilities`.

**O ponto central do contrato compartilhado.** É este descritor que permite ao
frontend genérico ser genérico: ele monta os controles a partir daqui e não
precisa saber o que cada campo significa.

Três ausências em `features` são decisões, não esquecimento:

- **`history`**: seção 3 do FDD exclui histórico de conversa. Sem ele, o mesmo
  frontend mostra a tela de pergunta única em vez da aba de conversa.
- **`stream`**: o `stream()` do LangGraph alimenta a CLI, não a resposta HTTP.
  Prometê-lo aqui faria o frontend abrir uma conexão que a API não serve.
- **`sources`**: não há rota de listagem de fontes neste projeto.

Os defaults e limites vêm de `config.py` e não são reescritos aqui. Um descritor
que prometesse um default e a CLI usasse outro faria a resposta mudar dependendo
de onde se pergunta.
"""

from typing import Any

from ..config import (
    DEFAULT_CHUNK_OVERLAP,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_K,
    MAX_CHUNK_OVERLAP,
    MAX_CHUNK_SIZE,
    MAX_K,
    MIN_CHUNK_SIZE,
    MIN_K,
)

PROJECT = "rag-05-agentic-corrective"

CAPABILITIES: dict[str, Any] = {
    "project": PROJECT,
    "description": (
        "RAG agêntico corretivo: o grafo julga a própria busca, reescreve a "
        "pergunta, cai para busca web e checa a fundamentação da resposta"
    ),
    "features": ["ask", "ingest"],
    "parameters": {
        "k": {
            "type": "integer",
            "label": "Trechos recuperados",
            "help": (
                "Quantos trechos buscar por rodada. Neste projeto o valor é "
                "multiplicado pelos ciclos: cada trecho recuperado custa uma "
                "chamada de julgamento, e uma execução pode ter três rodadas."
            ),
            "default": DEFAULT_K,
            "minimum": MIN_K,
            "maximum": MAX_K,
            "applies_to": ["ask"],
        },
        "chunk_size": {
            "type": "integer",
            "label": "Tamanho do chunk",
            "help": (
                "Caracteres por pedaço. Afeta a indexação, então exige "
                "reingerir o corpus inteiro."
            ),
            "default": DEFAULT_CHUNK_SIZE,
            "minimum": MIN_CHUNK_SIZE,
            "maximum": MAX_CHUNK_SIZE,
            "applies_to": ["ingest"],
        },
        "chunk_overlap": {
            "type": "integer",
            "label": "Sobreposição",
            "help": (
                "Caracteres repetidos entre pedaços vizinhos. Precisa ser MENOR "
                "que o tamanho do chunk."
            ),
            "default": DEFAULT_CHUNK_OVERLAP,
            "minimum": 0,
            "maximum": MAX_CHUNK_OVERLAP,
            "applies_to": ["ingest"],
        },
    },
}

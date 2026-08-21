"""Conteúdo de `GET /capabilities`.

**O ponto central do contrato compartilhado.** É este descritor que permite ao
frontend genérico ser genérico: ele monta os controles a partir daqui e não
precisa saber o que cada campo significa.

As rotas internas do roteador (documentos, banco, web) NÃO são `features` do
contrato: `features` é o vocabulário fechado do frontend (`ask`, `ingest`,
`stream`, `sources`, `history`), e a rota escolhida por pergunta é detalhe do
backend, publicado em `meta.route`. Prometer uma feature que o contrato não
define faria o frontend tentar renderizar um controle que não existe.

Ausências em `features` que são decisões:
- `history`: este projeto não guarda conversa (fora do escopo do MVP).
- `stream`: o `stream()` alimenta a CLI, não a resposta HTTP.
- `sources`: não há rota de listagem de fontes.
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

PROJECT = "rag-06-router-sql-multifonte"

CAPABILITIES: dict[str, Any] = {
    "project": PROJECT,
    "description": (
        "Roteador multi-fonte: classifica a pergunta e responde de documentos "
        "(pgvector), do banco (Text-to-SQL sobre SQLite) ou da web (Tavily), "
        "citando a fonte usada"
    ),
    "features": ["ask", "ingest"],
    "parameters": {
        "k": {
            "type": "integer",
            "label": "Trechos recuperados",
            "help": (
                "Quantos trechos buscar no caminho de documentos. Não afeta os "
                "caminhos de banco e web."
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
                "Caracteres por pedaço dos documentos. Afeta a indexação, então "
                "exige reingerir o corpus."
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

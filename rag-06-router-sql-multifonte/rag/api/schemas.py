"""DTOs de entrada da camada HTTP.

Só a borda. Nada aqui decide comportamento: o papel é aceitar o corpo no formato
do contrato e recusar o que não for corpo válido.

Os modelos são deliberadamente MÍNIMOS. A validação de domínio (pergunta vazia,
`k` fora da faixa, tipo errado em `options`) vive nas camadas que sabem o que os
valores significam, e chega ao cliente como `Problem`. Um 422 do Pydantic tem
formato PRÓPRIO: o frontend genérico cairia no ramo degradado e mostraria
"HTTP 422" sem explicação.

`options` é `dict` livre porque o contrato manda ignorar chaves desconhecidas
("é isso que permite ao mesmo frontend falar com projetos de gerações
diferentes"), e um modelo tipado as recusaria.
"""

from typing import Any

from pydantic import BaseModel, Field


class AskRequest(BaseModel):
    """Corpo do `POST /ask`.

    `question` NÃO declara `min_length`, apesar de o contrato dizer
    `minLength: 1`: a verificação de pergunta vazia é feita na rota, para que o
    422 saia no formato `Problem`.
    """

    question: str
    options: dict[str, Any] = Field(default_factory=dict)


class IngestRequest(BaseModel):
    """Corpo do `POST /ingest`, que o contrato declara OPCIONAL."""

    options: dict[str, Any] = Field(default_factory=dict)

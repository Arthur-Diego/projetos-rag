"""Regressão do contrato compartilhado 1.2.0.

Precedente do rag-04. O contrato mora FORA deste projeto
(`../docs/contracts/rag-api.yaml`) e é editado por qualquer um dos irmãos da
trilha: uma versão futura que mexa num `required` ou renomeie um campo quebra
AQUI, num teste barato, e não no primeiro consumidor que já tiver assumido o
formato antigo.

Este teste lê o yaml; `test_api_shapes.py` verifica o que a API emite. Os dois
juntos é que fecham a promessa "superconjunto ESTRITO da 1.2.0": um sozinho
deixaria passar tanto um contrato que mudou quanto uma resposta que divergiu.
"""

from pathlib import Path
from typing import Any

import yaml

CONTRACT = (
    Path(__file__).resolve().parent.parent.parent / "docs" / "contracts" / "rag-api.yaml"
)


def _spec() -> dict[str, Any]:
    spec = yaml.safe_load(CONTRACT.read_text(encoding="utf-8"))
    assert isinstance(spec, dict)
    return spec


def test_versao_e_required_intactos() -> None:
    """O yaml parseia e os obrigatórios que este projeto emite continuam de pé."""
    spec = _spec()
    assert spec["info"]["version"] == "1.2.0"

    schemas = spec["components"]["schemas"]
    assert schemas["Answer"]["required"] == ["text", "hits", "refused", "timings"]
    assert schemas["SearchHit"]["required"] == ["source"]
    assert schemas["IngestionReport"]["required"] == ["pages", "chunks", "seconds"]
    assert schemas["Problem"]["required"] == ["title", "detail"]


def test_as_quatro_rotas_do_projeto_existem_no_contrato() -> None:
    """Nenhuma rota deste backend é invenção local (ADR-005)."""
    caminhos = _spec()["paths"]
    assert "post" in caminhos["/ask"]
    assert "post" in caminhos["/ingest"]
    assert "get" in caminhos["/health"]
    assert "get" in caminhos["/capabilities"]


def test_status_que_a_matriz_de_erros_promete_estao_declarados() -> None:
    """A seção 6 do FDD não pode prometer status que o contrato não declara."""
    caminhos = _spec()["paths"]
    ask = caminhos["/ask"]["post"]["responses"]
    assert set(ask) >= {"200", "409", "422", "500", "503"}

    ingest = caminhos["/ingest"]["post"]["responses"]
    assert set(ingest) >= {"200", "422", "500", "503"}

    # A divergência MÉDIA registrada pelo dd-postman em
    # `docs/domains/rag/postman/divergencias.md`: o FDD só menciona 200 para o
    # /health, o contrato também declara 503, e o CONTRATO vence. Este assert é
    # o que impede a implementação de "simplificar" para só 200 de novo.
    assert set(caminhos["/health"]["get"]["responses"]) >= {"200", "503"}


def test_meta_e_o_lugar_autorizado_dos_extras() -> None:
    """`Answer.meta` aceita chave livre: é onde este projeto conta o caminho."""
    meta = _spec()["components"]["schemas"]["Answer"]["properties"]["meta"]
    assert meta["type"] == "object"
    assert meta["additionalProperties"] is True


def test_health_e_capabilities_com_os_campos_que_a_api_promete() -> None:
    caminhos = _spec()["paths"]

    health = caminhos["/health"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert health["required"] == ["status", "project"]
    assert health["properties"]["status"]["enum"] == ["ok", "degraded"]
    for campo in ("indexed_chunks", "embedding_model", "embedding_dimensions"):
        assert campo in health["properties"]

    capabilities = caminhos["/capabilities"]["get"]["responses"]["200"]["content"][
        "application/json"
    ]["schema"]
    assert capabilities["required"] == ["project", "features", "parameters"]
    # `ask` e `ingest` são valores válidos do enum de features; um projeto que
    # declarasse algo fora dele estaria inventando capacidade.
    enum = capabilities["properties"]["features"]["items"]["enum"]
    assert {"ask", "ingest"} <= set(enum)

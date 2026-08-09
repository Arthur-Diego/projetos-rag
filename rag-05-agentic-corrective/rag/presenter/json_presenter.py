"""Apresentação em JSON, conforme `../docs/contracts/rag-api.yaml` 1.2.0.

Irmão do `ConsoleReporter`: mesma camada, mesmo papel, saída diferente.

Regra da camada: **nada aqui decide o que fazer, só como mostrar.**

Regra dura herdada do rag-03: **campo opcional ausente é OMITIDO, nunca emitido
como `null`.** Quem já cumpre essa regra são os próprios modelos de domínio, em
`as_dict()` — e é de lá que este apresentador tira a forma de fio, em vez de
remontar o dicionário à mão. Duas montagens divergiriam na primeira vez que um
campo opcional nascesse: a resposta da CLI e a da API deixariam de ser a mesma.

O que este apresentador acrescenta ao `as_dict()` é uma coisa só:
ARREDONDAMENTO. Um tempo com quinze casas decimais é ruído numa medida dominada
por chamada de rede, e ruído diferente em cada resposta polui qualquer
comparação entre execuções.
"""

from typing import Any

from ..domain.models import Answer, IngestionReport

#: Casas decimais dos tempos. Milissegundo é a menor unidade que significa
#: alguma coisa aqui: abaixo disso o número mede o relógio, não o estágio.
TIME_DIGITS = 3

#: Casas decimais da distância vetorial. Mais que isto não distingue trecho
#: nenhum, e o campo é para exibição e ordenação, não para reprocessamento.
DISTANCE_DIGITS = 6


class JsonPresenter:
    """Converte objetos de domínio no formato do contrato compartilhado."""

    def hit(self, hit: dict[str, Any]) -> dict[str, Any]:
        """Arredonda a distância de um `SearchHit` já serializado.

        Recebe o dicionário, e não o `Hit`, porque quem decide quais chaves
        existem é `Hit.as_dict()` (regra da omissão). Aqui só se ajusta a
        precisão do que já veio.
        """
        if "distance" in hit:
            hit["distance"] = round(hit["distance"], DISTANCE_DIGITS)
        return hit

    def answer(self, answer: Answer) -> dict[str, Any]:
        """Serializa a resposta no `Answer` da 1.2.0, com os extras em `meta`.

        `citations` e `rewritten_question` são OMITIDOS, não vazios: este
        projeto não emite nenhum dos dois (seção 3 do FDD), e `citations: []`
        diria "procurei e não achei", que é afirmação diferente de "este backend
        não faz isso".
        """
        payload = answer.as_dict()
        payload["hits"] = [self.hit(hit) for hit in payload["hits"]]
        payload["timings"] = self._rounded(payload["timings"])
        payload["meta"] = self._rounded(payload["meta"])
        return payload

    def ingestion(self, report: IngestionReport) -> dict[str, Any]:
        """O `IngestionReport` do contrato, com o tempo arredondado."""
        payload = report.as_dict()
        payload["seconds"] = round(payload["seconds"], 2)
        return payload

    def problem(self, title: str, detail: str, code: str | None = None) -> dict[str, Any]:
        """O `Problem` do contrato: `title` e `detail` obrigatórios, `code` opcional.

        `code` é OMITIDO quando não há, pela mesma regra dos demais opcionais. A
        matriz da seção 6 do FDD só nomeia código para três casos
        (`CONFIG_MISSING`, `GRAPH_LIMIT`, `SERVICE_UNAVAILABLE`); inventar um
        rótulo para 409 e 422 criaria vocabulário que nenhum documento define.
        """
        # A mensagem das exceções é multilinha e acionável; aqui ela vira uma
        # linha só, porque o destino é uma caixa de erro, não um terminal.
        payload: dict[str, Any] = {
            "title": title,
            "detail": " ".join(detail.split()),
        }
        if code is not None:
            payload["code"] = code
        return payload

    @staticmethod
    def _rounded(payload: dict[str, Any]) -> dict[str, Any]:
        """Arredonda todo valor de chave terminada em `_s`, e só esses.

        Por sufixo, e não por lista de nomes: os tempos deste projeto estão
        repartidos entre `timings` (o que o contrato prevê) e `meta` (o que ele
        não prevê), e uma lista fixa esqueceria o próximo estágio no dia em que
        ele aparecesse em só um dos dois lugares.
        """
        return {
            name: round(value, TIME_DIGITS)
            if name.endswith("_s") and isinstance(value, float)
            else value
            for name, value in payload.items()
        }

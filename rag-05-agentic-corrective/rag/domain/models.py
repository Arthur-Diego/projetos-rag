"""Objetos de domínio.

Não se chamam Entity: entidade implica identidade e ciclo de vida persistido.
Estes são objetos de valor, definidos apenas pelo conteúdo.

Esta camada é folha: **não importa nada do projeto e nada do LangChain.** É o
que permite ao estado do grafo (task_03) e à camada HTTP (task_04) falarem o
mesmo vocabulário sem que nenhum dos dois conheça o FAISS ou o Tavily.

**Duas fronteiras convivem aqui, e confundi-las é defeito silencioso.**
`RetrievedChunk` é o objeto INTERNO da busca: carrega o texto inteiro do trecho
e a distância vetorial, e circula entre o repositório, os nós do grafo e o
grader. `Hit` é o que SOBE AO CLIENTE: carrega só um excerto. Devolver
`RetrievedChunk` na resposta HTTP mandaria o corpus inteiro pelo fio a cada
pergunta sem erro nenhum.
"""

from typing import Any, NamedTuple


class Page(NamedTuple):
    """Uma página lida de um PDF, antes de ser dividida.

    `number` é 1-based, para humanos. A conversão do 0-based do PyPDFLoader
    acontece no adaptador de leitura, uma vez só.
    """

    text: str
    source: str
    number: int


class Chunk(NamedTuple):
    """Um pedaço indexável, com a procedência preservada.

    A procedência viaja com o texto desde a leitura até a resposta. Se ela se
    perder em qualquer etapa, `Hit.source` e `Hit.page` viram texto decorativo,
    e a resposta deixa de ser verificável.
    """

    text: str
    source: str
    page: int


class RetrievedChunk(NamedTuple):
    """Um trecho recuperado do índice, com a distância que o trouxe.

    Objeto INTERNO. É o que o repositório devolve e o que o nó `grade` julga,
    documento por documento, antes de o nó `generate` montar o prompt.

    `distance` é DISTÂNCIA: menor é mais próximo. O contrato compartilhado
    documenta a escala e o rag-03 registrou o defeito que ela previne — escrever
    pontuação (onde maior é melhor) neste campo inverteria a leitura de qualquer
    cliente que exiba "o mais próximo" usando o mínimo.

    `page` e `distance` são opcionais porque o nó `web_search` produz
    `RetrievedChunk` também: um resultado da web tem `source` = URL, e não tem
    página nem distância vetorial nenhuma. Emitir 0.0 ali afirmaria "casamento
    perfeito", que é o oposto da verdade.
    """

    text: str
    source: str
    page: int | None = None
    distance: float | None = None


class Hit(NamedTuple):
    """Um trecho recuperado, como o cliente o vê.

    Serializa no `SearchHit` da 1.2.0 (`../docs/contracts/rag-api.yaml`): só
    `source` é obrigatório lá, e `page` e `distance` saem AUSENTES quando não
    existem, nunca zerados.

    Este projeto não emite `score` nem `provenance`: não há fusão de rankings
    aqui (isso é o rag-03). Campo do contrato que o projeto não produz fica
    fora, em vez de ser preenchido com um valor inventado.
    """

    source: str
    excerpt: str
    page: int | None = None
    distance: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """Forma de fio. Campo ausente é OMITIDO, nunca emitido como zero."""
        payload: dict[str, Any] = {"source": self.source, "excerpt": self.excerpt}
        if self.page is not None:
            payload["page"] = self.page
        if self.distance is not None:
            payload["distance"] = self.distance
        return payload


class Timings(NamedTuple):
    """Latência por estágio, nos campos que o CONTRATO prevê.

    O contrato 1.2.0 reserva `timings` para os estágios que ele conhece; a
    seção 5 do FDD fixa quais são os deste projeto: `search_s`, `rewrite_s` (só
    quando houve reescrita) e `generation_s`. Os estágios que o contrato NÃO
    prevê — `grade_s`, `web_search_s`, `check_s` — vão para `meta`, e é por isso
    que eles moram em `AnswerMeta` e não aqui.

    `rewrite_s` é `None`, e não 0.0, quando a reescrita não rodou. Zero
    significaria "rodou e foi instantâneo", que é afirmação diferente de "não
    rodou" — precedente do rag-03, e a diferença é visível para quem lê a
    resposta procurando entender o caminho.
    """

    search_s: float
    generation_s: float
    rewrite_s: float | None = None

    def as_dict(self) -> dict[str, float]:
        """Forma de fio: `dict[str, float]`, toda chave com sufixo `_s`.

        Estágio não executado é OMITIDO. O dicionário é montado aqui, e não em
        cada consumidor, para que a CLI e a API prometam os mesmos números.
        """
        payload = {
            "search_s": self.search_s,
            "generation_s": self.generation_s,
        }
        if self.rewrite_s is not None:
            payload["rewrite_s"] = self.rewrite_s
        return payload


class AnswerMeta(NamedTuple):
    """O que este projeto acrescenta à resposta, dentro de `Answer.meta`.

    **É aqui que o rag-05 conta o que fez.** O contrato compartilhado prevê
    exatamente este uso ("rota escolhida, ciclos do grafo, saltos"), e o ADR-005
    fixou que os extras não viram campo de primeiro nível: a resposta continua
    sendo superconjunto ESTRITO da 1.2.0, e um consumidor do rag-01 ignora
    `meta` sem perceber diferença.

    Os seis primeiros campos estão SEMPRE presentes numa resposta 200 (seção 5
    do FDD). Os três tempos finais são omitidos quando o estágio não rodou, pela
    mesma regra do `Timings`.

    Semântica que não é óbvia pelo nome:

    - `grounded`: a checagem de alucinação APROVOU a resposta entregue. Vem
      `false` quando o teto de regeneração estourou e a resposta saiu mesmo
      assim, e também quando `refused=true` — recusa não precisa de
      fundamentação, então a checagem nem roda.
    - `final_question`: a query da ÚLTIMA rodada de retrieve. Igual à original
      quando não houve reescrita. Ver a pergunta ambígua virar uma pergunta
      buscável é metade do que o ciclo corretivo ensina.
    """

    steps: tuple[str, ...]
    attempts: int
    regenerations: int
    web_search_used: bool
    grounded: bool
    final_question: str
    grade_s: float | None = None
    web_search_s: float | None = None
    check_s: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """Forma de fio. `steps` vira lista; tempo de estágio ausente é omitido."""
        payload: dict[str, Any] = {
            "steps": list(self.steps),
            "attempts": self.attempts,
            "regenerations": self.regenerations,
            "web_search_used": self.web_search_used,
            "grounded": self.grounded,
            "final_question": self.final_question,
        }
        for name, value in (
            ("grade_s", self.grade_s),
            ("web_search_s", self.web_search_s),
            ("check_s", self.check_s),
        ):
            if value is not None:
                payload[name] = value
        return payload


class Answer(NamedTuple):
    """Resultado de uma consulta, com a evidência que a torna verificável.

    `hits` é TUPLA, não lista: o estado do grafo circula por vários nós e um
    valor mutável ali convidaria um nó a apagar a evidência de outro sem que
    nada acuse.

    `refused` é campo de domínio, e não cálculo do apresentador: sem isso, a
    invariante "recusa não cita e não é checada" não seria verificável no lugar
    onde ela precisa valer.

    Este projeto não emite `citations` (exclusão declarada na seção 3 do FDD:
    citação por afirmação é padrão do rag-02) nem `rewritten_question` — a
    reescrita deste projeto é interna ao ciclo corretivo e é reportada em
    `meta.final_question` e `meta.attempts`.
    """

    text: str
    refused: bool
    hits: tuple[Hit, ...]
    timings: Timings
    meta: AnswerMeta

    def as_dict(self) -> dict[str, Any]:
        """Forma de fio do `Answer` da 1.2.0, com os extras em `meta`."""
        return {
            "text": self.text,
            "refused": self.refused,
            "hits": [hit.as_dict() for hit in self.hits],
            "timings": self.timings.as_dict(),
            "meta": self.meta.as_dict(),
        }


class IngestionReport(NamedTuple):
    """Resultado de uma indexação.

    `previous_chunks` maior que zero significa que havia índice anterior e ele
    foi SUBSTITUÍDO. Reconstruir é decisão de desenho: acrescentar geraria
    duplicatas, e duplicata em índice vetorial é pior que ausência, porque ocupa
    vaga entre os k mais próximos com o mesmo conteúdo.

    `chunk_size` e `chunk_overlap` voltam no relatório de propósito: são os
    valores efetivamente usados, e não os que foram pedidos. É o que permite
    comparar duas ingestões sem depender de lembrar o comando digitado.
    """

    pages: int
    chunks: int
    chunk_size: int
    chunk_overlap: int
    previous_chunks: int
    seconds: float

    def as_dict(self) -> dict[str, Any]:
        """Forma de fio do `IngestionReport` da 1.2.0."""
        return self._asdict()

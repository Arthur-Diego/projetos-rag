"""Objetos de domínio.

Não se chamam Entity: entidade implica identidade e ciclo de vida persistido.
Estes são objetos de valor, definidos apenas pelo conteúdo.

Esta camada é folha: **não importa nada do projeto e nada do LangChain.** É o
que permite ao estado do grafo e à camada HTTP falarem o mesmo vocabulário sem
que nenhum dos dois conheça o pgvector, o SQLite ou o Tavily.

**Duas fronteiras convivem aqui, e confundi-las é defeito silencioso.**
`RetrievedChunk` é o objeto INTERNO da busca de documentos: carrega o texto
inteiro do trecho e a distância vetorial. `Hit` é o que SOBE AO CLIENTE: carrega
só um excerto. Devolver `RetrievedChunk` na resposta HTTP mandaria o corpus
inteiro pelo fio a cada pergunta sem erro nenhum.

`Route` e `SqlOutcome` são o que este projeto acrescenta: a decisão do roteador
e o resultado do Text-to-SQL, ambos objetos de valor que atravessam do serviço
para o grafo sem carregar pydantic nem o `SQLDatabase` do LangChain.
"""

from typing import Any, Literal, NamedTuple

#: As três fontes que o roteador conhece. É `Literal`, e não `str`, porque os
#: valores viram `meta.route` no contrato e a fonte de despacho do grafo: um
#: destino fora do conjunto seria um nó de grafo inexistente. Os valores são em
#: português porque são DADO exposto ao cliente, não identificador de código.
Destination = Literal["documentos", "banco", "web"]


class Route(NamedTuple):
    """A decisão do roteador sobre onde buscar a resposta.

    `NamedTuple` e não o modelo pydantic da saída estruturada: o schema pydantic
    é detalhe do transporte com o LLM e não deve atravessar a fronteira para os
    nós do grafo. Os dublês da suíte implementam o roteador devolvendo isto, sem
    pydantic nenhum.

    `reason` não é decoração: é o que aparece no `steps`, no `meta.route_reason`
    e no LangSmith quando alguém vai entender por que uma pergunta de contagem
    acabou no caminho de documentos.
    """

    destination: Destination
    reason: str


class Page(NamedTuple):
    """Um documento de política lido do corpus, antes de ser dividido.

    `number` é 1-based, para humanos. Documentos de texto não têm paginação
    real; o número é a posição de bloco dentro do arquivo, preenchido pelo
    leitor, para que a procedência de cada chunk aponte a algo verificável.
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
    """Um trecho recuperado, com a distância que o trouxe (quando houve).

    Objeto INTERNO. É o que o repositório devolve e o que o nó de síntese usa
    como contexto.

    `distance` é DISTÂNCIA: menor é mais próximo. O contrato compartilhado
    documenta a escala; escrever pontuação (onde maior é melhor) neste campo
    inverteria a leitura de qualquer cliente que exiba "o mais próximo" usando o
    mínimo.

    `page` e `distance` são opcionais porque o caminho web também produz
    `RetrievedChunk`: um resultado da web tem `source` = URL, e não tem página
    nem distância vetorial nenhuma. Emitir 0.0 ali afirmaria "casamento
    perfeito", que é o oposto da verdade.
    """

    text: str
    source: str
    page: int | None = None
    distance: float | None = None


class SqlOutcome(NamedTuple):
    """O resultado do caminho banco: a query, o que ela devolveu e o que custou.

    `error` preenchido significa que o teto de autocorreção estourou sem uma
    query executável: o nó de síntese o traduz em recusa honesta (`refused`).
    `error` vazio significa que `sql` executou e `rows` é o resultado real.

    `attempts` é quantas tentativas de geração foram gastas (1 no melhor caso).
    Vai para o `steps` e é a evidência que o critério de aceite 5 lê.
    """

    sql: str
    rows: str
    attempts: int
    error: str | None = None

    @classmethod
    def failed(cls, attempts: int, error: str) -> "SqlOutcome":
        """O caminho banco desistiu depois de esgotar o teto."""
        return cls(sql="", rows="", attempts=attempts, error=error)


class Hit(NamedTuple):
    """Um trecho recuperado, como o cliente o vê.

    Serializa no `SearchHit` do contrato: só `source` é obrigatório, e `page` e
    `distance` saem AUSENTES quando não existem, nunca zerados.

    Este projeto não emite `score` nem `provenance` (não há fusão de rankings
    aqui) nem os campos multimodais da 1.3.0 (`kind`, `content_html`). Campo do
    contrato que o projeto não produz fica fora, em vez de ser preenchido com um
    valor inventado.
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

    O contrato reserva `timings` para os estágios que ele conhece. Aqui
    `search_s` carrega o tempo de BUSCAR NA FONTE escolhida (retrieve no
    pgvector, Text-to-SQL no SQLite ou busca no Tavily), e `generation_s` é a
    síntese. O tempo do roteador (`route_s`), que o contrato não prevê, vai para
    `meta`, e é por isso que ele mora em `AnswerMeta` e não aqui.
    """

    search_s: float
    generation_s: float

    def as_dict(self) -> dict[str, float]:
        """Forma de fio: `dict[str, float]`, toda chave com sufixo `_s`."""
        return {"search_s": self.search_s, "generation_s": self.generation_s}


class AnswerMeta(NamedTuple):
    """O que este projeto acrescenta à resposta, dentro de `Answer.meta`.

    **É aqui que o rag-06 conta o que fez.** O contrato compartilhado prevê
    exatamente este uso ("rota escolhida, ciclos do grafo, saltos"), e o ADR-006
    fixou que os extras não viram campo de primeiro nível: a resposta continua
    sendo superconjunto ESTRITO do contrato, e um consumidor do rag-01 ignora
    `meta` sem perceber diferença.

    `route`, `route_reason`, `source` e `steps` estão SEMPRE presentes numa
    resposta 200. `sql` só aparece no caminho banco quando a query executou;
    `sql_error` só aparece no caminho banco quando o teto de autocorreção
    estourou (os dois são mutuamente exclusivos: ou houve query, ou houve erro).
    `route_s` é omitido quando não foi medido, pela mesma regra de omissão.
    """

    route: Destination
    route_reason: str
    source: str
    steps: tuple[str, ...]
    sql: str | None = None
    sql_error: str | None = None
    route_s: float | None = None

    def as_dict(self) -> dict[str, Any]:
        """Forma de fio. `steps` vira lista; opcionais ausentes são omitidos."""
        payload: dict[str, Any] = {
            "route": self.route,
            "route_reason": self.route_reason,
            "source": self.source,
            "steps": list(self.steps),
        }
        if self.sql is not None:
            payload["sql"] = self.sql
        if self.sql_error is not None:
            payload["sql_error"] = self.sql_error
        if self.route_s is not None:
            payload["route_s"] = self.route_s
        return payload


class Answer(NamedTuple):
    """Resultado de uma consulta, com a evidência que a torna verificável.

    `hits` é TUPLA, não lista: o estado do grafo circula por vários nós e um
    valor mutável ali convidaria um nó a apagar a evidência de outro sem que
    nada acuse. No caminho banco `hits` é vazio: o resultado do SQL é evidência
    tabular, e mora em `meta.sql`, não em `SearchHit`.

    `refused` é campo de domínio, e não cálculo do apresentador: sem isso, a
    invariante "recusa não cita" não seria verificável no lugar onde precisa
    valer.
    """

    text: str
    refused: bool
    hits: tuple[Hit, ...]
    timings: Timings
    meta: AnswerMeta

    def as_dict(self) -> dict[str, Any]:
        """Forma de fio do `Answer` do contrato, com os extras em `meta`."""
        return {
            "text": self.text,
            "refused": self.refused,
            "hits": [hit.as_dict() for hit in self.hits],
            "timings": self.timings.as_dict(),
            "meta": self.meta.as_dict(),
        }


class IngestionReport(NamedTuple):
    """Resultado de uma indexação de documentos no pgvector.

    `previous_chunks` maior que zero significa que havia índice anterior e ele
    foi SUBSTITUÍDO. Reconstruir é decisão de desenho: acrescentar geraria
    duplicatas, e duplicata em índice vetorial ocupa vaga entre os k mais
    próximos com o mesmo conteúdo.
    """

    pages: int
    chunks: int
    chunk_size: int
    chunk_overlap: int
    previous_chunks: int
    seconds: float

    def as_dict(self) -> dict[str, Any]:
        """Forma de fio do `IngestionReport` do contrato."""
        return self._asdict()

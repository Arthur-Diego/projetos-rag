"""Apresentação no terminal.

**Único componente do pacote que escreve no terminal.** Uma política, um lugar:
stdout carrega o RESULTADO, stderr carrega o DIAGNÓSTICO. É o que permite
`python ask.py "..." > resposta.txt 2> caminho.log` separar a resposta do
caminho que a produziu.

Neste projeto o diagnóstico é metade do produto. O guia da trilha diz que "ver o
grafo com os ciclos ensina mais que qualquer print", e `node()` é a versão
barata disso: enquanto o `stream()` do LangGraph anda, cada nó aparece com a
linha que ele escreveu em `steps`. Sem isso, uma execução que reescreve a
pergunta duas vezes e cai na web é indistinguível de uma que respondeu de
primeira — as duas ficam paradas alguns segundos e imprimem um texto no fim.
"""

import sys
from pathlib import Path

from ..domain.models import Answer, Hit, IngestionReport
from ..graph.build import GraphEvent


class ConsoleReporter:
    """Escreve resultado em stdout e diagnóstico em stderr.

    Instância POR EXECUÇÃO: `node()` guarda quantas linhas de `steps` já
    mostrou, para não reimprimir a trilha inteira a cada evento. Um reporter
    global reaproveitado entre execuções mostraria a segunda pergunta começando
    do passo em que a primeira parou.
    """

    def __init__(self) -> None:
        self._steps_shown = 0

    # -- Saída de diagnóstico (stderr) --------------------------------------

    def diagnostic(self, message: str) -> None:
        print(message, file=sys.stderr)

    def failure(self, message: str) -> None:
        """Erro previsto. Vai para stderr; quem encerra o processo é o entrypoint."""
        self.diagnostic(f"erro: {message}")

    def files(self, directory: Path, names: list[str]) -> None:
        """Lista o que SERÁ indexado, antes de indexar.

        Um PDF que não deveria estar no corpus aparece aqui, e não quando uma
        resposta citar uma fonte estranha.
        """
        self.diagnostic(f"indexando {len(names)} PDF(s) de {directory}:")
        for name in names:
            self.diagnostic(f"  - {name}")

    def index_opened(self, total: int, k: int) -> None:
        self.diagnostic(f"índice: {total} trecho(s), k={k}")

    def node(self, event: GraphEvent) -> None:
        """Um nó acabou de rodar. Mostra o nome e o que ele registrou.

        Imprime apenas os passos NOVOS: `steps` é canal acumulador, então o
        estado de cada evento carrega a trilha inteira desde o início.
        """
        steps = event.state.get("steps", [])
        novos = steps[self._steps_shown :]
        self._steps_shown = len(steps)
        if novos:
            for step in novos:
                self.diagnostic(f"  -> {step}")
        else:
            # Nó que não escreveu passo nenhum não deveria existir neste grafo,
            # mas silenciar o evento esconderia justamente esse defeito.
            self.diagnostic(f"  -> {event.node}")

    # -- Saída de resultado (stdout) ----------------------------------------

    def answer(self, answer: Answer) -> None:
        """A resposta em stdout; evidência e caminho em stderr.

        O CAMINHO fecha o relatório porque é o que este projeto ensina: os
        mesmos `steps` que a API publica em `meta.steps` aparecem aqui, na
        ordem, com os contadores dos dois ciclos do ADR-004 ao lado.
        """
        print(answer.text)

        meta = answer.meta
        self.diagnostic("")
        if answer.refused:
            self.diagnostic("recusa: nenhum documento sustentou uma resposta.")
        self.diagnostic(f"fontes ({len(answer.hits)}):")
        for position, hit in enumerate(answer.hits, start=1):
            self.diagnostic(f"  [{position}] {self._hit_line(hit)}")

        self.diagnostic("caminho:")
        for step in meta.steps:
            self.diagnostic(f"  -> {step}")

        self.diagnostic(
            f"reescritas: {meta.attempts} | regenerações: {meta.regenerations} | "
            f"web: {'sim' if meta.web_search_used else 'não'} | "
            f"fundamentada: {'sim' if meta.grounded else 'não'}"
        )
        self.diagnostic(f"pergunta final: {meta.final_question}")
        self.diagnostic(self._timing_line(answer))

    def ingestion(self, report: IngestionReport) -> None:
        """O relatório da indexação. Vai para stdout: é o RESULTADO da operação."""
        print(f"  páginas lidas ...... {report.pages}")
        print(f"  chunks indexados ... {report.chunks}")
        print(f"  chunk_size ......... {report.chunk_size}")
        print(f"  chunk_overlap ...... {report.chunk_overlap}")
        print(f"  chunks anteriores .. {report.previous_chunks}")
        print(f"  tempo .............. {report.seconds:.1f}s")

    # -- Formatação ---------------------------------------------------------

    @staticmethod
    def _hit_line(hit: Hit) -> str:
        """Uma linha por fonte.

        Página e distância são OMITIDAS quando não existem, e a omissão tem
        significado: um trecho vindo da busca web tem URL na fonte e não tem
        nem página nem distância vetorial. Imprimir `p.0` ali afirmaria uma
        procedência que não houve.
        """
        parts = [hit.source]
        if hit.page is not None:
            parts.append(f"p.{hit.page}")
        if hit.distance is not None:
            parts.append(f"distância {hit.distance:.4f}")
        return " ".join(parts)

    @staticmethod
    def _timing_line(answer: Answer) -> str:
        """Os tempos dos estágios que rodaram, na ordem do pipeline.

        Junta `timings` (o que o contrato prevê) e os três de `meta`: no
        terminal a repartição do contrato não interessa a ninguém, e ver
        `grade_s` ao lado de `search_s` é o que mostra onde o ciclo custou.
        """
        medidas = {**answer.timings.as_dict(), **answer.meta.as_dict()}
        tempos = [
            f"{name}={value:.2f}s"
            for name, value in medidas.items()
            if name.endswith("_s") and isinstance(value, float)
        ]
        return "tempos: " + (" | ".join(tempos) if tempos else "sem medição")

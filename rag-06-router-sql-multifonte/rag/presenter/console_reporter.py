"""Apresentação no terminal.

**Único componente do pacote que escreve no terminal.** Uma política, um lugar:
stdout carrega o RESULTADO, stderr carrega o DIAGNÓSTICO. É o que permite
`python ask.py "..." > resposta.txt 2> caminho.log` separar a resposta do caminho
que a produziu.

Neste projeto o diagnóstico é metade do produto: ver o roteador escolher a fonte
e o Text-to-SQL se corrigir é o que se aprende. `node()` é a versão barata disso:
enquanto o `stream()` do LangGraph anda, cada nó aparece com a linha que escreveu
em `steps`.
"""

import sys
from pathlib import Path

from ..domain.models import Answer, Hit, IngestionReport
from ..graph.build import GraphEvent


class ConsoleReporter:
    """Escreve resultado em stdout e diagnóstico em stderr.

    Instância POR EXECUÇÃO: `node()` guarda quantas linhas de `steps` já mostrou,
    para não reimprimir a trilha inteira a cada evento.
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
        """Lista o que SERÁ indexado, antes de indexar."""
        self.diagnostic(f"indexando {len(names)} documento(s) de {directory}:")
        for name in names:
            self.diagnostic(f"  - {name}")

    def node(self, event: GraphEvent) -> None:
        """Um nó acabou de rodar. Mostra apenas os passos NOVOS de `steps`."""
        steps = event.state.get("steps", [])
        novos = steps[self._steps_shown :]
        self._steps_shown = len(steps)
        if novos:
            for step in novos:
                self.diagnostic(f"  -> {step}")
        else:
            self.diagnostic(f"  -> {event.node}")

    # -- Saída de resultado (stdout) ----------------------------------------

    def answer(self, answer: Answer) -> None:
        """A resposta em stdout; rota, fonte, SQL e caminho em stderr.

        O caminho fecha o relatório porque é o que este projeto ensina: a rota
        escolhida, a fonte citada e (no caminho banco) o SQL executado.
        """
        print(answer.text)

        meta = answer.meta
        self.diagnostic("")
        if answer.refused:
            self.diagnostic("recusa: a fonte escolhida não sustentou uma resposta.")
        self.diagnostic(f"rota: {meta.route} ({meta.route_reason})")
        self.diagnostic(f"fonte: {meta.source}")
        if meta.sql is not None:
            self.diagnostic(f"sql: {meta.sql}")
        if answer.hits:
            self.diagnostic(f"trechos ({len(answer.hits)}):")
            for position, hit in enumerate(answer.hits, start=1):
                self.diagnostic(f"  [{position}] {self._hit_line(hit)}")

        self.diagnostic("caminho:")
        for step in meta.steps:
            self.diagnostic(f"  -> {step}")
        self.diagnostic(self._timing_line(answer))

    def ingestion(self, report: IngestionReport) -> None:
        """O relatório da indexação. Vai para stdout: é o RESULTADO da operação."""
        print(f"  documentos lidos ... {report.pages}")
        print(f"  chunks indexados ... {report.chunks}")
        print(f"  chunk_size ......... {report.chunk_size}")
        print(f"  chunk_overlap ...... {report.chunk_overlap}")
        print(f"  chunks anteriores .. {report.previous_chunks}")
        print(f"  tempo .............. {report.seconds:.1f}s")

    # -- Formatação ---------------------------------------------------------

    @staticmethod
    def _hit_line(hit: Hit) -> str:
        """Uma linha por fonte. Página e distância OMITIDAS quando não existem."""
        parts = [hit.source]
        if hit.page is not None:
            parts.append(f"p.{hit.page}")
        if hit.distance is not None:
            parts.append(f"distância {hit.distance:.4f}")
        return " ".join(parts)

    @staticmethod
    def _timing_line(answer: Answer) -> str:
        """Os tempos dos estágios que rodaram, na ordem do pipeline."""
        medidas = {**answer.timings.as_dict(), **answer.meta.as_dict()}
        tempos = [
            f"{name}={value:.2f}s"
            for name, value in medidas.items()
            if name.endswith("_s") and isinstance(value, float)
        ]
        return "tempos: " + (" | ".join(tempos) if tempos else "sem medição")

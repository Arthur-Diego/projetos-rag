"""Leitura do corpus de documentos de política.

Camada de repositório: aqui o mundo externo é o sistema de arquivos. O que sobe
daqui é domínio puro (`Page`).

Ao contrário do rag-01 a rag-05 (PDF), o corpus do caminho documentos deste
projeto são documentos de política em texto/markdown (README, seção "Projeto 6":
"um punhado de documentos de política"). Sem `PyPDFLoader` nem dependência
nativa: um loader de texto simples basta, e o que este projeto estuda é o
roteamento, não a extração.
"""

from pathlib import Path
from typing import Final, Protocol

from ..domain.models import Page

#: Extensões que entram no corpus de documentos. `.md` e `.txt`: política em
#: texto puro. O seed do banco (`.sql`) fica de fora de propósito — ele é dado
#: do caminho banco, não documento a indexar.
TEXT_SUFFIXES: Final = (".md", ".txt")


class CorpusReader(Protocol):
    """Contrato de qualquer leitor de corpus."""

    def files(self) -> list[Path]:
        """Lista o que SERÁ lido, sem ler.

        Existe separado de `read()` porque duas coisas precisam da lista antes
        de o trabalho começar: o relatório, que mostra ao autor o que vai ser
        indexado, e a validação de corpus vazio, que é barata e roda ANTES de
        qualquer chamada paga.
        """
        ...

    def read(self) -> list[Page]:
        """As páginas com texto, na ordem dos arquivos."""
        ...


class TextCorpusReader:
    """Adaptador de leitura de documentos de texto de um diretório."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def files(self) -> list[Path]:
        """Glob NÃO recursivo dos documentos de texto do corpus.

        Ordenado para que duas ingestões do mesmo corpus produzam a mesma ordem
        de chunks, o que torna `previous_chunks` comparável.
        """
        if not self._directory.exists():
            return []
        return sorted(
            path
            for path in self._directory.iterdir()
            if path.is_file() and path.suffix.lower() in TEXT_SUFFIXES
        )

    def read(self) -> list[Page]:
        """Lê cada documento como uma página, descartando os vazios.

        Um documento sem texto é descartado silenciosamente. O corpus INTEIRO
        sem texto é outra coisa, e quem decide o que fazer com isso é a facade —
        esta camada não conhece regra de negócio.
        """
        pages: list[Page] = []
        for index, path in enumerate(self.files(), start=1):
            text = path.read_text(encoding="utf-8").strip()
            if not text:
                continue
            pages.append(Page(text=text, source=path.name, number=index))
        return pages

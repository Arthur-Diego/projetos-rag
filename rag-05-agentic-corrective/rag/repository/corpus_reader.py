"""Leitura do corpus de entrada.

Camada de repositório: aqui o mundo externo é o sistema de arquivos e o formato
PDF. O que sobe daqui é domínio puro (`Page`), com a página já 1-based.

O loader é o `PyPDFLoader` (seção 4 do FDD e diagrama de ingestão), e não o
`unstructured` com `hi_res` do rag-04: este projeto não tem dependência nativa
via apt, porque o que ele estuda é o grafo, não a extração.
"""

from pathlib import Path
from typing import Protocol

from langchain_community.document_loaders import PyPDFLoader

from ..domain.models import Page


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
        """As páginas com texto extraível, na ordem dos arquivos."""
        ...


class PdfCorpusReader:
    """Adaptador do PyPDFLoader sobre um diretório de PDFs."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def files(self) -> list[Path]:
        """Glob NÃO recursivo, e isso é uma decisão, não um descuido.

        `pdfs/*.pdf` alcança o corpus indexado; um subdiretório fica de fora. É
        o precedente do rag-01 e do rag-03: subdiretório de `pdfs/` é lugar de
        corpus de CONTROLE, e indexá-lo faria um teste negativo passar a testar
        nada, sem nenhum sintoma.

        Ordenado para que duas ingestões do mesmo corpus produzam a mesma ordem
        de chunks — o que torna `previous_chunks` comparável.
        """
        return sorted(self._directory.glob("*.pdf"))

    def read(self) -> list[Page]:
        """Lê as páginas com texto, descartando as vazias.

        Página sem texto é descartada silenciosamente: PDF com capa em imagem é
        normal e não deve derrubar a ingestão. O corpus INTEIRO sem texto é
        outra coisa, e quem decide o que fazer com isso é a facade — esta camada
        não conhece regra de negócio.
        """
        pages: list[Page] = []
        for path in self.files():
            for document in PyPDFLoader(str(path)).load():
                text = document.page_content.strip()
                if not text:
                    continue
                pages.append(
                    Page(
                        text=text,
                        source=path.name,
                        # O PyPDFLoader numera a partir de ZERO. A conversão
                        # acontece aqui, uma vez só; espalhá-la pelos
                        # consumidores é como uma resposta acaba citando a
                        # página anterior à correta.
                        number=_page_number(document.metadata.get("page")),
                    )
                )
        return pages


def _page_number(value: object) -> int:
    """Número 1-based da página a partir do metadado 0-based do loader."""
    if isinstance(value, bool) or not isinstance(value, int):
        return 1
    return value + 1

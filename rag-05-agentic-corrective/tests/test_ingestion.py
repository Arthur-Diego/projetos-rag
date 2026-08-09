"""Ingestão: validações que rodam ANTES do dinheiro, e o relatório.

Nenhum teste aqui toca PDF, OpenAI ou FAISS: o que a `IngestionFacade` precisa
provar é a orquestração, e ela é a mesma com um leitor de disco ou com o dublê.
"""

import pytest

from rag.domain.models import Page
from rag.exceptions import EmptyCorpusException, InvalidParameterException
from rag.facade.ingestion import IngestionFacade
from rag.service.chunking import ChunkingService

from .fakes import FakeCorpusReader, RecordingRepository

PAGINAS = [
    Page(text="Severo Snape é o mestre de Poções. " * 40, source="hp.pdf", number=1),
    Page(text="Minerva McGonagall ensina Transfiguração. " * 40, source="hp.pdf", number=2),
]


def build(
    pages: list[Page] | None = None,
    chunk_size: int = 1000,
    chunk_overlap: int = 150,
    repository: RecordingRepository | None = None,
) -> tuple[IngestionFacade, RecordingRepository]:
    repo = repository if repository is not None else RecordingRepository()
    facade = IngestionFacade(
        reader=FakeCorpusReader(PAGINAS if pages is None else pages),
        chunking=ChunkingService(chunk_size, chunk_overlap),
        repository=repo,
    )
    return facade, repo


class TestValidacaoDeParametros:
    """422 antes de qualquer chamada paga."""

    def test_overlap_maior_ou_igual_ao_size_e_recusado(self) -> None:
        """Nunca um índice inchado: a recusa vem na CONSTRUÇÃO do serviço.

        Sobreposição maior ou igual ao tamanho faz cada pedaço conter o
        anterior. O splitter aceitaria, os embeddings seriam pagos por texto
        repetido e a busca pioraria — tudo sem uma linha de erro.
        """
        with pytest.raises(InvalidParameterException) as erro:
            ChunkingService(chunk_size=500, chunk_overlap=500)

        mensagem = str(erro.value)
        assert "chunk_overlap" in mensagem and "chunk_size" in mensagem
        # A mensagem instrui, não só constata: é a convenção de erro do projeto.
        assert "15%" in mensagem

    def test_overlap_acima_do_size_e_recusado(self) -> None:
        with pytest.raises(InvalidParameterException):
            ChunkingService(chunk_size=400, chunk_overlap=600)

    def test_size_fora_da_faixa_e_recusado(self) -> None:
        with pytest.raises(InvalidParameterException):
            ChunkingService(chunk_size=10, chunk_overlap=0)

    def test_overlap_negativo_e_recusado(self) -> None:
        with pytest.raises(InvalidParameterException):
            ChunkingService(chunk_size=1000, chunk_overlap=-1)

    def test_parametros_validos_constroem_o_servico(self) -> None:
        servico = ChunkingService(chunk_size=400, chunk_overlap=40)

        assert servico.chunk_size == 400
        assert servico.chunk_overlap == 40


class TestCorpusVazio:
    """`pdfs/` sem PDF é 422, e o índice anterior sobrevive."""

    def test_sem_pdf_a_ingestao_recusa_com_instrucao(self) -> None:
        facade, repo = build(pages=[])
        # O leitor dublê deriva a lista de arquivos das páginas: sem páginas,
        # não há arquivo, que é exatamente o estado de um `pdfs/` vazio.

        with pytest.raises(EmptyCorpusException) as erro:
            facade.ingest()

        mensagem = str(erro.value)
        assert "pdfs/" in mensagem
        assert "coloque os PDFs" in mensagem
        # O índice anterior NÃO foi tocado: reconstruir só acontece no fim.
        assert repo.rebuilds == 0

    def test_paginas_sem_texto_nao_apagam_o_indice(self) -> None:
        """Corpus ilegível (PDF escaneado) também preserva o índice.

        O arquivo existe, então a primeira validação passa; o que falha é a
        ausência de chunks. A promessa de preservação vale nos dois casos, e
        aqui isso é consequência da ordem: `rebuild` é o último passo.
        """
        facade, repo = build(pages=[Page(text="", source="scan.pdf", number=1)])

        with pytest.raises(EmptyCorpusException) as erro:
            facade.ingest()

        assert "texto extraível" in str(erro.value)
        assert repo.rebuilds == 0


class TestRelatorio:
    """O `IngestionReport` conta o que aconteceu, com os valores efetivos."""

    def test_primeira_ingestao_reporta_todos_os_campos(self) -> None:
        facade, repo = build(chunk_size=200, chunk_overlap=20)

        report = facade.ingest()

        assert report.pages == 2
        assert report.chunks > 0
        # Os valores EFETIVOS, não os default: é o que torna duas ingestões
        # comparáveis sem depender de lembrar o comando digitado.
        assert report.chunk_size == 200
        assert report.chunk_overlap == 20
        assert report.previous_chunks == 0
        assert report.seconds >= 0.0
        assert repo.rebuilds == 1
        assert len(repo.chunks) == report.chunks

    def test_procedencia_sobrevive_a_divisao(self) -> None:
        """Sem `source` e `page` no chunk, a resposta não é verificável."""
        facade, repo = build(chunk_size=200, chunk_overlap=20)
        facade.ingest()

        assert {chunk.source for chunk in repo.chunks} == {"hp.pdf"}
        assert {chunk.page for chunk in repo.chunks} == {1, 2}

    def test_reingestao_reporta_os_chunks_da_rodada_anterior(self) -> None:
        """Substitui, não acrescenta — e o relatório prova qual das duas.

        `previous_chunks > 0` é a evidência de que havia índice e ele foi
        trocado. Se a ingestão somasse em vez de reconstruir, o índice teria o
        dobro dos chunks e a busca devolveria resultados duplicados, sem erro.
        """
        repo = RecordingRepository()

        facade, _ = build(chunk_size=200, chunk_overlap=20, repository=repo)
        primeira = facade.ingest()

        facade, _ = build(chunk_size=200, chunk_overlap=20, repository=repo)
        segunda = facade.ingest()

        assert primeira.previous_chunks == 0
        assert segunda.previous_chunks == primeira.chunks
        assert segunda.chunks == primeira.chunks
        # Substituição: o índice tem os chunks de UMA rodada, não das duas.
        assert len(repo.chunks) == segunda.chunks

    def test_chunking_menor_produz_mais_chunks(self) -> None:
        """Sanidade do parâmetro: ele chega mesmo ao splitter."""
        grande, _ = build(chunk_size=1000, chunk_overlap=100)
        pequeno, _ = build(chunk_size=200, chunk_overlap=20)

        assert pequeno.ingest().chunks > grande.ingest().chunks


class TestListagem:
    """A listagem vem antes do trabalho."""

    def test_files_lista_os_nomes_sem_ingerir(self) -> None:
        facade, repo = build()

        assert facade.files() == ["hp.pdf"]
        assert repo.rebuilds == 0

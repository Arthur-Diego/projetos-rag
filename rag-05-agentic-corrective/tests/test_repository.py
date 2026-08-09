"""Repositório FAISS: persistência em disco e busca com procedência.

Estes testes rodam o FAISS DE VERDADE, em diretório temporário, com embeddings
dublê. É deliberado: o que o ADR-002 promete é que o índice sobreviva ao
processo, e um dublê de índice não teria como provar isso — provaria só que o
dublê funciona. O que fica de fora é a chamada paga de embedding, não o FAISS.
"""

from pathlib import Path

import pytest

from rag.domain.models import Chunk
from rag.exceptions import EmptyIndexException
from rag.repository.faiss_adapter import FaissVectorRepository

from .fakes import DeterministicEmbeddings

CHUNKS = [
    Chunk(text="severo snape mestre de pocoes", source="hp.pdf", page=102),
    Chunk(text="minerva mcgonagall transfiguracao", source="hp.pdf", page=51),
    Chunk(text="alvo dumbledore diretor de hogwarts", source="hp.pdf", page=17),
    Chunk(text="rubeo hagrid guarda das chaves", source="hp.pdf", page=64),
]


@pytest.fixture
def index_dir(tmp_path: Path) -> Path:
    return tmp_path / "faiss"


class TestIndiceAusente:
    """Índice que não existe é 409, e nunca custa dinheiro."""

    def test_buscar_sem_indice_levanta_a_excecao_do_409(
        self, index_dir: Path
    ) -> None:
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())

        with pytest.raises(EmptyIndexException) as erro:
            repo.search("quem ensina pocoes", k=4)

        assert "ingest.py" in str(erro.value)

    def test_require_index_sem_indice_levanta(self, index_dir: Path) -> None:
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())

        with pytest.raises(EmptyIndexException):
            repo.require_index()

    def test_diretorio_vazio_conta_como_ausente(self, index_dir: Path) -> None:
        """Estado de um clone novo: `data/` está no `.gitignore` da raiz.

        Tratar diretório vazio como índice válido faria o `load_local` estourar
        com o erro cru do FAISS em vez do 409 que o contrato promete.
        """
        index_dir.mkdir(parents=True)
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())

        assert repo.exists() is False
        with pytest.raises(EmptyIndexException):
            repo.require_index()

    def test_contagem_anterior_e_zero_sem_indice(self, index_dir: Path) -> None:
        """`previous_chunks` da primeira ingestão. Ausência é resposta, não erro."""
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())

        assert repo.existing_count() == 0
        # E não custou embedding nenhum: nem sequer houve o que carregar.
        assert repo.exists() is False


class TestRoundTrip:
    """O índice sobrevive ao processo — é a razão de ser do ADR-002."""

    def test_save_e_load_preservam_a_busca(self, index_dir: Path) -> None:
        """Grava com uma instância, busca com OUTRA, sem reconstruir.

        A segunda instância é o que simula `ask.py` rodando depois do
        `ingest.py`: se ela precisasse reindexar, os embeddings do corpus seriam
        pagos a cada execução, que é o erro de custo central deste projeto.
        """
        escritor = FaissVectorRepository(index_dir, DeterministicEmbeddings())
        escritor.rebuild(list(CHUNKS))

        assert (index_dir / "index.faiss").is_file()
        assert (index_dir / "index.pkl").is_file()

        embeddings = DeterministicEmbeddings()
        leitor = FaissVectorRepository(index_dir, embeddings)
        hits = leitor.search("severo snape mestre de pocoes", k=2)

        assert hits[0].source == "hp.pdf"
        assert hits[0].page == 102
        # O corpus NÃO foi re-vetorizado na leitura: só a pergunta.
        assert embeddings.embed_documents_calls == 0
        assert embeddings.embed_query_calls == 1

    def test_busca_devolve_ate_k_documentos_com_procedencia(
        self, index_dir: Path
    ) -> None:
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())
        repo.rebuild(list(CHUNKS))

        hits = repo.search("quem e o diretor de hogwarts", k=3)

        assert len(hits) == 3
        for hit in hits:
            assert hit.source == "hp.pdf"
            assert hit.page in {17, 51, 64, 102}
            assert hit.distance is not None
            # Distância: MENOR é mais próximo. Nunca negativa em métrica L2.
            assert hit.distance >= 0.0

    def test_k_maior_que_o_corpus_devolve_o_que_ha(self, index_dir: Path) -> None:
        """"Até k", não "exatamente k": corpus pequeno não é erro."""
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())
        repo.rebuild(list(CHUNKS))

        assert len(repo.search("hogwarts", k=20)) == len(CHUNKS)

    def test_hits_saem_ordenados_do_mais_proximo_ao_mais_distante(
        self, index_dir: Path
    ) -> None:
        """A ordem é a promessa da busca; inverter a escala a destruiria."""
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())
        repo.rebuild(list(CHUNKS))

        distancias = [
            hit.distance for hit in repo.search("severo snape pocoes", k=4)
        ]

        assert all(d is not None for d in distancias)
        assert distancias == sorted(d for d in distancias if d is not None)

    def test_contagem_do_indice_e_o_numero_de_chunks(self, index_dir: Path) -> None:
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())
        repo.rebuild(list(CHUNKS))

        assert repo.count() == len(CHUNKS)
        assert repo.require_index() == len(CHUNKS)


class TestReconstrucao:
    """Reconstruir substitui; não acrescenta."""

    def test_rebuild_devolve_a_contagem_anterior_e_substitui(
        self, index_dir: Path
    ) -> None:
        repo = FaissVectorRepository(index_dir, DeterministicEmbeddings())
        repo.rebuild(list(CHUNKS))

        # Segunda rodada com um corpus MENOR: se a ingestão somasse, a contagem
        # subiria para 5 em vez de cair para 1.
        anterior = FaissVectorRepository(
            index_dir, DeterministicEmbeddings()
        ).rebuild([Chunk(text="apenas um chunk", source="outro.pdf", page=1)])

        assert anterior == len(CHUNKS)
        assert (
            FaissVectorRepository(index_dir, DeterministicEmbeddings()).count() == 1
        )

    def test_indice_reconstruido_e_lido_do_disco_por_um_processo_novo(
        self, index_dir: Path
    ) -> None:
        """Instância nova, sem memória: só o disco responde."""
        FaissVectorRepository(index_dir, DeterministicEmbeddings()).rebuild(
            list(CHUNKS)
        )

        hits = FaissVectorRepository(
            index_dir, DeterministicEmbeddings()
        ).search("rubeo hagrid guarda das chaves", k=1)

        assert hits[0].page == 64

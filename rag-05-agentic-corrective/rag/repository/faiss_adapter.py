"""Índice vetorial FAISS, in-process e persistido em disco (ADR-002).

Camada de repositório: tudo que fala com o mundo externo. Aqui o mundo externo
é o `faiss` embarcado e o sistema de arquivos.

**Este é o único projeto da trilha sem container de vector store.** Não há host,
porta, healthcheck nem `docker-compose.yml`: há um diretório. Em compensação,
persistir passa a ser responsabilidade do código — sem `save_local`, cada
execução reconstruiria o índice e repagaria os embeddings do corpus inteiro, que
é exatamente o erro de custo que este projeto existe para ensinar.

Nada do vocabulário do FAISS atravessa a fronteira: o que sobe daqui é
`RetrievedChunk`, domínio puro. É o que permite ao grafo (task_03) ser testado
com um dublê em memória, sem índice nenhum.
"""

from pathlib import Path
from typing import Protocol

from langchain_community.vectorstores import FAISS
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from ..domain.models import Chunk, RetrievedChunk
from ..exceptions import EmptyIndexException

#: Nome base dos arquivos que o FAISS escreve no diretório (`index.faiss` e
#: `index.pkl`). É o default do `save_local`, fixado aqui como constante porque
#: `exists()` precisa saber o que procurar sem carregar nada.
INDEX_NAME = "index"


class VectorRepository(Protocol):
    """Contrato de qualquer índice consultável pelo grafo.

    Deliberadamente MÍNIMO. O nó `retrieve` só precisa buscar; quem constrói o
    índice é a ingestão, que conhece a implementação concreta. Um Protocol que
    exigisse `rebuild` obrigaria todo dublê da suíte de consulta a implementar
    escrita que ele nunca usa.
    """

    def search(self, query: str, k: int) -> list[RetrievedChunk]:
        """Os k trechos mais próximos da consulta, do mais próximo ao mais distante."""
        ...

    def count(self) -> int:
        """Quantos trechos há no índice."""
        ...


class IndexWriter(Protocol):
    """Contrato do lado de ESCRITA, usado pela ingestão.

    Separado do `VectorRepository` de propósito, e não por simetria: os dois
    lados têm chamadores diferentes (a ingestão escreve, o grafo lê) e ciclos de
    vida diferentes. Fundi-los num Protocol único obrigaria todo dublê de
    consulta a implementar `rebuild`, que ele nunca chama — e um método
    implementado só para satisfazer o verificador de tipos é um método que
    ninguém mantém correto.
    """

    def rebuild(self, chunks: list[Chunk]) -> int:
        """Reconstrói o índice e devolve quantos trechos o anterior tinha."""
        ...


class FaissVectorRepository:
    """Adaptador do FAISS sobre um diretório do disco.

    O índice é carregado SOB DEMANDA e mantido em memória: `serve.py` responde
    muitas perguntas por processo, e recarregar o disco a cada `/ask` desperdiça
    o ganho que a persistência trouxe.
    """

    def __init__(self, index_dir: Path, embeddings: Embeddings) -> None:
        self._index_dir = index_dir
        self._embeddings = embeddings
        self._store: FAISS | None = None

    # -- Estado do índice ---------------------------------------------------

    def exists(self) -> bool:
        """Há índice gravado neste diretório.

        Checa o ARQUIVO, e não o diretório: `data/faiss/` vazio é o estado em
        que fica um clone novo (o `.gitignore` da raiz do workspace exclui
        `data/`), e tratá-lo como índice válido faria o `load_local` estourar
        com `RuntimeError` do FAISS em vez do 409 que o contrato promete.
        """
        return (self._index_dir / f"{INDEX_NAME}.faiss").is_file()

    def existing_count(self) -> int:
        """Quantos trechos o índice ATUAL tem, ou 0 se não houver índice.

        É o `previous_chunks` do `IngestionReport`. Separado de `count()` de
        propósito: aqui a ausência é resposta legítima (ninguém ingeriu ainda),
        enquanto em `count()` ela é o erro 409.
        """
        if not self.exists():
            return 0
        return int(self._load().index.ntotal)

    def count(self) -> int:
        """Quantos trechos há no índice.

        Raises:
            EmptyIndexException: se não há índice em disco.
        """
        return self.require_index()

    def require_index(self) -> int:
        """Confirma que há o que consultar e devolve quantos trechos existem.

        Chamada ANTES de qualquer estágio pago do grafo (precedente do rag-03):
        perguntar contra índice ausente não deve custar dinheiro.

        Raises:
            EmptyIndexException: vira 409 na API e exit 1 na CLI.
        """
        if not self.exists():
            raise EmptyIndexException(
                f"não há índice FAISS em {self._index_dir}.\n"
                "       rode `python ingest.py` para indexar os PDFs de pdfs/."
            )
        total = self._load().index.ntotal
        if total == 0:
            raise EmptyIndexException(
                f"o índice FAISS em {self._index_dir} está vazio.\n"
                "       rode `python ingest.py` para indexar os PDFs de pdfs/."
            )
        return int(total)

    # -- Escrita ------------------------------------------------------------

    def rebuild(self, chunks: list[Chunk]) -> int:
        """Reconstrói o índice do zero a partir dos chunks e grava em disco.

        Devolve quantos trechos o índice ANTERIOR tinha, para o relatório.

        Reconstrói, e não acrescenta: rodar duas vezes sem reconstruir produziria
        duplicatas, e duplicata em índice vetorial ocupa vaga entre os k mais
        próximos com o mesmo conteúdo.

        **A ordem é deliberada.** O índice novo é construído em memória ANTES de
        o `save_local` tocar o disco, então uma falha no embedding (503 da
        OpenAI) deixa o índice ANTERIOR intacto. Aqui isso é seguro porque a
        substituição é atômica do ponto de vista do leitor: `save_local`
        sobrescreve os dois arquivos de uma vez, e não há janela em que o
        diretório exista meio escrito com conteúdo de duas ingestões.
        """
        previous = self.existing_count()

        documents = [
            Document(
                page_content=chunk.text,
                metadata={"source": chunk.source, "page": chunk.page},
            )
            for chunk in chunks
        ]
        store = FAISS.from_documents(documents, self._embeddings)

        self._index_dir.mkdir(parents=True, exist_ok=True)
        store.save_local(str(self._index_dir), index_name=INDEX_NAME)
        self._store = store
        return previous

    # -- Leitura ------------------------------------------------------------

    def search(self, query: str, k: int) -> list[RetrievedChunk]:
        """Os k trechos mais próximos, já convertidos em domínio.

        O FAISS devolve `(Document, score)` onde o score da métrica padrão (L2)
        é DISTÂNCIA: menor é mais próximo. Ele sobe como `distance`, sem
        conversão, porque é a mesma escala que o contrato 1.2.0 documenta. A
        tentação de normalizá-lo em "similaridade" inverteria o sentido do campo
        sem nenhum erro visível.

        Raises:
            EmptyIndexException: se não há índice em disco.
        """
        self.require_index()
        results = self._load().similarity_search_with_score(query, k=k)
        return [
            RetrievedChunk(
                text=document.page_content,
                source=str(document.metadata.get("source", "desconhecido")),
                page=_as_page(document.metadata.get("page")),
                distance=float(distance),
            )
            for document, distance in results
        ]

    def _load(self) -> FAISS:
        if self._store is None:
            self._store = FAISS.load_local(
                str(self._index_dir),
                self._embeddings,
                index_name=INDEX_NAME,
                # O `load_local` desempacota um pickle e por isso exige a flag.
                # É aceitável AQUI e só aqui: o índice é gerado pelo próprio
                # `ingest.py` deste projeto, nesta máquina, e nunca vem de fora
                # (ADR-002, risco 4 do FDD). Carregar um `data/faiss/` recebido
                # de terceiros seria executar código de terceiros.
                allow_dangerous_deserialization=True,
            )
        return self._store


def _as_page(value: object) -> int | None:
    """Página do metadado, ou None quando não há.

    Defensivo de propósito: o metadado atravessa um pickle e volta, e um índice
    gravado por uma versão anterior do código pode não ter a chave. `None` faz
    o campo ser OMITIDO da resposta, que é o comportamento correto do contrato;
    um `int(value)` cru viraria `TypeError` no meio de uma consulta.
    """
    if isinstance(value, bool) or not isinstance(value, int):
        return None
    return value

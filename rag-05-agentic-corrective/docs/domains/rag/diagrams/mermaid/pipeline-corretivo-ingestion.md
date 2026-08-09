### Fluxo de ingestão do corpus (`POST /ingest` e `ingest.py`)

Caminho da `IngestionFacade`: PDFs de `pdfs/` carregados com PyPDFLoader, divididos pelo
`RecursiveCharacterTextSplitter`, vetorizados uma única vez com `text-embedding-3-small`
e persistidos como índice FAISS em `data/faiss/` (ADR-002). O índice anterior é
substituído; execuções seguintes de `ask.py` e `serve.py` só carregam o disco.

```mermaid
flowchart TD
    inicio(["POST /ingest ou ingest.py"]) --> params["Parâmetros<br/>chunk_size 1000, chunk_overlap 150<br/>defaults expostos em GET /capabilities"]

    params --> valParams{"chunk_overlap >= chunk_size?"}
    valParams -- sim --> err422a["422 Problem<br/>parâmetro inválido"]
    valParams -- não --> loader["PyPDFLoader sobre pdfs/"]

    loader --> vazio{"pdfs/ vazio?"}
    vazio -- sim --> err422b["422 Problem<br/>coloque PDFs em pdfs/"]
    vazio -- não --> semTexto{"nenhuma página com<br/>texto extraível?"}
    semTexto -- sim --> err422c["422 Problem<br/>corpus sem texto extraível"]
    semTexto -- não --> paginas["Documentos por página<br/>metadados source e page"]

    paginas --> splitter["RecursiveCharacterTextSplitter<br/>chunk_size 1000, overlap 150"]
    splitter --> chunks["Chunks com metadados preservados"]
    chunks --> embed["OpenAIEmbeddings<br/>text-embedding-3-small"]

    embed --> falhaLLM{"OpenAI disponível?"}
    falhaLLM -- não --> err503["503 Problem<br/>SERVICE_UNAVAILABLE"]
    falhaLLM -- sim --> vetores["Vetores dos chunks"]

    vetores --> faiss["FAISS.from_documents<br/>índice reconstruído do zero"]
    faiss --> salvar["save_local em data/faiss/<br/>substitui o índice anterior"]
    salvar --> relatorio["IngestionReport<br/>pages, chunks, chunk_size, chunk_overlap,<br/>previous_chunks, seconds"]
    relatorio --> fim(["200 IngestionReport<br/>ou relatório no console pelo ConsoleReporter"])

    %% Consumo posterior do índice persistido
    salvar -.->|carga sem custo de embedding de corpus| consumo[["ask.py e serve.py carregam data/faiss/ com load_local"]]
```

Legenda: os losangos são as validações que devolvem `422` antes de qualquer chamada paga;
a aresta tracejada mostra que o custo de embedding do corpus é pago uma única vez, e as
execuções de consulta apenas carregam `data/faiss/`.

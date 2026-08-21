# ADR-001: o roteador é um nó de grafo LangGraph, não uma facade

- **Status:** aceito
- **Data:** 2026-08-20
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

A arquitetura em camadas do workspace prevê `facade/` como camada de orquestração de
casos de uso. No Projeto 6 a consulta é orquestrada por um grafo de estado do LangGraph:
um nó `route` classifica a pergunta e uma aresta condicional despacha para um de três
nós de fonte (documentos, banco, web), que convergem em um nó de síntese. A seção 5.1 da
guideline `arquitetura-em-camadas.md` já antecipa este caso ("o roteador é um nó de
grafo, não uma facade") e o ADR-001 do rag-05 estabeleceu o precedente para a consulta
agêntica.

A guideline exige que a adaptação vire ADR do projeto: a estrutura foi adaptada, não
abandonada.

## Decisão

**Na consulta, o pacote `graph/` substitui `facade/`.** Ele contém o `RouterState` (o
contrato do grafo), as funções-nó (`route`, `retrieve_docs`, `text_to_sql`,
`web_search`, `synthesize`) e a aresta condicional `despachar`. Os nós chamam `service/`
diretamente.

**A ingestão mantém a `IngestionFacade` clássica** em `facade/`: é um fluxo linear sem
ramificação, e nela a facade continua sendo orquestração de verdade.

As demais camadas permanecem como nos projetos 1 a 5: `config`, `domain`, `service`,
`repository`, `presenter`, `exceptions`, composition root em `composition.py`.

## Alternativas consideradas

### Manter `facade/` com uma RouterFacade fina sobre o grafo

Estrutura idêntica aos projetos 1 a 4, mas a facade não decidiria nada: receberia a
pergunta e delegaria ao `StateGraph`, que é quem classifica e despacha. Camada vazia é
custo de leitura sem benefício, e a guideline nomeia este caso como anti-padrão.
Rejeitada.

### Dissolver as camadas e escrever o grafo chamando OpenAI/pgvector/SQLite direto

O código mínimo do guia faz assim, e serve para aprender. Mas jogaria fora `Protocol`,
dublês de teste e a comparabilidade com os projetos anteriores (objetivo da trilha).
Rejeitada.

## Consequências

- Onde os projetos 1 a 4 têm `facade/` na consulta, este tem `graph/`, como o rag-05. O
  CLAUDE.md e o HLD avisam.
- Os nós são funções finas sobre `service/`, então a lógica cara de testar (o despacho do
  roteador, o laço de autocorreção) continua testável com dublês, sem tocar API paga.
- A diferença deste projeto para o rag-05 não está na forma (grafo), e sim no conteúdo: o
  grafo não tem ciclo de correção de recuperação; tem um leque de despacho.

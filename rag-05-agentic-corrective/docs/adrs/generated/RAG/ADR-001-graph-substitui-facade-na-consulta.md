# ADR-001: `graph/` substitui `facade/` na consulta; o StateGraph é a orquestração

- **Status:** aceito
- **Data:** 2026-08-08
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

A arquitetura em camadas do workspace prevê `facade/` como camada de orquestração de
casos de uso. No Projeto 5 a consulta é orquestrada por um grafo de estado do LangGraph:
nós, arestas condicionais e ciclos (retrieve → grade → rewrite → retrieve de novo). A
seção 5.1 da guideline `arquitetura-em-camadas.md` já registra o conflito: uma
`QueryFacade` chamando um `StateGraph` que chama serviços cria duas camadas de
orquestração empilhadas, uma delas vazia.

A guideline recomenda adaptar e exige que a adaptação vire ADR do projeto: a estrutura
foi adaptada, não abandonada.

## Decisão

**Na consulta, o pacote `graph/` substitui `facade/`.** Ele contém o `GraphState` (o
contrato do grafo), as funções-nó (retrieve, grade, rewrite, web_search, generate,
check_hallucination) e as arestas condicionais. Os nós chamam `service/` diretamente.

**A ingestão mantém a `IngestionFacade` clássica** em `facade/`: é um fluxo linear sem
ciclo, e nela a facade continua sendo orquestração de verdade.

As demais camadas permanecem como nos projetos 1 a 4: `config`, `domain`, `service`,
`repository`, `presenter`, `exceptions`, composition root em `composition.py`.

## Alternativas consideradas

### Manter `facade/` com uma QueryFacade fina sobre o grafo

Estrutura idêntica aos projetos anteriores, mas a facade não decidiria nada: receberia a
pergunta e delegaria ao `StateGraph`, que é quem de fato sequencia, decide e repete.
Camada vazia é custo de leitura sem benefício, e a guideline nomeia exatamente este caso
como anti-padrão. Rejeitada.

### Dissolver as camadas e escrever o grafo chamando OpenAI/FAISS direto

O código mínimo do guia faz assim, e serve para aprender. Mas jogaria fora `Protocol`,
dublês de teste e a comparabilidade com os projetos 1 a 4 (que é objetivo da trilha).
Rejeitada.

## Consequências

- A comparação entre projetos muda de forma: onde os anteriores têm `facade/`, este tem
  `graph/` na consulta. O CLAUDE.md e o HLD avisam.
- Os nós são funções finas sobre `service/`, então a lógica cara de testar (grading,
  decisão de aresta) continua testável com dublês, sem tocar API paga.
- O Projeto 6 tende a repetir a adaptação (roteador é nó de grafo, não facade), com ADR
  próprio lá.

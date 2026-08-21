# ADR-004: rota única por pergunta no MVP; rota híbrida como evolução aditiva

- **Status:** aceito
- **Data:** 2026-08-20
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

Uma pergunta pode, em princípio, precisar de mais de uma fonte: "quantos pedidos foram
cancelados em março e o que diz a política sobre isso?" combina banco e documentos. O
guia trata isso como o exercício 1 do Projeto 6 (roteador devolve uma lista, execução em
paralelo com `Send` do LangGraph). A pergunta é se o primeiro corte já deve suportar a
rota híbrida.

## Decisão

**No MVP o roteador devolve exatamente um destino** (`documentos` | `banco` | `web`), e a
aresta condicional `despachar` envia o estado a um único nó de fonte. A `Rota` tem
`destino: Literal[...]` singular.

**A rota híbrida fica como evolução aditiva futura:** quando entrar, o roteador passa a
devolver uma lista e os nós de fonte executam em paralelo via `Send`, convergindo no
mesmo `synthesize`. A mudança é aditiva (novo formato de `Rota`, novo fan-out) e não
quebra o caminho de rota única.

## Alternativas consideradas

### Suportar rota híbrida desde o MVP

Mais próximo de um assistente real. Mas dobra a complexidade do primeiro grafo (fan-out
paralelo, merge de contextos de origens diferentes, síntese multi-fonte) antes de o
roteamento simples estar validado. O critério "funcionou se" do guia é justamente três
perguntas indo para três destinos diferentes, não uma pergunta indo para dois. Rejeitada
para o MVP.

## Consequências

- O grafo do MVP é um leque simples: um nó de decisão, três nós de fonte mutuamente
  exclusivos, um nó de síntese. Fácil de ler, testar e tracear.
- O `synthesize` recebe o contexto de uma só fonte e declara `source_used` singular; a
  evolução para multi-fonte precisará generalizar isso.
- Perguntas genuinamente híbridas caem numa rota só no MVP (a que o roteador julgar
  dominante), com a justificativa visível no `steps`. É uma limitação conhecida e
  documentada, não um bug.

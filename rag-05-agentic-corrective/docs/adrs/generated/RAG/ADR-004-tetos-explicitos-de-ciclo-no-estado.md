# ADR-004: tetos explícitos de ciclo no estado do grafo

- **Status:** aceito
- **Data:** 2026-08-08
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

O grafo deste projeto tem dois ciclos: rewrite → retrieve (busca de novo com query
reescrita) e check_hallucination → generate (regenera resposta não fundamentada). Ciclo
sem condição de saída é o erro nº 7 do guia: o agente repete para sempre e o problema
aparece na fatura da OpenAI. O guia é enfático: "o `attempts >= 2` não é detalhe de
implementação, é a lição".

O nó de checagem de alucinação entrou no escopo por confirmação do autor na entrevista
de HLD (08/08/2026), com a condição de ter limite próprio.

## Decisão

**Cada ciclo tem um contador próprio no `GraphState`, com teto explícito:**

- `attempts`: reescritas de query. Teto 2. Estourou, a aresta `decidir` desvia para
  `web_search` (desiste do corpus local).
- `regeneration_attempts`: regenerações pós-checagem. Teto 2. Estourou, a resposta é
  entregue marcada como não fundamentada, em vez de tentar de novo.

Os tetos vivem em `config.py` (`RagProperties`), com os valores 2/2 como padrão, e as
arestas condicionais que os consultam são função pura: recebem o estado, devolvem o nome
do próximo nó. São o alvo número um da suíte de testes (com dublês, sem API paga).

## Alternativas consideradas

### `recursion_limit` do LangGraph como única proteção

O LangGraph tem um limite global de passos que estoura com exceção. Serve como cinto de
segurança, mas é indiscriminado: não distingue "reescreveu demais" de "regenerou
demais", e falha com erro em vez de degradar com resposta honesta. Mantido como backstop
padrão do framework, rejeitado como mecanismo principal.

### Um contador único para os dois ciclos

Menos campos no estado, mas acopla decisões independentes: duas reescritas legítimas
esgotariam o direito de regenerar. Rejeitada.

## Consequências

- Toda mudança de aresta em branch `exp/*` confere os tetos antes de rodar contra a API
  paga (regra registrada no gitflow do projeto).
- O pior caso de custo por pergunta é conhecido e calculável: (1 + 2 reescritas) rodadas
  de retrieve+grade, 1 busca web, (1 + 2) gerações e até 3 checagens.
- A resposta pode sair marcada como não fundamentada: o contrato da API precisa de um
  campo para isso, decidido no gate de contratos da primeira feature.

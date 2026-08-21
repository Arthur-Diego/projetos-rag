# ADR-005: observabilidade via LangSmith (cloud) e trilha `steps` no estado

- **Status:** aceito
- **Data:** 2026-08-20
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

O aprendizado central do projeto é ver o roteador decidir e o Text-to-SQL se corrigir.
Sem instrumentação, a decisão do grafo e as autocorreções ficam invisíveis. O rag-05
resolveu isso com LangSmith (ADR-003 daquele projeto) mais uma trilha `steps` barata
acumulada no estado, e a decisão foi manter a mesma abordagem aqui.

## Decisão

**Duas camadas de observabilidade, confirmadas pelo autor (20/08/2026):**

- **LangSmith (cloud)** como tracing completo do grafo: o despacho do roteador, as
  chamadas de LLM do Text-to-SQL e a síntese. Exige conta e, no `.env`,
  `LANGSMITH_TRACING=true` e `LANGSMITH_API_KEY` (o SDK `langsmith` já vem como
  dependência transitiva do `langchain`). Terceira chave do `.env`, junto de
  `OPENAI_API_KEY` e `TAVILY_API_KEY`.
- **Trilha `steps`** acumulada no `RouterState` com `operator.add`: rota escolhida e
  justificativa, SQL gerado e cada autocorreção, fonte citada. É devolvida na resposta e
  impressa pelo presenter, independente de haver LangSmith configurado.

## Alternativas consideradas

### Só a trilha `steps`, sem LangSmith

Elimina a terceira chave e a dependência de nuvem. Mas perde o tracing rico das chamadas
de LLM (prompts, tokens, latência por nó) que é o melhor instrumento para estudar por que
o roteador escolheu uma rota. Rejeitada no gate; o `steps` sozinho vira o modo degradado
quando a chave não está presente.

### Studio local (`langgraph dev`) em vez da nuvem

Roda offline. Mas o autor já adotou LangSmith no rag-05 e a consistência entre os dois
projetos vale mais aqui. Não escolhida.

## Consequências

- `.env.example` tem três chaves; o gitflow checa `.env` antes de todo commit.
- Sem `LANGSMITH_API_KEY`, o projeto continua funcionando: o tracing na nuvem desliga e a
  trilha `steps` permanece como observabilidade mínima.
- As métricas por pergunta (rota, número de autocorreções, fonte) são derivadas do
  próprio `steps`, sem instrumentação adicional.

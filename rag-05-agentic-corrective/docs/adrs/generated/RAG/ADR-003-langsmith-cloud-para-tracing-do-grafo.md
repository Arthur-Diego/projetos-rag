# ADR-003: LangSmith (cloud) como observabilidade do grafo

- **Status:** aceito
- **Data:** 2026-08-08
- **Domínio:** RAG
- **Decisores:** arthu

## Contexto

O guia considera a visualização do grafo percorrido "quase obrigatória" neste projeto:
ver os ciclos executando ensina mais que qualquer `print`. Havia três candidatos: o
studio local (`langgraph dev`), o tracing na nuvem (LangSmith) e nenhum instrumento além
do campo `steps` acumulado no estado.

## Decisão

**LangSmith, na nuvem.** Decisão do autor na confirmação de stack (08/08/2026),
divergindo da recomendação inicial do fluxo (studio local): tracing completo de cada
execução, incluindo prompts, respostas e o caminho pelos ciclos, sem servidor local.

Operacionalização:

- `.env` ganha `LANGSMITH_TRACING=true` e `LANGSMITH_API_KEY` (terceira chave, junto de
  `OPENAI_API_KEY` e `TAVILY_API_KEY`); o autor já provisionou a conta e a chave.
- O SDK `langsmith` chega como dependência transitiva do `langchain`; nenhum pacote novo
  é pinado.
- O campo `steps` do estado continua existindo: é a trilha barata que aparece na
  resposta da API e no console, independente de conta externa.

## Alternativas consideradas

### `langgraph dev` (studio local)

Sem conta externa e com visualização interativa do grafo. Perde o histórico persistente
de execuções e a inspeção de prompt/resposta por nó que o LangSmith dá de graça no tier
gratuito. O autor preferiu o tracing completo. Rejeitada (pode ser adicionada depois sem
ADR novo: é ferramenta de dev, não arquitetura).

### Só `steps` e `stream()` no console

Zero dependência externa, mas nenhuma visibilidade de prompt, token e latência por nó, e
o aprendizado dos ciclos ficaria em prints. Rejeitada como instrumento único; mantida
como camada mínima.

## Consequências

- Prompts e documentos do corpus trafegam para a nuvem do LangSmith. Aceitável: corpus
  público de estudo, sem PII. Se um dia o corpus mudar de natureza, esta decisão precisa
  ser revista.
- Execuções sem a chave do LangSmith continuam funcionando (tracing silenciosamente
  desligado), então a suíte de testes e o CI de outras máquinas não dependem dela.

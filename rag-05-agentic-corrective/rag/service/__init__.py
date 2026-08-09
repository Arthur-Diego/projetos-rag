"""Regras de negócio e fronteira com os modelos.

Os seis serviços que o grafo consome vivem aqui, cada um atrás de um `Protocol`
declarado no MESMO arquivo do adaptador concreto: `retrieval`, `grader`,
`rewrite`, `web_search`, `generation` e `hallucination_check`. Mais o
`chunking`, que serve a ingestão, e o `openai_models`, que constrói os clientes
pagos e traduz as falhas deles.

**Nenhum nó do grafo importa cliente de LLM.** Ele importa Protocol daqui, e é
o que permite à suíte inteira rodar com dublês, sem rede e sem chave. Os
adaptadores NÃO herdam dos Protocols: a conformidade é estrutural, verificada
pelo mypy, e uma herança faria o Protocol virar classe base — que é a
`ABC` que a guideline de arquitetura proíbe.
"""

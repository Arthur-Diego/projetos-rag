"""Orquestração da consulta: o StateGraph corretivo.

**Esta camada substitui `facade/` no caminho de consulta (ADR-001).** A seção
5.1 da guideline de arquitetura prevê a adaptação: o `StateGraph` já É a
orquestração, e uma `QueryFacade` por cima dele seria uma camada que só repassa.
A ingestão continua com facade, porque lá não há grafo nenhum.

As regras de camada valem aqui como valiam para a facade: nada de `print`, de
`argparse` nem de `sys.exit` (regras 2.2 a 2.4 da guideline). Os nós chamam
`service/` diretamente, sempre pelos `Protocol` — nenhum arquivo deste pacote
importa cliente de LLM, repositório ou SDK de busca web.

Divisão dos quatro módulos:

- `state`: o contrato do grafo (`GraphState`) e a tradução do estado final para
  o `Answer` do contrato compartilhado.
- `nodes`: as seis funções-nó, cada uma com sua linha de `steps` e seu timing.
- `edges`: as três arestas condicionais, que são onde os tetos do ADR-004
  viram circuit breaker.
- `build`: a montagem, a compilação e o `stream()` que a CLI consome.
"""

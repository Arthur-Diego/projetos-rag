# PRD — pipeline-corretivo (rag-05-agentic-corrective)

- **Data:** 2026-08-08
- **Autor:** Arthur (magnatadevs@gmail.com), consolidado em modo autônomo pelo fluxo DD
  a partir do guia da trilha (`../README.md`, seção "Projeto 5") — fonte do porquê de
  negócio deste projeto de estudo.
- **Status:** aprovado condicionalmente (modo autônomo autorizado em 08/08/2026;
  ratificação no fechamento do run)

## Problema

Nos projetos 1 a 4 da trilha o pipeline é uma linha reta: busca → responde, sempre. Se
a busca traz lixo, o LLM responde com base em lixo — e todo vector store devolve os k
mais próximos mesmo quando o mais próximo é péssimo. Um humano não faz isso: olha o que
achou, percebe que não responde, e busca de novo com outras palavras.

## Usuários

- **Arthur (aprendiz)**: precisa VER um sistema que julga a própria busca e se corrige
  — ciclos executando nó a nó — para internalizar LangGraph e o padrão CRAG.
- **Frontend genérico** (`../frontend/`): consome qualquer backend da trilha pelo
  contrato compartilhado; este é mais um alvo.

## Objetivo

Pipeline RAG agêntico corretivo ponta a ponta: grafo de estado (LangGraph) que avalia a
relevância de cada documento recuperado (grading), reescreve a pergunta e volta a
buscar quando o corpus falha, cai para busca web após esgotar tentativas, e checa se a
resposta está fundamentada antes de entregar.

## Como contornam hoje

Não contornam: o rag-03 mitiga com rerank e threshold, mas nenhum projeto da trilha
percebe que a busca falhou nem se corrige. Este projeto existe para fechar esse buraco
conceitual.

## Escopo

- Grafo: retrieve → grade → {generate | rewrite → retrieve | web_search} → generate →
  check_hallucination, com tetos attempts ≤ 2 e regeneration_attempts ≤ 2 (ADR-004).
- Ingestão: PyPDFLoader → split → embeddings → índice FAISS persistido (ADR-002).
- Corpus deliberadamente incompleto, para o fallback disparar de verdade.
- Entrypoints `ingest.py` e `ask.py` (com `stream()` visível) e `serve.py` com as 4
  rotas do contrato compartilhado 1.2.0 (ADR-005); extras agênticos em `Answer.meta`.
- Tracing LangSmith (ADR-003); trilha `steps` no estado.
- Testes pytest com dublês (arestas condicionais, tetos, roteamento) e mypy limpo.

## Fora de escopo

- Checkpointer/memória entre execuções (exercício 2 do guia — feature futura).
- Grading condicional por score (exercício 3 — feature futura).
- Evolução do contrato compartilhado (a 1.2.0 já comporta os extras em `meta`).
- Multimodal, histórico de conversa, rerank (projetos vizinhos).

## Resultado esperado

- Pergunta bem coberta pelo corpus: caminho curto `retrieve → grade → generate`.
- Pergunta mal coberta: caminho longo com rewrite e, esgotadas as tentativas,
  web_search — visível no `steps`, no `stream()` e no LangSmith.
- Sem `TAVILY_API_KEY`, o nó web degrada com resposta honesta marcada como não
  fundamentada (risco 3 do HLD).
- Custo por pergunta limitado e calculável (ADR-004).

## Restrições conhecidas

- Contrato compartilhado é lei (gate de contratos); extras só em `meta`.
- Sem Docker neste projeto (FAISS in-process, ADR-002).
- `.env` atual tem OpenAI e LangSmith; Tavily ausente até o autor provisionar.
- Stack pinada em `docs/guidelines/README.md`; mypy e pytest obrigatórios.

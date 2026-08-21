# rag-06-router-sql-multifonte

Projeto 6 da trilha de estudo de RAG: **Roteador multi-fonte + Text-to-SQL**. Um
roteador LLM classifica a pergunta e despacha para a fonte certa — documentos (pgvector),
banco de dados (Text-to-SQL sobre SQLite, com autocorreção) ou web (Tavily) — e a
resposta é sintetizada citando a fonte usada.

O guia da trilha inteira está em `../README.md`, seção "Projeto 6".

Este arquivo é um espelho de `CLAUDE.md` para agentes que procuram `AGENTS.md`. **A fonte
de verdade do índice de documentação e do estado do projeto é `CLAUDE.md`** — leia-o.

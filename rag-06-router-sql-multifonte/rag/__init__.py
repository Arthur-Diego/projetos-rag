"""Pacote do rag-06-router-sql-multifonte.

Roteador multi-fonte: um grafo LangGraph classifica a pergunta e a despacha para
documentos (pgvector), banco (Text-to-SQL sobre SQLite) ou web (Tavily), e uma
síntese cita a fonte usada. Ver `docs/domains/rag/hld.md` e os ADRs 001 a 006.
"""

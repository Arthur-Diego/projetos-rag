# Validação real — pipeline-corretivo (critérios da seção 9 do FDD)

Data: 09/08/2026 (madrugada). Executada no fechamento do dd-feature, `.env` real do
autor (OpenAI + LangSmith presentes, `TAVILY_API_KEY` deliberadamente ausente).
Evidências dos critérios 1–3 são reproduzíveis por qualquer um (`mypy`/`pytest`);
este arquivo versiona as evidências dos critérios 4–8, que dependem de execução real.

| Critério | Resultado | Evidência |
| --- | --- | --- |
| 1. mypy limpo | PASSOU | `Success: no issues found in 55 source files` |
| 2. pytest sem chamadas pagas | PASSOU | `111 passed in 2.07s` (dublês; fixture `sem_dotenv` bloqueia o `.env`) |
| 3. pior caso por contagem | PASSOU | `tests/test_caps.py::test_pior_caso_nao_excede_tres_retrieves_tres_geracoes_e_uma_busca_web` |
| 4. ingestão + carga do disco | PASSOU | `ingest.py`: 274 páginas → 617 chunks em 7.9s, `data/faiss/` criado; `ask.py` seguinte abriu "índice: 617 trecho(s)" sem reingerir |
| 5. caminho curto | PASSOU¹ | ver transcrição abaixo |
| 6. caminho longo degradado | PASSOU | ver transcrição abaixo |
| 7. newman verde | PASSOU² | 7 requisições, 22 asserts, 0 falhas, 9.5s |
| 8. trace no LangSmith | PASSOU | projeto `rag-05-langgraph`: 2 runs raiz `LangGraph` com status `success` às 03:31 UTC de 09/08 (perguntas dos critérios 5 e 6), listados via SDK |

¹ Passou APÓS calibração do prompt de geração (abaixo).
² Executado na porta 8081 (`uvicorn serve:app --port 8081`): a 8080 estava ocupada
por um processo Java alheio ao projeto. `baseUrl` sobrescrita via `--env-var`.

## Critério 5 — caminho curto (execução real)

Pergunta: `Quem é o professor de Poções?` (k=4)

```
-> retrieve: k=4, 4 docs
-> grade: 2 de 4 úteis
-> generate
-> check: fundamentada
reescritas: 0 | regenerações: 0 | web: não | fundamentada: sim
tempos: search_s=0.62s | generation_s=0.78s | grade_s=3.14s | check_s=0.91s
O professor de Poções é Snape.
```

`refused=false`, `hits` não vazio (p.121 e p.123), `steps` sem `rewrite` e sem
`web_search`.

### Calibração registrada (risco 2 do FDD)

Na primeira execução real o critério 5 REPROVOU: o grader aprovava 2 documentos
(cenas de Snape dando aula de Poções), mas o prompt de geração — "nunca complete
lacunas do contexto" — fazia o gpt-4o-mini recusar qualquer resposta que exigisse
inferência, e narrativa quase nunca AFIRMA ("Snape começou a aula" era evidência
suficiente para um humano). Ajuste: a instrução passou a autorizar conclusão
inequívoca a partir de cenas, diálogos e títulos de capítulo, mantendo a proibição
de conhecimento externo (que é o que o `check_hallucination` verifica). Diagnóstico
e decisão em `rag/service/generation.py` (comentário do template). O grader não
precisou de ajuste.

## Critério 6 — caminho longo degradado (execução real, sem TAVILY_API_KEY)

Pergunta: `Quem mata Dumbledore?` (fora do corpus — livro 1 apenas)

```
-> retrieve: k=4, 4 docs
-> grade: 0 de 4 úteis
-> rewrite: "Quem é o responsável pela morte de Dumbledore?"
-> retrieve: k=4, 4 docs
-> grade: 0 de 4 úteis
-> rewrite: "Quem é o autor da morte de Dumbledore?"
-> retrieve: k=4, 4 docs
-> grade: 0 de 4 úteis
-> web_search: indisponível
-> generate
reescritas: 2 | regenerações: 0 | web: não | fundamentada: não
tempos: search_s=0.95s | generation_s=0.00s | rewrite_s=1.28s | grade_s=10.64s | web_search_s=0.00s
Não encontrei essa informação nos documentos.
```

`meta.attempts=2` (≥1), teto do ADR-004 respeitado (exatamente 3 retrieves e 2
reescritas), `web_search_used=false`, recusa honesta sem exceção e sem chamada de
geração paga (`generation_s=0.00`: recusa sem contexto não chama o modelo).

## Critério 7 — newman

Estado inicial limpo (`data/faiss/` removido para o cenário 409). Ordem da coleção:
health (degraded) → capabilities → ask 409 → ingest 200 → ask 200 → 422 (k=99) →
422 (question vazia). Resultado: `assertions: 22, failed: 0`. O `/ingest` da coleção
reconstruiu o índice (embeddings pagos de novo, ~617 chunks — custo desprezível).

## Pendência aberta (sem bloquear a feature)

- `TAVILY_API_KEY` ausente: o caminho ideal do fallback web (critério 6 com resposta
  da web) fica para quando o autor provisionar a chave — plano de contingência do
  risco 3 do FDD, reexecução sem mudança de código.

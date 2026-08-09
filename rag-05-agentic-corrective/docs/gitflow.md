# Gitflow

Projeto de estudo, com um único autor, dentro do repositório `projetos-rag`. O fluxo é
deliberadamente enxuto — o objetivo é rastreabilidade do aprendizado, não cerimônia de
time. Mesmo fluxo dos projetos 1 a 4.

## Branches

| Branch | Papel |
|---|---|
| `main` | Estado que funciona. Todo commit em `main` roda ponta a ponta. |
| `feat/<slug>` | Uma feature do FDD. Nasce de `main`, volta para `main`. |
| `exp/<slug>` | Experimento de parâmetro (prompt do grader, limite de tentativas do ciclo, o que vai no estado do grafo). Pode ser descartado. |

## Commits

Formato convencional, em português. Como o repositório abriga os dez projetos, o escopo
carrega o número do projeto quando a mudança não é óbvia:

```
feat(rag-05/grafo): adiciona o no grade_documents com saida estruturada
exp(rag-05/grader): compara prompt rigoroso com prompt permissivo no grading
docs(rag-05/hld): registra a decisao de trocar facade/ por graph/
```

## Antes do primeiro `git add`

O `.gitignore` da raiz já cobre `.env`, `.venv/`, `*/pdfs/*` e `data/`. **Confira antes
de qualquer commit**:

```bash
git status --porcelain | grep -E '\.env$' && echo "PARE: .env prestes a ser commitado"
```

Este projeto tem **duas** chaves no `.env`: `OPENAI_API_KEY` e `TAVILY_API_KEY`
(busca web do nó de fallback). Chave em repositório público é detectada e explorada em
minutos (erro nº 9 do guia). Use `.env.example` como modelo.

Cuidado específico deste projeto: **ciclo sem condição de saída consome créditos em
loop** (erro nº 7 do guia). Em branches `exp/*` que mexem nas arestas condicionais do
grafo, confira o limite de `attempts` antes de rodar contra a API paga.

## Rastreabilidade

Todo `feat/*` referencia o FDD que o originou, no corpo do commit de merge:

```
Ref: rag-05-agentic-corrective/docs/domains/rag/features/<feature>-fdd.md
```

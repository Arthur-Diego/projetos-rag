# Gitflow

Projeto de estudo, com um único autor, dentro do repositório `projetos-rag`. O fluxo é
deliberadamente enxuto — o objetivo é rastreabilidade do aprendizado, não cerimônia de
time. Mesmo fluxo dos projetos 1 a 5.

## Branches

| Branch | Papel |
|---|---|
| `main` | Estado que funciona. Todo commit em `main` roda ponta a ponta. |
| `feat/<slug>` | Uma feature do FDD. Nasce de `main`, volta para `main`. |
| `exp/<slug>` | Experimento de parâmetro (prompt do roteador, few-shot do Text-to-SQL, limite de autocorreção do SQL). Pode ser descartado. |

## Commits

Formato convencional, em português. Como o repositório abriga os dez projetos, o escopo
carrega o número do projeto quando a mudança não é óbvia:

```
feat(rag-06/roteador): adiciona o no de classificacao com saida estruturada
exp(rag-06/text-to-sql): compara prompt com e sem linhas de exemplo do schema
docs(rag-06/hld): registra a decisao de pgvector para documentos e SQLite para dados
```

## Antes do primeiro `git add`

O `.gitignore` da raiz já cobre `.env`, `.venv/` e `data/`. **Confira antes de qualquer
commit**:

```bash
git status --porcelain | grep -E '\.env$' && echo "PARE: .env prestes a ser commitado"
```

Este projeto tem **duas** chaves no `.env`: `OPENAI_API_KEY` e `TAVILY_API_KEY` (busca
web do roteador). Chave em repositório público é detectada e explorada em minutos (erro
nº 9 do guia). Use `.env.example` como modelo.

Cuidado específico deste projeto: **Text-to-SQL executa SQL gerado por LLM**. O banco
`data/vendas.db` (SQLite) e o Postgres do compose são de estudo, com dados fictícios.
Em qualquer coisa além de estudo, a garantia real é **usuário read-only no banco** — o
"nunca use DELETE" no prompt é sugestão a um modelo probabilístico, não controle de
segurança.

## Rastreabilidade

Todo `feat/*` referencia o FDD que o originou, no corpo do commit de merge:

```
Ref: rag-06-router-sql-multifonte/docs/domains/rag/features/<feature>-fdd.md
```

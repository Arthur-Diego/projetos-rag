"""Consulta pelo roteador multi-fonte, com o caminho visível nó a nó.

    .venv/bin/python ask.py "Qual a política de cancelamento?"
    .venv/bin/python ask.py "Quantos pedidos foram cancelados em março?"
    .venv/bin/python ask.py "Qual a cotação do dólar hoje?" --k 8

Faz duas coisas, e só duas (regra 2.6 da guideline): adapta o mundo externo
(argumentos e configuração) e monta o grafo pelo `composition.py`. Nenhuma lógica
de roteamento aqui.

**Usa `stream()`, e não `ask()`.** Enquanto o grafo anda, cada nó aparece no
terminal com a linha que escreveu em `steps`. Ver a pergunta ser roteada e o
Text-to-SQL se corrigir, ao vivo, é o que este projeto ensina.

stdout recebe APENAS a resposta. Rota, fonte, SQL e caminho vão para stderr, de
modo que `ask.py "..." > resposta.txt` grave só a resposta.
"""

import argparse
import sys

from composition import build_graph, build_pgvector
from rag import config
from rag.config import DEFAULT_K
from rag.exceptions import InvalidParameterException, RagException
from rag.graph.state import to_answer
from rag.presenter.console_reporter import ConsoleReporter


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pergunta ao roteador multi-fonte (documentos, banco ou web)."
    )
    parser.add_argument("pergunta", help="a pergunta, entre aspas")
    parser.add_argument(
        "--k",
        type=int,
        default=DEFAULT_K,
        help=(
            f"quantos trechos recuperar no caminho de documentos, de 1 a 20 "
            f"(padrão: {DEFAULT_K}). Não afeta os caminhos de banco e web."
        ),
    )
    return parser.parse_args()


def main() -> int:
    """Devolve código de saída; quem encerra o processo é o bloco `__main__`.

    Só `RagException` é tratada: é a hierarquia dos erros PREVISTOS, e cada uma
    carrega a receita na mensagem. Índice de documentos vazio (409 na API) vira
    exit 1 aqui, mas SÓ quando a pergunta é roteada para documentos: o grafo
    levanta preguiçosamente, no nó `retrieve_docs`.
    """
    reporter = ConsoleReporter()

    try:
        args = parse_args()
        if not args.pergunta.strip():
            raise InvalidParameterException(
                "a pergunta não pode ser vazia.\n"
                '       use: python ask.py "sua pergunta aqui"'
            )

        properties = config.load()
        repository = build_pgvector(properties)
        # `k` inválido para AQUI, antes de qualquer cliente pago ser construído.
        graph = build_graph(properties, repository, k=args.k)

        # O último evento carrega o estado final: a resposta sai dele.
        estado = None
        for evento in graph.stream(args.pergunta):
            reporter.node(evento)
            estado = evento.state
        if estado is None:
            raise RagException(
                "o grafo terminou sem executar nenhum nó.\n"
                "       isto não deveria acontecer: verifique rag/graph/build.py."
            )

        reporter.answer(to_answer(estado))
    except RagException as e:
        reporter.failure(str(e))
        return 1

    return 0


if __name__ == "__main__":
    sys.exit(main())

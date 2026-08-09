"""Consulta ao corpus pelo grafo corretivo, com o caminho visível nó a nó.

    .venv/bin/python ask.py "Quem é o professor de Poções?"
    .venv/bin/python ask.py "Quem inventou o LangGraph?" --k 8

Faz duas coisas, e só duas (regra 2.6 da guideline): adapta o mundo externo
(argumentos e configuração) e monta o grafo pelo `composition.py`. Nenhuma
lógica de RAG aqui.

**Usa `stream()`, e não `ask()`.** É a diferença entre esta CLI e a rota HTTP, e
ela é o ponto do projeto: enquanto o grafo anda, cada nó aparece no terminal com
a linha que escreveu em `steps`. Ver uma pergunta ser reescrita duas vezes e
cair na busca web, ao vivo, ensina mais que ler o mesmo `steps` no fim (guia da
trilha, Projeto 5).

stdout recebe APENAS a resposta. Caminho, fontes e tempos vão para stderr, de
modo que `ask.py "..." > resposta.txt` grave só a resposta e `2> caminho.log`
guarde a evidência de qual rota o grafo percorreu.
"""

import argparse
import sys

from composition import build_graph, build_repository
from rag import config
from rag.config import DEFAULT_K
from rag.exceptions import InvalidParameterException, RagException
from rag.graph.state import to_answer
from rag.presenter.console_reporter import ConsoleReporter


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Pergunta ao corpus indexado, pelo grafo corretivo."
    )
    parser.add_argument("pergunta", help="a pergunta, entre aspas")
    parser.add_argument(
        "--k",
        type=int,
        default=DEFAULT_K,
        help=(
            f"quantos trechos recuperar por rodada, de 1 a 20 (padrão: "
            f"{DEFAULT_K}). Cada trecho custa uma chamada de julgamento, e uma "
            "execução pode ter três rodadas."
        ),
    )
    return parser.parse_args()


def main() -> int:
    """Devolve código de saída; quem encerra o processo é o bloco `__main__`.

    Só `RagException` é tratada: é a hierarquia dos erros PREVISTOS, e cada uma
    já carrega a receita na mensagem — inclusive a do índice ausente, que aqui
    vira exit 1 com o texto equivalente ao 409 da API (seção 6 do FDD).
    Qualquer outra sobe com o traceback inteiro, porque aí o defeito é deste
    código.
    """
    reporter = ConsoleReporter()

    try:
        args = parse_args()
        if not args.pergunta.strip():
            # Mesma validação da rota, mesmo motivo: entrar no grafo com
            # pergunta vazia custaria até três rodadas para não responder nada.
            raise InvalidParameterException(
                "a pergunta não pode ser vazia.\n"
                '       use: python ask.py "sua pergunta aqui"'
            )

        properties = config.load()
        repository = build_repository(properties)
        # `k` inválido para AQUI, antes de qualquer cliente pago ser construído.
        graph = build_graph(properties, repository, k=args.k)

        # Índice ausente para aqui, antes do embedding da pergunta.
        reporter.index_opened(repository.require_index(), args.k)

        # O último evento carrega o estado final: a resposta sai dele, sem
        # reexecutar o grafo.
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

"""A aresta condicional de despacho.

Uma decisão, e ela não escreve no estado: aresta condicional do LangGraph devolve
o NOME do próximo nó, e só. Quem classificou foi o nó `route`; esta aresta apenas
traduz a `route` do estado no nó de fonte correspondente.

Ao contrário do rag-05, não há teto nem contador aqui: o grafo é um leque, não um
ciclo. Um destino inválido cairia em `documentos` (a rota mais conservadora), mas
isso é defesa em profundidade — o serviço do roteador já garante que `route` é um
dos três valores do `Literal`.
"""

from ..domain.models import Destination
from .nodes import NODE_RETRIEVE_DOCS, NODE_TEXT_TO_SQL, NODE_WEB_SEARCH
from .state import RouterState

#: Cada destino do roteador para o nó que o atende. É esta tabela que o
#: `path_map` da compilação espelha, e é ela que faz o LangGraph recusar na
#: compilação uma saída para um nó inexistente.
DESTINATION_TO_NODE: dict[Destination, str] = {
    "documentos": NODE_RETRIEVE_DOCS,
    "banco": NODE_TEXT_TO_SQL,
    "web": NODE_WEB_SEARCH,
}


def despachar(state: RouterState) -> str:
    """Pós-`route`: envia o estado ao nó da fonte escolhida."""
    return DESTINATION_TO_NODE.get(state.get("route", "documentos"), NODE_RETRIEVE_DOCS)

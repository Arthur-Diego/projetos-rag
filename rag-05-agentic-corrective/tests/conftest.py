"""Raiz da suíte.

Os testes rodam a partir da raiz do projeto, então `rag` e os entrypoints são
importáveis sem instalação.
"""

from pathlib import Path

import pytest

import rag.config

ROOT = Path(__file__).resolve().parent.parent


@pytest.fixture(autouse=True)
def sem_dotenv(monkeypatch: pytest.MonkeyPatch) -> None:
    """Nenhum teste lê o `.env` do autor. Autouse, e isto NÃO é excesso de zelo.

    Foi um incidente real no rag-04. `config.load()` chama
    `load_dotenv(ROOT/'.env', override=True)`, e `load_dotenv` PREENCHE a
    variável ausente do ambiente. O teste que apagava `OPENAI_API_KEY` para
    provar que configuração ausente vira 500 passou a receber a chave de volta
    do arquivo: o código seguiu adiante, o corpus real foi processado e a
    ingestão gastou dinheiro do autor num `pytest` sem argumento.

    Aqui o risco é o mesmo e o preço é maior: este projeto tem DOIS ciclos, e um
    grafo que rode de verdade na suíte paga embedding, grading por documento,
    reescrita, geração e checagem. O escopo fixado em
    `docs/guidelines/README.md` diz que a suíte não toca API paga; esta fixture
    é o que torna isso verdadeiro por construção, em vez de depender de a
    máquina não ter um `.env`.
    """
    monkeypatch.setattr(rag.config, "load_dotenv", lambda *a, **kw: False)

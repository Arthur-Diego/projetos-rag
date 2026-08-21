"""(Re)cria o banco de dados fictício do caminho banco: `data/vendas.db`.

    .venv/bin/python seed.py           # cria se não existe
    .venv/bin/python seed.py --force   # recria do zero

Não é ingestão: é o dado do caminho banco (Text-to-SQL). Usa só a biblioteca
padrão (`sqlite3`), sem dependência nem chamada paga. Os dados são fictícios e
DETERMINÍSTICOS (semente fixa), para que os critérios de aceite tenham números
estáveis: "quantos pedidos foram cancelados em março?" devolve sempre o mesmo
valor.

O schema é o do README (seção "Projeto 6"):
    clientes(id, nome, cidade, criado_em)
    pedidos(id, cliente_id, valor, status, criado_em)
"""

import argparse
import random
import sqlite3
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DB_PATH = ROOT / "data" / "vendas.db"

#: Semente fixa: os números têm que ser reproduzíveis entre execuções, ou os
#: critérios de aceite mudariam a cada seed.
SEED = 42

CIDADES = [
    "São Paulo", "Rio de Janeiro", "Belo Horizonte", "Curitiba", "Porto Alegre",
    "Recife", "Salvador", "Fortaleza", "Brasília", "Manaus",
]
NOMES = [
    "Ana Souza", "Bruno Lima", "Carla Dias", "Diego Rocha", "Elena Martins",
    "Felipe Alves", "Gabriela Nunes", "Hugo Pereira", "Isabela Costa",
    "João Ribeiro", "Karina Melo", "Lucas Fernandes", "Marina Teixeira",
    "Nuno Cardoso", "Olívia Barros", "Paulo Henrique", "Quezia Ramos",
    "Rafael Moreira", "Sofia Azevedo", "Tiago Cunha", "Úrsula Prado",
    "Vitor Gomes", "Wesley Pinto", "Xavier Antunes", "Yara Farias",
    "Zeca Duarte", "Bianca Freitas", "Caio Vasconcelos", "Duda Batista",
    "Enzo Cavalcanti", "Fernanda Lopes", "Gustavo Reis", "Helena Castro",
    "Igor Tavares", "Júlia Andrade", "Kevin Moura", "Larissa Pires",
    "Mateus Correia", "Natália Sales", "Otávio Guedes",
]
#: A distribuição de status é enviesada para 'entregue' (caminho feliz) com uma
#: fração de 'cancelado', que é o que a pergunta de aceite mede.
STATUS = (
    ["entregue"] * 5 + ["pago"] * 3 + ["enviado"] * 3 + ["novo"] * 2 + ["cancelado"] * 2
)


def _seed(conn: sqlite3.Connection) -> tuple[int, int]:
    rng = random.Random(SEED)
    cur = conn.cursor()

    cur.executescript(
        """
        DROP TABLE IF EXISTS pedidos;
        DROP TABLE IF EXISTS clientes;

        CREATE TABLE clientes (
            id         INTEGER PRIMARY KEY,
            nome       TEXT NOT NULL,
            cidade     TEXT NOT NULL,
            criado_em  TEXT NOT NULL
        );

        CREATE TABLE pedidos (
            id         INTEGER PRIMARY KEY,
            cliente_id INTEGER NOT NULL REFERENCES clientes(id),
            valor      REAL NOT NULL,
            status     TEXT NOT NULL,
            criado_em  TEXT NOT NULL
        );
        """
    )

    base = date(2025, 1, 1)
    clientes = []
    for cid, nome in enumerate(NOMES, start=1):
        criado = base + timedelta(days=rng.randint(0, 120))
        clientes.append((cid, nome, rng.choice(CIDADES), criado.isoformat()))
    cur.executemany(
        "INSERT INTO clientes (id, nome, cidade, criado_em) VALUES (?, ?, ?, ?)",
        clientes,
    )

    pedidos = []
    for pid in range(1, 1801):
        cliente_id = rng.randint(1, len(NOMES))
        valor = round(rng.uniform(25.0, 2500.0), 2)
        status = rng.choice(STATUS)
        # Pedidos espalhados por todo o ano de 2025, para que filtros por mês
        # (março, por exemplo) tenham dados de verdade.
        criado = base + timedelta(days=rng.randint(0, 364))
        pedidos.append((pid, cliente_id, valor, status, criado.isoformat()))
    cur.executemany(
        "INSERT INTO pedidos (id, cliente_id, valor, status, criado_em) "
        "VALUES (?, ?, ?, ?, ?)",
        pedidos,
    )

    conn.commit()
    return len(clientes), len(pedidos)


def main() -> int:
    parser = argparse.ArgumentParser(description="Cria o banco fictício data/vendas.db.")
    parser.add_argument(
        "--force",
        action="store_true",
        help="recria o banco mesmo se ele já existir",
    )
    args = parser.parse_args()

    if DB_PATH.exists() and not args.force:
        print(f"{DB_PATH} já existe. Use --force para recriar.", file=sys.stderr)
        return 0

    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        n_clientes, n_pedidos = _seed(conn)
        cancelados_marco = conn.execute(
            "SELECT count(*) FROM pedidos "
            "WHERE status = 'cancelado' AND strftime('%m', criado_em) = '03'"
        ).fetchone()[0]

    print(f"  banco .............. {DB_PATH}")
    print(f"  clientes ........... {n_clientes}")
    print(f"  pedidos ............ {n_pedidos}")
    print(f"  cancelados em março  {cancelados_marco}  (confere com a pergunta de aceite)")
    return 0


if __name__ == "__main__":
    sys.exit(main())

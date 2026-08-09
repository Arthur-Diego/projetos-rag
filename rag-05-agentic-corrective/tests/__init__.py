"""Pacote da suíte.

Este arquivo parece supérfluo e não é: sem ele o mypy recusa a suíte inteira com
"duplicate module named 'conftest'" tão logo exista um segundo `conftest.py`, e
`pyproject.toml` manda o mypy verificar `tests`. Precedente do rag-04.
"""

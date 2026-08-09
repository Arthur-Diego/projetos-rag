"""Camada de apresentação: como o resultado é MOSTRADO, nunca o que ele é.

Dois apresentadores, uma camada: `ConsoleReporter` escreve no terminal e
`JsonPresenter` escreve o JSON do contrato compartilhado. A existência dos dois
é a prova de que o grafo e a facade não sabem quem os chama.
"""

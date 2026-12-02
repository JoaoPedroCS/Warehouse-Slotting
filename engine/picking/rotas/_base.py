"""Utilitários compartilhados pelas políticas de rota (`serpentina` e `menor_caminho`)."""
from collections import Counter

import numpy as np

from picking import grafo

SOMA_MAXIMA = 2**62               # folga dentro do inteiro de 64 bits


class _PorPedido:
    """Redução das linhas (pedido, valor) por pedido; as linhas já vêm agrupadas."""

    def __init__(self, pedidos, n_pedidos):
        self.n = n_pedidos
        self.pedidos, self.inicios = np.unique(pedidos, return_index=True)

    def __call__(self, ufunc, valores):
        saida = np.zeros(self.n, dtype=valores.dtype)
        if len(valores):
            saida[self.pedidos] = ufunc.reduceat(valores, self.inicios)
        return saida


def compilar_candidata_base(documento, portas, posicoes, longarinas, n_ruas, candidata):
    """Resolve portas, substituições de comprimento, retiradas e capacidade por rua para uma candidata."""
    porta = {nome: posicoes[p]["edge"] for nome, p in zip(portas, candidata)}
    trocas = {t["edge"]: t["lengthMm"] for p in Counter(candidata) for t in posicoes[p].get("lengths", [])}
    retiradas = frozenset(grafo.retiradas(documento, candidata))
    capacidade = dict.fromkeys(range(1, n_ruas + 1), 0)
    for container, rua in longarinas:
        if container["id"] not in retiradas:
            capacidade[rua] += 1
    return porta, trocas, retiradas, capacidade


class AvaliadorBase:
    """Base compartilhada para indexação de pedidos, SKUs e linhas de estantes."""

    def __init__(self, rota, alocacao, pedidos):
        if rota.maior_distancia_possivel() * pedidos.n_pedidos > SOMA_MAXIMA:
            raise ValueError("os comprimentos do grafo são grandes demais para somar as distâncias; "
                             "confira as unidades (o arquivo usa milímetros)")
        self.rota, self.alocacao = rota, alocacao
        self.n_pedidos = pedidos.n_pedidos
        self.skus = list(dict.fromkeys(pedidos.linhas_sku))
        self.indice = {s: i for i, s in enumerate(self.skus)}
        ordem = np.argsort(pedidos.linhas_pedido, kind="stable")
        self.linhas_pedido = pedidos.linhas_pedido[ordem]
        self.linhas_sku = np.fromiter((self.indice[s] for s in pedidos.linhas_sku), np.int64,
                                      len(pedidos.linhas_sku))[ordem]
        self.todas = _PorPedido(self.linhas_pedido, self.n_pedidos)

        longarina = np.full(len(self.skus), -1, dtype=np.int64)
        for i, item in enumerate(alocacao.longarinas):
            for sku in item.skus:
                if sku in self.indice:
                    longarina[self.indice[sku]] = i
        das_longarinas = longarina[self.linhas_sku] >= 0
        self.longarina_da_linha = longarina[self.linhas_sku[das_longarinas]]
        self.por_longarina = _PorPedido(self.linhas_pedido[das_longarinas], self.n_pedidos)

    def por_pedido(self, valores_por_sku, ufunc):
        return self.todas(ufunc, valores_por_sku[self.linhas_sku])

    def marcar(self, skus):
        """Pedidos com ao menos um dos SKUs."""
        marca = np.zeros(len(self.skus), dtype=bool)
        marca[[self.indice[s] for s in skus if s in self.indice]] = True
        return self.por_pedido(marca, np.logical_or)

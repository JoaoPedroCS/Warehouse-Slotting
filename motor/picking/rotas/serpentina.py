"""Política de rota `serpentine`: percurso real da entrada (`route.entry`) à saída (`route.exit`).

Cada SKU alocado "toca" o acesso do seu container: uma rua (percurso vertical em S e alcance), uma
travessia (alcance) ou uma excursão (custo único, seguindo para o host). Depois da última rua ou
travessia tocada, o separador percorre o menor caminho no grafo até `route.exit`. As distâncias são
somadas em milímetros inteiros; só a média vira metros.
"""
import heapq
from collections import Counter
from dataclasses import dataclass

import numpy as np

from picking import grafo

SOMA_MAXIMA = 2**62               # folga dentro do inteiro de 64 bits


def tabela_serpentina(n, ultima_par):
    """Para cada conjunto de ruas (máscara de n bits), quantos comprimentos de rua a serpentina anda,
    pulando ruas vazias em pares."""
    tabela = np.zeros(1 << n, dtype=np.int64)
    for mascara in range(1, 1 << n):
        visitadas = [0] + [r for r in range(1, n + 1) if mascara >> (r - 1) & 1]
        puladas = 0
        for anterior, proxima in zip(visitadas, visitadas[1:]):
            vazias = proxima - anterior - 1
            puladas += vazias - 1 if vazias % 2 else vazias
        finais = n - visitadas[-1]
        if ultima_par and finais % 2:
            finais -= 1
        elif not ultima_par and finais % 2 == 0 and finais > 0:
            finais -= 1
        tabela[mascara] = n - (puladas + max(finais, 0))
    return tabela


def _rua_final_serpentina(n, ultima_par):
    """Para cada máscara (1..2^n - 1), o índice (1..n) da última rua percorrida no S."""
    fim = np.zeros(1 << n, dtype=np.int64)
    for mascara in range(1, 1 << n):
        ultima = mascara.bit_length()
        finais = n - ultima
        extra = (ultima_par and finais % 2 == 1) or (not ultima_par and finais % 2 == 0 and finais > 0)
        fim[mascara] = ultima + (1 if extra else 0)
    return fim


def _distancias_ate_saida(arestas_caminhaveis, saida_no):
    """Dijkstra reverso a partir de `saida_no`: devolve `no -> (total_mm, ruas_mm, travessias_mm)`."""
    reverso: dict[str, list[tuple[str, int, bool]]] = {}
    for u, v, direcao, comprimento, eh_rua in arestas_caminhaveis:
        reverso.setdefault(v, []).append((u, comprimento, eh_rua))
        if direcao == "both":
            reverso.setdefault(u, []).append((v, comprimento, eh_rua))
    dist: dict[str, tuple[int, int, int]] = {saida_no: (0, 0, 0)}
    fila: list[tuple[int, int, str]] = [(0, 0, saida_no)]
    while fila:
        total, ruas_mm, atual = heapq.heappop(fila)
        if (total, ruas_mm) > dist[atual][:2]:
            continue
        trav_mm = dist[atual][2]
        for anterior, comp, eh_rua in reverso.get(atual, ()):
            novo_total = total + comp
            novo_ruas = ruas_mm + (comp if eh_rua else 0)
            novo_trav = trav_mm + (0 if eh_rua else comp)
            prev = dist.get(anterior)
            if prev is None or (novo_total, novo_ruas) < prev[:2]:
                dist[anterior] = (novo_total, novo_ruas, novo_trav)
                heapq.heappush(fila, (novo_total, novo_ruas, anterior))
    return dist


@dataclass(frozen=True)
class Compilada:
    """O que muda de uma candidata para outra."""
    candidata: tuple
    porta: dict                     # porta -> aresta da posição ocupada
    horizontal: np.ndarray          # mm acumulados até a travessia k (ida desde entry)
    retorno_frente_v: np.ndarray    # mm de ruas no menor caminho front[k] -> exit
    retorno_frente_h: np.ndarray    # mm de travessias/links no menor caminho front[k] -> exit
    retorno_fundo_v: np.ndarray     # mm de ruas no menor caminho back[k] -> exit
    retorno_fundo_h: np.ndarray     # mm de travessias/links no menor caminho back[k] -> exit
    retiradas: frozenset            # longarinas que as estruturas tiram
    capacidade: dict                # número da rua -> longarinas disponíveis


class Rota:
    def __init__(self, documento):
        self.documento = documento
        rota = documento["route"]
        self.entrada = rota["entry"]
        self.saida = rota["exit"]
        self.ruas, self.travessias = rota["aisles"], rota["crossings"]
        self.n = len(self.ruas)
        self.arestas = {e["id"]: e for e in documento["edges"]}
        self.nos = {no["id"]: no for no in documento["nodes"]}
        self.comprimento_rua = grafo.comprimento_desenhado(self.arestas[self.ruas[0]], self.nos)
        self.comprimento_travessia = [grafo.comprimento_desenhado(self.arestas[t], self.nos) for t in self.travessias]
        self.excursoes = [e["id"] for e in documento["edges"] if e["kind"] == "excursion"]
        self.custo_excursao = [grafo.comprimento_desenhado(self.arestas[e], self.nos) for e in self.excursoes]
        self.custos_fixos = documento.get("fixedCosts", [])
        placement = documento.get("placement")
        self.portas = placement["ports"] if placement else []
        self.posicoes = {p["id"]: p for p in placement["positions"]} if placement else {}
        self.tabela = tabela_serpentina(self.n, rota["lastAisleEven"])
        self.rua_final = _rua_final_serpentina(self.n, rota["lastAisleEven"])
        self.paridade_impar = (self.tabela & 1).astype(bool)
        self.maior_rua = np.array([m.bit_length() for m in range(1 << self.n)], dtype=np.int64)
        numero = {rua: k for k, rua in enumerate(self.ruas, 1)}
        preenchimento = {a["id"]: a["fill"] for a in documento["areas"]}
        self.longarinas = [(c, numero[c["access"][0]["edge"]]) for c in documento["containers"]
                           if preenchimento[c["area"]] == "rack-first-fit"]
        self._rua = numero
        self._travessia = {t: k for k, t in enumerate(self.travessias, 1)}

        # Identifica nó de cabeceira (frente) e nó de fundo de cada rua k (1..n)
        self.frente = [self.entrada]
        self.fundo = [self.entrada]
        for rua_id, trav_id in zip(self.ruas, self.travessias):
            rua = self.arestas[rua_id]
            trav = self.arestas[trav_id]
            pontas_trav = {trav["from"], trav["to"]}
            if rua["from"] in pontas_trav:
                self.frente.append(rua["from"])
                self.fundo.append(rua["to"])
            elif rua["to"] in pontas_trav:
                self.frente.append(rua["to"])
                self.fundo.append(rua["from"])
            else:
                self.frente.append(rua["from"])
                self.fundo.append(rua["to"])

    def maior_distancia_possivel(self):
        """Limite superior, em mm, da distância de um pedido em qualquer candidata (inteiros do Python)."""
        comprimentos = {
            e["id"]: grafo.comprimento_desenhado(e, self.nos)
            for e in self.documento["edges"] if e["kind"] != "excursion"
        }
        for posicao in self.posicoes.values():
            for troca in posicao.get("lengths", []):
                if troca["edge"] in comprimentos:
                    comprimentos[troca["edge"]] = max(comprimentos[troca["edge"]], troca["lengthMm"])
        total_grafo = sum(comprimentos.values())
        return (2 * self.n * self.comprimento_rua + 2 * total_grafo
                + sum(self.custo_excursao) + sum(f["costMm"] for f in self.custos_fixos))

    def compilar(self, candidata):
        porta = {nome: self.posicoes[p]["edge"] for nome, p in zip(self.portas, candidata)}
        trocas = {t["edge"]: t["lengthMm"] for p in Counter(candidata) for t in self.posicoes[p].get("lengths", [])}
        passos = [trocas.get(t, c) for t, c in zip(self.travessias, self.comprimento_travessia)]
        retiradas = frozenset(grafo.retiradas(self.documento, candidata))
        capacidade = dict.fromkeys(range(1, self.n + 1), 0)
        for container, rua in self.longarinas:
            if container["id"] not in retiradas:
                capacidade[rua] += 1

        caminhaveis = [
            (e["from"], e["to"], e["direction"],
             trocas.get(e["id"], grafo.comprimento_desenhado(e, self.nos)),
             e["kind"] == "aisle")
            for e in self.documento["edges"] if e["kind"] != "excursion"
        ]
        dist_saida = _distancias_ate_saida(caminhaveis, self.saida)
        ret_fv = np.zeros(self.n + 1, dtype=np.int64)
        ret_fh = np.zeros(self.n + 1, dtype=np.int64)
        ret_bv = np.zeros(self.n + 1, dtype=np.int64)
        ret_bh = np.zeros(self.n + 1, dtype=np.int64)
        for k in range(1, self.n + 1):
            if self.frente[k] not in dist_saida:
                raise ValueError(
                    f"nó {self.frente[k]} (frente da rua {self.ruas[k - 1]}) não tem caminho até a saída {self.saida}"
                )
            if self.fundo[k] not in dist_saida:
                raise ValueError(
                    f"nó {self.fundo[k]} (fundo da rua {self.ruas[k - 1]}) não tem caminho até a saída {self.saida}"
                )
            _, ret_fv[k], ret_fh[k] = dist_saida[self.frente[k]]
            _, ret_bv[k], ret_bh[k] = dist_saida[self.fundo[k]]

        return Compilada(
            candidata, porta,
            np.concatenate([[0], np.cumsum(passos, dtype=np.int64)]),
            ret_fv, ret_fh, ret_bv, ret_bh,
            retiradas, capacidade,
        )

    def toque(self, acesso, compilada):
        """(bit da rua, alcance, bits das excursões) de um acesso, na candidata."""
        excursoes = 0
        if self.arestas.get(acesso, {}).get("kind") == "excursion":
            excursoes = 1 << self.excursoes.index(acesso)
            acesso = self.arestas[acesso]["host"]
        acesso = compilada.porta.get(acesso, acesso)
        if acesso in self._rua:
            k = self._rua[acesso]
            return 1 << (k - 1), k, excursoes
        return 0, self._travessia[acesso], excursoes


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


class Avaliador:
    """Distâncias dos pedidos para uma alocação; `fixar` escolhe a candidata."""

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
        # só as linhas de SKUs em longarina mudam durante a busca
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

    def fixar(self, candidata):
        return Fixada(self, self.rota.compilar(candidata))


class Fixada:
    """Uma candidata compilada: tudo o que não depende do arranjo das longarinas já está somado."""

    def __init__(self, avaliador, compilada):
        self.avaliador, self.compilada = avaliador, compilada
        rota = avaliador.rota
        n_skus = len(avaliador.skus)
        bit, alcance, excursoes = (np.zeros(n_skus, dtype=np.int64) for _ in range(3))
        for item in avaliador.alocacao.bolsao:
            i = avaliador.indice.get(item.sku)
            if i is not None:
                bit[i], alcance[i], excursoes[i] = rota.toque(item.acessos[0], compilada)
        self.mascara_bolsao = avaliador.por_pedido(bit, np.bitwise_or)
        self.alcance_bolsao = avaliador.por_pedido(alcance, np.maximum)
        toques = avaliador.por_pedido(excursoes, np.bitwise_or)
        self.excursoes = {nome: (toques >> k & 1).astype(bool) for k, nome in enumerate(rota.excursoes)}
        self.fixos = {f["id"]: avaliador.marcar(avaliador.alocacao.fixos.get(f["skuFlag"], []))
                      for f in rota.custos_fixos}
        self.custo = np.zeros(avaliador.n_pedidos, dtype=np.int64)
        self.ativo = self.alcance_bolsao > 0
        for nome, custo in zip(rota.excursoes, rota.custo_excursao):
            self.custo += custo * self.excursoes[nome]
            self.ativo |= self.excursoes[nome]
        for f in rota.custos_fixos:
            self.custo += f["costMm"] * self.fixos[f["id"]]
            self.ativo |= self.fixos[f["id"]]

    def percurso(self, arranjo):
        """(vertical, horizontal, ativo) por pedido, da entrada à saída; `arranjo[i]` é a rua da longarina i."""
        av, rota, comp = self.avaliador, self.avaliador.rota, self.compilada
        bits = np.left_shift(1, np.asarray(arranjo, dtype=np.int64)[av.longarina_da_linha] - 1)
        mascara = av.por_longarina(np.bitwise_or, bits) | self.mascara_bolsao
        r_fim = rota.rua_final[mascara]
        alcance = np.maximum(r_fim, self.alcance_bolsao)
        vertical = rota.tabela[mascara] * rota.comprimento_rua
        horizontal = comp.horizontal[alcance].copy()

        impar = rota.paridade_impar[mascara]
        no_fundo = impar & (alcance == r_fim)
        sai_do_fundo_para_travessia = impar & (alcance > r_fim)
        na_frente = (alcance > 0) & ~no_fundo

        # Se terminou no fundo de r_fim mas ainda precisa alcançar uma travessia além na frente, sobe à frente
        vertical = np.where(sai_do_fundo_para_travessia, vertical + rota.comprimento_rua, vertical)
        vertical = vertical + np.where(no_fundo, comp.retorno_fundo_v[alcance],
                                       np.where(na_frente, comp.retorno_frente_v[alcance], 0))
        horizontal = horizontal + np.where(no_fundo, comp.retorno_fundo_h[alcance],
                                           np.where(na_frente, comp.retorno_frente_h[alcance], 0))
        return vertical, horizontal, self.ativo | (mascara > 0)

    def distancias_mm(self, arranjo):
        vertical, horizontal, _ = self.percurso(arranjo)
        return vertical + horizontal + self.custo

    def avaliar(self, arranjo):
        """(distância média em m por pedido ativo, nº de pedidos ativos)."""
        vertical, horizontal, ativo = self.percurso(arranjo)
        ativos = int(ativo.sum())
        if ativos == 0:
            raise ValueError("nenhum pedido tem SKU alocado no grafo: não há distância a medir")
        total = int((vertical + horizontal + self.custo)[ativo].sum())
        return total / ativos / 1000, ativos

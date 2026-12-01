"""Política de rota `shortest`: caminho mínimo dirigido da entrada (`route.entry`) à saída (`route.exit`).

Usa Dijkstra dirigido entre os nós do grafo da candidata e calcula um percurso aberto:
- programação dinâmica exata (Held-Karp com orientação por aresta) para pedidos com até `EXATO_MAX` paradas;
- vizinho mais próximo + 2-opt (com DP linear exata de orientação) para pedidos maiores.
Containers com múltiplos acessos escolhem o acesso mais barato.
"""
import heapq
from collections import Counter
from dataclasses import dataclass

import numpy as np

from picking import grafo
from picking.rotas.serpentina import SOMA_MAXIMA, _PorPedido

EXATO_MAX = 10
INF = 10**18


@dataclass(frozen=True)
class ArestaCaminhavel:
    id: str
    u: int
    v: int
    comprimento: int
    eh_rua: bool
    bidirecional: bool


@dataclass(frozen=True)
class Compilada:
    candidata: tuple
    porta: dict                     # porta -> aresta da posição ocupada
    retiradas: frozenset            # longarinas retiradas pelas estruturas
    capacidade: dict                # número da rua (1..n) -> longarinas disponíveis
    arestas: tuple[ArestaCaminhavel, ...]
    indice_aresta: dict[str, int]
    dist_total: list[list[int]]     # dist_total[u][v] em mm
    dist_rua: list[list[int]]       # parcela de arestas `aisle` no menor caminho u -> v
    entrada: int
    saida: int


def _dijkstra_todos_os_pares(n_nos: int, arestas: tuple[ArestaCaminhavel, ...]) -> tuple[list[list[int]], list[list[int]]]:
    adj: list[list[tuple[int, int, int]]] = [[] for _ in range(n_nos)]
    for a in arestas:
        c_rua = a.comprimento if a.eh_rua else 0
        adj[a.u].append((a.v, a.comprimento, c_rua))
        if a.bidirecional:
            adj[a.v].append((a.u, a.comprimento, c_rua))
    dist_total = [[INF] * n_nos for _ in range(n_nos)]
    dist_rua = [[0] * n_nos for _ in range(n_nos)]
    for origem in range(n_nos):
        dt = dist_total[origem]
        dr = dist_rua[origem]
        dt[origem] = 0
        fila: list[tuple[int, int, int]] = [(0, 0, origem)]
        while fila:
            d, r, u = heapq.heappop(fila)
            if d > dt[u] or (d == dt[u] and r > dr[u]):
                continue
            for v, comp, cr in adj[u]:
                nd = d + comp
                nr = r + cr
                if nd < dt[v] or (nd == dt[v] and nr < dr[v]):
                    dt[v] = nd
                    dr[v] = nr
                    heapq.heappush(fila, (nd, nr, v))
    return dist_total, dist_rua


def _orientacao_otima_ordem(
    ordem: list[int],
    arestas: tuple[ArestaCaminhavel, ...],
    dist_total: list[list[int]],
    dist_rua: list[list[int]],
    entrada: int,
    saida: int,
    sentidos: bool = False,
) -> tuple[int, int] | tuple[int, int, tuple[bool, ...]]:
    """DP linear O(k) que devolve (total_mm, ruas_mm) ótimo para uma sequência fixa de arestas.
    Com `sentidos`, devolve também o sentido de cada travessia (`True` = `u -> v`) do mesmo ótimo."""
    if not ordem:
        return (0, 0, ()) if sentidos else (0, 0)
    a0 = arestas[ordem[0]]
    c0_rua = a0.comprimento if a0.eh_rua else 0
    # estados: [(no_saida, total_mm, ruas_mm)]
    estados = [(a0.v, dist_total[entrada][a0.u] + a0.comprimento, dist_rua[entrada][a0.u] + c0_rua)]
    if a0.bidirecional:
        estados.append((a0.u, dist_total[entrada][a0.v] + a0.comprimento, dist_rua[entrada][a0.v] + c0_rua))
    # historico[i][estado] = (índice do estado anterior, sentido da travessia i); só com `sentidos`
    historico = [[(-1, True), (-1, False)][:len(estados)]]
    for idx in ordem[1:]:
        a = arestas[idx]
        c_rua = a.comprimento if a.eh_rua else 0
        saidas = [(a.u, a.v)] + ([(a.v, a.u)] if a.bidirecional else [])
        proximos = []
        passos = []
        for sentido, (ent, sai) in enumerate(saidas):
            melhor_t, melhor_r, melhor_i = INF, 0, -1
            for i, (no_prev, tot_prev, rua_prev) in enumerate(estados):
                t = tot_prev + dist_total[no_prev][ent] + a.comprimento
                r = rua_prev + dist_rua[no_prev][ent] + c_rua
                if t < melhor_t or (t == melhor_t and r < melhor_r):
                    melhor_t, melhor_r, melhor_i = t, r, i
            proximos.append((sai, melhor_t, melhor_r))
            passos.append((melhor_i, sentido == 0))
        estados = proximos
        if sentidos:
            historico.append(passos)
    melhor_t, melhor_r, melhor_i = INF, 0, -1
    for i, (no_fim, tot, rua) in enumerate(estados):
        t = tot + dist_total[no_fim][saida]
        r = rua + dist_rua[no_fim][saida]
        if t < melhor_t or (t == melhor_t and r < melhor_r):
            melhor_t, melhor_r, melhor_i = t, r, i
    if not sentidos:
        return melhor_t, melhor_r
    caminho = []
    for passos in reversed(historico):
        anterior, sentido = passos[melhor_i]
        caminho.append(sentido)
        melhor_i = anterior
    return melhor_t, melhor_r, tuple(reversed(caminho))


def _percurso_exato(
    paradas: tuple[int, ...],
    arestas: tuple[ArestaCaminhavel, ...],
    dist_total: list[list[int]],
    dist_rua: list[list[int]],
    entrada: int,
    saida: int,
    roteiro: bool = False,
):
    """Held-Karp exato sobre as paradas, considerando as orientações válidas de cada aresta.
    Com `roteiro`, devolve também `((parada, u->v?), ...)` na ordem visitada, do mesmo ótimo."""
    k = len(paradas)
    if k == 0:
        return (0, 0, ()) if roteiro else (0, 0)
    if k == 1:
        t, r, sentidos = _orientacao_otima_ordem([paradas[0]], arestas, dist_total, dist_rua, entrada, saida, True)
        return (t, r, ((paradas[0], sentidos[0]),)) if roteiro else (t, r)

    itens = [arestas[i] for i in paradas]
    # Para cada parada i e direção d in (0, 1): (no_entrada, no_saida, comp, c_rua)
    n_estados = k * 2
    ent = [0] * n_estados
    sai = [0] * n_estados
    comp = [0] * n_estados
    crua = [0] * n_estados
    valido = [False] * n_estados
    for i, a in enumerate(itens):
        s0 = i * 2
        ent[s0], sai[s0], comp[s0], crua[s0], valido[s0] = a.u, a.v, a.comprimento, (a.comprimento if a.eh_rua else 0), True
        if a.bidirecional:
            s1 = s0 + 1
            ent[s1], sai[s1], comp[s1], crua[s1], valido[s1] = a.v, a.u, a.comprimento, (a.comprimento if a.eh_rua else 0), True

    # Matriz reduzida de transições entre estados de parada
    trans_t = [[dist_total[sai[p]][ent[q]] + comp[q] for q in range(n_estados)] for p in range(n_estados)]
    trans_r = [[dist_rua[sai[p]][ent[q]] + crua[q] for q in range(n_estados)] for p in range(n_estados)]

    n_masks = 1 << k
    dp_t = [[INF] * n_estados for _ in range(n_masks)]
    dp_r = [[0] * n_estados for _ in range(n_masks)]

    for i in range(k):
        bit = 1 << i
        for d in (0, 1):
            s = i * 2 + d
            if valido[s]:
                dp_t[bit][s] = dist_total[entrada][ent[s]] + comp[s]
                dp_r[bit][s] = dist_rua[entrada][ent[s]] + crua[s]

    for mask in range(1, n_masks):
        row_t = dp_t[mask]
        row_r = dp_r[mask]
        for s in range(n_estados):
            cur_t = row_t[s]
            if cur_t >= INF:
                continue
            cur_r = row_r[s]
            tt_s = trans_t[s]
            tr_s = trans_r[s]
            falta = (~mask) & (n_masks - 1)
            while falta:
                lsb = falta & -falta
                j = lsb.bit_length() - 1
                falta ^= lsb
                nmask = mask | lsb
                nt_row = dp_t[nmask]
                nr_row = dp_r[nmask]
                q0 = j * 2
                nt = cur_t + tt_s[q0]
                nr = cur_r + tr_s[q0]
                if nt < nt_row[q0] or (nt == nt_row[q0] and nr < nr_row[q0]):
                    nt_row[q0] = nt
                    nr_row[q0] = nr
                q1 = q0 + 1
                if valido[q1]:
                    nt = cur_t + tt_s[q1]
                    nr = cur_r + tr_s[q1]
                    if nt < nt_row[q1] or (nt == nt_row[q1] and nr < nr_row[q1]):
                        nt_row[q1] = nt
                        nr_row[q1] = nr

    cheia = n_masks - 1
    melhor_t, melhor_r, melhor_s = INF, 0, -1
    for s in range(n_estados):
        cur_t = dp_t[cheia][s]
        if cur_t >= INF:
            continue
        t = cur_t + dist_total[sai[s]][saida]
        r = dp_r[cheia][s] + dist_rua[sai[s]][saida]
        if t < melhor_t or (t == melhor_t and r < melhor_r):
            melhor_t, melhor_r, melhor_s = t, r, s
    if not roteiro:
        return melhor_t, melhor_r
    visitas, mask, s = [], cheia, melhor_s
    while True:
        visitas.append((paradas[s // 2], s % 2 == 0))
        anterior = mask ^ (1 << (s // 2))
        if not anterior:
            break
        for p in range(n_estados):
            if (anterior >> (p // 2) & 1 and dp_t[anterior][p] < INF
                    and dp_t[anterior][p] + trans_t[p][s] == dp_t[mask][s]
                    and dp_r[anterior][p] + trans_r[p][s] == dp_r[mask][s]):
                mask, s = anterior, p
                break
    return melhor_t, melhor_r, tuple(reversed(visitas))


def _percurso_heuristico(
    paradas: tuple[int, ...],
    arestas: tuple[ArestaCaminhavel, ...],
    dist_total: list[list[int]],
    dist_rua: list[list[int]],
    entrada: int,
    saida: int,
    roteiro: bool = False,
):
    """Vizinho mais próximo + 2-opt com DP linear exata de orientação.
    Com `roteiro`, devolve também `((parada, u->v?), ...)` na ordem visitada."""
    restantes = list(paradas)
    ordem: list[int] = []
    atual = entrada
    while restantes:
        melhor_pos = 0
        melhor_custo = INF
        melhor_prox = atual
        for pos, idx in enumerate(restantes):
            a = arestas[idx]
            c0 = dist_total[atual][a.u] + a.comprimento
            if c0 < melhor_custo:
                melhor_custo, melhor_pos, melhor_prox = c0, pos, a.v
            if a.bidirecional:
                c1 = dist_total[atual][a.v] + a.comprimento
                if c1 < melhor_custo:
                    melhor_custo, melhor_pos, melhor_prox = c1, pos, a.u
        ordem.append(restantes.pop(melhor_pos))
        atual = melhor_prox

    melhor_t, melhor_r = _orientacao_otima_ordem(ordem, arestas, dist_total, dist_rua, entrada, saida)
    k = len(ordem)
    melhorou = True
    while melhorou:
        melhorou = False
        for i in range(k - 1):
            for j in range(i + 1, k):
                cand = ordem[:i] + ordem[i:j + 1][::-1] + ordem[j + 1:]
                t, r = _orientacao_otima_ordem(cand, arestas, dist_total, dist_rua, entrada, saida)
                if t < melhor_t or (t == melhor_t and r < melhor_r):
                    ordem, melhor_t, melhor_r = cand, t, r
                    melhorou = True
                    break
            if melhorou:
                break
    if not roteiro:
        return melhor_t, melhor_r
    t, r, sentidos = _orientacao_otima_ordem(ordem, arestas, dist_total, dist_rua, entrada, saida, True)
    return t, r, tuple(zip(ordem, sentidos))


class Rota:
    def __init__(self, documento: dict):
        self.documento = documento
        rota = documento["route"]
        self.entrada_id = rota["entry"]
        self.saida_id = rota["exit"]
        self.arestas = {e["id"]: e for e in documento["edges"]}
        self.nos = {no["id"]: no for no in documento["nodes"]}
        self.ordem_nos = [no["id"] for no in documento["nodes"]]
        self._no_idx = {nid: i for i, nid in enumerate(self.ordem_nos)}
        self.excursoes = [e["id"] for e in documento["edges"] if e["kind"] == "excursion"]
        self.custo_excursao = [grafo.comprimento_desenhado(self.arestas[e], self.nos) for e in self.excursoes]
        self.custos_fixos = documento.get("fixedCosts", [])
        placement = documento.get("placement")
        self.portas = placement["ports"] if placement else []
        self.posicoes = {p["id"]: p for p in placement["positions"]} if placement else {}

        preenchimento = {a["id"]: a["fill"] for a in documento["areas"]}
        racks = [c for c in documento["containers"] if preenchimento[c["area"]] == "rack-first-fit"]
        ruas_racks = list(dict.fromkeys(c["access"][0]["edge"] for c in racks))
        self.ruas = ruas_racks
        self.n = len(ruas_racks)
        self._rua = {aresta_id: k for k, aresta_id in enumerate(ruas_racks, 1)}
        self.longarinas = [(c, self._rua[c["access"][0]["edge"]]) for c in racks]

    def maior_distancia_possivel(self) -> int:
        comprimentos = {
            e["id"]: grafo.comprimento_desenhado(e, self.nos)
            for e in self.documento["edges"] if e["kind"] != "excursion"
        }
        for posicao in self.posicoes.values():
            for troca in posicao.get("lengths", []):
                if troca["edge"] in comprimentos:
                    comprimentos[troca["edge"]] = max(comprimentos[troca["edge"]], troca["lengthMm"])
        n_caminhaveis = max(len(comprimentos), 1)
        return (2 * n_caminhaveis * sum(comprimentos.values())
                + sum(self.custo_excursao) + sum(f["costMm"] for f in self.custos_fixos))

    def compilar(self, candidata: tuple) -> Compilada:
        porta = {nome: self.posicoes[p]["edge"] for nome, p in zip(self.portas, candidata)}
        trocas = {t["edge"]: t["lengthMm"] for p in Counter(candidata) for t in self.posicoes[p].get("lengths", [])}
        retiradas = frozenset(grafo.retiradas(self.documento, candidata))
        capacidade = dict.fromkeys(range(1, self.n + 1), 0)
        for container, rua in self.longarinas:
            if container["id"] not in retiradas:
                capacidade[rua] += 1

        caminhaveis = []
        for e in self.documento["edges"]:
            if e["kind"] == "excursion":
                continue
            comp = trocas.get(e["id"], grafo.comprimento_desenhado(e, self.nos))
            caminhaveis.append(ArestaCaminhavel(
                id=e["id"],
                u=self._no_idx[e["from"]],
                v=self._no_idx[e["to"]],
                comprimento=comp,
                eh_rua=(e["kind"] == "aisle"),
                bidirecional=(e["direction"] == "both"),
            ))
        tupla_arestas = tuple(caminhaveis)
        indice_aresta = {a.id: i for i, a in enumerate(tupla_arestas)}
        dist_total, dist_rua = _dijkstra_todos_os_pares(len(self.ordem_nos), tupla_arestas)
        return Compilada(
            candidata=candidata,
            porta=porta,
            retiradas=retiradas,
            capacidade=capacidade,
            arestas=tupla_arestas,
            indice_aresta=indice_aresta,
            dist_total=dist_total,
            dist_rua=dist_rua,
            entrada=self._no_idx[self.entrada_id],
            saida=self._no_idx[self.saida_id],
        )

    def resolver_opcao(self, acesso: str, compilada: Compilada) -> tuple[int, int]:
        """Devolve `(indice_aresta_caminhavel, bits_excursao)` para um único acesso."""
        excursoes = 0
        if self.arestas.get(acesso, {}).get("kind") == "excursion":
            excursoes = 1 << self.excursoes.index(acesso)
            acesso = self.arestas[acesso]["host"]
        acesso = compilada.porta.get(acesso, acesso)
        return compilada.indice_aresta[acesso], excursoes

    def toque(self, acesso: str, compilada: Compilada) -> tuple[int, int, int]:
        """Compatibilidade com `saida.py`: devolve `(bit_rua, alcance_rua, bits_excursao)`."""
        excursoes = 0
        if self.arestas.get(acesso, {}).get("kind") == "excursion":
            excursoes = 1 << self.excursoes.index(acesso)
            acesso = self.arestas[acesso]["host"]
        acesso = compilada.porta.get(acesso, acesso)
        if acesso in self._rua:
            k = self._rua[acesso]
            return 1 << (k - 1), k, excursoes
        return 0, 0, excursoes


class Avaliador:
    """Distâncias de caminho mínimo dos pedidos para uma alocação; `fixar` escolhe a candidata."""

    def __init__(self, rota: Rota, alocacao, pedidos):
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
        marca = np.zeros(len(self.skus), dtype=bool)
        marca[[self.indice[s] for s in skus if s in self.indice]] = True
        return self.por_pedido(marca, np.logical_or)

    def fixar(self, candidata: tuple) -> "Fixada":
        return Fixada(self, self.rota.compilar(candidata))


class Fixada:
    """Candidata compilada para caminho mínimo, com cache de percursos por subconjunto de arestas."""

    def __init__(self, avaliador: Avaliador, compilada: Compilada):
        self.avaliador, self.compilada = avaliador, compilada
        rota = avaliador.rota
        self._cache: dict[tuple[int, ...], tuple[int, int]] = {(): (0, 0)}
        self._cache_roteiro: dict[tuple[int, ...], tuple[tuple[int, bool], ...]] = {}

        # Para cada SKU de zona auxiliar, escolhe o acesso de menor custo individual entrada -> aresta -> saída
        opcoes_sku: dict[int, tuple[int, int]] = {}
        for item in avaliador.alocacao.bolsao:
            idx_sku = avaliador.indice.get(item.sku)
            if idx_sku is None:
                continue
            melhor_custo = INF
            melhor_par = (0, 0)
            for acesso in item.acessos:
                e_idx, exc_bits = rota.resolver_opcao(acesso, compilada)
                custo_t, _ = _orientacao_otima_ordem(
                    [e_idx], compilada.arestas, compilada.dist_total, compilada.dist_rua,
                    compilada.entrada, compilada.saida,
                )
                custo_exc = sum(
                    c for k, c in enumerate(rota.custo_excursao) if exc_bits >> k & 1
                )
                if custo_t + custo_exc < melhor_custo:
                    melhor_custo = custo_t + custo_exc
                    melhor_par = (e_idx, exc_bits)
            if melhor_custo >= INF:
                raise ValueError(f"SKU {item.sku}: nenhum acesso tem caminho válido da entrada até a saída")
            opcoes_sku[idx_sku] = melhor_par

        # Mapeamento compacto de arestas realmente acessadas (zonas auxiliares + ruas de estantes) para bits
        arestas_usadas: list[int] = []
        mapa_bit: dict[int, int] = {}

        def registrar(e_idx: int) -> int:
            if e_idx not in mapa_bit:
                mapa_bit[e_idx] = len(arestas_usadas)
                arestas_usadas.append(e_idx)
            return mapa_bit[e_idx]

        self._rua_para_bit = np.zeros(rota.n + 1, dtype=np.int64)
        for rua_num, aresta_id in enumerate(rota.ruas, 1):
            e_idx = compilada.indice_aresta[compilada.porta.get(aresta_id, aresta_id)]
            self._rua_para_bit[rua_num] = registrar(e_idx)

        n_skus = len(avaliador.skus)
        exc_por_sku = np.zeros(n_skus, dtype=np.int64)
        bolsao_bit_sku = np.full(n_skus, -1, dtype=np.int64)
        for idx_sku, (e_idx, exc_bits) in opcoes_sku.items():
            bolsao_bit_sku[idx_sku] = registrar(e_idx)
            exc_por_sku[idx_sku] = exc_bits

        self._arestas_por_bit = tuple(arestas_usadas)
        self._usa_mascara = len(arestas_usadas) <= 62

        if self._usa_mascara:
            mascara_sku = np.where(bolsao_bit_sku >= 0, np.left_shift(1, np.maximum(bolsao_bit_sku, 0)), 0)
            self._mascara_bolsao = avaliador.por_pedido(mascara_sku, np.bitwise_or)
            self._ativo_bolsao = self._mascara_bolsao > 0
        else:
            # Fallback genérico para grafos com >62 arestas distintas acessadas por containers
            por_ped: list[set[int]] = [set() for _ in range(avaliador.n_pedidos)]
            for p_idx, s_idx in zip(avaliador.linhas_pedido.tolist(), avaliador.linhas_sku.tolist()):
                b = int(bolsao_bit_sku[s_idx])
                if b >= 0:
                    por_ped[p_idx].add(arestas_usadas[b])
            self._bolsao_sets = [frozenset(s) for s in por_ped]
            self._ativo_bolsao = np.array([bool(s) for s in self._bolsao_sets], dtype=bool)
            self._longarinas_por_pedido: list[list[int]] = [[] for _ in range(avaliador.n_pedidos)]
            das_longs = avaliador.por_longarina.pedidos
            if len(das_longs):
                inicios = avaliador.por_longarina.inicios
                for idx_u, p_id in enumerate(das_longs.tolist()):
                    ini = int(inicios[idx_u])
                    fim = int(inicios[idx_u + 1]) if idx_u + 1 < len(inicios) else len(avaliador.longarina_da_linha)
                    self._longarinas_por_pedido[p_id] = avaliador.longarina_da_linha[ini:fim].tolist()

        toques = avaliador.por_pedido(exc_por_sku, np.bitwise_or)
        self.excursoes = {nome: (toques >> k & 1).astype(bool) for k, nome in enumerate(rota.excursoes)}
        self.fixos = {f["id"]: avaliador.marcar(avaliador.alocacao.fixos.get(f["skuFlag"], []))
                      for f in rota.custos_fixos}
        self.custo = np.zeros(avaliador.n_pedidos, dtype=np.int64)
        self.ativo = self._ativo_bolsao.copy()
        for nome, custo in zip(rota.excursoes, rota.custo_excursao):
            self.custo += custo * self.excursoes[nome]
            self.ativo |= self.excursoes[nome]
        for f in rota.custos_fixos:
            self.custo += f["costMm"] * self.fixos[f["id"]]
            self.ativo |= self.fixos[f["id"]]

    def _custo_paradas(self, paradas: tuple[int, ...]) -> tuple[int, int]:
        res = self._cache.get(paradas)
        if res is not None:
            return res
        comp = self.compilada
        if len(paradas) <= EXATO_MAX:
            res = _percurso_exato(paradas, comp.arestas, comp.dist_total, comp.dist_rua, comp.entrada, comp.saida)
        else:
            res = _percurso_heuristico(paradas, comp.arestas, comp.dist_total, comp.dist_rua, comp.entrada, comp.saida)
        if res[0] >= INF:
            raise ValueError("não há caminho válido da entrada até a saída passando pelas paradas do pedido")
        self._cache[paradas] = res
        return res

    def roteiro(self, paradas: tuple[int, ...]) -> tuple[tuple[int, bool], ...]:
        """Arestas de acesso (índices em `compilada.arestas`) na ordem visitada, com o sentido da travessia
        (`True` = `from -> to`). Sai do mesmo resolvedor que dá o custo: a soma bate com `_custo_paradas`."""
        if paradas not in self._cache_roteiro:
            comp = self.compilada
            resolver = _percurso_exato if len(paradas) <= EXATO_MAX else _percurso_heuristico
            total, _, visitas = resolver(paradas, comp.arestas, comp.dist_total, comp.dist_rua, comp.entrada,
                                         comp.saida, roteiro=True)
            if total != self._custo_paradas(paradas)[0]:
                raise ValueError("o roteiro e o custo do resolvedor divergem")
            self._cache_roteiro[paradas] = visitas
        return self._cache_roteiro[paradas]

    def _custo_mascara(self, mascara: int) -> tuple[int, int]:
        if mascara == 0:
            return 0, 0
        paradas = []
        m = mascara
        while m:
            lsb = m & -m
            paradas.append(self._arestas_por_bit[lsb.bit_length() - 1])
            m ^= lsb
        return self._custo_paradas(tuple(paradas))

    def percurso(self, arranjo) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(ruas_mm, travessias_e_links_mm, ativo) por pedido, da entrada à saída."""
        av = self.avaliador
        if self._usa_mascara:
            if len(av.longarina_da_linha):
                ruas_arr = np.asarray(arranjo, dtype=np.int64)[av.longarina_da_linha]
                bits = np.left_shift(1, self._rua_para_bit[ruas_arr])
                mascara = av.por_longarina(np.bitwise_or, bits) | self._mascara_bolsao
            else:
                mascara = self._mascara_bolsao
            unicas, inverso = np.unique(mascara, return_inverse=True)
            totais = np.empty(len(unicas), dtype=np.int64)
            ruas_v = np.empty(len(unicas), dtype=np.int64)
            for idx, m in enumerate(unicas.tolist()):
                t, r = self._custo_mascara(m)
                totais[idx] = t
                ruas_v[idx] = r
            vertical = ruas_v[inverso]
            horizontal = totais[inverso] - vertical
            return vertical, horizontal, self.ativo | (mascara > 0)

        arr = np.asarray(arranjo, dtype=np.int64).tolist()
        vertical = np.zeros(av.n_pedidos, dtype=np.int64)
        horizontal = np.zeros(av.n_pedidos, dtype=np.int64)
        ativo = self.ativo.copy()
        for p in range(av.n_pedidos):
            conjunto = set(self._bolsao_sets[p])
            for lg in self._longarinas_por_pedido[p]:
                conjunto.add(self._arestas_por_bit[int(self._rua_para_bit[arr[lg]])])
            if conjunto:
                ativo[p] = True
                t, r = self._custo_paradas(tuple(sorted(conjunto)))
                vertical[p] = r
                horizontal[p] = t - r
        return vertical, horizontal, ativo

    def distancias_mm(self, arranjo) -> np.ndarray:
        vertical, horizontal, _ = self.percurso(arranjo)
        return vertical + horizontal + self.custo

    def avaliar(self, arranjo) -> tuple[float, int]:
        vertical, horizontal, ativo = self.percurso(arranjo)
        ativos = int(ativo.sum())
        if ativos == 0:
            raise ValueError("nenhum pedido tem SKU alocado no grafo: não há distância a medir")
        total = int((vertical + horizontal + self.custo)[ativo].sum())
        return total / ativos / 1000, ativos

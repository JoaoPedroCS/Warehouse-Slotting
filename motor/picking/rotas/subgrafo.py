"""Política de rota `shortest` com granularidade intra-rua (`parada="baia"`).

Usa as coordenadas `(x, y)` dos containers em `layout.json` (`picking-graph` 2.0.0) para projetar
cada vaga na sua aresta de acesso. Em arestas `aisle` bidirecionais, o separador escolhe por pedido
entre atravessar a rua inteira (`u->v` / `v->u`), fazer meia-volta pela frente (`u->u`) ou pelo
fundo (`v->v`), ou entrar pelos dois lados deixando o maior vão interno (*largest gap*).
Toda a aritmética é exata em milímetros inteiros (`int64`).
"""
from dataclasses import dataclass

import numpy as np

from picking import grafo
from picking.rotas._base import AvaliadorBase
from picking.rotas.menor_caminho import INF, ArestaCaminhavel, Compilada, Rota

EXATO_MAX_BAIA = 10


@dataclass(frozen=True)
class ParadaBaia:
    """Resumo de visitas em uma aresta para um pedido."""
    aresta_idx: int
    y_min: int
    y_max: int
    gap_esq: int   # maior extremidade esquerda antes do maior vão (== y_min se <=1 parada)
    gap_dir: int   # maior extremidade direita após o maior vão (== y_max se <=1 parada)
    multipla: bool


def offset_container_na_aresta(
    container: dict,
    tipo: dict,
    aresta: dict,
    nos: dict[str, dict],
    comprimento_aresta: int,
) -> int:
    """Projeção ortogonal do centro do container sobre a aresta `from -> to`, em mm inteiros `[0, L]`."""
    comp = int(tipo["lengthMm"])
    prof = int(tipo["depthMm"])
    larg, alt = (prof, comp) if container["rotation"] % 180 else (comp, prof)
    cx = int(container["x"]) + larg / 2.0
    cy = int(container["y"]) + alt / 2.0
    u, v = nos[aresta["from"]], nos[aresta["to"]]
    ux, uy = float(u["x"]), float(u["y"])
    dx = float(v["x"]) - ux
    dy = float(v["y"]) - uy
    den = dx * dx + dy * dy
    if den <= 0:
        return 0
    t = ((cx - ux) * dx + (cy - uy) * dy) / den
    t = max(0.0, min(1.0, t))
    return int(round(t * comprimento_aresta))


def _opcoes_aresta(
    parada: ParadaBaia,
    a: ArestaCaminhavel,
    permitir_divisao: bool = True,
) -> list[tuple[int, int, int, int, tuple[tuple[int, str, int, int], ...]]]:
    """Modos exatos de atender `parada` na aresta `a`.

    Cada modo é `(no_ent, no_sai, custo_total_mm, custo_rua_mm, roteiro_local)`, onde `roteiro_local`
    contém tuplas `(aresta_idx, modo, y_a, y_b)` com `modo` em `{"direto", "reverso", "volta_u", "volta_v"}`.
    """
    L = a.comprimento
    c_rua_total = L if a.eh_rua else 0
    if not a.bidirecional:
        return [(a.u, a.v, L, c_rua_total, ((parada.aresta_idx, "direto", 0, L),))]
    if not a.eh_rua:
        return [
            (a.u, a.v, L, 0, ((parada.aresta_idx, "direto", 0, L),)),
            (a.v, a.u, L, 0, ((parada.aresta_idx, "reverso", 0, L),)),
        ]
    c_u = 2 * parada.y_max
    c_v = 2 * (L - parada.y_min)
    opcoes: list[tuple[int, int, int, int, tuple[tuple[int, str, int, int], ...]]] = [
        (a.u, a.v, L, L, ((parada.aresta_idx, "direto", 0, L),)),
        (a.v, a.u, L, L, ((parada.aresta_idx, "reverso", 0, L),)),
        (a.u, a.u, c_u, c_u, ((parada.aresta_idx, "volta_u", 0, parada.y_max),)),
        (a.v, a.v, c_v, c_v, ((parada.aresta_idx, "volta_v", parada.y_min, L),)),
    ]
    if permitir_divisao and parada.multipla:
        c_gap = 2 * parada.gap_esq + 2 * (L - parada.gap_dir)
        if c_gap < min(L, c_u, c_v):
            opcoes.append((
                a.u,
                a.u,
                c_gap,
                c_gap,
                (
                    (parada.aresta_idx, "volta_u", 0, parada.gap_esq),
                    (parada.aresta_idx, "volta_v", parada.gap_dir, L),
                ),
            ))
    return opcoes


def _dp_linear_modos(
    ordem: list[ParadaBaia],
    arestas: tuple[ArestaCaminhavel, ...],
    dist_total: list[list[int]],
    dist_rua: list[list[int]],
    entrada: int,
    saida: int,
    roteiro: bool = False,
):
    """DP linear exata sobre uma ordem fixa de paradas com múltiplos modos por aresta."""
    if not ordem:
        return (0, 0, ()) if roteiro else (0, 0)

    def expandir(parada: ParadaBaia):
        a = arestas[parada.aresta_idx]
        ops = _opcoes_aresta(parada, a, permitir_divisao=False)
        if not parada.multipla:
            return ops
        c_gap_1 = 2 * parada.gap_esq
        c_gap_2 = 2 * (a.comprimento - parada.gap_dir)
        L = a.comprimento
        if c_gap_1 + c_gap_2 >= min(L, 2 * parada.y_max, 2 * (L - parada.y_min)):
            return ops
        # Divisão largest-gap em duas sub-visitas consecutivas (u->u depois v->v, ou v->v depois u->u)
        duv = dist_total[a.u][a.v]
        ruv = dist_rua[a.u][a.v]
        dvu = dist_total[a.v][a.u]
        rvu = dist_rua[a.v][a.u]
        extras = [
            (
                a.u,
                a.v,
                c_gap_1 + duv + c_gap_2,
                c_gap_1 + ruv + c_gap_2,
                (
                    (parada.aresta_idx, "volta_u", 0, parada.gap_esq),
                    (parada.aresta_idx, "volta_v", parada.gap_dir, L),
                ),
            ),
            (
                a.v,
                a.u,
                c_gap_2 + dvu + c_gap_1,
                c_gap_2 + rvu + c_gap_1,
                (
                    (parada.aresta_idx, "volta_v", parada.gap_dir, L),
                    (parada.aresta_idx, "volta_u", 0, parada.gap_esq),
                ),
            ),
        ]
        return ops + extras

    ops0 = expandir(ordem[0])
    estados = [
        (sai, dist_total[entrada][ent] + ct, dist_rua[entrada][ent] + cr, passos)
        for ent, sai, ct, cr, passos in ops0
    ]
    historico = [[(-1, p[3]) for p in estados]]

    for parada in ordem[1:]:
        ops = expandir(parada)
        proximos = []
        hist_camada = []
        for ent, sai, ct, cr, passos in ops:
            melhor_t, melhor_r, melhor_i = INF, 0, -1
            for i, (no_prev, tot_prev, rua_prev, _) in enumerate(estados):
                t = tot_prev + dist_total[no_prev][ent] + ct
                r = rua_prev + dist_rua[no_prev][ent] + cr
                if t < melhor_t or (t == melhor_t and r < melhor_r):
                    melhor_t, melhor_r, melhor_i = t, r, i
            proximos.append((sai, melhor_t, melhor_r, passos))
            hist_camada.append((melhor_i, passos))
        estados = proximos
        if roteiro:
            historico.append(hist_camada)

    melhor_t, melhor_r, melhor_i = INF, 0, -1
    for i, (no_fim, tot, rua, _) in enumerate(estados):
        t = tot + dist_total[no_fim][saida]
        r = rua + dist_rua[no_fim][saida]
        if t < melhor_t or (t == melhor_t and r < melhor_r):
            melhor_t, melhor_r, melhor_i = t, r, i
    if not roteiro:
        return melhor_t, melhor_r
    blocos = []
    for camada in reversed(historico):
        ant, passos = camada[melhor_i]
        blocos.append(passos)
        melhor_i = ant
    sequencia = tuple(item for passos in reversed(blocos) for item in passos)
    return melhor_t, melhor_r, sequencia


def _candidatas_split(
    paradas: tuple[ParadaBaia, ...],
    arestas: tuple[ArestaCaminhavel, ...],
) -> list[int]:
    """Índices em `paradas` com vão interno vantajoso para possível divisão *largest-gap*."""
    candidatas = []
    for i, p in enumerate(paradas):
        a = arestas[p.aresta_idx]
        if a.bidirecional and a.eh_rua and p.multipla:
            L = a.comprimento
            c_gap = 2 * p.gap_esq + 2 * (L - p.gap_dir)
            ganho = min(L, 2 * p.y_max, 2 * (L - p.y_min)) - c_gap
            if ganho > 0:
                candidatas.append((ganho, i))
    candidatas.sort(reverse=True)
    folga = max(0, EXATO_MAX_BAIA - len(paradas))
    return [i for _, i in candidatas[:min(folga, 4)]]


def _aplicar_splits(paradas: tuple[ParadaBaia, ...], indices_split: set[int]) -> tuple[ParadaBaia, ...]:
    if not indices_split:
        return paradas
    saida: list[ParadaBaia] = []
    for i, p in enumerate(paradas):
        if i in indices_split:
            saida.append(ParadaBaia(p.aresta_idx, p.gap_esq, p.gap_esq, p.gap_esq, p.gap_esq, False))
            saida.append(ParadaBaia(p.aresta_idx, p.gap_dir, p.gap_dir, p.gap_dir, p.gap_dir, False))
        else:
            saida.append(p)
    return tuple(saida)


def _dp_exato_base(
    paradas: tuple[ParadaBaia, ...],
    arestas: tuple[ArestaCaminhavel, ...],
    dist_total: list[list[int]],
    dist_rua: list[list[int]],
    entrada: int,
    saida: int,
    roteiro: bool = False,
):
    """Held-Karp exato sobre `paradas` usando os modos `(u->v, v->u, u->u, v->v)` de cada aresta."""
    k = len(paradas)
    if k == 0:
        return (0, 0, ()) if roteiro else (0, 0)
    if k == 1:
        p = paradas[0]
        a = arestas[p.aresta_idx]
        melhor_t, melhor_r, melhor_seq = INF, 0, ()
        for ent, sai, ct, cr, passos in _opcoes_aresta(p, a, permitir_divisao=False):
            t = dist_total[entrada][ent] + ct + dist_total[sai][saida]
            r = dist_rua[entrada][ent] + cr + dist_rua[sai][saida]
            if t < melhor_t or (t == melhor_t and r < melhor_r):
                melhor_t, melhor_r, melhor_seq = t, r, passos
        return (melhor_t, melhor_r, melhor_seq) if roteiro else (melhor_t, melhor_r)

    n_estados = k * 4
    ent = [0] * n_estados
    sai = [0] * n_estados
    ctot = [0] * n_estados
    crua = [0] * n_estados
    valido = [False] * n_estados
    passos_estado: list[tuple[tuple[int, str, int, int], ...]] = [() for _ in range(n_estados)]

    for i, p in enumerate(paradas):
        a = arestas[p.aresta_idx]
        ops = _opcoes_aresta(p, a, permitir_divisao=False)
        for m_idx, op in enumerate(ops):
            s = i * 4 + m_idx
            ent[s], sai[s], ctot[s], crua[s], passos_estado[s] = op
            valido[s] = True

    estados_validos = [s for s in range(n_estados) if valido[s]]
    trans_t = [[dist_total[sai[p]][ent[q]] + ctot[q] for q in range(n_estados)] for p in range(n_estados)]
    trans_r = [[dist_rua[sai[p]][ent[q]] + crua[q] for q in range(n_estados)] for p in range(n_estados)]

    n_masks = 1 << k
    dp_t = [[INF] * n_estados for _ in range(n_masks)]
    dp_r = [[0] * n_estados for _ in range(n_masks)]

    for i in range(k):
        bit = 1 << i
        for m_idx in range(4):
            s = i * 4 + m_idx
            if valido[s]:
                dp_t[bit][s] = dist_total[entrada][ent[s]] + ctot[s]
                dp_r[bit][s] = dist_rua[entrada][ent[s]] + crua[s]

    for mask in range(1, n_masks):
        row_t = dp_t[mask]
        row_r = dp_r[mask]
        for s in estados_validos:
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
                base_q = j * 4
                for m_idx in range(4):
                    q = base_q + m_idx
                    if not valido[q]:
                        break
                    nt = cur_t + tt_s[q]
                    nr = cur_r + tr_s[q]
                    if nt < nt_row[q] or (nt == nt_row[q] and nr < nr_row[q]):
                        nt_row[q] = nt
                        nr_row[q] = nr

    cheia = n_masks - 1
    melhor_t, melhor_r, melhor_s = INF, 0, -1
    for s in estados_validos:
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
        visitas.append(passos_estado[s])
        anterior = mask ^ (1 << (s // 4))
        if not anterior:
            break
        for p in estados_validos:
            if (anterior >> (p // 4) & 1 and dp_t[anterior][p] < INF
                    and dp_t[anterior][p] + trans_t[p][s] == dp_t[mask][s]
                    and dp_r[anterior][p] + trans_r[p][s] == dp_r[mask][s]):
                mask, s = anterior, p
                break
    sequencia = tuple(item for passos in reversed(visitas) for item in passos)
    return melhor_t, melhor_r, sequencia


def _percurso_exato_baia(
    paradas: tuple[ParadaBaia, ...],
    arestas: tuple[ArestaCaminhavel, ...],
    dist_total: list[list[int]],
    dist_rua: list[list[int]],
    entrada: int,
    saida: int,
    roteiro: bool = False,
):
    """Held-Karp exato comparando com e sem divisão *largest-gap* (sempre pega o mínimo exato)."""
    melhor = _dp_exato_base(paradas, arestas, dist_total, dist_rua, entrada, saida, roteiro)
    cands = _candidatas_split(paradas, arestas)
    for mask in range(1, 1 << len(cands)):
        escolhidos = {cands[b] for b in range(len(cands)) if (mask >> b) & 1}
        expandida = _aplicar_splits(paradas, escolhidos)
        cand = _dp_exato_base(expandida, arestas, dist_total, dist_rua, entrada, saida, roteiro)
        if cand[:2] < melhor[:2]:
            melhor = cand
    return melhor


def _percurso_heuristico_baia(
    paradas: tuple[ParadaBaia, ...],
    arestas: tuple[ArestaCaminhavel, ...],
    dist_total: list[list[int]],
    dist_rua: list[list[int]],
    entrada: int,
    saida: int,
    roteiro: bool = False,
):
    """Vizinho mais próximo + 2-opt com DP linear exata de modos."""
    restantes = list(paradas)
    ordem: list[ParadaBaia] = []
    atual = entrada
    while restantes:
        melhor_pos = 0
        melhor_custo = INF
        melhor_prox = atual
        for pos, p in enumerate(restantes):
            a = arestas[p.aresta_idx]
            for ent, sai, ct, _, _ in _opcoes_aresta(p, a, permitir_divisao=False):
                c = dist_total[atual][ent] + ct
                if c < melhor_custo:
                    melhor_custo, melhor_pos, melhor_prox = c, pos, sai
        ordem.append(restantes.pop(melhor_pos))
        atual = melhor_prox

    melhor_t, melhor_r = _dp_linear_modos(ordem, arestas, dist_total, dist_rua, entrada, saida)
    k = len(ordem)
    melhorou = True
    while melhorou:
        melhorou = False
        for i in range(k - 1):
            for j in range(i + 1, k):
                cand = ordem[:i] + ordem[i:j + 1][::-1] + ordem[j + 1:]
                t, r = _dp_linear_modos(cand, arestas, dist_total, dist_rua, entrada, saida)
                if t < melhor_t or (t == melhor_t and r < melhor_r):
                    ordem, melhor_t, melhor_r = cand, t, r
                    melhorou = True
                    break
            if melhorou:
                break
    if not roteiro:
        return melhor_t, melhor_r
    return _dp_linear_modos(ordem, arestas, dist_total, dist_rua, entrada, saida, True)


class RotaBaia(Rota):
    """Estende `Rota` (`shortest`) calculando os offsets de cada container sobre sua aresta de acesso."""

    def __init__(self, documento: dict):
        super().__init__(documento)
        self.tipos = {t["id"]: t for t in documento["containerTypes"]}
        self.vagas_por_rua: dict[int, list[tuple[dict, int]]] = {r: [] for r in range(1, self.n + 1)}
        for c, rua in self.longarinas:
            aresta = self.arestas[c["access"][0]["edge"]]
            comp = grafo.comprimento_desenhado(aresta, self.nos)
            off = offset_container_na_aresta(c, self.tipos[c["type"]], aresta, self.nos, comp)
            self.vagas_por_rua[rua].append((c, off))
        for rua in self.vagas_por_rua:
            self.vagas_por_rua[rua].sort(key=lambda par: par[0]["number"])

    def offset_container(self, container: dict, acesso_edge_id: str, compilada: Compilada) -> int:
        aresta = self.arestas[acesso_edge_id]
        e_idx = compilada.indice_aresta[acesso_edge_id]
        comp = compilada.arestas[e_idx].comprimento
        return offset_container_na_aresta(container, self.tipos[container["type"]], aresta, self.nos, comp)


class AvaliadorBaia(AvaliadorBase):
    """Distâncias de caminho mínimo intra-rua (`parada="baia"`)."""

    def fixar(self, candidata: tuple) -> "FixadaBaia":
        return FixadaBaia(self, self.rota.compilar(candidata))


class FixadaBaia:
    """Candidata compilada para picking intra-rua com cache por assinatura de paradas."""

    def __init__(self, avaliador: AvaliadorBaia, compilada: Compilada):
        self.avaliador, self.compilada = avaliador, compilada
        rota: RotaBaia = avaliador.rota
        self._cache: dict[tuple[tuple[int, int, int, int, int, bool], ...], tuple[int, int]] = {(): (0, 0)}
        self._cache_roteiro: dict[
            tuple[tuple[int, int, int, int, int, bool], ...],
            tuple[tuple[int, str, int, int], ...],
        ] = {}

        # Vagas disponíveis por rua na candidata (ordenadas por `number`)
        self._offsets_rua: dict[int, list[int]] = {}
        self._aresta_idx_rua = np.zeros(rota.n + 1, dtype=np.int64)
        for rua_num, aresta_id in enumerate(rota.ruas, 1):
            e_id = compilada.porta.get(aresta_id, aresta_id)
            self._aresta_idx_rua[rua_num] = compilada.indice_aresta[e_id]
            self._offsets_rua[rua_num] = [
                off for c, off in rota.vagas_por_rua[rua_num]
                if c["id"] not in compilada.retiradas
            ]

        # SKUs em áreas auxiliares: escolhe acesso mais barato individual e guarda seu offset
        containers_by_id = {c["id"]: c for c in rota.documento["containers"]}
        opcoes_sku: dict[int, tuple[int, int, int]] = {}  # sku_idx -> (e_idx, exc_bits, offset_mm)
        for item in avaliador.alocacao.bolsao:
            idx_sku = avaliador.indice.get(item.sku)
            if idx_sku is None:
                continue
            melhor_custo = INF
            melhor_trio = (0, 0, 0)
            cont_obj = containers_by_id.get(item.container) if item.container else None
            for acesso in item.acessos:
                e_idx, exc_bits = rota.resolver_opcao(acesso, compilada)
                a = compilada.arestas[e_idx]
                off = (
                    rota.offset_container(cont_obj, a.id, compilada)
                    if cont_obj is not None
                    else a.comprimento // 2
                )
                pb = ParadaBaia(e_idx, off, off, off, off, False)
                custo_t, _ = _dp_linear_modos(
                    [pb], compilada.arestas, compilada.dist_total, compilada.dist_rua,
                    compilada.entrada, compilada.saida,
                )
                custo_exc = sum(c for k, c in enumerate(rota.custo_excursao) if exc_bits >> k & 1)
                if custo_t + custo_exc < melhor_custo:
                    melhor_custo = custo_t + custo_exc
                    melhor_trio = (e_idx, exc_bits, off)
            if melhor_custo >= INF:
                raise ValueError(f"SKU {item.sku}: nenhum acesso tem caminho válido da entrada até a saída")
            opcoes_sku[idx_sku] = melhor_trio

        n_skus = len(avaliador.skus)
        exc_por_sku = np.zeros(n_skus, dtype=np.int64)
        self._bolsao_por_pedido: list[list[tuple[int, int]]] = [[] for _ in range(avaliador.n_pedidos)]
        for p_idx, s_idx in zip(avaliador.linhas_pedido.tolist(), avaliador.linhas_sku.tolist()):
            par = opcoes_sku.get(s_idx)
            if par is not None:
                self._bolsao_por_pedido[p_idx].append((par[0], par[2]))
        for idx_sku, (_, exc_bits, _) in opcoes_sku.items():
            exc_por_sku[idx_sku] = exc_bits

        # Pré-agrupa linhas das estantes por pedido
        self._longarinas_por_pedido: list[list[int]] = [[] for _ in range(avaliador.n_pedidos)]
        das_longs = avaliador.por_longarina.pedidos
        if len(das_longs):
            inicios = avaliador.por_longarina.inicios
            for idx_u, p_id in enumerate(das_longs.tolist()):
                ini = int(inicios[idx_u])
                fim = int(inicios[idx_u + 1]) if idx_u + 1 < len(inicios) else len(avaliador.longarina_da_linha)
                self._longarinas_por_pedido[p_id] = avaliador.longarina_da_linha[ini:fim].tolist()

        self._ativo_bolsao = np.array([bool(s) for s in self._bolsao_por_pedido], dtype=bool)
        toques = avaliador.por_pedido(exc_por_sku, np.bitwise_or)
        self.excursoes = {nome: (toques >> k & 1).astype(bool) for k, nome in enumerate(rota.excursoes)}
        self.fixos = {
            f["id"]: avaliador.marcar(avaliador.alocacao.fixos.get(f["skuFlag"], []))
            for f in rota.custos_fixos
        }
        self.custo = np.zeros(avaliador.n_pedidos, dtype=np.int64)
        self.ativo = self._ativo_bolsao.copy()
        for nome, custo in zip(rota.excursoes, rota.custo_excursao):
            self.custo += custo * self.excursoes[nome]
            self.ativo |= self.excursoes[nome]
        for f in rota.custos_fixos:
            self.custo += f["costMm"] * self.fixos[f["id"]]
            self.ativo |= self.fixos[f["id"]]

    def offsets_padrao(self, arranjo) -> list[int]:
        """Offset (mm) de cada longarina segundo a regra de `saida.vagas_ocupadas` (maior penetração na vaga menor)."""
        arr = np.asarray(arranjo, dtype=np.int64).tolist()
        longs = self.avaliador.alocacao.longarinas
        por_rua: dict[int, list[int]] = {}
        for idx, rua in enumerate(arr):
            por_rua.setdefault(rua, []).append(idx)
        offsets = [0] * len(arr)
        for rua, indices in por_rua.items():
            indices.sort(key=lambda idx: (-longs[idx].penetracao, idx))
            vagas = self._offsets_rua[rua]
            for pos, idx in enumerate(indices):
                offsets[idx] = vagas[pos]
        return offsets

    @staticmethod
    def _resumir_paradas(por_aresta: dict[int, list[int]]) -> tuple[ParadaBaia, ...]:
        paradas: list[ParadaBaia] = []
        for e_idx in sorted(por_aresta):
            ys = sorted(set(por_aresta[e_idx]))
            if len(ys) == 1:
                y = ys[0]
                paradas.append(ParadaBaia(e_idx, y, y, y, y, False))
            else:
                melhor_gap = -1
                g_esq, g_dir = ys[0], ys[-1]
                for a, b in zip(ys, ys[1:]):
                    if b - a > melhor_gap:
                        melhor_gap = b - a
                        g_esq, g_dir = a, b
                paradas.append(ParadaBaia(e_idx, ys[0], ys[-1], g_esq, g_dir, True))
        return tuple(paradas)

    def _chave(self, paradas: tuple[ParadaBaia, ...]) -> tuple[tuple[int, int, int, int, int, bool], ...]:
        return tuple((p.aresta_idx, p.y_min, p.y_max, p.gap_esq, p.gap_dir, p.multipla) for p in paradas)

    def _custo_paradas(self, paradas: tuple[ParadaBaia, ...]) -> tuple[int, int]:
        chave = self._chave(paradas)
        res = self._cache.get(chave)
        if res is not None:
            return res
        comp = self.compilada
        if len(paradas) <= EXATO_MAX_BAIA:
            res = _percurso_exato_baia(paradas, comp.arestas, comp.dist_total, comp.dist_rua, comp.entrada, comp.saida)
        else:
            res = _percurso_heuristico_baia(paradas, comp.arestas, comp.dist_total, comp.dist_rua, comp.entrada, comp.saida)
        if res[0] >= INF:
            raise ValueError("não há caminho válido da entrada até a saída passando pelas paradas do pedido")
        self._cache[chave] = res
        return res

    def roteiro_baia(self, paradas: tuple[ParadaBaia, ...]) -> tuple[tuple[int, str, int, int], ...]:
        chave = self._chave(paradas)
        if chave not in self._cache_roteiro:
            comp = self.compilada
            resolver = _percurso_exato_baia if len(paradas) <= EXATO_MAX_BAIA else _percurso_heuristico_baia
            total, _, visitas = resolver(
                paradas, comp.arestas, comp.dist_total, comp.dist_rua, comp.entrada, comp.saida, roteiro=True
            )
            if total != self._custo_paradas(paradas)[0]:
                raise ValueError("o roteiro e o custo do resolvedor divergem")
            self._cache_roteiro[chave] = visitas
        return self._cache_roteiro[chave]

    def percurso(self, arranjo, offsets: list[int] | None = None) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        av = self.avaliador
        arr = np.asarray(arranjo, dtype=np.int64).tolist()
        offs = self.offsets_padrao(arr) if offsets is None else offsets
        e_por_lg = [int(self._aresta_idx_rua[r]) for r in arr]

        vertical = np.zeros(av.n_pedidos, dtype=np.int64)
        horizontal = np.zeros(av.n_pedidos, dtype=np.int64)
        ativo = self.ativo.copy()
        for p in range(av.n_pedidos):
            por_aresta: dict[int, list[int]] = {}
            for e_idx, y in self._bolsao_por_pedido[p]:
                por_aresta.setdefault(e_idx, []).append(y)
            for lg in self._longarinas_por_pedido[p]:
                por_aresta.setdefault(e_por_lg[lg], []).append(offs[lg])
            if por_aresta:
                ativo[p] = True
                t, r = self._custo_paradas(self._resumir_paradas(por_aresta))
                vertical[p] = r
                horizontal[p] = t - r
        return vertical, horizontal, ativo

    def distancias_mm(self, arranjo, offsets: list[int] | None = None) -> np.ndarray:
        vertical, horizontal, _ = self.percurso(arranjo, offsets)
        return vertical + horizontal + self.custo

    def avaliar(self, arranjo, offsets: list[int] | None = None) -> tuple[float, int]:
        vertical, horizontal, ativo = self.percurso(arranjo, offsets)
        ativos = int(ativo.sum())
        if ativos == 0:
            raise ValueError("nenhum pedido tem SKU alocado no grafo: não há distância a medir")
        total = int((vertical + horizontal + self.custo)[ativo].sum())
        return total / ativos / 1000, ativos

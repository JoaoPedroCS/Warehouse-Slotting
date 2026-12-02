"""O percurso de cada pedido explicado ponto a ponto, para a vitrine.

O roteiro (ordem e sentido das ruas) vem do mesmo resolvedor que dá o custo; os pontos são refeitos aqui,
com um Dijkstra próprio sobre as coordenadas do desenho, e a distância é a soma dos segmentos desenhados.
"""
import hashlib
import heapq
import json
import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from picking import grafo, saida
from picking.rotas import subgrafo

PEDIDOS_NA_AMOSTRA = 30
MIN_SKUS, MAX_SKUS = 3, 8
MIN_ESPECIAIS = 2


@dataclass(frozen=True)
class Parada:
    sku: str
    container: str
    ponto: int          # índice em `pontos`
    lado: str           # odd | even | single: para que lado da rua fica a prateleira
    nivel: int          # andar cosmético (o motor não modela altura)


@dataclass(frozen=True)
class Percurso:
    pontos: list        # [(x, y)] em mm, da entrada à saída
    paradas: list       # [Parada] em ordem de caminhada
    custo_fixo_mm: int
    distancia_mm: int   # soma dos segmentos + custo fixo


def _conferir(resultado):
    doc = resultado.documento
    if any("lengthMm" in e for e in doc["edges"] if e["kind"] != "excursion"):
        raise ValueError("aresta caminhável com lengthMm: o desenho e a medida divergem, a vitrine não desenha")
    nos = {n["id"]: n for n in doc["nodes"]}
    for e in doc["edges"]:
        a, b = nos[e["from"]], nos[e["to"]]
        if a["x"] != b["x"] and a["y"] != b["y"]:
            raise ValueError(f"aresta {e['id']} na diagonal: a vitrine só desenha segmentos alinhados aos eixos")


def _resolver_bolsao(resultado, compilada) -> dict[str, tuple[str, dict | None]]:
    """Mapeia `sku -> (edge_id, container_dict | None)` para itens em áreas auxiliares (`bolsao`)."""
    av = resultado.avaliador
    rota = av.rota
    doc = resultado.documento
    containers = {c["id"]: c for c in doc["containers"]}
    nos = {n["id"]: (n["x"], n["y"]) for n in doc["nodes"]}
    arestas = {e["id"]: e for e in doc["edges"]}
    if doc["route"]["policy"] == "serpentine":
        res = {}
        for item in resultado.alocacao.bolsao:
            acesso = item.acessos[0]
            if arestas.get(acesso, {}).get("kind") == "excursion":
                acesso = arestas[acesso]["host"]
            eid = compilada.porta.get(acesso, acesso)
            cont = containers.get(item.container) if item.container else None
            res[item.sku] = (eid, cont)
        return res

    # shortest (aresta ou baia): escolhe a opção de menor custo de ida+volta, tal como Fixada/FixadaBaia
    res = {}
    dt = compilada.dist_total
    inf = 10**18
    for item in resultado.alocacao.bolsao:
        melhor_custo = inf
        melhor_eid = None
        for acesso in item.acessos:
            e_idx, exc_bits = rota.resolver_opcao(acesso, compilada)
            a = compilada.arestas[e_idx]
            c_exc = sum(c for k, c in enumerate(rota.custo_excursao) if exc_bits >> k & 1)
            c_dir = dt[compilada.entrada][a.u] + a.comprimento + dt[a.v][compilada.saida]
            if a.bidirecional:
                c_rev = dt[compilada.entrada][a.v] + a.comprimento + dt[a.u][compilada.saida]
                c_ar = min(c_dir, c_rev)
            else:
                c_ar = c_dir
            if c_ar + c_exc < melhor_custo:
                melhor_custo = c_ar + c_exc
                melhor_eid = a.id
        if melhor_eid is not None:
            # Se a edge existir em doc["edges"], garante orientação pelas coordenadas
            e = arestas[melhor_eid]
            assert e["from"] in nos and e["to"] in nos
            cont = containers.get(item.container) if item.container else None
            res[item.sku] = (melhor_eid, cont)
    return res


class Contexto:
    """Tudo o que é igual para os pedidos de um mesmo arranjo."""

    def __init__(self, resultado, arranjo, candidata=None):
        _conferir(resultado)
        self.resultado = resultado
        self.arranjo = np.asarray(arranjo)
        av = resultado.avaliador
        self.fixada = av.fixar(resultado.busca.final if candidata is None else candidata)
        comp = self.fixada.compilada
        doc = resultado.documento
        self.politica = doc["route"]["policy"]
        self.eh_baia = isinstance(self.fixada, subgrafo.FixadaBaia)
        self.nos = {n["id"]: (n["x"], n["y"]) for n in doc["nodes"]}
        self.arestas = {e["id"]: e for e in doc["edges"]}
        self.tipos = {t["id"]: t for t in doc["containerTypes"]}
        self.caminhaveis = getattr(comp, "arestas", ())
        self.entrada, self.saida = doc["route"]["entry"], doc["route"]["exit"]
        self._adj = {nid: [] for nid in self.nos}
        for e in doc["edges"]:
            if e["kind"] == "excursion":
                continue
            self._adj[e["from"]].append((e["to"], e["id"]))
            if e["direction"] == "both":
                self._adj[e["to"]].append((e["from"], e["id"]))
        self._caminhos = {}
        # SKU -> (longarina, vaga, indice): os mesmos endereços que saem em enderecamento.csv
        self.endereco = {}
        for longarina, _, vaga in saida.vagas_ocupadas(resultado, comp, self.arranjo):
            for i, sku in enumerate(longarina.skus):
                self.endereco[sku] = (longarina, vaga, i)
        self.rua_da_longarina = {id(longarina): rua for longarina, rua, _ in
                                 saida.vagas_ocupadas(resultado, comp, self.arranjo)}
        self.ind_longarina = {id(lg): i for i, lg in enumerate(resultado.alocacao.longarinas)}
        self.bolsao_endereco = _resolver_bolsao(resultado, comp)
        self.por_pedido = np.searchsorted(av.linhas_pedido, np.arange(av.n_pedidos + 1))
        self.offsets_baia = self.fixada.offsets_padrao(self.arranjo) if self.eh_baia else None

    # -- caminhos mínimos sobre as coordenadas (Dijkstra próprio, com predecessores)
    def _comprimento(self, e):
        (xa, ya), (xb, yb) = self.nos[e["from"]], self.nos[e["to"]]
        return abs(xa - xb) + abs(ya - yb)

    def caminho(self, origem, destino, usadas=()):
        """Arestas do menor caminho de `origem` a `destino`, como lista de (nó, aresta que chega nele).
        No empate de distância, anda menos em rua (`aisle`), como no motor; no empate seguinte, entra em menos
        ruas fora do pedido (o robô passa por uma rua que vai percorrer de qualquer jeito, não por uma vazia)."""
        custo, anterior, fila = {origem: (0, 0, 0)}, {}, [(0, 0, 0, origem)]
        while fila:
            *atual, u = heapq.heappop(fila)
            if tuple(atual) > custo[u]:
                continue
            for v, eid in self._adj[u]:
                e = self.arestas[eid]
                c = self._comprimento(e)
                rua = e["kind"] == "aisle"
                novo = (atual[0] + c, atual[1] + (c if rua else 0), atual[2] + (rua and eid not in usadas))
                if novo < custo.get(v, (float("inf"), 0, 0)):
                    custo[v], anterior[v] = novo, (u, eid)
                    heapq.heappush(fila, (*novo, v))
        rota, no = [], destino
        while no != origem:
            rota.append((no, anterior[no][1]))
            no = anterior[no][0]
        return rota[::-1]

    def _centro(self, vaga):
        tipo = self.tipos[vaga["type"]]
        comp, prof = tipo["lengthMm"], tipo["depthMm"]
        largura, altura = (prof, comp) if vaga["rotation"] % 180 else (comp, prof)
        return vaga["x"] + largura // 2, vaga["y"] + altura // 2

    def percurso(self, pedido):
        av, fixada = self.resultado.avaliador, self.fixada
        rota = av.rota
        skus = [av.skus[i] for i in av.linhas_sku[self.por_pedido[pedido]:self.por_pedido[pedido + 1]]]
        custo_fixo = int(fixada.custo[pedido])
        coletas = [(sku, *self.endereco[sku]) for sku in skus if sku in self.endereco]
        bolsao_coletas = [(sku, *self.bolsao_endereco[sku]) for sku in skus if sku in self.bolsao_endereco]
        pontos, paradas = [], []

        def somar(ponto):
            if not pontos or pontos[-1] != ponto:
                pontos.append(ponto)
            return len(pontos) - 1

        def ir_para(no, usadas=()):
            for n, _ in self.caminho(atual[0], no, usadas):
                somar(self.nos[n])
            atual[0] = no

        def registrar_bolsao(itens_lista, eid_atual, no_ref, dir_x, dir_y):
            vertical_e = dir_x == 0
            eixo = 1 if vertical_e else 0
            sinal = (1 if dir_y > 0 else -1) if vertical_e else (1 if dir_x > 0 else -1)
            for item_b in sorted(itens_lista, key=lambda it: sinal * self._centro(it[2])[eixo] if it[2] is not None else 0):
                sku_b, _, vaga_b = item_b
                if vaga_b is None:
                    continue
                cx, cy = self._centro(vaga_b)
                ponto = (self.nos[no_ref][0], cy) if vertical_e else (cx, self.nos[no_ref][1])
                cl_b = self.resultado.skus.classe[sku_b]
                bins = self.tipos[vaga_b["type"]]["capacity"].get(cl_b, {"bins": 1})["bins"]
                paradas.append(Parada(sku_b, vaga_b["id"], somar(ponto), vaga_b.get("side", "single"), 0 % max(1, bins)))

        if not coletas and not bolsao_coletas:
            return Percurso([], [], custo_fixo, custo_fixo)

        atual = [self.entrada]
        somar(self.nos[self.entrada])

        if self.politica == "serpentine":
            mascara = 0
            b_alc = 0
            por_rua_itens: dict[int, list] = {}
            por_aresta_bolsao: dict[str, list] = {}
            for sku, longarina, vaga, i in coletas:
                r = self.rua_da_longarina[id(longarina)]
                mascara |= 1 << (r - 1)
                por_rua_itens.setdefault(r, []).append((sku, longarina, vaga, i))
            for sku_b, eid_b, cont_b in bolsao_coletas:
                b_bit, b_a, _ = rota.toque(eid_b, fixada.compilada)
                mascara |= b_bit
                b_alc = max(b_alc, b_a)
                if eid_b in rota._rua:
                    por_aresta_bolsao.setdefault(eid_b, []).append((sku_b, eid_b, cont_b))
                else:
                    por_aresta_bolsao.setdefault(eid_b, []).append((sku_b, eid_b, cont_b))

            pass_arr, r_fim_arr = rota.passagens_e_fim(np.array([mascara], dtype=np.int64))
            _, r_fim = int(pass_arr[0]), int(r_fim_arr[0])
            alcance = max(r_fim, b_alc)
            if alcance == 0:
                return Percurso([], [], custo_fixo, custo_fixo)

            tocadas = [k for k in range(1, rota.n + 1) if (mascara >> (k - 1)) & 1]
            ruas_seq: list[int] = []
            ant = 0
            for r in tocadas:
                if (r - ant - 1) % 2 == 1:
                    ruas_seq.append(ant + 1)
                ruas_seq.append(r)
                ant = r
            if r_fim > (tocadas[-1] if tocadas else 0):
                ruas_seq.append(r_fim)

            usadas = {rota.ruas[r - 1] for r in ruas_seq}
            no_fundo = False
            for r in ruas_seq:
                dest_ent = rota.fundo[r] if no_fundo else rota.frente[r]
                dest_sai = rota.frente[r] if no_fundo else rota.fundo[r]
                ir_para(dest_ent, usadas)
                (xi, yi), (xf, yf) = self.nos[dest_ent], self.nos[dest_sai]
                vertical = xi == xf
                eixo = 1 if vertical else 0
                sinal = 1 if (yf - yi if vertical else xf - xi) > 0 else -1
                mistas = []
                for sku, longarina, vaga, i in por_rua_itens.get(r, []):
                    bins = self.tipos[vaga["type"]]["capacity"][longarina.classe]["bins"]
                    mistas.append((sinal * self._centro(vaga)[eixo], sku, vaga, i % bins))
                for sku_b, _, vaga_b in por_aresta_bolsao.get(rota.ruas[r - 1], []):
                    if vaga_b is not None:
                        cl_b = self.resultado.skus.classe[sku_b]
                        bins = self.tipos[vaga_b["type"]]["capacity"].get(cl_b, {"bins": 1})["bins"]
                        mistas.append((sinal * self._centro(vaga_b)[eixo], sku_b, vaga_b, 0 % max(1, bins)))
                for _, sku_m, vaga_m, nivel_m in sorted(mistas, key=lambda t: t[0]):
                    cx, cy = self._centro(vaga_m)
                    ponto = (xi, cy) if vertical else (cx, yi)
                    paradas.append(Parada(sku_m, vaga_m["id"], somar(ponto), vaga_m.get("side", "single"), nivel_m))
                somar(self.nos[dest_sai])
                atual[0] = dest_sai
                no_fundo = not no_fundo

            if alcance > r_fim:
                if no_fundo and r_fim > 0:
                    ir_para(rota.frente[r_fim], usadas | {rota.ruas[r_fim - 1]})
                    no_fundo = False
                for trav_eid, itens_b in por_aresta_bolsao.items():
                    if trav_eid not in rota._rua:
                        e_tr = self.arestas[trav_eid]
                        ir_para(e_tr["from"], usadas)
                        dx = self.nos[e_tr["to"]][0] - self.nos[e_tr["from"]][0]
                        dy = self.nos[e_tr["to"]][1] - self.nos[e_tr["from"]][1]
                        registrar_bolsao(itens_b, trav_eid, e_tr["from"], dx, dy)
                        somar(self.nos[e_tr["to"]])
                        atual[0] = e_tr["to"]
                ir_para(rota.frente[alcance], usadas)

            ir_para(self.saida, usadas)
            total = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(pontos, pontos[1:], strict=False))
            return Percurso(pontos, paradas, custo_fixo, total + custo_fixo)

        if self.eh_baia:
            assert self.offsets_baia is not None
            por_aresta_offs: dict[int, list[int]] = {}
            por_aresta_itens: dict[int, list[tuple[int, str, dict, str, int]]] = {}
            comp = fixada.compilada
            for sku, longarina, vaga, i in coletas:
                lg_idx = self.ind_longarina[id(longarina)]
                e_idx = int(fixada._aresta_idx_rua[self.rua_da_longarina[id(longarina)]])
                off = self.offsets_baia[lg_idx]
                por_aresta_offs.setdefault(e_idx, []).append(off)
                bins = self.tipos[vaga["type"]]["capacity"][longarina.classe]["bins"]
                por_aresta_itens.setdefault(e_idx, []).append((off, sku, vaga, vaga["side"], i % bins))
            for sku_b, eid_b, cont_b in bolsao_coletas:
                e_idx = comp.indice_aresta[eid_b]
                off = (
                    rota.offset_container(cont_b, eid_b, comp)
                    if cont_b is not None
                    else comp.arestas[e_idx].comprimento // 2
                )
                por_aresta_offs.setdefault(e_idx, []).append(off)
                if cont_b is not None:
                    cl_b = self.resultado.skus.classe[sku_b]
                    bins = self.tipos[cont_b["type"]]["capacity"].get(cl_b, {"bins": 1})["bins"]
                    por_aresta_itens.setdefault(e_idx, []).append((off, sku_b, cont_b, cont_b.get("side", "single"), 0 % max(1, bins)))

            if not por_aresta_offs:
                return Percurso([], [], custo_fixo, custo_fixo)

            paradas_av = fixada._resumir_paradas(por_aresta_offs)
            usadas = {comp.arestas[p.aresta_idx].id for p in paradas_av}
            for e_idx, modo, y_a, y_b in fixada.roteiro_baia(paradas_av):
                e = self.arestas[comp.arestas[e_idx].id]
                u_id, v_id = e["from"], e["to"]
                (xu, yu), (xv, yv) = self.nos[u_id], self.nos[v_id]
                vertical = xu == xv
                sx = 0 if vertical else (1 if xv > xu else -1)
                sy = (1 if yv > yu else -1) if vertical else 0

                def _pt_off(off_mm: int) -> tuple[int, int]:
                    return (xu + sx * off_mm, yu + sy * off_mm)

                itens_e = por_aresta_itens.get(e_idx, [])
                if modo == "direto":
                    ir_para(u_id, usadas)
                    for off, sku_i, vaga_i, lado_i, nivel_i in sorted(itens_e, key=lambda t: t[0]):
                        cx, cy = self._centro(vaga_i)
                        pt = (xu, cy) if vertical else (cx, yu)
                        paradas.append(Parada(sku_i, vaga_i["id"], somar(pt), lado_i, nivel_i))
                    somar(self.nos[v_id])
                    atual[0] = v_id
                elif modo == "reverso":
                    ir_para(v_id, usadas)
                    for off, sku_i, vaga_i, lado_i, nivel_i in sorted(itens_e, key=lambda t: -t[0]):
                        cx, cy = self._centro(vaga_i)
                        pt = (xv, cy) if vertical else (cx, yv)
                        paradas.append(Parada(sku_i, vaga_i["id"], somar(pt), lado_i, nivel_i))
                    somar(self.nos[u_id])
                    atual[0] = u_id
                elif modo == "volta_u":
                    ir_para(u_id, usadas)
                    sub_itens = [it for it in itens_e if it[0] <= y_b]
                    for off, sku_i, vaga_i, lado_i, nivel_i in sorted(sub_itens, key=lambda t: t[0]):
                        cx, cy = self._centro(vaga_i)
                        pt = (xu, cy) if vertical else (cx, yu)
                        paradas.append(Parada(sku_i, vaga_i["id"], somar(pt), lado_i, nivel_i))
                    somar(_pt_off(y_b))
                    somar(self.nos[u_id])
                    atual[0] = u_id
                else:  # volta_v
                    ir_para(v_id, usadas)
                    sub_itens = [it for it in itens_e if it[0] >= y_a]
                    for off, sku_i, vaga_i, lado_i, nivel_i in sorted(sub_itens, key=lambda t: -t[0]):
                        cx, cy = self._centro(vaga_i)
                        pt = (xv, cy) if vertical else (cx, yv)
                        paradas.append(Parada(sku_i, vaga_i["id"], somar(pt), lado_i, nivel_i))
                    somar(_pt_off(y_a))
                    somar(self.nos[v_id])
                    atual[0] = v_id

            ir_para(self.saida, usadas)
            total = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(pontos, pontos[1:], strict=False))
            return Percurso(pontos, paradas, custo_fixo, total + custo_fixo)

        # shortest + parada="aresta"
        paradas_set: set[int] = set()
        por_aresta: dict[int, list[tuple[str, dict | None, str, int]]] = {}
        for sku, longarina, vaga, i in coletas:
            idx = fixada.compilada.indice_aresta[fixada.compilada.porta.get(vaga["access"][0]["edge"],
                                                                            vaga["access"][0]["edge"])]
            paradas_set.add(idx)
            bins = self.tipos[vaga["type"]]["capacity"][longarina.classe]["bins"]
            por_aresta.setdefault(idx, []).append((sku, vaga, vaga["side"], i % bins))
        for sku_b, eid_b, cont_b in bolsao_coletas:
            idx = fixada.compilada.indice_aresta[eid_b]
            paradas_set.add(idx)
            if cont_b is not None:
                cl_b = self.resultado.skus.classe[sku_b]
                bins = self.tipos[cont_b["type"]]["capacity"].get(cl_b, {"bins": 1})["bins"]
                por_aresta.setdefault(idx, []).append((sku_b, cont_b, cont_b.get("side", "single"), 0 % max(1, bins)))

        if not paradas_set:
            return Percurso([], [], custo_fixo, custo_fixo)

        paradas_av = tuple(sorted(paradas_set))
        usadas = {fixada.compilada.arestas[i].id for i in paradas_av}
        for idx, direto in fixada.roteiro(paradas_av):
            e = self.arestas[fixada.compilada.arestas[idx].id]
            inicio, fim = (e["from"], e["to"]) if direto else (e["to"], e["from"])
            ir_para(inicio, usadas)
            (xi, yi), (xf, yf) = self.nos[inicio], self.nos[fim]
            vertical = xi == xf
            eixo = 1 if vertical else 0
            sinal = 1 if (yf - yi if vertical else xf - xi) > 0 else -1
            for sku, vaga, lado, nivel in sorted(
                por_aresta.get(idx, []),
                key=lambda t: sinal * self._centro(t[1])[eixo] if t[1] is not None else 0,
            ):
                if vaga is None:
                    continue
                cx, cy = self._centro(vaga)
                ponto = (xi, cy) if vertical else (cx, yi)
                paradas.append(Parada(sku, vaga["id"], somar(ponto), lado, nivel))
            somar(self.nos[fim])
            atual[0] = fim
        ir_para(self.saida, usadas)
        total = sum(abs(a[0] - b[0]) + abs(a[1] - b[1]) for a, b in zip(pontos, pontos[1:], strict=False))
        return Percurso(pontos, paradas, custo_fixo, total + custo_fixo)


def percurso(resultado, arranjo, pedido, candidata=None):
    return Contexto(resultado, arranjo, candidata).percurso(pedido)


def amostra(resultado, n=PEDIDOS_NA_AMOSTRA, semente=1):
    """Pedidos de 3 a 8 SKUs, todos alocados, com ao menos 2 que tocam a zona de custo fixo."""
    av, aloc = resultado.avaliador, resultado.alocacao
    fixos = {s for lista in aloc.fixos.values() for s in lista}
    no_grafo = {s for lg in aloc.longarinas for s in lg.skus}
    ordem = np.searchsorted(av.linhas_pedido, np.arange(av.n_pedidos + 1))
    candidatos, especiais = [], []
    for p in range(av.n_pedidos):
        skus = [av.skus[i] for i in av.linhas_sku[ordem[p]:ordem[p + 1]]]
        if MIN_SKUS <= len(skus) <= MAX_SKUS and all(s in no_grafo or s in fixos for s in skus) \
                and any(s in no_grafo for s in skus):
            candidatos.append(p)
            if any(s in fixos for s in skus):
                especiais.append(p)
    sorteio = random.Random(semente)
    escolhidos = sorteio.sample(candidatos, n)
    faltam = MIN_ESPECIAIS - sum(p in especiais for p in escolhidos)
    if faltam > 0:
        extras = [p for p in sorteio.sample(especiais, len(especiais)) if p not in escolhidos][:faltam]
        trocar = [i for i in range(len(escolhidos) - 1, -1, -1) if escolhidos[i] not in especiais][:faltam]
        for i, p in zip(trocar, extras, strict=False):
            escolhidos[i] = p
    return escolhidos


def _paradas(percurso_):
    return [{"container": p.container, "lado": p.lado, "nivel": p.nivel, "ponto": p.ponto, "sku": p.sku}
            for p in percurso_.paradas]


def _json_percurso(p):
    return {"custo_fixo_mm": p.custo_fixo_mm, "distancia_mm": p.distancia_mm, "paradas": _paradas(p),
            "pontos": [list(pt) for pt in p.pontos]}


def _resumo_containers(resultado, compilada, arranjo, tipos: dict) -> dict:
    containers = {}
    ocupados = {vaga["id"]: longarina for longarina, _, vaga in
                saida.vagas_ocupadas(resultado, compilada, arranjo)}
    for c, _ in resultado.avaliador.rota.longarinas:
        longarina = ocupados.get(c["id"])
        if longarina is None:
            containers[c["id"]] = {"classe": None, "penetracao": 0, "posicoes": 0, "skus": [], "usadas": 0}
            continue
        cap = tipos[c["type"]]["capacity"][longarina.classe]
        containers[c["id"]] = {
            "classe": longarina.classe, "penetracao": longarina.penetracao, "posicoes": cap["bins"] * cap["binSize"],
            "skus": list(longarina.skus), "usadas": sum(resultado.skus.footprint[s] for s in longarina.skus)}
    return containers


def montar(resultado, n_pedidos=PEDIDOS_NA_AMOSTRA, semente=1):
    busca, alocacao = resultado.busca, resultado.alocacao
    final = Contexto(resultado, busca.arranjo)
    ingenuo = Contexto(resultado, busca.arranjo_ingenuo, busca.ingenua)
    tipos = {t["id"]: t for t in resultado.documento["containerTypes"]}
    pedidos = []
    av = resultado.avaliador
    fixos = {s for lista in alocacao.fixos.values() for s in lista}
    for p in amostra(resultado, n_pedidos, semente):
        skus = [av.skus[i] for i in av.linhas_sku[final.por_pedido[p]:final.por_pedido[p + 1]]]
        pedidos.append({"especiais": [s for s in skus if s in fixos], "final": _json_percurso(final.percurso(p)),
                        "ingenuo": _json_percurso(ingenuo.percurso(p)), "pedido": p})
    containers = _resumo_containers(resultado, final.fixada.compilada, busca.arranjo, tipos)
    containers_ingenuo = _resumo_containers(resultado, ingenuo.fixada.compilada, busca.arranjo_ingenuo, tipos)
    documento = resultado.documento
    return {
        "versao": 1,
        "layout": {"nome": documento["meta"]["name"],
                   "sha256": hashlib.sha256(grafo.canonico(documento).encode("utf-8")).hexdigest()},
        "distancias_m": {"final": busca.distancia_final, "ingenuo": busca.distancia_ingenua},
        "meta": {
            "amostra_pedidos": len(pedidos),
            "modelo": resultado.modelo,
            "parada": resultado.parada,
            "politica": documento["route"]["policy"],
            "total_pedidos": busca.pedidos_ativos,
        },
        "containers": containers,
        "containers_ingenuo": containers_ingenuo,
        "pedidos": pedidos,
    }


def texto(resultado, n_pedidos=PEDIDOS_NA_AMOSTRA, semente=1):
    return json.dumps(montar(resultado, n_pedidos, semente), ensure_ascii=False, indent=1, sort_keys=True,
                      allow_nan=False) + "\n"


def gravar(resultado, caminho, n_pedidos=PEDIDOS_NA_AMOSTRA, semente=1):
    Path(caminho).write_text(texto(resultado, n_pedidos, semente), encoding="utf-8", newline="\n")

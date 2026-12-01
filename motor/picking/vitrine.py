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
    if doc["route"]["policy"] != "shortest":
        raise ValueError("a vitrine só exporta layouts com a política shortest")
    if any("lengthMm" in e for e in doc["edges"] if e["kind"] != "excursion"):
        raise ValueError("aresta caminhável com lengthMm: o desenho e a medida divergem, a vitrine não desenha")
    if doc.get("placement") or any(e["kind"] == "excursion" for e in doc["edges"]) or resultado.alocacao.bolsao:
        raise ValueError("a vitrine exporta só layouts de estantes, sem posições candidatas, excursões ou áreas auxiliares")
    nos = {n["id"]: n for n in doc["nodes"]}
    for e in doc["edges"]:
        a, b = nos[e["from"]], nos[e["to"]]
        if a["x"] != b["x"] and a["y"] != b["y"]:
            raise ValueError(f"aresta {e['id']} na diagonal: a vitrine só desenha segmentos alinhados aos eixos")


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
        self.nos = {n["id"]: (n["x"], n["y"]) for n in doc["nodes"]}
        self.arestas = {e["id"]: e for e in doc["edges"]}
        self.tipos = {t["id"]: t for t in doc["containerTypes"]}
        self.caminhaveis = comp.arestas
        self.entrada, self.saida = doc["route"]["entry"], doc["route"]["exit"]
        self._adj = {nid: [] for nid in self.nos}
        for e in doc["edges"]:
            self._adj[e["from"]].append((e["to"], e["id"]))
            if e["direction"] == "both":
                self._adj[e["to"]].append((e["from"], e["id"]))
        self._caminhos = {}
        # SKU -> (longarina, vaga): os mesmos endereços que saem em enderecamento.csv
        self.endereco = {}
        for longarina, _, vaga in saida.vagas_ocupadas(resultado, comp, self.arranjo):
            for i, sku in enumerate(longarina.skus):
                self.endereco[sku] = (longarina, vaga, i)
        self.rua_da_longarina = {id(longarina): rua for longarina, rua, _ in
                                 saida.vagas_ocupadas(resultado, comp, self.arranjo)}
        self.ind_longarina = {id(lg): i for i, lg in enumerate(resultado.alocacao.longarinas)}
        self.por_pedido = np.searchsorted(av.linhas_pedido, np.arange(av.n_pedidos + 1))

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
        skus = [av.skus[i] for i in av.linhas_sku[self.por_pedido[pedido]:self.por_pedido[pedido + 1]]]
        custo_fixo = int(sum(f["costMm"] for f in av.rota.custos_fixos if fixada.fixos[f["id"]][pedido]))
        coletas = [(sku, *self.endereco[sku]) for sku in skus if sku in self.endereco]
        pontos, paradas = [], []

        def somar(ponto):
            if not pontos or pontos[-1] != ponto:
                pontos.append(ponto)
            return len(pontos) - 1

        def ir_para(no):
            for n, eid in self.caminho(atual[0], no, usadas):
                somar(self.nos[n])
            atual[0] = no

        if not coletas:
            return Percurso([], [], custo_fixo, custo_fixo)
        # as paradas na ordem que o avaliador usa (a das ruas), para o roteiro sair do mesmo cálculo do custo
        ruas = {self.rua_da_longarina[id(longarina)] for _, longarina, _, _ in coletas}
        if fixada._usa_mascara:
            bits = sorted(int(fixada._rua_para_bit[r]) for r in ruas)
            paradas_av = tuple(fixada._arestas_por_bit[b] for b in bits)
        else:
            paradas_av = tuple(sorted(int(fixada._arestas_por_bit[int(fixada._rua_para_bit[r])]) for r in ruas))
        por_aresta = {}
        for sku, longarina, vaga, i in coletas:
            idx = fixada.compilada.indice_aresta[fixada.compilada.porta.get(vaga["access"][0]["edge"],
                                                                            vaga["access"][0]["edge"])]
            por_aresta.setdefault(idx, []).append((sku, longarina, vaga, i))
        # as ruas do pedido não contam como "novas": o robô passa por elas de qualquer jeito
        atual, usadas = [self.entrada], {fixada.compilada.arestas[i].id for i in paradas_av}
        somar(self.nos[self.entrada])
        for idx, direto in fixada.roteiro(paradas_av):
            e = self.arestas[fixada.compilada.arestas[idx].id]
            inicio, fim = (e["from"], e["to"]) if direto else (e["to"], e["from"])
            ir_para(inicio)
            (xi, yi), (xf, yf) = self.nos[inicio], self.nos[fim]
            vertical = xi == xf
            eixo = 1 if vertical else 0
            sinal = 1 if (yf - yi if vertical else xf - xi) > 0 else -1
            for sku, longarina, vaga, i in sorted(por_aresta[idx], key=lambda t: sinal * self._centro(t[2])[eixo]):
                cx, cy = self._centro(vaga)
                ponto = (xi, cy) if vertical else (cx, yi)
                bins = self.tipos[vaga["type"]]["capacity"][longarina.classe]["bins"]
                paradas.append(Parada(sku, vaga["id"], somar(ponto), vaga["side"], i % bins))
            somar(self.nos[fim])
            atual[0] = fim
        ir_para(self.saida)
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
    containers = {}
    ocupados = {vaga["id"]: longarina for longarina, _, vaga in
                saida.vagas_ocupadas(resultado, final.fixada.compilada, busca.arranjo)}
    for c, _ in resultado.avaliador.rota.longarinas:
        longarina = ocupados.get(c["id"])
        if longarina is None:
            containers[c["id"]] = {"classe": None, "penetracao": 0, "posicoes": 0, "skus": [], "usadas": 0}
            continue
        cap = tipos[c["type"]]["capacity"][longarina.classe]
        containers[c["id"]] = {
            "classe": longarina.classe, "penetracao": longarina.penetracao, "posicoes": cap["bins"] * cap["binSize"],
            "skus": list(longarina.skus), "usadas": sum(resultado.skus.footprint[s] for s in longarina.skus)}
    documento = resultado.documento
    return {
        "versao": 1,
        "layout": {"nome": documento["meta"]["name"],
                   "sha256": hashlib.sha256(grafo.canonico(documento).encode("utf-8")).hexdigest()},
        "distancias_m": {"final": busca.distancia_final, "ingenuo": busca.distancia_ingenua},
        "containers": containers,
        "pedidos": pedidos,
    }


def texto(resultado, n_pedidos=PEDIDOS_NA_AMOSTRA, semente=1):
    return json.dumps(montar(resultado, n_pedidos, semente), ensure_ascii=False, indent=1, sort_keys=True,
                      allow_nan=False) + "\n"


def gravar(resultado, caminho, n_pedidos=PEDIDOS_NA_AMOSTRA, semente=1):
    Path(caminho).write_text(texto(resultado, n_pedidos, semente), encoding="utf-8", newline="\n")

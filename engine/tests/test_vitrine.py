"""A vitrine: o percurso de cada pedido, refeito ponto a ponto, fecha em mm com o motor."""
import copy
import csv
import io

import numpy as np
import pytest

from picking import dados, grafo, motor, saida, vitrine
from tests.conftest import RAIZ_PROJETO

LAYOUT = RAIZ_PROJETO / "warehouses" / "default" / "layouts" / "aisles"
VERSIONADO = LAYOUT / "vitrine.json"


@pytest.fixture(scope="session")
def resultado():
    skus = dados.ler_skus(RAIZ_PROJETO / "warehouses" / "default" / "skus.csv")
    pedidos = dados.ler_pedidos([RAIZ_PROJETO / "synthetic" / "orders" / "default.csv"], skus)
    return motor.simular(grafo.carregar(LAYOUT / "layout.json"), skus, pedidos, iteracoes=500, semente=1)


@pytest.fixture(scope="session")
def contextos(resultado):
    b = resultado.busca
    return {"final": vitrine.Contexto(resultado, b.arranjo),
            "ingenuo": vitrine.Contexto(resultado, b.arranjo_ingenuo, b.ingenua)}


def _custo_do_roteiro(fixada, roteiro):
    comp, dt = fixada.compilada, fixada.compilada.dist_total
    atual, total = comp.entrada, 0
    for idx, direto in roteiro:
        a = comp.arestas[idx]
        inicio, fim = (a.u, a.v) if direto else (a.v, a.u)
        total += dt[atual][inicio] + a.comprimento
        atual = fim
    return total + dt[atual][comp.saida]


def test_roteiro_tem_o_custo_do_resolvedor(resultado, contextos):
    b = resultado.busca
    for nome, arranjo in (("final", b.arranjo), ("ingenuo", b.arranjo_ingenuo)):
        fixada = contextos[nome].fixada
        fixada.distancias_mm(arranjo)               # enche o cache com as paradas de todos os pedidos
        conjuntos = [p for p in fixada._cache if p]
        assert len(conjuntos) > 50
        for paradas in conjuntos:
            roteiro = fixada.roteiro(paradas)
            assert sorted(i for i, _ in roteiro) == sorted(paradas)
            assert _custo_do_roteiro(fixada, roteiro) == fixada._cache[paradas][0], paradas


def test_roteiro_heuristico_tem_o_custo_do_resolvedor(resultado, contextos):
    """Mais de 10 paradas (vizinho mais próximo + 2-opt): o roteiro também fecha com o custo."""
    fixada = contextos["final"].fixada
    comp = fixada.compilada
    paradas = tuple(range(len(comp.arestas) - 1, len(comp.arestas) - 1 - 12, -1))
    roteiro = fixada.roteiro(paradas)
    assert sorted(i for i, _ in roteiro) == sorted(paradas)
    assert _custo_do_roteiro(fixada, roteiro) == fixada._custo_paradas(paradas)[0]


@pytest.mark.parametrize("nome", ["final", "ingenuo"])
def test_percurso_bate_com_motor_em_todos_os_pedidos(resultado, contextos, nome):
    ctx = contextos[nome]
    arranjo = resultado.busca.arranjo if nome == "final" else resultado.busca.arranjo_ingenuo
    esperado = ctx.fixada.distancias_mm(arranjo)
    assert len(esperado) == 20000
    obtido = np.array([ctx.percurso(p).distancia_mm for p in range(20000)])
    assert np.array_equal(obtido, esperado)


def _dentro_de_uma_aresta(a, b, segmentos):
    (x0, y0), (x1, y1) = sorted([a, b])
    for (sx0, sy0), (sx1, sy1) in segmentos:
        vertical = sx0 == sx1 == x0 == x1 and sy0 <= y0 and y1 <= sy1
        horizontal = sy0 == sy1 == y0 == y1 and sx0 <= x0 and x1 <= sx1
        if vertical or horizontal:
            return True
    return False


@pytest.mark.parametrize("nome", ["final", "ingenuo"])
def test_percurso_anda_so_sobre_arestas(resultado, contextos, nome):
    ctx = contextos[nome]
    doc = resultado.documento
    nos = {n["id"]: (n["x"], n["y"]) for n in doc["nodes"]}
    segmentos = [tuple(sorted([nos[e["from"]], nos[e["to"]]])) for e in doc["edges"]]
    for p in range(0, 20000, 7):
        pontos = ctx.percurso(p).pontos
        if not pontos:                                   # só custo fixo: não anda pelo grafo
            continue
        assert pontos[0] == nos[doc["route"]["entry"]] and pontos[-1] == nos[doc["route"]["exit"]]
        for a, b in zip(pontos, pontos[1:], strict=False):
            assert a != b and (a[0] == b[0] or a[1] == b[1]), (p, a, b)
            assert _dentro_de_uma_aresta(a, b, segmentos), (p, a, b)


def test_paradas_sao_os_enderecos(resultado, contextos):
    b = resultado.busca
    for nome, arranjo, candidata in (("final", b.arranjo, b.final), ("ingenuo", b.arranjo_ingenuo, b.ingenua)):
        compilada = resultado.avaliador.rota.compilar(candidata)
        linhas = saida.texto_csv(list(saida._em_longarinas(resultado, compilada, arranjo)))
        container = {r["sku"]: r["container"] for r in csv.DictReader(io.StringIO(linhas))}
        if nome == "final":
            csv_final = {row["sku"]: row["container"] for row in saida.enderecamento(resultado) if row["destino"] == "longarina"}
            assert container == csv_final
        for p in vitrine.amostra(resultado):
            percurso = contextos[nome].percurso(p)
            assert percurso.paradas
            assert [x.ponto for x in percurso.paradas] == sorted(x.ponto for x in percurso.paradas)
            for parada in percurso.paradas:
                assert container[parada.sku] == parada.container
                assert parada.lado in ("odd", "even") and 0 <= parada.nivel < 4


def test_amostra_e_deterministica_e_cumpre_o_plano(resultado):
    a = vitrine.amostra(resultado)
    assert a == vitrine.amostra(resultado) and len(set(a)) == 30
    av, aloc = resultado.avaliador, resultado.alocacao
    fixos = {s for lista in aloc.fixos.values() for s in lista}
    ordem = np.searchsorted(av.linhas_pedido, np.arange(av.n_pedidos + 1))
    especiais = 0
    for p in a:
        skus = [av.skus[i] for i in av.linhas_sku[ordem[p]:ordem[p + 1]]]
        assert 3 <= len(skus) <= 8
        assert not {s for s, _, _ in aloc.sobra} & set(skus)
        especiais += any(s in fixos for s in skus)
    assert especiais >= 2


def test_so_entra_nas_ruas_necessarias(resultado, contextos):
    """Em corredores o fundo é ligado por BF, então nenhuma rua serve de atalho: só as ruas com coleta são
    percorridas na vertical."""
    for nome in ("final", "ingenuo"):
        for p in vitrine.amostra(resultado):
            percurso = contextos[nome].percurso(p)
            pontos = percurso.pontos
            atravessadas = {a[0] for a, b in zip(pontos, pontos[1:], strict=False)
                            if a[0] == b[0]}
            com_coleta = {pontos[q.ponto][0] for q in percurso.paradas}
            assert atravessadas == com_coleta


def test_casos_a_mao_da_16_3(resultado, contextos):
    ctx = contextos["final"]
    nos = {n["id"]: (n["x"], n["y"]) for n in resultado.documento["nodes"]}

    def com(*ruas):
        """Pontos do percurso de um pedido com coleta nas ruas dadas (pelo roteiro do resolvedor)."""
        fixada = ctx.fixada
        paradas = tuple(fixada._arestas_por_bit[int(fixada._rua_para_bit[r])] for r in ruas)
        pontos = [nos["H00"]]
        usadas = {fixada.compilada.arestas[i].id for i in paradas}
        for idx, direto in fixada.roteiro(paradas):
            e = ctx.arestas[fixada.compilada.arestas[idx].id]
            a, b = (e["from"], e["to"]) if direto else (e["to"], e["from"])
            for n in [n for n, _ in ctx.caminho(ctx_no(pontos[-1]), a, usadas)] + [b]:
                if nos[n] != pontos[-1]:
                    pontos.append(nos[n])
        for n, _ in ctx.caminho(ctx_no(pontos[-1]), "H00", usadas):
            if nos[n] != pontos[-1]:
                pontos.append(nos[n])
        def no_meio_da_reta(i):
            (ax, ay), (px, py), (bx, by) = pontos[i - 1], pontos[i], pontos[i + 1]
            return (px - ax) * (by - py) - (py - ay) * (bx - px) == 0 and (px - ax) * (bx - px) + (py - ay) * (by - py) > 0

        return [p for i, p in enumerate(pontos) if i in (0, len(pontos) - 1) or not no_meio_da_reta(i)]

    def ctx_no(ponto):
        return next(n for n, c in nos.items() if c == ponto)

    assert com(1) == [(0, 0), (5000, 0), (5000, 21900), (5000, 0), (0, 0)]
    ida = [(0, 0), (5000, 0), (5000, 21900), (10000, 21900), (10000, 0), (0, 0)]
    assert com(1, 2) in (ida, ida[::-1])        # as duas voltas custam 63.800 mm: o resolvedor escolhe uma
    assert com(10) == [(0, 0), (50000, 0), (50000, 21900), (50000, 0), (0, 0)]


def test_recusa_comprimento_fixado(resultado):
    doc = copy.deepcopy(resultado.documento)
    for e in doc["edges"]:
        if e["kind"] == "aisle":
            e["lengthMm"] = 21900
    res = motor.simular(doc, resultado.skus, resultado.pedidos, modelo="guloso", semente=1)
    with pytest.raises(ValueError, match="lengthMm"):
        vitrine.montar(res)


def test_suporta_politica_serpentine(resultado):
    doc = copy.deepcopy(resultado.documento)
    doc["route"] = {"policy": "serpentine", "entry": "H00", "exit": "H00",
                    "aisles": [f"A{k:02d}" for k in range(1, 11)],
                    "crossings": [f"X{k:02d}" for k in range(1, 11)], "lastAisleEven": True}
    res = motor.simular(doc, resultado.skus, resultado.pedidos, modelo="guloso", semente=1)
    ctx = vitrine.Contexto(res, res.busca.arranjo)
    esp = ctx.fixada.distancias_mm(res.busca.arranjo)
    obt = np.array([ctx.percurso(p).distancia_mm for p in range(0, 2000, 3)])
    assert np.array_equal(obt, esp[:2000:3])


def test_suporta_parada_baia_e_excursao(resultado):
    res_baia = motor.simular(
        resultado.documento, resultado.skus, resultado.pedidos,
        modelo="guloso", parada="baia", semente=1,
    )
    ctx = vitrine.Contexto(res_baia, res_baia.busca.arranjo)
    esp = ctx.fixada.distancias_mm(res_baia.busca.arranjo)
    obt = np.array([ctx.percurso(p).distancia_mm for p in range(0, 2000, 5)])
    assert np.array_equal(obt, esp[:2000:5])

    v = vitrine.montar(res_baia, n_pedidos=10, semente=1)
    assert v["meta"]["parada"] == "baia" and v["meta"]["modelo"] == "guloso"
    assert len(v["containers_ingenuo"]) == len(v["containers"])

    # Testa área auxiliar / excursão (em corredores com excursão declarada)
    doc_exc = copy.deepcopy(resultado.documento)
    doc_exc["nodes"].append({"id": "AUX0", "x": 0, "y": 5000})
    doc_exc["edges"].append({
        "id": "EX_AUX", "kind": "excursion", "from": "H00", "to": "AUX0",
        "direction": "both", "host": "X01", "lengthMm": 5000,
    })
    res_exc = motor.simular(doc_exc, resultado.skus, resultado.pedidos, modelo="guloso", semente=1)
    v_exc = vitrine.montar(res_exc, n_pedidos=10, semente=1)
    assert len(v_exc["pedidos"]) == 10


def test_vitrine_tem_o_contrato(resultado):
    v = vitrine.montar(resultado)
    assert v["versao"] == 1 and len(v["pedidos"]) == 30 and len(v["containers"]) == 140
    assert len(v["containers_ingenuo"]) == 140
    assert v["meta"]["amostra_pedidos"] == 30 and v["meta"]["total_pedidos"] == resultado.busca.pedidos_ativos
    assert v["layout"]["sha256"] == __import__("hashlib").sha256(grafo.canonico(resultado.documento).encode()).hexdigest()
    for p in v["pedidos"]:
        for chave in ("final", "ingenuo"):
            assert p[chave]["distancia_mm"] >= 0
    assert v["distancias_m"] == {"final": resultado.busca.distancia_final, "ingenuo": resultado.busca.distancia_ingenua}


def test_vitrine_versionada_reproduz(resultado):
    assert vitrine.texto(resultado).encode("utf-8") == VERSIONADO.read_bytes()


def test_cli_vitrine_grava_o_mesmo_arquivo(tmp_path):
    from picking import cli

    assert cli.main(["--galpao", "default", "--layout", "aisles", "--dados", "default", "--iteracoes", "500",
                     "--seed", "1", "--saida", str(tmp_path), "--vitrine"]) == 0
    assert (tmp_path / "vitrine.json").read_bytes() == VERSIONADO.read_bytes()

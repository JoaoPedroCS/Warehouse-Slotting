"""Testes da política `shortest` (caminho mínimo entrada -> saída)."""
import copy
import random

import numpy as np
import pytest

from picking import dados, grafo, motor, rotas, saida
from picking.empacotamento import Alocacao, Longarina, empacotar
from tests.helpers import carregar_fixture, gerar_dados


def grafo_corredor_dirigido(*, atalho: bool = False, multi_acesso: bool = False) -> dict:
    """Grafo dirigido simples calculável à mão:
    E(0,0) --L1(4m)--> N1(4,0) --A1(6m)--> N2(4,6) --L2(4m)--> S(0,6)
    e caminho alternativo mais longo N1 -> N3(10,0) -> N4(10,6) -> N2 (6+6+6 = 18m).
    Se `atalho=True`, adiciona atalho direto N1 -> S de 5m (ou N2 -> S de 2m).
    """
    nodes = [
        {"id": "E", "x": 0, "y": 0},
        {"id": "N1", "x": 4000, "y": 0},
        {"id": "N2", "x": 4000, "y": 6000},
        {"id": "S", "x": 0, "y": 6000},
        {"id": "N3", "x": 10000, "y": 0},
        {"id": "N4", "x": 10000, "y": 6000},
    ]
    edges = [
        {"id": "L1", "kind": "link", "from": "E", "to": "N1", "direction": "forward"},
        {"id": "A1", "kind": "aisle", "from": "N1", "to": "N2", "direction": "forward"},
        {"id": "L2", "kind": "link", "from": "N2", "to": "S", "direction": "forward"},
        {"id": "L3", "kind": "link", "from": "N1", "to": "N3", "direction": "forward"},
        {"id": "A2", "kind": "aisle", "from": "N3", "to": "N4", "direction": "forward"},
        {"id": "L4", "kind": "link", "from": "N4", "to": "N2", "direction": "forward"},
        {"id": "RET", "kind": "link", "from": "N2", "to": "N1", "direction": "forward", "lengthMm": 6000},
    ]
    if atalho:
        edges.append({"id": "ATALHO", "kind": "link", "from": "N4", "to": "S", "direction": "forward", "lengthMm": 1000})
    containers = [
        {"id": "C1", "type": "bloco", "area": "caixas", "x": 4200, "y": 1000, "rotation": 90,
         "access": [{"edge": "A1"}]},
        {"id": "C2", "type": "bloco", "area": "caixas", "x": 10200, "y": 1000, "rotation": 90,
         "access": [{"edge": "A1"}, {"edge": "A2"}] if multi_acesso else [{"edge": "A2"}]},
    ]
    doc = {
        "format": "picking-graph",
        "version": "2.0",
        "meta": {"name": "Corredor dirigido", "geometry": "synthetic"},
        "nodes": nodes,
        "edges": edges,
        "containerTypes": [
            {"id": "bloco", "lengthMm": 1000, "depthMm": 500, "capacity": {"CAIXA": {"bins": 1, "binSize": 2}}}
        ],
        "containers": containers,
        "areas": [{"id": "caixas", "fill": "bin-first-fit"}],
        "route": {"policy": "shortest", "entry": "E", "exit": "S"},
        "fixedCosts": [{"id": "zona-especial", "skuFlag": "especial", "costMm": 9000}],
    }
    assert grafo.validar(doc) == []
    return doc


def _avaliar_pares(doc, pares, skus):
    linhas_pedido = np.array([p for p, _ in pares], dtype=np.int64)
    linhas_sku = np.array([s for _, s in pares], dtype=object)
    n_ped = int(linhas_pedido.max()) + 1
    pen = {}
    for _, s in pares:
        pen[s] = pen.get(s, 0) + 1
    pedidos = dados.Pedidos(linhas_pedido, linhas_sku, n_ped, n_ped, pen, ())
    aloc = empacotar(doc, skus, {s: 100 - i for i, s in enumerate(skus.classe)})
    av = rotas.construir_avaliador(doc, aloc, pedidos)
    fix = av.fixar(())
    return fix.distancias_mm(np.array([], dtype=np.int64))


# ------------------------------------------------------------------ Cálculos à mão em grafo dirigido
def test_shortest_um_e_dois_pontos_em_grafo_dirigido():
    doc = grafo_corredor_dirigido()
    skus = dados.Skus(
        classe={"S1": "CAIXA", "S2": "CAIXA", "ZE": "CAIXA"},
        footprint={"S1": 2, "S2": 2, "ZE": 1},
        marcas={"S1": frozenset(), "S2": frozenset(), "ZE": frozenset({"especial"})},
        descricao={"S1": "", "S2": "", "ZE": ""},
        sem_tipo=0,
    )
    # S1 fica em C1 (acesso A1): E->N1(4000) + A1(6000) + N2->S(4000) = 14.000 mm
    # S2 fica em C2 (acesso A2): E->N1(4000) + N1->N3(6000) + A2(6000) + N4->N2(6000) + N2->S(4000) = 26.000 mm
    # S1 e S2 juntos: E->N1(4000) + A1(6000) + N2->N1(6000) + N1->N3(6000) + A2(6000) + N4->N2(6000) + N2->S(4000) = 38.000 mm
    # ZE (só custo fixo): 9.000 mm
    dist = _avaliar_pares(doc, [(0, "S1"), (1, "S2"), (2, "S1"), (2, "S2"), (3, "ZE")], skus)
    assert dist.tolist() == [14000, 26000, 38000, 9000]


def test_shortest_multi_acesso_escolhe_o_mais_barato():
    # C2 tem acesso tanto por A1 (14m) quanto por A2 (26m) -> escolhe A1
    doc = grafo_corredor_dirigido(multi_acesso=True)
    skus = dados.Skus(
        classe={"S1": "CAIXA", "S2": "CAIXA"},
        footprint={"S1": 2, "S2": 2},
        marcas={"S1": frozenset(), "S2": frozenset()},
        descricao={"S1": "", "S2": ""},
        sem_tipo=0,
    )
    dist = _avaliar_pares(doc, [(0, "S2"), (1, "S1"), (1, "S2")], skus)
    assert dist.tolist() == [14000, 14000]


def test_shortest_simula_fixture_livre_de_ponta_a_ponta(tmp_path):
    gerar_dados(tmp_path, n_pedidos=1050, n_skus=12, tipos=[("CAIXA", 1, "")], semente=5)
    skus = dados.ler_skus(tmp_path / "skus.csv")
    pedidos = dados.ler_pedidos([tmp_path / "pedidos.csv"], skus)
    doc = carregar_fixture("livre")
    res = motor.simular(doc, skus, pedidos, iteracoes=0)
    # Em livre.json todo caminho E -> L2/L4 -> E dá a volta completa de 14.500 mm (14.5 m)
    assert abs(res.busca.distancia_final - 14.5) < 1e-9
    metricas = saida.gravar(res, tmp_path / "out")
    assert abs(metricas["distancias_m"]["final"] - 14.5) < 1e-9
    c = metricas["componentes_m"]
    soma = c["ruas"] + c["travessias"] + sum(c["excursoes"].values()) + sum(c["custos_fixos"].values())
    assert abs(soma - metricas["distancias_m"]["final"]) < 1e-9


# ------------------------------------------------------------------ Propriedade: atalho nunca aumenta distância mínima
def test_propriedade_atalho_nunca_aumenta_distancia_minima():
    sem = grafo_corredor_dirigido(atalho=False)
    com = grafo_corredor_dirigido(atalho=True)
    skus = dados.Skus(
        classe={"S1": "CAIXA", "S2": "CAIXA"},
        footprint={"S1": 2, "S2": 2},
        marcas={"S1": frozenset(), "S2": frozenset()},
        descricao={"S1": "", "S2": ""},
        sem_tipo=0,
    )
    pares = [(0, "S1"), (1, "S2"), (2, "S1"), (2, "S2")]
    d_sem = _avaliar_pares(sem, pares, skus)
    d_com = _avaliar_pares(com, pares, skus)
    assert np.all(d_com <= d_sem)
    assert d_com[1] < d_sem[1]  # o atalho N4->S reduz o custo de S2 de 26m para 17m


# ------------------------------------------------------------------ Propriedade: caminho mínimo exato <= serpentina
def grade_com_corredor_de_fundo(
    n_ruas: int = 4,
    last_aisle_even: bool = True,
    policy: str = "serpentine",
    exit_no_inicio: bool = False,
) -> dict:
    """Layout com n_ruas, travessias na frente (X1..Xn) e no fundo (BF2..BFn), entrada H0 e saída H0 ou Hn."""
    nodes = [{"id": "H0", "x": 0, "y": 0}]
    edges = []
    aisles, crossings = [], []
    containers = []
    for k in range(1, n_ruas + 1):
        nodes.append({"id": f"H{k}", "x": k * 3000, "y": 0})
        nodes.append({"id": f"F{k}", "x": k * 3000, "y": 8000})
        x_id, a_id = f"X{k}", f"A{k}"
        crossings.append(x_id)
        aisles.append(a_id)
        edges.append({"id": x_id, "kind": "cross", "from": f"H{k-1}", "to": f"H{k}", "direction": "both"})
        edges.append({"id": a_id, "kind": "aisle", "from": f"H{k}", "to": f"F{k}", "direction": "both"})
        if k > 1:
            edges.append({"id": f"BF{k}", "kind": "link", "from": f"F{k-1}", "to": f"F{k}", "direction": "both"})
        containers.append({
            "id": f"A{k}-01", "type": "rack", "area": "estantes",
            "x": k * 3000 - 1000, "y": 0, "rotation": 90,
            "access": [{"edge": a_id}], "side": "single", "number": 1,
        })
    exit_node = "H0" if exit_no_inicio else f"H{n_ruas}"
    rota = {"policy": policy, "entry": "H0", "exit": exit_node}
    if policy == "serpentine":
        rota.update({"aisles": aisles, "crossings": crossings, "lastAisleEven": last_aisle_even})
    doc = {
        "format": "picking-graph",
        "version": "2.0",
        "meta": {"name": f"Grade {n_ruas} ({policy})", "geometry": "synthetic"},
        "nodes": nodes,
        "edges": edges,
        "containerTypes": [
            {"id": "rack", "lengthMm": 2000, "depthMm": 1000, "capacity": {"PALLET": {"bins": 1, "binSize": 2}}}
        ],
        "containers": containers,
        "areas": [{"id": "estantes", "fill": "rack-first-fit"}],
        "route": rota,
    }
    assert grafo.validar(doc) == []
    return doc


@pytest.mark.parametrize("exit_no_inicio", [False, True], ids=["exit_oposto", "exit_inicio"])
@pytest.mark.parametrize("last_aisle_even", [False, True])
def test_caminho_minimo_exato_nunca_passa_da_serpentina(exit_no_inicio, last_aisle_even):
    n = 5
    mascaras = range(1, 1 << n)
    linhas = [(idx, f"R{k}") for idx, m in enumerate(mascaras) for k in range(1, n + 1) if m >> (k - 1) & 1]
    pedidos = dados.Pedidos(
        np.array([i for i, _ in linhas], dtype=np.int64),
        np.array([s for _, s in linhas], dtype=object),
        len(mascaras), len(mascaras), {}, (),
    )
    alocacao = Alocacao(longarinas=[Longarina("PALLET", [f"R{k}"], 1, [0]) for k in range(1, n + 1)])
    arranjo = np.arange(1, n + 1, dtype=np.int64)

    doc_serp = grade_com_corredor_de_fundo(n, last_aisle_even=last_aisle_even, policy="serpentine", exit_no_inicio=exit_no_inicio)
    doc_short = grade_com_corredor_de_fundo(n, last_aisle_even=last_aisle_even, policy="shortest", exit_no_inicio=exit_no_inicio)

    d_serp = rotas.construir_avaliador(doc_serp, alocacao, pedidos).fixar(()).distancias_mm(arranjo)
    d_short = rotas.construir_avaliador(doc_short, alocacao, pedidos).fixar(()).distancias_mm(arranjo)
    assert np.all(d_short <= d_serp), f"violação: {np.where(d_short > d_serp)}"
    assert np.any(d_short < d_serp)  # existe ao menos um pedido em que o caminho mínimo é estritamente menor


def test_shortest_heuristica_para_muitas_paradas_e_finita_e_deterministica():
    # 12 ruas (> limiar do DP exato) exercitam vizinho mais próximo + 2-opt
    n = 12
    doc = grade_com_corredor_de_fundo(n, policy="shortest")
    alocacao = Alocacao(longarinas=[Longarina("PALLET", [f"R{k}"], 1, [0]) for k in range(1, n + 1)])
    linhas_ped = np.zeros(n, dtype=np.int64)
    linhas_sku = np.array([f"R{k}" for k in range(1, n + 1)], dtype=object)
    pedidos = dados.Pedidos(linhas_ped, linhas_sku, 1, 1, {f"R{k}": 1 for k in range(1, n + 1)}, ())
    arranjo = np.arange(1, n + 1, dtype=np.int64)

    d1 = rotas.construir_avaliador(doc, alocacao, pedidos).fixar(()).distancias_mm(arranjo)
    d2 = rotas.construir_avaliador(doc, alocacao, pedidos).fixar(()).distancias_mm(arranjo)
    assert d1.tolist() == d2.tolist()
    # 12 ruas de 8m (96m) + 12 travessias de 3m (36m) = 132.000 mm é o ótimo da grade de 12 ruas
    assert int(d1[0]) == 132000


def test_shortest_recusa_parada_sem_caminho_ate_saida():
    """Nenhum default silencioso: se um acesso não alcança a saída, levanta ValueError."""
    doc = grafo_corredor_dirigido()
    # Remove a única ligação L2 (N2 -> S) para que nenhuma parada alcance S
    doc["edges"] = [e for e in doc["edges"] if e["id"] != "L2"]
    skus = dados.Skus(
        classe={"S1": "CAIXA"},
        footprint={"S1": 2},
        marcas={"S1": frozenset()},
        descricao={"S1": ""},
        sem_tipo=0,
    )
    with pytest.raises(ValueError, match="caminho válido"):
        _avaliar_pares(doc, [(0, "S1")], skus)


def test_tamanho_real_corredores_shortest_menor_ou_igual_serpentina():
    """Nos 20.000 pedidos padrão, shortest <= serpentine pedido a pedido."""
    root = grafo.RAIZ_PROJETO
    doc_short = grafo.carregar(root / "galpoes" / "padrao" / "layouts" / "corredores" / "layout.json")
    assert doc_short["route"]["policy"] == "shortest"
    doc_serp = copy.deepcopy(doc_short)  # a gêmea serpentine do layout, montada em memória
    doc_serp["route"] = {
        "policy": "serpentine",
        "entry": doc_short["route"]["entry"],
        "exit": doc_short["route"]["exit"],
        "aisles": [f"A{k:02d}" for k in range(1, 11)],
        "crossings": [f"X{k:02d}" for k in range(1, 11)],
        "lastAisleEven": True,
    }
    assert grafo.validar(doc_serp) == []

    skus = dados.ler_skus(root / "galpoes" / "padrao" / "skus.csv")
    pedidos = dados.ler_pedidos([root / "sintetico" / "pedidos" / "padrao.csv"], skus)
    res_serp = motor.simular(doc_serp, skus, pedidos, modelo="guloso", semente=1)
    av_short = rotas.construir_avaliador(doc_short, res_serp.alocacao, pedidos)

    d_serp = res_serp.avaliador.fixar(res_serp.busca.final).distancias_mm(res_serp.busca.arranjo)
    d_short = av_short.fixar(res_serp.busca.final).distancias_mm(res_serp.busca.arranjo)
    assert np.all(d_short <= d_serp), f"violação: {int(np.sum(d_short > d_serp))} pedidos"
    assert np.any(d_short < d_serp)

"""Testes de precisão para picking intra-rua (`parada='baia'`) e layout transversal."""
import itertools

import numpy as np
import pytest

from picking import cli, dados, grafo, motor, rotas, saida
from picking.empacotamento import empacotar
from tests.helpers import gerar_dados


def micro_layout_baias() -> dict:
    """Layout com 2 ruas de 12 m (`A1`, `A2`), 4 estantes por rua (centros em y=2m e y=10m)."""
    doc = {
        "format": "picking-graph",
        "version": "2.0",
        "meta": {"name": "Micro-layout baias", "geometry": "synthetic"},
        "nodes": [
            {"id": "H0", "x": 0, "y": 0},
            {"id": "H1", "x": 4000, "y": 0},
            {"id": "F1", "x": 4000, "y": 12000},
            {"id": "H2", "x": 8000, "y": 0},
            {"id": "F2", "x": 8000, "y": 12000},
        ],
        "edges": [
            {"id": "X1", "kind": "cross", "from": "H0", "to": "H1", "direction": "both"},
            {"id": "X2", "kind": "cross", "from": "H1", "to": "H2", "direction": "both"},
            {"id": "A1", "kind": "aisle", "from": "H1", "to": "F1", "direction": "both"},
            {"id": "A2", "kind": "aisle", "from": "H2", "to": "F2", "direction": "both"},
            {"id": "BF2", "kind": "link", "from": "F1", "to": "F2", "direction": "both"},
        ],
        "containerTypes": [
            {"id": "rack", "lengthMm": 2000, "depthMm": 1000, "capacity": {"PALLET": {"bins": 1, "binSize": 1}}}
        ],
        "containers": [
            # Vaga 1 (perto da cabeceira, centro y=2000) e vaga 2 (perto do fundo, centro y=10000)
            {"id": "A1-01", "type": "rack", "area": "estantes", "x": 2000, "y": 1000, "rotation": 90,
             "access": [{"edge": "A1"}], "side": "odd", "number": 1},
            {"id": "A1-02", "type": "rack", "area": "estantes", "x": 2000, "y": 9000, "rotation": 90,
             "access": [{"edge": "A1"}], "side": "odd", "number": 2},
            {"id": "A2-01", "type": "rack", "area": "estantes", "x": 6000, "y": 1000, "rotation": 90,
             "access": [{"edge": "A2"}], "side": "odd", "number": 1},
            {"id": "A2-02", "type": "rack", "area": "estantes", "x": 6000, "y": 9000, "rotation": 90,
             "access": [{"edge": "A2"}], "side": "odd", "number": 2},
        ],
        "areas": [{"id": "estantes", "fill": "rack-first-fit"}],
        "route": {"policy": "shortest", "entry": "H0", "exit": "H0"},
    }
    assert grafo.validar(doc) == []
    return doc


def test_baia_calculo_a_mao_meia_volta_e_largest_gap():
    doc = micro_layout_baias()
    # S1 (pen=100) e S2 (pen=50) na rua 1 (vagas 1 e 2 -> y=2000 e y=10000)
    # S3 (pen=20) e S4 (pen=10) na rua 2 (vagas 1 e 2 -> y=2000 e y=10000)
    skus = dados.Skus(
        classe={"S1": "PALLET", "S2": "PALLET", "S3": "PALLET", "S4": "PALLET"},
        footprint={"S1": 1, "S2": 1, "S3": 1, "S4": 1},
        marcas={"S1": frozenset(), "S2": frozenset(), "S3": frozenset(), "S4": frozenset()},
        descricao={"S1": "", "S2": "", "S3": "", "S4": ""},
        sem_tipo=0,
    )
    pares = [
        (0, "S1"),              # só vaga 1 de A1 (y=2m): H0->H1(4m) + 2*2m + H1->H0(4m) = 12.000 mm
        (1, "S2"),              # só vaga 2 de A1 (y=10m): volta frente (20m) < via fundo (8+12+2+4+4)? não: H0->H1(4)+20+4=28m
        (2, "S1"), (2, "S2"),   # A1 y=2m e y=10m (vao=8m): largest-gap = 2*2m + 2*(12-10)m = 8m < 12m! Total: 4+4+4(BF2)+4+12+4?
                                # ou: H0->H1(4)+2m+2m+H1->H2(4)+A2(12)+BF2(4)+2m+2m+A1(12)? Não, só A1 tem H0->H1(4)+A1(12)+F1->F2(4)+A2(12)+H2->H0(8)=40m vs A1 return=28m
        (3, "S1"), (3, "S3"),   # S1 em A1(y=2m) e S3 em A2(y=2m): H0->H2(8)+2*2+2*2+H2->H0(8) = 24.000 mm (vs 40.000 mm atravessando!)
    ]
    pedidos = dados.Pedidos(
        np.array([p for p, _ in pares], dtype=np.int64),
        np.array([s for _, s in pares], dtype=object),
        4, 4, {"S1": 100, "S2": 50, "S3": 20, "S4": 10}, (),
    )
    aloc = empacotar(doc, skus, {"S1": 100, "S2": 50, "S3": 20, "S4": 10})
    av_baia = rotas.construir_avaliador(doc, aloc, pedidos, parada="baia")
    av_aresta = rotas.construir_avaliador(doc, aloc, pedidos, parada="aresta")
    arr = np.array([1, 1, 2, 2], dtype=np.int64)

    d_baia = av_baia.fixar(()).distancias_mm(arr).tolist()
    d_aresta = av_aresta.fixar(()).distancias_mm(arr).tolist()

    assert d_baia == [12000, 28000, 28000, 24000]
    assert d_aresta == [32000, 32000, 32000, 40000]
    assert all(b <= a for b, a in zip(d_baia, d_aresta))


def test_baia_largest_gap_supera_travessia_quando_duas_pontas_tem_retorno_proximo():
    # Rua com 1 entrada/saida nas duas pontas ligadas por bypass curto (ex.: S=F2, A1=12m, y=1m e y=11m, bypass X/BF=4m)
    doc = micro_layout_baias()
    # Ajusta A1 para ter vagas em y=1000 (0..2000) e y=11000 (10000..12000) e saída em F1, com X1/A2/BF2 como contorno
    doc["containers"][0]["y"] = 0
    doc["containers"][1]["y"] = 10000
    # Pedido com S1 (y=1m) e S2 (y=11m), entrada H0, saída H0:
    # Atravessar A1 ida e volta custa 4 + 24 + 4 = 32m.
    # Entrar por H1 até 1m (2m), voltar H1, ir H1->H2(4)->F2(12)->F1(4) é caro; mas se A2=4m? Não, aqui testamos
    # diretamente um anel simétrico com contorno curto = 4m (A1=20m, bypass=4m).
    doc_anel = {
        "format": "picking-graph",
        "version": "2.0",
        "meta": {"name": "Anel largest-gap", "geometry": "synthetic"},
        "nodes": [
            {"id": "H1", "x": 0, "y": 0},
            {"id": "F1", "x": 0, "y": 20000},
            {"id": "H2", "x": 2000, "y": 0},
            {"id": "F2", "x": 2000, "y": 20000},
        ],
        "edges": [
            {"id": "A1", "kind": "aisle", "from": "H1", "to": "F1", "direction": "both"},
            {"id": "T1", "kind": "link", "from": "H1", "to": "H2", "direction": "both", "lengthMm": 1000},
            {"id": "BY", "kind": "link", "from": "H2", "to": "F2", "direction": "both", "lengthMm": 2000},
            {"id": "T2", "kind": "link", "from": "F2", "to": "F1", "direction": "both", "lengthMm": 1000},
        ],
        "containerTypes": [
            {"id": "rack", "lengthMm": 2000, "depthMm": 1000, "capacity": {"PALLET": {"bins": 1, "binSize": 1}}}
        ],
        "containers": [
            {"id": "A1-01", "type": "rack", "area": "estantes", "x": -2000, "y": 0, "rotation": 90,
             "access": [{"edge": "A1"}], "side": "odd", "number": 1},
            {"id": "A1-02", "type": "rack", "area": "estantes", "x": -2000, "y": 18000, "rotation": 90,
             "access": [{"edge": "A1"}], "side": "odd", "number": 2},
        ],
        "areas": [{"id": "estantes", "fill": "rack-first-fit"}],
        "route": {"policy": "shortest", "entry": "H1", "exit": "H1"},
    }
    skus = dados.Skus(
        classe={"S1": "PALLET", "S2": "PALLET"},
        footprint={"S1": 1, "S2": 1},
        marcas={"S1": frozenset(), "S2": frozenset()},
        descricao={"S1": "", "S2": ""},
        sem_tipo=0,
    )
    pedidos = dados.Pedidos(
        np.array([0, 0], dtype=np.int64),
        np.array(["S1", "S2"], dtype=object),
        1, 1, {"S1": 10, "S2": 5}, (),
    )
    aloc = empacotar(doc_anel, skus, {"S1": 10, "S2": 5})
    av_baia = rotas.construir_avaliador(doc_anel, aloc, pedidos, parada="baia")
    # S1 (y=1m) + S2 (y=19m): largest-gap entra em H1 até 1m (2m), dá a volta pelo bypass (1+2+1=4m) -> F1,
    # entra até 19m (2m) e volta por F1->bypass->H1 (4m) = 12.000 mm! (bem menor que atravessar A1+bypass=24m)
    dist = int(av_baia.fixar(()).distancias_mm(np.array([1, 1], dtype=np.int64))[0])
    assert dist == 12000


def test_baia_forca_bruta_em_3_ruas():
    # Confere todos os subconjuntos não-vazios de 6 vagas em 3 ruas contra força bruta sobre o grafo subdividido
    doc = {
        "format": "picking-graph",
        "version": "2.0",
        "meta": {"name": "3 ruas", "geometry": "synthetic"},
        "nodes": [
            {"id": "H0", "x": 0, "y": 0},
            {"id": "H1", "x": 3000, "y": 0}, {"id": "F1", "x": 3000, "y": 10000},
            {"id": "H2", "x": 6000, "y": 0}, {"id": "F2", "x": 6000, "y": 10000},
            {"id": "H3", "x": 9000, "y": 0}, {"id": "F3", "x": 9000, "y": 10000},
        ],
        "edges": [
            {"id": "X1", "kind": "cross", "from": "H0", "to": "H1", "direction": "both"},
            {"id": "X2", "kind": "cross", "from": "H1", "to": "H2", "direction": "both"},
            {"id": "X3", "kind": "cross", "from": "H2", "to": "H3", "direction": "both"},
            {"id": "A1", "kind": "aisle", "from": "H1", "to": "F1", "direction": "both"},
            {"id": "A2", "kind": "aisle", "from": "H2", "to": "F2", "direction": "both"},
            {"id": "A3", "kind": "aisle", "from": "H3", "to": "F3", "direction": "both"},
            {"id": "BF2", "kind": "link", "from": "F1", "to": "F2", "direction": "both"},
            {"id": "BF3", "kind": "link", "from": "F2", "to": "F3", "direction": "both"},
        ],
        "containerTypes": [
            {"id": "rack", "lengthMm": 2000, "depthMm": 1000, "capacity": {"PALLET": {"bins": 1, "binSize": 1}}}
        ],
        "containers": [
            {"id": f"A{r}-0{k}", "type": "rack", "area": "estantes", "x": r * 3000 - 2000, "y": y, "rotation": 90,
             "access": [{"edge": f"A{r}"}], "side": "odd", "number": k}
            for r in (1, 2, 3) for k, y in ((1, 1000), (2, 7000))
        ],
        "areas": [{"id": "estantes", "fill": "rack-first-fit"}],
        "route": {"policy": "shortest", "entry": "H0", "exit": "H0"},
    }
    skus_nomes = [f"S{i}" for i in range(6)]
    skus = dados.Skus(
        classe={s: "PALLET" for s in skus_nomes},
        footprint={s: 1 for s in skus_nomes},
        marcas={s: frozenset() for s in skus_nomes},
        descricao={s: "" for s in skus_nomes},
        sem_tipo=0,
    )
    mascaras = list(range(1, 1 << 6))
    linhas = [(idx, skus_nomes[i]) for idx, m in enumerate(mascaras) for i in range(6) if (m >> i) & 1]
    pedidos = dados.Pedidos(
        np.array([p for p, _ in linhas], dtype=np.int64),
        np.array([s for _, s in linhas], dtype=object),
        len(mascaras), len(mascaras), {s: 100 - i for i, s in enumerate(skus_nomes)}, (),
    )
    aloc = empacotar(doc, skus, {s: 100 - i for i, s in enumerate(skus_nomes)})
    av_baia = rotas.construir_avaliador(doc, aloc, pedidos, parada="baia")
    av_aresta = rotas.construir_avaliador(doc, aloc, pedidos, parada="aresta")
    arr = np.array([1, 1, 2, 2, 3, 3], dtype=np.int64)

    d_baia = av_baia.fixar(()).distancias_mm(arr)
    d_aresta = av_aresta.fixar(()).distancias_mm(arr)
    assert np.all(d_baia <= d_aresta)
    assert np.any(d_baia < d_aresta)

    # Verifica roteiro_baia coerente e comparação com força bruta de permutações de pontos de coleta
    # Pontos no plano: entrada=(0,0), S0=(3,2), S1=(3,8), S2=(6,2), S3=(6,8), S4=(9,2), S5=(9,8)
    # Distância entre quaisquer dois nós da grade subdividida via matriz de nós
    pts = {"H0": (0, 0), "H1": (3000, 0), "P0": (3000, 2000), "P1": (3000, 8000), "F1": (3000, 10000),
           "H2": (6000, 0), "P2": (6000, 2000), "P3": (6000, 8000), "F2": (6000, 10000),
           "H3": (9000, 0), "P4": (9000, 2000), "P5": (9000, 8000), "F3": (9000, 10000)}
    adj = {u: [] for u in pts}
    for u, v in [("H0", "H1"), ("H1", "H2"), ("H2", "H3"), ("F1", "F2"), ("F2", "F3"),
                 ("H1", "P0"), ("P0", "P1"), ("P1", "F1"),
                 ("H2", "P2"), ("P2", "P3"), ("P3", "F2"),
                 ("H3", "P4"), ("P4", "P5"), ("P5", "F3")]:
        c = abs(pts[u][0] - pts[v][0]) + abs(pts[u][1] - pts[v][1])
        adj[u].append((v, c))
        adj[v].append((u, c))
    # Floyd-Warshall / BFS ponderado
    dist_pts = {u: {v: 10**12 for v in pts} for u in pts}
    for u in pts:
        dist_pts[u][u] = 0
        for v, c in adj[u]:
            dist_pts[u][v] = c
    for k in pts:
        for i in pts:
            for j in pts:
                if dist_pts[i][k] + dist_pts[k][j] < dist_pts[i][j]:
                    dist_pts[i][j] = dist_pts[i][k] + dist_pts[k][j]

    for idx, m in enumerate(mascaras):
        alvos = [f"P{i}" for i in range(6) if (m >> i) & 1]
        melhor_fb = min(
            dist_pts["H0"][perm[0]]
            + sum(dist_pts[a][b] for a, b in zip(perm, perm[1:]))
            + dist_pts[perm[-1]]["H0"]
            for perm in itertools.permutations(alvos)
        )
        assert int(d_baia[idx]) == melhor_fb


@pytest.mark.parametrize("layout_nome", ["corredores", "corredores_transversal"])
def test_tamanho_real_baia_menor_ou_igual_aresta_em_100_por_cento_dos_pedidos(layout_nome):
    root = grafo.RAIZ_PROJETO
    doc = grafo.carregar(root / "galpoes" / "padrao" / "layouts" / layout_nome / "layout.json")
    skus = dados.ler_skus(root / "galpoes" / "padrao" / "skus.csv")
    pedidos = dados.ler_pedidos([root / "sintetico" / "pedidos" / "padrao.csv"], skus)

    res_a = motor.simular(doc, skus, pedidos, iteracoes=0, modelo="guloso", parada="aresta")
    av_b = rotas.construir_avaliador(doc, res_a.alocacao, pedidos, parada="baia")
    d_a = res_a.avaliador.fixar(res_a.busca.final).distancias_mm(res_a.busca.arranjo)
    d_b = av_b.fixar(res_a.busca.final).distancias_mm(res_a.busca.arranjo)

    assert np.all(d_b <= d_a), f"violação baia <= aresta: {int(np.sum(d_b > d_a))}"
    assert np.any(d_b < d_a)


def test_cli_aceita_parada_baia_e_emite_nas_metricas(tmp_path):
    gerar_dados(tmp_path, n_pedidos=30, n_skus=20, semente=2)
    arq = tmp_path / "m.json"
    arq.write_text(grafo.canonico(micro_layout_baias()), encoding="utf-8")
    out = tmp_path / "out"
    rc = cli.main([
        "--grafo", str(arq),
        "--skus", str(tmp_path / "skus.csv"),
        "--pedidos", str(tmp_path / "pedidos.csv"),
        "--saida", str(out),
        "--minimo-pedidos", "10",
        "--modelo", "guloso",
        "--parada", "baia",
    ])
    assert rc == 0
    metricas = saida.json.loads((out / "metricas.json").read_text(encoding="utf-8"))
    assert metricas["parametros"]["parada"] == "baia"

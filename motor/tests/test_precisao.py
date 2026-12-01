"""Testes independentes de precisão física e matemática do motor."""
import copy
import random

import numpy as np
import pytest

from picking import dados, grafo, motor, saida
from picking.busca_local import arranjo_guloso
from picking.empacotamento import empacotar
from picking.rotas.serpentina import Avaliador, Rota
from tests.helpers import carregar_fixture, gerar_dados


def micro_layout(*, exit_node: str = "H2", last_aisle_even: bool = True, link_exit: bool = False) -> dict:
    """Micro-layout de 2 ruas (A1, A2 = 10 m) e 2 travessias (X1 = 3 m, X2 = 4 m),
    calculável à mão de forma independente."""
    nodes = [
        {"id": "H0", "x": 0, "y": 0},
        {"id": "H1", "x": 3000, "y": 0},
        {"id": "F1", "x": 3000, "y": 10000},
        {"id": "H2", "x": 7000, "y": 0},
        {"id": "F2", "x": 7000, "y": 10000},
    ]
    edges = [
        {"id": "X1", "kind": "cross", "from": "H0", "to": "H1", "direction": "both", "lengthMm": 3000},
        {"id": "X2", "kind": "cross", "from": "H1", "to": "H2", "direction": "both", "lengthMm": 4000},
        {"id": "A1", "kind": "aisle", "from": "H1", "to": "F1", "direction": "both", "lengthMm": 10000},
        {"id": "A2", "kind": "aisle", "from": "H2", "to": "F2", "direction": "both", "lengthMm": 10000},
        {"id": "BF2", "kind": "link", "from": "F1", "to": "F2", "direction": "both", "lengthMm": 4000},
    ]
    if link_exit:
        nodes.append({"id": "DOCA", "x": 12000, "y": 0})
        edges.append({"id": "L_SAIDA", "kind": "link", "from": "H2", "to": "DOCA", "direction": "both", "lengthMm": 5000})
        exit_node = "DOCA"
    doc = {
        "format": "picking-graph",
        "version": "2.0",
        "meta": {"name": "Micro-layout precisão", "geometry": "synthetic"},
        "nodes": nodes,
        "edges": edges,
        "containerTypes": [
            {
                "id": "rack",
                "lengthMm": 2000,
                "depthMm": 1000,
                "capacity": {"PALLET": {"bins": 1, "binSize": 2}},
            }
        ],
        "containers": [
            {"id": "A1-01", "type": "rack", "area": "estantes", "x": 2000, "y": 0, "rotation": 90,
             "access": [{"edge": "A1"}], "side": "single", "number": 1},
            {"id": "A2-01", "type": "rack", "area": "estantes", "x": 6000, "y": 0, "rotation": 90,
             "access": [{"edge": "A2"}], "side": "single", "number": 1},
        ],
        "areas": [{"id": "estantes", "fill": "rack-first-fit"}],
        "route": {
            "policy": "serpentine",
            "entry": "H0",
            "exit": exit_node,
            "aisles": ["A1", "A2"],
            "crossings": ["X1", "X2"],
            "lastAisleEven": last_aisle_even,
        },
        "fixedCosts": [{"id": "zona-especial", "skuFlag": "especial", "costMm": 12000}],
    }
    assert grafo.validar(doc) == []
    return doc


def _simular_micro(doc, pares_pedidos):
    """Pares (pedido_id, sku) onde P1 fica na rua 1, P2 na rua 2 e ZE tem marca especial."""
    skus = dados.Skus(
        classe={"P1": "PALLET", "P2": "PALLET", "ZE": "PALLET"},
        footprint={"P1": 2, "P2": 2, "ZE": 1},
        marcas={"P1": frozenset(), "P2": frozenset(), "ZE": frozenset({"especial"})},
        descricao={"P1": "", "P2": "", "ZE": ""},
        sem_tipo=0,
    )
    pen = {}
    for _, s in pares_pedidos:
        pen[s] = pen.get(s, 0) + 1
    # Garantir P1 mais penetrado que P2 para P1 ir para rua 1 e P2 para rua 2 no guloso
    linhas_pedido = np.array([p for p, _ in pares_pedidos], dtype=np.int64)
    linhas_sku = np.array([s for _, s in pares_pedidos], dtype=object)
    n_ped = int(linhas_pedido.max()) + 1
    pedidos = dados.Pedidos(linhas_pedido, linhas_sku, n_ped, n_ped, pen, ())
    alocacao = empacotar(doc, skus, {"P1": 100, "P2": 10, "ZE": 5})
    avaliador = Avaliador(Rota(doc), alocacao, pedidos)
    fixada = avaliador.fixar(())
    # Longarina 0 (P1) na rua 1, longarina 1 (P2) na rua 2
    return fixada.distancias_mm(np.array([1, 2], dtype=np.int64))


# ------------------------------------------------------------------ Percurso entrada -> saída à mão
def test_serpentina_entrada_a_saida_com_exit_no_fim_e_paridade_par():
    # entry=H0, exit=H2, X1=3m, X2=4m, A1=A2=10m, lastAisleEven=True
    # Pedido 0 (só P1 em A1): S-walk desce A1 e sobe A2 (20m) + H0->H2 (7m) + H2->H2 (0m) = 27.000 mm
    # Pedido 1 (só P2 em A2): S-walk desce A1 e sobe A2 (20m) + H0->H2 (7m) + H2->H2 (0m) = 27.000 mm
    # Pedido 2 (P1 e P2):     S-walk desce A1 e sobe A2 (20m) + H0->H2 (7m) + H2->H2 (0m) = 27.000 mm
    # Pedido 3 (só zona especial): custo fixo 12.000 mm (não entra nas ruas)
    doc = micro_layout(exit_node="H2", last_aisle_even=True)
    dist = _simular_micro(doc, [(0, "P1"), (1, "P2"), (2, "P1"), (2, "P2"), (3, "ZE")])
    assert dist.tolist() == [27000, 27000, 27000, 12000]


def test_serpentina_entrada_a_saida_com_exit_no_fim_e_paridade_impar():
    # entry=H0, exit=H2, lastAisleEven=False:
    # Pedido 0 (só P1 em A1): H0->H1 (3m) + A1 (10m, termina em F1) + retorno F1->H1->H2 (10m + 4m) = 27.000 mm
    # Pedido 1 (P1 e P2):     H0->H2 (7m) + A1,A2 (20m, termina em H2) + retorno H2->H2 (0m) = 27.000 mm
    doc = micro_layout(exit_node="H2", last_aisle_even=False)
    dist = _simular_micro(doc, [(0, "P1"), (1, "P1"), (1, "P2")])
    assert dist.tolist() == [27000, 27000]


def test_serpentina_entrada_a_saida_com_retorno_a_entrada():
    # entry=H0, exit=H0 (volta para a doca de entrada):
    # lastAisleEven=False:
    #   Pedido 0 (só P1 em A1): ida H0->H1 (3m) + A1 (10m, em F1) + volta F1->H1->H0 (10m + 3m) = 26.000 mm
    #   Pedido 1 (P1 e P2):     ida H0->H2 (7m) + A1,A2 (20m, em H2) + volta H2->H0 (7m) = 34.000 mm
    doc_impar = micro_layout(exit_node="H0", last_aisle_even=False)
    dist_impar = _simular_micro(doc_impar, [(0, "P1"), (1, "P1"), (1, "P2")])
    assert dist_impar.tolist() == [26000, 34000]

    # lastAisleEven=True:
    #   Pedido 0 (só P1 em A1): S-walk desce A1 e sobe A2 (20m) + ida H0->H2 (7m) + volta H2->H0 (7m) = 34.000 mm
    doc_par = micro_layout(exit_node="H0", last_aisle_even=True)
    dist_par = _simular_micro(doc_par, [(0, "P1"), (1, "P1"), (1, "P2")])
    assert dist_par.tolist() == [34000, 34000]


def test_volta_ao_inicio_uma_parada_custa_ida_e_volta_nas_duas_politicas():
    """Micro-layout com entry == exit == H0: pedido de 1 parada em A1 (X1=3m, A1=10m)
    ou em travessia X1 (3m) custa ida e volta exata em ambas as políticas (`serpentine` e `shortest`)."""
    from picking import rotas

    def montar(politica: str):
        doc = micro_layout(exit_node="H0", last_aisle_even=False)
        doc["containerTypes"].append({
            "id": "bloco", "lengthMm": 1000, "depthMm": 500, "capacity": {"CAIXA": {"bins": 1, "binSize": 2}},
        })
        doc["areas"].append({"id": "caixas", "fill": "bin-first-fit"})
        doc["containers"].append({
            "id": "C-X1", "type": "bloco", "area": "caixas", "x": 1500, "y": -800, "rotation": 0,
            "access": [{"edge": "X1"}],
        })
        if politica == "shortest":
            doc["route"] = {"policy": "shortest", "entry": "H0", "exit": "H0"}
        assert grafo.validar(doc) == []
        return doc

    skus = dados.Skus(
        classe={"P1": "PALLET", "P2": "PALLET", "C1": "CAIXA"},
        footprint={"P1": 2, "P2": 2, "C1": 2},
        marcas={"P1": frozenset(), "P2": frozenset(), "C1": frozenset()},
        descricao={"P1": "", "P2": "", "C1": ""},
        sem_tipo=0,
    )
    # Pedido 0: só C1 em X1 -> ida H0->H1 (3m) + volta H1->H0 (3m) = 6.000 mm
    # Pedido 1: só P1 em A1 -> ida H0->H1 (3m) + A1 ida/volta (20m) + volta H1->H0 (3m) = 26.000 mm
    pedidos = dados.Pedidos(
        np.array([0, 1], dtype=np.int64),
        np.array(["C1", "P1"], dtype=object),
        2, 2, {"C1": 1, "P1": 1}, (),
    )
    for politica in ("serpentine", "shortest"):
        doc = montar(politica)
        aloc = empacotar(doc, skus, {"P1": 100, "P2": 10, "C1": 50})
        av = rotas.construir_avaliador(doc, aloc, pedidos)
        dist = av.fixar(()).distancias_mm(np.array([1, 2], dtype=np.int64))
        assert dist.tolist() == [6000, 26000], politica


def test_anel_sintetico_com_volta_ao_inicio_tem_guloso_menor_ou_igual_ao_ingenuo(tmp_path):
    skus_csv, ped_csv = gerar_dados(tmp_path)
    skus = dados.ler_skus(skus_csv)
    pedidos = dados.ler_pedidos([ped_csv], skus)
    doc = copy.deepcopy(carregar_fixture("anel"))
    doc["route"]["exit"] = doc["route"]["entry"]
    res = motor.simular(doc, skus, pedidos, iteracoes=300, semente=1)
    assert res.busca.distancia_final <= res.busca.distancia_gulosa <= res.busca.distancia_ingenua


def test_serpentina_cobra_aresta_link_ate_saida():
    # exit=DOCA ligada a H2 por L_SAIDA de 5.000 mm -> soma exatos +5.000 mm sobre exit=H2
    doc = micro_layout(last_aisle_even=True, link_exit=True)
    dist = _simular_micro(doc, [(0, "P1"), (1, "ZE")])
    assert dist.tolist() == [32000, 12000]


# ------------------------------------------------------------------ Propriedades invariantes do empacotamento
@pytest.mark.parametrize("fixture_nome", ["anel", "fluxo", "minimo"])
@pytest.mark.parametrize("semente", [1, 7, 19, 42])
def test_propriedades_invariantes_do_empacotamento(fixture_nome, semente):
    doc = carregar_fixture(fixture_nome)
    rng = random.Random(semente)
    classes_possiveis = ["PALLET", "PRATELEIRA", "CAIXA", "CONTEINER"]
    classe, footprint, marcas, pen = {}, {}, {}, {}
    for i in range(90):
        s = f"SKU{i:03d}"
        classe[s] = rng.choice(classes_possiveis)
        # Inclui footprints maiores que o andar (ex.: 10, 25) para testar invariantes de capacidade
        footprint[s] = rng.choice([1, 1, 2, 3, 4, 10, 25])
        marcas[s] = frozenset({"especial"}) if rng.random() < 0.08 else frozenset()
        pen[s] = rng.randint(0, 50)
    skus = dados.Skus(classe, footprint, marcas, {s: "" for s in classe}, 0)
    aloc = empacotar(doc, skus, pen)

    # 1. Nenhum andar negativo em estantes e classe respeitada
    tipos = {t["id"]: t for t in doc["containerTypes"]}
    cap_container = {c["id"]: tipos[c["type"]]["capacity"] for c in doc["containers"]}
    area_classes = {
        a["id"]: {cl for c in doc["containers"] if c["area"] == a["id"] for cl in cap_container[c["id"]]}
        for a in doc["areas"]
    }
    assert len(aloc.longarinas) <= aloc.vagas_longarinas
    for lg in aloc.longarinas:
        assert all(livre >= 0 for livre in lg.andares), f"andar negativo em {lg}"
        assert all(skus.classe[s] == lg.classe for s in lg.skus)

    # 2. Nenhum container de zona auxiliar excede capacidade e classe respeitada
    ocupacao_container = {}
    ocupacao_regiao = {}
    for item in aloc.bolsao:
        assert skus.classe[item.sku] in area_classes[item.area]
        if item.container is not None:
            ocupacao_container[item.container] = ocupacao_container.get(item.container, 0) + skus.footprint[item.sku]
            # Acesso percorrido é o mesmo do container físico
            c_obj = next(c for c in doc["containers"] if c["id"] == item.container)
            assert item.acessos == tuple(a["edge"] for a in c_obj["access"])
        if item.regiao is not None:
            ocupacao_regiao[item.regiao] = ocupacao_regiao.get(item.regiao, 0) + skus.footprint[item.sku]
    for cid, usado in ocupacao_container.items():
        total = sum(v["bins"] * v["binSize"] for v in cap_container[cid].values())
        assert usado <= total, f"container {cid} excedeu capacidade: {usado} > {total}"
    for area in doc["areas"]:
        for reg in area.get("regions", []):
            cap_reg = sum(
                v["bins"] * v["binSize"]
                for c in doc["containers"] if c["area"] == area["id"] and c.get("region") == reg
                for v in cap_container[c["id"]].values()
            )
            assert ocupacao_regiao.get(reg, 0) <= cap_reg

    # 3. Cada SKU em exatamente um lugar (estante, zona auxiliar, custo fixo, sobra ou sem_area)
    lugares = (
        [s for lg in aloc.longarinas for s in lg.skus]
        + [x.sku for x in aloc.bolsao]
        + list(dict.fromkeys(s for lista in aloc.fixos.values() for s in lista))
        + [s for s, _, _ in aloc.sobra]
        + list(aloc.sem_area)
    )
    assert len(lugares) == len(set(lugares)) == len(skus.classe)
    assert set(lugares) == set(skus.classe)


# ------------------------------------------------------------------ Invariantes e casos de borda
def test_footprint_maior_que_andar_vai_para_sobra_com_aviso(tmp_path):
    gerar_dados(tmp_path, tipos=[("PALLET", 5, ""), ("PALLET", 1, ""), ("CAIXA", 5, ""), ("CAIXA", 1, "")], n_skus=40)
    doc = carregar_fixture("anel")  # PALLET binSize=3, CAIXA binSize=3
    skus = dados.ler_skus(tmp_path / "skus.csv")
    pedidos = dados.ler_pedidos([tmp_path / "pedidos.csv"], skus)
    res = motor.simular(doc, skus, pedidos, iteracoes=10)
    # Nenhum SKU com footprint 5 entrou em estante nem em zona auxiliar
    alocados = {s for lg in res.alocacao.longarinas for s in lg.skus} | {x.sku for x in res.alocacao.bolsao}
    assert all(skus.footprint[s] <= 3 for s in alocados)
    assert all(livre >= 0 for lg in res.alocacao.longarinas for livre in lg.andares)
    sobra_skus = {s for s, _, _ in res.alocacao.sobra}
    assert all(s in sobra_skus for s, f in skus.footprint.items() if f == 5)
    avisos = saida.metricas(res)["avisos"]
    assert any("maior que um andar" in a and "sobra" in a for a in avisos)


def test_sku_gigante_no_fluxo_nao_bloqueia_proximos():
    doc = carregar_fixture("fluxo")  # ZONA_1, ZONA_2, ZONA_3 têm 6 posições cada
    skus = dados.Skus(
        classe={"GIGANTE": "CAIXA", "PEQ1": "CAIXA", "PEQ2": "CAIXA"},
        footprint={"GIGANTE": 20, "PEQ1": 2, "PEQ2": 2},
        marcas={s: frozenset() for s in ("GIGANTE", "PEQ1", "PEQ2")},
        descricao={s: "" for s in ("GIGANTE", "PEQ1", "PEQ2")},
        sem_tipo=0,
    )
    # GIGANTE tem maior densidade para vir antes de PEQ1 e PEQ2
    aloc = empacotar(doc, skus, {"GIGANTE": 1000, "PEQ1": 10, "PEQ2": 5})
    assert [s for s, _, _ in aloc.sobra] == ["GIGANTE"]
    assert [(x.sku, x.regiao) for x in aloc.bolsao] == [("PEQ1", "ZONA_1"), ("PEQ2", "ZONA_1")]


def test_mapa_fisico_e_simulador_concordam_no_rodizio(tmp_path):
    gerar_dados(tmp_path, tipos=[("PALLET", 1, ""), ("CAIXA", 1, "")], n_skus=40)
    doc = carregar_fixture("anel")
    skus = dados.ler_skus(tmp_path / "skus.csv")
    pedidos = dados.ler_pedidos([tmp_path / "pedidos.csv"], skus)
    res = motor.simular(doc, skus, pedidos, iteracoes=10)
    linhas = [x for x in saida.enderecamento(res) if x["destino"] == "bolsao"]
    assert linhas
    for linha in linhas:
        assert linha["bolsao"] == linha["bolsao_na_rota"]
        assert linha["rua"] == linha["rua_na_rota"]


def test_arranjo_guloso_recusa_excedente_de_estantes():
    with pytest.raises(ValueError, match="capacidade"):
        arranjo_guloso(5, {1: 2, 2: 2})
    arranjo = arranjo_guloso(4, {1: 2, 2: 2})
    assert arranjo.tolist() == [1, 1, 2, 2]


def test_mesmo_pedido_em_dois_arquivos_conta_uma_vez(tmp_path):
    skus_csv = tmp_path / "skus.csv"
    skus_csv.write_text("sku,classe,footprint,marcas\n001,PALLET,1,\n002,PALLET,1,\n", encoding="utf-8")
    skus = dados.ler_skus(skus_csv)
    a = tmp_path / "a.csv"
    b = tmp_path / "b.csv"
    a.write_text("pedido,sku\n100,001\n101,001\n", encoding="utf-8")
    b.write_text("pedido,sku\n100,001\n100,002\n102,002\n", encoding="utf-8")
    pedidos = dados.ler_pedidos([a, b], skus)
    assert pedidos.total_filtrado == 3
    assert pedidos.n_pedidos == 3
    assert pedidos.penetracao == {"001": 2, "002": 2}


def test_pedidos_so_de_sobra_informados_nas_metricas(tmp_path):
    # Fixture minimo tem 4 racks (cap=1*3 = 3 posições de PALLET cada -> 4 racks para 4 SKUs de footprint 3)
    # 5º SKU vai para a sobra; pedidos só com o 5º SKU ficam fora da média mas contados em cobertura
    skus_csv = tmp_path / "skus.csv"
    skus_csv.write_text(
        "sku,classe,footprint,marcas\n" + "".join(f"P{i},PALLET,3,\n" for i in range(5)),
        encoding="utf-8",
    )
    ped_csv = tmp_path / "pedidos.csv"
    linhas = ["pedido,sku"]
    for i in range(1050):
        linhas.append(f"{i},P{i % 4}")
    for i in range(1050, 1060):
        linhas.append(f"{i},P4")
    ped_csv.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    skus = dados.ler_skus(skus_csv)
    pedidos = dados.ler_pedidos([ped_csv], skus)
    res = motor.simular(carregar_fixture("minimo"), skus, pedidos, iteracoes=0)
    m = saida.metricas(res)
    assert m["pedidos_ativos"] == 1050
    assert m["entrada"]["pedidos_com_sku"] == 1060
    assert m["cobertura"]["pedidos_sem_sku_alocado"] == 10


def test_comparacao_usa_precisao_total_antes_de_arredondar(monkeypatch):
    # Cenário A = 100.04 m (arredonda 100.0), Cenário B = 100.06 m (arredonda 100.1)
    # Em precisão total: diferença = 0.02 m (arredonda 0.0 m, 0.0%), e NÃO 100.1 - 100.0 = 0.1 m!
    doc = copy.deepcopy(carregar_fixture("anel"))
    doc["placement"]["comparisons"] = [
        {"name": "A", "positions": ["A2", "A2"]},
        {"name": "B", "positions": ["A3", "A3"]},
    ]
    valores = {("A2", "A2"): 100.04, ("A3", "A3"): 100.06}

    class _BuscaFalsa:
        final = ("A2", "A3")
        distancia_final = 99.0

    monkeypatch.setattr(motor, "refinar", lambda av, cand, it, seed: (valores[cand], None))
    linhas = motor._comparar_projetos(None, doc, _BuscaFalsa(), 0, 1)
    assert linhas[0]["diferenca_m"] == 0.0
    assert linhas[1]["diferenca_m"] == 0.0  # round(0.02, 1) == 0.0, não 0.1!
    assert linhas[1]["diferenca_pct"] == 0.0


def test_serpentina_recusa_no_sem_caminho_ate_saida_sem_default_zero():
    """Nenhum default silencioso: nó de rua sem caminho dirigido até exit levanta ValueError."""
    doc = micro_layout(exit_node="H0", last_aisle_even=False)
    # Torna X1, A1, A2, BF2 mão única de ida (sem retorno para H0)
    for e in doc["edges"]:
        e["direction"] = "forward"
    rota = Rota(doc)
    with pytest.raises(ValueError, match="não tem caminho até a saída"):
        rota.compilar(())


# ------------------------------------------------------------------ `corredores`: percursos à mão
def _corredores_dist(pedidos_skus):
    """Distâncias (mm) no layout padrão: P1 -> A01, P2 -> A02, P3 -> A10 (uma longarina por classe); ZE é custo fixo."""
    from picking import rotas

    doc = grafo.carregar(grafo.RAIZ_PROJETO / "galpoes" / "padrao" / "layouts" / "corredores" / "layout.json")
    skus = dados.Skus(
        classe={"P1": "PALLET", "P2": "PRATELEIRA", "P3": "ESCANINHO", "ZE": "PALLET"},
        footprint={"P1": 3, "P2": 10, "P3": 20, "ZE": 3},
        marcas={s: frozenset({"especial"}) if s == "ZE" else frozenset() for s in ("P1", "P2", "P3", "ZE")},
        descricao={s: "" for s in ("P1", "P2", "P3", "ZE")},
        sem_tipo=0,
    )
    n = max(p for p, _ in pedidos_skus) + 1
    pedidos = dados.Pedidos(
        np.array([p for p, _ in pedidos_skus], dtype=np.int64),
        np.array([s for _, s in pedidos_skus], dtype=object),
        n, n, {"P1": 100, "P2": 10, "P3": 1, "ZE": 1}, (),
    )
    aloc = empacotar(doc, skus, {"P1": 100, "P2": 10, "P3": 1, "ZE": 1})
    assert [lg.skus for lg in aloc.longarinas] == [["P1"], ["P2"], ["P3"]]
    av = rotas.construir_avaliador(doc, aloc, pedidos)
    return av.fixar(()).distancias_mm(np.array([1, 2, 10], dtype=np.int64)).tolist()


def test_corredores_pedido_de_uma_rua():
    # P1 em A01: H00->H01 (5 m) + A01 inteira (21,9 m) + volta pela mesma rua (21,9 m) + H01->H00 (5 m) = 53.800 mm;
    # nenhuma outra rua é percorrida (política shortest)
    assert _corredores_dist([(0, "P1")]) == [53800]


def test_corredores_pedido_de_duas_ruas_vizinhas():
    # P1 em A01 e P2 em A02: 5 + 21,9 (desce A01) + 5 (BF02) + 21,9 (sobe A02) + 10 (H02->H00) = 63.800 mm
    assert _corredores_dist([(0, "P1"), (0, "P2")]) == [63800]


def test_corredores_rua_distante():
    # P3 em A10: 50 + 21,9 + 21,9 + 50 = 143.800 mm
    assert _corredores_dist([(0, "P3")]) == [143800]


def test_corredores_custo_fixo_da_zona_especial_soma_15_m():
    # só ZE: 15.000 mm; P1 + ZE: 53.800 + 15.000
    assert _corredores_dist([(0, "ZE"), (1, "P1"), (1, "ZE")]) == [15000, 68800]

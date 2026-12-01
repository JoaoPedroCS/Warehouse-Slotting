"""Empacotamento a partir do grafo em layouts sintéticos."""
import copy

from picking.dados import Skus
from picking.empacotamento import empacotar
from tests.helpers import carregar_fixture


def pequeno():
    classe = {"P": "PALLET", "B": "CAIXA", "G": "CONTEINER", "C": "PALLET"}
    marcas = {s: frozenset() for s in classe} | {"C": frozenset({"especial"})}
    return Skus(classe, {s: 1 for s in classe}, marcas, {}, 0), {s: 1 for s in classe}


def test_classe_sem_area_fica_fora_da_sobra():
    alocacao = empacotar(carregar_fixture("anel"), *pequeno())
    assert alocacao.sem_area == ["G"] and alocacao.sobra == [] and alocacao.fixos == {"especial": ["C"]}
    assert [s for x in alocacao.longarinas for s in x.skus] == ["P"]


def test_sem_custo_fixo_no_grafo_a_marca_e_ignorada():
    documento = carregar_fixture("anel")
    del documento["fixedCosts"]
    alocacao = empacotar(documento, *pequeno())
    assert alocacao.fixos == {}
    assert sorted(s for x in alocacao.longarinas for s in x.skus) == ["C", "P"]


def test_grafo_sem_area_de_estantes():
    documento = copy.deepcopy(carregar_fixture("anel"))
    documento["areas"] = [a for a in documento["areas"] if a["id"] != "estantes"]
    documento["containers"] = [c for c in documento["containers"] if c["area"] != "estantes"]
    del documento["placement"]
    alocacao = empacotar(documento, *pequeno())
    assert alocacao.longarinas == [] and alocacao.sem_area == ["P", "G"]
    assert [x.sku for x in alocacao.bolsao] == ["B"]


def test_rodizio_alinha_andar_fisico_com_grupo_percorrido():
    documento = carregar_fixture("anel")
    classe = {f"C{i}": "CAIXA" for i in range(4)}
    skus = Skus(classe, {s: 3 for s in classe}, {s: frozenset() for s in classe}, {}, 0)
    alocacao = empacotar(documento, skus, {})
    assert [x.acessos for x in alocacao.bolsao] == [("R1",), ("R2",), ("R1",), ("R2",)]
    assert [x.container for x in alocacao.bolsao] == ["R1-F1", "R2-F1", "R1-F1", "R2-F1"]


def test_estantes_respeitam_capacidade_e_geram_sobra_quando_lotam():
    # Fixture `anel`: 12 estantes no grafo menos 2 retiradas na primeira candidata = 10 vagas;
    # cada estante PALLET tem 1 andar de 3 posições. Com 12 SKUs de footprint 3, 10 cabem e 2 sobram.
    documento = carregar_fixture("anel")
    classe = {f"P{i:02d}": "PALLET" for i in range(12)}
    skus = Skus(classe, {s: 3 for s in classe}, {s: frozenset() for s in classe}, {}, 0)
    penetracao = {f"P{i:02d}": 100 - i for i in range(12)}
    alocacao = empacotar(documento, skus, penetracao)
    assert alocacao.vagas_longarinas == 10
    assert len(alocacao.longarinas) == 10
    assert [s for s, _, _ in alocacao.sobra] == ["P10", "P11"]


def test_zona_por_regiao_preenche_zonas_em_ordem_e_gera_sobra():
    # Fixture `fluxo`: 3 regiões (ZONA_1, ZONA_2, ZONA_3), cada uma com 2*3 = 6 posições.
    documento = carregar_fixture("fluxo")
    classe = {f"C{i:02d}": "CAIXA" for i in range(10)}
    skus = Skus(classe, {s: 2 for s in classe}, {s: frozenset() for s in classe}, {}, 0)
    penetracao = {f"C{i:02d}": 100 - i for i in range(10)}
    alocacao = empacotar(documento, skus, penetracao)
    assert [(x.sku, x.regiao) for x in alocacao.bolsao] == [
        ("C00", "ZONA_1"), ("C01", "ZONA_1"), ("C02", "ZONA_1"),
        ("C03", "ZONA_2"), ("C04", "ZONA_2"), ("C05", "ZONA_2"),
        ("C06", "ZONA_3"), ("C07", "ZONA_3"), ("C08", "ZONA_3"),
    ]
    assert [s for s, _, _ in alocacao.sobra] == ["C09"]

"""O motor: três entradas, uma saída, determinismo e erros explicados."""
import ast
import copy
import csv
import json
import subprocess
import sys

import pytest

from picking import dados, grafo, motor, saida
from tests.helpers import FIXTURES, carregar_fixture, gerar_dados

DESTINOS = {"longarina", "bolsao", "custo_fixo", "sobra", "sem_area"}


@pytest.fixture(scope="module")
def entradas(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("entradas")
    gerar_dados(pasta, n_pedidos=1500, n_skus=80, semente=3)
    for nome in ("anel", "fluxo"):
        (pasta / f"{nome}.json").write_text(grafo.canonico(carregar_fixture(nome)), encoding="utf-8")
    return pasta


def rodar(entradas, destino, modelo="anel", *extras, **trocas):
    argumentos = {"--skus": entradas / "skus.csv", "--pedidos": entradas / "pedidos.csv",
                  "--grafo": entradas / f"{modelo}.json", "--saida": destino}
    argumentos.update({f"--{k}": v for k, v in trocas.items()})
    linha = [str(x) for par in argumentos.items() for x in par] + ["--iteracoes", "200", *extras]
    return subprocess.run([sys.executable, "-m", "picking.motor", *linha], cwd=grafo.RAIZ_MOTOR,
                          capture_output=True, text=True)


def ler_saida(destino):
    with open(destino / "enderecamento.csv", encoding="utf-8", newline="") as arquivo:
        linhas = list(csv.DictReader(arquivo))
    return linhas, json.loads((destino / "metricas.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("modelo", ["anel", "fluxo"])
def test_tres_entradas_geram_enderecamento_e_metricas(entradas, tmp_path, modelo):
    resultado = rodar(entradas, tmp_path / "s", modelo)
    assert resultado.returncode == 0, resultado.stderr
    assert "final" in resultado.stdout
    assert sorted(p.name for p in (tmp_path / "s").iterdir()) == ["enderecamento.csv", "metricas.json"]
    linhas, m = ler_saida(tmp_path / "s")
    assert list(linhas[0]) == saida.COLUNAS

    skus = dados.ler_skus(entradas / "skus.csv")
    assert sorted(x["sku"] for x in linhas) == sorted(skus.classe)
    assert {x["destino"] for x in linhas} <= DESTINOS
    for x in linhas:
        assert x["classe"] == skus.classe[x["sku"]] and x["descricao"] == f"Item {x['sku']}"
        if x["destino"] == "longarina":
            assert x["rua"] and x["longarina"] and x["lado"] in ("ímpar", "par", "único") and x["container"]
        if x["destino"] == "bolsao" and modelo == "anel":
            assert x["bolsao"] and x["bloco"] and x["rua"] and x["rua_na_rota"] and x["container"]
        if x["destino"] == "bolsao" and modelo == "fluxo":
            assert x["regiao"] in ("ZONA_1", "ZONA_2", "ZONA_3") and x["entre_ruas"]
        if x["destino"] == "sem_area":
            assert x["classe"] == "CONTEINER"

    candidatas = grafo.candidatas(grafo.carregar(entradas / f"{modelo}.json"))
    assert len(m["ranking_guloso"]) == len(candidatas)
    d = m["distancias_m"]
    assert d["final"] <= d["guloso"] <= m["ranking_guloso"][-1]["distancia_m"]
    c = m["componentes_m"]
    soma = c["ruas"] + c["travessias"] + sum(c["excursoes"].values()) + sum(c["custos_fixos"].values())
    assert abs(soma - d["final"]) < 1e-9
    por_destino = {k: sum(x["destino"] == k for x in linhas) for k in DESTINOS}
    assert m["cobertura"]["skus_no_layout"] == por_destino["longarina"] + por_destino["bolsao"]
    assert m["cobertura"]["skus_sobra"] == por_destino["sobra"]
    assert m["cobertura"]["skus_sem_area"] == por_destino["sem_area"]
    assert m["cobertura"]["skus_em_custo_fixo"] == por_destino["custo_fixo"]
    assert 0 < m["cobertura"]["pct_pares_pedido_sku_atendidos"] <= 100
    ocupacao = m["ocupacao"]["longarinas"]
    assert ocupacao["usadas"] == sum(r["usadas"] for r in ocupacao["por_rua"]) <= ocupacao["disponiveis"]
    assert all(r["usadas"] <= r["disponiveis"] for r in ocupacao["por_rua"])
    assert all(a["posicoes_ocupadas"] <= a["posicoes"] for a in m["ocupacao"]["areas"].values())
    assert m["entrada"]["pedidos_com_sku"] == 1500
    assert any("CONTEINER" in aviso for aviso in m["avisos"])
    if modelo == "anel":
        assert [x["nome"] for x in m["comparacao"]] == ["Na rua 2"]


def test_repetir_da_os_mesmos_bytes(entradas, tmp_path):
    for nome in ("a", "b"):
        assert rodar(entradas, tmp_path / nome, "anel", "--seed", "7").returncode == 0
    for arquivo in ("enderecamento.csv", "metricas.json"):
        assert (tmp_path / "a" / arquivo).read_bytes() == (tmp_path / "b" / arquivo).read_bytes()
    parametros = ler_saida(tmp_path / "a")[1]["parametros"]
    assert parametros["iteracoes"] == 200 and parametros["semente"] == 7


def simular(documento, pasta, **opcoes):
    skus = dados.ler_skus(pasta / "skus.csv")
    return motor.simular(documento, skus, dados.ler_pedidos([pasta / "pedidos.csv"], skus),
                         iteracoes=50, **opcoes)


@pytest.mark.parametrize("mudanca", [
    lambda d: d["route"].update(lastAisleEven=not d["route"]["lastAisleEven"]),
    lambda d: [e.update(lengthMm=e["lengthMm"] + 500) for e in d["edges"] if e["id"] == "X2"],
    lambda d: [e.update(lengthMm=e["lengthMm"] + 500) for e in d["edges"] if e["kind"] == "aisle"],
    lambda d: d["fixedCosts"][0].update(costMm=d["fixedCosts"][0]["costMm"] + 1000),
], ids=["paridade_final", "travessia", "rua", "custo_fixo"])
def test_mudar_o_grafo_muda_o_resultado_sem_mudar_codigo(entradas, mudanca):
    original = carregar_fixture("anel")
    alterado = copy.deepcopy(original)
    mudanca(alterado)
    assert simular(alterado, entradas).busca.distancia_final != simular(original, entradas).busca.distancia_final


@pytest.mark.parametrize("pedidos, aceito", [(1000, False), (1001, True)])
def test_o_historico_precisa_de_mais_de_1000_pedidos(tmp_path, pedidos, aceito):
    gerar_dados(tmp_path, n_pedidos=pedidos)
    (tmp_path / "anel.json").write_text(grafo.canonico(carregar_fixture("anel")), encoding="utf-8")
    resultado = rodar(tmp_path, tmp_path / "s")
    assert (resultado.returncode == 0) is aceito, resultado.stderr
    if not aceito:
        assert "1000 pedidos" in resultado.stderr and "mais de 1000" in resultado.stderr
        assert not (tmp_path / "s").exists()


def falha(resultado, destino, *trechos):
    assert resultado.returncode == 1, resultado.stdout
    assert resultado.stderr.startswith("erro: ") and "Traceback" not in resultado.stderr
    for trecho in trechos:
        assert trecho in resultado.stderr
    assert not destino.exists()


def test_grafo_invalido_e_explicado(entradas, tmp_path):
    ruim = tmp_path / "ruim.json"
    ruim.write_bytes((FIXTURES / "invalid" / "id_duplicado.json").read_bytes())
    falha(rodar(entradas, tmp_path / "s", grafo=ruim), tmp_path / "s", "id.duplicate", "/nodes/2/id")


def test_politica_shortest_e_simulada_pela_cli(entradas, tmp_path):
    livre = FIXTURES / "valid" / "livre.json"
    resultado = rodar(entradas, tmp_path / "s", grafo=livre)
    assert resultado.returncode == 0, resultado.stderr
    assert (tmp_path / "s" / "metricas.json").is_file()


@pytest.mark.parametrize("opcao", ["skus", "pedidos", "grafo"])
def test_arquivo_ausente_e_nomeado(entradas, tmp_path, opcao):
    falha(rodar(entradas, tmp_path / "s", **{opcao: tmp_path / "nao_existe"}), tmp_path / "s", "nao_existe")


def test_nenhum_sku_no_layout_e_explicado(tmp_path):
    gerar_dados(tmp_path, tipos=["CONTEINER"])
    with pytest.raises(ValueError, match="nenhum pedido tem SKU alocado"):
        simular(carregar_fixture("anel"), tmp_path)


@pytest.mark.parametrize("tipos, longarinas", [(["CAIXA"], 0), (["CAIXA"] * 79 + ["PALLET"], 1)],
                         ids=["sem_estante", "uma_estante"])
def test_busca_com_poucas_longarinas(tmp_path, tipos, longarinas):
    gerar_dados(tmp_path, tipos=tipos, n_skus=len(tipos))
    resultado = simular(carregar_fixture("anel"), tmp_path)
    assert len(resultado.alocacao.longarinas) == longarinas
    assert resultado.busca.distancia_final == resultado.busca.distancia_gulosa


def test_layout_fixo_sem_posicoes_candidatas(tmp_path):
    gerar_dados(tmp_path, tipos=[("PALLET", 1, ""), ("PRATELEIRA", 1, "")], n_skus=10)
    resultado = simular(carregar_fixture("minimo"), tmp_path)
    metricas = saida.metricas(resultado)
    assert metricas["candidata_final"] == [] and len(metricas["ranking_guloso"]) == 1
    assert metricas["comparacao"] == []


def test_candidatas_demais_dao_erro_em_vez_de_travar(entradas, monkeypatch):
    def listar_tudo(_):
        raise AssertionError("listou todas as candidatas antes de conferir o tamanho")

    monkeypatch.setattr(grafo, "candidatas", listar_tudo)
    documento = copy.deepcopy(carregar_fixture("anel"))
    documento["placement"]["ports"] = [f"P{i}" for i in range(12)]
    documento["placement"]["maxPerPosition"] = 12
    documento["placement"]["positions"] = [{"id": f"POS{i}", "edge": "A2"} for i in range(20)]
    monkeypatch.setattr(grafo, "validar", lambda _: [])
    with pytest.raises(ValueError, match="candidatas demais"):
        simular(documento, entradas)


def test_footprint_maior_que_o_andar_vira_aviso(tmp_path):
    gerar_dados(tmp_path, tipos=[("PALLET", 5, ""), ("CAIXA", 1, "")])
    avisos = saida.metricas(simular(carregar_fixture("anel"), tmp_path))["avisos"]
    assert any("maior que um andar" in a for a in avisos)


def nomes_e_textos(arquivo):
    """Identificadores e textos do código, sem comentários nem docstrings."""
    arvore = ast.parse(arquivo.read_text(encoding="utf-8"))
    documentacao = {no.body[0].value for no in ast.walk(arvore)
                    if isinstance(no, (ast.Module, ast.ClassDef, ast.FunctionDef))
                    and no.body and isinstance(no.body[0], ast.Expr) and isinstance(no.body[0].value, ast.Constant)}
    for no in ast.walk(arvore):
        if isinstance(no, ast.Constant) and isinstance(no.value, str) and no not in documentacao:
            yield no.value
        for atributo in ("id", "name", "attr", "module"):
            if isinstance(getattr(no, atributo, None), str):
                yield getattr(no, atributo)


def test_o_motor_nao_tem_codigo_especifico_por_layout():
    proibidos = ["anel", "baseline", "carregar_geometria", "cross_aisle"]
    for arquivo in sorted((grafo.RAIZ_MOTOR / "picking").rglob("*.py")):
        if arquivo.name == "cli.py":
            continue
        achados = {p for texto in nomes_e_textos(arquivo) for p in proibidos if p in texto.lower()}
        assert not achados, f"{arquivo.relative_to(grafo.RAIZ_MOTOR)}: {achados}"


def test_empate_exato_fica_com_a_primeira_candidata_declarada(tmp_path):
    gerar_dados(tmp_path, tipos=[("PALLET", 1, "")], n_skus=4)
    (tmp_path / "pedidos.csv").write_text(
        "pedido,sku\n" + "".join(f"P{i},K000\n" for i in range(1200)), encoding="utf-8")
    resultado = simular(carregar_fixture("fluxo"), tmp_path)
    busca = resultado.busca
    assert len({d for d, _ in busca.ranking_guloso}) == 1
    assert [c for _, c in busca.ranking_guloso] == busca.candidatas
    assert busca.gulosa == busca.final == busca.candidatas[0]


def test_dois_custos_fixos_na_mesma_marca_nao_repetem_o_sku(tmp_path):
    gerar_dados(tmp_path)
    documento = carregar_fixture("anel")
    documento["fixedCosts"].append({"id": "doca", "skuFlag": "especial", "costMm": 1000})
    resultado = simular(documento, tmp_path)
    linhas = saida.enderecamento(resultado)
    assert len(linhas) == len({x["sku"] for x in linhas}) == len(resultado.skus.classe)
    fixas = [x for x in linhas if x["destino"] == "custo_fixo"]
    assert fixas and {x["custo_fixo"] for x in fixas} == {"zona-especial, doca"}
    custos = saida.metricas(resultado)["componentes_m"]["custos_fixos"]
    assert custos["zona-especial"] > custos["doca"] > 0


def test_comprimentos_absurdos_dao_erro_em_vez_de_estourar_a_soma(entradas):
    documento = carregar_fixture("anel")
    for aresta in documento["edges"]:
        if aresta["kind"] == "aisle":
            aresta["lengthMm"] = 2**52
    with pytest.raises(ValueError, match="grandes demais"):
        simular(documento, entradas)

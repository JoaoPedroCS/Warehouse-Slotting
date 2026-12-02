"""Contrato do grafo no lado Python: fixtures compartilhadas e schema 2.0.0 congelado."""
import copy
import hashlib
import itertools
import json
import random
import re
import time

import pytest

from picking import grafo

RAIZ_MOTOR = grafo.RAIZ_MOTOR
RAIZ_PROJETO = grafo.RAIZ_PROJETO
FIXTURES = RAIZ_MOTOR / "schema" / "fixtures"
VALIDAS = sorted((FIXTURES / "valid").glob("*.json"))
INVALIDAS = sorted((FIXTURES / "invalid").glob("*.json"))
ESPERADO = json.loads((FIXTURES / "expected.json").read_text(encoding="utf-8"))
LAYOUTS_PADRAO = [
    RAIZ_PROJETO / "galpoes" / "padrao" / "layouts" / nome / "layout.json"
    for nome in ("corredores", "corredores_transversal", "pequeno")
]


def erros_de(bruto):
    documento, erros = grafo.ler(bruto)
    return erros or grafo.validar(documento)


def pares(erros):
    return sorted({(e.codigo, e.caminho) for e in erros})


@pytest.mark.parametrize("arquivo", VALIDAS, ids=lambda p: p.stem)
def test_fixture_valida_passa_e_regrava_os_mesmos_bytes(arquivo):
    bruto = arquivo.read_bytes()
    assert pares(erros_de(bruto)) == []
    documento, _ = grafo.ler(bruto)
    assert grafo.canonico(documento).encode("utf-8") == bruto


@pytest.mark.parametrize("arquivo", INVALIDAS, ids=lambda p: p.stem)
def test_fixture_invalida_da_exatamente_os_erros_esperados(arquivo):
    erros = erros_de(arquivo.read_bytes())
    assert pares(erros) == sorted((c, p) for c, p in ESPERADO[arquivo.stem])
    assert all(e.mensagem for e in erros)


def test_toda_invalida_tem_esperado_e_vice_versa():
    assert VALIDAS and [p.stem for p in INVALIDAS] == sorted(ESPERADO)


def test_fixture_volta_ao_inicio_valida_com_entry_igual_a_exit():
    documento = grafo.carregar(FIXTURES / "valid" / "volta_inicio.json")
    assert documento["route"]["entry"] == documento["route"]["exit"] == "H0"


@pytest.mark.parametrize("arquivo", LAYOUTS_PADRAO, ids=lambda p: p.parent.name)
def test_layouts_galpao_padrao_validam_com_volta_ao_inicio_e_sao_canonicos(arquivo):
    bruto = arquivo.read_bytes()
    assert pares(erros_de(bruto)) == []
    documento, _ = grafo.ler(bruto)
    assert documento["format"] == "picking-graph"
    assert documento["version"] == "2.0"
    assert documento["route"]["exit"] == documento["route"]["entry"]
    assert grafo.canonico(documento).encode("utf-8") == bruto
    if arquivo.parent.name == "livre":
        assert documento["route"]["policy"] == "shortest"
        assert all(e["kind"] != "excursion" for e in documento["edges"])
        assert all("lengthMm" not in e for e in documento["edges"])


def test_schema_congelado_bate_com_versions_json():
    versoes = json.loads((RAIZ_MOTOR / "schema" / "VERSIONS.json").read_text(encoding="utf-8"))
    obtido = hashlib.sha256((RAIZ_MOTOR / "schema" / "graph.schema.json").read_bytes()).hexdigest()
    assert obtido == versoes["2.0.0"]
    assert list(versoes)[-1] == "2.0.0"


def test_todo_codigo_da_especificacao_tem_fixture():
    tabela = (RAIZ_MOTOR / "schema" / "grafo.md").read_text(encoding="utf-8").split("## Erros")[1].split("##")[0]
    codigos = set()
    for linha in tabela.splitlines():
        if linha.startswith("| `"):
            codigos |= set(re.findall(r"`([a-z]+\.[A-Za-z_<>]+)`", linha.split("|")[1]))
    codigos.discard("schema.<palavra>")
    cobertos = {c for erros in ESPERADO.values() for c, _ in erros}
    assert len(codigos) > 35
    assert codigos - cobertos == set()
    assert {c for c in cobertos if not c.startswith("schema.")} - codigos == set()


def test_ordem_das_chaves_nao_muda_a_forma_canonica():
    def embaralhar(v, rng):
        if isinstance(v, dict):
            chaves = list(v)
            rng.shuffle(chaves)
            return {k: embaralhar(v[k], rng) for k in chaves}
        return [embaralhar(x, rng) for x in v] if isinstance(v, list) else v

    for arquivo in VALIDAS:
        original = json.loads(arquivo.read_text(encoding="utf-8"))
        assert grafo.canonico(embaralhar(original, random.Random(7))) == arquivo.read_text(encoding="utf-8")


def test_inteiro_escrito_com_ponto_e_aceito_e_regravado_sem_ponto():
    original = (FIXTURES / "valid" / "minimo.json").read_text(encoding="utf-8")
    com_ponto = original.replace('"x": 3000,', '"x": 3000.0,', 1)
    assert com_ponto != original
    assert pares(erros_de(com_ponto)) == []
    assert grafo.canonico(grafo.ler(com_ponto)[0]) == original


def test_bom_e_aceito_e_nao_volta_na_gravacao():
    bruto = (FIXTURES / "valid" / "minimo.json").read_bytes()
    documento, erros = grafo.ler(b"\xef\xbb\xbf" + bruto)
    assert erros == [] and grafo.canonico(documento).encode("utf-8") == bruto


@pytest.mark.parametrize("bruto", [b"\xff\xfe\x00", '{"a": "\\ud800"}', "[" * 100000, '{"a": -Infinity}'],
                         ids=["bytes_nao_utf8", "surrogate_solto", "aninhado_demais", "infinito"])
def test_entrada_hostil_vira_erro_com_codigo(bruto):
    assert pares(erros_de(bruto)) == [("json.invalid", "")]


@pytest.mark.parametrize("documento", [None, 3, "texto", [], {}, {"format": "picking-graph", "version": 2}])
def test_documento_sem_forma_de_grafo_so_gera_erros(documento):
    erros = grafo.validar(documento)
    assert erros and all(e.codigo.startswith("schema.") for e in erros)


@pytest.mark.parametrize("versao", ["1.0", "1.9", "3.0"])
def test_versao_maior_desconhecida_recusada_com_mensagem_clara(versao):
    (erro,) = grafo.validar({"format": "picking-graph", "version": versao})
    assert erro.codigo == "version.unsupported" and erro.caminho == "/version"
    assert versao in erro.mensagem and "2.x" in erro.mensagem


@pytest.mark.parametrize("marca, valida", [
    ("especial", True),
    ("zona_fria-2", True),
    ("1invalida", False),
    ("com espaco", False),
    ("", False),
])
def test_fixed_cost_sku_flag_aceita_marca_generica(marca, valida):
    doc = copy.deepcopy(grafo.carregar(FIXTURES / "valid" / "anel.json"))
    doc["fixedCosts"][0]["skuFlag"] = marca
    erros = grafo.validar(doc)
    assert (erros == []) is valida


def test_carregar_levanta_com_a_lista_de_erros():
    assert grafo.carregar(FIXTURES / "valid" / "anel.json")["format"] == "picking-graph"
    with pytest.raises(grafo.GrafoInvalido) as erro:
        grafo.carregar(FIXTURES / "invalid" / "id_duplicado.json")
    assert ("id.duplicate", "/nodes/2/id") in pares(erro.value.erros)
    assert "/nodes/2/id" in str(erro.value)


def test_candidatas_na_ordem_da_combinacao_com_repeticao():
    posicoes = [{"id": f"A{i}"} for i in (2, 3, 4, 5)]
    documento = {"placement": {"ports": ["P1", "P2"], "maxPerPosition": 2, "positions": posicoes}}
    esperadas = [(f"A{a}", f"A{b}") for a in (2, 3, 4, 5) for b in (2, 3, 4, 5) if a <= b]
    assert grafo.candidatas(documento) == esperadas and len(esperadas) == 10
    documento["placement"]["maxPerPosition"] = 1
    assert grafo.candidatas(documento) == [c for c in esperadas if c[0] != c[1]]
    assert grafo.candidatas({}) == [()]


def posicionamento(posicoes, portas, maximo):
    return {"placement": {"ports": [f"P{i}" for i in range(portas)], "maxPerPosition": maximo,
                          "positions": [{"id": f"A{i}"} for i in range(posicoes)]}}


@pytest.mark.parametrize("posicoes", [1, 2, 4, 6])
def test_candidatas_contagem_e_primeira_batem_com_a_forca_bruta(posicoes):
    for portas in range(1, 6):
        for maximo in range(1, 4):
            if maximo * posicoes < portas:
                continue
            documento = posicionamento(posicoes, portas, maximo)
            ids = [p["id"] for p in documento["placement"]["positions"]]
            esperadas = [c for c in itertools.combinations_with_replacement(ids, portas)
                         if max(c.count(x) for x in c) <= maximo]
            assert grafo.candidatas(documento) == esperadas
            assert grafo.contar_candidatas(documento) == len(esperadas)
            assert grafo.primeira_candidata(documento) == esperadas[0]
    assert grafo.contar_candidatas({}) == 1 and grafo.primeira_candidata({}) == ()


def test_candidatas_nao_percorrem_as_combinacoes_invalidas():
    """40 posições e 40 estruturas, uma por posição: há uma candidata entre 10^22 combinações com repetição."""
    inicio = time.perf_counter()
    unica = posicionamento(40, 40, 1)
    assert grafo.contar_candidatas(unica) == 1
    assert grafo.candidatas(unica) == [grafo.primeira_candidata(unica)]
    assert time.perf_counter() - inicio < 5


# --- Geometria do galpão `corredores` ---------------------------------------------

def _corredores():
    return json.loads(LAYOUTS_PADRAO[0].read_text(encoding="utf-8"))


def _retangulo(doc, c):
    tipo = next(t for t in doc["containerTypes"] if t["id"] == c["type"])
    largura, altura = (tipo["depthMm"], tipo["lengthMm"]) if c.get("rotation", 0) % 180 else (tipo["lengthMm"], tipo["depthMm"])
    return c["x"], c["y"], c["x"] + largura, c["y"] + altura


def test_corredores_sem_sobreposicao():
    doc = _corredores()
    rets = [_retangulo(doc, c) for c in doc["containers"]]
    assert len(rets) == 140
    for (ax0, ay0, ax1, ay1), (bx0, by0, bx1, by1) in itertools.combinations(rets, 2):
        assert not (min(ax1, bx1) > max(ax0, bx0) and min(ay1, by1) > max(ay0, by0))


def test_corredores_rua_livre_padrao():
    doc = _corredores()
    nos = {n["id"]: n for n in doc["nodes"]}
    ruas = {e["id"]: e for e in doc["edges"] if e["kind"] == "aisle"}
    assert len(ruas) == 10
    for rua in ruas.values():
        a, b = nos[rua["from"]], nos[rua["to"]]
        assert a["x"] == b["x"] and abs(b["y"] - a["y"]) == 21900
    for c in doc["containers"]:
        rua = ruas[c["access"][0]["edge"]]
        x0, _, x1, _ = _retangulo(doc, c)
        x = nos[rua["from"]]["x"]
        assert min(abs(x - x0), abs(x - x1)) == 1500 and x0 < x1 and not (x0 < x < x1)


def test_corredores_corredor_livre():
    doc = _corredores()
    for c in doc["containers"]:
        _, y0, _, y1 = _retangulo(doc, c)
        assert y0 >= 1500 and 21900 - y1 >= 1500


def test_corredores_sem_estrutura_solta():
    doc = _corredores()
    assert not any(e["kind"] == "excursion" for e in doc["edges"])
    assert "placement" not in doc
    ligados = {e["from"] for e in doc["edges"]} | {e["to"] for e in doc["edges"]}
    assert {n["id"] for n in doc["nodes"]} == ligados
    rota = {e["id"] for e in doc["edges"] if e["kind"] == "aisle"}
    assert all(c["access"][0]["edge"] in rota for c in doc["containers"])

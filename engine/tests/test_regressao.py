"""Regressão do motor contra o retrato congelado em `engine/tests/reference/`."""
import copy
import hashlib
import json

import pytest

from picking import dados, grafo, motor, saida
from tests.conftest import RAIZ_PROJETO, REFERENCIA
from tests.helpers import carregar_fixture, comparar, converter, gerar_dados

FIXTURES_SINTETICAS = {"anel": "anel", "fluxo": "fluxo"}
LAYOUTS_PADRAO = ("aisles",)


def ler_referencia(relativo: str) -> dict:
    return json.loads((REFERENCIA / relativo).read_text(encoding="utf-8"))


def empacotar_retrato_padrao(layout_nome: str, resultado, enderecos=None, metricas=None) -> dict:
    enderecos = saida.enderecamento(resultado) if enderecos is None else enderecos
    metricas = saida.metricas(resultado) if metricas is None else metricas
    end_csv = saida.texto_csv(enderecos)
    return {
        "formato": 2,
        "layout": layout_nome,
        "metricas": json.loads(json.dumps(metricas, allow_nan=False)),
        "enderecamento_sha256": hashlib.sha256(end_csv.encode("utf-8")).hexdigest(),
        "enderecamento_linhas": len(enderecos),
    }


@pytest.fixture(scope="session")
def padrao_resultados():
    skus = dados.ler_skus(RAIZ_PROJETO / "warehouses" / "default" / "skus.csv")
    pedidos = dados.ler_pedidos([RAIZ_PROJETO / "synthetic" / "orders" / "default.csv"], skus)
    return {
        nome: motor.simular(
            grafo.carregar(RAIZ_PROJETO / "warehouses" / "default" / "layouts" / nome / "layout.json"),
            skus,
            pedidos,
            iteracoes=500,
            semente=1,
        )
        for nome in LAYOUTS_PADRAO
    }


@pytest.mark.parametrize("layout_nome", LAYOUTS_PADRAO)
def test_regressao_galpao_padrao(padrao_resultados, layout_nome):
    esperado = ler_referencia(f"default/{layout_nome}.json")
    obtido = empacotar_retrato_padrao(layout_nome, padrao_resultados[layout_nome])
    relatorio = comparar(esperado, obtido)
    assert relatorio.ok, str(relatorio)


@pytest.mark.parametrize("layout_nome", LAYOUTS_PADRAO)
def test_regressao_galpao_padrao_detecta_adulteracao(padrao_resultados, layout_nome):
    res = padrao_resultados[layout_nome]
    esperado = ler_referencia(f"default/{layout_nome}.json")
    enderecos, metricas = saida.enderecamento(res), saida.metricas(res)

    def divergencias(e=enderecos, m=metricas):
        return [d.caminho for d in comparar(esperado, empacotar_retrato_padrao(layout_nome, res, e, m)).divergencias]

    assert divergencias() == []
    outras = copy.deepcopy(metricas)
    outras["distancias_m"]["final"] += 6e-5
    assert "metricas.distancias_m.final" in divergencias(m=outras)

    trocados = copy.deepcopy(enderecos)
    trocados[0]["sku"] = "SKU-ADULTERADO"
    assert "enderecamento_sha256" in divergencias(e=trocados)


@pytest.fixture(scope="session")
def sinteticos(tmp_path_factory):
    pasta = tmp_path_factory.mktemp("retrato_sintetico")
    skus_csv, pedidos_csv = gerar_dados(pasta)
    skus = dados.ler_skus(skus_csv)
    pedidos = dados.ler_pedidos([pedidos_csv], skus)
    return {
        modelo: motor.simular(carregar_fixture(fixture), skus, pedidos, iteracoes=300, semente=1)
        for modelo, fixture in FIXTURES_SINTETICAS.items()
    }


@pytest.mark.parametrize("modelo", ["anel", "fluxo"])
def test_regressao_sintetica(sinteticos, modelo):
    relatorio = comparar(ler_referencia(f"synthetic/{modelo}.json"), converter(sinteticos[modelo], modelo))
    assert relatorio.ok, str(relatorio)


@pytest.mark.parametrize("modelo", ["anel", "fluxo"])
def test_regressao_sintetica_detecta_adulteracao(sinteticos, modelo):
    resultado = sinteticos[modelo]
    esperado = ler_referencia(f"synthetic/{modelo}.json")
    enderecos, metricas = saida.enderecamento(resultado), saida.metricas(resultado)

    def divergencias(e=enderecos, m=metricas):
        return [d.caminho for d in comparar(esperado, converter(resultado, modelo, e, m)).divergencias]

    assert divergencias() == []
    outras = copy.deepcopy(metricas)
    outras["distancias_m"]["final"] += 6e-5
    assert "distancias.ideal" in divergencias(m=outras)
    outras = copy.deepcopy(metricas)
    outras["ranking_guloso"][0], outras["ranking_guloso"][1] = (
        outras["ranking_guloso"][1], outras["ranking_guloso"][0]
    )
    assert any(c.startswith("ranking") for c in divergencias(m=outras))
    trocados = copy.deepcopy(enderecos)
    primeiro = next(x for x in trocados if x["destino"] == "bolsao")
    if modelo == "anel":
        primeiro["bloco"] += 1
        assert any(c.startswith("mapa_fisico") for c in divergencias(e=trocados))
    else:
        primeiro["regiao"] = "ZONA_3" if primeiro["regiao"] != "ZONA_3" else "ZONA_1"
        assert any(c.startswith("zona") for c in divergencias(e=trocados))

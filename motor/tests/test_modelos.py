"""Testes de modelos plugáveis (`picking.busca_local`) e despacho de rotas (`picking.rotas`)."""
import pytest

from picking import dados, motor, rotas, saida
from picking.busca_local import MODELO_PADRAO, listar_modelos, obter_modelo
from picking.empacotamento import empacotar
from tests.helpers import carregar_fixture, gerar_dados


def test_listar_modelos_contem_busca_local_e_guloso():
    disponiveis = listar_modelos()
    assert isinstance(disponiveis, tuple)
    assert set(disponiveis) >= {"busca_local", "guloso"}
    assert MODELO_PADRAO == "busca_local"


def test_modelo_desconhecido_falha_listando_opcoes():
    with pytest.raises(dados.EntradaInvalida) as exc:
        obter_modelo("inexistente")
    mensagem = str(exc.value)
    assert "inexistente" in mensagem
    assert "busca_local" in mensagem
    assert "guloso" in mensagem


def test_modelo_guloso_roda_zero_iteracoes_e_distancia_final_igual_gulosa(tmp_path):
    skus_csv, pedidos_csv = gerar_dados(tmp_path)
    skus = dados.ler_skus(skus_csv)
    pedidos = dados.ler_pedidos([pedidos_csv], skus)
    documento = carregar_fixture("anel")

    resultado = motor.simular(documento, skus, pedidos, iteracoes=200, semente=1, modelo="guloso")
    assert resultado.modelo == "guloso"
    assert resultado.busca.iteracoes == 0
    assert resultado.busca.distancia_final <= resultado.busca.distancia_gulosa + 1e-12
    metricas = saida.metricas(resultado)
    assert metricas["parametros"]["modelo"] == "guloso"


def test_modelo_busca_local_melhora_ou_iguala_guloso(tmp_path):
    skus_csv, pedidos_csv = gerar_dados(tmp_path)
    skus = dados.ler_skus(skus_csv)
    pedidos = dados.ler_pedidos([pedidos_csv], skus)
    documento = carregar_fixture("anel")

    res_guloso = motor.simular(documento, skus, pedidos, iteracoes=200, semente=1, modelo="guloso")
    res_local = motor.simular(documento, skus, pedidos, iteracoes=200, semente=1, modelo="busca_local")
    assert res_local.modelo == "busca_local"
    assert res_local.busca.distancia_final <= res_guloso.busca.distancia_final


def test_politica_desconhecida_rejeitada_com_mensagem_clara():
    with pytest.raises(dados.EntradaInvalida) as exc_rota:
        rotas.verificar_politica("inexistente")
    assert "inexistente" in str(exc_rota.value)
    assert "serpentine" in str(exc_rota.value)
    assert "shortest" in str(exc_rota.value)


def test_arranjo_ingenuo_reproduz_distancia_ingenua(tmp_path):
    skus_csv, pedidos_csv = gerar_dados(tmp_path)
    skus = dados.ler_skus(skus_csv)
    pedidos = dados.ler_pedidos([pedidos_csv], skus)
    res = motor.simular(carregar_fixture("anel"), skus, pedidos, iteracoes=200, semente=1)
    busca = res.busca
    fixada = res.avaliador.fixar(busca.ingenua)
    assert fixada.avaliar(busca.arranjo_ingenuo)[0] == busca.distancia_ingenua

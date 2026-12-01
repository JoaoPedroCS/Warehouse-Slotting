"""Serpentina do grafo conferida contra força bruta independente."""
import copy

import numpy as np
import pytest

from picking.dados import Pedidos
from picking.empacotamento import Alocacao, Longarina
from picking.rotas.serpentina import Avaliador, Rota, passagens_e_fim_serpentina, tabela_serpentina
from tests.helpers import carregar_fixture


def forca_bruta_serpentina(n: int, ultima_par: bool) -> np.ndarray:
    """Caminha o S rua a rua (1..n) com sentido alternado fixo (ímpar: frente->fundo, par: fundo->frente),
    partindo da frente (lado 0) e minimizando o nº de travessias para visitar todas as ruas da máscara."""
    tabela = np.zeros(1 << n, dtype=np.int64)
    lado_alvo = (n % 2) if ultima_par else (1 - (n % 2))
    for mascara in range(1, 1 << n):
        dp = {0: 0}
        for rua in range(1, n + 1):
            precisa = bool(mascara & (1 << (rua - 1)))
            lado_entrada = 0 if rua % 2 == 1 else 1
            proximo = {}
            for lado, custo in dp.items():
                if not precisa and (lado not in proximo or custo < proximo[lado]):
                    proximo[lado] = custo
                if lado == lado_entrada:
                    outro = 1 - lado
                    if outro not in proximo or custo + 1 < proximo[outro]:
                        proximo[outro] = custo + 1
            dp = proximo
        tabela[mascara] = dp[lado_alvo] if lado_alvo in dp else min(dp.values())
    return tabela


@pytest.mark.parametrize("ultima_par", [False, True])
def test_tabela_bate_com_forca_bruta_nas_1024_combinacoes(ultima_par):
    tabela = tabela_serpentina(10, ultima_par)
    esperada = forca_bruta_serpentina(10, ultima_par)
    assert len(tabela) == 1024 and tabela[0] == 0
    assert np.array_equal(tabela, esperada)


@pytest.mark.parametrize("n", [1, 2, 4, 5, 6])
@pytest.mark.parametrize("ultima_par", [False, True])
def test_tabela_bate_com_forca_bruta_em_varios_tamanhos(n, ultima_par):
    assert np.array_equal(tabela_serpentina(n, ultima_par), forca_bruta_serpentina(n, ultima_par))


def um_pedido_por_mascara(n: int):
    """Pedido m visita exatamente as ruas da máscara m: o SKU Rk fica na longarina k-1, na rua k."""
    mascaras = range(1, 1 << n)
    linhas = [(indice, f"R{k}") for indice, mascara in enumerate(mascaras)
              for k in range(1, n + 1) if mascara >> (k - 1) & 1]
    pedidos = Pedidos(np.array([i for i, _ in linhas], dtype=np.int64),
                      np.array([s for _, s in linhas], dtype=object), len(mascaras), len(mascaras), {}, ())
    alocacao = Alocacao(longarinas=[Longarina("PALLET", [f"R{k}"], 1, [0]) for k in range(1, n + 1)])
    return mascaras, pedidos, alocacao


def test_media_e_a_soma_inteira_dos_pedidos_ativos():
    documento = carregar_fixture("fluxo")
    mascaras, pedidos, alocacao = um_pedido_por_mascara(3)
    fixo = Avaliador(Rota(documento), alocacao, pedidos).fixar(("G1",))
    distancias = fixo.distancias_mm(np.arange(1, 4))
    assert distancias.dtype == np.int64
    media, ativos = fixo.avaliar(np.arange(1, 4))
    assert ativos == len(mascaras) and media == int(distancias.sum()) / len(mascaras) / 1000


def test_distancias_por_mascara_batem_com_percurso_entrada_a_saida():
    documento = copy.deepcopy(carregar_fixture("anel"))
    documento["route"]["exit"] = documento["route"]["entry"]
    mascaras, pedidos, alocacao = um_pedido_por_mascara(4)
    rota = Rota(documento)
    fixo = Avaliador(rota, alocacao, pedidos).fixar(("A2", "A2"))
    distancias = fixo.distancias_mm(np.arange(1, 5))
    tabela = forca_bruta_serpentina(4, documento["route"]["lastAisleEven"])
    # Com entry == exit == H0, o horizontal é ida e volta até r_fim (2 * horizontal[r_fim]);
    # quando a serpentina termina no fundo (nº ímpar de ruas), soma +1 rua para voltar à cabeceira até H0.
    for indice, mascara in enumerate(mascaras):
        passagens = int(tabela[mascara])
        r_fim = int(rota.rua_final[mascara])
        extra_v = rota.comprimento_rua if passagens % 2 == 1 else 0
        esperado_v = passagens * rota.comprimento_rua + extra_v
        esperado_h = 2 * int(fixo.compilada.horizontal[r_fim])
        assert int(distancias[indice]) == esperado_v + esperado_h


def test_rota_descreve_cada_candidata():
    rota = Rota(carregar_fixture("anel"))
    base = rota.compilar(("A2", "A2"))
    assert base.capacidade == {1: 2, 2: 2, 3: 4, 4: 2}
    assert base.porta == {"P1": "A2", "P2": "A2"}
    assert base.horizontal.tolist() == [0, 3000, 3000 + 6000, 3000 + 6000 + 3000, 3000 + 6000 + 3000 + 3000]
    assert rota.compilar(("A2", "A3")).porta == {"P1": "A2", "P2": "A3"}


@pytest.mark.parametrize("ultima_par", [False, True])
def test_serpentina_direta_sem_tabela_escala_alem_de_18_ruas(ultima_par):
    # Em 10 ruas, o cálculo direto O(k) bate com a força bruta em todas as 1024 máscaras
    esperada = forca_bruta_serpentina(10, ultima_par)
    for mascara in range(1, 1 << 10):
        passagens, _ = passagens_e_fim_serpentina(mascara, 10, ultima_par)
        assert passagens == int(esperada[mascara])

    # Em 25 ruas (> LIMITE_TABELA_SERPENTINA), roda instantaneamente sem alocar tabela 2^25.
    # Como n=25 é ímpar, visitar só a rua 1 deixa finais=24 (par): com ultima_par=True pula todas (1, 1);
    # com ultima_par=False precisa de 1 rua extra para inverter a paridade final (2, 2).
    n = 25
    mascara_unica_primeira = 1 << 0
    passagens, fim = passagens_e_fim_serpentina(mascara_unica_primeira, n, ultima_par)
    assert (passagens, fim) == ((1, 1) if ultima_par else (2, 2))
    mascara_ultima = 1 << (n - 1)
    passagens_u, fim_u = passagens_e_fim_serpentina(mascara_ultima, n, ultima_par)
    assert fim_u == n and passagens_u == 1

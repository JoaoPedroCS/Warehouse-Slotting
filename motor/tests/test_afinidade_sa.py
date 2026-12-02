"""Testes do otimizador `afinidade_sa`, avaliação incremental e baseline `aleatorio_sku`."""
import copy

import numpy as np
import pytest

from picking import dados, empacotamento, grafo, motor, otimizadores, rotas, saida
from picking.afinidade import cabe_nos_andares
from picking.busca_local import arranjo_guloso
from tests.conftest import RAIZ_PROJETO


def _carregar_padrao():
    skus = dados.ler_skus(RAIZ_PROJETO / "galpoes" / "padrao" / "skus.csv")
    pedidos = dados.ler_pedidos([RAIZ_PROJETO / "sintetico" / "pedidos" / "padrao.csv"], skus)
    return skus, pedidos


def _amostra_sintetica_afinidade(n_skus: int = 360, n_pedidos: int = 2400) -> tuple[dados.Skus, dados.Pedidos]:
    """Constrói catálogo sintético + pedidos com pares fortemente co-comprados."""
    rng = np.random.default_rng(42)
    classes = {}
    footprint = {}
    marcas = {}
    descricao = {}
    lista_skus = []
    cl_opcoes = ("PALLET", "PRATELEIRA", "ESCANINHO")
    for i in range(n_skus):
        s = f"SKU-{i:04d}"
        lista_skus.append(s)
        classes[s] = cl_opcoes[i % 3]
        footprint[s] = 1 + (i % 2 if classes[s] != "PRATELEIRA" else i % 3)
        marcas[s] = frozenset({"especial"}) if i % 15 == 0 else frozenset()
        descricao[s] = s
    skus = dados.Skus(classes, footprint, marcas, descricao, 0)

    # 30 grupos de 12 SKUs co-comprados dentro do mesmo grupo
    grupos = [lista_skus[g * 12:(g + 1) * 12] for g in range(n_skus // 12)]
    probs_grupo = np.array([1.0 / (g + 1) ** 0.85 for g in range(len(grupos))])
    probs_grupo /= probs_grupo.sum()

    linhas_p: list[int] = []
    linhas_s: list[str] = []
    for p_id in range(n_pedidos):
        g_idx = int(rng.choice(len(grupos), p=probs_grupo))
        grupo = grupos[g_idx]
        tam = int(rng.integers(2, 6))
        escolhidos = rng.choice(grupo, size=min(tam, len(grupo)), replace=False).tolist()
        if rng.random() < 0.15:
            outro = lista_skus[int(rng.integers(0, n_skus))]
            if outro not in escolhidos:
                escolhidos.append(outro)
        for s in escolhidos:
            linhas_p.append(p_id)
            linhas_s.append(s)

    arr_p = np.array(linhas_p, dtype=np.int64)
    arr_s = np.array(linhas_s, dtype=object)
    skus_unicos, contagens = np.unique(arr_s, return_counts=True)
    pen = {str(s): int(c) for s, c in zip(skus_unicos.tolist(), contagens.tolist())}
    pedidos = dados.Pedidos(
        linhas_pedido=arr_p,
        linhas_sku=arr_s,
        n_pedidos=n_pedidos,
        total_filtrado=n_pedidos,
        penetracao=pen,
        arquivos=(),
    )
    return skus, pedidos


def test_invariantes_capacidade_classe_e_skus():
    doc = grafo.carregar(RAIZ_PROJETO / "galpoes" / "padrao" / "layouts" / "pequeno" / "layout.json")
    skus, pedidos = _amostra_sintetica_afinidade()
    res = motor.simular(doc, skus, pedidos, iteracoes=120, semente=1, modelo="afinidade_sa", parada="aresta")

    tipos = {t["id"]: t for t in doc["containerTypes"]}
    caps = {}
    for c in doc["containers"]:
        for cl, info in tipos[c["type"]]["capacity"].items():
            caps[cl] = (int(info["bins"]), int(info["binSize"]))

    aloc = res.alocacao
    alocados_orig = empacotamento.empacotar(doc, skus, pedidos.penetracao)
    assert len(aloc.longarinas) == len(alocados_orig.longarinas)

    pens = [lg.penetracao for lg in aloc.longarinas]
    assert pens == sorted(pens, reverse=True)

    vistos: list[str] = []
    for lg in aloc.longarinas:
        assert lg.skus
        n_bins, bin_size = caps[lg.classe]
        assert len(lg.andares) <= n_bins
        assert all(livre >= 0 for livre in lg.andares)
        for s in lg.skus:
            assert skus.classe[s] == lg.classe
        fps = [skus.footprint[s] for s in lg.skus]
        assert cabe_nos_andares(fps, n_bins, bin_size) is not None
        assert sum(fps) + sum(lg.andares) == len(lg.andares) * bin_size
        vistos.extend(lg.skus)

    assert len(vistos) == len(set(vistos))
    assert res.busca.distancia_final <= res.busca.distancia_gulosa


@pytest.mark.parametrize("parada", ["aresta", "baia"])
def test_delta_incremental_bate_exato_em_mm(parada):
    doc = grafo.carregar(RAIZ_PROJETO / "galpoes" / "padrao" / "layouts" / "corredores_transversal" / "layout.json")
    skus, pedidos = _amostra_sintetica_afinidade(n_skus=600, n_pedidos=1500)
    aloc = empacotamento.empacotar(doc, skus, pedidos.penetracao)
    av = rotas.construir_avaliador(doc, aloc, pedidos, parada=parada)
    cand = next(iter(grafo.candidatas(doc)))
    fix = av.fixar(cand)
    arr = arranjo_guloso(len(aloc.longarinas), fix.compilada.capacidade)

    estado = otimizadores._EstadoIncremental(fix, aloc, arr, skus, pedidos)
    rng = np.random.default_rng(7)
    por_classe: dict[str, list[int]] = {}
    for idx, lg in enumerate(estado.alocacao.longarinas):
        por_classe.setdefault(lg.classe, []).append(idx)
    skus_lista = [s for s, r in estado.lg_do_sku.items() if len(por_classe[estado.alocacao.longarinas[r].classe]) >= 2]
    ruas = sorted(fix.compilada.capacidade)
    cap = fix.compilada.capacidade
    oc = {r: 0 for r in ruas}
    for r in estado.arranjo.tolist():
        oc[int(r)] += 1

    for passo in range(25):
        if passo % 2 == 0 and skus_lista:
            s1 = skus_lista[int(rng.integers(0, len(skus_lista)))]
            r1 = estado.lg_do_sku[s1]
            cands = [r for r in por_classe[estado.alocacao.longarinas[r1].classe] if r != r1]
            r2 = cands[int(rng.integers(0, len(cands)))]
            lg2_s = estado.alocacao.longarinas[r2].skus
            s2 = lg2_s[int(rng.integers(0, len(lg2_s)))] if (lg2_s and passo % 4 == 0) else None
            estado.tentar_trocar_skus(s1, s2, r2 if s2 is None else None, temp=5000.0, rng=rng)
        else:
            r1 = int(rng.integers(0, len(estado.alocacao.longarinas)))
            ant = int(estado.arranjo[r1])
            livres = [r for r in ruas if r != ant and oc[r] < cap[r]]
            if livres and passo % 3 == 0:
                rd = livres[int(rng.integers(0, len(livres)))]
                if estado.tentar_mover_estante(r1, None, rd, temp=5000.0, rng=rng):
                    oc[ant] -= 1
                    oc[rd] += 1
            else:
                r2 = int(rng.integers(0, len(estado.alocacao.longarinas)))
                estado.tentar_mover_estante(r1, r2, None, temp=5000.0, rng=rng)

        # Avaliação completa independente (tolerância zero: igualdade exata em int mm)
        aloc_atual = copy.deepcopy(estado.alocacao)
        fix_direta = rotas.construir_avaliador(doc, aloc_atual, pedidos, parada=parada).fixar(cand)
        offs = estado.offsets if parada == "baia" else None
        dist_direta = fix_direta.distancias_mm(estado.arranjo, offsets=offs) if parada == "baia" else fix_direta.distancias_mm(estado.arranjo)
        ativo_mask = np.asarray(estado.ativo_p, dtype=bool)
        assert estado.soma_total == int(dist_direta[ativo_mask].sum())


def test_aleatorio_sku_deterministico_e_pior_que_guloso():
    doc = grafo.carregar(RAIZ_PROJETO / "galpoes" / "padrao" / "layouts" / "corredores" / "layout.json")
    skus, pedidos = _amostra_sintetica_afinidade()
    a1 = otimizadores.avaliar_aleatorio_sku(doc, skus, pedidos, n_seeds=3, semente=1, parada="aresta")
    a2 = otimizadores.avaliar_aleatorio_sku(doc, skus, pedidos, n_seeds=3, semente=1, parada="aresta")
    assert a1 == a2
    assert a1["n_seeds"] == 3 and a1["desvio_m"] >= 0.0

    res = motor.simular(
        doc, skus, pedidos, iteracoes=0, semente=1, modelo="guloso",
        referencia_aleatoria=True,
    )
    assert res.aleatorio_sku is not None
    assert res.aleatorio_sku["media_m"] > res.busca.distancia_final
    met = saida.metricas(res)
    assert "aleatorio_sku" in met and met["aleatorio_sku"]["n_seeds"] == 10


def test_afinidade_sa_melhora_fora_da_amostra():
    doc = grafo.carregar(RAIZ_PROJETO / "galpoes" / "padrao" / "layouts" / "corredores_transversal" / "layout.json")
    skus, pedidos = _amostra_sintetica_afinidade(n_skus=900, n_pedidos=3000)
    res = motor.simular(
        doc, skus, pedidos, iteracoes=300, semente=1,
        modelo="afinidade_sa", parada="baia", fracao_teste=0.3,
    )
    assert res.distancias_teste is not None
    assert res.distancias_teste["final"] < res.distancias_teste["guloso"]

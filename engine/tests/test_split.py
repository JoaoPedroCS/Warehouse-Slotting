"""Testes do split temporal treino/teste (`dividir_pedidos` e `--split-teste`) sem vazamento de dados."""
import numpy as np
import pytest

from picking import dados, grafo, motor, saida
from tests.conftest import RAIZ_PROJETO


def test_dividir_pedidos_preserva_ordem_e_tamanhos():
    linhas_p = [i // 2 for i in range(20)]  # 10 pedidos com 2 itens cada
    linhas_s = [f"S{i % 6}" for i in range(20)]
    pedidos = dados.Pedidos(
        linhas_pedido=np.array(linhas_p, dtype=np.int64),
        linhas_sku=np.array(linhas_s, dtype=object),
        n_pedidos=10,
        total_filtrado=10,
        penetracao={f"S{i}": int(sum(1 for s in linhas_s if s == f"S{i}")) for i in range(6)},
        arquivos=(),
    )

    treino, teste = dados.dividir_pedidos(pedidos, 0.3)
    assert treino.n_pedidos == 7
    assert teste.n_pedidos == 3
    assert len(treino.linhas_pedido) + len(teste.linhas_pedido) == len(pedidos.linhas_pedido)
    assert int(treino.linhas_pedido.min()) == 0 and int(treino.linhas_pedido.max()) == 6
    assert int(teste.linhas_pedido.min()) == 0 and int(teste.linhas_pedido.max()) == 2
    assert treino.linhas_sku.tolist() == linhas_s[:14]
    assert teste.linhas_sku.tolist() == linhas_s[14:]

    for ruim in (0.0, -0.1, 1.0, 1.5):
        with pytest.raises(dados.EntradaInvalida):
            dados.dividir_pedidos(pedidos, ruim)


@pytest.mark.parametrize("modelo", ["busca_local", "afinidade_sa"])
def test_split_temporal_sem_vazamento_de_teste(modelo):
    """Alterar os 30% finais dos pedidos não altera em nada o endereçamento nem a métrica de treino."""
    doc = grafo.carregar(RAIZ_PROJETO / "warehouses" / "default" / "layouts" / "small" / "layout.json")
    skus = dados.ler_skus(RAIZ_PROJETO / "warehouses" / "default" / "skus.csv")
    pedidos_orig = dados.ler_pedidos([RAIZ_PROJETO / "synthetic" / "orders" / "default.csv"], skus)
    # Recorta os primeiros 2.000 pedidos para rapidez e constrói cópia com os 30% finais adulterados
    treino_alvo, _ = dados.dividir_pedidos(pedidos_orig, 0.9)  # 2000 pedidos
    corte = int(round(treino_alvo.n_pedidos * 0.7))

    # Embaralha e troca SKUs apenas dos pedidos [corte:] (a cauda que vai para teste)
    mascara_tr = treino_alvo.linhas_pedido < corte
    mascara_te = ~mascara_tr
    novos_skus_te = np.array(
        list(reversed(treino_alvo.linhas_sku[mascara_te].tolist())),
        dtype=object,
    )
    novas_linhas_s = treino_alvo.linhas_sku.copy()
    novas_linhas_s[mascara_te] = novos_skus_te
    skus_u, cont = np.unique(novas_linhas_s, return_counts=True)
    pedidos_alterado = dados.Pedidos(
        linhas_pedido=treino_alvo.linhas_pedido.copy(),
        linhas_sku=novas_linhas_s,
        n_pedidos=treino_alvo.n_pedidos,
        total_filtrado=treino_alvo.total_filtrado,
        penetracao={str(s): int(c) for s, c in zip(skus_u.tolist(), cont.tolist())},
        arquivos=treino_alvo.arquivos,
    )

    r1 = motor.simular(
        doc, skus, treino_alvo, iteracoes=80, semente=1,
        modelo=modelo, minimo_pedidos=100, fracao_teste=0.3,
    )
    r2 = motor.simular(
        doc, skus, pedidos_alterado, iteracoes=80, semente=1,
        modelo=modelo, minimo_pedidos=100, fracao_teste=0.3,
    )

    assert saida.texto_csv(saida.enderecamento(r1)) == saida.texto_csv(saida.enderecamento(r2))
    assert r1.busca.distancia_final == r2.busca.distancia_final
    assert r1.distancias_teste is not None and r2.distancias_teste is not None

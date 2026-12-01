"""Entradas do motor: lista de SKUs (`sku,classe,footprint,marcas`) e pedidos (`pedido,sku`)."""
import pytest

from picking import dados


def escrever(tmp_path, nome, texto):
    caminho = tmp_path / nome
    caminho.write_text(texto, encoding="utf-8")
    return caminho


def skus_de(tmp_path, linhas="sku,classe,footprint,marcas\nSKU-001,PALLET,1,\nSKU-002,CAIXA,2,\n"):
    return dados.ler_skus(escrever(tmp_path, "skus.csv", linhas))


def test_ler_skus_preserva_ordem_deduplica_marcas_e_conta_sem_classe(tmp_path):
    texto = (
        "sku,classe,footprint,marcas,descricao\n"
        "001,PALLET,1,,Item A\n"
        "001,CAIXA,2,,Item A dup\n"
        "002,,1,,Sem classe\n"
        "003,PRATELEIRA,2,especial|fragil,Item B\n"
        "004,ESCANINHO,1,especial,Item C\n"
    )
    skus = skus_de(tmp_path, texto)
    assert list(skus.classe.items()) == [("001", "PALLET"), ("003", "PRATELEIRA"), ("004", "ESCANINHO")]
    assert skus.footprint == {"001": 1, "003": 2, "004": 1}
    assert skus.marcas == {
        "001": frozenset(),
        "003": frozenset({"especial", "fragil"}),
        "004": frozenset({"especial"}),
    }
    assert skus.descricao == {"001": "Item A", "003": "Item B", "004": "Item C"}
    assert skus.sem_tipo == 1


def test_ler_skus_sem_coluna_descricao_usa_vazio(tmp_path):
    skus = skus_de(tmp_path)
    assert skus.descricao == {"SKU-001": "", "SKU-002": ""}


def test_arquivos_soltos_e_pasta_dao_o_mesmo(tmp_path):
    skus = skus_de(tmp_path, "sku,classe,footprint,marcas\n001,PALLET,1,\n002,CAIXA,2,\n")
    pasta = tmp_path / "pedidos"
    pasta.mkdir()
    p1 = escrever(pasta, "a.csv", "pedido,sku\nP1,001\nP2,002\n")
    p2 = escrever(pasta, "b.csv", "pedido,sku\nP3,001\n")
    a = dados.ler_pedidos([pasta], skus)
    b = dados.ler_pedidos([p2, p1], skus)
    assert a.linhas_sku.tolist() == b.linhas_sku.tolist()
    assert a.linhas_pedido.tolist() == b.linhas_pedido.tolist()
    assert a.n_pedidos == b.n_pedidos == 3


def test_codigo_numerico_continua_texto_e_item_repetido_conta_uma_vez(tmp_path):
    skus = skus_de(tmp_path, "sku,classe,footprint,marcas\n001,PALLET,1,\n002,CAIXA,2,\n")
    assert list(skus.classe) == ["001", "002"]
    arquivo = escrever(tmp_path, "pedidos.csv", "pedido,sku\n1,001\n1,001\n2,002\n3,999\n")
    pedidos = dados.ler_pedidos([arquivo], skus)
    assert (pedidos.n_pedidos, pedidos.total_filtrado) == (2, 3)
    assert pedidos.linhas_sku.tolist() == ["001", "002"]
    assert pedidos.penetracao == {"001": 1, "002": 1}


def test_mesmo_pedido_entre_dois_arquivos_conta_uma_vez(tmp_path):
    skus = skus_de(tmp_path, "sku,classe,footprint,marcas\n001,PALLET,1,\n002,PALLET,1,\n")
    p1 = escrever(tmp_path, "m1.csv", "pedido,sku\nP100,001\nP101,001\n")
    p2 = escrever(tmp_path, "m2.csv", "pedido,sku\nP100,001\nP100,002\nP102,002\n")
    pedidos = dados.ler_pedidos([p1, p2], skus)
    assert (pedidos.n_pedidos, pedidos.total_filtrado) == (3, 3)
    assert pedidos.penetracao == {"001": 2, "002": 2}


def test_colunas_extras_em_pedidos_sao_ignoradas(tmp_path):
    skus = skus_de(tmp_path, "sku,classe,footprint,marcas\n001,PALLET,1,\n")
    arquivo = escrever(tmp_path, "p.csv", "pedido,sku,extra\n1,001,A\n2,001,B\n3,001,C\n")
    pedidos = dados.ler_pedidos([arquivo], skus)
    assert (pedidos.n_pedidos, pedidos.total_filtrado) == (3, 3)


@pytest.mark.parametrize("texto, trecho", [
    ("", "skus.csv"),
    ("codigo,tipo\n1,PALLET\n", "faltam as colunas"),
    ("sku,classe,footprint\n001,PALLET,1\n", "marcas"),
    ("sku,classe,footprint,marcas\n", "nenhum SKU"),
    ("sku,classe,footprint,marcas\n001,PALLET,0,\n", "001"),
    ("sku,classe,footprint,marcas\n001,PALLET,-2,\n", "001"),
    ("sku,classe,footprint,marcas\n001,PALLET,abc,\n", "001"),
])
def test_lista_de_skus_invalida_e_explicada(tmp_path, texto, trecho):
    with pytest.raises(dados.EntradaInvalida, match=trecho):
        skus_de(tmp_path, texto)


@pytest.mark.parametrize("texto, trecho", [
    ("", "ruim.csv"),
    ("ordem,produto\n1,001\n", "pedido"),
    ("pedido,sku\n1,999\n", "nenhum pedido"),
])
def test_historico_invalido_e_explicado(tmp_path, texto, trecho):
    skus = skus_de(tmp_path, "sku,classe,footprint,marcas\n001,PALLET,1,\n")
    with pytest.raises(dados.EntradaInvalida, match=trecho):
        dados.ler_pedidos([escrever(tmp_path, "ruim.csv", texto)], skus)


def test_caminho_inexistente_e_pasta_sem_pedidos(tmp_path):
    skus = skus_de(tmp_path)
    with pytest.raises(dados.EntradaInvalida, match="nao_existe"):
        dados.ler_pedidos([tmp_path / "nao_existe.csv"], skus)
    (tmp_path / "vazia").mkdir()
    with pytest.raises(dados.EntradaInvalida, match=r"\*\.csv"):
        dados.ler_pedidos([tmp_path / "vazia"], skus)
    with pytest.raises(dados.EntradaInvalida, match="nao_existe"):
        dados.ler_skus(tmp_path / "nao_existe.csv")

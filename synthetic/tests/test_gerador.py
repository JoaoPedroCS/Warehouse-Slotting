"""Testes estatísticos e de determinismo do gerador sintético."""
import csv
import math
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

import pytest

RAIZ = Path(__file__).resolve().parents[2]
if str(RAIZ) not in sys.path:
    sys.path.insert(0, str(RAIZ))

from synthetic import gerar  # noqa: E402

from picking import dados  # noqa: E402

SKUS_VERSIONADO = RAIZ / "warehouses" / "default" / "skus.csv"
PEDIDOS_VERSIONADO = RAIZ / "synthetic" / "orders" / "default.csv"
CLASSES_ESPERADAS = {"PALLET", "PRATELEIRA", "ESCANINHO"}


def _config_tmp(tmp_path, **sobrescritas):
    parametros = {
        "saida_skus": tmp_path / "skus.csv",
        "saida_pedidos": tmp_path / "pedidos.csv",
    }
    parametros.update(sobrescritas)
    return gerar.Configuracao(**parametros)


@pytest.fixture(scope="module")
def execucao_padrao(tmp_path_factory):
    """Gera uma execução completa com os parâmetros padrão em diretório temporário."""
    pasta = tmp_path_factory.mktemp("default")
    cfg = _config_tmp(pasta)
    resultado = gerar.gerar(cfg)
    return cfg, resultado


def test_determinismo_byte_a_byte_e_sensibilidade_a_seed(tmp_path):
    cfg_a = _config_tmp(tmp_path / "a", seed=7, skus=300, pedidos=1500)
    cfg_b = _config_tmp(tmp_path / "b", seed=7, skus=300, pedidos=1500)
    cfg_c = _config_tmp(tmp_path / "c", seed=8, skus=300, pedidos=1500)

    gerar.gerar(cfg_a)
    gerar.gerar(cfg_b)
    gerar.gerar(cfg_c)

    assert cfg_a.saida_skus.read_bytes() == cfg_b.saida_skus.read_bytes()
    assert cfg_a.saida_pedidos.read_bytes() == cfg_b.saida_pedidos.read_bytes()
    assert cfg_a.saida_skus.read_bytes() != cfg_c.saida_skus.read_bytes()
    assert cfg_a.saida_pedidos.read_bytes() != cfg_c.saida_pedidos.read_bytes()


def test_formato_csv_utf8_lf_codigos_genericos_e_sem_repeticao_no_pedido(execucao_padrao):
    cfg, _ = execucao_padrao

    bytes_skus = cfg.saida_skus.read_bytes()
    bytes_pedidos = cfg.saida_pedidos.read_bytes()
    assert b"\r\n" not in bytes_skus
    assert b"\r\n" not in bytes_pedidos

    with cfg.saida_skus.open(encoding="utf-8", newline="") as arq:
        leitor = csv.reader(arq)
        cabecalho_skus = next(leitor)
        linhas_skus = list(leitor)

    assert cabecalho_skus == ["sku", "classe", "footprint", "marcas"]
    assert len(linhas_skus) == 3000
    codigos_sku = [linha[0] for linha in linhas_skus]
    assert codigos_sku == [f"SKU-{i:06d}" for i in range(1, 3001)]

    with cfg.saida_pedidos.open(encoding="utf-8", newline="") as arq:
        leitor = csv.reader(arq)
        cabecalho_pedidos = next(leitor)
        linhas_pedidos = list(leitor)

    assert cabecalho_pedidos == ["pedido", "sku"]
    skus_validos = set(codigos_sku)
    pedidos_vistos = {}
    for pedido, sku in linhas_pedidos:
        assert re.fullmatch(r"PED-\d{6}", pedido)
        assert sku in skus_validos
        vistos = pedidos_vistos.setdefault(pedido, set())
        assert sku not in vistos, f"SKU repetido no pedido {pedido}: {sku}"
        vistos.add(sku)

    assert len(pedidos_vistos) == 20000
    assert len(pedidos_vistos) > 1000
    assert list(pedidos_vistos.keys()) == [f"PED-{i:06d}" for i in range(1, 20001)]


def test_mix_de_classes_footprint_e_marca_especial(execucao_padrao):
    _, resultado = execucao_padrao
    catalogo = resultado.catalogo
    total = len(catalogo)

    contagem_classes = Counter(item.classe for item in catalogo)
    assert set(contagem_classes) == CLASSES_ESPERADAS
    assert abs(contagem_classes["PALLET"] / total - 0.15) <= 0.01
    assert abs(contagem_classes["PRATELEIRA"] / total - 0.55) <= 0.01
    assert abs(contagem_classes["ESCANINHO"] / total - 0.30) <= 0.01

    for item in catalogo:
        assert isinstance(item.footprint, int) and item.footprint >= 1
        if item.classe in {"PALLET", "ESCANINHO"}:
            assert item.footprint in {1, 2}
        else:
            assert item.footprint in {1, 2, 3}
        assert item.marcas in {"", "especial"}

    fracao_especial = sum(item.marcas == "especial" for item in catalogo) / total
    assert 0.07 <= fracao_especial <= 0.13


def test_curva_abc_e_cauda_sem_demanda(execucao_padrao):
    _, resultado = execucao_padrao
    total_skus = len(resultado.catalogo)
    contagem_sku = Counter(sku for _, sku in resultado.linhas)
    total_linhas = len(resultado.linhas)

    frequencias_todas = sorted(
        (contagem_sku.get(item.sku, 0) for item in resultado.catalogo),
        reverse=True,
    )
    top_20_todos = sum(frequencias_todas[: round(0.20 * total_skus)]) / total_linhas
    assert 0.70 <= top_20_todos <= 0.90

    frequencias_ativas = [f for f in frequencias_todas if f > 0]
    top_20_ativos = sum(frequencias_ativas[: round(0.20 * len(frequencias_ativas))]) / total_linhas
    assert 0.70 <= top_20_ativos <= 0.90

    sem_demanda = sum(1 for f in frequencias_todas if f == 0) / total_skus
    assert 0.05 <= sem_demanda <= 0.18


def test_tamanho_do_pedido_media_e_pedidos_de_uma_linha(execucao_padrao):
    _, resultado = execucao_padrao
    linhas_por_pedido = Counter(pedido for pedido, _ in resultado.linhas)
    tamanhos = list(linhas_por_pedido.values())

    media = sum(tamanhos) / len(tamanhos)
    fracao_uma_linha = sum(t == 1 for t in tamanhos) / len(tamanhos)

    assert 3.2 <= media <= 4.8
    assert 0.22 <= fracao_uma_linha <= 0.38


def test_afinidade_por_categoria_acima_do_acaso(execucao_padrao, tmp_path):
    _, resultado = execucao_padrao
    cat_por_sku = {item.sku: item.categoria for item in resultado.catalogo}

    def taxa_mesma_categoria(linhas):
        pares = 0
        mesma = 0
        contagem_cat = Counter()
        pedido_ant = None
        cat_ant = None
        for pedido, sku in linhas:
            cat = cat_por_sku[sku]
            contagem_cat[cat] += 1
            if pedido == pedido_ant:
                pares += 1
                if cat == cat_ant:
                    mesma += 1
            pedido_ant = pedido
            cat_ant = cat
        total = sum(contagem_cat.values())
        esperada = sum((c / total) ** 2 for c in contagem_cat.values())
        return mesma / pares, esperada, pares

    obs, esperada, n_pares = taxa_mesma_categoria(resultado.linhas)
    # Z-score muito acima de independência e taxa substancialmente maior que o acaso
    erro_padrao = math.sqrt(esperada * (1 - esperada) / n_pares)
    z_score = (obs - esperada) / erro_padrao
    assert obs > esperada + 0.15
    assert z_score > 20.0

    # Controle com afinidade=0 deve ficar perto do esperado sob independência
    cfg_controle = _config_tmp(tmp_path / "controle", seed=1, skus=3000, pedidos=5000, afinidade=0.0)
    res_controle = gerar.gerar(cfg_controle)
    cat_ctrl = {item.sku: item.categoria for item in res_controle.catalogo}
    pares_c = 0
    mesma_c = 0
    ped_ant = None
    cat_ant = None
    for ped, sku in res_controle.linhas:
        cat = cat_ctrl[sku]
        if ped == ped_ant:
            pares_c += 1
            if cat == cat_ant:
                mesma_c += 1
        ped_ant = ped
        cat_ant = cat
    taxa_controle = mesma_c / pares_c
    assert obs > taxa_controle + 0.15

    # Co-ocorrência entre todos os pares não-ordenados de um pedido também acima do acaso
    por_pedido = {}
    for ped, sku in resultado.linhas:
        por_pedido.setdefault(ped, []).append(cat_por_sku[sku])
    pares_todos = 0
    mesma_todos = 0
    for cats in por_pedido.values():
        for i in range(len(cats)):
            for j in range(i + 1, len(cats)):
                pares_todos += 1
                if cats[i] == cats[j]:
                    mesma_todos += 1
    assert (mesma_todos / pares_todos) > esperada * 1.5


@pytest.mark.parametrize("sobrescrita", [
    {"skus": 0},
    {"pedidos": 0},
    {"zipf_expoente": 0.0},
    {"fracao_sem_demanda": 1.0},
    {"fracao_sem_demanda": -0.1},
    {"media_linhas": 1.0},
    {"dispersao_pedido": 0.0},
    {"categorias": 0},
    {"afinidade": 1.2},
    {"fracao_especial": -0.05},
])
def test_configuracao_invalida_e_recusada(tmp_path, sobrescrita):
    cfg = _config_tmp(tmp_path, **sobrescrita)
    with pytest.raises(ValueError):
        gerar.gerar(cfg)


def test_catalogo_pequeno_com_media_alta_respeita_limite_sem_repeticao(tmp_path):
    cfg = _config_tmp(
        tmp_path,
        seed=3,
        skus=6,
        pedidos=50,
        fracao_sem_demanda=0.0,
        media_linhas=10.0,
        categorias=2,
        afinidade=0.8,
    )
    resultado = gerar.gerar(cfg)
    por_pedido = {}
    for ped, sku in resultado.linhas:
        por_pedido.setdefault(ped, []).append(sku)
    assert len(por_pedido) == 50
    for ped, skus_ped in por_pedido.items():
        assert 1 <= len(skus_ped) <= 6
        assert len(skus_ped) == len(set(skus_ped)), f"SKU repetido em {ped}"


def test_compatibilidade_com_leitor_do_motor(execucao_padrao):
    cfg, resultado = execucao_padrao
    skus = dados.ler_skus(cfg.saida_skus)
    pedidos = dados.ler_pedidos([cfg.saida_pedidos], skus)

    assert len(skus.classe) == 3000
    assert skus.sem_tipo == 0
    assert set(skus.classe.values()) == CLASSES_ESPERADAS
    assert pedidos.n_pedidos == 20000
    assert pedidos.total_filtrado == 20000
    assert len(pedidos.linhas_sku) == len(resultado.linhas)


def test_cli_aceita_parametros_configuraveis(tmp_path):
    saida_skus = tmp_path / "custom_skus.csv"
    saida_pedidos = tmp_path / "custom_pedidos.csv"
    proc = subprocess.run(
        [
            sys.executable,
            str(RAIZ / "synthetic" / "gerar.py"),
            "--seed", "42",
            "--skus", "200",
            "--pedidos", "1200",
            "--zipf-expoente", "1.05",
            "--fracao-sem-demanda", "0.10",
            "--media-linhas", "3.5",
            "--dispersao-pedido", "0.8",
            "--categorias", "10",
            "--afinidade", "0.25",
            "--fracao-especial", "0.15",
            "--saida-skus", str(saida_skus),
            "--saida-pedidos", str(saida_pedidos),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    assert saida_skus.exists()
    assert saida_pedidos.exists()
    skus = dados.ler_skus(saida_skus)
    pedidos = dados.ler_pedidos([saida_pedidos], skus)
    assert len(skus.classe) == 200
    assert pedidos.n_pedidos == 1200


def test_arquivos_versionados_batem_exatamente_com_regeracao_padrao(execucao_padrao):
    cfg, _ = execucao_padrao
    assert SKUS_VERSIONADO.exists(), f"arquivo versionado ausente: {SKUS_VERSIONADO}"
    assert PEDIDOS_VERSIONADO.exists(), f"arquivo versionado ausente: {PEDIDOS_VERSIONADO}"

    assert SKUS_VERSIONADO.read_bytes() == cfg.saida_skus.read_bytes()
    assert PEDIDOS_VERSIONADO.read_bytes() == cfg.saida_pedidos.read_bytes()

    # Também garante leitura direta dos arquivos versionados pelo motor
    skus = dados.ler_skus(SKUS_VERSIONADO)
    pedidos = dados.ler_pedidos([PEDIDOS_VERSIONADO], skus)
    assert len(skus.classe) == 3000
    assert pedidos.n_pedidos == 20000


def test_toda_classe_gerada_existe_no_galpao_padrao():
    import json

    skus = dados.ler_skus(SKUS_VERSIONADO)
    classes_geradas = set(skus.classe.values())
    layouts_dir = RAIZ / "warehouses" / "default" / "layouts"
    layouts = sorted(layouts_dir.glob("*/layout.json"))
    assert len(layouts) >= 1
    for layout_path in layouts:
        doc = json.loads(layout_path.read_text(encoding="utf-8"))
        classes_layout = {
            classe
            for ct in doc["containerTypes"]
            for classe in ct["capacity"]
        }
        assert classes_geradas <= classes_layout, (
            f"{layout_path.parent.name}: classes ausentes {classes_geradas - classes_layout}"
        )

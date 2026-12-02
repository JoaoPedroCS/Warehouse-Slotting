"""Entradas do motor: a lista de SKUs e o histórico de pedidos (formatos CSV genéricos)."""
import re
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd

COLUNAS_SKU = ("sku", "classe", "footprint", "marcas")
COLUNAS_PEDIDO = ["pedido", "sku"]
PADRAO_DE_PASTA = "*.csv"


class EntradaInvalida(ValueError):
    """Problema nos arquivos de entrada, com mensagem para o usuário."""


@dataclass(frozen=True)
class Skus:
    classe: dict          # código -> classe, na ordem do CSV
    footprint: dict       # código -> nº de posições ocupadas (inteiro >= 1)
    marcas: dict          # código -> frozenset de marcas genéricas
    descricao: dict       # código -> descrição opcional
    sem_tipo: int         # linhas ignoradas por não terem classe válida


@dataclass(frozen=True)
class Pedidos:
    linhas_pedido: np.ndarray   # índice do pedido de cada par (pedido, SKU)
    linhas_sku: np.ndarray      # código do SKU de cada par
    n_pedidos: int              # pedidos únicos com ao menos um SKU da lista
    total_filtrado: int         # total de pedidos únicos lidos nos arquivos
    penetracao: dict            # código -> nº de pedidos em que aparece
    arquivos: tuple


def _ler_csv(caminho, **opcoes):
    try:
        return pd.read_csv(caminho, **opcoes)
    except FileNotFoundError:
        raise EntradaInvalida(f"arquivo não encontrado: {caminho}") from None
    except (OSError, UnicodeDecodeError, pd.errors.EmptyDataError, pd.errors.ParserError) as erro:
        raise EntradaInvalida(f"não foi possível ler o CSV {caminho}: {erro}") from None


def ler_skus(caminho):
    """Lê `skus.csv` com colunas `sku,classe,footprint,marcas` (e `descricao` opcional)."""
    tabela = _ler_csv(caminho, dtype=str, keep_default_na=False)
    faltando = [c for c in COLUNAS_SKU if c not in tabela.columns]
    if faltando:
        raise EntradaInvalida(
            f"{caminho}: faltam as colunas {', '.join(faltando)}; "
            f"esperadas: {', '.join(COLUNAS_SKU)}; "
            f"encontradas: {', '.join(map(str, tabela.columns))}"
        )
    tabela["sku"] = tabela["sku"].str.strip()
    tabela = tabela[tabela["sku"] != ""].drop_duplicates("sku")  # vale a primeira linha
    descricoes = tabela["descricao"] if "descricao" in tabela.columns else [""] * len(tabela)

    classe, footprint, marcas, descricao, sem_tipo = {}, {}, {}, {}, 0
    invalidos = []
    for codigo, cl_bruta, fp_bruto, marcas_brutas, texto in zip(
        tabela["sku"], tabela["classe"], tabela["footprint"], tabela["marcas"], descricoes
    ):
        nome = cl_bruta.strip()
        if not nome:
            sem_tipo += 1
            continue
        fp_texto = fp_bruto.strip()
        if not re.fullmatch(r"\d+", fp_texto) or int(fp_texto) < 1:
            invalidos.append(codigo)
            continue
        classe[codigo] = nome
        footprint[codigo] = int(fp_texto)
        marcas[codigo] = frozenset(m.strip() for m in marcas_brutas.split("|") if m.strip())
        descricao[codigo] = texto if isinstance(texto, str) else ""

    if invalidos:
        raise EntradaInvalida(
            f"{caminho}: footprint inválido (deve ser inteiro >= 1); SKUs: {', '.join(invalidos[:10])}"
        )
    if not classe:
        raise EntradaInvalida(f"{caminho}: nenhum SKU com classe válida")
    return Skus(classe, footprint, marcas, descricao, sem_tipo)


def _arquivos(caminhos):
    achados = {}
    for caminho in map(Path, caminhos):
        if caminho.is_dir():
            da_pasta = list(caminho.glob(PADRAO_DE_PASTA))
            if not da_pasta:
                raise EntradaInvalida(f"nenhum arquivo {PADRAO_DE_PASTA} em {caminho}")
        else:
            da_pasta = [caminho]
        achados.update((a.resolve(), a) for a in da_pasta)
    if not achados:
        raise EntradaInvalida("nenhum arquivo de pedidos informado")
    return sorted(achados.values(), key=lambda a: (a.name, str(a)))


def ler_pedidos(caminhos, skus):
    """Lê um ou mais CSVs com colunas `pedido,sku`, deduplicando globalmente entre arquivos."""
    arquivos = _arquivos(caminhos)
    conhecidos = set(skus.classe)
    tabelas = []
    for arquivo in arquivos:
        colunas = list(_ler_csv(arquivo, nrows=0).columns)
        faltando = [c for c in COLUNAS_PEDIDO if c not in colunas]
        if faltando:
            raise EntradaInvalida(f"{arquivo}: faltam as colunas {', '.join(faltando)}")
        tabela = _ler_csv(arquivo, usecols=COLUNAS_PEDIDO, dtype=str, keep_default_na=False)
        tabela["pedido"] = tabela["pedido"].str.strip()
        tabela["sku"] = tabela["sku"].str.strip()
        tabela = tabela[(tabela["pedido"] != "") & (tabela["sku"] != "")]
        tabelas.append(tabela[COLUNAS_PEDIDO])
    combinada = pd.concat(tabelas, ignore_index=True) if len(tabelas) > 1 else tabelas[0]
    total = int(combinada["pedido"].nunique())
    filtrada = combinada[combinada["sku"].isin(conhecidos)].drop_duplicates(COLUNAS_PEDIDO)
    if filtrada.empty:
        raise EntradaInvalida(f"nenhum pedido com SKU da lista em {', '.join(map(str, arquivos))}")
    penetracao = {codigo: int(qtd) for codigo, qtd in filtrada.groupby("sku")["pedido"].nunique().items()}
    ids = filtrada["pedido"].astype("category")
    indices = ids.cat.codes.to_numpy().astype(np.int64)
    codigos = filtrada["sku"].to_numpy(dtype=object)
    return Pedidos(indices, codigos, len(ids.cat.categories), total, penetracao, tuple(arquivos))


def dividir_pedidos(pedidos: Pedidos, fracao_teste: float) -> tuple[Pedidos, Pedidos]:
    """Divide `pedidos` deterministicamente em `(treino, teste)` preservando a ordem dos pedidos (sem vazamento)."""
    if not (0.0 < fracao_teste < 1.0):
        raise EntradaInvalida(f"fracao_teste deve estar em (0, 1); recebido: {fracao_teste}")
    n_teste = round(pedidos.n_pedidos * fracao_teste)
    n_treino = pedidos.n_pedidos - n_teste
    if n_treino < 1 or n_teste < 1:
        raise EntradaInvalida("histórico pequeno demais para dividir entre treino e teste")

    mask_treino = pedidos.linhas_pedido < n_treino
    mask_teste = ~mask_treino

    def _fatia(mask: np.ndarray, n_ped: int, deslocamento: int) -> Pedidos:
        ped_idx = pedidos.linhas_pedido[mask] - deslocamento
        skus_arr = pedidos.linhas_sku[mask]
        pen: dict[str, int] = {}
        for sku in skus_arr.tolist():
            pen[sku] = pen.get(sku, 0) + 1
        return Pedidos(ped_idx, skus_arr, n_ped, n_ped, pen, pedidos.arquivos)

    return _fatia(mask_treino, n_treino, 0), _fatia(mask_teste, n_teste, n_treino)

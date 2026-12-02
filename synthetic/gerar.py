"""Gerador sintético de catálogo de SKUs e histórico de pedidos.

Usa parâmetros típicos de literatura (Zipf, 1 + binomial negativa, afinidade por
categoria), configuráveis pela linha de comando e totalmente determinísticos por seed.
"""
from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import numpy as np

SAIDA_SKUS_PADRAO = Path("warehouses/default/skus.csv")
SAIDA_PEDIDOS_PADRAO = Path("synthetic/orders/default.csv")

CLASSES_PADRAO: tuple[tuple[str, float], ...] = (
    ("PALLET", 0.15),
    ("PRATELEIRA", 0.55),
    ("ESCANINHO", 0.30),
)

FOOTPRINT_POR_CLASSE: dict[str, tuple[tuple[int, float], ...]] = {
    "PALLET": ((1, 0.85), (2, 0.15)),
    "PRATELEIRA": ((1, 0.75), (2, 0.20), (3, 0.05)),
    "ESCANINHO": ((1, 0.85), (2, 0.15)),
}


@dataclass(frozen=True)
class Configuracao:
    seed: int = 1
    skus: int = 3000
    pedidos: int = 20000
    saida_skus: Path = SAIDA_SKUS_PADRAO
    saida_pedidos: Path = SAIDA_PEDIDOS_PADRAO
    zipf_expoente: float = 1.0
    fracao_sem_demanda: float = 0.10
    media_linhas: float = 4.0
    dispersao_pedido: float = 0.75
    categorias: int = 25
    afinidade: float = 0.30
    fracao_especial: float = 0.10
    marca_especial: str = "especial"


@dataclass(frozen=True)
class ItemCatalogo:
    sku: str
    classe: str
    footprint: int
    marcas: str
    categoria: int


@dataclass(frozen=True)
class ResultadoGeracao:
    catalogo: tuple[ItemCatalogo, ...]
    linhas: tuple[tuple[str, str], ...]
    saida_skus: Path
    saida_pedidos: Path


def _validar(cfg: Configuracao) -> None:
    if cfg.skus < 1:
        raise ValueError("skus deve ser >= 1")
    if cfg.pedidos < 1:
        raise ValueError("pedidos deve ser >= 1")
    if cfg.zipf_expoente <= 0:
        raise ValueError("zipf_expoente deve ser > 0")
    if not (0.0 <= cfg.fracao_sem_demanda < 1.0):
        raise ValueError("fracao_sem_demanda deve estar em [0, 1)")
    if cfg.media_linhas <= 1.0:
        raise ValueError("media_linhas deve ser > 1")
    if cfg.dispersao_pedido <= 0:
        raise ValueError("dispersao_pedido deve ser > 0")
    if cfg.categorias < 1:
        raise ValueError("categorias deve ser >= 1")
    if not (0.0 <= cfg.afinidade <= 1.0):
        raise ValueError("afinidade deve estar em [0, 1]")
    if not (0.0 <= cfg.fracao_especial <= 1.0):
        raise ValueError("fracao_especial deve estar em [0, 1]")


def _contagens_proporcionais(total: int, proporcoes: Sequence[tuple[str, float]]) -> list[tuple[str, int]]:
    brutas = [(nome, total * prop) for nome, prop in proporcoes]
    inteiros = [(nome, int(valor)) for nome, valor in brutas]
    sobra = total - sum(qtd for _, qtd in inteiros)
    restos = sorted(
        range(len(brutas)),
        key=lambda i: (brutas[i][1] - inteiros[i][1], -i),
        reverse=True,
    )
    resultado = [[nome, qtd] for nome, qtd in inteiros]
    for idx in restos[:sobra]:
        resultado[idx][1] += 1
    return [(nome, qtd) for nome, qtd in resultado]


def gerar_catalogo(cfg: Configuracao, rng: np.random.Generator) -> list[ItemCatalogo]:
    """Gera catálogo sintético com classes, footprints, marcas e categorias."""
    _validar(cfg)
    classes: list[str] = []
    for nome, qtd in _contagens_proporcionais(cfg.skus, CLASSES_PADRAO):
        classes.extend([nome] * qtd)
    ordem_classes = rng.permutation(cfg.skus)
    classes = [classes[i] for i in ordem_classes]

    especiais = rng.random(cfg.skus) < cfg.fracao_especial
    categorias = np.arange(cfg.skus) % cfg.categorias
    rng.shuffle(categorias)

    valores_fp = {
        cl: (
            np.array([v for v, _ in dist], dtype=np.int64),
            np.array([p for _, p in dist], dtype=np.float64),
        )
        for cl, dist in FOOTPRINT_POR_CLASSE.items()
    }

    catalogo: list[ItemCatalogo] = []
    for idx in range(cfg.skus):
        classe = classes[idx]
        opcoes, probs = valores_fp[classe]
        footprint = int(rng.choice(opcoes, p=probs))
        marca = cfg.marca_especial if bool(especiais[idx]) else ""
        catalogo.append(
            ItemCatalogo(
                sku=f"SKU-{idx + 1:06d}",
                classe=classe,
                footprint=footprint,
                marcas=marca,
                categoria=int(categorias[idx]),
            )
        )
    return catalogo


def _montar_cdf(pesos: np.ndarray) -> np.ndarray:
    cdf = np.cumsum(pesos, dtype=np.float64)
    cdf /= cdf[-1]
    cdf[-1] = 1.0
    return cdf


def _sortear_sem_repeticao(
    indices: np.ndarray,
    pesos: np.ndarray,
    cdf: np.ndarray,
    escolhidos: set[int],
    rng: np.random.Generator,
) -> int | None:
    if len(indices) == 0:
        return None
    for _ in range(12):
        pos = int(np.searchsorted(cdf, rng.random(), side="right"))
        if pos >= len(indices):
            pos = len(indices) - 1
        cand = int(indices[pos])
        if cand not in escolhidos:
            return cand
    mascara = np.array([int(i) not in escolhidos for i in indices], dtype=bool)
    if not mascara.any():
        return None
    restantes = indices[mascara]
    pesos_rest = pesos[mascara]
    cdf_rest = _montar_cdf(pesos_rest)
    pos = int(np.searchsorted(cdf_rest, rng.random(), side="right"))
    if pos >= len(restantes):
        pos = len(restantes) - 1
    return int(restantes[pos])


def gerar_pedidos(
    catalogo: Sequence[ItemCatalogo],
    cfg: Configuracao,
    rng: np.random.Generator,
) -> list[tuple[str, str]]:
    """Gera linhas (pedido, sku) com Zipf, cauda sem demanda, 1+NegBin e afinidade."""
    _validar(cfg)
    n_skus = len(catalogo)
    n_dormentes = min(n_skus - 1, round(n_skus * cfg.fracao_sem_demanda))
    n_ativos = n_skus - n_dormentes

    ranks = np.arange(1, n_ativos + 1, dtype=np.float64)
    pesos_zipf = ranks ** (-cfg.zipf_expoente)

    permutacao = rng.permutation(n_skus)
    ativos_idx = permutacao[:n_ativos].astype(np.int64)
    pesos_por_sku = np.zeros(n_skus, dtype=np.float64)
    pesos_por_sku[ativos_idx] = pesos_zipf

    global_cdf = _montar_cdf(pesos_zipf)

    cats = np.array([item.categoria for item in catalogo], dtype=np.int64)
    n_cats = int(cats.max()) + 1
    cat_indices: list[np.ndarray] = []
    cat_pesos: list[np.ndarray] = []
    cat_cdfs: list[np.ndarray] = []
    for c in range(n_cats):
        idx = np.flatnonzero((cats == c) & (pesos_por_sku > 0))
        cat_indices.append(idx)
        if len(idx) > 0:
            pw = pesos_por_sku[idx]
            cat_pesos.append(pw)
            cat_cdfs.append(_montar_cdf(pw))
        else:
            cat_pesos.append(np.empty(0, dtype=np.float64))
            cat_cdfs.append(np.empty(0, dtype=np.float64))

    r = cfg.dispersao_pedido
    p = r / (r + (cfg.media_linhas - 1.0))
    tamanhos = np.minimum(1 + rng.negative_binomial(r, p, size=cfg.pedidos), n_ativos)

    codigos = [item.sku for item in catalogo]
    linhas: list[tuple[str, str]] = []
    for num_pedido, tam in enumerate(tamanhos, start=1):
        codigo_pedido = f"PED-{num_pedido:06d}"
        escolhidos: set[int] = set()
        cat_anterior = -1
        for pos in range(int(tam)):
            sku_idx: int | None = None
            if pos > 0 and cfg.afinidade > 0.0 and rng.random() < cfg.afinidade:
                sku_idx = _sortear_sem_repeticao(
                    cat_indices[cat_anterior],
                    cat_pesos[cat_anterior],
                    cat_cdfs[cat_anterior],
                    escolhidos,
                    rng,
                )
            if sku_idx is None:
                sku_idx = _sortear_sem_repeticao(
                    ativos_idx,
                    pesos_zipf,
                    global_cdf,
                    escolhidos,
                    rng,
                )
            assert sku_idx is not None
            escolhidos.add(sku_idx)
            linhas.append((codigo_pedido, codigos[sku_idx]))
            cat_anterior = int(cats[sku_idx])
    return linhas


def escrever_skus(caminho: Path, catalogo: Sequence[ItemCatalogo]) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="") as arq:
        escritor = csv.writer(arq, lineterminator="\n")
        escritor.writerow(["sku", "classe", "footprint", "marcas"])
        for item in catalogo:
            escritor.writerow([item.sku, item.classe, item.footprint, item.marcas])
    return caminho


def escrever_pedidos(caminho: Path, linhas: Sequence[tuple[str, str]]) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    with caminho.open("w", encoding="utf-8", newline="") as arq:
        escritor = csv.writer(arq, lineterminator="\n")
        escritor.writerow(["pedido", "sku"])
        escritor.writerows(linhas)
    return caminho


def gerar(cfg: Configuracao | None = None) -> ResultadoGeracao:
    """Executa a geração completa e grava os CSVs de SKUs e pedidos."""
    cfg = cfg or Configuracao()
    _validar(cfg)
    rng = np.random.default_rng(cfg.seed)
    catalogo = gerar_catalogo(cfg, rng)
    linhas = gerar_pedidos(catalogo, cfg, rng)
    escrever_skus(cfg.saida_skus, catalogo)
    escrever_pedidos(cfg.saida_pedidos, linhas)
    return ResultadoGeracao(
        catalogo=tuple(catalogo),
        linhas=tuple(linhas),
        saida_skus=cfg.saida_skus,
        saida_pedidos=cfg.saida_pedidos,
    )


def analisar_args(argv: Sequence[str] | None = None) -> Configuracao:
    parser = argparse.ArgumentParser(
        description="Gera catálogo de SKUs e histórico de pedidos sintéticos."
    )
    parser.add_argument("--seed", type=int, default=Configuracao.seed, help="Seed do gerador (padrão: 1)")
    parser.add_argument("--skus", type=int, default=Configuracao.skus, help="Quantidade de SKUs (padrão: 3000)")
    parser.add_argument("--pedidos", type=int, default=Configuracao.pedidos, help="Quantidade de pedidos (padrão: 20000)")
    parser.add_argument("--saida-skus", type=Path, default=SAIDA_SKUS_PADRAO, help="CSV de saída de SKUs")
    parser.add_argument("--saida-pedidos", type=Path, default=SAIDA_PEDIDOS_PADRAO, help="CSV de saída de pedidos")
    parser.add_argument("--zipf-expoente", type=float, default=Configuracao.zipf_expoente, help="Expoente da lei de potência (padrão: 1.0)")
    parser.add_argument("--fracao-sem-demanda", type=float, default=Configuracao.fracao_sem_demanda, help="Fração de SKUs dormentes (padrão: 0.10)")
    parser.add_argument("--media-linhas", type=float, default=Configuracao.media_linhas, help="Média de linhas por pedido (padrão: 4.0)")
    parser.add_argument("--dispersao-pedido", type=float, default=Configuracao.dispersao_pedido, help="Parâmetro r da binomial negativa (padrão: 0.75)")
    parser.add_argument("--categorias", type=int, default=Configuracao.categorias, help="Número de categorias de afinidade (padrão: 25)")
    parser.add_argument("--afinidade", type=float, default=Configuracao.afinidade, help="Probabilidade de repetir a categoria do item anterior (padrão: 0.30)")
    parser.add_argument("--fracao-especial", type=float, default=Configuracao.fracao_especial, help="Fração de SKUs com marca especial (padrão: 0.10)")
    args = parser.parse_args(argv)
    return Configuracao(
        seed=args.seed,
        skus=args.skus,
        pedidos=args.pedidos,
        saida_skus=args.saida_skus,
        saida_pedidos=args.saida_pedidos,
        zipf_expoente=args.zipf_expoente,
        fracao_sem_demanda=args.fracao_sem_demanda,
        media_linhas=args.media_linhas,
        dispersao_pedido=args.dispersao_pedido,
        categorias=args.categorias,
        afinidade=args.afinidade,
        fracao_especial=args.fracao_especial,
    )


def main(argv: Sequence[str] | None = None) -> int:
    cfg = analisar_args(argv)
    resultado = gerar(cfg)
    print(
        f"Gerados {len(resultado.catalogo)} SKUs em {resultado.saida_skus} "
        f"e {len(resultado.linhas)} linhas ({cfg.pedidos} pedidos) em {resultado.saida_pedidos} "
        f"(seed={cfg.seed})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

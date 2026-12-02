"""Benchmark comparativo fora da amostra (`--split-teste 0.3`) entre estratégias e granularidades."""
import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

RAIZ = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(RAIZ / "motor"))

from picking import dados, grafo, motor, otimizadores  # noqa: E402

CENARIOS = (
    ("corredores", "aresta"),
    ("corredores", "baia"),
    ("corredores_transversal", "aresta"),
    ("corredores_transversal", "baia"),
)

_CTX: dict = {}


def _init_worker(fracao_teste: float) -> None:
    skus = dados.ler_skus(RAIZ / "galpoes" / "padrao" / "skus.csv")
    pedidos = dados.ler_pedidos([RAIZ / "sintetico" / "pedidos" / "padrao.csv"], skus)
    _, pedidos_teste = dados.dividir_pedidos(pedidos, fracao_teste)
    docs = {
        lay: grafo.carregar(RAIZ / "galpoes" / "padrao" / "layouts" / lay / "layout.json")
        for lay in dict.fromkeys(lay for lay, _ in CENARIOS)
    }
    _CTX["skus"] = skus
    _CTX["pedidos"] = pedidos
    _CTX["pedidos_teste"] = pedidos_teste
    _CTX["docs"] = docs
    _CTX["fracao_teste"] = fracao_teste


def _run_modelo(tarefa: tuple[str, str, str, int]) -> tuple[str, str, str, dict]:
    lay, parada, modelo, iteracoes = tarefa
    t0 = time.perf_counter()
    iters = 0 if modelo == "guloso" else iteracoes
    res = motor.simular(
        _CTX["docs"][lay], _CTX["skus"], _CTX["pedidos"],
        iteracoes=iters, semente=1, modelo=modelo, parada=parada,
        fracao_teste=_CTX["fracao_teste"],
    )
    assert res.distancias_teste is not None
    return lay, parada, modelo, {
        "tr": res.busca.distancia_final,
        "te": res.distancias_teste["final"],
        "ingenuo_tr": res.busca.distancia_ingenua,
        "ingenuo_te": res.distancias_teste["ingenuo"],
        "dt": time.perf_counter() - t0,
    }


def _run_aleatorio_seed(tarefa: tuple[str, str, int]) -> tuple[str, str, int, float]:
    lay, parada, seed = tarefa
    info = otimizadores.avaliar_aleatorio_sku(
        _CTX["docs"][lay], _CTX["skus"], _CTX["pedidos_teste"],
        n_seeds=1, semente=seed, parada=parada,
    )
    return lay, parada, seed, float(info["media_m"])


def executar_benchmark(
    iteracoes: int = 300,
    seeds_aleatorio: int = 10,
    fracao_teste: float = 0.3,
    workers: int | None = None,
) -> list[dict]:
    n_workers = workers or min(os.cpu_count() or 1, 12)
    tarefas_modelo = [
        (lay, parada, modelo, iteracoes)
        for lay, parada in CENARIOS
        for modelo in ("guloso", "busca_local", "afinidade_sa")
    ]
    tarefas_aleatorio = [
        (lay, parada, 1 + offset)
        for lay, parada in CENARIOS
        for offset in range(seeds_aleatorio)
    ]

    resultados: dict[tuple[str, str, str], dict] = {}
    seeds_dists: dict[tuple[str, str], dict[int, float]] = {c: {} for c in CENARIOS}

    if n_workers <= 1:
        _init_worker(fracao_teste)
        for t_m in tarefas_modelo:
            lay, parada, modelo, dados_m = _run_modelo(t_m)
            resultados[(lay, parada, modelo)] = dados_m
        for t_a in tarefas_aleatorio:
            lay, parada, seed, val = _run_aleatorio_seed(t_a)
            seeds_dists[(lay, parada)][seed] = val
    else:
        with ProcessPoolExecutor(max_workers=n_workers, initializer=_init_worker, initargs=(fracao_teste,)) as pool:
            futs_m = [pool.submit(_run_modelo, t_m) for t_m in tarefas_modelo]
            futs_a = [pool.submit(_run_aleatorio_seed, t_a) for t_a in tarefas_aleatorio]
            for f in futs_m:
                lay, parada, modelo, dados_m = f.result()
                resultados[(lay, parada, modelo)] = dados_m
            for f in futs_a:
                lay, parada, seed, val = f.result()
                seeds_dists[(lay, parada)][seed] = val

    linhas: list[dict] = []
    for lay, parada in CENARIOS:
        dists = [seeds_dists[(lay, parada)][1 + offset] for offset in range(seeds_aleatorio)]
        al_sku = float(np.mean(dists))
        al_desvio = float(np.std(dists))
        rg = resultados[(lay, parada, "guloso")]
        rb = resultados[(lay, parada, "busca_local")]
        rs = resultados[(lay, parada, "afinidade_sa")]
        linhas.append({
            "layout": lay,
            "parada": parada,
            "aleatorio_sku_te": al_sku,
            "aleatorio_sku_dp": al_desvio,
            "ingenuo_tr": rg["ingenuo_tr"],
            "ingenuo_te": rg["ingenuo_te"],
            "guloso_tr": rg["tr"],
            "guloso_te": rg["te"],
            "busca_local_tr": rb["tr"],
            "busca_local_te": rb["te"],
            "afinidade_sa_tr": rs["tr"],
            "afinidade_sa_te": rs["te"],
        })
    return linhas


def formatar_markdown(linhas: list[dict], total_s: float) -> str:
    partes = [
        "| Layout | Parada | Aleatório SKU (te) | Ingênuo (te) | Guloso (tr / te) | Busca local (tr / te) | Afinidade SA (tr / te) | Ganho vs Aleatório | Ganho vs Guloso |",
        "|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in linhas:
        melhor_te = r["afinidade_sa_te"]
        g_al = (1 - melhor_te / r["aleatorio_sku_te"]) * 100
        g_gul = r["guloso_te"] - melhor_te
        partes.append(
            f"| `{r['layout']}` | `{r['parada']}` | {r['aleatorio_sku_te']:.4f} m | {r['ingenuo_te']:.4f} m | "
            f"{r['guloso_tr']:.4f} / {r['guloso_te']:.4f} m | "
            f"{r['busca_local_tr']:.4f} / {r['busca_local_te']:.4f} m | "
            f"{r['afinidade_sa_tr']:.4f} / {r['afinidade_sa_te']:.4f} m | "
            f"−{g_al:.2f}% | {g_gul:+.4f} m |"
        )
    partes.append(f"\nTempo total: {total_s:.2f} s")
    return "\n".join(partes)


def main() -> int:
    ap = argparse.ArgumentParser(description="Benchmark fora da amostra (70% treino / 30% teste).")
    ap.add_argument("--iteracoes", type=int, default=300, help="iterações para busca_local e afinidade_sa (padrão: 300)")
    ap.add_argument("--seeds-aleatorio", type=int, default=10, help="seeds para aleatorio_sku (padrão: 10)")
    ap.add_argument("--workers", type=int, default=None, help="processos paralelos (padrão: min(cpus, 12))")
    args = ap.parse_args()
    t0 = time.perf_counter()
    linhas = executar_benchmark(
        iteracoes=args.iteracoes,
        seeds_aleatorio=args.seeds_aleatorio,
        workers=args.workers,
    )
    print(formatar_markdown(linhas, time.perf_counter() - t0))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""CLI do motor: execução por `--galpao` / `--layout` / `--dados` / `--modelo` (ou caminhos diretos)."""
import argparse
import sys
from dataclasses import dataclass
from pathlib import Path

from picking import busca_local, dados, grafo, motor, saida, vitrine


@dataclass(frozen=True)
class ExecucaoResolvida:
    skus: Path
    pedidos: list[Path]
    grafo: Path
    saida: Path
    modelo: str
    iteracoes: int
    semente: int
    galpao: str | None = None
    layout: str | None = None


def _slug_dados(caminho: Path) -> str:
    if caminho.is_dir():
        return caminho.name or "todos"
    return caminho.stem


def _listar_arquivos_dados(dados_dir: Path) -> list[str]:
    if not dados_dir.is_dir():
        return []
    return [
        arquivo.stem
        for arquivo in sorted(dados_dir.iterdir())
        if arquivo.is_file() and arquivo.suffix == ".csv"
    ]


def listar_disponiveis(raiz_projeto: Path) -> dict:
    """Descobre galpões (com seus layouts), arquivos de dados e modelos registrados."""
    galpoes_dir = raiz_projeto / "galpoes"
    galpoes = {}
    if galpoes_dir.is_dir():
        for pasta in sorted(galpoes_dir.iterdir()):
            if not pasta.is_dir():
                continue
            layouts_dir = pasta / "layouts"
            layouts = []
            if layouts_dir.is_dir():
                layouts = sorted(
                    sub.name for sub in layouts_dir.iterdir()
                    if sub.is_dir() and (sub / "layout.json").is_file()
                )
            galpoes[pasta.name] = layouts
    return {
        "galpoes": galpoes,
        "dados": _listar_arquivos_dados(raiz_projeto / "sintetico" / "pedidos"),
        "modelos": list(busca_local.listar_modelos()),
    }


def _resolver_dados(entradas: list[str] | None, dados_dir: Path) -> tuple[list[Path], str]:
    if not entradas:
        return [dados_dir], "todos"
    caminhos: list[Path] = []
    slugs: list[str] = []
    for item in entradas:
        direto = Path(item)
        if direto.exists():
            caminhos.append(direto)
            slugs.append(_slug_dados(direto))
            continue
        candidatos = [
            dados_dir / f"{item}.csv",
            dados_dir / item,
        ]
        achado = next((c for c in candidatos if c.exists()), None)
        if achado is None:
            disponiveis = _listar_arquivos_dados(dados_dir)
            lista = ", ".join(disponiveis) if disponiveis else "(nenhum CSV em sintetico/pedidos/)"
            raise dados.EntradaInvalida(f"dados '{item}' não encontrados em {dados_dir}; disponíveis: {lista}")
        caminhos.append(achado)
        slugs.append(_slug_dados(achado))
    return caminhos, "+".join(slugs)


def resolver_execucao(args, raiz_projeto: Path) -> ExecucaoResolvida:
    """Valida opções e resolve caminhos de entrada/saída antes de carregar os CSVs."""
    busca_local.obter_modelo(args.modelo)
    if args.seed < 0:
        raise dados.EntradaInvalida("a seed não pode ser negativa")
    if args.iteracoes < 0:
        raise dados.EntradaInvalida("o número de iterações não pode ser negativo")

    if args.grafo:
        if not args.skus or not args.pedidos or not args.saida:
            raise dados.EntradaInvalida("modo direto (--grafo) exige --skus, --pedidos e --saida")
        return ExecucaoResolvida(
            skus=Path(args.skus),
            pedidos=[Path(p) for p in args.pedidos],
            grafo=Path(args.grafo),
            saida=Path(args.saida),
            modelo=args.modelo,
            iteracoes=args.iteracoes,
            semente=args.seed,
        )

    if not args.galpao or not args.layout:
        raise dados.EntradaInvalida("informe --galpao e --layout (ou use --listar para ver as opções)")

    galpoes_dir = raiz_projeto / "galpoes"
    dados_dir = raiz_projeto / "sintetico" / "pedidos"
    galpao_dir = galpoes_dir / args.galpao
    if not galpao_dir.is_dir():
        disponiveis = sorted(p.name for p in galpoes_dir.iterdir() if p.is_dir()) if galpoes_dir.is_dir() else []
        lista = ", ".join(disponiveis) if disponiveis else "(nenhum galpão em galpoes/)"
        raise dados.EntradaInvalida(f"galpão '{args.galpao}' não encontrado; disponíveis: {lista}")

    layouts_dir = galpao_dir / "layouts"
    layout_json = layouts_dir / args.layout / "layout.json"
    if not layout_json.is_file():
        disponiveis = (
            sorted(p.name for p in layouts_dir.iterdir() if p.is_dir() and (p / "layout.json").is_file())
            if layouts_dir.is_dir() else []
        )
        lista = ", ".join(disponiveis) if disponiveis else "(nenhum layout encontrado)"
        raise dados.EntradaInvalida(
            f"layout '{args.layout}' não encontrado em {args.galpao}; disponíveis: {lista}"
        )

    skus_path = Path(args.skus) if args.skus else (galpao_dir / "skus.csv")
    if not skus_path.is_file():
        raise dados.EntradaInvalida(f"arquivo de SKUs não encontrado: {skus_path}")

    pedidos_originais = args.pedidos or args.dados
    pedidos_paths, slug = _resolver_dados(pedidos_originais, dados_dir)
    saida_path = Path(args.saida) if args.saida else (
        layouts_dir / args.layout / "resultados" / f"{slug}_{args.modelo}"
    )

    return ExecucaoResolvida(
        skus=skus_path,
        pedidos=pedidos_paths,
        grafo=layout_json,
        saida=saida_path,
        modelo=args.modelo,
        iteracoes=args.iteracoes,
        semente=args.seed,
        galpao=args.galpao,
        layout=args.layout,
    )


def _construir_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(
        prog="motor/run.py",
        description="Simula e otimiza o endereçamento sobre um layout em grafo.",
    )
    ap.add_argument("--listar", action="store_true", help="lista galpões, layouts, dados e modelos disponíveis")
    ap.add_argument("--galpao", help="nome do galpão em galpoes/<nome>")
    ap.add_argument("--layout", help="nome do layout em galpoes/<galpao>/layouts/<nome>")
    ap.add_argument("--dados", nargs="+", help="nome(s) ou caminho(s) de CSVs em sintetico/pedidos/ (padrão: todos)")
    ap.add_argument("--modelo", default=busca_local.MODELO_PADRAO,
                    help=f"modelo de otimização (padrão: {busca_local.MODELO_PADRAO}; opções: {', '.join(busca_local.listar_modelos())})")
    ap.add_argument("--skus", help="caminho alternativo para skus.csv")
    ap.add_argument("--saida", help="pasta de saída (padrão: galpoes/<g>/layouts/<l>/resultados/<dados>_<modelo>)")
    ap.add_argument("--grafo", help="caminho direto para um layout.json (modo direto)")
    ap.add_argument("--pedidos", nargs="+", help="caminho(s) direto(s) de CSVs ou pasta de pedidos")
    ap.add_argument("--iteracoes", type=int, default=motor.ITERACOES, help="trocas tentadas na busca local")
    ap.add_argument("--seed", type=int, default=motor.SEMENTE, help="semente aleatória")
    ap.add_argument("--vitrine", action="store_true",
                    help="grava também vitrine.json (percurso de uma amostra de pedidos, para a página)")
    return ap


def _imprimir_listagem(info: dict) -> None:
    print("Galpões e layouts:")
    if info["galpoes"]:
        for galpao, layouts in info["galpoes"].items():
            lista = ", ".join(layouts) if layouts else "(sem layouts)"
            print(f"  - {galpao}: {lista}")
    else:
        print("  (nenhum)")
    print("Dados:")
    print(f"  {', '.join(info['dados']) if info['dados'] else '(nenhum)'}")
    print("Modelos:")
    print(f"  {', '.join(info['modelos'])}")


def main(argv=None, raiz_projeto: Path | None = None) -> int:
    raiz = Path(raiz_projeto) if raiz_projeto is not None else grafo.RAIZ_PROJETO
    args = _construir_parser().parse_args(argv)

    if args.listar:
        _imprimir_listagem(listar_disponiveis(raiz))
        return 0

    try:
        execucao = resolver_execucao(args, raiz)
        documento = grafo.carregar(execucao.grafo)
        skus = dados.ler_skus(execucao.skus)
        pedidos = dados.ler_pedidos(execucao.pedidos, skus)
        resultado = motor.simular(
            documento, skus, pedidos,
            iteracoes=execucao.iteracoes,
            semente=execucao.semente,
            modelo=execucao.modelo,
        )
        metricas = saida.gravar(resultado, execucao.saida.resolve())
        if args.vitrine:
            vitrine.gravar(resultado, execucao.saida.resolve() / "vitrine.json")
    except (OSError, ValueError) as erro:
        print(f"erro: {erro}", file=sys.stderr)
        return 1

    distancias = metricas["distancias_m"]
    if execucao.galpao and execucao.layout:
        print(f"galpão: {execucao.galpao} | layout: {execucao.layout} | modelo: {execucao.modelo}")
    print(
        f"{metricas['pedidos_ativos']} pedidos; distância média (m/pedido): "
        f"ingênuo {distancias['ingenuo']:.4f}, guloso {distancias['guloso']:.4f}, final {distancias['final']:.4f}"
    )
    print(f"posições escolhidas: {', '.join(metricas['candidata_final']) or '(layout fixo)'}")
    for aviso in metricas["avisos"]:
        print(f"aviso: {aviso}")
    print(f"gravados enderecamento.csv e metricas.json em {execucao.saida.resolve()}")
    return 0

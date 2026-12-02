"""Utilitários compartilhados da suíte de testes: comparador, conversão de retrato e dados sintéticos."""
import json
import math
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from picking import grafo, saida

# ---------------------------------------------------------------------------
# Comparador de resultados canônicos (referência × obtido)
# ---------------------------------------------------------------------------

TOLERANCIA = 5e-5
AUSENTE = type("Ausente", (), {"__repr__": lambda self: "<ausente>"})()
LIMITE_TEXTO = 20

_DISTANCIA = re.compile(
    r"^(distancias\.(naive|greedy|ideal)"
    r"|ranking(_guloso)?\[\d+\]\.distancia"
    r"|componentes\.(vertical|horizontal|excursoes_zona|custo_fixo|pct_zona_1|pct_zona_2|pct_zona_3)"
    r"|comparacao_projetos\.distancias\[\d+\]\.distancia"
    r"|metricas\.distancias_m\.(ingenuo|guloso|final)"
    r"|metricas\.ranking_(guloso|final)\[\d+\]\.distancia_m"
    r"|metricas\.comparacao\[\d+\]\.distancia_m"
    r"|metricas\.componentes_m\.(ruas|travessias|(excursoes|custos_fixos)\.[^.]+)"
    r"|metricas\.cobertura\.pct_pares_pedido_sku_atendidos)$")


@dataclass
class Divergencia:
    caminho: str
    esperado: object
    obtido: object


@dataclass
class Relatorio:
    divergencias: list = field(default_factory=list)
    maior_diferenca: float = 0.0       # maior |esperado - obtido| entre as distâncias comparadas

    @property
    def ok(self):
        return not self.divergencias

    def __str__(self):
        linhas = ["ok" if self.ok else f"{len(self.divergencias)} divergência(s)"]
        for d in self.divergencias[:LIMITE_TEXTO]:
            linhas.append(f"  {d.caminho}: esperado {d.esperado!r:.80}, obtido {d.obtido!r:.80}")
        if len(self.divergencias) > LIMITE_TEXTO:
            linhas.append(f"  ... e mais {len(self.divergencias) - LIMITE_TEXTO}")
        linhas.append(f"maior diferença de distância: {self.maior_diferenca:.3e}")
        return "\n".join(linhas)


def comparar(esperado, obtido):
    relatorio = Relatorio()
    _comparar(esperado, obtido, "", relatorio)
    return relatorio


def _comparar(e, o, caminho, relatorio):
    if isinstance(e, dict) and isinstance(o, dict):
        for k in [*e, *(k for k in o if k not in e)]:
            _comparar(e.get(k, AUSENTE), o.get(k, AUSENTE), f"{caminho}.{k}" if caminho else str(k), relatorio)
    elif isinstance(e, list) and isinstance(o, list):
        for i in range(max(len(e), len(o))):
            _comparar(e[i] if i < len(e) else AUSENTE, o[i] if i < len(o) else AUSENTE, f"{caminho}[{i}]", relatorio)
    elif (_DISTANCIA.match(caminho) and type(e) is float and type(o) is float
          and math.isfinite(e) and math.isfinite(o)):
        relatorio.maior_diferenca = max(relatorio.maior_diferenca, abs(e - o))
        if not abs(e - o) < TOLERANCIA:
            relatorio.divergencias.append(Divergencia(caminho, e, o))
    elif not (type(e) is type(o) and e == o):
        relatorio.divergencias.append(Divergencia(caminho, e, o))


# ---------------------------------------------------------------------------
# Conversão da saída do motor para o formato do retrato de regressão
# ---------------------------------------------------------------------------

LADO = {"ímpar": "Ímpar", "par": "Par", "único": "Único"}
REGIAO = {"ZONA_1": 1, "ZONA_2": 2, "ZONA_3": 3}


def _ruas_das_posicoes(documento, posicoes):
    """[ids de posições] -> números de rua do anel, na ordem dada."""
    arestas = {p["id"]: p["edge"] for p in documento["placement"]["positions"]}
    return [documento["route"]["aisles"].index(arestas[p]) + 1 for p in posicoes]


def _gap(documento, posicoes):
    """Posição do fluxo -> gap: a travessia X(g+1) é o índice g da lista de travessias."""
    arestas = {p["id"]: p["edge"] for p in documento["placement"]["positions"]}
    return documento["route"]["crossings"].index(arestas[posicoes[0]])


def _pallet(classe):
    return "Sim" if classe == "PALLET" else "Não"


def _tabela(colunas, linhas):
    return {"colunas": colunas, "linhas": [[linha[c] for c in colunas] for linha in linhas]}


def _mapa_fisico(resultado, enderecos, metricas):
    """As quatro tabelas do mapa físico a partir do endereçamento."""
    n_ruas = len(resultado.documento["route"]["aisles"])
    em_estante = [e for e in enderecos if e["destino"] == "longarina"]
    retiradas = metricas["ocupacao"]["longarinas"]["retiradas"]
    ruas, estantes = [], []
    for rua in range(1, n_ruas + 1):
        da_rua = [e for e in em_estante if e["rua"] == rua]
        numeros = list(dict.fromkeys(e["longarina"] for e in da_rua))
        aresta = resultado.documento["route"]["aisles"][rua - 1]
        lados = {c["side"] for c in resultado.documento["containers"]
                 if "side" in c and c["access"][0]["edge"] == aresta}
        racking = "Single" if lados == {"single"} else "Double"
        sequencia = []
        for numero in numeros:
            itens = [e for e in da_rua if e["longarina"] == numero]
            tipo = itens[0]["classe"]
            estantes.append({"Rua": rua, "Racking": racking, "Estante": numero, "Lado": LADO[itens[0]["lado"]],
                             "Tipo": tipo, "É_pallet": _pallet(tipo), "N_SKUs": len(itens),
                             "Posições": sum(e["footprint"] for e in itens),
                             "Penetração": sum(e["penetracao"] for e in itens),
                             "SKUs": ", ".join(e["sku"] for e in itens)})
            sequencia.append(f"{numero}:{'PAL' if _pallet(tipo) == 'Sim' else 'PRA'}")
        caixas_da_rua = [r for r in retiradas if r["rua"] == rua]
        for ordem, retirada in enumerate(caixas_da_rua, 1):
            estantes.append({"Rua": rua, "Racking": "Double", "Estante": retirada["numero"],
                             "Lado": LADO[retirada["lado"]], "Tipo": "CAIXA", "É_pallet": "Não", "N_SKUs": "",
                             "Posições": "", "Penetração": "", "SKUs": f"(entrada da Zona {ordem})"})
            sequencia.append(f"{retirada['numero']}:CAIXA")
        ruas.append({"Rua": rua, "Racking": racking, "N_estantes": len(numeros),
                     "N_zonas": len(caixas_da_rua), "Sequência": "  ".join(sequencia) or "(vazia)"})
    na_zona = [e for e in enderecos if e["destino"] == "bolsao"]
    blocos = []
    for chave in dict.fromkeys((e["bolsao"], e["rua"], e["bloco"]) for e in na_zona):
        itens = [e for e in na_zona if (e["bolsao"], e["rua"], e["bloco"]) == chave]
        blocos.append({"Zona": chave[0], "Rua": chave[1], "Bloco": chave[2], "N_SKUs": len(itens),
                       "Posições": sum(e["footprint"] for e in itens), "SKUs": ", ".join(e["sku"] for e in itens)})
    skus = []
    for e in enderecos:
        if e["destino"] == "longarina":
            local, estante, lado, pallet = f"Rua {e['rua']}", e["longarina"], LADO[e["lado"]], _pallet(e["classe"])
        elif e["destino"] == "bolsao":
            local, estante, lado, pallet = f"Zona {e['bolsao']} (Rua {e['rua']})", f"Bloco {e['bloco']}", "", "Não"
        elif e["destino"] == "custo_fixo":
            local, estante, lado, pallet = "Zona especial", "", "", _pallet(e["classe"])
        else:
            continue
        skus.append({"SKU": e["sku"], "Descrição": "", "Tipo": e["classe"], "É_pallet": pallet, "Local": local,
                     "Estante": estante, "Lado": lado, "Penetração": e["penetracao"]})
    return {
        "ruas": _tabela(["Rua", "Racking", "N_estantes", "N_zonas", "Sequência"], ruas),
        "estantes": _tabela(["Rua", "Racking", "Estante", "Lado", "Tipo", "É_pallet", "N_SKUs", "Posições",
                             "Penetração", "SKUs"], estantes),
        "blocos_zona": _tabela(["Zona", "Rua", "Bloco", "N_SKUs", "Posições", "SKUs"], blocos),
        "skus": _tabela(["SKU", "Descrição", "Tipo", "É_pallet", "Local", "Estante", "Lado", "Penetração"], skus)}


def _comuns(resultado, metricas):
    alocacao, arranjo = resultado.alocacao, resultado.busca.arranjo
    fixos = [s for lista in alocacao.fixos.values() for s in lista]
    return {
        "estantes": [{"indice": i, "tipo": x.classe, "rua": int(arranjo[i]), "penetracao": x.penetracao,
                      "skus": x.skus, "andares_livres": x.andares} for i, x in enumerate(alocacao.longarinas)],
        "custo_fixo": fixos,
        "overflow": [{"sku": s, "classe": c, "penetracao": p} for s, c, p in alocacao.sobra]}


def _alocacao(comum, zona):
    return ([[s, f"E:{lg['rua']}"] for lg in comum["estantes"] for s in lg["skus"]] + zona
            + [[s, "F"] for s in comum["custo_fixo"]] + [[o["sku"], "O"] for o in comum["overflow"]])


def _anel(resultado, enderecos, metricas):
    documento = resultado.documento
    todas = grafo.candidatas(documento)
    linha_de = {e["sku"]: e for e in enderecos}
    zona = [{"sku": x.sku, "zona": linha_de[x.sku]["bolsao_na_rota"], "rua": linha_de[x.sku]["rua_na_rota"]}
            for x in resultado.alocacao.bolsao]
    comum = _comuns(resultado, metricas)
    n = metricas["parametros"]["iteracoes"]
    cenarios = [[c["nome"], _ruas_das_posicoes(documento, c["posicoes"])] for c in metricas["comparacao"]]
    return {
        "formato": 2, "modelo": "anel",
        "parametros": {"iteracoes": n, "seed": metricas["parametros"]["semente"], "segundos_falsos": n + 0.5,
                       "cenarios_comparacao": cenarios},
        "distancias": {"naive": metricas["distancias_m"]["ingenuo"], "greedy": metricas["distancias_m"]["guloso"],
                       "ideal": metricas["distancias_m"]["final"]},
        "n_ativo": metricas["pedidos_ativos"], "iteracoes": metricas["iteracoes_executadas"],
        "ruas_zona": _ruas_das_posicoes(documento, metricas["candidata_final"]),
        "ranking": [{"indice_candidata": todas.index(tuple(r["posicoes"])),
                     "ruas": _ruas_das_posicoes(documento, r["posicoes"]), "distancia": r["distancia_m"]}
                    for r in metricas["ranking_guloso"]],
        "estantes": comum["estantes"],
        "zona": zona,
        "custo_fixo": comum["custo_fixo"],
        "overflow": comum["overflow"],
        "alocacao": _alocacao(comum, [[b["sku"], f"Z:{b['zona']}"] for b in zona]),
        "mapa_fisico": _mapa_fisico(resultado, enderecos, metricas),
        "comparacao_projetos": {
            "linhas": [{"Cenário": c["nome"],
                        "Ruas das zonas": ", ".join(f"Rua {r}" for r in sorted(ruas)),
                        "Distância média de picking (m/pedido)": c["distancia_m_1casa"],
                        "Diferença vs. melhor (m)": c["diferenca_m"],
                        "Diferença vs. melhor (%)": c["diferenca_pct"]}
                       for c, (_, ruas) in zip(metricas["comparacao"], cenarios)],
            "distancias": [{"cenario": nome, "ruas": ruas, "distancia": c["distancia_m"]}
                           for c, (nome, ruas) in zip(metricas["comparacao"], cenarios)]}}


def _fluxo(resultado, enderecos, metricas):
    documento = resultado.documento
    regiao_de = {e["sku"]: e["regiao"] for e in enderecos if e["destino"] == "bolsao"}
    zona = [{"sku": x.sku, "regiao": REGIAO[regiao_de[x.sku]]} for x in resultado.alocacao.bolsao]
    comum = _comuns(resultado, metricas)
    n = metricas["parametros"]["iteracoes"]
    componentes, tocam = metricas["componentes_m"], metricas["pedidos_que_tocam"]["regioes"]
    ativos = metricas["pedidos_ativos"]

    def ranking(chave):
        return [{"gap": _gap(documento, r["posicoes"]), "distancia": r["distancia_m"]} for r in metricas[chave]]

    return {
        "formato": 2, "modelo": "fluxo",
        "parametros": {"iteracoes": n, "seed": metricas["parametros"]["semente"], "segundos_falsos": n + 0.5},
        "distancias": {"naive": metricas["distancias_m"]["ingenuo"], "greedy": metricas["distancias_m"]["guloso"],
                       "ideal": metricas["distancias_m"]["final"]},
        "n_ativo": ativos, "iteracoes": metricas["iteracoes_executadas"],
        "gap": _gap(documento, metricas["candidata_final"]),
        "gap_guloso": _gap(documento, metricas["candidata_gulosa"]),
        "ranking": ranking("ranking_final"), "ranking_guloso": ranking("ranking_guloso"),
        "componentes": {
            "vertical": componentes["ruas"], "horizontal": componentes["travessias"],
            "excursoes_zona": sum(componentes["excursoes"].values()),
            "custo_fixo": sum(componentes["custos_fixos"].values()),
            **{f"pct_{r.lower()}": 100 * tocam[r] / ativos for r in REGIAO},
            **{f"n_toca_{r.lower()}": tocam[r] for r in REGIAO}},
        "estantes": comum["estantes"],
        "zona": zona,
        "posicoes_por_regiao": {str(REGIAO[r]): v["posicoes_ocupadas"]
                                for r, v in metricas["ocupacao"]["regioes"].items()},
        "custo_fixo": comum["custo_fixo"],
        "overflow": comum["overflow"],
        "alocacao": _alocacao(comum, [[b["sku"], f"R:{b['regiao']}"] for b in zona])}


def converter(resultado, modelo, enderecos=None, metricas=None):
    enderecos = saida.enderecamento(resultado) if enderecos is None else enderecos
    metricas = saida.metricas(resultado) if metricas is None else metricas
    convertido = {"anel": _anel, "fluxo": _fluxo}[modelo](resultado, enderecos, metricas)
    return json.loads(json.dumps(convertido, allow_nan=False))      # falha se sobrar tipo do numpy


# ---------------------------------------------------------------------------
# Gerador sintético mínimo de SKUs, pedidos (>1.000) e grafos das fixtures
# ---------------------------------------------------------------------------

FIXTURES = grafo.RAIZ_MOTOR / "schema" / "fixtures"

# Cada tupla: (classe, footprint, marcas)
TIPOS_PADRAO: tuple[tuple[str, int, str], ...] = (
    ("PALLET", 1, ""),
    ("PALLET", 2, ""),
    ("PRATELEIRA", 1, ""),
    ("PRATELEIRA", 2, ""),
    ("CAIXA", 1, ""),
    ("CAIXA", 2, ""),
    ("CAIXA", 1, ""),
    ("PALLET", 1, "especial"),
    ("CONTEINER", 1, ""),
    ("", 1, ""),
)


def carregar_fixture(nome: str) -> dict:
    """Carrega uma fixture válida de `engine/schema/fixtures/valid/<nome>.json`."""
    return grafo.carregar(FIXTURES / "valid" / f"{nome}.json")


def _normalizar_tipo(item: tuple | str) -> tuple[str, int, str]:
    if isinstance(item, tuple):
        if len(item) == 2:
            return item[0], int(item[1]), ""
        return item[0], int(item[1]), item[2]
    return item, 1, ""


def gerar_dados(
    pasta: Path,
    n_pedidos: int = 1200,
    n_skus: int = 80,
    tipos: list | tuple = TIPOS_PADRAO,
    semente: int = 42,
    nome_pedidos: str = "pedidos.csv",
) -> tuple[Path, Path]:
    """Escreve `skus.csv` (`sku,classe,footprint,marcas,descricao`) e `pedidos.csv` (`pedido,sku`)."""
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    rng = random.Random(semente)
    especificacoes = [_normalizar_tipo(t) for t in tipos]
    skus = [(f"K{i:03d}", *especificacoes[i % len(especificacoes)]) for i in range(n_skus)]
    skus_csv = pasta / "skus.csv"
    skus_csv.write_text(
        "sku,classe,footprint,marcas,descricao\n"
        + "".join(f"{c},{cl},{fp},{m},Item {c}\n" for c, cl, fp, m in skus),
        encoding="utf-8",
    )
    com_tipo = [c for c, cl, _, _ in skus if cl]
    # Pesos decrescentes para gerar penetrações variadas e empates realistas
    pesos = [1.0 / (1 + (i % 15)) for i in range(len(com_tipo))]
    linhas = ["pedido,sku"]
    for pedido in range(n_pedidos):
        tamanho = rng.randint(1, 5)
        escolhidos = sorted(set(rng.choices(com_tipo, weights=pesos, k=tamanho)))
        for codigo in escolhidos:
            linhas.append(f"P{pedido:06d},{codigo}")
    pedidos_csv = pasta / nome_pedidos
    pedidos_csv.write_text("\n".join(linhas) + "\n", encoding="utf-8")
    return skus_csv, pedidos_csv

"""O contrato do grafo: leitura, validação e forma canônica (especificação em `engine/schema/grafo.md`).

`visual/src/grafo.ts` aplica as mesmas regras; os dois rodam as fixtures de `engine/schema/fixtures/`.
"""
import itertools
import json
import re
from collections import Counter, deque
from dataclasses import dataclass
from fractions import Fraction
from functools import cache
from pathlib import Path

from jsonschema import Draft202012Validator, ValidationError, validators

RAIZ_MOTOR = Path(__file__).resolve().parents[1]
RAIZ_PROJETO = RAIZ_MOTOR.parent
RAIZ = RAIZ_MOTOR
ESQUEMA = RAIZ_MOTOR / "schema" / "graph.schema.json"
VERSAO_MAIOR = 2
INTEIRO_MAXIMO = 2**53 - 1
PROFUNDIDADE_MAXIMA = 100


@dataclass(frozen=True)
class ErroGrafo:
    codigo: str
    caminho: str          # ponteiro JSON
    mensagem: str

    def __str__(self):
        return f"{self.codigo} em {self.caminho or '/'}: {self.mensagem}"


class GrafoInvalido(ValueError):
    def __init__(self, erros):
        super().__init__("grafo inválido:\n" + "\n".join(f"  {e}" for e in erros[:30]))
        self.erros = erros


def _ponteiro(*partes):
    return "".join("/" + str(p).replace("~", "~0").replace("/", "~1") for p in partes)


@cache
def esquema():
    return json.loads(ESQUEMA.read_text(encoding="utf-8"))


# ------------------------------------------------------------------ leitura
def _recusar_constante(nome):
    raise ValueError(f"{nome} não é um número JSON")


def _profundidade_excedida(documento):
    pilha = [(documento, 1)]
    while pilha:
        valor, nivel = pilha.pop()
        if isinstance(valor, (dict, list)):
            if nivel > PROFUNDIDADE_MAXIMA:
                return True
            pilha += [(v, nivel + 1) for v in (valor.values() if isinstance(valor, dict) else valor)]
    return False


def ler(bruto):
    """(documento, erros) a partir de texto ou bytes; não valida o conteúdo."""
    try:
        texto = bruto.decode("utf-8") if isinstance(bruto, bytes) else bruto
        documento = json.loads(texto.removeprefix("\ufeff"), parse_constant=_recusar_constante)
        if _profundidade_excedida(documento):
            raise ValueError(f"mais de {PROFUNDIDADE_MAXIMA} níveis de aninhamento")
        json.dumps(documento, ensure_ascii=False).encode("utf-8")      # surrogate solto não grava em UTF-8
    except (ValueError, RecursionError) as erro:
        return None, [ErroGrafo("json.invalid", "", f"não é um JSON válido: {str(erro)[:200]}")]
    return documento, []


def carregar(caminho):
    documento, erros = ler(Path(caminho).read_bytes())
    erros = erros or validar(documento)
    if erros:
        raise GrafoInvalido(erros)
    return documento


# ------------------------------------------------------------------ etapas de validação
def validar(documento):
    """Lista de erros; a validação para na primeira etapa que encontrar algum."""
    for etapa in (_versao, _forma, _identidade, _referencias, _estrutura, _alcance):
        erros = etapa(documento)
        if erros:
            return sorted(set(erros), key=lambda e: (e.caminho, e.codigo))
    return []


def _versao(doc):
    if not isinstance(doc, dict) or doc.get("format") != "picking-graph":
        return []
    versao = doc.get("version")
    achado = re.fullmatch(r"([0-9]+)\.[0-9]+", versao) if isinstance(versao, str) else None
    if achado and int(achado[1]) != VERSAO_MAIOR:
        return [ErroGrafo("version.unsupported", "/version",
                          f"o arquivo é da versão {versao}; este programa lê apenas a versão {VERSAO_MAIOR}.x")]
    return []


def _padrao(_validador, padrao, instancia, _esquema):
    # no JSON Schema o `$` é o fim do texto; no `re` do Python ele também aceita um `\n` final
    final = padrao[:-1] + r"\Z" if padrao.endswith("$") else padrao
    if isinstance(instancia, str) and not re.search(final, instancia):
        yield ValidationError(f"{instancia!r} não segue o padrão {padrao!r}")


_Validador = validators.extend(Draft202012Validator, {"pattern": _padrao})


def _forma(doc):
    erros = []
    for falha in _Validador(esquema()).iter_errors(doc):
        caminho = list(falha.absolute_path)
        if falha.validator == "required":
            alvos = [caminho + [k] for k in falha.validator_value if k not in falha.instance]
        elif falha.validator == "additionalProperties":
            conhecidas = falha.schema.get("properties", {})
            padroes = falha.schema.get("patternProperties", {})
            alvos = [caminho + [k] for k in falha.instance
                     if k not in conhecidas and not any(re.search(p, k) for p in padroes)]
        else:
            alvos = [caminho]
        erros += [ErroGrafo(f"schema.{falha.validator}", _ponteiro(*alvo), falha.message[:200]) for alvo in alvos]
    # um campo de tipo errado acusa só o tipo
    de_tipo = {e.caminho for e in erros if e.codigo == "schema.type"}
    return [e for e in erros if e.codigo == "schema.type" or e.caminho not in de_tipo]


def _colecoes(doc):
    """Espaços de nomes: [[(ponteiro, id)], ...]; arestas e portas dividem um."""
    def ids(chave, itens):
        return [(_ponteiro(*chave, i, "id"), item["id"]) for i, item in enumerate(itens)]
    placement = doc.get("placement", {})
    portas = [(_ponteiro("placement", "ports", i), p) for i, p in enumerate(placement.get("ports", []))]
    return [ids(["nodes"], doc["nodes"]), ids(["edges"], doc["edges"]) + portas,
            ids(["containerTypes"], doc["containerTypes"]), ids(["containers"], doc["containers"]),
            ids(["areas"], doc["areas"]), ids(["placement", "positions"], placement.get("positions", [])),
            ids(["fixedCosts"], doc.get("fixedCosts", []))]


def _identidade(doc):
    erros = []
    for colecao in _colecoes(doc):
        vistos = set()
        for caminho, ident in colecao:
            if ident in vistos:
                erros.append(ErroGrafo("id.duplicate", caminho, f"id repetido: {ident}"))
            vistos.add(ident)
    pilha = [([], doc)]
    while pilha:
        caminho, valor = pilha.pop()
        if isinstance(valor, dict):
            pilha += [(caminho + [k], v) for k, v in valor.items()]
        elif isinstance(valor, list):
            pilha += [(caminho + [i], v) for i, v in enumerate(valor)]
        elif isinstance(valor, float) and not valor.is_integer():
            erros.append(ErroGrafo("number.not_integer", _ponteiro(*caminho), f"número não inteiro: {valor}"))
        elif isinstance(valor, (int, float)) and abs(valor) > INTEIRO_MAXIMO:
            erros.append(ErroGrafo("number.out_of_range", _ponteiro(*caminho), "número fora do intervalo seguro"))
    return erros


def _referencias(doc):
    erros = []

    def exigir(ident, conhecidos, *caminho):
        if ident not in conhecidos:
            erros.append(ErroGrafo("ref.missing", _ponteiro(*caminho), f"referência inexistente: {ident}"))

    nos = {n["id"] for n in doc["nodes"]}
    arestas = {e["id"] for e in doc["edges"]}
    placement = doc.get("placement", {})
    alvos = arestas | set(placement.get("ports", []))
    tipos = {t["id"] for t in doc["containerTypes"]}
    areas = {a["id"] for a in doc["areas"]}
    containers = {c["id"] for c in doc["containers"]}
    posicoes = {p["id"] for p in placement.get("positions", [])}
    for i, e in enumerate(doc["edges"]):
        exigir(e["from"], nos, "edges", i, "from")
        exigir(e["to"], nos, "edges", i, "to")
        if "host" in e:
            exigir(e["host"], alvos, "edges", i, "host")
    for i, c in enumerate(doc["containers"]):
        exigir(c["type"], tipos, "containers", i, "type")
        exigir(c["area"], areas, "containers", i, "area")
        for j, acesso in enumerate(c["access"]):
            exigir(acesso["edge"], alvos, "containers", i, "access", j, "edge")
    for i, p in enumerate(placement.get("positions", [])):
        exigir(p["edge"], arestas, "placement", "positions", i, "edge")
        for j, troca in enumerate(p.get("lengths", [])):
            exigir(troca["edge"], arestas, "placement", "positions", i, "lengths", j, "edge")
        for j, retirado in enumerate(p.get("removes", [])):
            exigir(retirado, containers, "placement", "positions", i, "removes", j)
    for j, ident in enumerate(placement.get("preview", [])):
        exigir(ident, posicoes, "placement", "preview", j)
    for i, cenario in enumerate(placement.get("comparisons", [])):
        for j, ident in enumerate(cenario["positions"]):
            exigir(ident, posicoes, "placement", "comparisons", i, "positions", j)
    rota = doc["route"]
    exigir(rota["entry"], nos, "route", "entry")
    exigir(rota["exit"], nos, "route", "exit")
    for chave in ("aisles", "crossings"):
        for j, ident in enumerate(rota.get(chave, [])):
            exigir(ident, arestas, "route", chave, j)
    return erros


def _estrutura(doc):
    erros = []

    def erro(codigo, mensagem, *caminho):
        erros.append(ErroGrafo(codigo, _ponteiro(*caminho), mensagem))

    _regras_de_arestas(doc, erro)
    _regras_de_areas(doc, erro)
    _regras_de_placement(doc, erro)
    _regras_de_rota(doc, erro)
    _regras_de_geometria(doc, erro)
    return erros


def _retangulo(doc, container, tipos):
    """(x0, y0, x1, y1) do container: rotação 90/270 troca comprimento e profundidade."""
    tipo = tipos[container["type"]]
    comprimento, profundidade = int(tipo["lengthMm"]), int(tipo["depthMm"])  # inteiros escritos com ponto (3000.0) valem
    largura, altura = (profundidade, comprimento) if container["rotation"] % 180 else (comprimento, profundidade)
    x, y = int(container["x"]), int(container["y"])
    return x, y, x + largura, y + altura


def _atravessa(p, q, retangulo):
    """O segmento p-q passa pelo interior aberto do retângulo? (Liang-Barsky exato, em frações.)"""
    inferior, superior = Fraction(0), Fraction(1)
    for eixo in (0, 1):
        a, d = p[eixo], q[eixo] - p[eixo]
        minimo, maximo = retangulo[eixo], retangulo[eixo + 2]
        if d == 0:
            if not minimo < a < maximo:
                return False
            continue
        t1, t2 = sorted((Fraction(minimo - a, d), Fraction(maximo - a, d)))
        inferior, superior = max(inferior, t1), min(superior, t2)
    return inferior < superior


def _regras_de_geometria(doc, erro):
    tipos = {t["id"]: t for t in doc["containerTypes"]}
    retangulos = [_retangulo(doc, c, tipos) for c in doc["containers"]]
    for i, (x0, y0, x1, y1) in enumerate(retangulos):
        for ax0, ay0, ax1, ay1 in retangulos[:i]:
            if min(x1, ax1) > max(x0, ax0) and min(y1, ay1) > max(y0, ay0):
                erro("container.overlap", "container sobreposto a outro", "containers", i)
                break
    nos = {n["id"]: (int(n["x"]), int(n["y"])) for n in doc["nodes"]}
    for j, e in enumerate(doc["edges"]):
        if e["kind"] != "excursion" and any(_atravessa(nos[e["from"]], nos[e["to"]], r) for r in retangulos):
            erro("edge.crosses_container", "a aresta desenhada atravessa um container", "edges", j)


def _regras_de_arestas(doc, erro):
    excursoes = {e["id"] for e in doc["edges"] if e["kind"] == "excursion"}
    for i, e in enumerate(doc["edges"]):
        if e["kind"] != "excursion":
            if "host" in e:
                erro("edge.host_forbidden", "só excursão tem host", "edges", i, "host")
            continue
        if "host" not in e:
            erro("edge.host_missing", "excursão sem host", "edges", i)
        elif e["host"] in excursoes:
            erro("edge.host_invalid", "o host de uma excursão não pode ser outra excursão", "edges", i, "host")
        if "lengthMm" not in e:
            erro("edge.length_missing", "excursão sem lengthMm (o custo da visita)", "edges", i)
    for i, p in enumerate(doc.get("placement", {}).get("positions", [])):
        if p["edge"] in excursoes:
            erro("edge.host_invalid", "uma posição não pode ficar sobre uma excursão", "placement", "positions", i, "edge")


def _regras_de_areas(doc, erro):
    tipos = {t["id"]: t for t in doc["containerTypes"]}
    classes_vistas, longarinas = set(), 0
    for i, area in enumerate(doc["areas"]):
        membros = [(j, c) for j, c in enumerate(doc["containers"]) if c["area"] == area["id"]]
        preenchimento = area["fill"]
        if "dispatch" in area and preenchimento != "bin-first-fit":
            erro("area.dispatch_forbidden", "dispatch só vale em bin-first-fit", "areas", i, "dispatch")
        if "regions" in area and preenchimento != "position-next-fit":
            erro("area.regions_forbidden", "regions só vale em position-next-fit", "areas", i, "regions")
        if preenchimento == "rack-first-fit":
            longarinas += 1
            if longarinas > 1:
                erro("area.multiple_rack", "há mais de uma área de longarinas", "areas", i)
        if not membros:
            erro("area.empty", f"área sem containers: {area['id']}", "areas", i)
            continue
        capacidades = [tipos[c["type"]]["capacity"] for _, c in membros]
        classes = {classe for cap in capacidades for classe in cap}
        if classes & classes_vistas:
            erro("area.class_conflict", "classe atendida por mais de uma área", "areas", i)
        classes_vistas |= classes
        if preenchimento == "rack-first-fit":
            _regras_de_longarinas(membros, capacidades, erro)
        elif len(classes) > 1:
            erro("area.multiclass", "esta regra de preenchimento aceita uma classe só", "areas", i)
        elif preenchimento == "bin-first-fit":
            if len({cap[classe]["binSize"] for cap in capacidades for classe in cap}) > 1:
                erro("area.mixed_bin_size", "andares de tamanhos diferentes na mesma fila", "areas", i)
        if preenchimento == "position-next-fit":
            _regras_de_regioes(i, area, membros, erro)
        else:
            for j, c in membros:
                if "region" in c:
                    erro("container.region_invalid", "região em área sem regiões", "containers", j, "region")


def _regras_de_longarinas(membros, capacidades, erro):
    def so_andares(cap):
        return {classe: (v["bins"], v["binSize"]) for classe, v in cap.items()}

    padrao = so_andares(capacidades[0])
    rotulos = set()
    for (j, c), cap in zip(membros, capacidades):
        if so_andares(cap) != padrao:
            erro("capacity.missing", "longarinas da mesma área precisam das mesmas capacidades", "containers", j, "type")
        if "side" not in c or "number" not in c:
            erro("container.label_missing", "longarina sem side ou number", "containers", j)
            continue
        rotulo = (c["access"][0]["edge"], c["number"])
        if rotulo in rotulos:
            erro("container.label_duplicate", "number repetido na mesma rua", "containers", j, "number")
        rotulos.add(rotulo)


def _regras_de_regioes(i, area, membros, erro):
    if "regions" not in area:
        erro("area.regions_missing", "position-next-fit exige regions", "areas", i)
        return
    acessos = {}
    for j, c in membros:
        regiao = c.get("region")
        if regiao not in area["regions"]:
            erro("container.region_invalid", "região ausente ou fora das regiões da área", "containers", j)
            continue
        acesso = [a["edge"] for a in c["access"]]
        if acessos.setdefault(regiao, acesso) != acesso:
            erro("region.mixed_access", "containers da mesma região com acessos diferentes", "containers", j, "access")
    for k, regiao in enumerate(area["regions"]):
        if not any(c.get("region") == regiao for _, c in membros):
            erro("area.region_empty", f"região sem containers: {regiao}", "areas", i, "regions", k)


def _regras_de_placement(doc, erro):
    placement = doc.get("placement")
    if placement is None:
        return
    portas, maximo, posicoes = len(placement["ports"]), placement["maxPerPosition"], placement["positions"]
    if maximo * len(posicoes) < portas:
        erro("placement.too_small", "não há lugar para todas as estruturas", "placement")
        return

    def conferir_escolha(escolha, *caminho):
        if len(escolha) != portas:
            erro("placement.arity", f"são esperadas {portas} posições", *caminho)
        elif max(Counter(escolha).values()) > maximo:
            erro("placement.over_max", "posição usada acima de maxPerPosition", *caminho)

    conferir_escolha(placement["preview"], "placement", "preview")
    for i, cenario in enumerate(placement.get("comparisons", [])):
        conferir_escolha(cenario["positions"], "placement", "comparisons", i, "positions")

    areas = {a["id"]: a["fill"] for a in doc["areas"]}
    longarinas = {c["id"] for c in doc["containers"] if areas[c["area"]] == "rack-first-fit"}
    excursoes = {e["id"] for e in doc["edges"] if e["kind"] == "excursion"}
    retirados, retiradas_ok = set(), True
    for i, p in enumerate(posicoes):
        for j, troca in enumerate(p.get("lengths", [])):
            if troca["edge"] in excursoes:
                erro("placement.length_invalid", "excursão não muda de comprimento por posição",
                     "placement", "positions", i, "lengths", j, "edge")
        if "removes" not in p:
            continue
        if len(p["removes"]) < min(maximo, portas):
            retiradas_ok = False
            erro("placement.removes_short", "faltam containers a retirar", "placement", "positions", i, "removes")
        for j, ident in enumerate(p["removes"]):
            if ident not in longarinas or ident in retirados:
                retiradas_ok = False
                erro("placement.removes_invalid", "só longarinas, cada uma retirada por uma posição",
                     "placement", "positions", i, "removes", j)
            retirados.add(ident)
    if retiradas_ok:
        com = sum(1 for p in posicoes if "removes" in p)
        sem = len(posicoes) - com
        # nº mínimo e máximo de estruturas que podem cair em posições que retiram uma longarina
        if max(0, portas - maximo * sem) != min(portas, maximo * com):
            erro("placement.slots_vary", "o total de longarinas muda entre candidatas", "placement")


def comprimento_desenhado(aresta, nos):
    if "lengthMm" in aresta:
        return aresta["lengthMm"]
    a, b = nos[aresta["from"]], nos[aresta["to"]]
    return abs(a["x"] - b["x"]) + abs(a["y"] - b["y"])


def _regras_de_rota(doc, erro):
    rota = doc["route"]
    if rota["policy"] != "serpentine":
        return
    faltando = [k for k in ("aisles", "crossings", "lastAisleEven") if k not in rota]
    for k in faltando:
        erro("route.field_missing", f"a serpentina exige {k}", "route", k)
    longarinas = {a["id"] for a in doc["areas"] if a["fill"] == "rack-first-fit"}
    ruas_do_grafo = {e["id"] for e in doc["edges"] if e["kind"] == "aisle"}
    for j, c in enumerate(doc["containers"]):
        if len(c["access"]) != 1:
            erro("route.multiple_access", "a serpentina exige um acesso por container", "containers", j, "access")
        if c["area"] in longarinas and any(a["edge"] not in ruas_do_grafo for a in c["access"]):
            erro("route.rack_access", "na serpentina, longarina só fica em rua", "containers", j, "access")
    if faltando:
        return
    arestas = {e["id"]: e for e in doc["edges"]}
    nos = {n["id"]: n for n in doc["nodes"]}
    for chave, tipo, codigo in (("aisles", "aisle", "route.aisle_invalid"),
                                ("crossings", "cross", "route.crossing_invalid")):
        vistos = set()
        for j, ident in enumerate(rota[chave]):
            if arestas[ident]["kind"] != tipo or ident in vistos:
                erro(codigo, f"esperada uma aresta {tipo} sem repetição", "route", chave, j)
            vistos.add(ident)
    if len(rota["crossings"]) != len(rota["aisles"]):
        erro("route.aisle_count", "é preciso uma travessia por rua", "route", "crossings")
    ruas = [(j, arestas[i]) for j, i in enumerate(rota["aisles"]) if arestas[i]["kind"] == "aisle"]
    if ruas:
        padrao = comprimento_desenhado(ruas[0][1], nos)
        for j, rua in ruas[1:]:
            if comprimento_desenhado(rua, nos) != padrao:
                erro("route.aisle_lengths", "a serpentina exige ruas do mesmo comprimento", "route", "aisles", j)
    for i, p in enumerate(doc.get("placement", {}).get("positions", [])):
        for k, troca in enumerate(p.get("lengths", [])):
            if troca["edge"] in rota["aisles"]:
                erro("route.aisle_lengths", "posição não pode mudar o comprimento de uma rua",
                     "placement", "positions", i, "lengths", k, "edge")


def _alcancaveis(inicio, vizinhos):
    vistos, fila = {inicio}, deque([inicio])
    while fila:
        for proximo in vizinhos.get(fila.popleft(), ()):
            if proximo not in vistos:
                vistos.add(proximo)
                fila.append(proximo)
    return vistos


def resolver_acesso(ident, arestas, posicoes_por_porta):
    """Arestas caminháveis a que um acesso leva: segue o host da excursão e abre a porta nas posições."""
    if ident in posicoes_por_porta:
        return list(posicoes_por_porta[ident])
    aresta = arestas[ident]
    if aresta["kind"] == "excursion":
        return resolver_acesso(aresta["host"], arestas, posicoes_por_porta)
    return [ident]


def _alcance(doc):
    arestas = {e["id"]: e for e in doc["edges"]}
    ida, volta = {}, {}
    for e in doc["edges"]:
        if e["kind"] == "excursion":
            continue
        pares = [(e["from"], e["to"])] + ([(e["to"], e["from"])] if e["direction"] == "both" else [])
        for a, b in pares:
            ida.setdefault(a, []).append(b)
            volta.setdefault(b, []).append(a)
    rota = doc["route"]
    da_entrada = _alcancaveis(rota["entry"], ida)
    if rota["exit"] not in da_entrada:
        return [ErroGrafo("route.exit_unreachable", "/route/exit", "a saída não é alcançável a partir da entrada")]
    ate_a_saida = _alcancaveis(rota["exit"], volta)

    def utilizavel(ident):
        e = arestas[ident]
        pontas = (e["from"], e["to"])
        if e["direction"] == "forward":
            return e["from"] in da_entrada and e["to"] in ate_a_saida
        return any(p in da_entrada for p in pontas) and any(p in ate_a_saida for p in pontas)

    placement = doc.get("placement", {})
    por_porta = {porta: [p["edge"] for p in placement.get("positions", [])] for porta in placement.get("ports", [])}
    percorridas = (set(rota["aisles"]) | set(rota["crossings"])) if rota["policy"] == "serpentine" else None
    erros = []
    if rota["policy"] == "serpentine" and len(rota["aisles"]) >= 2:
        # Layout serpentine exige ligação de fundo caminhável (sem usar arestas `aisle`) entre ruas vizinhas
        fundo_adj: dict[str, list[str]] = {}
        for e in doc["edges"]:
            if e["kind"] in ("excursion", "aisle"):
                continue
            fundo_adj.setdefault(e["from"], []).append(e["to"])
            if e["direction"] == "both":
                fundo_adj.setdefault(e["to"], []).append(e["from"])
        fundos = []
        for rua_id, trav_id in zip(rota["aisles"], rota["crossings"]):
            rua, trav = arestas[rua_id], arestas[trav_id]
            pontas_trav = {trav["from"], trav["to"]}
            if rua["from"] in pontas_trav:
                fundos.append(rua["to"])
            elif rua["to"] in pontas_trav:
                fundos.append(rua["from"])
            else:
                fundos.append(rua["to"])
        for k in range(1, len(fundos)):
            if fundos[k] not in _alcancaveis(fundos[k - 1], fundo_adj):
                erros.append(ErroGrafo(
                    "route.back_corridor_missing",
                    _ponteiro("route", "aisles", k),
                    f"sem ligação de fundo entre as ruas {rota['aisles'][k - 1]} e {rota['aisles'][k]}",
                ))
    for i, c in enumerate(doc["containers"]):
        destinos = [resolver_acesso(a["edge"], arestas, por_porta) for a in c["access"]]
        serve = any(all(utilizavel(x) for x in d) for d in destinos)
        na_rota = percorridas is None or all(x in percorridas for d in destinos for x in d)
        if not (serve and na_rota):
            erros.append(ErroGrafo("container.unreachable", _ponteiro("containers", i),
                                   f"não há como a rota chegar a {c['id']}"))
    return erros


def _posicionamento(documento):
    """(ids das posições, nº de portas, máximo por posição) ou None."""
    placement = documento.get("placement")
    if placement is None:
        return None
    return [p["id"] for p in placement["positions"]], len(placement["ports"]), placement["maxPerPosition"]


def candidatas(documento):
    """Escolhas de posições (uma por porta), na ordem que desempata o ranking: a da combinação com
    repetição. Só monta escolhas válidas; confira o tamanho antes com `contar_candidatas`."""
    dados = _posicionamento(documento)
    if dados is None:
        return [()]
    ids, portas, maximo = dados

    def montar(inicio, faltam):
        if not faltam:
            yield ()
            return
        for i in range(inicio, len(ids)):
            if (len(ids) - i) * maximo < faltam:        # o que resta já não comporta as estruturas
                return
            for quantas in range(min(maximo, faltam), 0, -1):
                for resto in montar(i + 1, faltam - quantas):
                    yield (ids[i],) * quantas + resto

    return list(montar(0, portas))


def primeira_candidata(documento):
    """A primeira da lista: as posições, em ordem, cheias até o máximo."""
    dados = _posicionamento(documento)
    if dados is None:
        return ()
    ids, portas, maximo = dados
    return tuple(ids[i // maximo] for i in range(portas))


def contar_candidatas(documento):
    """Quantas candidatas há, sem listá-las."""
    dados = _posicionamento(documento)
    if dados is None:
        return 1
    ids, portas, maximo = dados
    formas = [1] + [0] * portas                          # formas[k]: jeitos de colocar k estruturas
    for _ in ids:
        acumulado = [0, *itertools.accumulate(formas)]
        formas = [acumulado[k + 1] - acumulado[max(0, k - maximo)] for k in range(portas + 1)]
    return formas[portas]


def retiradas(documento, candidata):
    """Longarinas que a candidata tira: a k-ésima estrutura numa posição retira `removes[k]`."""
    if documento.get("placement") is None:
        return set()
    posicoes = {p["id"]: p for p in documento["placement"]["positions"]}
    return {ident for posicao, quantas in Counter(candidata).items()
            for ident in posicoes[posicao].get("removes", [])[:quantas]}


# ------------------------------------------------------------------ forma canônica
def _ordenar(valor, regra):
    if "$ref" in regra:
        regra = esquema()["$defs"][regra["$ref"].rsplit("/", 1)[1]]
    if isinstance(valor, dict):
        conhecidas = regra.get("properties", {})
        outras = regra.get("additionalProperties")
        outras = outras if isinstance(outras, dict) else {}
        saida = {k: _ordenar(valor[k], conhecidas[k]) for k in conhecidas if k in valor}
        for k in sorted(set(valor) - set(conhecidas)):
            saida[k] = _ordenar(valor[k], {} if k.startswith("x-") else outras)
        return saida
    if isinstance(valor, list):
        return [_ordenar(v, regra.get("items", {})) for v in valor]
    if isinstance(valor, float):
        return int(valor)
    return valor


def canonico(documento):
    """Texto canônico de um documento válido: mesmos bytes aqui e no TypeScript."""
    return json.dumps(_ordenar(documento, esquema()), ensure_ascii=False, indent=2, allow_nan=False) + "\n"

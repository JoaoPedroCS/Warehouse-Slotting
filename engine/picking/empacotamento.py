"""Distribui os SKUs nas áreas do grafo, com as três regras de preenchimento de `engine/schema/grafo.md`.

Invariantes de precisão:
- nenhum container/andar fica com capacidade negativa;
- um SKU maior que qualquer região vai só ele para a sobra;
- no rodízio (`round-robin`), o SKU é alocado fisicamente no próprio grupo percorrido.
"""
from dataclasses import dataclass, field

from picking import grafo


@dataclass
class Longarina:
    classe: str
    skus: list
    penetracao: int
    andares: list            # posições livres em cada andar aberto (sempre >= 0)


@dataclass(frozen=True)
class NoBolsao:
    sku: str
    area: str
    acessos: tuple           # por onde a rota alcança o SKU (igual ao container físico)
    container: str | None    # onde ele fica fisicamente (bin-first-fit)
    regiao: str | None       # região (position-next-fit)
    andar: int | None = None # posição do andar na fila (bin-first-fit)


@dataclass
class Alocacao:
    area_longarinas: str | None = None
    vagas_longarinas: int = 0                       # longarinas disponíveis em qualquer candidata
    longarinas: list = field(default_factory=list)  # da mais para a menos penetrada
    bolsao: list = field(default_factory=list)      # na ordem de colocação
    fixos: dict = field(default_factory=dict)       # marca -> SKUs com custo fixo fora do grafo
    sobra: list = field(default_factory=list)       # (sku, classe, penetração)
    sem_area: list = field(default_factory=list)    # classe que nenhuma área atende
    grandes_demais: list = field(default_factory=list)  # SKUs cuja pegada excede o andar (enviados à sobra)


def _acessos(container):
    return tuple(a["edge"] for a in container["access"])


def empacotar(documento, skus, penetracao):
    tipos = {t["id"]: t for t in documento["containerTypes"]}
    com_custo = {f["skuFlag"] for f in documento.get("fixedCosts", [])}
    alocacao = Alocacao()
    livres = []                                      # os que ocupam o grafo, na ordem do CSV
    for sku in skus.classe:
        marcas = skus.marcas[sku] & com_custo
        for marca in marcas:
            alocacao.fixos.setdefault(marca, []).append(sku)
        if not marcas:
            livres.append(sku)

    atendidas = set()
    for area in documento["areas"]:
        membros = [c for c in documento["containers"] if c["area"] == area["id"]]
        capacidades = {classe: v for c in membros for classe, v in tipos[c["type"]]["capacity"].items()}
        atendidas |= set(capacidades)
        fila = [s for s in livres if skus.classe[s] in capacidades]
        preencher = {"rack-first-fit": _longarinas, "bin-first-fit": _andares,
                     "position-next-fit": _regioes}[area["fill"]]
        preencher(alocacao, documento, area, membros, tipos, capacidades, fila, skus, penetracao)
    alocacao.sem_area = [s for s in livres if skus.classe[s] not in atendidas]
    return alocacao


def _longarinas(alocacao, documento, area, membros, tipos, capacidades, fila, skus, penetracao):
    """First-fit por densidade; o andar não é cruzado e cada longarina serve a uma classe."""
    def pen(s):
        return penetracao.get(s, 0)
    posicoes = {classe: v["bins"] * v["binSize"] for classe, v in capacidades.items()}
    retiradas = grafo.retiradas(documento, grafo.primeira_candidata(documento))   # o total não varia
    vagas = len(membros) - len(retiradas)
    fila.sort(key=lambda s: pen(s) * posicoes[skus.classe[s]] / skus.footprint[s], reverse=True)
    longarinas, por_classe = [], {classe: [] for classe in capacidades}
    for sku in fila:
        classe, f = skus.classe[sku], skus.footprint[sku]
        andares, tamanho = capacidades[classe]["bins"], capacidades[classe]["binSize"]
        if f > tamanho:
            alocacao.grandes_demais.append(sku)
            alocacao.sobra.append((sku, classe, pen(sku)))
            continue
        destino = None
        for longarina in por_classe[classe]:
            for i, livre in enumerate(longarina.andares):
                if livre >= f:
                    longarina.andares[i] -= f
                    destino = longarina
                    break
            if destino:
                break
            if len(longarina.andares) < andares:
                longarina.andares.append(tamanho - f)
                destino = longarina
                break
        if destino:
            destino.skus.append(sku)
            destino.penetracao += pen(sku)
        elif len(longarinas) < vagas:
            nova = Longarina(classe, [sku], pen(sku), [tamanho - f])
            longarinas.append(nova)
            por_classe[classe].append(nova)
        else:
            alocacao.sobra.append((sku, classe, pen(sku)))
    longarinas.sort(key=lambda x: x.penetracao, reverse=True)
    alocacao.area_longarinas = area["id"]
    alocacao.vagas_longarinas = vagas
    alocacao.longarinas = longarinas


def _por_densidade(fila, skus, penetracao):
    return sorted(fila, key=lambda s: penetracao.get(s, 0) / skus.footprint[s], reverse=True)


def _andares(alocacao, documento, area, membros, tipos, capacidades, fila, skus, penetracao):
    """First-fit em andares. Com `dispatch: "round-robin"`, distribui fisicamente entre os grupos de acesso."""
    (classe,) = capacidades
    tamanho_andar = next(iter(capacidades.values()))["binSize"]
    if area.get("dispatch") == "round-robin":
        grupos = list(dict.fromkeys(map(_acessos, membros)))
        filas_grupo = {
            g: [(c, tipos[c["type"]]["capacity"][classe]["binSize"])
                for c in membros if _acessos(c) == g
                for _ in range(tipos[c["type"]]["capacity"][classe]["bins"])]
            for g in grupos
        }
        abertos_grupo = {g: [] for g in grupos}
        prox = 0
        for sku in _por_densidade(fila, skus, penetracao):
            f = skus.footprint[sku]
            if f > tamanho_andar:
                alocacao.grandes_demais.append(sku)
                alocacao.sobra.append((sku, classe, penetracao.get(sku, 0)))
                continue
            colocado = False
            for passo in range(len(grupos)):
                idx_grupo = (prox + passo) % len(grupos)
                g = grupos[idx_grupo]
                abertos, andares = abertos_grupo[g], filas_grupo[g]
                destino = next((i for i, livre in enumerate(abertos) if livre >= f), None)
                if destino is not None:
                    abertos[destino] -= f
                elif len(abertos) < len(andares):
                    destino = len(abertos)
                    abertos.append(andares[destino][1] - f)
                else:
                    continue
                container = andares[destino][0]
                alocacao.bolsao.append(NoBolsao(sku, area["id"], g, container["id"], None, destino))
                prox = (idx_grupo + 1) % len(grupos)
                colocado = True
                break
            if not colocado:
                alocacao.sobra.append((sku, classe, penetracao.get(sku, 0)))
        return

    andares = [(c, tipos[c["type"]]["capacity"][classe]["binSize"])
               for c in membros for _ in range(tipos[c["type"]]["capacity"][classe]["bins"])]
    abertos = []
    for sku in _por_densidade(fila, skus, penetracao):
        f = skus.footprint[sku]
        if f > tamanho_andar:
            alocacao.grandes_demais.append(sku)
            alocacao.sobra.append((sku, classe, penetracao.get(sku, 0)))
            continue
        destino = next((i for i, livre in enumerate(abertos) if livre >= f), None)
        if destino is not None:
            abertos[destino] -= f
        elif len(abertos) < len(andares):
            destino = len(abertos)
            abertos.append(andares[destino][1] - f)
        else:
            alocacao.sobra.append((sku, classe, penetracao.get(sku, 0)))
            continue
        container = andares[destino][0]
        alocacao.bolsao.append(NoBolsao(sku, area["id"], _acessos(container), container["id"], None, destino))


def _regioes(alocacao, documento, area, membros, tipos, capacidades, fila, skus, penetracao):
    """Next-fit por posições: ao não caber, passa à região seguinte; SKU maior que toda região restante vai só ele à sobra."""
    (classe,) = capacidades
    regioes = []
    for nome in area["regions"]:
        da_regiao = [c for c in membros if c["region"] == nome]
        total = sum(v["bins"] * v["binSize"] for c in da_regiao for v in tipos[c["type"]]["capacity"].values())
        regioes.append((nome, total, _acessos(da_regiao[0])))
    atual, usadas = 0, 0
    for sku in _por_densidade(fila, skus, penetracao):
        f = skus.footprint[sku]
        if atual < len(regioes) and usadas + f <= regioes[atual][1]:
            nome, _, acessos = regioes[atual]
            usadas += f
            alocacao.bolsao.append(NoBolsao(sku, area["id"], acessos, None, nome))
            continue
        proxima = next((j for j in range(atual + 1, len(regioes)) if f <= regioes[j][1]), None)
        if proxima is None:
            alocacao.sobra.append((sku, classe, penetracao.get(sku, 0)))
            continue
        atual, usadas = proxima, f
        nome, _, acessos = regioes[atual]
        alocacao.bolsao.append(NoBolsao(sku, area["id"], acessos, None, nome))

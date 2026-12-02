"""Matriz de co-ocorrência e empacotamento ciente de afinidade entre SKUs."""
from collections import defaultdict

import numpy as np

from picking import dados, grafo
from picking.empacotamento import Alocacao, Longarina, _andares, _regioes


def matriz_afinidade(
    pedidos: dados.Pedidos,
    skus_validos: set[str] | None = None,
    max_itens_pedido: int = 25,
    min_suporte: int = 1,
) -> dict[str, dict[str, int]]:
    """Conta co-ocorrências entre pares de SKUs nos mesmos pedidos (somente no conjunto passado)."""
    ordem = np.argsort(pedidos.linhas_pedido, kind="stable")
    peds = pedidos.linhas_pedido[ordem]
    skus = pedidos.linhas_sku[ordem]
    _, inicios = np.unique(peds, return_index=True)

    cooc: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for idx_u, ini in enumerate(inicios.tolist()):
        fim = int(inicios[idx_u + 1]) if idx_u + 1 < len(inicios) else len(skus)
        itens = [s for s in skus[ini:fim].tolist() if skus_validos is None or s in skus_validos]
        if 2 <= len(itens) <= max_itens_pedido:
            for i in range(len(itens)):
                a = itens[i]
                da = cooc[a]
                for j in range(i + 1, len(itens)):
                    b = itens[j]
                    if a != b:
                        da[b] += 1
                        cooc[b][a] += 1
    if min_suporte <= 1:
        return {k: dict(v) for k, v in cooc.items()}
    return {
        k: {b: cnt for b, cnt in v.items() if cnt >= min_suporte}
        for k, v in cooc.items()
        if any(cnt >= min_suporte for cnt in v.values())
    }


def cabe_nos_andares(footprints: list[int], n_bins: int, bin_size: int) -> list[int] | None:
    """Verifica por First-Fit Decreasing se `footprints` cabem em `n_bins` andares de tamanho `bin_size`.

    Devolve a lista de espaços livres por andar (todos >= 0) se couber, ou `None` caso contrário.
    """
    if not footprints:
        return []
    if max(footprints) > bin_size:
        return None
    if sum(footprints) > n_bins * bin_size:
        return None
    andares: list[int] = []
    for f in sorted(footprints, reverse=True):
        alocado = False
        for i, livre in enumerate(andares):
            if livre >= f:
                andares[i] = livre - f
                alocado = True
                break
        if not alocado:
            if len(andares) >= n_bins:
                return None
            andares.append(bin_size - f)
    return andares


def _empacotar_estantes_com_afinidade(
    alocacao: Alocacao,
    documento: dict,
    area: dict,
    membros: list[dict],
    tipos: dict,
    capacidades: dict,
    fila: list[str],
    skus: dados.Skus,
    penetracao: dict[str, int],
    cooc: dict[str, dict[str, int]],
    peso_afinidade: float = 0.65,
) -> None:
    """Preenche estantes agrupando SKUs de alta densidade e co-ocorrência na mesma estante e classe."""
    posicoes = {classe: v["bins"] * v["binSize"] for classe, v in capacidades.items()}
    retiradas = grafo.retiradas(documento, grafo.primeira_candidata(documento))
    vagas = len(membros) - len(retiradas)

    restantes_por_classe: dict[str, list[str]] = {c: [] for c in capacidades}
    for s in fila:
        cl = skus.classe[s]
        fp = skus.footprint[s]
        if fp > capacidades[cl]["binSize"]:
            alocacao.grandes_demais.append(s)
            alocacao.sobra.append((s, cl, penetracao.get(s, 0)))
        else:
            restantes_por_classe[cl].append(s)

    for cl in restantes_por_classe:
        restantes_por_classe[cl].sort(
            key=lambda s: penetracao.get(s, 0) * posicoes[cl] / skus.footprint[s],
            reverse=True,
        )

    longarinas: list[Longarina] = []
    alocados_conjunto: set[str] = set()

    def pontuacao_semente(s: str, cl: str) -> float:
        return penetracao.get(s, 0) * posicoes[cl] / skus.footprint[s]

    while len(longarinas) < vagas:
        # Escolhe a classe com o melhor SKU semente remanescente
        melhor_cl = None
        melhor_score = -1.0
        for cl, lista in restantes_por_classe.items():
            while lista and lista[0] in alocados_conjunto:
                lista.pop(0)
            if lista:
                sc = pontuacao_semente(lista[0], cl)
                if sc > melhor_score:
                    melhor_score = sc
                    melhor_cl = cl
        if melhor_cl is None:
            break

        lista = restantes_por_classe[melhor_cl]
        semente = lista.pop(0)
        alocados_conjunto.add(semente)
        n_bins = capacidades[melhor_cl]["bins"]
        bin_size = capacidades[melhor_cl]["binSize"]
        andares = [bin_size - skus.footprint[semente]]
        skus_lg = [semente]
        pen_total = penetracao.get(semente, 0)

        # Completa a estante escolhendo entre os candidatos da mesma classe os que equilibram densidade + afinidade
        # Avalia uma janela ampla dos candidatos mais densos + todos os vizinhos com co-ocorrência direta
        while True:
            livre_max = max(andares) if len(andares) == n_bins else bin_size
            if livre_max <= 0:
                break
            candidatos: list[str] = []
            vistos: set[str] = set()
            # Top por densidade
            for cand in lista:
                if cand in alocados_conjunto:
                    continue
                if skus.footprint[cand] <= livre_max:
                    candidatos.append(cand)
                    vistos.add(cand)
                    if len(candidatos) >= 40:
                        break
            # Vizinhos co-comprados da mesma classe
            for u in skus_lg:
                for viz in cooc.get(u, ()):
                    if viz not in alocados_conjunto and viz not in vistos and skus.classe.get(viz) == melhor_cl:
                        if skus.footprint[viz] <= livre_max:
                            candidatos.append(viz)
                            vistos.add(viz)

            if not candidatos:
                break

            melhor_cand = None
            melhor_val = -1.0
            for cand in candidatos:
                fp = skus.footprint[cand]
                dens = penetracao.get(cand, 0) / fp
                afin = sum(cooc.get(cand, {}).get(u, 0) for u in skus_lg) / fp
                # Só aceita item muito menos denso se a afinidade com o grupo compensar fortemente
                val = dens + peso_afinidade * afin
                if val > melhor_val:
                    melhor_val = val
                    melhor_cand = cand
            if melhor_cand is None:
                break

            fp = skus.footprint[melhor_cand]
            colocado = False
            for i, livre in enumerate(andares):
                if livre >= fp:
                    andares[i] -= fp
                    colocado = True
                    break
            if not colocado and len(andares) < n_bins:
                andares.append(bin_size - fp)
                colocado = True
            if not colocado:
                break
            alocados_conjunto.add(melhor_cand)
            skus_lg.append(melhor_cand)
            pen_total += penetracao.get(melhor_cand, 0)

        longarinas.append(Longarina(melhor_cl, skus_lg, pen_total, andares))

    for cl, lista in restantes_por_classe.items():
        for s in lista:
            if s not in alocados_conjunto:
                alocacao.sobra.append((s, cl, penetracao.get(s, 0)))

    longarinas.sort(key=lambda x: x.penetracao, reverse=True)
    alocacao.area_longarinas = area["id"]
    alocacao.vagas_longarinas = vagas
    alocacao.longarinas = longarinas


def empacotar_com_afinidade(
    documento: dict,
    skus: dados.Skus,
    pedidos: dados.Pedidos,
    peso_afinidade: float = 0.65,
    min_suporte: int = 3,
) -> Alocacao:
    """Como `empacotar`, mas agrupa SKUs co-comprados dentro das estantes respeitando capacidade e classe."""
    tipos = {t["id"]: t for t in documento["containerTypes"]}
    com_custo = {f["skuFlag"] for f in documento.get("fixedCosts", [])}
    alocacao = Alocacao()
    livres: list[str] = []
    for sku in skus.classe:
        marcas = skus.marcas[sku] & com_custo
        for marca in marcas:
            alocacao.fixos.setdefault(marca, []).append(sku)
        if not marcas:
            livres.append(sku)

    cooc = matriz_afinidade(pedidos, set(livres), min_suporte=min_suporte)
    penetracao = pedidos.penetracao
    atendidas: set[str] = set()

    for area in documento["areas"]:
        membros = [c for c in documento["containers"] if c["area"] == area["id"]]
        capacidades = {classe: v for c in membros for classe, v in tipos[c["type"]]["capacity"].items()}
        atendidas |= set(capacidades)
        fila = [s for s in livres if skus.classe[s] in capacidades]
        if area["fill"] == "rack-first-fit":
            _empacotar_estantes_com_afinidade(
                alocacao, documento, area, membros, tipos, capacidades, fila, skus, penetracao, cooc, peso_afinidade
            )
        elif area["fill"] == "bin-first-fit":
            _andares(alocacao, documento, area, membros, tipos, capacidades, fila, skus, penetracao)
        else:
            _regioes(alocacao, documento, area, membros, tipos, capacidades, fila, skus, penetracao)

    alocacao.sem_area = [s for s in livres if skus.classe[s] not in atendidas]
    return alocacao

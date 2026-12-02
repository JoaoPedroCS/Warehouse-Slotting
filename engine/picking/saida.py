"""A saída do motor: o endereçamento (com o mapa físico) e as métricas."""
import csv
import hashlib
import io
import json
from collections import Counter
from pathlib import Path

from picking import grafo

COLUNAS = ["sku", "descricao", "classe", "footprint", "penetracao", "destino", "area", "rua", "entre_ruas",
           "longarina", "lado", "bolsao", "bloco", "regiao", "container", "bolsao_na_rota", "rua_na_rota",
           "custo_fixo"]
LADOS = {"odd": "ímpar", "even": "par", "single": "único"}


# ------------------------------------------------------------------ endereçamento
def _linha(resultado, sku, destino, **campos):
    skus = resultado.skus
    linha = dict.fromkeys(COLUNAS, "")
    linha.update(sku=sku, descricao=skus.descricao.get(sku, ""), classe=skus.classe[sku],
                 footprint=skus.footprint[sku], penetracao=resultado.pedidos.penetracao.get(sku, 0),
                 destino=destino, **campos)
    return linha


def _local(rota, acesso, compilada):
    """Onde o acesso fica na candidata: numa rua, na travessia entre ruas, ou livre (shortest)."""
    bit, alcance, _ = rota.toque(acesso, compilada)
    if bit:
        return {"rua": alcance}
    if alcance > 0:
        return {"entre_ruas": f"{alcance - 1}-{alcance}"}
    return {}


def vagas_ocupadas(resultado, compilada, arranjo=None):
    """(longarina, rua, vaga) de cada longarina alocada; `arranjo` é a rua de cada uma (padrão: o final).
    Em cada rua, as longarinas mais penetradas ficam nas posições de número menor."""
    rota, alocacao = resultado.avaliador.rota, resultado.alocacao
    arranjo = resultado.busca.arranjo if arranjo is None else arranjo
    for rua in range(1, rota.n + 1):
        vagas = sorted((c for c, r in rota.longarinas if r == rua and c["id"] not in compilada.retiradas),
                       key=lambda c: c["number"])
        da_rua = [alocacao.longarinas[i] for i in range(len(arranjo)) if arranjo[i] == rua]
        da_rua.sort(key=lambda x: x.penetracao, reverse=True)
        for vaga, longarina in zip(vagas, da_rua, strict=False):
            yield longarina, rua, vaga


def _em_longarinas(resultado, compilada, arranjo=None):
    for longarina, rua, vaga in vagas_ocupadas(resultado, compilada, arranjo):
        for sku in longarina.skus:
            yield _linha(resultado, sku, "longarina", area=resultado.alocacao.area_longarinas, rua=rua,
                         longarina=vaga["number"], lado=LADOS[vaga["side"]], container=vaga["id"])


def _no_bolsao(resultado, compilada):
    """Pela posição física: container a container, andar a andar."""
    rota, documento = resultado.avaliador.rota, resultado.documento
    for area in documento["areas"]:
        itens = [x for x in resultado.alocacao.bolsao if x.area == area["id"]]
        membros = [c for c in documento["containers"] if c["area"] == area["id"]]
        if area["fill"] == "position-next-fit":
            for item in itens:
                yield _linha(resultado, item.sku, "bolsao", area=area["id"], regiao=item.regiao,
                             **_local(rota, item.acessos[0], compilada))
            continue
        acesso_de = {c["id"]: tuple(a["edge"] for a in c["access"]) for c in membros}
        grupos = list(dict.fromkeys(acesso_de[c["id"]] for c in membros))
        ordem = {c["id"]: i for i, c in enumerate(membros)}
        bloco = {c["id"]: 1 + sum(acesso_de[o["id"]] == acesso_de[c["id"]] for o in membros[:i])
                 for i, c in enumerate(membros)}
        for item in sorted(itens, key=lambda x: (ordem[x.container], x.andar)):
            na_rota = _local(rota, item.acessos[0], compilada)
            yield _linha(resultado, item.sku, "bolsao", area=area["id"], container=item.container,
                         bolsao=grupos.index(acesso_de[item.container]) + 1, bloco=bloco[item.container],
                         bolsao_na_rota=grupos.index(item.acessos) + 1, rua_na_rota=na_rota.get("rua", ""),
                         **_local(rota, acesso_de[item.container][0], compilada))


def enderecamento(resultado):
    """Uma linha por SKU da lista com tipo válido, na ordem do mapa físico; o que não coube vem no fim."""
    compilada = resultado.avaliador.rota.compilar(resultado.busca.final)
    linhas = [*_em_longarinas(resultado, compilada), *_no_bolsao(resultado, compilada)]
    por_sku = {}                              # um SKU com marca aparece uma vez, com todos os custos dela
    for custo in resultado.documento.get("fixedCosts", []):
        for sku in resultado.alocacao.fixos.get(custo["skuFlag"], []):
            por_sku.setdefault(sku, []).append(custo["id"])
    linhas += [_linha(resultado, sku, "custo_fixo", custo_fixo=", ".join(ids)) for sku, ids in por_sku.items()]
    linhas += [_linha(resultado, sku, "sobra") for sku, _, _ in resultado.alocacao.sobra]
    linhas += [_linha(resultado, sku, "sem_area") for sku in resultado.alocacao.sem_area]
    return linhas


# ------------------------------------------------------------------ métricas
def _ocupacao(resultado, compilada):
    rota, alocacao, documento = resultado.avaliador.rota, resultado.alocacao, resultado.documento
    tipos = {t["id"]: t for t in documento["containerTypes"]}
    por_id = {c["id"]: c for c, _ in rota.longarinas}
    rua_de = {c["id"]: rua for c, rua in rota.longarinas}
    retiradas = []
    for posicao, quantas in Counter(resultado.busca.final).items():
        for ident in rota.posicoes[posicao].get("removes", [])[:quantas]:
            retiradas.append({"posicao": posicao, "rua": rua_de[ident], "numero": por_id[ident]["number"],
                              "lado": LADOS[por_id[ident]["side"]], "container": ident})
    por_rua = Counter(int(r) for r in resultado.busca.arranjo)
    areas, regioes = {}, {}
    for area in documento["areas"]:
        if area["fill"] == "rack-first-fit":
            continue
        membros = [c for c in documento["containers"] if c["area"] == area["id"]]
        capacidade = Counter()
        for c in membros:
            capacidade[c.get("region", "")] += sum(v["bins"] * v["binSize"]
                                                   for v in tipos[c["type"]]["capacity"].values())
        itens = [x for x in alocacao.bolsao if x.area == area["id"]]
        areas[area["id"]] = {"posicoes": sum(capacidade.values()),
                             "posicoes_ocupadas": sum(resultado.skus.footprint[x.sku] for x in itens)}
        for nome in area.get("regions", []):
            regioes[nome] = {"posicoes": capacidade[nome], "posicoes_ocupadas": sum(
                resultado.skus.footprint[x.sku] for x in itens if x.regiao == nome)}
    return {"longarinas": {"usadas": len(alocacao.longarinas), "disponiveis": alocacao.vagas_longarinas,
                           "por_rua": [{"rua": r, "usadas": por_rua[r], "disponiveis": compilada.capacidade[r]}
                                       for r in range(1, rota.n + 1)],
                           "retiradas": retiradas},
            "areas": areas, "regioes": regioes}


def _avisos(resultado):
    avisos = []
    skus = resultado.skus
    grandes = resultado.alocacao.grandes_demais
    if grandes:
        avisos.append(f"{len(grandes)} SKU(s) com footprint maior que um andar foram enviados para a sobra: "
                      f"{', '.join(grandes[:10])}")
    if skus.sem_tipo:
        avisos.append(f"{skus.sem_tipo} linha(s) da lista de SKUs sem tipo válido foram ignoradas")
    if resultado.alocacao.sem_area:
        classes = sorted({skus.classe[s] for s in resultado.alocacao.sem_area})
        avisos.append(f"{len(resultado.alocacao.sem_area)} SKU(s) de classe sem área no grafo "
                      f"não foram alocados: {', '.join(classes)}")
    if resultado.alocacao.sobra:
        avisos.append(f"{len(resultado.alocacao.sobra)} SKU(s) não couberam no layout")
    sem_alocado = resultado.pedidos.n_pedidos - resultado.busca.pedidos_ativos
    if sem_alocado > 0:
        avisos.append(f"{sem_alocado} pedido(s) ficaram fora da média por terem apenas SKUs na sobra ou sem área")
    return avisos


def metricas(resultado):
    busca, alocacao, pedidos = resultado.busca, resultado.alocacao, resultado.pedidos
    avaliador, documento = resultado.avaliador, resultado.documento
    fixada = avaliador.fixar(busca.final)
    vertical, horizontal, ativo = fixada.percurso(busca.arranjo)
    rota = avaliador.rota

    def media(valores):
        return int(valores[ativo].sum()) / busca.pedidos_ativos / 1000

    def ranking(itens):
        return [{"posicoes": list(c), "distancia_m": d} for d, c in itens]

    com_lugar = {s for x in alocacao.longarinas for s in x.skus} | {x.sku for x in alocacao.bolsao}
    atendidos = com_lugar | {s for lista in alocacao.fixos.values() for s in lista}
    por_regiao = {nome: [x.sku for x in alocacao.bolsao if x.regiao == nome]
                  for area in documento["areas"] for nome in area.get("regions", [])}
    return {
        "grafo": {"nome": documento["meta"]["name"], "versao": documento["version"],
                  "sha256": hashlib.sha256(grafo.canonico(documento).encode("utf-8")).hexdigest()},
        "parametros": {
            "modelo": resultado.modelo,
            "iteracoes": busca.iteracoes,
            "semente": resultado.semente,
            **({"parada": resultado.parada} if resultado.parada != "aresta" else {}),
            **({"fracao_teste": resultado.fracao_teste} if resultado.fracao_teste > 0 else {}),
        },
        "iteracoes_executadas": busca.iteracoes,
        "entrada": {"skus": len(resultado.skus.classe), "skus_sem_tipo": resultado.skus.sem_tipo,
                    "skus_sem_pedido": sum(s not in pedidos.penetracao for s in resultado.skus.classe),
                    "pedidos_filtrados": pedidos.total_filtrado, "pedidos_com_sku": pedidos.n_pedidos,
                    "pares_pedido_sku": len(pedidos.linhas_sku),
                    "arquivos_de_pedidos": [a.name for a in pedidos.arquivos]},
        "distancias_m": {"ingenuo": busca.distancia_ingenua, "guloso": busca.distancia_gulosa,
                         "final": busca.distancia_final},
        **({"distancias_teste_m": resultado.distancias_teste} if resultado.distancias_teste is not None else {}),
        **({"aleatorio_sku": resultado.aleatorio_sku} if resultado.aleatorio_sku is not None else {}),
        "pedidos_ativos": busca.pedidos_ativos,
        "candidata_ingenua": list(busca.ingenua), "candidata_gulosa": list(busca.gulosa),
        "candidata_final": list(busca.final),
        "ranking_guloso": ranking(busca.ranking_guloso), "ranking_final": ranking(busca.ranking_final),
        "comparacao": resultado.comparacao,
        "componentes_m": {
            "ruas": media(vertical), "travessias": media(horizontal),
            "excursoes": {e: media(custo * fixada.excursoes[e])
                          for e, custo in zip(rota.excursoes, rota.custo_excursao)},
            "custos_fixos": {f["id"]: media(f["costMm"] * fixada.fixos[f["id"]]) for f in rota.custos_fixos}},
        "pedidos_que_tocam": {
            "regioes": {n: int(avaliador.marcar(s)[ativo].sum()) for n, s in por_regiao.items()},
            "excursoes": {e: int(t[ativo].sum()) for e, t in fixada.excursoes.items()},
            "custos_fixos": {f: int(t[ativo].sum()) for f, t in fixada.fixos.items()}},
        "ocupacao": _ocupacao(resultado, fixada.compilada),
        "cobertura": {
            "skus_no_layout": len(com_lugar),
            "skus_em_custo_fixo": len(atendidos - com_lugar),
            "skus_sobra": len(alocacao.sobra),
            "sobra_por_classe": dict(sorted(Counter(c for _, c, _ in alocacao.sobra).items())),
            "skus_sem_area": len(alocacao.sem_area),
            "pedidos_sem_sku_alocado": pedidos.n_pedidos - busca.pedidos_ativos,
            "pct_pares_pedido_sku_atendidos":
                100 * sum(s in atendidos for s in pedidos.linhas_sku) / len(pedidos.linhas_sku)},
        "avisos": _avisos(resultado)}


# ------------------------------------------------------------------ gravação
def texto_csv(linhas):
    buffer = io.StringIO()
    escritor = csv.DictWriter(buffer, fieldnames=COLUNAS, lineterminator="\n")
    escritor.writeheader()
    escritor.writerows(linhas)
    return buffer.getvalue()


def gravar(resultado, pasta):
    """Calcula as duas saídas e só então grava; devolve as métricas."""
    numeros = metricas(resultado)
    arquivos = {"enderecamento.csv": texto_csv(enderecamento(resultado)),
                "metricas.json": json.dumps(numeros, ensure_ascii=False, indent=2, allow_nan=False) + "\n"}
    pasta = Path(pasta)
    pasta.mkdir(parents=True, exist_ok=True)
    for nome, texto in arquivos.items():
        (pasta / nome).write_text(texto, encoding="utf-8", newline="\n")
    return numeros

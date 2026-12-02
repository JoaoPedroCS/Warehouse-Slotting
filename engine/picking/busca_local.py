"""Escolha da posição das estruturas, arranjo das estantes e registro de modelos.

Regra de busca: varredura gulosa das candidatas, cenário ingênuo na última candidata, busca local
por trocas na gulosa e varredura final entre as candidatas com a mesma capacidade por rua.
A ordem de uso do gerador aleatório faz parte do resultado determinístico.
"""
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from picking import dados, grafo

MARGEM_DE_MELHORA = 1e-9
LIMITE_DE_CANDIDATAS = 20_000


@dataclass(frozen=True)
class Busca:
    candidatas: list
    ranking_guloso: list          # [(distância m, candidata)] da melhor para a pior
    ranking_final: list           # idem, com o arranjo otimizado, entre as de mesma capacidade
    ingenua: tuple
    distancia_ingenua: float
    gulosa: tuple
    distancia_gulosa: float
    final: tuple
    distancia_final: float
    arranjo: np.ndarray           # rua de cada longarina
    pedidos_ativos: int
    iteracoes: int
    arranjo_ingenuo: np.ndarray   # rua de cada longarina no cenário ingênuo (o embaralhado)


def arranjo_guloso(n_longarinas, capacidade):
    """Longarinas, da mais para a menos penetrada, enchendo as ruas a partir da primeira sem violar capacidade."""
    total_vagas = sum(capacidade.values())
    if n_longarinas > total_vagas:
        raise ValueError(f"{n_longarinas} longarinas excedem a capacidade total de {total_vagas} vagas nas ruas")
    ruas = sorted(capacidade)
    saida, atual, livres = [], 0, capacidade[ruas[0]] if ruas else 0
    for _ in range(n_longarinas):
        while livres == 0:
            atual += 1
            livres = capacidade[ruas[atual]]
        saida.append(ruas[atual])
        livres -= 1
    return np.array(saida, dtype=np.int64)


def busca_local(fixada, arranjo, distancia, gerador, iteracoes):
    """Troca as ruas de duas longarinas e fica com a troca se a distância cair."""
    n = len(arranjo)
    for _ in range(iteracoes if n else 0):
        i, j = gerador.integers(0, n, 2)
        if arranjo[i] == arranjo[j]:
            continue
        tentativa = arranjo.copy()
        tentativa[i], tentativa[j] = arranjo[j], arranjo[i]
        nova, _ = fixada.avaliar(tentativa)
        if nova < distancia - MARGEM_DE_MELHORA:
            distancia, arranjo = nova, tentativa
    return distancia, arranjo


def refinar(avaliador, candidata, iteracoes, semente):
    """Guloso mais busca local para uma candidata qualquer (comparação de projetos)."""
    fixada = avaliador.fixar(candidata)
    arranjo = arranjo_guloso(len(avaliador.alocacao.longarinas), fixada.compilada.capacidade)
    return busca_local(fixada, arranjo, fixada.avaliar(arranjo)[0], np.random.default_rng(semente), iteracoes)


def conferir_tamanho(documento):
    total = grafo.contar_candidatas(documento)
    if total > LIMITE_DE_CANDIDATAS:
        raise ValueError(f"há candidatas demais: {total} combinações de posições; "
                         f"o limite é {LIMITE_DE_CANDIDATAS}")


def otimizar(avaliador, iteracoes, semente):
    documento = avaliador.rota.documento
    conferir_tamanho(documento)
    candidatas = grafo.candidatas(documento)
    n = len(avaliador.alocacao.longarinas)
    gerador = np.random.default_rng(semente)

    # 1) todas as candidatas com o arranjo guloso; o desempate é a ordem delas (ordenação estável)
    ranking, capacidades = [], {}
    for candidata in candidatas:
        fixada = avaliador.fixar(candidata)
        capacidades[candidata] = fixada.compilada.capacidade
        ranking.append((fixada.avaliar(arranjo_guloso(n, capacidades[candidata]))[0], candidata))
    ranking.sort(key=lambda x: x[0])
    distancia_gulosa, gulosa = ranking[0]

    # 2) ingênuo: a última candidata, com as longarinas embaralhadas
    ingenua = candidatas[-1]
    embaralhado = gerador.permutation(arranjo_guloso(n, capacidades[ingenua]))
    distancia_ingenua = avaliador.fixar(ingenua).avaliar(embaralhado)[0]

    # 3) busca local na candidata gulosa
    _, arranjo = busca_local(avaliador.fixar(gulosa), arranjo_guloso(n, capacidades[gulosa]), distancia_gulosa,
                             gerador, iteracoes)

    # 4) com o arranjo otimizado, a melhor posição pode mudar entre as que comportam o mesmo arranjo
    final = sorted(((avaliador.fixar(c).avaliar(arranjo)[0], c)
                    for c in candidatas if capacidades[c] == capacidades[gulosa]), key=lambda x: x[0])
    distancia_final, escolhida = final[0]
    _, ativos = avaliador.fixar(escolhida).avaliar(arranjo)
    return Busca(candidatas, ranking, final, ingenua, distancia_ingenua, gulosa, distancia_gulosa, escolhida,
                 distancia_final, arranjo, ativos, iteracoes, embaralhado)


def otimizar_guloso(avaliador, iteracoes=0, semente=1):
    """Modelo rápido: varredura gulosa de todas as candidatas, sem busca local (0 iterações)."""
    return otimizar(avaliador, 0, semente)


def _otimizar_afinidade_sa(avaliador, iteracoes=1500, semente=1):
    from picking.otimizadores import otimizar_afinidade_sa
    return otimizar_afinidade_sa(avaliador, iteracoes, semente)[0]


MODELO_PADRAO = "busca_local"
MODELOS: dict[str, Callable[..., Busca]] = {
    "busca_local": otimizar,
    "guloso": otimizar_guloso,
    "afinidade_sa": _otimizar_afinidade_sa,
}


def listar_modelos() -> tuple[str, ...]:
    return tuple(MODELOS)


def obter_modelo(nome: str) -> Callable[..., Busca]:
    if nome not in MODELOS:
        raise dados.EntradaInvalida(
            f"modelo '{nome}' desconhecido; disponíveis: {', '.join(MODELOS)}"
        )
    return MODELOS[nome]

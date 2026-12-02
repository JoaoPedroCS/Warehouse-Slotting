"""O motor: lista de SKUs, histórico de pedidos e grafo → endereçamento e métricas."""
import sys
from dataclasses import dataclass

import numpy as np

from picking import busca_local, dados, grafo, rotas
from picking.busca_local import MODELO_PADRAO, Busca, conferir_tamanho, refinar
from picking.empacotamento import Alocacao, empacotar
from picking.rotas.serpentina import Avaliador

ITERACOES = 3000
SEMENTE = 1
MINIMO_DE_PEDIDOS = 1000          # o histórico precisa ter mais do que isto


@dataclass(frozen=True)
class Resultado:
    documento: dict
    skus: dados.Skus
    pedidos: dados.Pedidos
    alocacao: Alocacao
    avaliador: Avaliador
    busca: Busca
    comparacao: list
    semente: int
    modelo: str = MODELO_PADRAO
    parada: str = "aresta"


def _comparar_projetos(avaliador, documento, busca, iteracoes, semente):
    """Cada cenário recebe o mesmo tratamento; o que coincide com a escolhida reusa a distância dela.
    As diferenças são calculadas em precisão total e arredondadas só na exibição."""
    placement = documento.get("placement") or {}
    ordem = {p["id"]: i for i, p in enumerate(placement.get("positions", []))}
    linhas = []
    for cenario in placement.get("comparisons", []):
        candidata = tuple(sorted(cenario["positions"], key=ordem.__getitem__))
        distancia = busca.distancia_final if candidata == busca.final \
            else refinar(avaliador, candidata, iteracoes, semente)[0]
        linhas.append({"nome": cenario["name"], "posicoes": list(cenario["positions"]), "distancia_m": distancia,
                       "distancia_m_1casa": float(round(np.float64(distancia), 1))})
    if linhas:
        menor = min(np.float64(x["distancia_m"]) for x in linhas)
        for linha in linhas:
            diferenca = np.float64(linha["distancia_m"]) - menor
            linha["diferenca_m"] = float(round(diferenca, 1))
            linha["diferenca_pct"] = float(round(100 * diferenca / menor, 1)) if menor else 0.0
    return linhas


def simular(documento, skus, pedidos, iteracoes=ITERACOES, semente=SEMENTE,
            minimo_pedidos=MINIMO_DE_PEDIDOS, modelo=MODELO_PADRAO, parada="aresta"):
    erros = grafo.validar(documento)
    if erros:
        raise grafo.GrafoInvalido(erros)
    rotas.verificar_politica(documento["route"]["policy"])
    rotas.verificar_parada(parada)
    otimizador = busca_local.obter_modelo(modelo)
    if pedidos.n_pedidos <= minimo_pedidos:
        raise dados.EntradaInvalida(f"o histórico tem {pedidos.n_pedidos} pedidos com SKU da lista; "
                                    f"são necessários mais de {minimo_pedidos}")
    if iteracoes < 0:
        raise dados.EntradaInvalida("o número de iterações não pode ser negativo")
    conferir_tamanho(documento)                      # antes de qualquer trabalho
    alocacao = empacotar(documento, skus, pedidos.penetracao)
    avaliador = rotas.construir_avaliador(documento, alocacao, pedidos, parada=parada)
    busca = otimizador(avaliador, iteracoes, semente)
    iteracoes_comparacao = 0 if modelo == "guloso" else iteracoes
    comparacao = _comparar_projetos(avaliador, documento, busca, iteracoes_comparacao, semente)
    return Resultado(documento, skus, pedidos, alocacao, avaliador, busca, comparacao, semente, modelo, parada)


def main(argv=None):
    from picking import cli
    return cli.main(argv)


if __name__ == "__main__":
    sys.exit(main())

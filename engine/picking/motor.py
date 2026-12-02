"""O motor: lista de SKUs, histórico de pedidos e grafo → endereçamento e métricas."""
import sys
from dataclasses import dataclass

import numpy as np

from picking import busca_local, dados, grafo, otimizadores, rotas
from picking.busca_local import MODELO_PADRAO, Busca, arranjo_guloso, conferir_tamanho, refinar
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
    fracao_teste: float = 0.0
    distancias_teste: dict | None = None
    aleatorio_sku: dict | None = None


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


def simular(
    documento,
    skus,
    pedidos,
    iteracoes=ITERACOES,
    semente=SEMENTE,
    minimo_pedidos=MINIMO_DE_PEDIDOS,
    modelo=MODELO_PADRAO,
    parada="aresta",
    fracao_teste=0.0,
    referencia_aleatoria=False,
):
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
    if not (0.0 <= fracao_teste < 1.0):
        raise dados.EntradaInvalida("fracao_teste deve estar em [0, 1)")
    conferir_tamanho(documento)                      # antes de qualquer trabalho

    pedidos_teste = None
    if fracao_teste > 0.0:
        pedidos_treino, pedidos_teste = dados.dividir_pedidos(pedidos, fracao_teste)
    else:
        pedidos_treino = pedidos

    alocacao_padrao = empacotar(documento, skus, pedidos_treino.penetracao)
    if modelo == "afinidade_sa":
        avaliador_inicial = rotas.construir_avaliador(documento, alocacao_padrao, pedidos_treino, parada=parada)
        busca, alocacao = otimizadores.otimizar_afinidade_sa(
            avaliador_inicial, iteracoes, semente, skus=skus, pedidos=pedidos_treino
        )
        avaliador = rotas.construir_avaliador(documento, alocacao, pedidos_treino, parada=parada)
    else:
        alocacao = alocacao_padrao
        avaliador = rotas.construir_avaliador(documento, alocacao, pedidos_treino, parada=parada)
        busca = otimizador(avaliador, iteracoes, semente)

    iteracoes_comparacao = 0 if modelo == "guloso" else iteracoes
    comparacao = _comparar_projetos(avaliador, documento, busca, iteracoes_comparacao, semente)

    distancias_teste = None
    if pedidos_teste is not None:
        av_teste_final = rotas.construir_avaliador(documento, alocacao, pedidos_teste, parada=parada)
        final_teste_m, ativos_teste = av_teste_final.fixar(busca.final).avaliar(busca.arranjo)

        av_teste_padrao = rotas.construir_avaliador(documento, alocacao_padrao, pedidos_teste, parada=parada)
        fix_gul = av_teste_padrao.fixar(busca.gulosa)
        arr_gul = arranjo_guloso(len(alocacao_padrao.longarinas), fix_gul.compilada.capacidade)
        gul_teste_m, _ = fix_gul.avaliar(arr_gul)

        # Ingênuo fora da amostra usando o mesmo arranjo embaralhado da busca padrão
        fix_ing = av_teste_padrao.fixar(busca.ingenua)
        ing_teste_m, _ = fix_ing.avaliar(busca.arranjo_ingenuo)

        distancias_teste = {
            "ingenuo": ing_teste_m,
            "guloso": gul_teste_m,
            "final": final_teste_m,
            "pedidos_ativos": ativos_teste,
        }

    aleatorio_sku = None
    if referencia_aleatoria:
        alvo_ref = pedidos_teste if pedidos_teste is not None else pedidos_treino
        aleatorio_sku = otimizadores.avaliar_aleatorio_sku(
            documento, skus, alvo_ref, semente=semente, parada=parada
        )

    return Resultado(
        documento, skus, pedidos_treino, alocacao, avaliador, busca, comparacao, semente,
        modelo, parada, fracao_teste, distancias_teste, aleatorio_sku,
    )


def main(argv=None):
    from picking import cli
    return cli.main(argv)


if __name__ == "__main__":
    sys.exit(main())

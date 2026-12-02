"""Políticas de rota do motor (despacho a partir de `documento["route"]["policy"]`)."""
from picking import dados
from picking.rotas import menor_caminho, serpentina, subgrafo

POLITICAS_DISPONIVEIS = ("serpentine", "shortest")
PARADAS_DISPONIVEIS = ("aresta", "baia")


def verificar_politica(politica: str) -> None:
    if politica not in POLITICAS_DISPONIVEIS:
        raise dados.EntradaInvalida(
            f"política de rota '{politica}' desconhecida; disponíveis: {', '.join(POLITICAS_DISPONIVEIS)}"
        )


def verificar_parada(parada: str) -> None:
    if parada not in PARADAS_DISPONIVEIS:
        raise dados.EntradaInvalida(
            f"granularidade de parada '{parada}' desconhecida; disponíveis: {', '.join(PARADAS_DISPONIVEIS)}"
        )


def construir_avaliador(documento: dict, alocacao, pedidos, parada: str = "aresta"):
    politica = documento["route"]["policy"]
    verificar_politica(politica)
    verificar_parada(parada)
    if politica == "serpentine":
        if parada != "aresta":
            raise dados.EntradaInvalida("a granularidade 'baia' exige política de rota 'shortest'")
        return serpentina.Avaliador(serpentina.Rota(documento), alocacao, pedidos)
    if parada == "baia":
        return subgrafo.AvaliadorBaia(subgrafo.RotaBaia(documento), alocacao, pedidos)
    return menor_caminho.Avaliador(menor_caminho.Rota(documento), alocacao, pedidos)

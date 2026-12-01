"""Políticas de rota do motor (despacho a partir de `documento["route"]["policy"]`)."""
from picking import dados
from picking.rotas import menor_caminho, serpentina

POLITICAS_DISPONIVEIS = ("serpentine", "shortest")


def verificar_politica(politica: str) -> None:
    if politica not in POLITICAS_DISPONIVEIS:
        raise dados.EntradaInvalida(
            f"política de rota '{politica}' desconhecida; disponíveis: {', '.join(POLITICAS_DISPONIVEIS)}"
        )


def construir_avaliador(documento: dict, alocacao, pedidos):
    politica = documento["route"]["policy"]
    verificar_politica(politica)
    if politica == "serpentine":
        return serpentina.Avaliador(serpentina.Rota(documento), alocacao, pedidos)
    return menor_caminho.Avaliador(menor_caminho.Rota(documento), alocacao, pedidos)

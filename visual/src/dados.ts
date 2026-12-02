// Carga da vitrine: confere o arquivo do motor contra o layout desenhado antes de qualquer animação.
import layoutCorredores from "../../galpoes/padrao/layouts/corredores/layout.json";
import vitrineCorredores from "../../galpoes/padrao/layouts/corredores/vitrine.json";
import { canonico, type Grafo } from "./canonico.ts";
import { comprimento, type PedidoVitrine } from "./percurso.ts";
import { sha256 } from "./sha256.ts";

export interface ContainerVitrine {
  classe: string | null;
  penetracao: number;
  posicoes: number;
  usadas: number;
  skus: string[];
}

export interface VitrineMeta {
  modelo: string;
  parada: string;
  politica: string;
  total_pedidos: number;
  amostra_pedidos: number;
}

export interface Vitrine {
  versao: number;
  layout: { nome: string; sha256: string };
  distancias_m: { ingenuo: number; final: number };
  containers: Record<string, ContainerVitrine>;
  containers_ingenuo?: Record<string, ContainerVitrine>;
  meta?: VitrineMeta;
  pedidos: PedidoVitrine[];
}

export type CenarioId = "corredores" | "corredores_transversal";

export const CENARIOS: readonly { id: CenarioId; rotuloChave: "cenarioCorredores" | "cenarioTransversal" }[] = [
  { id: "corredores", rotuloChave: "cenarioCorredores" },
  { id: "corredores_transversal", rotuloChave: "cenarioTransversal" },
];

export async function carregarCenario(id: CenarioId): Promise<{ layout: Grafo; vitrine: Vitrine }> {
  if (id === "corredores_transversal") {
    const [layoutMod, vitrineMod] = await Promise.all([
      import("../../galpoes/padrao/layouts/corredores_transversal/layout.json"),
      import("../../galpoes/padrao/layouts/corredores_transversal/vitrine.json"),
    ]);
    const layout = layoutMod.default as unknown as Grafo;
    return { layout, vitrine: carregarVitrine(layout, vitrineMod.default) };
  }
  const layout = layoutCorredores as unknown as Grafo;
  return { layout, vitrine: carregarVitrine(layout, vitrineCorredores) };
}

/** Valida `bruto` (o `vitrine.json`) contra `layout`; lança `Error` com a causa se algo não bate. */
export function carregarVitrine(layout: Grafo, bruto: unknown): Vitrine {
  const v = bruto as Vitrine;
  if (!v || v.versao !== 1) throw new Error("vitrine.json: versão desconhecida");
  if (v.layout.nome !== layout.meta.name) throw new Error(`vitrine.json é do layout "${v.layout.nome}", não de "${layout.meta.name}"`);
  if (v.layout.sha256 !== sha256(canonico(layout))) throw new Error("vitrine.json foi gerado para outra versão do layout (sha256 diferente)");
  const ids = new Set(layout.containers.map((c) => c.id));
  for (const pedido of v.pedidos) {
    for (const modo of ["final", "ingenuo"] as const) {
      const p = pedido[modo];
      for (const parada of p.paradas) {
        if (!ids.has(parada.container)) throw new Error(`pedido ${pedido.pedido}: container ${parada.container} não existe no layout`);
        if (!(parada.ponto >= 0 && parada.ponto < p.pontos.length)) throw new Error(`pedido ${pedido.pedido}: parada fora do percurso`);
      }
      if (p.pontos.length && Math.round(comprimento(p.pontos)) + p.custo_fixo_mm !== p.distancia_mm)
        throw new Error(`pedido ${pedido.pedido} (${modo}): os pontos não somam a distância do motor`);
    }
  }
  return v;
}

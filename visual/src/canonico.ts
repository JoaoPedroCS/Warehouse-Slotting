// Tipos do grafo e forma canônica (sem dependência de Ajv, para manter o bundle inicial enxuto).
import esquema from "../schema/graph.schema.json" with { type: "json" };

export interface ErroGrafo {
  codigo: string;
  caminho: string; // ponteiro JSON
  mensagem: string;
}

export type Direcao = "both" | "forward";
export interface No { id: string; x: number; y: number }
export interface Aresta {
  id: string; kind: "aisle" | "cross" | "link" | "excursion"; from: string; to: string;
  direction: Direcao; lengthMm?: number; host?: string;
}
export type Capacidade = Record<string, { bins: number; binSize: number }>;
export interface TipoContainer { id: string; lengthMm: number; depthMm: number; capacity: Capacidade }
export interface Container {
  id: string; type: string; area: string; x: number; y: number; rotation: 0 | 90 | 180 | 270;
  access: { edge: string }[]; side?: "odd" | "even" | "single"; number?: number; region?: string;
}
export interface Area {
  id: string; fill: "rack-first-fit" | "bin-first-fit" | "position-next-fit";
  dispatch?: "round-robin"; regions?: string[];
}
export interface Posicao { id: string; edge: string; lengths?: { edge: string; lengthMm: number }[]; removes?: string[] }
export interface Placement {
  id: string; ports: string[]; maxPerPosition: number; positions: Posicao[]; preview: string[];
  comparisons?: { name: string; positions: string[] }[];
}
export interface Rota {
  policy: "serpentine" | "shortest"; entry: string; exit: string;
  aisles?: string[]; crossings?: string[]; lastAisleEven?: boolean;
}
export interface Grafo {
  format: "picking-graph"; version: string;
  meta: { name: string; geometry: "measured" | "synthetic"; source?: string; exportedWithErrors?: boolean };
  nodes: No[]; edges: Aresta[]; containerTypes: TipoContainer[]; containers: Container[]; areas: Area[];
  placement?: Placement; route: Rota; fixedCosts?: { id: string; skuFlag: string; costMm: number }[];
}

export type Objeto = Record<string, unknown>;
export const ehObjeto = (v: unknown): v is Objeto => v !== null && typeof v === "object" && !Array.isArray(v);

/** Ordem por ponto de código Unicode, a mesma do `sorted` do Python. */
export function compararCodigo(a: string, b: string): number {
  const x = [...a], y = [...b];
  for (let i = 0; i < Math.min(x.length, y.length); i++) {
    const d = x[i]!.codePointAt(0)! - y[i]!.codePointAt(0)!;
    if (d !== 0) return d;
  }
  return x.length - y.length;
}

type Regra = {
  $ref?: string;
  properties?: Record<string, Regra>;
  additionalProperties?: Regra | boolean;
  items?: Regra;
};
const DEFINICOES = esquema.$defs as unknown as Record<string, Regra>;

/** Escreve como o `json.dumps(indent=2)` do Python; um objeto JS comum reordenaria chaves numéricas. */
function escrever(valor: unknown, regra: Regra, recuo: string): string {
  if (regra.$ref) regra = DEFINICOES[regra.$ref.split("/").pop()!]!;
  const dentro = `${recuo}  `;
  if (Array.isArray(valor)) {
    if (!valor.length) return "[]";
    const itens = valor.map((v) => dentro + escrever(v, regra.items ?? {}, dentro));
    return `[\n${itens.join(",\n")}\n${recuo}]`;
  }
  if (ehObjeto(valor)) {
    const conhecidas = regra.properties ?? {};
    const outras = typeof regra.additionalProperties === "object" ? regra.additionalProperties : {};
    const chaves = [
      ...Object.keys(conhecidas).filter((k) => Object.hasOwn(valor, k)),
      ...Object.keys(valor).filter((k) => !Object.hasOwn(conhecidas, k)).sort(compararCodigo),
    ];
    if (!chaves.length) return "{}";
    const itens = chaves.map((k) => {
      const filha = Object.hasOwn(conhecidas, k) ? conhecidas[k]! : k.startsWith("x-") ? {} : outras;
      return `${dentro}${JSON.stringify(k)}: ${escrever(valor[k], filha, dentro)}`;
    });
    return `{\n${itens.join(",\n")}\n${recuo}}`;
  }
  return JSON.stringify(valor);
}

/** Texto canônico de um documento válido: os mesmos bytes do Python. */
export function canonico(documento: unknown): string {
  return `${escrever(documento, esquema as unknown as Regra, "")}\n`;
}

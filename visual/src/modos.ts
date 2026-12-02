// Lógica pura dos modos: escala do mapa de calor e a disputa antes × depois.
import type { PedidoVitrine } from "./percurso.ts";

export type Cor3 = [number, number, number];
const PARADAS: Cor3[] = [
  [1.0, 0.95, 0.69], // creme
  [1.0, 0.62, 0.11], // laranja
  [0.84, 0.16, 0.16], // vermelho
  [0.48, 0.05, 0.05], // vinho
];

/** Escala sequencial clara → quente; `t` em 0..1 (fora disso, limita). Cada passo escurece. */
export function corDeCalor(t: number): Cor3 {
  const x = Math.min(1, Math.max(0, t)) * (PARADAS.length - 1);
  const i = Math.min(PARADAS.length - 2, Math.floor(x));
  const f = x - i;
  return [0, 1, 2].map((k) => PARADAS[i]![k]! + (PARADAS[i + 1]![k]! - PARADAS[i]![k]!) * f) as Cor3;
}

export const ganhoPct = (ingenuoMm: number, finalMm: number) => (1 - finalMm / ingenuoMm) * 100;

export type Papel = "ingenuo" | "final";

/** Dois robôs no mesmo pedido, um com o arranjo ingênuo e outro com o otimizado, pedido a pedido da amostra. */
export class Disputa {
  private indice = 0;
  private fim = { ingenuo: false, final: false };
  constructor(private readonly pedidos: PedidoVitrine[]) {}

  get atual(): PedidoVitrine {
    return this.pedidos[this.indice]!;
  }
  get posicao(): { atual: number; total: number } {
    return { atual: this.indice + 1, total: this.pedidos.length };
  }
  get completa(): boolean {
    return this.fim.ingenuo && this.fim.final;
  }
  terminou(papel: Papel) {
    this.fim[papel] = true;
  }
  irPara(indice: number) {
    const total = this.pedidos.length;
    if (!total) return;
    this.indice = ((indice % total) + total) % total;
    this.fim = { ingenuo: false, final: false };
  }
  anterior() {
    this.irPara(this.indice - 1);
  }
  avancar() {
    this.irPara(this.indice + 1);
  }
  maiorGanho() {
    let melhor = 0;
    let melhorGanho = -Infinity;
    for (let i = 0; i < this.pedidos.length; i++) {
      const p = this.pedidos[i]!;
      const g = ganhoPct(p.ingenuo.distancia_mm, p.final.distancia_mm);
      if (g > melhorGanho) {
        melhorGanho = g;
        melhor = i;
      }
    }
    this.irPara(melhor);
  }
  resumo() {
    const p = this.atual;
    return { pedido: p.pedido, ingenuoMm: p.ingenuo.distancia_mm, finalMm: p.final.distancia_mm, ganhoPct: ganhoPct(p.ingenuo.distancia_mm, p.final.distancia_mm) };
  }
}

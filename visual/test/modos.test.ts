import { describe, expect, it } from "vitest";
import { Disputa, corDeCalor, ganhoPct } from "../src/modos.ts";
import type { PedidoVitrine, Percurso } from "../src/percurso.ts";

const perc = (d: number): Percurso => ({ pontos: [[0, 0], [d, 0]], paradas: [], custo_fixo_mm: 0, distancia_mm: d });
const pedido = (n: number, ing: number, fin: number): PedidoVitrine => ({ pedido: n, especiais: [], ingenuo: perc(ing), final: perc(fin) });

describe("mapa de calor", () => {
  it("vai de claro a quente: o vermelho sobe e o verde desce", () => {
    const frio = corDeCalor(0), meio = corDeCalor(0.5), quente = corDeCalor(1);
    expect(frio[0]).toBeGreaterThan(0.9);
    expect(frio[1]).toBeGreaterThan(0.85);
    expect(quente[1]).toBeLessThan(frio[1]);
    expect(meio[1]).toBeLessThan(frio[1]);
    expect(quente[1]).toBeLessThan(meio[1]);
    expect(corDeCalor(-3)).toEqual(frio);
    expect(corDeCalor(9)).toEqual(quente);
  });
  it("a luminosidade só cai com o calor (escala sequencial)", () => {
    const lum = (c: number[]) => 0.2126 * c[0]! + 0.7152 * c[1]! + 0.0722 * c[2]!;
    let anterior = Infinity;
    for (let t = 0; t <= 1.0001; t += 0.05) {
      const l = lum(corDeCalor(Math.min(t, 1)));
      expect(l).toBeLessThanOrEqual(anterior + 1e-9);
      anterior = l;
    }
  });
});

describe("ganho", () => {
  it("é a queda percentual da caminhada", () => {
    expect(ganhoPct(200, 150)).toBe(25);
    expect(ganhoPct(100, 100)).toBe(0);
  });
});

describe("Disputa (antes × depois)", () => {
  const pedidos = [pedido(1, 200, 150), pedido(2, 100, 80)];
  it("só fecha quando os dois robôs terminam, e então resume o ganho do pedido", () => {
    const d = new Disputa(pedidos);
    expect(d.atual.pedido).toBe(1);
    expect(d.completa).toBe(false);
    d.terminou("final");
    expect(d.completa).toBe(false);
    d.terminou("ingenuo");
    expect(d.completa).toBe(true);
    expect(d.resumo()).toEqual({ pedido: 1, ingenuoMm: 200, finalMm: 150, ganhoPct: 25 });
  });
  it("avançar passa ao próximo pedido da amostra e volta ao primeiro no fim", () => {
    const d = new Disputa(pedidos);
    d.terminou("final");
    d.terminou("ingenuo");
    d.avancar();
    expect(d.atual.pedido).toBe(2);
    expect(d.completa).toBe(false);
    d.avancar();
    expect(d.atual.pedido).toBe(1);
  });
});

import { describe, expect, it } from "vitest";
import { enquadrar, limitarAltura, limitesDeZoom, posicaoDoVoo, projetar, seguirRobo, type Caixa3, type V3 } from "../src/camera.ts";

const GALPAO: Caixa3 = { min: [-8, 0, -4], max: [55, 5.4, 25] };

describe("enquadrar", () => {
  it("põe os oito cantos dentro da tela, quase encostando na margem", () => {
    for (const aspecto of [16 / 9, 4 / 3, 1]) {
      const { posicao, alvo } = enquadrar(GALPAO, 35, 38, 42, aspecto, 0.94);
      const ndc = cantos(GALPAO).map((c) => projetar(c, posicao, alvo, 42, aspecto));
      expect(ndc.every((p) => p.profundidade > 0)).toBe(true);
      const maior = Math.max(...ndc.flatMap((p) => [Math.abs(p.x), Math.abs(p.y)]));
      expect(maior).toBeGreaterThan(0.92);
      expect(maior).toBeLessThanOrEqual(0.9401);
    }
  });

  it("olha de noroeste: a câmera fica ao norte (z menor) e a oeste (x menor) do alvo", () => {
    const { posicao, alvo } = enquadrar(GALPAO, 35, 38, 42, 16 / 9);
    expect(posicao[2]).toBeLessThan(alvo[2]);
    expect(posicao[0]).toBeLessThan(alvo[0]);
    expect(posicao[1]).toBeGreaterThan(alvo[1]);
  });

  it("tela mais estreita pede câmera mais longe", () => {
    const larga = enquadrar(GALPAO, 35, 38, 42, 16 / 9);
    const estreita = enquadrar(GALPAO, 35, 38, 42, 1);
    const dist = (r: typeof larga) => Math.hypot(r.posicao[0] - r.alvo[0], r.posicao[1] - r.alvo[1], r.posicao[2] - r.alvo[2]);
    expect(dist(estreita)).toBeGreaterThan(dist(larga));
  });
});

describe("limites e voo", () => {
  it("o zoom tem piso e teto em volta da distância inicial", () => {
    expect(limitesDeZoom(60)).toEqual({ min: 8, max: 102 });
  });
  it("a câmera nunca desce abaixo de 1,5 m", () => {
    expect(limitarAltura(0.2)).toBe(1.5);
    expect(limitarAltura(12)).toBe(12);
  });
  it("o voo começa longe e alto e termina exatamente na vista inicial, sempre se aproximando", () => {
    const de: [number, number, number] = [-80, 90, -90], para: [number, number, number] = [-20, 40, -30], alvo: [number, number, number] = [27, 0, 10];
    expect(posicaoDoVoo(0, de, para)).toEqual(de);
    expect(posicaoDoVoo(1, de, para)).toEqual(para);
    let anterior = Infinity;
    for (let u = 0; u <= 1.0001; u += 0.1) {
      const p = posicaoDoVoo(Math.min(u, 1), de, para);
      const d = Math.hypot(p[0] - alvo[0], p[1] - alvo[1], p[2] - alvo[2]);
      expect(d).toBeLessThanOrEqual(anterior + 1e-9);
      anterior = d;
    }
  });
});

function cantos(c: Caixa3): [number, number, number][] {
  const r: [number, number, number][] = [];
  for (const x of [c.min[0], c.max[0]]) for (const y of [c.min[1], c.max[1]]) for (const z of [c.min[2], c.max[2]]) r.push([x, y, z]);
  return r;
}

describe("seguirRobo", () => {
  it("mantém o deslocamento entre câmera e alvo (zoom e ângulo do usuário) e o alvo converge ao robô", () => {
    let posicao: V3 = [0, 20, -20], alvo: V3 = [25, 2, 10];
    const robo: V3 = [10, 1.6, 4];
    const offset = posicao.map((v, i) => v - alvo[i]!);
    for (let i = 0; i < 200; i++) {
      ({ posicao, alvo } = seguirRobo(posicao, alvo, robo, 0.1));
      expect(posicao.map((v, j) => v - alvo[j]!)).toEqual(offset.map((v) => expect.closeTo(v, 9)));
    }
    expect(alvo.map((v, i) => v - robo[i]!)).toEqual([expect.closeTo(0, 3), expect.closeTo(0, 3), expect.closeTo(0, 3)]);
  });
  it("o robô parado não mexe em nada", () => {
    const r = seguirRobo([1, 2, 3], [4, 5, 6], [4, 5, 6], 0.5);
    expect(r).toEqual({ posicao: [1, 2, 3], alvo: [4, 5, 6] });
  });
});

import { giroDosDedos } from "../src/camera.ts";

describe("giroDosDedos", () => {
  it("dedos em direções opostas (um sobe, outro desce) dão giro; mesma direção, não", () => {
    const antes: [[number, number], [number, number]] = [[100, 100], [200, 100]];
    expect(giroDosDedos(antes, [[100, 80], [200, 120]])).toBeGreaterThan(0); // esquerdo sobe, direito desce: horário
    expect(giroDosDedos(antes, [[100, 120], [200, 80]])).toBeLessThan(0);
    expect(giroDosDedos(antes, [[100, 150], [200, 150]])).toBeCloseTo(0, 9); // os dois descem juntos
  });
  it("afastar ou aproximar os dedos (zoom) não gira", () => {
    expect(giroDosDedos([[100, 100], [200, 100]], [[50, 100], [250, 100]])).toBeCloseTo(0, 9);
  });
  it("cruza a descontinuidade de ±π sem saltar", () => {
    const d = giroDosDedos([[0, 0], [-100, 1]], [[0, 0], [-100, -1]]);
    expect(Math.abs(d)).toBeLessThan(0.05);
  });
});

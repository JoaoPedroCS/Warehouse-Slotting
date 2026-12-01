import { describe, expect, it } from "vitest";
import {
  aDireita, colidemOBB, comprimento, cronograma, deveCeder, deveEsperar, estaLivre, frota, haConflitoFisico,
  MAO_DE_DIRECAO_MM, pontoEm, pontoNaFaixa, segmentosDaFaixa,
  type CorpoRobo, type PedidoVitrine, type Percurso, type Ponto,
} from "../src/percurso.ts";

const EM_L: Ponto[] = [[0, 0], [3000, 0], [3000, 4000]]; // 3 m + 4 m

describe("comprimento e pontoEm", () => {
  it("polilinha em L de 3 + 4 m mede 7.000 mm", () => {
    expect(comprimento(EM_L)).toBe(7000);
    expect(comprimento([[0, 0]])).toBe(0);
  });

  it("anda sobre os segmentos e vira a direção na quina", () => {
    expect(pontoEm(EM_L, 0)).toMatchObject({ x: 0, y: 0, segmento: 0, direcao: 0 });
    expect(pontoEm(EM_L, 1500)).toMatchObject({ x: 1500, y: 0, segmento: 0 });
    const quina = pontoEm(EM_L, 3000);
    expect(quina).toMatchObject({ x: 3000, y: 0, segmento: 1 });
    expect(quina.direcao).toBeCloseTo(Math.PI / 2);
    expect(pontoEm(EM_L, 5000)).toMatchObject({ x: 3000, y: 2000, segmento: 1 });
  });

  it("limita ao começo e ao fim do percurso", () => {
    expect(pontoEm(EM_L, -5)).toMatchObject({ x: 0, y: 0 });
    expect(pontoEm(EM_L, 99999)).toMatchObject({ x: 3000, y: 4000, segmento: 1 });
  });

  it("a mão de direção fica à direita de quem anda", () => {
    const [ex, ey] = aDireita(0); // indo para +x (leste), a direita é +y (sul, y para baixo)
    expect([ex, ey]).toEqual([-0, MAO_DE_DIRECAO_MM]);
    const [sx, sy] = aDireita(Math.PI / 2); // indo para +y, a direita é -x
    expect(sx).toBeCloseTo(-MAO_DE_DIRECAO_MM);
    expect(sy).toBeCloseTo(0);
  });

  it("segmentosDaFaixa encontra a interseção exata das faixas nas esquinas de 90°", () => {
    const faixa = segmentosDaFaixa(EM_L); // (0,0) -> (3000,0) -> (3000,4000)
    // quina de 90° Leste (+y=+760) -> Sul (-x=-760): vértice em (3000 - 760, 0 + 760) = (2240, 760)
    expect(faixa[0]![1]).toEqual([3000 - MAO_DE_DIRECAO_MM, MAO_DE_DIRECAO_MM]);
    expect(faixa[1]![0]).toEqual([3000 - MAO_DE_DIRECAO_MM, MAO_DE_DIRECAO_MM]);
    const naQuina = pontoNaFaixa(EM_L, faixa, 3000);
    expect(naQuina.x).toBeCloseTo(3000 - MAO_DE_DIRECAO_MM);
    expect(naQuina.y).toBeCloseTo(MAO_DE_DIRECAO_MM);
  });
});

const PERCURSO: Percurso = {
  pontos: EM_L,
  paradas: [
    { sku: "A", container: "C1", ponto: 1, lado: "odd", nivel: 0 },
    { sku: "B", container: "C2", ponto: 2, lado: "even", nivel: 1 },
  ],
  custo_fixo_mm: 0,
  distancia_mm: 7000,
};

describe("cronograma", () => {
  it("para em cada parada e termina em s = comprimento", () => {
    const m = cronograma(PERCURSO, 1000, 2); // 1 m/s, 2 s de coleta
    expect(m).toEqual([
      { t: 0, s: 0 },
      { t: 3, s: 3000, parada: 0 },
      { t: 5, s: 3000 },
      { t: 9, s: 7000, parada: 1 },
      { t: 11, s: 7000 },
      { t: 11, s: 7000 },
    ]);
    expect(m.at(-1)!.s).toBe(comprimento(PERCURSO.pontos));
  });

  it("sem paradas vai direto do começo ao fim", () => {
    expect(cronograma({ ...PERCURSO, paradas: [] }, 2000, 5)).toEqual([{ t: 0, s: 0 }, { t: 3.5, s: 7000 }]);
  });
});

const pedido = (n: number): PedidoVitrine => ({ pedido: n, especiais: [], final: PERCURSO, ingenuo: PERCURSO });

describe("frota", () => {
  it("distribui 30 pedidos em 5 filas de 6 sem repetir e defasa a partida", () => {
    const filas = frota(Array.from({ length: 30 }, (_, i) => pedido(i)));
    expect(filas.map((f) => f.pedidos.length)).toEqual([6, 6, 6, 6, 6]);
    expect(filas[1]!.pedidos.map((p) => p.pedido)).toEqual([1, 6, 11, 16, 21, 26]);
    expect(new Set(filas.flatMap((f) => f.pedidos.map((p) => p.pedido))).size).toBe(30);
    expect(filas.map((f) => f.fase)).toEqual([0, 0.2, 0.4, 0.6000000000000001, 0.8].map((x) => expect.closeTo(x, 9)));
  });
});

describe("deveEsperar", () => {
  const eu = { x: 0, y: 0, direcao: 0 };
  it("espera quem tem outro à frente, no mesmo sentido, a menos de 2,5 m (mesmo parado)", () => {
    expect(deveEsperar(eu, [{ x: 1000, y: 0, direcao: 0 }])).toBe(true);
  });
  it("não espera se o outro está longe", () => {
    expect(deveEsperar(eu, [{ x: 2600, y: 0, direcao: 0 }])).toBe(false);
  });
  it("não espera em sentido oposto", () => {
    expect(deveEsperar(eu, [{ x: 1000, y: 0, direcao: Math.PI }])).toBe(false);
  });
  it("não espera se o outro está atrás", () => {
    expect(deveEsperar(eu, [{ x: -1000, y: 0, direcao: 0 }])).toBe(false);
  });
  it("não espera se o outro está em outra reta", () => {
    expect(deveEsperar(eu, [{ x: 1000, y: 5000, direcao: 0 }])).toBe(false);
    expect(deveEsperar(eu, [{ x: 0, y: 1000, direcao: Math.PI / 2 }])).toBe(false);
  });
  it("funciona em qualquer direção", () => {
    const sul = { x: 5000, y: 100, direcao: Math.PI / 2 };
    expect(deveEsperar(sul, [{ x: 5000, y: 1000, direcao: Math.PI / 2 }])).toBe(true);
  });
});

describe("deveCeder", () => {
  const eu = { id: 3, x: 5100, y: 0, direcao: Math.PI };
  const aFrente = [{ x: 4500, y: 0, direcao: Math.PI }, { x: 4000, y: 0, direcao: Math.PI }];
  it("cede a vez a quem tem número menor que cruza logo adiante", () => {
    expect(deveCeder(eu, aFrente, [{ id: 1, x: 4500, y: 100, direcao: Math.PI / 2 }])).toBe(true);
  });
  it("não cede a quem tem número maior e cruza (ele é que espera)", () => {
    expect(deveCeder(eu, aFrente, [{ id: 4, x: 4500, y: 100, direcao: Math.PI / 2 }])).toBe(false);
  });
  it("espera quem já está na minha linha adiante, no mesmo sentido, qualquer que seja o número", () => {
    expect(deveCeder(eu, aFrente, [{ id: 4, x: 4500, y: 100, direcao: Math.PI }])).toBe(true);
  });
  it("não cede a quem vem de frente nem a quem está longe", () => {
    expect(deveCeder(eu, aFrente, [{ id: 1, x: 4500, y: 0, direcao: 0 }])).toBe(false);
    expect(deveCeder(eu, aFrente, [{ id: 1, x: 2000, y: 0, direcao: Math.PI }])).toBe(false);
  });
});

describe("colidemOBB, estaLivre e haConflitoFisico", () => {
  it("passagem em sentidos opostos nas mãos de direção não colide (mesmo girando 45°)", () => {
    const a = { x: 0, y: MAO_DE_DIRECAO_MM, angulo: 0 };
    const b = { x: 0, y: -MAO_DE_DIRECAO_MM, angulo: Math.PI };
    expect(colidemOBB(a, b, 0)).toBe(false);
    expect(colidemOBB({ ...a, angulo: Math.PI / 4 }, b, 0)).toBe(false);
  });

  it("detecta sobreposição frontal, lateral e rotacionada", () => {
    expect(colidemOBB({ x: 0, y: 0, angulo: 0 }, { x: 1400, y: 0, angulo: 0 }, 0)).toBe(true);
    expect(colidemOBB({ x: 0, y: 0, angulo: 0 }, { x: 1600, y: 0, angulo: 0 }, 0)).toBe(false);
    expect(colidemOBB({ x: 0, y: 0, angulo: 0 }, { x: 0, y: 1000, angulo: 0 }, 0)).toBe(true);
    expect(colidemOBB({ x: 0, y: 0, angulo: 0 }, { x: 1200, y: 0, angulo: Math.PI / 2 }, 0)).toBe(true);
    expect(estaLivre({ x: 0, y: 0, angulo: 0 }, [{ x: 1400, y: 0, angulo: 0 }], 0)).toBe(false);
  });

  it("barreira física imediata bloqueia mesmo quando o outro tem id maior", () => {
    const eu: CorpoRobo = { id: 0, x: 0, y: 760, angulo: 0, direcao: 0, parado: false };
    const aFrente = [{ x: 300, y: 760, angulo: 0, distancia: 300 }];
    const outro: CorpoRobo = { id: 4, x: 1400, y: 760, angulo: Math.PI / 2, direcao: Math.PI / 2, parado: false };
    expect(haConflitoFisico(eu, aFrente, [outro])).toBe(true);
  });

  it("bloqueia quando outro robô está parado coletando na faixa à frente", () => {
    const eu: CorpoRobo = { id: 0, x: 0, y: 760, angulo: 0, direcao: 0, parado: false };
    const aFrente = [{ x: 1800, y: 760, angulo: 0, distancia: 1800 }];
    const coletando: CorpoRobo = { id: 3, x: 2000, y: 950, angulo: Math.PI, direcao: Math.PI, parado: true };
    expect(haConflitoFisico(eu, aFrente, [coletando])).toBe(true);
  });
});

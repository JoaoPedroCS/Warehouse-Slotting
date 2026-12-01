import { describe, expect, it } from "vitest";
import { Rastro } from "../src/rastro.ts";

describe("Rastro", () => {
  it("guarda só os últimos pontos e só anota quando o robô andou", () => {
    const r = new Rastro(0xff0000, 5);
    for (let i = 0; i < 20; i++) r.anotar(i * 0.5, 0);
    expect(r.pontos).toHaveLength(5);
    expect(r.pontos[4]).toEqual([9.5, 0]);
    r.anotar(9.51, 0); // quase parado: ignora
    expect(r.pontos).toHaveLength(5);
    expect(r.pontos[4]).toEqual([9.5, 0]);
  });
  it("limpar esvazia (teletransporte entre pedidos não risca o piso)", () => {
    const r = new Rastro(0xff0000, 5);
    r.anotar(0, 0);
    r.anotar(1, 0);
    r.limpar();
    expect(r.pontos).toHaveLength(0);
  });
  it("a faixa fica mais transparente na cauda e a geometria acompanha os pontos", () => {
    const r = new Rastro(0x00ff00, 6);
    for (let i = 0; i < 6; i++) r.anotar(i, 0);
    const alfas = r.alfas();
    expect(alfas[0]).toBeLessThan(alfas.at(-1)!);
    expect(alfas.at(-1)).toBeGreaterThan(0.5);
    expect(r.malha.geometry.drawRange.count).toBe((6 - 1) * 6);
  });
});

// Simula a frota sem WebGL (cena falsa): o contador fecha na distância do motor e ninguém atravessa ninguém.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { retanguloDe, type Cena } from "../src/cena.ts";
import { carregarVitrine } from "../src/dados.ts";
import type { Grafo } from "../src/grafo.ts";
import { colidemOBB, comprimento, frota } from "../src/percurso.ts";
import { direcaoParaPrateleira, Robo } from "../src/robo.ts";

const PASTA = fileURLToPath(new URL("../../galpoes/padrao/layouts/corredores/", import.meta.url));
const layout = JSON.parse(readFileSync(`${PASTA}layout.json`, "utf-8")) as Grafo;
const vitrine = carregarVitrine(layout, JSON.parse(readFileSync(`${PASTA}vitrine.json`, "utf-8")));
const tipos = new Map(layout.containerTypes.map((t) => [t.id, t]));

function cenaFalsa() {
  const escondidas = new Set<number>();
  const cena = {
    scene: new THREE.Scene(),
    retangulos: new Map(layout.containers.map((c) => [c.id, retanguloDe(c, tipos.get(c.type)!)])),
    niveisDe: () => 4,
    alturaDoNivel: (_: string, n: number) => 0.6 + n,
    pegarCaixa: (c: string, n: number) => (escondidas.has(n) ? -1 : n + c.length * 100),
    esconderCaixa: (i: number) => escondidas.add(i),
    mostrarCaixa: (i: number) => escondidas.delete(i),
    esteira: { x0: -5.6, x1: -1.1, z: -0.5, y: 0.55 },
  };
  return cena as unknown as Cena;
}

describe("Robo", () => {
  it("cumpre uma fila inteira: todas as coletas, contador fechado na distância do motor e pedidos em sequência", () => {
    const fila = frota(vitrine.pedidos, 5)[0]!;
    const robo = new Robo(0, 0xff0000, { ...fila, fase: 0 }, cenaFalsa(), 60);
    const fechados: number[][] = [];
    let ultimo = robo.info.pedido;
    for (let i = 0; i < 20000 && fechados.length < fila.pedidos.length; i++) {
      robo.atualizar(0.05, [robo]);
      const info = robo.info;
      expect(info.metrosMm).toBeLessThanOrEqual(comprimento(fila.pedidos.find((p) => p.pedido === info.pedido)!.final.pontos) + 1e-6);
      if (info.fechado && ultimo !== -1) {
        expect(info.coletas).toBe(info.total);
        expect(info.metrosMm + info.custoFixoMm).toBe(info.distanciaMm);
        fechados.push([info.pedido, info.metrosMm + info.custoFixoMm]);
        ultimo = -1;
      }
      if (!info.fechado) ultimo = info.pedido;
    }
    expect(fechados.map((f) => f[0])).toEqual(fila.pedidos.map((p) => p.pedido));
    expect(fechados.map((f) => f[1])).toEqual(fila.pedidos.map((p) => p.final.distancia_mm));
  });

  it("no modo antes × depois cada robô faz o pedido dado, para na doca e avisa; o ingênuo não mexe nas caixas", () => {
    const base = cenaFalsa();
    const escondidas: Record<string, number> = { ingenuo: 0, final: 0 };
    let modoAtual = "ingenuo";
    const cena = Object.assign(base, { esconderCaixa: () => void escondidas[modoAtual]!++ }) as Cena;
    const feitos: string[] = [];
    const vazia = { robo: 0, pedidos: [vitrine.pedidos[0]!], fase: 0 };
    const pedido = vitrine.pedidos[3]!;
    for (const modo of ["ingenuo", "final"] as const) {
      modoAtual = modo;
      const robo = new Robo(9, 0x123456, vazia, cena, 60, { percurso: modo, autoavancar: false, aoConcluir: () => feitos.push(modo) });
      robo.ativar(0, pedido);
      for (let i = 0; i < 20000 && !robo.concluido; i++) robo.atualizar(0.05, []);
      expect(robo.concluido).toBe(true);
      expect(robo.info.pedido).toBe(pedido.pedido);
      expect(robo.info.metrosMm + robo.info.custoFixoMm).toBe(pedido[modo].distancia_mm);
      expect(robo.info.coletas).toBe(pedido[modo].paradas.length);
    }
    expect(feitos).toEqual(["ingenuo", "final"]);
    expect(escondidas.ingenuo).toBe(0); // o ingênuo anda por outros endereços: só finge a coleta
    expect(escondidas.final).toBeGreaterThan(0);
  });

  it("desativar tira o robô de cena e repõe as caixas", () => {
    const cena = cenaFalsa();
    const mostradas: number[] = [];
    Object.assign(cena, { mostrarCaixa: (i: number) => void mostradas.push(i) });
    const fila = frota(vitrine.pedidos, 5)[0]!;
    const robo = new Robo(0, 0xff0000, { ...fila, fase: 0 }, cena, 60);
    robo.ativar(0);
    for (let i = 0; i < 400; i++) robo.atualizar(0.05, [robo]);
    robo.desativar();
    expect(robo.grupo.visible).toBe(false);
    robo.atualizar(0.05, [robo]); // inativo: não faz nada
    expect(robo.grupo.visible).toBe(false);
  });

  it("cinco robôs juntos terminam seus pedidos sem colidir (OBB 2D real) e sem travar", () => {
    const cena = cenaFalsa();
    const robos = frota(vitrine.pedidos, 5).map((f) => new Robo(f.robo, 0x00ff00, f, cena, 60));
    let colisoes = 0;
    for (let i = 0; i < 60000; i++) {
      for (const r of robos) r.atualizar(0.05, robos);
      const corpos = robos.map((r) => r.corpo).filter((c) => c !== null);
      for (let a = 0; a < corpos.length; a++) {
        for (let b = a + 1; b < corpos.length; b++) {
          if (colidemOBB(corpos[a]!, corpos[b]!, 0)) colisoes++;
        }
      }
    }
    expect(colisoes).toBe(0);
    expect(robos.every((r) => r.concluidos >= 6)).toBe(true);
  });

  it("direcaoParaPrateleira aponta perpendicularmente em ruas verticais e horizontais (mesmo com folga ao longo da rua)", () => {
    // Rua vertical (+Z): prateleira à direita (+X) e à esquerda (-X)
    const [vx1, vz1] = direcaoParaPrateleira(5, 10, Math.PI / 2, 7, 10.05);
    expect(vx1).toBeCloseTo(1, 6);
    expect(vz1).toBeCloseTo(0, 6);

    const [vx2, vz2] = direcaoParaPrateleira(5, 10, -Math.PI / 2, 3, 9.95);
    expect(vx2).toBeCloseTo(-1, 6);
    expect(vz2).toBeCloseTo(0, 6);

    // Rua horizontal (+X): prateleira abaixo (+Z) e acima (-Z), com pequena diferença em X
    const [hx1, hz1] = direcaoParaPrateleira(10, 5, 0, 10.05, 7);
    expect(hx1).toBeCloseTo(0, 6);
    expect(hz1).toBeCloseTo(1, 6);

    const [hx2, hz2] = direcaoParaPrateleira(10, 5, Math.PI, 9.95, 3);
    expect(hx2).toBeCloseTo(0, 6);
    expect(hz2).toBeCloseTo(-1, 6);
  });
});

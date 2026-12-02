// Regressão de deadlock da frota: nenhum robô pode ficar parado por muito mais tempo do que uma fila atrás de várias coletas no mesmo ponto.
// Cobre dois bugs: (1) a espera por pose final livre não contava como "bloqueado" e o detector de ciclo não via o robô;
// (2) o recuo escolhia quem tinha pouco espaço (ou ninguém do ciclo tinha), e o robô voltava ao mesmo cruzamento em laço.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { retanguloDe, type Cena } from "../src/cena.ts";
import { carregarVitrine } from "../src/dados.ts";
import type { Grafo } from "../src/grafo.ts";
import { colidemOBB, comprimento, frota } from "../src/percurso.ts";
import { Robo, VELOCIDADE_MM_S } from "../src/robo.ts";

const LIMITE_PARADO_S = 90; // uma fila de ~8 coletas no mesmo ponto leva ~35 s; acima de 90 s é deadlock

function cenaFalsa(grafo: Grafo): Cena {
  const tipos = new Map(grafo.containerTypes.map((t) => [t.id, t]));
  return {
    scene: new THREE.Scene(),
    retangulos: new Map(grafo.containers.map((c) => [c.id, retanguloDe(c, tipos.get(c.type)!)])),
    niveisDe: () => 4,
    alturaDoNivel: (_: string, n: number) => 0.6 + n,
    pegarCaixa: (c: string, n: number) => n + c.length * 100,
    esconderCaixa: () => {},
    mostrarCaixa: () => {},
    esteira: { x0: -5.6, x1: -1.1, z: -0.5, y: 0.55 },
  } as unknown as Cena;
}

function simular(layout: string, dt: number, duracaoS: number, jitter = false) {
  const pasta = fileURLToPath(new URL(`../../warehouses/default/layouts/${layout}/`, import.meta.url));
  const grafo = JSON.parse(readFileSync(`${pasta}layout.json`, "utf-8")) as Grafo;
  const vitrine = carregarVitrine(grafo, JSON.parse(readFileSync(`${pasta}vitrine.json`, "utf-8")));
  const ciclo =
    vitrine.pedidos.reduce((s, p) => s + comprimento(p.final.pontos) / VELOCIDADE_MM_S + p.final.paradas.length * 3.3, 0) / vitrine.pedidos.length;
  const cena = cenaFalsa(grafo);
  const filas = frota(vitrine.pedidos, 5);
  const robos = filas.map((f) => new Robo(f.robo, 0x00ff00, f, cena, ciclo));
  robos.forEach((r, i) => r.ativar(filas[i]!.fase * ciclo));
  const assinatura = robos.map(() => "");
  const desde = robos.map(() => 0);
  let paradoMax = 0;
  let colisoes = 0;
  for (let i = 0, tempo = 0; tempo < duracaoS; i++, tempo += dt) {
    const passoDt = jitter ? dt * (0.4 + 1.2 * Math.abs(Math.sin(i * 12.9898))) : dt;
    for (const r of robos) r.atualizar(passoDt, robos);
    robos.forEach((r, k) => {
      const a = r as unknown as { fase: string; s: number; coletadas: number; concluidos: number; t: number };
      const sig = `${a.fase}|${a.s.toFixed(1)}|${a.coletadas}|${a.concluidos}|${Math.floor(a.t)}`;
      if (sig !== assinatura[k]) {
        assinatura[k] = sig;
        desde[k] = tempo;
      } else if (a.fase !== "espera" && a.fase !== "concluido") {
        paradoMax = Math.max(paradoMax, tempo - desde[k]!);
      }
    });
    const corpos = robos.map((r) => r.corpo).filter((c) => c !== null);
    for (let a = 0; a < corpos.length; a++) for (let b = a + 1; b < corpos.length; b++) if (colidemOBB(corpos[a]!, corpos[b]!, 0)) colisoes++;
  }
  return { paradoMax, colisoes };
}

describe("frota sem deadlock (cross_aisle)", () => {
  // dt escolhidos porque cada um travava a frota em um ponto diferente da simulação
  for (const [dt, duracao] of [[0.03, 3000], [0.04, 3000], [0.07, 8000]] as const) {
    it(`dt=${dt}: nenhum robô fica parado mais de ${LIMITE_PARADO_S} s e ninguém colide`, () => {
      const { paradoMax, colisoes } = simular("cross_aisle", dt, duracao);
      expect(colisoes).toBe(0);
      expect(paradoMax).toBeLessThan(LIMITE_PARADO_S);
    }, 120000);
  }

  it(`dt=0.05 com jitter: nenhum robô fica parado mais de ${LIMITE_PARADO_S} s e ninguém colide`, () => {
    const { paradoMax, colisoes } = simular("cross_aisle", 0.05, 4000, true);
    expect(colisoes).toBe(0);
    expect(paradoMax).toBeLessThan(LIMITE_PARADO_S);
  }, 120000);
});

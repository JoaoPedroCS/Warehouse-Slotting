// Matemática pura da câmera: enquadramento do galpão, limites de zoom e voo de introdução.
export type V3 = [number, number, number];
export interface Caixa3 { min: V3; max: V3 }

const rad = (g: number) => (g * Math.PI) / 180;
const sub = (a: V3, b: V3): V3 => [a[0] - b[0], a[1] - b[1], a[2] - b[2]];
const dot = (a: V3, b: V3) => a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
const cross = (a: V3, b: V3): V3 => [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
const norm = (a: V3): V3 => {
  const n = Math.hypot(...a);
  return [a[0] / n, a[1] / n, a[2] / n];
};

/** Onde `ponto` cai na tela (-1..1 nos dois eixos) para uma câmera em `pos` olhando `alvo`; `profundidade` > 0 = à frente. */
export function projetar(ponto: V3, pos: V3, alvo: V3, fovGraus: number, aspecto: number) {
  const frente = norm(sub(alvo, pos));
  const direita = norm(cross(frente, [0, 1, 0]));
  const cima = cross(direita, frente);
  const v = sub(ponto, pos);
  const z = dot(v, frente);
  const t = Math.tan(rad(fovGraus) / 2);
  return { x: dot(v, direita) / (z * t * aspecto), y: dot(v, cima) / (z * t), profundidade: z };
}

/**
 * Câmera que enquadra a caixa inteira, vista de noroeste (azimute medido do norte, -z, para oeste, -x) e de cima.
 * Acha a menor distância em que os oito cantos cabem dentro de `margem` da tela.
 */
export function enquadrar(caixa: Caixa3, azimuteGraus: number, elevacaoGraus: number, fovGraus: number, aspecto: number, margem = 0.94) {
  const alvo: V3 = [0, 1, 2].map((i) => (caixa.min[i]! + caixa.max[i]!) / 2) as V3;
  const az = rad(azimuteGraus), el = rad(elevacaoGraus);
  const direcao: V3 = [-Math.sin(az) * Math.cos(el), Math.sin(el), -Math.cos(az) * Math.cos(el)];
  const cantos: V3[] = [];
  for (const x of [caixa.min[0], caixa.max[0]]) for (const y of [caixa.min[1], caixa.max[1]]) for (const z of [caixa.min[2], caixa.max[2]]) cantos.push([x, y, z]);
  const cabe = (d: number) => {
    const pos: V3 = [alvo[0] + direcao[0] * d, alvo[1] + direcao[1] * d, alvo[2] + direcao[2] * d];
    return cantos.every((c) => {
      const p = projetar(c, pos, alvo, fovGraus, aspecto);
      return p.profundidade > 0 && Math.abs(p.x) <= margem && Math.abs(p.y) <= margem;
    });
  };
  let perto = 1, longe = 2000;
  for (let i = 0; i < 60; i++) {
    const meio = (perto + longe) / 2;
    if (cabe(meio)) longe = meio;
    else perto = meio;
  }
  const posicao: V3 = [alvo[0] + direcao[0] * longe, alvo[1] + direcao[1] * longe, alvo[2] + direcao[2] * longe];
  return { posicao, alvo };
}

/** Limites do zoom em torno da distância inicial: nunca perto demais nem longe demais. */
export const limitesDeZoom = (distanciaInicial: number) => ({ min: 8, max: Math.round(distanciaInicial * 1.7) });

export const limitarAltura = (y: number, minimo = 1.5) => Math.max(y, minimo);

/** Voo de introdução: de `de` até `para` com desaceleração; u em 0..1. */
export function posicaoDoVoo(u: number, de: V3, para: V3): V3 {
  if (u <= 0) return de;
  if (u >= 1) return para;
  const f = 1 - (1 - u) ** 3;
  return [de[0] + (para[0] - de[0]) * f, de[1] + (para[1] - de[1]) * f, de[2] + (para[2] - de[2]) * f];
}

/**
 * Um passo de "seguir robô": o alvo da câmera anda a fração `k` do caminho até o robô e a câmera anda junto,
 * com o mesmo deslocamento do alvo. Assim a distância e o ângulo que o usuário escolheu (zoom, órbita) não mudam.
 */
export function seguirRobo(posicao: V3, alvo: V3, robo: V3, k: number): { posicao: V3; alvo: V3 } {
  const novoAlvo: V3 = [alvo[0] + (robo[0] - alvo[0]) * k, alvo[1] + (robo[1] - alvo[1]) * k, alvo[2] + (robo[2] - alvo[2]) * k];
  return {
    alvo: novoAlvo,
    posicao: [posicao[0] + novoAlvo[0] - alvo[0], posicao[1] + novoAlvo[1] - alvo[1], posicao[2] + novoAlvo[2] - alvo[2]],
  };
}

/** Variação do ângulo da reta entre dois dedos (rad, em (-π, π]); positiva = giro horário na tela (y para baixo). */
export function giroDosDedos(antes: [[number, number], [number, number]], agora: [[number, number], [number, number]]): number {
  const ang = ([a, b]: [[number, number], [number, number]]) => Math.atan2(b[1] - a[1], b[0] - a[0]);
  let d = ang(agora) - ang(antes);
  if (d > Math.PI) d -= 2 * Math.PI;
  else if (d <= -Math.PI) d += 2 * Math.PI;
  return d;
}

// Rastro luminoso curto atrás do robô: uma faixa no piso que some na cauda.
import * as THREE from "three";

const LARGURA = 0.36;
const MEIA_LARGURA = LARGURA / 2;
const PASSO_MINIMO = 0.12; // m: abaixo disso o robô é considerado parado

export class Rastro {
  readonly malha: THREE.Mesh;
  pontos: [number, number][] = [];
  private readonly posicoes: Float32Array;
  private readonly cores: Float32Array;
  private readonly cor: THREE.Color;

  constructor(cor: number, private readonly maximo = 36) {
    this.cor = new THREE.Color(cor);
    this.posicoes = new Float32Array(maximo * 2 * 3);
    this.cores = new Float32Array(maximo * 2 * 4);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(this.posicoes, 3));
    g.setAttribute("color", new THREE.BufferAttribute(this.cores, 4));
    const indices: number[] = [];
    for (let i = 0; i < maximo - 1; i++) indices.push(2 * i, 2 * i + 1, 2 * i + 2, 2 * i + 1, 2 * i + 3, 2 * i + 2);
    g.setIndex(indices);
    g.setDrawRange(0, 0);
    this.malha = new THREE.Mesh(
      g,
      new THREE.MeshBasicMaterial({ vertexColors: true, transparent: true, depthWrite: false, side: THREE.DoubleSide }),
    );
    this.malha.frustumCulled = false;
    this.malha.renderOrder = 5;
  }

  anotar(x: number, z: number) {
    const ultimo = this.pontos.at(-1);
    if (ultimo && Math.hypot(x - ultimo[0], z - ultimo[1]) < PASSO_MINIMO) return;
    this.pontos.push([x, z]);
    if (this.pontos.length > this.maximo) this.pontos.shift();
    this.atualizar();
  }

  limpar() {
    this.pontos = [];
    this.malha.geometry.setDrawRange(0, 0);
  }

  /** Opacidade de cada ponto: 0 na cauda, 0,8 na frente. */
  alfas(): number[] {
    const n = this.pontos.length;
    return this.pontos.map((_, i) => (n < 2 ? 0 : (i / (n - 1)) ** 1.5 * 0.8));
  }

  private atualizar() {
    const n = this.pontos.length;
    const pos = this.posicoes;
    const col = this.cores;
    const r = this.cor.r, gr = this.cor.g, bl = this.cor.b;
    const inv = n > 1 ? 1 / (n - 1) : 0;

    for (let i = 0; i < n; i++) {
      const a = this.pontos[i > 0 ? i - 1 : 0]!;
      const b = this.pontos[i < n - 1 ? i + 1 : n - 1]!;
      const dx = b[0] - a[0], dz = b[1] - a[1];
      const len = Math.hypot(dx, dz) || 1;
      const nx = (-dz / len) * MEIA_LARGURA, nz = (dx / len) * MEIA_LARGURA;
      const p = this.pontos[i]!;
      const x = p[0], z = p[1];
      const alpha = n < 2 ? 0 : (i * inv) ** 1.5 * 0.8;

      const pi = i * 6;
      pos[pi] = x + nx;
      pos[pi + 1] = 0.045;
      pos[pi + 2] = z + nz;
      pos[pi + 3] = x - nx;
      pos[pi + 4] = 0.045;
      pos[pi + 5] = z - nz;

      const ci = i * 8;
      col[ci] = r; col[ci + 1] = gr; col[ci + 2] = bl; col[ci + 3] = alpha;
      col[ci + 4] = r; col[ci + 5] = gr; col[ci + 6] = bl; col[ci + 7] = alpha;
    }
    const g = this.malha.geometry;
    g.attributes.position!.needsUpdate = true;
    g.attributes.color!.needsUpdate = true;
    g.setDrawRange(0, Math.max(0, n - 1) * 6);
  }
}

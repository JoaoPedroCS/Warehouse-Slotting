// Lógica pura do percurso: posição ao longo dos pontos, cronograma de paradas, frota e fila de robôs.
// Sem DOM e sem Three.js: os números aqui são os que o motor calculou (mm).

export type Ponto = [number, number];

export interface Parada {
  sku: string;
  container: string;
  ponto: number; // índice em `pontos`
  lado: "odd" | "even" | "single";
  nivel: number;
}

export interface Percurso {
  pontos: Ponto[];
  paradas: Parada[];
  custo_fixo_mm: number;
  distancia_mm: number; // soma dos segmentos + custo fixo
}

export interface PedidoVitrine {
  pedido: number;
  especiais: string[];
  final: Percurso;
  ingenuo: Percurso;
}

export const MAO_DE_DIRECAO_MM = 760; // 2×760=1520 > raio(940)+meiaLarg(558)=1498: gira 90° sem invadir a faixa oposta; sobra 182 mm até a estante (1500)
export const DISTANCIA_DE_ESPERA_MM = 2500; // o robô mede 1,51 m: espera com folga na mesma faixa
export const ROBO_MEIO_COMP_MM = 756; // 0,42 × ESCALA (1,8) × 1000
export const ROBO_MEIA_LARG_MM = 558; // 0,31 × ESCALA (1,8) × 1000 (inclui rodas)
export const MARGEM_COLISAO_MM = 90; // folga por lado: 2×(558+90)=1296 < 1400 mm (duas faixas opostas)

/** Comprimento da polilinha, em mm. */
export function comprimento(pontos: Ponto[]): number {
  let total = 0;
  for (let i = 1; i < pontos.length; i++) total += Math.hypot(pontos[i]![0] - pontos[i - 1]![0], pontos[i]![1] - pontos[i - 1]![1]);
  return total;
}

export interface PontoEm {
  x: number;
  y: number;
  segmento: number;
  direcao: number; // radianos, atan2(dy, dx) do segmento, no sistema do layout (y para baixo)
}

/** Posição depois de andar `s` mm (limitado ao percurso). Na quina, vale o segmento que começa ali. */
export function pontoEm(pontos: Ponto[], s: number): PontoEm {
  if (pontos.length < 2) return { x: pontos[0]?.[0] ?? 0, y: pontos[0]?.[1] ?? 0, segmento: 0, direcao: 0 };
  let restante = Math.max(0, s);
  for (let i = 1; i < pontos.length; i++) {
    const [x0, y0] = pontos[i - 1]!;
    const [x1, y1] = pontos[i]!;
    const tamanho = Math.hypot(x1 - x0, y1 - y0);
    if (restante < tamanho || i === pontos.length - 1) {
      const f = tamanho === 0 ? 0 : Math.min(restante / tamanho, 1);
      return { x: x0 + (x1 - x0) * f, y: y0 + (y1 - y0) * f, segmento: i - 1, direcao: Math.atan2(y1 - y0, x1 - x0) };
    }
    restante -= tamanho;
  }
  throw new Error("inalcançável");
}

/** Deslocamento da mão de direção: `mm` à direita de quem anda na `direcao` (layout com y para baixo, visto de cima). */
export function aDireita(direcao: number, mm = MAO_DE_DIRECAO_MM): [number, number] {
  return [-Math.sin(direcao) * mm, Math.cos(direcao) * mm];
}

export type SegmentoFaixa = [Ponto, Ponto];

/**
 * Segmentos deslocados para a mão de direção:
 * - Em esquinas de 90°, os dois segmentos se encontram exatamente na interseção das faixas (`Pi + n1 + n2`).
 * - Em trechos retos e retornos de 180° (U-turns), cada segmento permanece 100% paralelo à linha central em `±mm`.
 */
export function segmentosDaFaixa(pontos: Ponto[], mm = MAO_DE_DIRECAO_MM): SegmentoFaixa[] {
  if (pontos.length < 2) return [];
  const dirs: number[] = [];
  for (let i = 0; i < pontos.length - 1; i++) {
    const [x0, y0] = pontos[i]!;
    const [x1, y1] = pontos[i + 1]!;
    dirs.push(Math.atan2(y1 - y0, x1 - x0));
  }
  const eh90 = (d1: number, d2: number) => Math.abs(Math.cos(d1) * Math.cos(d2) + Math.sin(d1) * Math.sin(d2)) < 0.1;
  const saida: SegmentoFaixa[] = [];
  for (let i = 0; i < dirs.length; i++) {
    const [x0, y0] = pontos[i]!;
    const [x1, y1] = pontos[i + 1]!;
    const [nx, ny] = aDireita(dirs[i]!, mm);
    let ix = x0 + nx, iy = y0 + ny;
    if (i > 0 && eh90(dirs[i - 1]!, dirs[i]!)) {
      const [px, py] = aDireita(dirs[i - 1]!, mm);
      ix += px;
      iy += py;
    }
    let fx = x1 + nx, fy = y1 + ny;
    if (i + 1 < dirs.length && eh90(dirs[i]!, dirs[i + 1]!)) {
      const [px, py] = aDireita(dirs[i + 1]!, mm);
      fx += px;
      fy += py;
    }
    saida.push([[ix, iy], [fx, fy]]);
  }
  return saida;
}

/** Posição na faixa correspondente à distância `s` mm ao longo da linha central `pontos`. */
export function pontoNaFaixa(pontos: Ponto[], faixa: SegmentoFaixa[], s: number): PontoEm {
  if (pontos.length < 2 || !faixa.length) return { x: pontos[0]?.[0] ?? 0, y: pontos[0]?.[1] ?? 0, segmento: 0, direcao: 0 };
  let restante = Math.max(0, s);
  for (let i = 1; i < pontos.length; i++) {
    const [cx0, cy0] = pontos[i - 1]!;
    const [cx1, cy1] = pontos[i]!;
    const tamanho = Math.hypot(cx1 - cx0, cy1 - cy0);
    if (restante < tamanho || i === pontos.length - 1) {
      const f = tamanho === 0 ? 0 : Math.min(restante / tamanho, 1);
      const [[fx0, fy0], [fx1, fy1]] = faixa[i - 1]!;
      return {
        x: fx0 + (fx1 - fx0) * f,
        y: fy0 + (fy1 - fy0) * f,
        segmento: i - 1,
        direcao: Math.atan2(cy1 - cy0, cx1 - cx0),
      };
    }
    restante -= tamanho;
  }
  throw new Error("inalcançável");
}

export interface Marco {
  t: number; // segundos desde a partida
  s: number; // mm andados
  parada?: number; // índice em `paradas`: chegada à parada
}

/** Marcos do percurso: partida, chegada e saída de cada parada (com `pausaS` coletando) e chegada ao fim. */
export function cronograma(p: Percurso, velocidadeMmS: number, pausaS: number): Marco[] {
  const acumulado = [0];
  for (let i = 1; i < p.pontos.length; i++) acumulado.push(acumulado[i - 1]! + comprimento([p.pontos[i - 1]!, p.pontos[i]!]));
  const marcos: Marco[] = [{ t: 0, s: 0 }];
  let t = 0;
  let s = 0;
  p.paradas.forEach((parada, i) => {
    const alvo = acumulado[parada.ponto]!;
    t += (alvo - s) / velocidadeMmS;
    s = alvo;
    marcos.push({ t, s, parada: i });
    t += pausaS;
    marcos.push({ t, s });
  });
  const total = acumulado.at(-1) ?? 0;
  t += (total - s) / velocidadeMmS;
  marcos.push({ t, s: total });
  return marcos;
}

export interface Fila {
  robo: number;
  pedidos: PedidoVitrine[];
  /** Fração do ciclo médio de espera antes de partir (`robo / nRobos`), para os robôs não saírem juntos. */
  fase: number;
}

/** Robô `i` fica com os pedidos `i, i + n, i + 2n, ...`; quem consome repete a fila em loop. */
export function frota(pedidos: PedidoVitrine[], nRobos = 5): Fila[] {
  return Array.from({ length: nRobos }, (_, i) => ({
    robo: i,
    pedidos: pedidos.filter((_, k) => k % nRobos === i),
    fase: i / nRobos,
  }));
}

export interface EstadoRobo {
  x: number; // posição na linha central do percurso (mm), sem o desvio da mão de direção nem o da coleta
  y: number;
  direcao: number; // radianos
}

/** Há outro robô a menos de 1.500 mm à frente, na mesma reta e no mesmo sentido (inclusive coletando)? */
export function deveEsperar(eu: EstadoRobo, outros: EstadoRobo[]): boolean {
  const dx = Math.cos(eu.direcao);
  const dy = Math.sin(eu.direcao);
  return outros.some((o) => {
    const mesmoSentido = Math.cos(o.direcao) * dx + Math.sin(o.direcao) * dy > 0.99;
    const adiante = (o.x - eu.x) * dx + (o.y - eu.y) * dy;
    const lateral = Math.abs(-(o.x - eu.x) * dy + (o.y - eu.y) * dx);
    return mesmoSentido && lateral < 1 && adiante > 1e-6 && adiante < DISTANCIA_DE_ESPERA_MM;
  });
}

export interface EstadoComId extends EstadoRobo {
  id: number;
}

/**
 * Cruzamento (outro robô entra na minha linha vindo de outra rua). Olho três pontos do meu percurso logo adiante
 * (a 900, 1.600 e 2.400 mm). Se há um robô a menos de 1.100 mm de um deles:
 * - indo no mesmo sentido do meu percurso ali, ele já está na minha frente: espero, qualquer que seja o número;
 * - vindo de lado (cruzando), cedo a vez só a quem tem número menor, para dois robôs nunca esperarem um ao outro;
 * - vindo de frente, ignoro (as mãos de direção opostas se cruzam sem colidir).
 */
export function deveCeder(eu: EstadoComId, aFrente: EstadoRobo[], outros: EstadoComId[]): boolean {
  return outros.some((o) =>
    aFrente.some((p) => {
      if (Math.hypot(o.x - p.x, o.y - p.y) >= 1100) return false;
      const alinhamento = Math.cos(o.direcao) * Math.cos(p.direcao) + Math.sin(o.direcao) * Math.sin(p.direcao);
      return alinhamento > 0.99 || (o.id < eu.id && alinhamento > -0.3);
    }),
  );
}

export interface PoseRobo {
  x: number; // posição real no mundo (mm, eixo X)
  y: number; // posição real no mundo (mm, eixo Z do Three.js)
  angulo: number; // orientação no plano XZ (radianos, no mesmo sistema de `direcao`)
}

export interface AmostraFrente extends PoseRobo {
  distancia: number; // distância à frente ao longo do percurso (mm)
}

export interface CorpoRobo extends PoseRobo {
  id: number;
  direcao: number; // direção do segmento atual do percurso (radianos)
  parado: boolean; // true quando coletando, descarregando ou bloqueado esperando
}

/** Teste exato de sobreposição entre dois retângulos orientados (OBB 2D via SAT), com folga opcional em mm. */
export function colidemOBB(a: PoseRobo, b: PoseRobo, margemMm = 0): boolean {
  const hl = ROBO_MEIO_COMP_MM + margemMm;
  const hw = ROBO_MEIA_LARG_MM + margemMm;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const raioMax = 2 * Math.hypot(hl, hw);
  if (dx * dx + dy * dy >= raioMax * raioMax) return false;

  const u1x = Math.cos(a.angulo), u1y = Math.sin(a.angulo);
  const v1x = -u1y, v1y = u1x;
  const u2x = Math.cos(b.angulo), u2y = Math.sin(b.angulo);
  const v2x = -u2y, v2y = u2x;

  const eixos: [number, number][] = [
    [u1x, u1y],
    [v1x, v1y],
    [u2x, u2y],
    [v2x, v2y],
  ];
  for (const [ax, ay] of eixos) {
    const proj = Math.abs(dx * ax + dy * ay);
    const rA = hl * Math.abs(u1x * ax + u1y * ay) + hw * Math.abs(v1x * ax + v1y * ay);
    const rB = hl * Math.abs(u2x * ax + u2y * ay) + hw * Math.abs(v2x * ax + v2y * ay);
    if (proj >= rA + rB) return false;
  }
  return true;
}

/** Verifica se a pose não sobrepõe nenhum outro robô visível (com margem de segurança). */
export function estaLivre(pose: PoseRobo, outros: PoseRobo[], margemMm = MARGEM_COLISAO_MM): boolean {
  return !outros.some((o) => colidemOBB(pose, o, margemMm));
}

const DISTANCIA_BARREIRA_MM = 600;

/**
 * Prevenção física de colisão ao longo das próximas poses do percurso (já na mão de direção):
 * - Se `p` está se afastando de `o` sem sobreposição física real, não bloqueia (permite sair da esquina).
 * - Barreira imediata (<= 600 mm): bloqueia sempre que o OBB futuro tocar outro robô, independente do id.
 * - Zona de aproximação (> 600 mm até `alcanceMm`): bloqueia se o outro está parado, no mesmo sentido, ou tem id menor.
 */
export function haConflitoFisico(
  eu: CorpoRobo,
  aFrente: AmostraFrente[],
  outros: CorpoRobo[],
  margemMm = MARGEM_COLISAO_MM,
  alcanceMm = 2250,
): boolean {
  for (const o of outros) {
    const dAtual = Math.hypot(o.x - eu.x, o.y - eu.y);
    if (dAtual > 5200) continue;
    for (const p of aFrente) {
      if (p.distancia > alcanceMm) continue;
      if (!colidemOBB(p, o, margemMm)) continue;
      const dProx = Math.hypot(o.x - p.x, o.y - p.y);
      if (dProx > dAtual + 1 && !colidemOBB(p, o, 50)) continue;
      const projFrente = (o.x - p.x) * Math.cos(p.angulo) + (o.y - p.y) * Math.sin(p.angulo);
      if (projFrente < -100 && !colidemOBB(p, o, 0)) continue;
      if (p.distancia <= DISTANCIA_BARREIRA_MM) return true;
      if (o.parado) return true;
      const alinhamento = Math.cos(o.direcao) * Math.cos(p.angulo) + Math.sin(o.direcao) * Math.sin(p.angulo);
      if (alinhamento > 0.7 || o.id < eu.id) return true;
    }
  }
  return false;
}

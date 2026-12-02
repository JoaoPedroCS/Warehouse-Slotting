// Um robô de picking (AGV): segue os pontos do motor na mão de direção, coleta nas paradas e descarrega na esteira.
// Desvio até a prateleira, braço, espera em fila e animação são cosméticos; o contador anda só sobre os pontos.
import * as THREE from "three";
import type { Cena } from "./cena.ts";
import { mesclarPorMaterial } from "./mesclar.ts";
import { Rastro } from "./rastro.ts";
import {
  aDireita, colidemOBB, comprimento, deveEsperar, estaLivre, haConflitoFisico, pontoEm, pontoNaFaixa, segmentosDaFaixa,
  type AmostraFrente, type CorpoRobo, type EstadoComId, type Fila, type PedidoVitrine, type Percurso, type PoseRobo, type SegmentoFaixa,
} from "./percurso.ts";

const M = 0.001;
export const VELOCIDADE_MM_S = 1500;
const T = { saida: 0.6, subida: 0.8, caixa: 0.6, descida: 0.7, volta: 0.6 }; // segundos de cada etapa da coleta
const T4_COLETA = T.saida + T.subida + T.caixa + T.descida;
const T_COLETA = T4_COLETA + T.volta;
const T_DESCARGA = 2.2;
const T_REPOSICAO = 0.8;
const ESPERA_CICLO_S = 1.5;
const PAUSA_RECUO_S = 2.0;
const MAX_RECUO_MM = 3000;
const MAX_RECUO_ESCALADO_MM = 6000;
const FOLGA_BOA_MM = 1500;
const PROGRESSO_RESET_RECUO_MM = 500;
const MIN_RECUO_MM = 450;
export const ESCALA = 1.8; // o robô é desenhado 1,8× maior para ser notado de longe
const BASE_CARRO = 0.3 * ESCALA;
const DESVIO_M = 0.95; // da linha central até onde o robô encosta na estante (a face fica a 1,5 m)
const MAX_CARGA = 8;

// Geometrias compartilhadas entre todos os robôs (evita duplicar buffers na GPU)
const GEO = {
  saia: new THREE.BoxGeometry(0.84, 0.07, 0.54),
  corpo: new THREE.BoxGeometry(0.78, 0.14, 0.48),
  ledFrontal: new THREE.BoxGeometry(0.04, 0.04, 0.36),
  roda: new THREE.CylinderGeometry(0.09, 0.09, 0.08, 14),
  aro: new THREE.CylinderGeometry(0.045, 0.045, 0.085, 10),
  fundoCaixa: new THREE.BoxGeometry(0.5, 0.03, 0.4),
  paredeLarga: new THREE.BoxGeometry(0.5, 0.2, 0.03),
  paredeCurta: new THREE.BoxGeometry(0.03, 0.2, 0.4),
  carga: new THREE.BoxGeometry(0.16, 0.14, 0.16),
  mastro: new THREE.BoxGeometry(0.06, 1, 0.06),
  carro: new THREE.BoxGeometry(0.1, 0.06, 0.22),
  braco: new THREE.BoxGeometry(0.5, 0.03, 0.2),
  voo: new THREE.BoxGeometry(0.35, 0.3, 0.35),
  destaque: new THREE.BoxGeometry(2.8, 1.0, 1.0),
  sombra: new THREE.CircleGeometry(0.6, 20).rotateX(-Math.PI / 2),
  esteiraCaixa: new THREE.BoxGeometry(0.2, 0.16, 0.2),
};

const MAT_CAIXA = new THREE.MeshStandardMaterial({ color: 0xb28b5a, roughness: 0.85 });

type Fase = "espera" | "andando" | "coletando" | "descarregando" | "reposicionando" | "concluido";

export interface Opcoes {
  percurso?: "final" | "ingenuo"; // qual arranjo o robô percorre
  autoavancar?: boolean; // false: faz um pedido só e fica na doca (modo antes × depois)
  opacidade?: number;
  aoConcluir?: () => void;
}

export interface Info {
  cor: number;
  pedido: number;
  coletas: number;
  total: number;
  metrosMm: number; // andados sobre os pontos (nunca conta desvio nem espera)
  distanciaMm: number; // a do motor, já com o custo fixo
  custoFixoMm: number;
  fechado: boolean; // terminou o pedido: metrosMm + custoFixoMm = distanciaMm
}

const suave = (u: number) => u * u * (3 - 2 * u);
const faixa = (t: number, a: number, b: number) => Math.min(1, Math.max(0, (t - a) / (b - a)));

/** Direção unitária no plano XZ perpendicular ao segmento do percurso, apontando para o centro da prateleira. */
export function direcaoParaPrateleira(
  centroX: number,
  centroZ: number,
  direcaoSegmento: number,
  pratX: number,
  pratZ: number,
): [number, number] {
  const nx = -Math.sin(direcaoSegmento);
  const nz = Math.cos(direcaoSegmento);
  const dx = pratX - centroX;
  const dz = pratZ - centroZ;
  const proj = dx * nx + dz * nz;
  if (Math.abs(proj) > 1e-6) return proj >= 0 ? [nx, nz] : [-nx, -nz];
  const len = Math.hypot(dx, dz);
  return len > 1e-6 ? [dx / len, dz / len] : [nx, nz];
}

export class Robo {
  readonly grupo = new THREE.Group();
  private readonly braco = new THREE.Group();
  private readonly carro = new THREE.Group();
  private readonly cargas: THREE.Mesh[] = [];
  private readonly voo: THREE.Mesh;
  private readonly destaque: THREE.Mesh;
  private mastro!: THREE.Mesh;
  // aparece só sem sombra projetada; material próprio, porque o modo fantasma altera os materiais do robô
  private readonly sombraFalsa = new THREE.Mesh(GEO.sombra, new THREE.MeshBasicMaterial({ color: 0x1b2430, transparent: true, opacity: 0.28, depthWrite: false }));
  readonly rastro: Rastro;
  private readonly modo: "final" | "ingenuo";
  private readonly autoavancar: boolean;
  private ativo = true;
  private pedidoFixo: PedidoVitrine | null = null;

  private fase: Fase = "espera";
  private espera: number;
  private indicePedido = 0;
  private pedido!: PedidoVitrine;
  private percurso!: Percurso;
  private pontosFaixa: SegmentoFaixa[] = [];
  private acumulado: number[] = [];
  private s = 0;
  private sMax = 0;
  private proxima = 0;
  private coletadas = 0;
  private t = 0;
  private fechado = false;
  concluidos = 0;
  private static seqRecuo = 0;
  private esperando = 0;
  private esperandoRetorno = 0;
  private recuoAlvo: number | null = null;
  private pausaRecuo = 0;
  private ultimoRecuo = 0;
  private recuosSemProgresso = 0;
  private sReferenciaRecuo = 0;
  private posicao = new THREE.Vector3();
  private heading = 0;
  private caixaPega = -1;
  private pegas: number[] = [];
  private inicioReposicao = new THREE.Vector3();

  // Vetores reutilizáveis para evitar alocações no loop de animação
  private readonly vCentro = new THREE.Vector3();
  private readonly vPrateleira = new THREE.Vector3();
  private readonly vDir = new THREE.Vector3();
  private readonly vEncostar = new THREE.Vector3();
  private readonly vCarga = new THREE.Vector3();

  constructor(
    readonly id: number,
    readonly cor: number,
    private readonly fila: Fila,
    private readonly cena: Cena,
    private readonly cicloMedioS: number,
    private readonly opcoes: Opcoes = {},
  ) {
    this.modo = opcoes.percurso ?? "final";
    this.autoavancar = opcoes.autoavancar ?? true;
    this.espera = fila.fase * cicloMedioS;
    this.montar();
    this.grupo.scale.setScalar(ESCALA);
    if ((opcoes.opacidade ?? 1) < 1)
      this.grupo.traverse((o) => {
        if (!(o instanceof THREE.Mesh)) return;
        const m = o.material as THREE.MeshStandardMaterial;
        Object.assign(m, { transparent: true, opacity: opcoes.opacidade, depthWrite: false });
        o.castShadow = false;
      });
    this.rastro = new Rastro(cor);
    this.voo = new THREE.Mesh(GEO.voo, MAT_CAIXA);
    this.voo.visible = false;
    this.voo.castShadow = true;
    this.destaque = new THREE.Mesh(
      GEO.destaque,
      new THREE.MeshStandardMaterial({ color: cor, emissive: cor, emissiveIntensity: 2.6, transparent: true, opacity: 0.55, depthWrite: false }),
    );
    this.destaque.visible = false;
    cena.scene.add(this.grupo, this.voo, this.destaque, this.rastro.malha);
    this.iniciarPedido();
    this.grupo.visible = false;
  }

  private montar() {
    const corpo = new THREE.MeshStandardMaterial({ color: this.cor, roughness: 0.35, metalness: 0.25 });
    const escuro = new THREE.MeshStandardMaterial({ color: 0x1f252d, roughness: 0.65, metalness: 0.2 });
    const aroMat = new THREE.MeshStandardMaterial({ color: 0xc2cbd4, roughness: 0.35, metalness: 0.6 });
    const ledMat = new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: this.cor, emissiveIntensity: 1.8 });
    const plastico = new THREE.MeshStandardMaterial({ color: 0xedf2f7, roughness: 0.5 });

    const add = (g: THREE.BufferGeometry, mat: THREE.Material, x: number, y: number, z: number, pai: THREE.Object3D = this.grupo) => {
      const m = new THREE.Mesh(g, mat);
      m.position.set(x, y, z);
      m.castShadow = true;
      pai.add(m);
      return m;
    };

    // Saia protetora escura + chassi colorido + faixa LED frontal
    add(GEO.saia, escuro, 0, 0.11, 0);
    add(GEO.corpo, corpo, 0, 0.2, 0);
    const led = new THREE.Mesh(GEO.ledFrontal, ledMat);
    led.position.set(0.39, 0.2, 0);
    this.grupo.add(led);

    // Rodas com aros metálicos
    for (const x of [-0.28, 0.28]) for (const z of [-0.27, 0.27]) {
      const r = add(GEO.roda, escuro, x, 0.09, z);
      r.rotation.x = Math.PI / 2;
      const a = new THREE.Mesh(GEO.aro, aroMat);
      a.position.set(x, 0.09, z);
      a.rotation.x = Math.PI / 2;
      this.grupo.add(a);
    }

    // Caixa plástica em cima (aberta: fundo e quatro paredes finas)
    add(GEO.fundoCaixa, plastico, 0.05, 0.285, 0);
    add(GEO.paredeLarga, plastico, 0.05, 0.375, 0.19);
    add(GEO.paredeLarga, plastico, 0.05, 0.375, -0.19);
    add(GEO.paredeCurta, plastico, -0.2, 0.375, 0);
    add(GEO.paredeCurta, plastico, 0.3, 0.375, 0);
    for (let i = 0; i < MAX_CARGA; i++) {
      const c = new THREE.Mesh(GEO.carga, MAT_CAIXA);
      c.position.set(-0.1 + (i % 4) * 0.13 + 0.05, 0.365 + Math.floor(i / 4) * 0.15, i % 2 ? 0.07 : -0.07);
      c.castShadow = true;
      c.visible = false;
      this.grupo.add(c);
      this.cargas.push(c);
    }

    // Mastro, carro que sobe e braço que estica
    this.mastro = add(GEO.mastro, escuro, -0.36, 0.6, 0);
    this.carro.position.set(-0.36, 0.3, 0);
    this.grupo.add(this.carro);
    this.carro.add(this.braco);
    add(GEO.carro, corpo, 0, 0, 0, this.carro);
    add(GEO.braco, escuro, 0.25, 0, 0, this.braco);

    // Partes móveis ficam soltas; o resto (chassi, rodas, caixa, LED) vira poucos meshes: menos draw calls por robô
    for (const movel of [this.mastro, this.carro, this.braco]) movel.traverse((o) => (o.userData.naoMesclar = true));
    mesclarPorMaterial(this.grupo);

    this.sombraFalsa.position.y = 0.02;
    this.sombraFalsa.renderOrder = 2;
    this.sombraFalsa.visible = false;
    this.grupo.add(this.sombraFalsa);
  }

  private iniciarPedido() {
    this.pedido = this.pedidoFixo ?? this.fila.pedidos[this.indicePedido % this.fila.pedidos.length]!;
    this.percurso = this.pedido[this.modo];
    this.pontosFaixa = segmentosDaFaixa(this.percurso.pontos);
    this.acumulado = [0];
    for (let i = 1; i < this.percurso.pontos.length; i++)
      this.acumulado.push(this.acumulado[i - 1]! + comprimento([this.percurso.pontos[i - 1]!, this.percurso.pontos[i]!]));
    this.s = 0;
    this.sMax = 0;
    this.proxima = 0;
    this.coletadas = 0;
    this.fechado = false;
    this.esperando = 0;
    this.esperandoRetorno = 0;
    this.recuoAlvo = null;
    this.pausaRecuo = 0;
    this.recuosSemProgresso = 0;
    this.sReferenciaRecuo = 0;
    this.cargas.forEach((c) => (c.visible = false));
    const p0 = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, 0);
    if (this.fase === "espera") {
      this.posicao.set(p0.x * M, 0, p0.y * M);
      this.heading = -p0.direcao;
    }
  }

  get concluido(): boolean {
    return this.fase === "concluido";
  }

  /** Onde o robô está desenhado (m), para a câmera seguir. */
  get posicaoMundo(): THREE.Vector3 {
    return this.posicao;
  }

  /** (Re)começa do zero, depois de `atrasoS`; com `pedido`, faz só esse pedido. */
  ativar(atrasoS: number, pedido?: PedidoVitrine) {
    this.desativar();
    this.ativo = true;
    this.pedidoFixo = pedido ?? null;
    this.indicePedido = 0;
    this.espera = atrasoS;
    this.fase = "espera";
    this.iniciarPedido();
  }

  /** Tira o robô de cena, repondo as caixas que ele pegou. */
  desativar() {
    for (const i of this.pegas) this.cena.mostrarCaixa(i);
    this.pegas = [];
    this.ativo = false;
    this.fase = "espera";
    this.esperando = 0;
    this.esperandoRetorno = 0;
    this.recuoAlvo = null;
    this.pausaRecuo = 0;
    this.ultimoRecuo = 0;
    this.recuosSemProgresso = 0;
    this.sReferenciaRecuo = 0;
    for (const o of [this.grupo, this.voo, this.destaque, ...this.caixasNaEsteira]) o.visible = false;
    this.rastro.limpar();
  }

  get info(): Info {
    const total = this.acumulado.at(-1) ?? 0;
    return {
      cor: this.cor,
      pedido: this.pedido.pedido,
      coletas: this.coletadas,
      total: this.percurso.paradas.length,
      metrosMm: this.fechado ? total : this.sMax,
      distanciaMm: this.percurso.distancia_mm,
      custoFixoMm: this.percurso.custo_fixo_mm,
      fechado: this.fechado,
    };
  }

  /** Posição na linha central (sem desvios), para os outros robôs decidirem se esperam. */
  get estado(): EstadoComId | null {
    if (this.fase !== "andando" && this.fase !== "coletando") return null;
    const p = pontoEm(this.percurso.pontos, this.s);
    return { id: this.id, x: p.x, y: p.y, direcao: p.direcao };
  }

  /** Pose física real no mundo (mm), para prevenção de colisões por OBB em todas as fases visíveis. */
  get corpo(): CorpoRobo | null {
    if (!this.ativo || !this.grupo.visible || this.fase === "espera" || this.fase === "concluido") return null;
    const sAtual = this.fase === "descarregando" || this.fechado ? this.acumulado.at(-1) ?? 0 : this.s;
    const p = pontoEm(this.percurso.pontos, sAtual);
    return {
      id: this.id,
      x: this.posicao.x / M,
      y: this.posicao.z / M,
      angulo: -this.heading,
      direcao: p.direcao,
      parado: this.fase === "coletando" || this.fase === "descarregando",
    };
  }

  private demaisCorpos(outros: Robo[]): CorpoRobo[] {
    return outros.filter((o) => o !== this).map((o) => o.corpo).filter((c): c is CorpoRobo => c !== null);
  }

  /** Corpos que o recuo precisa respeitar: os atuais e o destino de quem está se reposicionando (senão o recuo invade a vaga que ele vai ocupar). */
  private obstaculosDeRecuo(outros: Robo[]): CorpoRobo[] {
    const corpos = this.demaisCorpos(outros);
    for (const o of outros) {
      if (o === this || o.fase !== "reposicionando" || !o.corpo) continue;
      const p = pontoNaFaixa(o.percurso.pontos, o.pontosFaixa, 0);
      corpos.push({ id: o.id, x: p.x, y: p.y, angulo: p.direcao, direcao: p.direcao, parado: false });
    }
    return corpos;
  }

  atualizar(dt: number, outros: Robo[]) {
    if (!this.ativo) return;
    this.sombraFalsa.visible = !(this.cena.perfil?.sombra ?? true);
    if (this.fase !== "coletando") this.esperandoRetorno = 0;
    if (this.fase !== "andando") {
      this.recuoAlvo = null;
      this.pausaRecuo = 0;
    }
    switch (this.fase) {
      case "espera":
        this.espera -= dt;
        if (this.espera <= 0) {
          const p0 = pontoEm(this.percurso.pontos, 0);
          const [dx0, dy0] = aDireita(p0.direcao);
          const poseInicio: PoseRobo = { x: p0.x + dx0, y: p0.y + dy0, angulo: p0.direcao };
          if (estaLivre(poseInicio, this.demaisCorpos(outros))) {
            this.posicao.set(poseInicio.x * M, 0, poseInicio.y * M);
            this.heading = -p0.direcao;
            this.fase = "andando";
            this.grupo.visible = true;
          }
        }
        break;
      case "andando":
        if (this.recuoAlvo !== null) {
          this.recuar(dt, outros);
        } else if (this.pausaRecuo > 0) {
          this.pausaRecuo = Math.max(0, this.pausaRecuo - dt);
          this.esperando = 0;
        } else {
          this.andar(dt, outros);
        }
        break;
      case "coletando":
        if (!this.coletarSemDesvio && this.t >= T4_COLETA - dt && this.t < T_COLETA && outros.length > 1) {
          const pFaixa = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, this.s);
          const demais = this.demaisCorpos(outros);
          const meio: PoseRobo = { x: (this.posicao.x / M + pFaixa.x) / 2, y: (this.posicao.z / M + pFaixa.y) / 2, angulo: -this.heading };
          const fim: PoseRobo = { x: pFaixa.x, y: pFaixa.y, angulo: -this.heading };
          if (!estaLivre(meio, demais, 30) || !estaLivre(fim, demais, 30)) {
            this.esperandoRetorno += dt;
            this.desenhar(dt, outros);
            Robo.resolverCicloDeBloqueio(outros, dt);
            return;
          }
        }
        this.esperandoRetorno = 0;
        this.t += dt;
        this.coletar();
        break;
      case "descarregando":
        this.t += dt;
        this.descarregar(outros);
        break;
      case "concluido":
        break;
      case "reposicionando":
        this.t += dt;
        if (this.t >= T_REPOSICAO) {
          this.fase = "andando";
        }
        break;
    }
    this.desenhar(dt, outros);
    if (outros.length > 1) Robo.resolverCicloDeBloqueio(outros, dt);
  }

  private metaAtual(): number {
    const total = this.acumulado.at(-1) ?? 0;
    const alvoParada = this.proxima < this.percurso.paradas.length ? this.acumulado[this.percurso.paradas[this.proxima]!.ponto]! : Infinity;
    return Math.min(alvoParada, total);
  }

  private amostrarFrente(dt: number, meta: number): AmostraFrente[] {
    const meuCorpo = this.corpo!;
    const aFrente: AmostraFrente[] = [];
    let ang = meuCorpo.angulo;
    let dAnt = 0;
    const dsPasso = Math.max(20, VELOCIDADE_MM_S * dt);
    const amostrasD: number[] = [];
    for (let d = 60; d < dsPasso - 10; d += 60) amostrasD.push(d);
    amostrasD.push(dsPasso);
    for (const d of [75, 160, 320, 600, 950, 1350, 1800, 2250]) {
      if (d > dsPasso + 10) amostrasD.push(d);
    }
    let prevP = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, this.s);
    for (const d of amostrasD) {
      const sAmostra = Math.min(this.s + d, meta);
      const pf = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, sAmostra);
      // Não antecipa conflito do outro lado de um retorno de 180° além do passo atual: libera o cruzamento atrás.
      if (d > dsPasso + 10 && Math.hypot(pf.x - prevP.x, pf.y - prevP.y) > (d - dAnt) * 1.6 + 300) break;
      const passoS = (d - dAnt) / VELOCIDADE_MM_S;
      let diff = pf.direcao - ang;
      diff = Math.atan2(Math.sin(diff), Math.cos(diff));
      ang += diff * (1 - Math.exp(-36 * passoS));
      dAnt = d;
      prevP = pf;
      aFrente.push({ x: pf.x, y: pf.y, angulo: ang, distancia: d });
      if (sAmostra >= meta - 1e-6) break;
    }
    if (!aFrente.length) return aFrente;
    const primeiro = aFrente[0]!;
    aFrente.unshift({
      x: (meuCorpo.x + primeiro.x) / 2,
      y: (meuCorpo.y + primeiro.y) / 2,
      angulo: meuCorpo.angulo,
      distancia: primeiro.distancia / 2,
    });
    return aFrente;
  }

  private andar(dt: number, outros: Robo[]) {
    const total = this.acumulado.at(-1) ?? 0;
    const alvoParada = this.proxima < this.percurso.paradas.length ? this.acumulado[this.percurso.paradas[this.proxima]!.ponto]! : Infinity;
    const meta = Math.min(alvoParada, total);
    if (this.s >= meta - 1e-6) {
      this.s = meta;
      if (this.s > this.sMax) this.sMax = this.s;
      if (this.proxima < this.percurso.paradas.length && meta === alvoParada) {
        const demais = this.demaisCorpos(outros);
        let semDesvio = false;
        if (demais.length) {
          const r = this.cena.retangulos.get(this.percurso.paradas[this.proxima]!.container)!;
          const a = this.alvoDaPrateleira(r);
          const ang = -this.heading;
          const xAtual = this.posicao.x / M, yAtual = this.posicao.z / M;
          const xAlvo = a.encostar.x / M, yAlvo = a.encostar.z / M;
          const meio: PoseRobo = { x: (xAtual + xAlvo) / 2, y: (yAtual + yAlvo) / 2, angulo: ang };
          const fim: PoseRobo = { x: xAlvo, y: yAlvo, angulo: ang };
          const cruzaFaixa = Math.hypot(xAlvo - xAtual, yAlvo - yAtual) > 500;
          const margemColeta = cruzaFaixa ? 950 : 90;
          const livre = estaLivre(meio, demais, margemColeta) && estaLivre(fim, demais, margemColeta);
          if (!livre) {
            // Se outro robô está passando, espera; se o bloqueio é de um robô parado (ou já esperou > 1,5 s), coleta da própria faixa sem invadir a pista ocupada.
            const bloqueadoPorParado = demais.some((o) => o.parado && (!estaLivre(meio, [o], margemColeta) || !estaLivre(fim, [o], margemColeta)));
            if (!bloqueadoPorParado && this.esperando < 1.5) {
              this.esperando += dt;
              return;
            }
            semDesvio = true;
          }
        }
        this.esperando = 0;
        this.iniciarColeta(semDesvio);
      } else {
        this.esperando = 0;
        this.iniciarDescarga();
      }
      return;
    }
    const eu = this.estado!;
    const meuCorpo = this.corpo!;
    const demaisEstados = outros.filter((o) => o !== this).map((o) => o.estado).filter((e): e is EstadoComId => e !== null);
    const demaisCorpos = this.demaisCorpos(outros);
    const aFrente = this.amostrarFrente(dt, meta);
    const relax = Math.min(1, Math.max(0, (this.esperando - 2) / 2));
    const margemMm = 90 - relax * 65; // 90 mm em movimento; se parado > 2 s, relaxa até 25 mm (50 mm totais livres)
    const sNovo = Math.min(meta, this.s + VELOCIDADE_MM_S * dt);
    const pNovo = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, sNovo);
    let dAng = -pNovo.direcao - this.heading;
    dAng = Math.atan2(Math.sin(dAng), Math.cos(dAng));
    const nextHeading = this.heading + dAng * (1 - Math.exp(-36 * dt));
    // Todo motivo de bloqueio (inclusive a checagem da pose final) conta no mesmo contador de espera;
    // senão o detector de deadlock nunca enxerga o robô como travado.
    const bloqueado =
      deveEsperar(eu, demaisEstados) ||
      haConflitoFisico(meuCorpo, aFrente, demaisCorpos, margemMm) ||
      !estaLivre({ x: pNovo.x, y: pNovo.y, angulo: -this.heading }, demaisCorpos, 10) ||
      !estaLivre({ x: pNovo.x, y: pNovo.y, angulo: -nextHeading }, demaisCorpos, 10);
    this.esperando = bloqueado ? this.esperando + dt : 0;
    if (bloqueado) return;
    this.s = sNovo;
    if (this.s > this.sMax) this.sMax = this.s;
    if (this.recuosSemProgresso > 0 && this.s >= this.sReferenciaRecuo + PROGRESSO_RESET_RECUO_MM) {
      this.recuosSemProgresso = 0;
    }
  }

  private static passoReversoSeguro(curX: number, curY: number, pose: PoseRobo, demais: CorpoRobo[]): boolean {
    for (const o of demais) {
      const dAntes = Math.hypot(o.x - curX, o.y - curY);
      const dDepois = Math.hypot(o.x - pose.x, o.y - pose.y);
      if (colidemOBB(pose, o, dDepois > dAntes + 1 ? 0 : 15)) return false;
    }
    return true;
  }

  private recuar(dt: number, outros: Robo[]) {
    const alvo = this.recuoAlvo!;
    const proxS = Math.max(alvo, this.s - VELOCIDADE_MM_S * dt);
    const pAtual = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, this.s);
    const pProx = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, proxS);
    const demais = this.obstaculosDeRecuo(outros);
    const sub = Math.max(2, Math.ceil((this.s - proxS) / 60));
    let seguro = Math.hypot(pProx.x - pAtual.x, pProx.y - pAtual.y) <= (this.s - proxS) * 1.6 + 200 && proxS < this.s - 1e-3;
    let prevX = pAtual.x, prevY = pAtual.y;
    for (let k = 1; k <= sub && seguro; k++) {
      const sK = this.s - (this.s - proxS) * (k / sub);
      const pK = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, sK);
      if (
        Math.hypot(pK.x - prevX, pK.y - prevY) > 350 ||
        !Robo.passoReversoSeguro(prevX, prevY, { x: pK.x, y: pK.y, angulo: pK.direcao }, demais) ||
        !Robo.passoReversoSeguro(prevX, prevY, { x: pK.x, y: pK.y, angulo: -this.heading }, demais)
      ) {
        seguro = false;
      }
      prevX = pK.x;
      prevY = pK.y;
    }
    if (seguro) {
      this.s = proxS;
      if (this.s <= alvo + 1e-3) {
        this.recuoAlvo = null;
        this.pausaRecuo = PAUSA_RECUO_S;
        this.esperando = 0;
      }
    } else {
      this.recuoAlvo = null;
      this.pausaRecuo = PAUSA_RECUO_S;
      this.esperando = 0;
    }
  }

  private espacoReverso(outros: Robo[], maxDist = 3600): number {
    if (this.fase !== "andando" || this.s <= 100) return 0;
    const demais = this.obstaculosDeRecuo(outros);
    const pAtual = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, this.s);
    let prevX = pAtual.x, prevY = pAtual.y;
    let livre = 0;
    for (let d = 75; d <= Math.min(maxDist, this.s); d += 75) {
      const p = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, this.s - d);
      if (Math.hypot(p.x - prevX, p.y - prevY) > 350) break;
      if (
        !Robo.passoReversoSeguro(prevX, prevY, { x: p.x, y: p.y, angulo: p.direcao }, demais) ||
        !Robo.passoReversoSeguro(prevX, prevY, { x: p.x, y: p.y, angulo: -this.heading }, demais)
      ) {
        break;
      }
      prevX = p.x;
      prevY = p.y;
      livre = d;
    }
    return livre;
  }

  private bloqueadores(outros: Robo[], dt: number): number[] {
    const ids: number[] = [];
    if (this.fase === "andando") {
      const eu = this.estado;
      const meuCorpo = this.corpo;
      if (!eu || !meuCorpo) return ids;
      const meta = this.metaAtual();
      const aFrente = this.amostrarFrente(dt, meta);
      const relax = Math.min(1, Math.max(0, (this.esperando - 2) / 2));
      const margemMm = 90 - relax * 65;
      const sNovo = Math.min(meta, this.s + VELOCIDADE_MM_S * dt);
      const pNovo = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, sNovo);
      let dAng = -pNovo.direcao - this.heading;
      dAng = Math.atan2(Math.sin(dAng), Math.cos(dAng));
      const nextHeading = this.heading + dAng * (1 - Math.exp(-36 * dt));
      for (const o of outros) {
        if (o === this) continue;
        const bloqFinal =
          o.corpo !== null &&
          (!estaLivre({ x: pNovo.x, y: pNovo.y, angulo: -this.heading }, [o.corpo], 10) ||
            !estaLivre({ x: pNovo.x, y: pNovo.y, angulo: -nextHeading }, [o.corpo], 10));
        if (
          (o.estado !== null && deveEsperar(eu, [o.estado])) ||
          (o.corpo !== null && haConflitoFisico(meuCorpo, aFrente, [o.corpo], margemMm)) ||
          bloqFinal
        ) {
          ids.push(o.id);
        }
      }
    } else if (this.fase === "coletando" && this.esperandoRetorno >= 1.0) {
      const pFaixa = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, this.s);
      const meio: PoseRobo = { x: (this.posicao.x / M + pFaixa.x) / 2, y: (this.posicao.z / M + pFaixa.y) / 2, angulo: -this.heading };
      const fim: PoseRobo = { x: pFaixa.x, y: pFaixa.y, angulo: -this.heading };
      for (const o of outros) {
        if (o !== this && o.corpo && (!estaLivre(meio, [o.corpo], 30) || !estaLivre(fim, [o.corpo], 30))) ids.push(o.id);
      }
    } else if (this.fase === "descarregando" && this.t >= T_DESCARGA) {
      const proxPedido = this.pedidoFixo ?? this.fila.pedidos[(this.indicePedido + 1) % this.fila.pedidos.length]!;
      const p0 = pontoEm(proxPedido[this.modo].pontos, 0);
      const [dx0, dy0] = aDireita(p0.direcao);
      const destino: PoseRobo = { x: p0.x + dx0, y: p0.y + dy0, angulo: p0.direcao };
      const meio: PoseRobo = { x: (this.posicao.x / M + destino.x) / 2, y: (this.posicao.z / M + destino.y) / 2, angulo: p0.direcao };
      for (const o of outros) {
        if (o !== this && o.corpo && (!estaLivre(meio, [o.corpo]) || !estaLivre(destino, [o.corpo]))) ids.push(o.id);
      }
    } else if (this.fase === "espera" && this.espera <= 0) {
      const p0 = pontoEm(this.percurso.pontos, 0);
      const [dx0, dy0] = aDireita(p0.direcao);
      const poseInicio: PoseRobo = { x: p0.x + dx0, y: p0.y + dy0, angulo: p0.direcao };
      for (const o of outros) {
        if (o !== this && o.corpo && !estaLivre(poseInicio, [o.corpo])) ids.push(o.id);
      }
    }
    return ids;
  }

  /** Detecta ciclo de espera (deadlock) entre robôs travados e faz um deles recuar com segurança para liberar o cruzamento. */
  private static resolverCicloDeBloqueio(robos: Robo[], dt: number) {
    if (robos.some((r) => r.recuoAlvo !== null)) return;
    const travados = new Map<number, Robo>();
    for (const r of robos) {
      const preso =
        (r.fase === "andando" && r.esperando >= ESPERA_CICLO_S) ||
        (r.fase === "coletando" && r.esperandoRetorno >= 1.0) ||
        (r.fase === "descarregando" && r.t >= T_DESCARGA + ESPERA_CICLO_S) ||
        (r.fase === "espera" && r.espera <= -ESPERA_CICLO_S);
      if (preso) travados.set(r.id, r);
    }
    if (travados.size < 2) return;
    const adj = new Map<number, number[]>();
    for (const r of travados.values()) {
      adj.set(r.id, r.bloqueadores(robos, dt).filter((id) => travados.has(id)));
    }
    const noCiclo = new Set<number>();
    for (const inicio of travados.keys()) {
      const vis = new Set<number>();
      const pilha = [...(adj.get(inicio) ?? [])];
      while (pilha.length) {
        const u = pilha.pop()!;
        if (u === inicio) {
          noCiclo.add(inicio);
          break;
        }
        if (vis.has(u)) continue;
        vis.add(u);
        for (const v of adj.get(u) ?? []) pilha.push(v);
      }
    }
    if (noCiclo.size < 2) return;
    const alcancaCiclo = (inicio: number): boolean => {
      const vis = new Set<number>();
      const pilha = [...(adj.get(inicio) ?? [])];
      while (pilha.length) {
        const u = pilha.pop()!;
        if (noCiclo.has(u)) return true;
        if (vis.has(u)) continue;
        vis.add(u);
        for (const v of adj.get(u) ?? []) pilha.push(v);
      }
      return false;
    };
    const comEspaco = (ids: Iterable<number>) =>
      [...ids]
        .map((id) => {
          const r = travados.get(id)!;
          const maxRecuo = Math.min(MAX_RECUO_ESCALADO_MM, MAX_RECUO_MM * (r.recuosSemProgresso + 1));
          const esp = r.espacoReverso(robos, maxRecuo);
          return {
            r,
            esp,
            maxRecuo,
            tentativas: r.recuosSemProgresso,
            folgaBoa: esp >= FOLGA_BOA_MM ? 1 : 0,
            noCiclo: noCiclo.has(id) ? 1 : 0,
            recente: r.ultimoRecuo,
          };
        })
        .filter((c) => c.esp >= MIN_RECUO_MM);
    // Candidatos: o ciclo e quem espera atrás dele (o fim da fila recua primeiro e abre espaço para os outros recuarem).
    const alcanca = [...travados.keys()].filter((id) => !noCiclo.has(id) && alcancaCiclo(id));
    const candidatos = comEspaco([...noCiclo, ...alcanca]);
    if (!candidatos.length) return;
    // Evita starvation: prioriza quem ainda não recuou neste travamento, com folga boa e no ciclo, usando LRU no desempate.
    candidatos.sort(
      (a, b) =>
        a.tentativas - b.tentativas ||
        b.folgaBoa - a.folgaBoa ||
        b.noCiclo - a.noCiclo ||
        b.esp - a.esp ||
        a.recente - b.recente ||
        b.r.id - a.r.id,
    );
    const escolhido = candidatos[0]!;
    if (escolhido.r.recuosSemProgresso === 0) escolhido.r.sReferenciaRecuo = escolhido.r.s;
    escolhido.r.recuoAlvo = Math.max(0, escolhido.r.s - Math.min(escolhido.esp, escolhido.maxRecuo));
    escolhido.r.pausaRecuo = 0;
    escolhido.r.recuosSemProgresso++;
    escolhido.r.ultimoRecuo = ++Robo.seqRecuo;
  }

  private coletarSemDesvio = false;

  private iniciarColeta(semDesvio = false) {
    this.fase = "coletando";
    this.coletarSemDesvio = semDesvio;
    this.t = 0;
    this.recuosSemProgresso = 0;
    this.sReferenciaRecuo = 0;
    this.caixaPega = -1;
    const parada = this.percurso.paradas[this.proxima]!;
    // só o arranjo otimizado mexe nas caixas das estantes; o ingênuo (outros endereços) só finge a coleta
    if (this.modo === "final") this.caixaPega = this.cena.pegarCaixa(parada.container, Math.min(parada.nivel, this.cena.niveisDe(parada.container) - 1));
  }

  private coletar() {
    const parada = this.percurso.paradas[this.proxima]!;
    const nivel = Math.min(parada.nivel, this.cena.niveisDe(parada.container) - 1);
    const r = this.cena.retangulos.get(parada.container)!;
    const alvo = this.alvoDaPrateleira(r);
    const yNivel = this.cena.alturaDoNivel(parada.container, nivel);
    const t = this.t;
    const t1 = T.saida, t2 = t1 + T.subida, t3 = t2 + T.caixa, t4 = t3 + T.descida;
    this.desvio = this.coletarSemDesvio ? 0 : suave(faixa(t, 0, t1)) - suave(faixa(t, t4, T_COLETA));
    this.alturaCarro = BASE_CARRO + (yNivel - BASE_CARRO) * (suave(faixa(t, t1, t2)) - suave(faixa(t, t3, t4)));
    this.extensao = suave(faixa(t, t1 + 0.3, t2)) - suave(faixa(t, t3, t3 + 0.3));
    // a prateleira acende e a caixa sai dela para o robô
    this.destaque.visible = t >= t2 && t < t3 + 0.2;
    (this.destaque.material as THREE.MeshStandardMaterial).emissiveIntensity = 2.2 + Math.sin(t * 14) * 0.8; // pisca
    this.destaque.position.set(alvo.prateleira.x, yNivel, alvo.prateleira.z);
    this.destaque.scale.set(r.largura > r.profundidade ? 1 : 0.4, 1, r.largura > r.profundidade ? 0.4 : 1);
    if (t >= t2 && t < t3) {
      if (this.caixaPega >= 0 && !this.pegas.includes(this.caixaPega)) {
        this.cena.esconderCaixa(this.caixaPega);
        this.pegas.push(this.caixaPega);
      }
      this.voo.visible = true;
      const u = suave(faixa(t, t2, t3));
      const carga = this.posicaoDaCarga();
      this.voo.position.set(
        alvo.prateleira.x + (carga.x - alvo.prateleira.x) * u,
        yNivel + (carga.y - yNivel) * u + Math.sin(u * Math.PI) * 0.15,
        alvo.prateleira.z + (carga.z - alvo.prateleira.z) * u,
      );
    } else this.voo.visible = false;
    if (t >= T_COLETA) {
      this.destaque.visible = false;
      this.coletadas++;
      if (this.coletadas <= MAX_CARGA) this.cargas[this.coletadas - 1]!.visible = true;
      this.proxima++;
      this.fase = "andando";
      this.desvio = 0;
      this.alturaCarro = BASE_CARRO;
      this.extensao = 0;
    }
  }

  private posicaoDaCarga(): THREE.Vector3 {
    const c = this.cargas[Math.min(this.coletadas, MAX_CARGA - 1)]!;
    return c.getWorldPosition(this.vCarga);
  }

  private desvio = 0; // 0 na linha, 1 encostado na estante
  private alturaCarro = BASE_CARRO;
  private extensao = 0;

  /** Ponto na linha central e ponto de encostar na estante, em metros (reutiliza vetores). */
  private alvoDaPrateleira(r: { x: number; z: number; largura: number; profundidade: number }) {
    const p = pontoEm(this.percurso.pontos, this.s);
    this.vCentro.set(p.x * M, 0, p.y * M);
    this.vPrateleira.set(r.x + r.largura / 2, 0, r.z + r.profundidade / 2);
    const [dx, dz] = direcaoParaPrateleira(this.vCentro.x, this.vCentro.z, p.direcao, this.vPrateleira.x, this.vPrateleira.z);
    this.vDir.set(dx, 0, dz);
    this.vEncostar.copy(this.vCentro).addScaledVector(this.vDir, DESVIO_M);
    return { centro: this.vCentro, encostar: this.vEncostar, prateleira: this.vPrateleira, dir: this.vDir };
  }

  private iniciarDescarga() {
    this.fase = "descarregando";
    this.t = 0;
    this.fechado = true;
    this.recuosSemProgresso = 0;
    this.sReferenciaRecuo = 0;
  }

  private descarregar(outros: Robo[]) {
    const e = this.cena.esteira;
    const n = Math.min(this.coletadas, MAX_CARGA);
    this.deixarNaEsteira(e, n);
    if (this.t >= T_DESCARGA) {
      for (const i of this.pegas) this.cena.mostrarCaixa(i); // a prateleira é reposta
      this.pegas = [];
      if (!this.autoavancar) {
        this.concluidos++;
        this.fase = "concluido";
        this.caixasNaEsteira.forEach((m) => (m.visible = false));
        this.cargas.forEach((c) => (c.visible = false));
        this.opcoes.aoConcluir?.();
        return;
      }
      const demais = this.demaisCorpos(outros);
      if (demais.length) {
        const proxPedido = this.pedidoFixo ?? this.fila.pedidos[(this.indicePedido + 1) % this.fila.pedidos.length]!;
        const p0 = pontoEm(proxPedido[this.modo].pontos, 0);
        const [dx0, dy0] = aDireita(p0.direcao);
        const destino: PoseRobo = { x: p0.x + dx0, y: p0.y + dy0, angulo: p0.direcao };
        const meio: PoseRobo = {
          x: (this.posicao.x / M + destino.x) / 2,
          y: (this.posicao.z / M + destino.y) / 2,
          angulo: p0.direcao,
        };
        if (!estaLivre(meio, demais) || !estaLivre(destino, demais)) return;
      }
      this.concluidos++;
      this.indicePedido++;
      this.iniciarPedido();
      this.inicioReposicao.copy(this.posicao);
      this.fase = "reposicionando";
      this.t = 0;
    }
  }

  private caixasNaEsteira: THREE.Mesh[] = [];
  private deixarNaEsteira(e: { x0: number; x1: number; z: number; y: number }, n: number) {
    while (this.caixasNaEsteira.length < n) {
      const m = new THREE.Mesh(GEO.esteiraCaixa, MAT_CAIXA);
      m.castShadow = true;
      m.visible = false;
      this.cena.scene.add(m);
      this.caixasNaEsteira.push(m);
    }
    this.caixasNaEsteira.forEach((m, i) => {
      const inicio = 0.15 * i;
      const u = faixa(this.t, inicio, inicio + 1.6);
      m.visible = i < n && u > 0 && u < 1;
      m.position.set(e.x1 - 0.1 - (e.x1 - e.x0 - 0.3) * suave(u), e.y + 0.08, e.z + (i % 2 ? 0.1 : -0.1));
    });
    this.cargas.forEach((c, i) => (c.visible = i < n && this.t < 0.15 * i + 0.3));
  }

  private desenhar(dt: number, outros: Robo[] = []) {
    const sDesenho = this.fase === "descarregando" || this.fechado ? this.acumulado.at(-1) ?? 0 : this.s;
    const p = pontoNaFaixa(this.percurso.pontos, this.pontosFaixa, sDesenho);
    const faixaX = p.x * M, faixaZ = p.y * M;
    let x = faixaX, z = faixaZ;
    if (this.fase === "coletando") {
      const r = this.cena.retangulos.get(this.percurso.paradas[this.proxima]!.container)!;
      const a = this.alvoDaPrateleira(r);
      x += (a.encostar.x - faixaX) * this.desvio;
      z += (a.encostar.z - faixaZ) * this.desvio;
      this.apontarBraco(a.dir);
    } else {
      this.extensao = 0;
    }
    if (this.fase === "reposicionando") {
      const u = suave(faixa(this.t, 0, T_REPOSICAO));
      x = this.inicioReposicao.x + (x - this.inicioReposicao.x) * u;
      z = this.inicioReposicao.z + (z - this.inicioReposicao.z) * u;
    }
    this.posicao.set(x, 0, z);
    this.grupo.position.copy(this.posicao);
    // gira para onde anda (menor giro), sem invadir o OBB de outro robô próximo
    if (this.fase !== "coletando") {
      const headingAntes = this.heading;
      let d = -p.direcao - this.heading;
      d = Math.atan2(Math.sin(d), Math.cos(d));
      const proxHeading = this.heading + d * (1 - Math.exp(-36 * dt));
      if (outros.length > 1 && this.fase !== "espera" && this.fase !== "concluido") {
        const demais = this.demaisCorpos(outros);
        const poseDepois: PoseRobo = { x: x / M, y: z / M, angulo: -proxHeading };
        const poseAntes: PoseRobo = { x: x / M, y: z / M, angulo: -headingAntes };
        if (estaLivre(poseDepois, demais, 5) || !estaLivre(poseAntes, demais, 0)) this.heading = proxHeading;
      } else {
        this.heading = proxHeading;
      }
    }
    this.grupo.rotation.y = this.heading;
    const alturaLocal = this.alturaCarro / ESCALA;
    this.carro.position.y = alturaLocal;
    const mastro = Math.max(1.2, alturaLocal + 0.25); // o mastro acompanha o carro até o nível mais alto
    this.mastro.scale.y = mastro;
    this.mastro.position.y = mastro / 2;
    if (this.fase === "reposicionando" && this.t === 0) this.rastro.limpar();
    if ((this.fase === "andando" && this.recuoAlvo === null) || this.fase === "coletando") this.rastro.anotar(x, z);
    this.braco.scale.x = Math.max(0.01, this.extensao);
    this.braco.position.x = 0;
  }

  private apontarBraco(dir: THREE.Vector3) {
    // o braço aponta (no mundo) para a estante; o corpo continua alinhado com a rua
    this.braco.rotation.y = Math.atan2(-dir.z, dir.x) - this.heading;
  }
}

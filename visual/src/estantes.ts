// Construção 3D das estantes por tipo de produto (PRATELEIRA, PALLET, ESCANINHO e vazia).
// Cada tipo reproduz sua estrutura industrial real usando InstancedMesh para manter poucos draw calls.
import * as THREE from "three";
import type { ContainerVitrine, Vitrine } from "./dados.ts";
import type { Aresta, Container, Grafo, No, TipoContainer } from "./canonico.ts";
import { corDeCalor } from "./modos.ts";

export type EstiloEstante = "prateleira" | "pallet" | "escaninho" | "vazia";
export type FonteCalor = "final" | "ingenuo";

export interface Retangulo { x: number; z: number; largura: number; profundidade: number } // metros; largura = eixo x

export interface InfoEstante {
  id: string;
  classe: string | null;
  penetracao: number;
  penetracaoIngenuo: number;
  skus: number;
  usadas: number;
  posicoes: number;
}

export interface ConfigEstante {
  altura: number;
  base: number;
  passo: number;
  bins: number;
  binSize: number;
  estilo: EstiloEstante;
}

export interface EstantesCena {
  mapaDeCalor(ligado: boolean, fonte?: FonteCalor): void;
  niveisDe(container: string): number;
  alturaDoNivel(container: string, nivel: number): number;
  pegarCaixa(container: string, nivel: number): number;
  esconderCaixa(instancia: number): void;
  mostrarCaixa(instancia: number): void;
  meshesInterativos: THREE.InstancedMesh[];
  inspecionar(mesh: THREE.Object3D, instanceId: number): InfoEstante | null;
  dispor(): void;
}

export const COR_ESTANTE = {
  montante: 0x1e5cb8,
  montantePallet: 0x174a99,
  longarina: 0xf0781e,
  prateleira: 0xcfa268,
  divisoria: 0xd6b078,
  protetor: 0xf5b800,
  palletMadeira: 0xd9ba8c,
  caixa: 0xb28b5a,
} as const;

export const ALTURA_ESTANTE = 4.2; // referência geral (pallet chega a 4,6 m, abaixo da parede de 5,4 m)

const M = 0.001;
const COMPARTIMENTOS_ESCANINHO = 6; // divisórias pequenas ao longo dos 2,7 m de largura

/** Mapeia a classe do produto na vitrine para o estilo visual da estante. */
export function estiloDaClasse(classe: string | null | undefined): EstiloEstante {
  const norm = classe?.trim().toUpperCase();
  if (norm === "PALLET") return "pallet";
  if (norm === "ESCANINHO") return "escaninho";
  if (norm === "PRATELEIRA") return "prateleira";
  return "vazia";
}

/** Calcula altura total, base do primeiro nível e espaçamento vertical conforme o estilo e capacidade. */
export function configDaEstante(v: ContainerVitrine | undefined, tipo: TipoContainer): ConfigEstante {
  const estilo = estiloDaClasse(v?.classe);
  const cap = v?.classe ? tipo.capacity[v.classe] : undefined;
  const bins = cap?.bins ?? (estilo === "pallet" ? 3 : 4);
  const binSize = cap?.binSize ?? (estilo === "pallet" ? 3 : estilo === "escaninho" ? 20 : 10);

  if (estilo === "pallet") {
    // Porta-pallets alto: nível 0 apoiado no piso de concreto, níveis superiores em longarinas altas
    const altura = 4.6;
    const base = 0.0;
    const passo = (altura - 0.15) / bins;
    return { altura, base, passo, bins, binSize, estilo };
  }
  if (estilo === "escaninho") {
    // Estante com divisórias pequenas (nichos): 4 andares compactos com teto de fechamento
    const altura = 3.6;
    const base = 0.26;
    const passo = (altura - base - 0.08) / bins;
    return { altura, base, passo, bins, binSize, estilo };
  }
  // Prateleira convencional (ou estante vazia): 4 níveis com piso de compensado e travessa superior
  const altura = 3.7;
  const base = 0.24;
  const passo = (altura - base - 0.12) / bins;
  return { altura, base, passo, bins, binSize, estilo };
}

/** Altura em metros do ponto de coleta (usada pelo braço do robô) para um dado nível. */
export function alturaDeColeta(cfg: ConfigEstante, nivel: number): number {
  const topo = cfg.base + nivel * cfg.passo;
  if (cfg.estilo === "pallet") return topo + 0.55;
  if (cfg.estilo === "escaninho") return topo + 0.22;
  return topo + 0.3;
}

/** Aleatório determinístico a partir de um texto (a cena é idêntica a cada abertura). */
function semente(texto: string): () => number {
  let h = 2166136261;
  for (const c of texto) h = Math.imul(h ^ c.charCodeAt(0), 16777619);
  return () => {
    h = Math.imul(h ^ (h >>> 15), 2246822507);
    h = Math.imul(h ^ (h >>> 13), 3266489909);
    return ((h ^= h >>> 16) >>> 0) / 4294967296;
  };
}

/** Direção (+1 ou -1 no eixo curto) voltada para o corredor de acesso do container. */
function sinalFrente(c: Container, r: Retangulo, arestas: Map<string, Aresta>, nos: Map<string, No>): 1 | -1 {
  const longoEmX = r.largura >= r.profundidade;
  const cx = r.x + r.largura / 2;
  const cz = r.z + r.profundidade / 2;
  const acesso = c.access[0]?.edge;
  const aresta = acesso ? arestas.get(acesso) : undefined;
  if (!aresta) return 1;
  const a = nos.get(aresta.from);
  const b = nos.get(aresta.to);
  if (!a || !b) return 1;
  const ax = a.x * M, az = a.y * M, bx = b.x * M, bz = b.y * M;
  const dx = bx - ax, dz = bz - az;
  const len2 = dx * dx + dz * dz;
  const t = len2 > 1e-6 ? Math.max(0, Math.min(1, ((cx - ax) * dx + (cz - az) * dz) / len2)) : 0.5;
  const px = ax + t * dx, pz = az + t * dz;
  const delta = longoEmX ? pz - cz : px - cx;
  return delta >= 0 ? 1 : -1;
}

interface Instancia {
  matriz: THREE.Matrix4;
  cor: number;
}

class Coletor {
  readonly itens: Instancia[] = [];
  private readonly pos = new THREE.Vector3();
  private readonly quat = new THREE.Quaternion();
  private readonly esc = new THREE.Vector3();
  private readonly eixoY = new THREE.Vector3(0, 1, 0);
  private readonly dir = new THREE.Vector3();

  get count(): number {
    return this.itens.length;
  }

  /** Caixa alinhada aos eixos. */
  caixa(px: number, py: number, pz: number, sx: number, sy: number, sz: number, cor: number): number {
    const matriz = new THREE.Matrix4().compose(
      this.pos.set(px, py, pz),
      this.quat.identity(),
      this.esc.set(sx, sy, sz),
    );
    this.itens.push({ matriz, cor });
    return this.itens.length - 1;
  }

  /** Barra reta ligando dois pontos 3D (usada nos contraventamentos diagonais laterais). */
  barra(x0: number, y0: number, z0: number, x1: number, y1: number, z1: number, espessura: number, cor: number): number {
    this.dir.set(x1 - x0, y1 - y0, z1 - z0);
    const comp = this.dir.length();
    if (comp < 1e-4) return -1;
    this.dir.divideScalar(comp);
    this.quat.setFromUnitVectors(this.eixoY, this.dir);
    const matriz = new THREE.Matrix4().compose(
      this.pos.set((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2),
      this.quat,
      this.esc.set(espessura, comp, espessura),
    );
    this.itens.push({ matriz, cor });
    return this.itens.length - 1;
  }

  construir(geo: THREE.BufferGeometry, mat: THREE.Material, scene: THREE.Scene): THREE.InstancedMesh | null {
    if (!this.itens.length) return null;
    const mesh = new THREE.InstancedMesh(geo, mat, this.itens.length);
    const c = new THREE.Color();
    for (let i = 0; i < this.itens.length; i++) {
      const it = this.itens[i]!;
      mesh.setMatrixAt(i, it.matriz);
      mesh.setColorAt(i, c.setHex(it.cor));
    }
    mesh.castShadow = mesh.receiveShadow = true;
    mesh.instanceMatrix.needsUpdate = true;
    if (mesh.instanceColor) mesh.instanceColor.needsUpdate = true;
    scene.add(mesh);
    return mesh;
  }
}

interface FaixaRack {
  info: InfoEstante;
  montantes: [number, number];
  longarinas: [number, number];
  pisos: [number, number];
  protetores: [number, number];
  caixas: [number, number];
}

export function criarEstantes(
  scene: THREE.Scene,
  layout: Grafo,
  vitrine: Vitrine,
  retangulos: Map<string, Retangulo>,
  tipos: Map<string, TipoContainer>,
): EstantesCena {
  const arestas = new Map(layout.edges.map((e) => [e.id, e]));
  const nos = new Map(layout.nodes.map((n) => [n.id, n]));

  const montantes = new Coletor();
  const longarinas = new Coletor();
  const pisos = new Coletor();
  const protetores = new Coletor();
  const pallets = new Coletor();
  const caixas = new Coletor();

  const faixas: FaixaRack[] = [];
  const configs = new Map<string, ConfigEstante>();
  const porNivel = new Map<string, number[]>();
  const corTmp = new THREE.Color();

  const registrarCaixa = (chave: string, indice: number) => {
    let lista = porNivel.get(chave);
    if (!lista) {
      lista = [];
      porNivel.set(chave, lista);
    }
    lista.push(indice);
  };

  for (const c of layout.containers) {
    const r = retangulos.get(c.id)!;
    const v = vitrine.containers[c.id];
    const tipo = tipos.get(c.type)!;
    const cfg = configDaEstante(v, tipo);
    configs.set(c.id, cfg);

    const iniM = montantes.count;
    const iniL = longarinas.count;
    const iniP = pisos.count;
    const iniPr = protetores.count;
    const iniCx = caixas.count;

    const longoEmX = r.largura >= r.profundidade;
    const [comp, curto] = longoEmX ? [r.largura, r.profundidade] : [r.profundidade, r.largura];
    const cx = r.x + r.largura / 2;
    const cz = r.z + r.profundidade / 2;
    const frente = sinalFrente(c, r, arestas, nos);
    const rnd = semente(c.id);

    // Helper para posicionar no sistema local da estante: u = ao longo do comprimento, v = ao longo da profundidade (+frente = corredor)
    const poeLocal = (
      col: Coletor,
      u: number,
      y: number,
      vCoord: number,
      su: number,
      sy: number,
      sv: number,
      cor: number,
    ) => {
      const px = longoEmX ? cx + u : cx + vCoord;
      const pz = longoEmX ? cz + vCoord : cz + u;
      const sx = longoEmX ? su : sv;
      const sz = longoEmX ? sv : su;
      return col.caixa(px, y, pz, sx, sy, sz, cor);
    };

    const barraLocal = (
      col: Coletor,
      u0: number,
      y0: number,
      v0: number,
      u1: number,
      y1: number,
      v1: number,
      esp: number,
      cor: number,
    ) => {
      const x0 = longoEmX ? cx + u0 : cx + v0;
      const z0 = longoEmX ? cz + v0 : cz + u0;
      const x1 = longoEmX ? cx + u1 : cx + v1;
      const z1 = longoEmX ? cz + v1 : cz + u1;
      return col.barra(x0, y0, z0, x1, y1, z1, esp, cor);
    };

    // 1) Montantes verticais + contraventamento lateral (treliça azul nas laterais estreitas)
    const corMontante = cfg.estilo === "pallet" ? COR_ESTANTE.montantePallet : COR_ESTANTE.montante;
    const espPoste = cfg.estilo === "pallet" ? 0.1 : 0.08;
    const uPoste = comp / 2 - espPoste / 2 - 0.01;
    const vPoste = curto / 2 - espPoste / 2 - 0.01;
    for (const su of [-1, 1]) {
      for (const sv of [-1, 1]) {
        poeLocal(montantes, su * uPoste, cfg.altura / 2, sv * vPoste, espPoste, cfg.altura, espPoste, corMontante);
      }
      // Treliça lateral em Z + travessas horizontais em cada extremidade da estante
      const u = su * uPoste;
      const segmentos = cfg.estilo === "pallet" ? 5 : 4;
      const yIni = 0.22;
      const yFim = cfg.altura - 0.14;
      const dy = (yFim - yIni) / segmentos;
      // Travessa inferior e superior
      barraLocal(montantes, u, yIni, -vPoste, u, yIni, vPoste, 0.036, corMontante);
      barraLocal(montantes, u, yFim, -vPoste, u, yFim, vPoste, 0.036, corMontante);
      for (let s = 0; s < segmentos; s++) {
        const y0 = yIni + s * dy;
        const y1 = y0 + dy;
        const vA = s % 2 === 0 ? -vPoste : vPoste;
        const vB = -vA;
        barraLocal(montantes, u, y0, vA, u, y1, vB, 0.032, corMontante);
        if (s > 0 && s < segmentos) {
          barraLocal(montantes, u, y0, -vPoste, u, y0, vPoste, 0.03, corMontante);
        }
      }
    }

    // 2) Estrutura específica por estilo de produto
    if (cfg.estilo === "pallet") {
      // Protetores amarelos de base nas colunas + barra protetora lateral (foto 4)
      for (const su of [-1, 1]) {
        for (const sv of [-1, 1]) {
          poeLocal(protetores, su * uPoste, 0.21, sv * vPoste, 0.16, 0.42, 0.16, COR_ESTANTE.protetor);
        }
        poeLocal(protetores, su * uPoste, 0.16, 0, 0.12, 0.16, curto - 0.06, COR_ESTANTE.protetor);
      }

      // Longarinas laranjas robustas nos níveis elevados (nível 0 apoia direto no piso, sem piso de madeira)
      const espLong = 0.075;
      const altLong = 0.14;
      for (let n = 1; n < cfg.bins; n++) {
        const topo = cfg.base + n * cfg.passo;
        for (const sv of [-1, 1]) {
          poeLocal(
            longarinas,
            0,
            topo - altLong / 2,
            sv * (curto / 2 - espLong / 2 - 0.01),
            comp - 0.04,
            altLong,
            espLong,
            COR_ESTANTE.longarina,
          );
        }
      }

      // Pallets de madeira + grandes cargas paletizadas (até 3 por nível)
      let restante = v?.usadas ?? 0;
      const slots = Math.min(3, Math.max(1, cfg.binSize));
      const larguraSlot = (comp - 0.26) / slots;
      for (let n = 0; n < cfg.bins; n++) {
        const topo = cfg.base + n * cfg.passo;
        const usadas = Math.max(0, Math.min(cfg.binSize, restante));
        restante -= cfg.binSize;
        const nPallets = Math.min(slots, Math.ceil((usadas / cfg.binSize) * slots));
        const chave = `${c.id}:${n}`;
        for (let j = 0; j < nPallets; j++) {
          const u = -(comp - 0.26) / 2 + larguraSlot * (j + 0.5);
          const largPal = larguraSlot * 0.88;
          const profPal = curto * 0.94;
          const altBasePal = 0.13;
          // Tampo superior do pallet de madeira
          poeLocal(pallets, u, topo + altBasePal - 0.02, 0, largPal, 0.04, profPal, COR_ESTANTE.palletMadeira);
          // 3 longarinas/tacos inferiores deixando os vãos visíveis do garfo da empilhadeira
          for (const du of [-0.42, 0, 0.42]) {
            poeLocal(pallets, u + du * largPal, topo + (altBasePal - 0.04) / 2, 0, 0.08, altBasePal - 0.04, profPal, COR_ESTANTE.palletMadeira);
          }

          // Grande volume paletizado (caixas empilhadas ou filme stretch claro como nas fotos 3 e 4)
          const largCarga = largPal * (0.9 + rnd() * 0.07);
          const profCarga = profPal * (0.86 + rnd() * 0.08);
          const altMax = cfg.passo - altBasePal - 0.24;
          const altCarga = Math.min(altMax, 0.82 + rnd() * 0.34);
          const embrulhado = rnd() < 0.42;
          const corCarga = embrulhado
            ? corTmp.setHSL(0.58, 0.08, 0.78 + rnd() * 0.08).getHex()
            : corTmp.setHSL(0.085 + rnd() * 0.025, 0.36 + rnd() * 0.12, 0.48 + rnd() * 0.12).getHex();
          const idx = poeLocal(
            caixas,
            u,
            topo + altBasePal + altCarga / 2,
            0,
            largCarga,
            altCarga,
            profCarga,
            corCarga,
          );
          registrarCaixa(chave, idx);
        }
      }
    } else if (cfg.estilo === "escaninho") {
      // Escaninho (foto 5): estrutura azul/laranja com vários compartimentos pequenos (nichos com divisórias de madeira)
      const espLong = 0.055;
      const altLong = 0.085;
      const yTopoCap = cfg.base + cfg.bins * cfg.passo;

      // Painel traseiro contínuo fechando o fundo dos escaninhos (lado oposto ao corredor)
      poeLocal(
        pisos,
        0,
        (cfg.base + yTopoCap) / 2,
        -frente * (curto / 2 - 0.03),
        comp - 0.14,
        yTopoCap - cfg.base,
        0.024,
        COR_ESTANTE.divisoria,
      );

      // Longarinas e tampo superior de fechamento do último andar de escaninhos
      for (const sv of [-1, 1]) {
        poeLocal(longarinas, 0, yTopoCap - altLong / 2, sv * (curto / 2 - espLong / 2 - 0.01), comp - 0.04, altLong, espLong, COR_ESTANTE.longarina);
      }
      poeLocal(pisos, 0, yTopoCap - 0.015, 0, comp - 0.14, 0.028, curto - 0.08, COR_ESTANTE.prateleira);

      const utilComp = comp - 0.18;
      const largNicho = utilComp / COMPARTIMENTOS_ESCANINHO;
      let restante = v?.usadas ?? 0;

      for (let n = 0; n < cfg.bins; n++) {
        const topo = cfg.base + n * cfg.passo;
        // Longarinas laranjas do nível
        for (const sv of [-1, 1]) {
          poeLocal(longarinas, 0, topo - altLong / 2, sv * (curto / 2 - espLong / 2 - 0.01), comp - 0.04, altLong, espLong, COR_ESTANTE.longarina);
        }
        // Piso de madeira do nível
        poeLocal(pisos, 0, topo - 0.014, 0, comp - 0.14, 0.028, curto - 0.08, COR_ESTANTE.prateleira);

        // Borda frontal baixa dos escaninhos voltada para o corredor (como na foto 5)
        poeLocal(
          pisos,
          0,
          topo + 0.075,
          frente * (curto / 2 - 0.04),
          utilComp,
          0.15,
          0.022,
          COR_ESTANTE.divisoria,
        );

        // Divisórias verticais criando 6 compartimentos pequenos bem definidos em cada nível
        const altDiv = cfg.passo - altLong - 0.03;
        for (let k = 0; k <= COMPARTIMENTOS_ESCANINHO; k++) {
          const uDiv = -utilComp / 2 + k * largNicho;
          poeLocal(
            pisos,
            uDiv,
            topo + altDiv / 2,
            0,
            0.026,
            altDiv,
            curto - 0.09,
            COR_ESTANTE.divisoria,
          );
        }

        // Pequenas caixas/itens dentro dos compartimentos individuais
        const usadas = Math.max(0, Math.min(cfg.binSize, restante));
        restante -= cfg.binSize;
        const nItens = Math.min(COMPARTIMENTOS_ESCANINHO, Math.ceil((usadas / cfg.binSize) * COMPARTIMENTOS_ESCANINHO));
        const chave = `${c.id}:${n}`;
        for (let j = 0; j < nItens; j++) {
          const u = -utilComp / 2 + largNicho * (j + 0.5);
          const largItem = largNicho * (0.64 + rnd() * 0.16);
          const profItem = curto * (0.56 + rnd() * 0.16);
          const altItem = Math.min(altDiv - 0.14, 0.2 + rnd() * 0.22);
          const corItem = corTmp.setHSL(0.09 + rnd() * 0.035, 0.34 + rnd() * 0.16, 0.52 + rnd() * 0.16).getHex();
          const idx = poeLocal(
            caixas,
            u,
            topo + altItem / 2,
            frente * 0.04,
            largItem,
            altItem,
            profItem,
            corItem,
          );
          registrarCaixa(chave, idx);
        }
      }
    } else {
      // Prateleira (fotos 1 e 2) ou estante vazia: longarinas laranjas + pisos de compensado + travessa superior
      const espLong = 0.055;
      const altLong = 0.095;
      // Travessas laranjas de topo (como na foto 1)
      for (const sv of [-1, 1]) {
        poeLocal(longarinas, 0, cfg.altura - 0.07, sv * (curto / 2 - espLong / 2 - 0.01), comp - 0.04, altLong, espLong, COR_ESTANTE.longarina);
      }

      const chunk = Math.ceil(cfg.binSize / 4);
      const casas = Math.max(1, Math.ceil(cfg.binSize / chunk));
      let restante = v?.usadas ?? 0;

      for (let n = 0; n < cfg.bins; n++) {
        const topo = cfg.base + n * cfg.passo;
        for (const sv of [-1, 1]) {
          poeLocal(longarinas, 0, topo - altLong / 2, sv * (curto / 2 - espLong / 2 - 0.01), comp - 0.04, altLong, espLong, COR_ESTANTE.longarina);
        }
        // Piso de madeira compensada apoiado nas longarinas
        poeLocal(pisos, 0, topo - 0.016, 0, comp - 0.12, 0.032, curto - 0.1, COR_ESTANTE.prateleira);

        if (cfg.estilo === "vazia") continue;
        const usadas = Math.max(0, Math.min(cfg.binSize, restante));
        restante -= cfg.binSize;
        const nCx = Math.ceil(usadas / chunk);
        const chave = `${c.id}:${n}`;
        for (let j = 0; j < Math.min(nCx, 4); j++) {
          const larg = ((comp - 0.2) / casas) * (0.76 + rnd() * 0.16);
          const prof = curto * (0.62 + rnd() * 0.2);
          const alto = Math.min(cfg.passo - 0.2, 0.32 + rnd() * 0.34);
          const u = -(comp - 0.2) / 2 + ((comp - 0.2) / casas) * (j + 0.5);
          const corCx = corTmp.setHSL(0.085 + rnd() * 0.03, 0.36 + rnd() * 0.14, 0.44 + rnd() * 0.14).getHex();
          const idx = poeLocal(caixas, u, topo + alto / 2, 0, larg, alto, prof, corCx);
          registrarCaixa(chave, idx);
        }
      }
    }

    const vIng = vitrine.containers_ingenuo?.[c.id];
    faixas.push({
      info: {
        id: c.id,
        classe: v?.classe ?? null,
        penetracao: v?.penetracao ?? 0,
        penetracaoIngenuo: vIng?.penetracao ?? 0,
        skus: v?.skus.length ?? 0,
        usadas: v?.usadas ?? 0,
        posicoes: v?.posicoes ?? 0,
      },
      montantes: [iniM, montantes.count],
      longarinas: [iniL, longarinas.count],
      pisos: [iniP, pisos.count],
      protetores: [iniPr, protetores.count],
      caixas: [iniCx, caixas.count],
    });
  }

  const geoCaixa = new THREE.BoxGeometry(1, 1, 1);
  const mats: THREE.Material[] = [
    new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.42, metalness: 0.32 }),
    new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.42, metalness: 0.26 }),
    new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.85, metalness: 0.02 }),
    new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.45, metalness: 0.25 }),
    new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.9, metalness: 0.02 }),
    new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.82, metalness: 0.04 }),
  ];
  const meshMontantes = montantes.construir(geoCaixa, mats[0]!, scene);
  const meshLongarinas = longarinas.construir(geoCaixa, mats[1]!, scene);
  const meshPisos = pisos.construir(geoCaixa, mats[2]!, scene);
  const meshProtetores = protetores.construir(geoCaixa, mats[3]!, scene);
  const meshPallets = pallets.construir(geoCaixa, mats[4]!, scene);
  const meshCaixas = caixas.construir(geoCaixa, mats[5]!, scene);

  const lookup = new Map<THREE.Object3D, Int16Array>();
  const registrarLookup = (
    mesh: THREE.InstancedMesh | null,
    seletor: (f: FaixaRack) => [number, number],
  ) => {
    if (!mesh) return;
    const arr = new Int16Array(mesh.count).fill(-1);
    faixas.forEach((f, idxRack) => {
      const [a, b] = seletor(f);
      for (let i = a; i < b; i++) arr[i] = idxRack;
    });
    lookup.set(mesh, arr);
  };
  registrarLookup(meshMontantes, (f) => f.montantes);
  registrarLookup(meshLongarinas, (f) => f.longarinas);
  registrarLookup(meshPisos, (f) => f.pisos);
  registrarLookup(meshProtetores, (f) => f.protetores);
  registrarLookup(meshCaixas, (f) => f.caixas);

  const meshesInterativos = [meshMontantes, meshLongarinas, meshPisos, meshProtetores, meshCaixas]
    .filter((m): m is THREE.InstancedMesh => m !== null);

  const temIngenuo = Boolean(vitrine.containers_ingenuo);
  const pintar = (calor: boolean, fonte: FonteCalor = "final") => {
    const maximo = Math.max(
      1,
      ...faixas.map((f) => Math.max(f.info.penetracao, temIngenuo ? f.info.penetracaoIngenuo : 0)),
    );
    const usarIngenuo = fonte === "ingenuo" && temIngenuo;
    const cor = new THREE.Color();
    const aplicar = (mesh: THREE.InstancedMesh | null, col: Coletor, faixa: [number, number], quente: [number, number, number] | null) => {
      if (!mesh) return;
      for (let i = faixa[0]; i < faixa[1]; i++) {
        if (calor) {
          if (quente) cor.setRGB(...quente, THREE.SRGBColorSpace);
          else cor.setHex(0xd3d7da);
        } else {
          cor.setHex(col.itens[i]!.cor);
        }
        mesh.setColorAt(i, cor);
      }
    };
    for (const f of faixas) {
      const pen = usarIngenuo ? f.info.penetracaoIngenuo : f.info.penetracao;
      const quente = pen > 0 ? corDeCalor(Math.sqrt(pen / maximo)) : null;
      aplicar(meshMontantes, montantes, f.montantes, quente);
      aplicar(meshLongarinas, longarinas, f.longarinas, quente);
      aplicar(meshPisos, pisos, f.pisos, quente);
      aplicar(meshProtetores, protetores, f.protetores, quente);
    }
    for (const m of [meshMontantes, meshLongarinas, meshPisos, meshProtetores]) {
      if (m?.instanceColor) m.instanceColor.needsUpdate = true;
    }
  };

  const zero = new THREE.Matrix4().makeScale(0, 0, 0);
  const escondidas = new Set<number>();

  return {
    mapaDeCalor: pintar,
    meshesInterativos,
    inspecionar(mesh: THREE.Object3D, instanceId: number): InfoEstante | null {
      const arr = lookup.get(mesh);
      if (!arr || instanceId < 0 || instanceId >= arr.length) return null;
      const idx = arr[instanceId]!;
      return idx >= 0 ? faixas[idx]!.info : null;
    },
    dispor() {
      for (const m of [meshMontantes, meshLongarinas, meshPisos, meshProtetores, meshPallets, meshCaixas]) {
        if (m) scene.remove(m);
      }
      geoCaixa.dispose();
      for (const mat of mats) mat.dispose();
    },
    niveisDe: (id: string) => configs.get(id)?.bins ?? 4,
    alturaDoNivel: (id: string, nivel: number) => {
      const cfg = configs.get(id);
      return cfg ? alturaDeColeta(cfg, nivel) : 0.3 + nivel * 0.9 + 0.3;
    },
    pegarCaixa(id: string, nivel: number) {
      const lista = porNivel.get(`${id}:${nivel}`);
      if (!lista) return -1;
      for (let i = 0; i < lista.length; i++) {
        const inst = lista[i]!;
        if (!escondidas.has(inst)) return inst;
      }
      return -1;
    },
    esconderCaixa(i: number) {
      if (!meshCaixas) return;
      escondidas.add(i);
      meshCaixas.setMatrixAt(i, zero);
      meshCaixas.instanceMatrix.needsUpdate = true;
    },
    mostrarCaixa(i: number) {
      if (!meshCaixas || !caixas.itens[i]) return;
      escondidas.delete(i);
      meshCaixas.setMatrixAt(i, caixas.itens[i]!.matriz);
      meshCaixas.instanceMatrix.needsUpdate = true;
    },
  };
}

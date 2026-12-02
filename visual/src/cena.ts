// A cena 3D do galpão: piso, faixas, estantes, caixas, estação de descarga e iluminação PBR.
// Tudo em metros; o y do layout vira z.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import { RoomEnvironment } from "three/addons/environments/RoomEnvironment.js";
import type { Vitrine } from "./dados.ts";
import { ALTURA_PAREDE, criarAmbiente } from "./ambiente.ts";
import { enquadrar, giroDosDedos, limitarAltura, limitesDeZoom, posicaoDoVoo, type V3 } from "./camera.ts";
import { ALTURA_ESTANTE, COR_ESTANTE, criarEstantes, type FonteCalor, type InfoEstante, type Retangulo } from "./estantes.ts";
import type { Container, Grafo, TipoContainer } from "./canonico.ts";
import { mesclarPorMaterial } from "./mesclar.ts";
import type { Perfil } from "./qualidade.ts";

export { ALTURA_ESTANTE, type FonteCalor, type InfoEstante, type Retangulo };
const M = 0.001;

export const COR = {
  piso: 0xd4d9de,
  faixa: 0xf2c200,
  montante: COR_ESTANTE.montante,
  longarina: COR_ESTANTE.longarina,
  prateleira: COR_ESTANTE.prateleira,
  caixa: COR_ESTANTE.caixa,
};

export function retanguloDe(c: Container, tipo: TipoContainer): Retangulo {
  const [lx, lz] = c.rotation % 180 ? [tipo.depthMm, tipo.lengthMm] : [tipo.lengthMm, tipo.depthMm];
  return { x: c.x * M, z: c.y * M, largura: lx * M, profundidade: lz * M };
}

export interface Caixa { instancia: number; container: string; nivel: number }

export interface Cena {
  renderizar(): void;
  redimensionar(): void;
  atualizarControles(): void;
  scene: THREE.Scene;
  retangulos: Map<string, Retangulo>;
  alturaDoNivel(container: string, nivel: number): number;
  niveisDe(container: string): number;
  /** Uma caixa do nível (ou -1) e a posição dela, para o robô pegar. */
  pegarCaixa(container: string, nivel: number): number;
  esconderCaixa(instancia: number): void;
  mostrarCaixa(instancia: number): void;
  esteira: { x0: number; x1: number; z: number; y: number };
  camera: THREE.PerspectiveCamera;
  controles: OrbitControls;
  /** Mapa de calor: colore as estantes pela penetração dos SKUs (ou volta às cores normais). */
  mapaDeCalor(ligado: boolean, fonte?: FonteCalor): void;
  /** Clique em uma estante: devolve os detalhes por raycasting (ou null se clicou fora). */
  aoSelecionarEstante(cb: ((info: InfoEstante | null) => void) | null): void;
  /** Voo de introdução: começa longe e alto e pousa na vista inicial; devolve a função que avança `dt` segundos. */
  iniciarVoo(duracaoS: number): (dt: number) => boolean;
  /** Volta a câmera para a vista inicial enquadrando o galpão e as docas. */
  resetarCamera(): void;
  /** Limita a altura da câmera (nunca atravessa o piso); chamar a cada quadro. */
  limitarCamera(): void;
  /** Perfil de qualidade em vigor. */
  readonly perfil: Perfil;
  /** Troca o perfil sem recriar a cena (o antialias é a exceção: só vale na criação do contexto). */
  aplicarPerfil(p: Perfil): void;
  /** Docas, pátio, carretas e árvores: montados depois da primeira pintura, em outro chunk. */
  carregarExterno(): Promise<void>;
  /** Contadores do renderizador (draw calls, triângulos...) para o painel `?perf=1`. */
  info(): { chamadas: number; triangulos: number; geometrias: number; texturas: number };
  /** Libera listeners, recursos GPU e canvas para troca de cenário ou encerramento. */
  dispor(): void;
}

export function criarCena(pai: HTMLElement, layout: Grafo, vitrine: Vitrine, perfilInicial: Perfil): Cena {
  let perfil = perfilInicial;
  const renderer = new THREE.WebGLRenderer({ antialias: perfil.antialias, powerPreference: "high-performance" });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, perfil.pixelRatioMax));
  renderer.shadowMap.enabled = perfil.sombra;
  renderer.shadowMap.autoUpdate = false; // atualizado em `renderizar`, de `perfil.sombraACada` em `perfil.sombraACada` quadros
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  renderer.toneMapping = THREE.ACESFilmicToneMapping;
  renderer.toneMappingExposure = 1.06;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  pai.appendChild(renderer.domElement);

  const scene = new THREE.Scene();
  const camera = new THREE.PerspectiveCamera(42, 1, 0.5, 500);

  // Reflexos sutis de ambiente (PBR) sem assets externos; gerados só se o perfil os usa (e uma única vez)
  let envTex: THREE.Texture | null = null;
  const obterEnv = () => {
    if (!envTex) {
      const pmrem = new THREE.PMREMGenerator(renderer);
      envTex = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
      pmrem.dispose();
    }
    return envTex;
  };
  scene.environmentIntensity = 0.42;

  const tipos = new Map(layout.containerTypes.map((t) => [t.id, t]));
  const retangulos = new Map<string, Retangulo>();
  for (const c of layout.containers) retangulos.set(c.id, retanguloDe(c, tipos.get(c.type)!));
  const xs = layout.nodes.map((n) => n.x * M);
  const zs = layout.nodes.map((n) => n.y * M);
  const maxX = Math.max(...xs, ...[...retangulos.values()].map((r) => r.x + r.largura));
  const maxZ = Math.max(...zs);
  const centro = new THREE.Vector3(maxX / 2, 0, maxZ / 2);

  // Iluminação arquitetônica: hemisférica fria/quente + sol com sombra 2048px bem ajustada + preenchimento suave
  const hemisferio = new THREE.HemisphereLight(0xe8f4ff, 0x8d9aa6, 0.95);
  scene.add(hemisferio);

  const sol = new THREE.DirectionalLight(0xfff5e4, 2.15);
  sol.position.set(centro.x - 24, 58, centro.z - 28);
  sol.target.position.set(centro.x - 6, 0, centro.z);
  sol.castShadow = perfil.sombra;
  sol.shadow.mapSize.set(perfil.sombraMapa || 1024, perfil.sombraMapa || 1024); // 2048 é nítido com o frustum ajustado
  const metadeX = Math.max(maxX, maxZ) * 0.92;
  const metadeZ = Math.max(maxX, maxZ) * 0.72;
  Object.assign(sol.shadow.camera, { left: -metadeX, right: metadeX, top: metadeZ, bottom: -metadeZ, near: 10, far: 150 });
  sol.shadow.bias = -0.0003;
  sol.shadow.normalBias = 0.03;
  sol.shadow.radius = 2.5;
  scene.add(sol, sol.target);

  const preenchimento = new THREE.DirectionalLight(0xcbe4ff, 0.45);
  preenchimento.position.set(centro.x + 35, 32, centro.z + 30);
  scene.add(preenchimento);

  // Entorno: céu, grama, concreto industrial, paredes de vidro e docas externas
  const predio = { xMin: -6.5, xMax: maxX + 3, zMin: -3, zMax: maxZ + 2.5 };
  criarAmbiente(scene, predio);

  faixas(scene, layout);
  const estacao = estacaoDeDescarga(scene, layout);
  // Tudo o que existe até aqui é estático e não essencial para a sombra: funde por material (poucos draw calls)
  mesclarPorMaterial(scene);
  const naoEssenciais = new Set<THREE.Object3D>();
  const marcarNaoEssenciais = (raiz: THREE.Object3D) =>
    raiz.traverse((o) => {
      if (o instanceof THREE.Mesh && o.castShadow) naoEssenciais.add(o);
    });
  marcarNaoEssenciais(scene);
  const caixas = criarEstantes(scene, layout, vitrine, retangulos, tipos);
  const sombrasFalsas = criarSombrasFalsas(scene, retangulos);

  // Câmera 3/4 de noroeste enquadrando o galpão inteiro + as docas e carretas externas
  const caixa = { min: [predio.xMin - 14, 0, predio.zMin - 2] as V3, max: [predio.xMax, ALTURA_PAREDE, predio.zMax + 1] as V3 };
  const AZIMUTE = 38, ELEVACAO = 35;
  const controles = new OrbitControls(camera, renderer.domElement);
  let inicial = enquadrar(caixa, AZIMUTE, ELEVACAO, camera.fov, 16 / 9);
  const aplicarVistaInicial = () => {
    inicial = enquadrar(caixa, AZIMUTE, ELEVACAO, camera.fov, camera.aspect, 0.93);
    camera.position.set(...inicial.posicao);
    controles.target.set(...inicial.alvo);
    const d = camera.position.distanceTo(controles.target);
    const { min, max } = limitesDeZoom(d);
    controles.minDistance = min;
    controles.maxDistance = max;
    controles.update();
  };
  controles.enableDamping = true;
  controles.dampingFactor = 0.08;
  controles.zoomSpeed = 2.0;
  controles.maxPolarAngle = Math.PI / 2 - 0.12;

  // Toque: 1 dedo arrasta (anda com a câmera); 2 dedos: pinça dá zoom (o do OrbitControls) e
  // girar os dedos em sentidos opostos orbita a câmera em volta do alvo.
  controles.screenSpacePanning = false; // arrastar anda sobre o piso: não sobe nem desce a câmera, então o ângulo não muda
  controles.touches = { ONE: THREE.TOUCH.PAN, TWO: THREE.TOUCH.DOLLY_PAN };
  const dedos = new Map<number, [number, number]>();
  const el = renderer.domElement;
  const par = (): [[number, number], [number, number]] | null => {
    const [a, b] = [...dedos.values()];
    return a && b && dedos.size === 2 ? [a, b] : null;
  };
  const eixoY = new THREE.Vector3(0, 1, 0);
  const raycaster = new THREE.Raycaster();
  const ndc = new THREE.Vector2();
  let cliqueInicio: { x: number; y: number } | null = null;
  let onSelecionar: ((info: InfoEstante | null) => void) | null = null;

  const onPointerDown = (e: PointerEvent) => {
    if (e.pointerType === "touch") dedos.set(e.pointerId, [e.clientX, e.clientY]);
    cliqueInicio = e.button === 0 ? { x: e.clientX, y: e.clientY } : null;
  };
  const onPointerMove = (e: PointerEvent) => {
    if (e.pointerType !== "touch" || !dedos.has(e.pointerId)) return;
    const antes = par();
    dedos.set(e.pointerId, [e.clientX, e.clientY]);
    const agora = par();
    if (!antes || !agora) return;
    const giro = giroDosDedos(antes, agora);
    camera.position.sub(controles.target).applyAxisAngle(eixoY, giro).add(controles.target);
  };
  const soltar = (e: PointerEvent) => {
    dedos.delete(e.pointerId);
    if (e.type === "pointerup" && cliqueInicio && onSelecionar && Math.hypot(e.clientX - cliqueInicio.x, e.clientY - cliqueInicio.y) <= 5) {
      const rect = el.getBoundingClientRect();
      if (rect.width > 0 && rect.height > 0) {
        ndc.set(((e.clientX - rect.left) / rect.width) * 2 - 1, -((e.clientY - rect.top) / rect.height) * 2 + 1);
        raycaster.setFromCamera(ndc, camera);
        const hits = raycaster.intersectObjects(caixas.meshesInterativos, false);
        const primeiro = hits.find((h) => h.instanceId !== undefined);
        const info = primeiro ? caixas.inspecionar(primeiro.object, primeiro.instanceId!) : null;
        onSelecionar(info);
      }
    }
    cliqueInicio = null;
  };
  el.addEventListener("pointerdown", onPointerDown);
  el.addEventListener("pointermove", onPointerMove);
  el.addEventListener("pointerup", soltar);
  el.addEventListener("pointercancel", soltar);

  const redimensionar = () => {
    const w = pai.clientWidth || window.innerWidth;
    const h = pai.clientHeight || window.innerHeight;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, perfil.pixelRatioMax));
    renderer.setSize(w, h);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
  };
  const onResize = () => {
    redimensionar();
    controles.minDistance = limitesDeZoom(camera.position.distanceTo(controles.target)).min;
  };
  redimensionar();
  aplicarVistaInicial();
  window.addEventListener("resize", onResize);

  let quadros = 0;
  let disposto = false;
  const gastarMateriais = (f: (m: THREE.Material) => void) =>
    scene.traverse((o) => {
      const mat = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
      if (mat) for (const m of Array.isArray(mat) ? mat : [mat]) f(m);
    });

  function aplicarPerfil(p: Perfil) {
    const mudouSombra = p.sombra !== perfil.sombra;
    const mudouReflexo = p.reflexos !== perfil.reflexos;
    perfil = p;
    renderer.shadowMap.enabled = p.sombra;
    sol.castShadow = p.sombra;
    if (p.sombra && sol.shadow.mapSize.x !== p.sombraMapa) {
      sol.shadow.mapSize.set(p.sombraMapa, p.sombraMapa);
      sol.shadow.map?.dispose();
      sol.shadow.map = null;
    }
    renderer.shadowMap.needsUpdate = true;
    for (const o of naoEssenciais) o.castShadow = p.sombra && !p.sombraSoEssencial;
    sombrasFalsas.visible = !p.sombra;
    scene.environment = p.reflexos ? obterEnv() : null;
    hemisferio.intensity = p.reflexos ? 0.95 : 1.35;
    gastarMateriais((m) => {
      const mapa = (m as THREE.MeshStandardMaterial).map;
      if (mapa) mapa.anisotropy = Math.min(mapa.anisotropy, p.anisotropia);
      if (mudouSombra || mudouReflexo) m.needsUpdate = true; // recompila os programas
    });
    const raizCss = document.documentElement;
    raizCss.style.setProperty("--blur-px", `${p.blurPx}px`);
    raizCss.classList.toggle("sem-blur", p.blurPx === 0);
    redimensionar();
  }
  aplicarPerfil(perfil);

  return {
    renderizar: () => {
      if (perfil.sombra && quadros++ % perfil.sombraACada === 0) renderer.shadowMap.needsUpdate = true;
      renderer.render(scene, camera);
    },
    get perfil() {
      return perfil;
    },
    aplicarPerfil,
    async carregarExterno() {
      const { criarDocasEExterno } = await import("./docas.ts");
      if (disposto) return;
      criarDocasEExterno(scene, predio);
      const docas = scene.getObjectByName("docas-externo")!;
      mesclarPorMaterial(docas);
      marcarNaoEssenciais(docas);
      aplicarPerfil(perfil);
    },
    info: () => ({
      chamadas: renderer.info.render.calls,
      triangulos: renderer.info.render.triangles,
      geometrias: renderer.info.memory.geometries,
      texturas: renderer.info.memory.textures,
    }),
    redimensionar,
    atualizarControles: () => controles.update(),
    scene,
    retangulos,
    esteira: estacao,
    camera,
    controles,
    mapaDeCalor: caixas.mapaDeCalor,
    niveisDe: caixas.niveisDe,
    alturaDoNivel: caixas.alturaDoNivel,
    pegarCaixa: caixas.pegarCaixa,
    esconderCaixa: caixas.esconderCaixa,
    mostrarCaixa: caixas.mostrarCaixa,
    aoSelecionarEstante(cb) {
      onSelecionar = cb;
    },
    dispor() {
      disposto = true;
      window.removeEventListener("resize", onResize);
      el.removeEventListener("pointerdown", onPointerDown);
      el.removeEventListener("pointermove", onPointerMove);
      el.removeEventListener("pointerup", soltar);
      el.removeEventListener("pointercancel", soltar);
      controles.dispose();
      caixas.dispor();
      scene.traverse((o) => {
        const mesh = o as THREE.Mesh;
        mesh.geometry?.dispose?.();
        const mat = mesh.material;
        if (Array.isArray(mat)) mat.forEach((m) => m.dispose());
        else mat?.dispose?.();
      });
      envTex?.dispose();
      sol.shadow.map?.dispose();
      renderer.dispose();
      el.remove();
    },
    resetarCamera: aplicarVistaInicial,
    iniciarVoo(duracaoS: number) {
      const para = inicial.posicao;
      const de: V3 = [para[0] - 65, para[1] + 50, para[2] - 55];
      let t = 0;
      camera.position.set(...de);
      controles.target.set(...inicial.alvo);
      return (dt: number) => {
        t += dt;
        const u = Math.min(1, t / duracaoS);
        camera.position.set(...posicaoDoVoo(u, de, para));
        controles.update();
        return u >= 1;
      };
    },
    limitarCamera() {
      camera.position.y = limitarAltura(camera.position.y);
    },
  };
}

/** Sombra falsa (perfil sem sombra projetada): um retângulo escuro e translúcido sob cada estante. */
function criarSombrasFalsas(scene: THREE.Scene, retangulos: Map<string, Retangulo>) {
  const geo = new THREE.PlaneGeometry(1, 1);
  geo.rotateX(-Math.PI / 2);
  const inst = new THREE.InstancedMesh(
    geo,
    new THREE.MeshBasicMaterial({ color: 0x1b2430, transparent: true, opacity: 0.2, depthWrite: false }),
    retangulos.size,
  );
  const m = new THREE.Matrix4();
  const pos = new THREE.Vector3();
  const quat = new THREE.Quaternion();
  const esc = new THREE.Vector3();
  let i = 0;
  for (const r of retangulos.values()) {
    m.compose(pos.set(r.x + r.largura / 2, 0.03, r.z + r.profundidade / 2), quat, esc.set(r.largura + 0.7, 1, r.profundidade + 0.7));
    inst.setMatrixAt(i++, m);
  }
  inst.instanceMatrix.needsUpdate = true;
  inst.renderOrder = 1;
  inst.visible = false;
  scene.add(inst);
  return inst;
}

/** Faixas amarelas nas bordas das ruas (3 m livres) e dos corredores — todas em 1 único InstancedMesh. */
function faixas(scene: THREE.Scene, layout: Grafo) {
  const nos = new Map(layout.nodes.map((n) => [n.id, n]));
  const fora = 1.5 - 0.06; // meia rua menos meia faixa
  const retas: [number, number, number, number][] = []; // [x, z, sx, sz]

  for (const e of layout.edges) {
    const a = nos.get(e.from)!, b = nos.get(e.to)!;
    const x0 = Math.min(a.x, b.x) * M, x1 = Math.max(a.x, b.x) * M, z0 = Math.min(a.y, b.y) * M, z1 = Math.max(a.y, b.y) * M;
    if (a.x === b.x) {
      const ini = z0 + 1.5, fim = z1 - 1.5;
      if (fim > ini) for (const lado of [-1, 1]) retas.push([x0 + lado * fora, (ini + fim) / 2, 0.12, fim - ini]);
    } else {
      for (const lado of [-1, 1]) retas.push([(x0 + x1) / 2, z0 + lado * fora, x1 - x0, 0.12]);
    }
  }

  if (retas.length) {
    const geo = new THREE.PlaneGeometry(1, 1);
    geo.rotateX(-Math.PI / 2);
    const mat = new THREE.MeshStandardMaterial({ color: COR.faixa, roughness: 0.72 });
    const inst = new THREE.InstancedMesh(geo, mat, retas.length);
    const m = new THREE.Matrix4();
    const pos = new THREE.Vector3();
    const quat = new THREE.Quaternion();
    const esc = new THREE.Vector3();
    retas.forEach(([x, z, sx, sz], i) => {
      m.compose(pos.set(x, 0.012, z), quat, esc.set(sx, 1, sz));
      inst.setMatrixAt(i, m);
    });
    inst.receiveShadow = true;
    inst.instanceMatrix.needsUpdate = true;
    scene.add(inst);
  }

  // Plataforma verde de entrada/saída
  const inicio = nos.get(layout.route.entry)!;
  const pad = new THREE.Mesh(
    new THREE.PlaneGeometry(1.75, 1.75),
    new THREE.MeshStandardMaterial({ color: 0x269956, roughness: 0.65 }),
  );
  pad.rotation.x = -Math.PI / 2;
  pad.position.set(inicio.x * M, 0.016, inicio.y * M);
  pad.receiveShadow = true;
  scene.add(pad);
}

/** Estação de descarga: esteira de rolos com guias amarelas, pés metálicos e pórtico leitor junto à doca 01. */
function estacaoDeDescarga(scene: THREE.Scene, layout: Grafo) {
  const no = layout.nodes.find((n) => n.id === layout.route.entry)!;
  const x1 = no.x * M - 1.1, x0 = x1 - 4.5, z = no.y * M - 0.5, y = 0.55;
  const comp = x1 - x0;
  const cx = (x0 + x1) / 2;

  const esteira = new THREE.Mesh(
    new THREE.BoxGeometry(comp, 0.12, 1.3),
    new THREE.MeshStandardMaterial({ color: 0x4b5563, roughness: 0.5, metalness: 0.35 }),
  );
  esteira.position.set(cx, y - 0.06, z);
  esteira.castShadow = esteira.receiveShadow = true;
  scene.add(esteira);

  // Guias amarelas laterais
  const guia = new THREE.MeshStandardMaterial({ color: COR.faixa, roughness: 0.45 });
  for (const dz of [-0.68, 0.68]) {
    const g = new THREE.Mesh(new THREE.BoxGeometry(comp, 0.2, 0.06), guia);
    g.position.set(cx, y + 0.04, z + dz);
    g.castShadow = true;
    scene.add(g);
  }

  // Rolos metálicos instanciados ao longo da esteira
  const nRolos = 18;
  const geoRolo = new THREE.CylinderGeometry(0.04, 0.04, 1.06, 10);
  geoRolo.rotateX(Math.PI / 2);
  const rolos = new THREE.InstancedMesh(
    geoRolo,
    new THREE.MeshStandardMaterial({ color: 0xb8c2cc, roughness: 0.3, metalness: 0.65 }),
    nRolos,
  );
  const m = new THREE.Matrix4();
  for (let i = 0; i < nRolos; i++) {
    const rx = x0 + 0.18 + ((comp - 0.36) * i) / (nRolos - 1);
    rolos.setMatrixAt(i, m.makeTranslation(rx, y + 0.015, z));
  }
  rolos.instanceMatrix.needsUpdate = true;
  scene.add(rolos);

  // Pés de suporte
  const perna = new THREE.BoxGeometry(0.1, y - 0.12, 0.1);
  const matPerna = new THREE.MeshStandardMaterial({ color: 0x1e5cb8, roughness: 0.45, metalness: 0.3 });
  for (const px of [x0 + 0.2, cx, x1 - 0.2])
    for (const dz of [-0.58, 0.58]) {
      const p = new THREE.Mesh(perna, matPerna);
      p.position.set(px, (y - 0.12) / 2, z + dz);
      p.castShadow = true;
      scene.add(p);
    }

  // Pórtico leitor/scanner no fim da esteira (antes de sair para a carreta na doca 01)
  const matPortico = new THREE.MeshStandardMaterial({ color: 0x263547, roughness: 0.4, metalness: 0.45 });
  const xPortico = x0 + 0.55;
  for (const dz of [-0.74, 0.74]) {
    const col = new THREE.Mesh(new THREE.BoxGeometry(0.12, 1.55, 0.12), matPortico);
    col.position.set(xPortico, 0.775, z + dz);
    col.castShadow = true;
    scene.add(col);
  }
  const topoPortico = new THREE.Mesh(new THREE.BoxGeometry(0.2, 0.16, 1.62), matPortico);
  topoPortico.position.set(xPortico, 1.55, z);
  topoPortico.castShadow = true;
  scene.add(topoPortico);
  const ledScanner = new THREE.Mesh(
    new THREE.BoxGeometry(0.08, 0.04, 1.1),
    new THREE.MeshStandardMaterial({ color: 0x34d399, emissive: 0x10b981, emissiveIntensity: 2.0 }),
  );
  ledScanner.position.set(xPortico, 1.46, z);
  scene.add(ledScanner);

  return { x0, x1, z, y };
}

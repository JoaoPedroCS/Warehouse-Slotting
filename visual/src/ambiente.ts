// O entorno do galpão: domo de céu degradê, névoa suave, gramado, piso industrial polido,
// fachada arquitetônica de vidro com mureta e pilares. As docas externas vêm depois (cena.carregarExterno).
import * as THREE from "three";

export const COR_CEU = 0xdbeaf5;
export const ALTURA_PAREDE = 5.4; // um pouco acima das estantes (4,2 m)

export interface Predio { xMin: number; xMax: number; zMin: number; zMax: number }

/** Textura de grama feita em canvas: verde natural com variação orgânica sutil, sem imagem externa. */
export function texturaDeGrama(): THREE.CanvasTexture {
  const lado = 256;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = lado;
  const g = canvas.getContext("2d")!;
  g.fillStyle = "#679652";
  g.fillRect(0, 0, lado, lado);
  let h = 12345;
  const rnd = () => ((h = Math.imul(h ^ (h >>> 15), 2246822507) + 1013904223), ((h >>> 0) % 100000) / 100000);
  for (let i = 0; i < 4800; i++) {
    const l = 38 + rnd() * 14, s = 30 + rnd() * 14, matiz = 88 + rnd() * 24;
    g.fillStyle = `hsl(${matiz} ${s}% ${l}%)`;
    g.fillRect(rnd() * lado, rnd() * lado, 1 + rnd() * 3, 1 + rnd() * 4);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(70, 70);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** Textura de piso de concreto industrial polido com juntas sutis. */
function texturaDePisoIndustrial(): THREE.CanvasTexture {
  const lado = 256;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = lado;
  const g = canvas.getContext("2d")!;
  g.fillStyle = "#d4d9de";
  g.fillRect(0, 0, lado, lado);
  let h = 54321;
  const rnd = () => ((h = Math.imul(h ^ (h >>> 15), 2246822507) + 1013904223), ((h >>> 0) % 100000) / 100000);
  for (let i = 0; i < 2800; i++) {
    const v = 202 + Math.floor(rnd() * 18);
    g.fillStyle = `rgb(${v},${v + 2},${v + 5})`;
    g.fillRect(rnd() * lado, rnd() * lado, 2 + rnd() * 3, 2 + rnd() * 3);
  }
  g.strokeStyle = "rgba(130, 142, 155, 0.24)";
  g.lineWidth = 2;
  g.strokeRect(1, 1, lado - 2, lado - 2);
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(16, 7);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** Domo de céu em degradê (zênite azul limpo até névoa clara no horizonte). */
function criarCeu(scene: THREE.Scene, cx: number, cz: number) {
  const canvas = document.createElement("canvas");
  canvas.width = 4;
  canvas.height = 256;
  const g = canvas.getContext("2d")!;
  const grad = g.createLinearGradient(0, 0, 0, 256);
  grad.addColorStop(0.0, "#6faee0");
  grad.addColorStop(0.32, "#a8d2f0");
  grad.addColorStop(0.5, "#dbeaf5");
  grad.addColorStop(0.65, "#e7eff6");
  grad.addColorStop(1.0, "#c8d6e2");
  g.fillStyle = grad;
  g.fillRect(0, 0, 4, 256);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const ceu = new THREE.Mesh(
    new THREE.SphereGeometry(360, 24, 16),
    new THREE.MeshBasicMaterial({ map: tex, side: THREE.BackSide, depthWrite: false, fog: false }),
  );
  ceu.position.set(cx, 0, cz);
  scene.add(ceu);
}

export function criarAmbiente(scene: THREE.Scene, predio: Predio) {
  scene.background = new THREE.Color(COR_CEU);
  scene.fog = new THREE.Fog(COR_CEU, 130, 350);

  const cx = (predio.xMin + predio.xMax) / 2, cz = (predio.zMin + predio.zMax) / 2;
  criarCeu(scene, cx, cz);

  const grama = new THREE.Mesh(new THREE.PlaneGeometry(900, 900), new THREE.MeshStandardMaterial({ map: texturaDeGrama(), roughness: 0.98 }));
  grama.rotation.x = -Math.PI / 2;
  grama.position.set(cx, -0.03, cz);
  grama.receiveShadow = true;
  scene.add(grama);

  const concreto = new THREE.Mesh(
    new THREE.PlaneGeometry(predio.xMax - predio.xMin, predio.zMax - predio.zMin),
    new THREE.MeshStandardMaterial({ map: texturaDePisoIndustrial(), roughness: 0.65, metalness: 0.05 }),
  );
  concreto.rotation.x = -Math.PI / 2;
  concreto.position.set(cx, 0, cz);
  concreto.receiveShadow = true;
  scene.add(concreto);

  paredes(scene, predio);
}

/** Paredes de vidro arquitetônicas, mureta perimetral, travessa intermediária, pilares e portão da doca principal. */
function paredes(scene: THREE.Scene, p: Predio) {
  const vidro = new THREE.MeshStandardMaterial({
    color: 0xaad8ff,
    transparent: true,
    opacity: 0.17,
    roughness: 0.08,
    metalness: 0.18,
    side: THREE.DoubleSide,
    depthWrite: false,
  });
  const aco = new THREE.MeshStandardMaterial({ color: 0x4b5b6e, roughness: 0.42, metalness: 0.45 });
  const muretaMat = new THREE.MeshStandardMaterial({ color: 0xc2cbd4, roughness: 0.8 });
  const portao = new THREE.MeshStandardMaterial({ color: 0xf2c200, roughness: 0.45 });
  const H = ALTURA_PAREDE;
  const vaoZ = 0; // o portão principal fica na altura da doca 01 (z = 0)
  const meiaAbertura = 2.5;

  const painel = (x0: number, z0: number, x1: number, z1: number) => {
    const comp = Math.hypot(x1 - x0, z1 - z0);
    if (comp < 0.01) return;
    const m = new THREE.Mesh(new THREE.PlaneGeometry(comp, H), vidro);
    m.position.set((x0 + x1) / 2, H / 2, (z0 + z1) / 2);
    m.rotation.y = -Math.atan2(z1 - z0, x1 - x0);
    m.renderOrder = 10; // depois de tudo o que é opaco, sem escrever profundidade: não escondem os robôs
    scene.add(m);
  };
  painel(p.xMin, p.zMin, p.xMax, p.zMin); // norte
  painel(p.xMin, p.zMax, p.xMax, p.zMax); // sul
  painel(p.xMax, p.zMin, p.xMax, p.zMax); // leste
  painel(p.xMin, p.zMin, p.xMin, vaoZ - meiaAbertura); // oeste, até o portão
  painel(p.xMin, vaoZ + meiaAbertura, p.xMin, p.zMax); // oeste, depois do portão

  // Mureta baixa de concreto nas fachadas norte, sul e leste (base arquitetônica)
  const mureta = (x0: number, z0: number, x1: number, z1: number) => {
    const b = new THREE.Mesh(
      new THREE.BoxGeometry(Math.abs(x1 - x0) + 0.22, 0.42, Math.abs(z1 - z0) + 0.22),
      muretaMat,
    );
    b.position.set((x0 + x1) / 2, 0.21, (z0 + z1) / 2);
    b.castShadow = b.receiveShadow = true;
    scene.add(b);
  };
  mureta(p.xMin, p.zMin, p.xMax, p.zMin);
  mureta(p.xMin, p.zMax, p.xMax, p.zMax);
  mureta(p.xMax, p.zMin, p.xMax, p.zMax);

  // Pilares a cada ~6 m e vigas (topo + travessa intermediária)
  const pontos: [number, number][] = [];
  const lado = (x0: number, z0: number, x1: number, z1: number) => {
    const n = Math.max(1, Math.round(Math.hypot(x1 - x0, z1 - z0) / 6));
    for (let i = 0; i < n; i++) pontos.push([x0 + ((x1 - x0) * i) / n, z0 + ((z1 - z0) * i) / n]);
  };
  lado(p.xMin, p.zMin, p.xMax, p.zMin);
  lado(p.xMax, p.zMin, p.xMax, p.zMax);
  lado(p.xMax, p.zMax, p.xMin, p.zMax);
  lado(p.xMin, p.zMax, p.xMin, p.zMin);
  const pilares = pontos.filter(([x, z]) => !(x === p.xMin && Math.abs(z - vaoZ) < meiaAbertura + 0.01));
  const pilar = new THREE.InstancedMesh(new THREE.BoxGeometry(0.28, H, 0.28), aco, pilares.length);
  const m = new THREE.Matrix4();
  pilares.forEach(([x, z], i) => pilar.setMatrixAt(i, m.makeTranslation(x, H / 2, z)));
  pilar.castShadow = true;
  pilar.instanceMatrix.needsUpdate = true;
  scene.add(pilar);

  const viga = (x0: number, z0: number, x1: number, z1: number, y = H, esp = 0.28) => {
    const b = new THREE.Mesh(new THREE.BoxGeometry(Math.abs(x1 - x0) + esp, esp, Math.abs(z1 - z0) + esp), aco);
    b.position.set((x0 + x1) / 2, y, (z0 + z1) / 2);
    b.castShadow = true;
    scene.add(b);
  };
  // Viga de coroamento no topo
  viga(p.xMin, p.zMin, p.xMax, p.zMin);
  viga(p.xMin, p.zMax, p.xMax, p.zMax);
  viga(p.xMax, p.zMin, p.xMax, p.zMax);
  viga(p.xMin, p.zMin, p.xMin, p.zMax);
  // Travessa horizontal intermediária nas paredes de vidro (norte, sul, leste)
  viga(p.xMin, p.zMin, p.xMax, p.zMin, H * 0.54, 0.1);
  viga(p.xMin, p.zMax, p.xMax, p.zMax, H * 0.54, 0.1);
  viga(p.xMax, p.zMin, p.xMax, p.zMax, H * 0.54, 0.1);

  // Moldura amarela de destaque do portão principal (doca 01)
  for (const dz of [-meiaAbertura, meiaAbertura]) {
    const poste = new THREE.Mesh(new THREE.BoxGeometry(0.35, H - 0.4, 0.35), portao);
    poste.position.set(p.xMin, (H - 0.4) / 2, vaoZ + dz);
    poste.castShadow = true;
    scene.add(poste);
  }
  const verga = new THREE.Mesh(new THREE.BoxGeometry(0.35, 0.4, meiaAbertura * 2 + 0.35), portao);
  verga.position.set(p.xMin, H - 0.6, vaoZ);
  scene.add(verga);
}

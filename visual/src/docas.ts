// Área externa do galpão: pátio de manobras em asfalto, plataforma de docas, marquise,
// selos e batentes, carretas estacionadas, paletes, iluminação externa e paisagismo.
// Tudo instanciado ou com geometrias/materiais compartilhados para manter poucos draw calls.
import * as THREE from "three";
import { ALTURA_PAREDE, type Predio } from "./ambiente.ts";

/** Textura procedural de asfalto com granulação sutil (sem imagem externa). */
function texturaDeAsfalto(): THREE.CanvasTexture {
  const lado = 256;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = lado;
  const g = canvas.getContext("2d")!;
  g.fillStyle = "#3b424c";
  g.fillRect(0, 0, lado, lado);
  let h = 42197;
  const rnd = () => ((h = Math.imul(h ^ (h >>> 15), 2246822507) + 1013904223), ((h >>> 0) % 100000) / 100000);
  for (let i = 0; i < 6500; i++) {
    const v = 46 + Math.floor(rnd() * 30);
    g.fillStyle = `rgb(${v},${v + 3},${v + 7})`;
    g.fillRect(rnd() * lado, rnd() * lado, 1 + rnd() * 2, 1 + rnd() * 2);
  }
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(16, 16);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** Textura procedural de concreto externo com juntas de dilatação. */
function texturaDeConcretoExterno(): THREE.CanvasTexture {
  const lado = 256;
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = lado;
  const g = canvas.getContext("2d")!;
  g.fillStyle = "#c4c9cf";
  g.fillRect(0, 0, lado, lado);
  let h = 91823;
  const rnd = () => ((h = Math.imul(h ^ (h >>> 15), 2246822507) + 1013904223), ((h >>> 0) % 100000) / 100000);
  for (let i = 0; i < 3600; i++) {
    const v = 182 + Math.floor(rnd() * 26);
    g.fillStyle = `rgb(${v},${v + 2},${v + 4})`;
    g.fillRect(rnd() * lado, rnd() * lado, 2, 2);
  }
  g.strokeStyle = "rgba(90, 98, 108, 0.28)";
  g.lineWidth = 2;
  g.strokeRect(1, 1, lado - 2, lado - 2);
  g.beginPath();
  g.moveTo(lado / 2, 0);
  g.lineTo(lado / 2, lado);
  g.moveTo(0, lado / 2);
  g.lineTo(lado, lado / 2);
  g.stroke();
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(4, 9);
  tex.colorSpace = THREE.SRGBColorSpace;
  tex.anisotropy = 4;
  return tex;
}

/** Placa numerada de doca ("01", "02", ...) desenhada em canvas. */
function texturaPlacaDoca(numero: string): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 128;
  canvas.height = 128;
  const g = canvas.getContext("2d")!;
  g.fillStyle = "#162638";
  g.fillRect(0, 0, 128, 128);
  g.strokeStyle = "#f2c200";
  g.lineWidth = 8;
  g.strokeRect(8, 8, 112, 112);
  g.fillStyle = "#f8fafc";
  g.font = "700 62px system-ui, sans-serif";
  g.textAlign = "center";
  g.textBaseline = "middle";
  g.fillText(numero, 64, 68);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** Textura zebrada amarela/preta para batentes e faixas de segurança. */
function texturaZebrada(): THREE.CanvasTexture {
  const canvas = document.createElement("canvas");
  canvas.width = 64;
  canvas.height = 64;
  const g = canvas.getContext("2d")!;
  g.fillStyle = "#f2c200";
  g.fillRect(0, 0, 64, 64);
  g.fillStyle = "#22272e";
  g.beginPath();
  for (let i = -64; i < 128; i += 24) {
    g.moveTo(i, 0);
    g.lineTo(i + 12, 0);
    g.lineTo(i - 20, 64);
    g.lineTo(i - 32, 64);
    g.closePath();
  }
  g.fill();
  const tex = new THREE.CanvasTexture(canvas);
  tex.wrapS = tex.wrapT = THREE.RepeatWrapping;
  tex.repeat.set(2, 1);
  tex.colorSpace = THREE.SRGBColorSpace;
  return tex;
}

/** Adiciona um InstancedMesh de caixas a partir de uma lista de [px, py, pz, sx, sy, sz]. */
function instanciarCaixas(
  pai: THREE.Object3D,
  material: THREE.Material,
  itens: [number, number, number, number, number, number][],
  sombra = true,
) {
  if (!itens.length) return;
  const mesh = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), material, itens.length);
  const m = new THREE.Matrix4();
  const pos = new THREE.Vector3();
  const quat = new THREE.Quaternion();
  const esc = new THREE.Vector3();
  itens.forEach(([px, py, pz, sx, sy, sz], i) => {
    m.compose(pos.set(px, py, pz), quat, esc.set(sx, sy, sz));
    mesh.setMatrixAt(i, m);
  });
  mesh.castShadow = sombra;
  mesh.receiveShadow = true;
  mesh.instanceMatrix.needsUpdate = true;
  pai.add(mesh);
}

/** Monta uma carreta estacionada de ré na doca (`xTraseira` encosta no selo da doca, apontando para -x). */
function criarCarreta(
  pai: THREE.Object3D,
  xTraseira: number,
  zCentro: number,
  corCabine: number,
  corFaixa: number,
  materiais: {
    bau: THREE.Material;
    escuro: THREE.Material;
    pneu: THREE.Material;
    aro: THREE.Material;
    vidro: THREE.Material;
    farol: THREE.Material;
    lanterna: THREE.Material;
    metal: THREE.Material;
  },
) {
  const g = new THREE.Group();
  g.position.set(xTraseira, 0, zCentro);

  // Baú (11,6 m de comprimento, 2,5 m de largura, 2,75 m de altura sobre chassi)
  const compBau = 11.6;
  const larg = 2.48;
  const altBau = 2.75;
  const baseBau = 1.12;
  const cxBau = -compBau / 2;

  const bau = new THREE.Mesh(new THREE.BoxGeometry(compBau, altBau, larg), materiais.bau);
  bau.position.set(cxBau, baseBau + altBau / 2, 0);
  bau.castShadow = bau.receiveShadow = true;
  g.add(bau);

  // Faixa lateral estilizada no baú (identidade visual limpa, sem marca)
  const matFaixa = new THREE.MeshStandardMaterial({ color: corFaixa, roughness: 0.45, metalness: 0.15 });
  for (const lado of [-1, 1]) {
    const f = new THREE.Mesh(new THREE.BoxGeometry(compBau - 0.4, 0.34, 0.04), matFaixa);
    f.position.set(cxBau, baseBau + altBau * 0.48, lado * (larg / 2 + 0.01));
    g.add(f);
  }

  // Chassi e protetores laterais do baú
  const chassi = new THREE.Mesh(new THREE.BoxGeometry(compBau + 3.2, 0.24, 1.45), materiais.escuro);
  chassi.position.set(-compBau / 2 - 1.4, baseBau - 0.14, 0);
  chassi.castShadow = true;
  g.add(chassi);

  for (const lado of [-1, 1]) {
    const guarda = new THREE.Mesh(new THREE.BoxGeometry(5.6, 0.28, 0.08), materiais.metal);
    guarda.position.set(-compBau * 0.56, 0.62, lado * (larg / 2 - 0.06));
    g.add(guarda);
  }

  // Pés de apoio do semirreboque
  for (const lado of [-0.72, 0.72]) {
    const pe = new THREE.Mesh(new THREE.BoxGeometry(0.14, 0.9, 0.14), materiais.escuro);
    pe.position.set(-compBau + 2.6, 0.45, lado);
    g.add(pe);
  }

  // Cabine moderna (cara-chata europeia/brasileira) à frente do baú (-x)
  const xCab = -compBau - 1.65;
  const matCab = new THREE.MeshStandardMaterial({ color: corCabine, roughness: 0.35, metalness: 0.25 });
  const cab = new THREE.Mesh(new THREE.BoxGeometry(2.55, 2.55, 2.38), matCab);
  cab.position.set(xCab, 0.85 + 2.55 / 2, 0);
  cab.castShadow = cab.receiveShadow = true;
  g.add(cab);

  // Defletor aerodinâmico no teto da cabine
  const defletor = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.42, 2.26), matCab);
  defletor.position.set(xCab + 0.45, 3.58, 0);
  defletor.castShadow = true;
  g.add(defletor);

  // Para-brisa e janelas laterais escurecidas
  const parabrisa = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.92, 2.12), materiais.vidro);
  parabrisa.position.set(xCab - 1.27, 2.52, 0);
  g.add(parabrisa);
  for (const lado of [-1, 1]) {
    const jan = new THREE.Mesh(new THREE.BoxGeometry(1.15, 0.78, 0.05), materiais.vidro);
    jan.position.set(xCab - 0.45, 2.52, lado * 1.19);
    g.add(jan);
  }

  // Grade frontal e para-choque
  const grade = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.65, 1.75), materiais.escuro);
  grade.position.set(xCab - 1.27, 1.55, 0);
  g.add(grade);
  const parachoque = new THREE.Mesh(new THREE.BoxGeometry(0.24, 0.36, 2.44), materiais.escuro);
  parachoque.position.set(xCab - 1.32, 0.72, 0);
  g.add(parachoque);

  // Faróis dianteiros e lanternas traseiras
  for (const lado of [-0.88, 0.88]) {
    const farol = new THREE.Mesh(new THREE.BoxGeometry(0.06, 0.18, 0.34), materiais.farol);
    farol.position.set(xCab - 1.38, 0.78, lado);
    g.add(farol);
    const lanterna = new THREE.Mesh(new THREE.BoxGeometry(0.05, 0.16, 0.28), materiais.lanterna);
    lanterna.position.set(-0.02, 0.92, lado);
    g.add(lanterna);
  }

  // Rodas (3 eixos no baú + 2 eixos no cavalo mecânico = 10 conjuntos)
  const geoPneu = new THREE.CylinderGeometry(0.48, 0.48, 0.34, 16);
  const geoAro = new THREE.CylinderGeometry(0.25, 0.25, 0.36, 12);
  const eixos = [-1.8, -3.05, -4.3, -compBau - 0.15, xCab - 0.55];
  for (const ex of eixos) {
    for (const lado of [-1, 1]) {
      const pneu = new THREE.Mesh(geoPneu, materiais.pneu);
      pneu.rotation.x = Math.PI / 2;
      pneu.position.set(ex, 0.48, lado * (larg / 2 - 0.2));
      pneu.castShadow = true;
      g.add(pneu);
      const aro = new THREE.Mesh(geoAro, materiais.aro);
      aro.rotation.x = Math.PI / 2;
      aro.position.set(ex, 0.48, lado * (larg / 2 - 0.2));
      g.add(aro);
    }
  }

  pai.add(g);
}

/** Cria o complexo externo de docas, pátio de manobras, veículos e paisagismo. */
export function criarDocasEExterno(scene: THREE.Scene, predio: Predio) {
  const grupo = new THREE.Group();
  grupo.name = "docas-externo";
  scene.add(grupo);

  const H = ALTURA_PAREDE;
  const xParede = predio.xMin; // -6.5
  const zMin = predio.zMin; // -3.0
  const zMax = predio.zMax; // 24.4
  const zCentro = (zMin + zMax) / 2;
  const largPredio = zMax - zMin;

  // Materiais compartilhados
  const matAsfalto = new THREE.MeshStandardMaterial({ map: texturaDeAsfalto(), roughness: 0.92, metalness: 0.02 });
  const matConcreto = new THREE.MeshStandardMaterial({ map: texturaDeConcretoExterno(), roughness: 0.88 });
  const matMeioFio = new THREE.MeshStandardMaterial({ color: 0xd5dbe1, roughness: 0.85 });
  const matAco = new THREE.MeshStandardMaterial({ color: 0x4b5b6e, roughness: 0.42, metalness: 0.45 });
  const matMarquise = new THREE.MeshStandardMaterial({ color: 0xe6ecf2, roughness: 0.48, metalness: 0.2 });
  const matSelo = new THREE.MeshStandardMaterial({ color: 0x262c34, roughness: 0.85 });
  const matPorta = new THREE.MeshStandardMaterial({ color: 0xdbe3ec, roughness: 0.45, metalness: 0.28 });
  const matAmarelo = new THREE.MeshStandardMaterial({ color: 0xf2c200, roughness: 0.45 });
  const matZebra = new THREE.MeshStandardMaterial({ map: texturaZebrada(), roughness: 0.6 });
  const matFaixaBranca = new THREE.MeshStandardMaterial({ color: 0xf1f5f9, roughness: 0.75 });
  const matLuzLed = new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xfff6dc, emissiveIntensity: 1.6, roughness: 0.2 });
  const matPlataforma = new THREE.MeshStandardMaterial({ color: 0x5c6773, roughness: 0.55, metalness: 0.5 });

  // ------------------------------------------------------------------ 1. Calçada perimetral do galpão
  const margemCalcada = 1.6;
  const calcada = new THREE.Mesh(
    new THREE.BoxGeometry(predio.xMax - predio.xMin + margemCalcada * 2, 0.08, largPredio + margemCalcada * 2),
    matMeioFio,
  );
  calcada.position.set((predio.xMin + predio.xMax) / 2, -0.045, zCentro);
  calcada.receiveShadow = true;
  grupo.add(calcada);

  // ------------------------------------------------------------------ 2. Plataforma de concreto das docas (oeste)
  const largPlataforma = 13.5; // x = -20.0 até -6.5
  const plataforma = new THREE.Mesh(
    new THREE.PlaneGeometry(largPlataforma, largPredio + 6),
    matConcreto,
  );
  plataforma.rotation.x = -Math.PI / 2;
  plataforma.position.set(xParede - largPlataforma / 2, -0.008, zCentro);
  plataforma.receiveShadow = true;
  grupo.add(plataforma);

  // ------------------------------------------------------------------ 3. Pátio de manobras e via de acesso em asfalto
  const xPatioFim = xParede - largPlataforma; // -20.0
  const largPatio = 26; // até x = -46.0
  const patio = new THREE.Mesh(
    new THREE.PlaneGeometry(largPatio, largPredio + 26),
    matAsfalto,
  );
  patio.rotation.x = -Math.PI / 2;
  patio.position.set(xPatioFim - largPatio / 2, -0.014, zCentro + 2);
  patio.receiveShadow = true;
  grupo.add(patio);

  // Via de acesso lateral ao norte ligando o pátio à rua principal
  const viaNorte = new THREE.Mesh(
    new THREE.PlaneGeometry(predio.xMax - xPatioFim + 24, 9.5),
    matAsfalto,
  );
  viaNorte.rotation.x = -Math.PI / 2;
  viaNorte.position.set((predio.xMax + xPatioFim) / 2 - 4, -0.015, zMin - 11.2);
  viaNorte.receiveShadow = true;
  grupo.add(viaNorte);

  // ------------------------------------------------------------------ 4. Estacionamento de visitantes/equipe (norte do galpão)
  const xEstac = 8;
  const zEstac = zMin - 5.2;
  const estac = new THREE.Mesh(new THREE.PlaneGeometry(24, 6.2), matAsfalto);
  estac.rotation.x = -Math.PI / 2;
  estac.position.set(xEstac, -0.012, zEstac);
  estac.receiveShadow = true;
  grupo.add(estac);

  // Meio-fios separando o pátio e o gramado
  const meioFios: [number, number, number, number, number, number][] = [
    // Borda oeste do pátio
    [xPatioFim - largPatio - 0.2, 0.08, zCentro + 2, 0.35, 0.16, largPredio + 26.4],
    // Borda sul do pátio
    [xPatioFim - largPatio / 2, 0.08, zMax + 15.1, largPatio + 0.4, 0.16, 0.35],
    // Borda sul da plataforma de concreto
    [xParede - largPlataforma / 2, 0.08, zMax + 3.15, largPlataforma, 0.16, 0.3],
    // Canteiro entre via norte e estacionamento
    [predio.xMax / 2 + 12, 0.08, zMin - 6.3, 30, 0.16, 0.3],
  ];
  instanciarCaixas(grupo, matMeioFio, meioFios, true);

  // ------------------------------------------------------------------ 5. Pintura viária (guias de doca, vagas, tracejado)
  const faixasBrancas: [number, number, number, number, number, number][] = [];
  const faixasAmarelas: [number, number, number, number, number, number][] = [];

  // Linha central tracejada da via norte
  for (let x = xPatioFim - 18; x < predio.xMax + 4; x += 5.5) {
    faixasBrancas.push([x, 0.004, zMin - 11.2, 2.8, 0.01, 0.16]);
  }
  // Faixa de pedestres ligando a calçada norte ao estacionamento
  for (let i = 0; i < 6; i++) {
    faixasBrancas.push([xParede + 2.5 + i * 0.85, 0.005, zMin - 5.2, 0.42, 0.01, 3.2]);
  }
  // Vagas do estacionamento norte (8 vagas)
  for (let i = 0; i <= 8; i++) {
    faixasBrancas.push([xEstac - 10.4 + i * 2.6, 0.004, zEstac + 0.6, 0.12, 0.01, 4.4]);
  }

  // ------------------------------------------------------------------ 6. Quatro docas de expedição na fachada oeste
  const docas = [
    { num: "01", z: 0.0, aberta: true, carreta: { cabine: 0xf4f7fa, faixa: 0x2563eb } },
    { num: "02", z: 7.2, aberta: false, carreta: null },
    { num: "03", z: 14.4, aberta: true, carreta: { cabine: 0x263547, faixa: 0xf59e0b } },
    { num: "04", z: 21.0, aberta: false, carreta: null },
  ];

  // Marquise metálica contínua protegendo as 4 docas
  const profMarquise = 3.9;
  const zMarquiseMin = -3.2;
  const zMarquiseMax = 24.4;
  const compMarquise = zMarquiseMax - zMarquiseMin;
  const zMarquiseCentro = (zMarquiseMin + zMarquiseMax) / 2;

  const tetoMarquise = new THREE.Mesh(
    new THREE.BoxGeometry(profMarquise, 0.24, compMarquise),
    matMarquise,
  );
  tetoMarquise.position.set(xParede - profMarquise / 2 - 0.1, H + 0.12, zMarquiseCentro);
  tetoMarquise.castShadow = tetoMarquise.receiveShadow = true;
  grupo.add(tetoMarquise);

  // Testeira frontal escura da marquise (acabamento arquitetônico)
  const testeira = new THREE.Mesh(
    new THREE.BoxGeometry(0.14, 0.46, compMarquise + 0.04),
    matAco,
  );
  testeira.position.set(xParede - profMarquise - 0.1, H + 0.15, zMarquiseCentro);
  testeira.castShadow = true;
  grupo.add(testeira);

  // Mãos-francesas (suportes metálicos da marquise) + luminárias LED sob a marquise
  const suportes: [number, number, number, number, number, number][] = [];
  const leds: [number, number, number, number, number, number][] = [];
  for (let z = zMarquiseMin + 1.2; z <= zMarquiseMax - 1.0; z += 5.0) {
    suportes.push([xParede - profMarquise * 0.45, H - 0.1, z, profMarquise * 0.85, 0.16, 0.14]);
  }
  for (const d of docas) {
    leds.push([xParede - 2.1, H - 0.03, d.z, 0.22, 0.05, 2.4]);
  }
  instanciarCaixas(grupo, matAco, suportes, true);
  instanciarCaixas(grupo, matLuzLed, leds, false);

  // Estruturas individuais de cada doca
  const selos: [number, number, number, number, number, number][] = [];
  const batentes: [number, number, number, number, number, number][] = [];
  const plataformas: [number, number, number, number, number, number][] = [];
  const balizadores: [number, number, number, number, number, number][] = [];
  const portasFechadas: [number, number, number, number, number, number][] = [];

  for (const d of docas) {
    const largVao = d.num === "01" ? 4.8 : 3.2;
    const altVao = d.num === "01" ? 4.6 : 3.8;
    const meia = largVao / 2;

    // Selo de doca (borracha preta vedando as laterais e topo)
    selos.push([xParede - 0.3, altVao / 2, d.z - meia - 0.18, 0.48, altVao, 0.36]);
    selos.push([xParede - 0.3, altVao / 2, d.z + meia + 0.18, 0.48, altVao, 0.36]);
    selos.push([xParede - 0.3, altVao + 0.2, d.z, 0.52, 0.4, largVao + 0.72]);

    // Batentes de borracha/zebrados na base da doca
    batentes.push([xParede - 0.42, 0.55, d.z - meia + 0.18, 0.24, 0.65, 0.28]);
    batentes.push([xParede - 0.42, 0.55, d.z + meia - 0.18, 0.24, 0.65, 0.28]);

    // Plataforma niveladora metálica no piso da entrada
    plataformas.push([xParede - 0.65, 0.025, d.z, 1.3, 0.05, largVao - 0.4]);

    // Balizadores de segurança amarelos flanqueando a doca
    balizadores.push([xParede - 1.1, 0.55, d.z - meia - 0.55, 0.16, 1.1, 0.16]);
    balizadores.push([xParede - 1.1, 0.55, d.z + meia + 0.55, 0.16, 1.1, 0.16]);

    // Linhas-guia amarelas no pátio para manobra de ré
    faixasAmarelas.push([xParede - 7.8, 0.005, d.z - 1.65, 13.5, 0.01, 0.14]);
    faixasAmarelas.push([xParede - 7.8, 0.005, d.z + 1.65, 13.5, 0.01, 0.14]);

    // Porta seccional (nas docas 02 e 04, fechadas/semiabertas com frisos)
    if (!d.aberta) {
      const altPorta = d.num === "04" ? altVao * 0.45 : altVao;
      const yPorta = d.num === "04" ? altVao - altPorta / 2 : altPorta / 2;
      portasFechadas.push([xParede - 0.1, yPorta, d.z, 0.1, altPorta, largVao - 0.06]);
    }

    // Placa numerada acima da doca (na testeira da marquise)
    const placa = new THREE.Mesh(
      new THREE.PlaneGeometry(0.95, 0.95),
      new THREE.MeshStandardMaterial({ map: texturaPlacaDoca(d.num), roughness: 0.4 }),
    );
    placa.rotation.y = -Math.PI / 2;
    placa.position.set(xParede - profMarquise - 0.19, H + 0.15, d.z);
    grupo.add(placa);
  }

  instanciarCaixas(grupo, matSelo, selos, true);
  instanciarCaixas(grupo, matZebra, batentes, true);
  instanciarCaixas(grupo, matPlataforma, plataformas, false);
  instanciarCaixas(grupo, matAmarelo, balizadores, true);
  instanciarCaixas(grupo, matPorta, portasFechadas, true);
  instanciarCaixas(grupo, matFaixaBranca, faixasBrancas, false);
  instanciarCaixas(grupo, matAmarelo, faixasAmarelas, false);

  // ------------------------------------------------------------------ 7. Carretas estacionadas nas docas 01 e 03
  const matCarreta = {
    bau: new THREE.MeshStandardMaterial({ color: 0xf4f6f8, roughness: 0.42, metalness: 0.1 }),
    escuro: new THREE.MeshStandardMaterial({ color: 0x262b31, roughness: 0.75 }),
    pneu: new THREE.MeshStandardMaterial({ color: 0x1c2026, roughness: 0.92 }),
    aro: new THREE.MeshStandardMaterial({ color: 0xc2cbd4, roughness: 0.35, metalness: 0.7 }),
    vidro: new THREE.MeshStandardMaterial({ color: 0x1e354d, roughness: 0.12, metalness: 0.45 }),
    farol: new THREE.MeshStandardMaterial({ color: 0xfff8dc, emissive: 0xfff1b8, emissiveIntensity: 1.4 }),
    lanterna: new THREE.MeshStandardMaterial({ color: 0xd92626, emissive: 0xb91c1c, emissiveIntensity: 0.8 }),
    metal: new THREE.MeshStandardMaterial({ color: 0x9aa6b2, roughness: 0.4, metalness: 0.6 }),
  };

  for (const d of docas) {
    if (d.carreta) {
      criarCarreta(grupo, xParede - 0.55, d.z, d.carreta.cabine, d.carreta.faixa, matCarreta);
    }
  }

  // ------------------------------------------------------------------ 8. Pilhas de paletes aguardando expedição (docas 02 e 04)
  const matMadeira = new THREE.MeshStandardMaterial({ color: 0xc59a62, roughness: 0.9 });
  const matFilme = new THREE.MeshStandardMaterial({ color: 0xdce7f2, roughness: 0.35, metalness: 0.05 });
  const paletesBase: [number, number, number, number, number, number][] = [];
  const cargasPalete: [number, number, number, number, number, number][] = [];
  const pontosPalete: [number, number, number][] = [
    [xParede - 2.3, 6.2, 1.25],
    [xParede - 2.3, 7.6, 1.05],
    [xParede - 3.7, 6.9, 0.95],
    [xParede - 2.4, 20.1, 1.35],
    [xParede - 2.4, 21.6, 1.15],
    [xParede - 3.8, 20.9, 0.85],
  ];
  for (const [px, pz, alt] of pontosPalete) {
    paletesBase.push([px, 0.075, pz, 1.15, 0.15, 1.05]);
    cargasPalete.push([px, 0.15 + alt / 2, pz, 1.05, alt, 0.96]);
  }
  instanciarCaixas(grupo, matMadeira, paletesBase, true);
  instanciarCaixas(grupo, matFilme, cargasPalete, true);

  // ------------------------------------------------------------------ 9. Postes de iluminação externa LED no pátio
  const postesPos: [number, number][] = [
    [xPatioFim - largPatio + 1.2, zMin - 3.5],
    [xPatioFim - largPatio + 1.2, zCentro + 1],
    [xPatioFim - largPatio + 1.2, zMax + 8.5],
    [xEstac - 9, zEstac - 3.6],
    [xEstac + 9, zEstac - 3.6],
  ];
  const hastes: [number, number, number, number, number, number][] = [];
  const bracos: [number, number, number, number, number, number][] = [];
  const lampadas: [number, number, number, number, number, number][] = [];
  for (const [px, pz] of postesPos) {
    hastes.push([px, 4.1, pz, 0.18, 8.2, 0.18]);
    const dirX = px < xParede - 20 ? 0.75 : 0;
    const dirZ = px < xParede - 20 ? 0 : 0.75;
    bracos.push([px + dirX, 8.1, pz + dirZ, dirX ? 1.5 : 0.24, 0.12, dirZ ? 1.5 : 0.24]);
    lampadas.push([px + dirX * 1.4, 8.02, pz + dirZ * 1.4, 0.55, 0.08, 0.35]);
  }
  instanciarCaixas(grupo, matAco, hastes, true);
  instanciarCaixas(grupo, matAco, bracos, true);
  instanciarCaixas(grupo, matLuzLed, lampadas, false);

  // ------------------------------------------------------------------ 10. Paisagismo: árvores estilizadas instanciadas
  const arvoresPos: [number, number, number][] = [
    // Ao longo da borda oeste do pátio
    [xPatioFim - largPatio - 3.2, zMin - 6, 1.1],
    [xPatioFim - largPatio - 3.8, zMin + 3, 0.95],
    [xPatioFim - largPatio - 3.0, zCentro + 2, 1.15],
    [xPatioFim - largPatio - 3.6, zMax - 1, 1.0],
    [xPatioFim - largPatio - 3.2, zMax + 9, 1.05],
    // Ao norte da via de acesso e próximo ao estacionamento
    [xEstac - 14.5, zEstac + 0.5, 0.92],
    [xEstac + 15.5, zEstac + 0.5, 1.08],
    [xEstac + 23.0, zMin - 4.8, 1.0],
    [predio.xMax - 4, zMin - 4.8, 1.15],
    [predio.xMax + 4.5, zMin + 3, 1.05],
    [predio.xMax + 5.0, zCentro, 0.95],
    [predio.xMax + 4.5, zMax - 2, 1.12],
    // Ao sul do galpão
    [xParede + 4, zMax + 5.5, 1.0],
    [xParede + 20, zMax + 6.0, 1.12],
    [xParede + 38, zMax + 5.5, 0.96],
  ];

  const matTronco = new THREE.MeshStandardMaterial({ color: 0x6b4f3a, roughness: 0.95 });
  const matCopa = new THREE.MeshStandardMaterial({ color: 0xffffff, roughness: 0.85 });
  const troncos = new THREE.InstancedMesh(new THREE.CylinderGeometry(0.16, 0.24, 2.2, 7), matTronco, arvoresPos.length);
  const copasA = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1.55, 1), matCopa, arvoresPos.length);
  const copasB = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1.1, 1), matCopa, arvoresPos.length);
  const m = new THREE.Matrix4();
  const pos = new THREE.Vector3();
  const quat = new THREE.Quaternion();
  const esc = new THREE.Vector3();
  const cor = new THREE.Color();

  arvoresPos.forEach(([x, z, s], i) => {
    m.compose(pos.set(x, 1.1 * s, z), quat, esc.set(s, s, s));
    troncos.setMatrixAt(i, m);

    m.compose(pos.set(x, 3.0 * s, z), quat.setFromAxisAngle(new THREE.Vector3(0, 1, 0), i * 1.1), esc.set(s, s * 1.15, s));
    copasA.setMatrixAt(i, m);
    cor.setHSL(0.28 + (i % 4) * 0.015, 0.42, 0.36 + (i % 3) * 0.035);
    copasA.setColorAt(i, cor);

    m.compose(pos.set(x + 0.55 * s, 3.7 * s, z - 0.35 * s), quat, esc.set(s * 0.95, s, s * 0.95));
    copasB.setMatrixAt(i, m);
    cor.setHSL(0.29 + (i % 3) * 0.018, 0.45, 0.42 + (i % 3) * 0.03);
    copasB.setColorAt(i, cor);
  });

  for (const inst of [troncos, copasA, copasB]) {
    inst.castShadow = true;
    inst.receiveShadow = true;
    inst.instanceMatrix.needsUpdate = true;
    if (inst.instanceColor) inst.instanceColor.needsUpdate = true;
    grupo.add(inst);
  }
}

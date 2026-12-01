import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { mesclarPorMaterial } from "../src/mesclar.ts";

const matA = new THREE.MeshStandardMaterial({ color: 0xff0000 });
const matB = new THREE.MeshStandardMaterial({ color: 0x0000ff });

function caixa(mat: THREE.Material, x: number, sombra = true) {
  const m = new THREE.Mesh(new THREE.BoxGeometry(1, 1, 1), mat);
  m.position.set(x, 0, 0);
  m.castShadow = sombra;
  return m;
}

const malhas = (raiz: THREE.Object3D) => raiz.children.filter((o): o is THREE.Mesh => o instanceof THREE.Mesh);

describe("mesclarPorMaterial", () => {
  it("junta as malhas do mesmo material e conserva vértices e posição", () => {
    const raiz = new THREE.Group();
    raiz.add(caixa(matA, 0), caixa(matA, 5), caixa(matA, 10), caixa(matB, 20), caixa(matB, 30));
    const antes = new THREE.Box3().setFromObject(raiz);
    const vertices = 5 * 24;
    mesclarPorMaterial(raiz);
    const depois = malhas(raiz);
    expect(depois).toHaveLength(2);
    expect(depois.reduce((s, m) => s + m.geometry.attributes.position!.count, 0)).toBe(vertices);
    const caixaDepois = new THREE.Box3().setFromObject(raiz);
    expect(caixaDepois.min.toArray()).toEqual(antes.min.toArray());
    expect(caixaDepois.max.toArray()).toEqual(antes.max.toArray());
  });

  it("respeita transformações do pai (posição, rotação e escala)", () => {
    const raiz = new THREE.Group();
    const filho = new THREE.Group();
    filho.position.set(10, 0, 0);
    filho.rotation.y = Math.PI / 2;
    filho.scale.setScalar(2);
    filho.add(caixa(matA, 1), caixa(matA, 3));
    raiz.add(filho);
    raiz.updateMatrixWorld(true);
    const antes = new THREE.Box3().setFromObject(raiz);
    mesclarPorMaterial(raiz);
    raiz.updateMatrixWorld(true);
    const depois = new THREE.Box3().setFromObject(raiz);
    for (const i of [0, 1, 2] as const) {
      expect(depois.min.getComponent(i)).toBeCloseTo(antes.min.getComponent(i), 6);
      expect(depois.max.getComponent(i)).toBeCloseTo(antes.max.getComponent(i), 6);
    }
    expect(malhas(raiz)).toHaveLength(1);
  });

  it("não mistura quem projeta sombra com quem não projeta", () => {
    const raiz = new THREE.Group();
    raiz.add(caixa(matA, 0, true), caixa(matA, 2, true), caixa(matA, 4, false), caixa(matA, 6, false));
    mesclarPorMaterial(raiz);
    const m = malhas(raiz);
    expect(m).toHaveLength(2);
    expect(m.map((x) => x.castShadow).sort()).toEqual([false, true]);
  });

  it("deixa em paz malhas sozinhas, instanciadas, com renderOrder e as marcadas", () => {
    const raiz = new THREE.Group();
    const sozinha = caixa(matB, 0);
    const inst = new THREE.InstancedMesh(new THREE.BoxGeometry(1, 1, 1), matA, 2);
    const ordem1 = caixa(matA, 1), ordem2 = caixa(matA, 2);
    ordem1.renderOrder = ordem2.renderOrder = 5;
    const marc1 = caixa(matA, 3), marc2 = caixa(matA, 4);
    marc1.userData.naoMesclar = marc2.userData.naoMesclar = true;
    raiz.add(sozinha, inst, ordem1, ordem2, marc1, marc2);
    mesclarPorMaterial(raiz);
    expect(raiz.children).toHaveLength(6);
    expect(raiz.children).toContain(sozinha);
    expect(raiz.children).toContain(inst);
  });

  it("devolve as malhas novas, que herdam a sombra e a marca de não essencial", () => {
    const raiz = new THREE.Group();
    raiz.add(caixa(matA, 0), caixa(matA, 3));
    const novas = mesclarPorMaterial(raiz);
    expect(novas).toHaveLength(1);
    expect(novas[0]!.castShadow).toBe(true);
    expect(novas[0]!.receiveShadow).toBe(false);
  });

  it("mescla geometrias com atributos diferentes (sem uv) sem quebrar", () => {
    const raiz = new THREE.Group();
    const sem = new THREE.BufferGeometry();
    sem.setAttribute("position", new THREE.Float32BufferAttribute([0, 0, 0, 1, 0, 0, 0, 1, 0], 3));
    const a = new THREE.Mesh(sem, matA);
    const b = caixa(matA, 5);
    raiz.add(a, b);
    expect(() => mesclarPorMaterial(raiz)).not.toThrow();
    expect(raiz.children.length).toBeGreaterThan(0);
  });
});

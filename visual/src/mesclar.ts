// Mescla malhas estáticas que dividem o mesmo material num único mesh: menos draw calls, mesma imagem.
import * as THREE from "three";
import { mergeGeometries } from "three/addons/utils/BufferGeometryUtils.js";

function elegivel(o: THREE.Object3D): o is THREE.Mesh {
  return (
    o instanceof THREE.Mesh &&
    !(o instanceof THREE.InstancedMesh) &&
    !Array.isArray(o.material) &&
    o.renderOrder === 0 &&
    !o.userData.naoMesclar &&
    o.visible
  );
}

/** Deixa só os atributos comuns a todas (e tudo sem índice se alguma não tiver), para o merge nunca falhar. */
function normalizar(geos: THREE.BufferGeometry[]): THREE.BufferGeometry[] {
  const comuns = Object.keys(geos[0]!.attributes).filter((n) => geos.every((g) => n in g.attributes));
  const todasIndexadas = geos.every((g) => g.index);
  return geos.map((g) => {
    const c = todasIndexadas ? g.clone() : g.index ? g.toNonIndexed() : g.clone();
    for (const n of Object.keys(c.attributes)) if (!comuns.includes(n)) c.deleteAttribute(n);
    c.clearGroups();
    return c;
  });
}

/**
 * Funde, dentro de `raiz`, as malhas comuns (não instanciadas, visíveis, com um só material e `renderOrder` 0)
 * que têm o mesmo material e a mesma configuração de sombra. As posições do mundo são "assadas" na geometria.
 * Malhas sozinhas no grupo, ou com `userData.naoMesclar`, ficam como estão. Devolve as malhas novas.
 */
export function mesclarPorMaterial(raiz: THREE.Object3D): THREE.Mesh[] {
  raiz.updateMatrixWorld(true);
  const grupos = new Map<string, THREE.Mesh[]>();
  raiz.traverse((o) => {
    if (!elegivel(o)) return;
    const chave = `${(o.material as THREE.Material).uuid}|${o.castShadow}|${o.receiveShadow}`;
    (grupos.get(chave) ?? grupos.set(chave, []).get(chave)!).push(o);
  });

  const inversa = raiz.matrixWorld.clone().invert();
  const novas: THREE.Mesh[] = [];
  for (const malhas of grupos.values()) {
    if (malhas.length < 2) continue;
    const geos = normalizar(malhas.map((m) => m.geometry));
    geos.forEach((g, i) => g.applyMatrix4(new THREE.Matrix4().multiplyMatrices(inversa, malhas[i]!.matrixWorld)));
    const fundida = mergeGeometries(geos, false);
    geos.forEach((g) => g.dispose());
    if (!fundida) continue;
    const primeira = malhas[0]!;
    const nova = new THREE.Mesh(fundida, primeira.material);
    nova.castShadow = primeira.castShadow;
    nova.receiveShadow = primeira.receiveShadow;
    for (const m of malhas) m.removeFromParent();
    raiz.add(nova);
    novas.push(nova);
  }
  return novas;
}
